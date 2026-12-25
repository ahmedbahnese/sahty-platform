"""اختبارات وهمية كاملة للنسخ الاحتياطي والاستعادة — بلا DB/B2 حقيقي.

كل البيانات والمفاتيح هنا وهمية للاختبار فقط.
"""
import gzip
import hashlib
import importlib.util
import io
import json
import os
import sys
import tarfile
from datetime import datetime, timedelta, timezone

import pytest

SCRIPTS = os.path.join(os.path.dirname(__file__), '..', 'scripts')
sys.path.insert(0, os.path.abspath(SCRIPTS))


def _load(name):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(SCRIPTS, f'{name}.py'))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


backup = _load('backup_weekly')
restore = _load('restore_backup')

DUMMY_KEY = 'ab' * 32
DUMMY_TOMBSTONE_KEY = 'cd' * 32
ENV = {
    'DATABASE_URL': 'postgresql://user:dummy-pass@db.example.test:5432/sahty',
    'SAHTY_BACKUP_KEY_HEX': DUMMY_KEY,
    'B2_ENDPOINT_URL': 'https://s3.example.test',
    'B2_REGION': 'eu-central-003',
    'B2_BACKUP_BUCKET_NAME': 'sahty-backup-test',
    'B2_BACKUP_KEY_ID': 'dummy-id',
    'B2_BACKUP_APPLICATION_KEY': 'dummy-secret',
}


class FakeS3:
    """B2/S3 وهمي: pagination صفحتين، metadata، حذف مسجل."""

    def __init__(self, page_size=2):
        self.objects = {}  # key -> {body, metadata, last_modified}
        self.page_size = page_size
        self.deleted = []
        self._clock = datetime(2026, 12, 1, tzinfo=timezone.utc)

    def _tick(self):
        self._clock += timedelta(days=7)
        return self._clock

    def seed(self, key, body=b'x', sha=None, when=None):
        self.objects[key] = {
            'body': body,
            'metadata': {'sha256': sha} if sha else {},
            'last_modified': when or self._tick(),
        }

    def put_object(self, Bucket, Key, Body, ContentType=None,
                   Metadata=None):
        self.objects[Key] = {'body': Body,
                             'metadata': Metadata or {},
                             'last_modified': self._tick()}

    def get_object(self, Bucket, Key):
        return {'Body': io.BytesIO(self.objects[Key]['body'])}

    def head_object(self, Bucket, Key):
        obj = self.objects[Key]
        return {'ContentLength': len(obj['body']),
                'Metadata': obj['metadata']}

    def list_objects_v2(self, Bucket, Prefix, ContinuationToken=None):
        keys = sorted(k for k in self.objects if k.startswith(Prefix))
        start = int(ContinuationToken or 0)
        page = keys[start:start + self.page_size]
        truncated = start + self.page_size < len(keys)
        return {
            'Contents': [{'Key': k,
                          'LastModified':
                              self.objects[k]['last_modified']}
                         for k in page],
            'IsTruncated': truncated,
            'NextContinuationToken': str(start + self.page_size)
            if truncated else None,
        }

    def delete_object(self, Bucket, Key):
        self.deleted.append(Key)
        del self.objects[Key]


class FakeRunner:
    """يحاكي pg_dump/pg_dumpall/pg_restore ويسجل argv والبيئة."""

    def __init__(self, fail_tools=()):
        self.calls = []
        self.fail_tools = fail_tools

    def __call__(self, argv, capture_output=True, text=True,
                 timeout=None, env=None):
        self.calls.append({'argv': argv, 'env': env or {}})

        class Result:
            returncode = 1 if argv[0] in self.fail_tools else 0
            stdout = (
                '; TOC\n'
                '1; 2615 2200 SCHEMA - public postgres\n'
                '2; 1259 16384 TABLE public users postgres\n'
                '3; 0 0 TABLE DATA public users postgres\n'
                '4; 0 0 TABLE DATA auth users supabase_auth_admin\n'
                '5; 1259 16400 TABLE auth users supabase_auth_admin\n'
                '6; 1259 16500 TABLE storage objects postgres\n'
                '7; 3079 16600 EXTENSION - pg_trgm postgres\n'
                '8; 0 0 ACL public users postgres\n'
            ) if '--list' in argv else ''
            stderr = ''
        if Result.returncode == 0 and '--file' in argv:
            path = argv[argv.index('--file') + 1]
            with open(path, 'wb') as fh:
                fh.write(b'dummy-dump-bytes')
        return Result()


def _manifest_ok(_url):
    return [{'record_id': '1', 'size_bytes': 10, 'sha256': 'a' * 64,
             'content_type': 'application/pdf', 'b2_status': 'stored'}]


def _seed_verified(s3, count, start_day=1):
    keys = []
    for i in range(count):
        key = f'weekly/old{i}.bin'
        body = f'old-backup-{i}'.encode()
        s3.seed(key, body=body,
                sha=hashlib.sha256(body).hexdigest(),
                when=datetime(2026, 11, start_day + i,
                              tzinfo=timezone.utc))
        keys.append(key)
    return keys


# --- بيئة ومفاتيح -------------------------------------------------

def test_missing_env_stops_without_claim():
    with pytest.raises(backup.BackupError, match='missing_env'):
        backup.run_backup(env={}, s3=FakeS3(), runner=FakeRunner(),
                          manifest_fn=_manifest_ok)
    with pytest.raises(backup.BackupError, match='missing_env'):
        restore.run_restore(env={}, s3=FakeS3())


def test_bad_key_rejected():
    env = {**ENV, 'SAHTY_BACKUP_KEY_HEX': 'not-hex'}
    with pytest.raises(backup.BackupError, match='not_hex'):
        backup.run_backup(env=env, s3=FakeS3(), runner=FakeRunner(),
                          manifest_fn=_manifest_ok)
    env = {**ENV, 'SAHTY_BACKUP_KEY_HEX': 'ab' * 16}
    with pytest.raises(backup.BackupError, match='32_bytes'):
        backup.run_backup(env=env, s3=FakeS3(), runner=FakeRunner(),
                          manifest_fn=_manifest_ok)


def test_backup_bucket_must_differ_from_patient_bucket():
    env = {**ENV, 'B2_BUCKET_NAME': ENV['B2_BACKUP_BUCKET_NAME']}
    with pytest.raises(backup.BackupError, match='differ'):
        backup.run_backup(env=env, s3=FakeS3(), runner=FakeRunner(),
                          manifest_fn=_manifest_ok)


# --- كلمة السر لا في argv ------------------------------------------

def test_database_password_never_in_argv():
    args, extra_env = backup.pg_connection_parts(ENV['DATABASE_URL'])
    assert 'dummy-pass' not in ' '.join(args)
    assert ENV['DATABASE_URL'] not in args
    assert extra_env['PGPASSWORD'] == 'dummy-pass'
    assert '--host' in args and 'db.example.test' in args

    runner = FakeRunner()
    backup.run_backup(env=ENV, s3=FakeS3(), runner=runner,
                      manifest_fn=_manifest_ok)
    for call in runner.calls:
        assert 'dummy-pass' not in ' '.join(call['argv'])
        assert call['env'].get('PGPASSWORD') == 'dummy-pass'
        assert 'DATABASE_URL' not in call['env']


def test_invalid_database_url_rejected():
    with pytest.raises(backup.BackupError, match='invalid'):
        backup.pg_connection_parts('mysql://x/y')
    with pytest.raises(backup.BackupError, match='invalid'):
        backup.pg_connection_parts('')


# --- manifest ------------------------------------------------------

def test_manifest_failure_aborts_before_upload_or_delete():
    s3 = FakeS3()
    old = _seed_verified(s3, 3)

    def broken_manifest(_url):
        raise backup.BackupError('file_manifest_failed:RuntimeError')

    with pytest.raises(backup.BackupError, match='manifest'):
        backup.run_backup(env=ENV, s3=s3, runner=FakeRunner(),
                          manifest_fn=broken_manifest)
    assert s3.deleted == []
    assert sorted(s3.objects) == sorted(old)  # لا رفع جديد


def test_file_manifest_raises_instead_of_silent_empty():
    def bad_connect(_url):
        raise RuntimeError('connection refused (dummy)')

    with pytest.raises(backup.BackupError, match='file_manifest_failed'):
        backup.file_manifest(ENV['DATABASE_URL'], connect=bad_connect)


def test_pg_dump_failure_aborts():
    s3 = FakeS3()
    with pytest.raises(backup.BackupError, match='pg_dump_failed'):
        backup.run_backup(env=ENV, s3=s3,
                          runner=FakeRunner(fail_tools=('pg_dump',)),
                          manifest_fn=_manifest_ok)
    assert s3.objects == {}


# --- احتفاظ وpagination -------------------------------------------

def test_retention_keeps_two_verified_across_pages():
    s3 = FakeS3(page_size=2)  # 5 كائنات = 3 صفحات
    _seed_verified(s3, 4)
    report = backup.run_backup(env=ENV, s3=s3, runner=FakeRunner(),
                               manifest_fn=_manifest_ok)
    assert report['status'] == 'verified'
    assert report['retained_count'] == 2
    assert report['deleted_expired_count'] == 3
    assert len(s3.objects) == 2
    assert report['object_key'] in s3.objects


def test_unverified_objects_not_counted_and_not_deleted():
    s3 = FakeS3()
    _seed_verified(s3, 2)
    # كائن بلا SHA وكائن بـSHA فاسد: لا يُحسبان ولا يُحذفان
    s3.seed('weekly/junk1.bin', body=b'junk')
    s3.seed('weekly/junk2.bin', body=b'junk', sha='not-a-sha')
    report = backup.run_backup(env=ENV, s3=s3, runner=FakeRunner(),
                               manifest_fn=_manifest_ok)
    assert report['retained_count'] == 2
    assert report['unverified_count'] == 2
    assert 'weekly/junk1.bin' in s3.objects
    assert 'weekly/junk2.bin' in s3.objects
    # أقدم نسخة سليمة فقط حُذفت
    assert report['deleted_expired_count'] == 1


def test_readback_mismatch_keeps_old_backups():
    class CorruptingS3(FakeS3):
        def get_object(self, Bucket, Key):
            return {'Body': io.BytesIO(b'corrupted')}

    s3 = CorruptingS3()
    _seed_verified(s3, 3)
    with pytest.raises(backup.BackupError, match='upload_verify_failed'):
        backup.run_backup(env=ENV, s3=s3, runner=FakeRunner(),
                          manifest_fn=_manifest_ok)
    assert s3.deleted == []


# --- استعادة --------------------------------------------------------

def _make_backup_in(s3, env=ENV):
    report = backup.run_backup(env=env, s3=s3, runner=FakeRunner(),
                               manifest_fn=_manifest_ok)
    return report['object_key']


def test_restore_dry_run_verifies_without_writing():
    s3 = FakeS3()
    key = _make_backup_in(s3)
    runner = FakeRunner()
    report = restore.run_restore(env=ENV, s3=s3, runner=runner)
    assert report['status'] == 'dry_run_ok'
    assert report['object_key'] == key
    assert report['manifest_records'] == 1
    assert 'database.dump' in report['archive_members']
    assert report['applied'] is False
    assert runner.calls == []  # dry-run لا يشغل pg_restore


def test_restore_sha_mismatch_refused():
    s3 = FakeS3()
    key = _make_backup_in(s3)
    s3.objects[key]['body'] = b'tampered'
    with pytest.raises(backup.BackupError, match='sha256_mismatch'):
        restore.run_restore(env=ENV, s3=s3, runner=FakeRunner())


def test_restore_wrong_key_refused():
    s3 = FakeS3()
    _make_backup_in(s3)
    env = {**ENV, 'SAHTY_BACKUP_KEY_HEX': 'ef' * 32}
    with pytest.raises(backup.BackupError, match='decrypt_failed'):
        restore.run_restore(env=env, s3=s3, runner=FakeRunner())


def test_restore_no_verified_backup_refused():
    s3 = FakeS3()
    s3.seed('weekly/junk.bin', body=b'junk')  # بلا SHA
    with pytest.raises(backup.BackupError, match='no_verified'):
        restore.run_restore(env=ENV, s3=s3, runner=FakeRunner())


def test_restore_apply_requires_confirmation_flag():
    s3 = FakeS3()
    _make_backup_in(s3)
    env = {**ENV,
           'RESTORE_DATABASE_URL':
               'postgresql://u:p@localhost:5433/sahty_test'}
    with pytest.raises(backup.BackupError, match='confirm_separate'):
        restore.run_restore(env=env, s3=s3, runner=FakeRunner(),
                            apply=True, confirm_separate_db=False)


def test_restore_refuses_production_target():
    s3 = FakeS3()
    _make_backup_in(s3)
    # نفس هدف الإنتاج
    env = {**ENV, 'RESTORE_DATABASE_URL': ENV['DATABASE_URL']}
    with pytest.raises(backup.BackupError, match='production_refused'):
        restore.run_restore(env=env, s3=s3, runner=FakeRunner(),
                            apply=True, confirm_separate_db=True)
    # مضيف Supabase بلا تأكيد قاعدة اختبار منفصلة
    env = {**ENV,
           'RESTORE_DATABASE_URL':
               'postgresql://u:p@aws-0-eu.pooler.supabase.com:5432/'
               'postgres'}
    with pytest.raises(backup.BackupError, match='supabase'):
        restore.run_restore(env=env, s3=s3, runner=FakeRunner(),
                            apply=True, confirm_separate_db=True)


def test_restore_guard_supabase_pooler_refs():
    pooler = 'aws-0-eu-central-1.pooler.supabase.com:5432/postgres'
    prod = f'postgresql://postgres.{restore._PROD_PROJECT_REF}:p@{pooler}'
    test = f'postgresql://postgres.{restore._TEST_PROJECT_REF}:p@{pooler}'
    env = {**ENV, 'DATABASE_URL': prod, 'RESTORE_DATABASE_URL': test,
           'SAHTY_RESTORE_ALLOW_REMOTE_TEST_DB': '1'}
    assert restore.assert_separate_target(env) == test
    env['RESTORE_DATABASE_URL'] = prod
    with pytest.raises(backup.BackupError, match='production_refused'):
        restore.assert_separate_target(env)
    env['RESTORE_DATABASE_URL'] = \
        'postgresql://postgres.unknownref:p@' + pooler
    with pytest.raises(backup.BackupError, match='supabase'):
        restore.assert_separate_target(env)


def test_restore_guard_supabase_direct_refs():
    env = {**ENV, 'SAHTY_RESTORE_ALLOW_REMOTE_TEST_DB': '1',
           'RESTORE_DATABASE_URL':
               f'postgresql://postgres:p@db.{restore._TEST_PROJECT_REF}'
               '.supabase.co:5432/postgres'}
    assert restore.assert_separate_target(env)
    env['RESTORE_DATABASE_URL'] = \
        f'postgresql://postgres:p@db.{restore._PROD_PROJECT_REF}' \
        '.supabase.co:5432/postgres'
    with pytest.raises(backup.BackupError, match='production_refused'):
        restore.assert_separate_target(env)


def test_restore_apply_to_separate_db_password_not_in_argv():
    s3 = FakeS3()
    _make_backup_in(s3)
    runner = FakeRunner()
    env = {**ENV,
           'RESTORE_DATABASE_URL':
               'postgresql://u:restore-pass@localhost:5433/sahty_test'}
    report = restore.run_restore(env=env, s3=s3, runner=runner,
                                 apply=True, confirm_separate_db=True)
    assert report['status'] == 'restored_to_separate_db'
    assert report['toc_kept'] == 4  # public table+data, auth data, ext
    assert report['toc_excluded'] == 4  # schema, auth/storage DDL, ACL
    assert len(runner.calls) == 2
    assert '--list' in runner.calls[0]['argv']
    call = runner.calls[1]
    assert call['argv'][0] == 'pg_restore'
    assert '--use-list' in call['argv']
    assert '--no-privileges' in call['argv']
    assert 'restore-pass' not in ' '.join(call['argv'])
    assert call['env'].get('PGPASSWORD') == 'restore-pass'


def test_filter_restore_toc_keeps_public_and_auth_data_only():
    toc = (
        '; header\n'
        '1; 2615 2200 SCHEMA - auth supabase_auth_admin\n'
        '2; 1259 1 TABLE public doctors postgres\n'
        '3; 0 0 POLICY public doctors doctors_read postgres\n'
        '4; 0 0 TABLE DATA auth identities supabase_auth_admin\n'
        '5; 0 0 SEQUENCE SET auth refresh_tokens_id_seq '
        'supabase_auth_admin\n'
        '6; 1259 2 TABLE realtime messages postgres\n'
        '7; 0 0 COMMENT - SCHEMA public postgres\n'
        '8; 3079 3 EXTENSION - pgcrypto postgres\n'
        '9; 0 0 FK CONSTRAINT public appointments fk_doctor postgres\n'
    )
    filtered, kept, excluded = restore.filter_restore_toc(toc)
    assert (kept, excluded) == (6, 3)
    assert 'TABLE realtime' not in filtered
    assert 'SCHEMA - auth' not in filtered
    assert 'POLICY public' in filtered


def test_filter_restore_toc_orders_auth_users_before_dependents():
    toc = (
        '1; 0 0 TABLE DATA auth identities supabase_auth_admin\n'
        '2; 0 0 TABLE DATA auth refresh_tokens supabase_auth_admin\n'
        '3; 1259 1 TABLE public doctors postgres\n'
        '4; 0 0 TABLE DATA auth users supabase_auth_admin\n'
        '5; 0 0 TABLE DATA auth sessions supabase_auth_admin\n'
        '6; 0 0 TABLE DATA auth unknown_table supabase_auth_admin\n'
        '7; 0 0 TABLE DATA auth schema_migrations supabase_auth_admin\n'
        '8; 0 0 TABLE DATA auth instances supabase_auth_admin\n'
        '9; 0 0 TABLE DATA auth audit_log_entries supabase_auth_admin\n'
    )
    filtered, kept, excluded = restore.filter_restore_toc(toc)
    # جداول نظام auth غير القابلة للكتابة والمجهول مستبعدة
    assert (kept, excluded) == (5, 4)
    names = [ln.split('TABLE DATA auth ')[1].split()[0]
             for ln in filtered.splitlines() if 'TABLE DATA auth' in ln]
    assert names == ['users', 'identities', 'sessions',
                     'refresh_tokens']
    assert 'schema_migrations' not in filtered
    # مواضع auth لا تتغير بالنسبة لبقية الأسطر
    assert 'TABLE public doctors' in filtered.splitlines()[2]


def test_sanitize_pg_error_redacts_secrets_and_urls():
    env = {**ENV, 'RESTORE_DATABASE_URL':
           'postgresql://postgres.ref:topsecret@pooler.example:5432/postgres'}
    text = ('pg_restore: error: connection to '
            'postgresql://postgres.ref:topsecret@pooler.example failed\n'
            'password=topsecret token=abc123\n'
            'DETAIL: relation "users" already exists')
    cleaned = restore.sanitize_pg_error(text, env)
    assert 'topsecret' not in cleaned
    assert 'abc123' not in cleaned
    assert 'postgresql://' not in cleaned
    assert 'already exists' in cleaned


# --- Tombstones -----------------------------------------------------

def _seed_tombstone(s3, account_id):
    fernet, raw = backup._fernet_from_hex(
        DUMMY_TOMBSTONE_KEY, name='tombstone_key')
    import hashlib as _h
    import hmac as _hmac
    digest = _hmac.new(raw, f'sahty-tombstone:{account_id}'.encode(),
                       _h.sha256).hexdigest()
    token = fernet.encrypt(json.dumps(
        {'account_id': account_id,
         'purged_at': '2026-12-01T00:00:00Z'}).encode())
    s3.seed(f'tombstones/{digest}.bin', body=token)


def test_tombstone_dry_run_counts_without_printing_ids():
    s3 = FakeS3()
    _make_backup_in(s3)
    _seed_tombstone(s3, 424242)
    _seed_tombstone(s3, 515151)
    env = {**ENV, 'SAHTY_TOMBSTONE_KEY_HEX': DUMMY_TOMBSTONE_KEY}
    report = restore.run_restore(env=env, s3=s3, runner=FakeRunner())
    assert report['tombstone_count'] == 2
    assert report['tombstone_note'] == 'tombstones_decrypted'
    assert report['applied'] is False
    assert '424242' not in json.dumps(report)
    assert '515151' not in json.dumps(report)


def test_tombstones_present_without_key_reported_not_ignored():
    s3 = FakeS3()
    _make_backup_in(s3)
    _seed_tombstone(s3, 424242)
    report = restore.run_restore(env=ENV, s3=s3, runner=FakeRunner())
    assert 'key_missing' in report['tombstone_note']
    assert report['tombstone_count'] == 0


def test_tombstone_plan_checks_target_presence_by_count():
    class FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, _sql, _params):
            pass

        def fetchone(self):
            return (1,)

    class FakeConn:
        def cursor(self):
            return FakeCursor()

        def close(self):
            pass

    plan = restore.tombstone_plan(
        [424242, 515151], 'tombstones_decrypted',
        target_url='postgresql://u:p@localhost/test',
        connect=lambda _url: FakeConn())
    assert plan['tombstoned_accounts_present_in_target'] == 1
    assert plan['applied'] is False


def test_backup_archive_round_trip_contents():
    s3 = FakeS3()
    key = _make_backup_in(s3)
    fernet, _ = backup._fernet_from_hex(DUMMY_KEY)
    opened = restore.download_and_open(
        s3, ENV['B2_BACKUP_BUCKET_NAME'], key, fernet)
    assert opened['members']['database.dump'] == b'dummy-dump-bytes'
    manifest = opened['manifest']
    assert manifest['file_manifest'][0]['record_id'] == '1'
    # لا هوية في manifest
    assert 'email' not in json.dumps(manifest)
    # الأرشيف gzip+tar فعلًا بعد فك التشفير
    raw = gzip.decompress(fernet.decrypt(s3.objects[key]['body']))
    with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
        assert 'manifest.json' in tar.getnames()
