#!/usr/bin/env python3
"""استعادة نسخة أسبوعية مشفرة — تجريبي افتراضيًا، لا إنتاج أبدًا.

الوضع الافتراضي (dry-run): يختار أحدث نسخة سليمة (أو --object-key)،
ينزّلها من bucket النسخ المنفصل، يتحقق SHA-256 مقابل metadata،
يفك التشفير والضغط، يقرأ manifest، ويفك Tombstones (إن توفر
مفتاحها) ويطبع خطة تطبيقها — بلا كتابة أي شيء وبلا طباعة أي
معرف حساب أو سر.

--apply: يستعيد فعليًا بـpg_restore إلى RESTORE_DATABASE_URL فقط،
ويرفض أي هدف يبدو إنتاجيًا:
- نفس host+dbname الخاص بـDATABASE_URL إن وُجد في البيئة،
- مضيف Supabase (supabase.co / pooler.supabase.com) ما لم يؤكد
  المشغّل صراحة SAHTY_RESTORE_ALLOW_REMOTE_TEST_DB=1 لقاعدة
  اختبار منفصلة فعلًا،
- بلا --confirm-separate-db لا تنفيذ.
كلمة سر الهدف عبر PGPASSWORD فقط، لا في argv.

Tombstones: تُقرأ من bucket النسخ المنفصل نفسه (tombstones/) —
لا bucket المرضى. الخطة تعدّها وتتحقق (عند توفر هدف) من وجود
حساباتها في جدول users، لكن حذف/إخفاء تلك الحسابات خطوة لاحقة
موثقة في docs/protection-runbook.md تتم قبل فتح الموقع وبمراجعة
المشغّل — هذا السكربت لا يدّعي تطبيقها ولا يفتح موقعًا.

بيئة (قيمها لا تُطبع أبدًا):
  SAHTY_BACKUP_KEY_HEX (مدير كلمات المرور)
  B2_ENDPOINT_URL, B2_REGION, B2_BACKUP_BUCKET_NAME,
  B2_BACKUP_KEY_ID, B2_BACKUP_APPLICATION_KEY
اختياري: SAHTY_TOMBSTONE_KEY_HEX, RESTORE_DATABASE_URL,
  DATABASE_URL (للمقارنة والرفض فقط — لا يُكتب إليه أبدًا)
"""
import argparse
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from backup_weekly import (  # noqa: E402
    BackupError, _b2_client, _fernet_from_hex, _run_pg_tool,
    list_all_objects, pg_connection_parts, split_verified)

REQUIRED_ENV = ('SAHTY_BACKUP_KEY_HEX', 'B2_ENDPOINT_URL',
                'B2_BACKUP_BUCKET_NAME', 'B2_BACKUP_KEY_ID',
                'B2_BACKUP_APPLICATION_KEY')
_PROD_HOST_SUFFIXES = ('.supabase.co', '.pooler.supabase.com',
                       'pooler.supabase.com')


def check_env(env):
    missing = [name for name in REQUIRED_ENV if not env.get(name)]
    if missing:
        raise BackupError('missing_env:' + ','.join(missing))
    patient_bucket = (env.get('B2_BUCKET_NAME') or '').strip()
    if patient_bucket and \
            patient_bucket == env['B2_BACKUP_BUCKET_NAME'].strip():
        raise BackupError('backup_bucket_must_differ_from_patient_bucket')


def pick_backup(s3, bucket, object_key=None):
    """أحدث نسخة سليمة، أو مفتاح محدد يتحقق من سلامته لاحقًا."""
    if object_key:
        return object_key
    objects = list_all_objects(s3, bucket, 'weekly/')
    verified, _unverified = split_verified(s3, bucket, objects)
    if not verified:
        raise BackupError('no_verified_backup_found')
    return verified[0]['Key']


def download_and_open(s3, bucket, key, fernet):
    """تنزيل + SHA مقابل metadata + فك تشفير/ضغط + قراءة tar."""
    head = s3.head_object(Bucket=bucket, Key=key)
    expected_sha = (head.get('Metadata') or {}).get('sha256') or ''
    body = s3.get_object(Bucket=bucket, Key=key)['Body'].read()
    actual_sha = hashlib.sha256(body).hexdigest()
    if not expected_sha or actual_sha != expected_sha:
        raise BackupError('backup_sha256_mismatch_refusing_restore')
    try:
        tar_bytes = gzip.decompress(fernet.decrypt(body))
    except Exception as exc:
        raise BackupError('backup_decrypt_failed') from exc
    members = {}
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode='r') as tar:
        for member in tar.getmembers():
            if member.isfile():
                members[member.name] = tar.extractfile(member).read()
    if 'database.dump' not in members or not members['database.dump']:
        raise BackupError('backup_missing_database_dump')
    manifest = {}
    if 'manifest.json' in members:
        try:
            manifest = json.loads(members['manifest.json'])
        except ValueError as exc:
            raise BackupError('backup_manifest_invalid') from exc
    return {'object_key': key, 'sha256': actual_sha,
            'size_bytes': len(body), 'members': members,
            'manifest': manifest}


def read_tombstones(s3, bucket, env):
    """يفك Tombstones من bucket النسخ المنفصل. بلا مفتاح: خطة فقط.

    يعيد (account_ids, note) — المعرفات للاستخدام الداخلي فقط
    ولا تُطبع في أي تقرير.
    """
    objects = list_all_objects(s3, bucket, 'tombstones/')
    if not objects:
        return [], 'no_tombstones_found'
    key_hex = env.get('SAHTY_TOMBSTONE_KEY_HEX')
    if not key_hex:
        return [], ('tombstones_present_but_key_missing:'
                    f'{len(objects)}')
    fernet, _ = _fernet_from_hex(key_hex, name='tombstone_key')
    account_ids = []
    for obj in objects:
        body = s3.get_object(Bucket=bucket,
                             Key=obj['Key'])['Body'].read()
        try:
            payload = json.loads(fernet.decrypt(body))
        except Exception as exc:
            raise BackupError('tombstone_decrypt_failed') from exc
        if payload.get('account_id') is None:
            raise BackupError('tombstone_missing_account_id')
        account_ids.append(payload['account_id'])
    return account_ids, 'tombstones_decrypted'


_PROD_PROJECT_REF = 'chxftftteydrkdosyyyv'
_TEST_PROJECT_REF = 'oehuiguemketsswsuhlk'


def _identity(database_url):
    from urllib.parse import unquote, urlparse
    parsed = urlparse(database_url or '')
    return ((parsed.hostname or '').lower(),
            parsed.path.strip('/').lower(),
            unquote(parsed.username or '').lower())


def _supabase_project_ref(database_url):
    """مرجع مشروع Supabase من pooler username أو المضيف المباشر."""
    host, _dbname, username = _identity(database_url)
    if host.endswith('pooler.supabase.com') and \
            username.startswith('postgres.'):
        return username.split('.', 1)[1]
    if host.startswith('db.') and host.endswith('.supabase.co'):
        return host[3:-len('.supabase.co')]
    return None


def assert_separate_target(env):
    """يرفض أي هدف استعادة يبدو إنتاجيًا. يعيد URL الهدف."""
    target = env.get('RESTORE_DATABASE_URL')
    if not target:
        raise BackupError('missing_env:RESTORE_DATABASE_URL')
    # تحقق الصيغة (ويرفض الروابط الناقصة) بلا كشف كلمة السر
    pg_connection_parts(target)
    host, _dbname, _username = _identity(target)
    target_ref = _supabase_project_ref(target)
    if target_ref == _PROD_PROJECT_REF:
        raise BackupError('restore_target_is_production_refused')
    if host.endswith(_PROD_HOST_SUFFIXES):
        if target_ref != _TEST_PROJECT_REF:
            raise BackupError(
                'restore_target_looks_like_supabase_production_refused')
        if env.get('SAHTY_RESTORE_ALLOW_REMOTE_TEST_DB') != '1':
            raise BackupError(
                'restore_target_looks_like_supabase_production_refused')
        return target
    prod_url = env.get('DATABASE_URL')
    if prod_url and _identity(prod_url) == _identity(target):
        raise BackupError('restore_target_is_production_refused')
    return target


_TOC_TYPES = (
    'MATERIALIZED VIEW DATA', 'TEXT SEARCH CONFIGURATION',
    'TEXT SEARCH DICTIONARY', 'TEXT SEARCH PARSER',
    'TEXT SEARCH TEMPLATE', 'FOREIGN DATA WRAPPER', 'EVENT TRIGGER',
    'FK CONSTRAINT', 'INDEX ATTACH', 'MATERIALIZED VIEW',
    'SEQUENCE SET', 'TABLE DATA', 'ACCESS METHOD', 'OPERATOR CLASS',
    'OPERATOR FAMILY', 'ROW SECURITY', 'FOREIGN TABLE',
    'USER MAPPING', 'PUBLICATION TABLE', 'DATABASE PROPERTIES',
)
_TOC_EXCLUDE_TYPES = {'SCHEMA', 'ACL', 'COMMENT', 'PUBLICATION',
                      'SUBSCRIPTION', 'EVENT TRIGGER', 'DATABASE',
                      'ENCODING', 'STDSTRINGS', 'SEARCHPATH'}


def filter_restore_toc(toc_text):
    """يرشح TOC لهدف Supabase اختبار موجود أصلًا.

    يحتفظ بـpublic كاملًا (DDL+بيانات+policies)، وبيانات auth فقط
    (جداولها موجودة في مشروع الاختبار)، وEXTENSION (pg_dump يكتبها
    IF NOT EXISTS). يستبعد DDL schemas النظام (auth/storage/realtime/
    vault/extensions/cron...) وACL/COMMENT حتى لا يتعارض مع الموجود.
    يعيد (نص القائمة المرشحة، عدد المحفوظ، عدد المستبعد).
    """
    kept, excluded = [], 0
    for line in (toc_text or '').splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(';'):
            kept.append(line)
            continue
        match = re.match(r'^\d+;\s+\d+\s+\d+\s+(.+)$', stripped)
        if not match:
            excluded += 1
            continue
        rest = match.group(1)
        toc_type, remainder = None, ''
        for candidate in _TOC_TYPES:
            if rest == candidate or rest.startswith(candidate + ' '):
                toc_type, remainder = candidate, rest[len(candidate):].strip()
                break
        if toc_type is None:
            parts = rest.split(None, 1)
            toc_type = parts[0]
            remainder = parts[1] if len(parts) > 1 else ''
        schema = remainder.split(None, 1)[0] if remainder else '-'
        # بيانات auth بقائمة سماح فقط: جداول نظام Supabase مثل
        # schema_migrations/instances/audit_log_entries مملوكة
        # لـsupabase_auth_admin وغير قابلة كتابة بدور postgres عبر
        # pooler، فإدخالها يفشل COPY. نبقي بيانات المستخدم فقط.
        _AUTH_DATA_ALLOW = (
            'users', 'identities', 'sessions', 'refresh_tokens',
            'mfa_factors', 'mfa_challenges', 'mfa_amr_claims',
            'flow_state', 'one_time_tokens',
        )
        keep = False
        if toc_type == 'EXTENSION':
            keep = True
        elif toc_type not in _TOC_EXCLUDE_TYPES:
            if schema == 'public':
                keep = True
            elif schema == 'auth' and toc_type in (
                    'TABLE DATA', 'SEQUENCE SET'):
                obj = remainder.split(None, 1)[1].split(None, 1)[0] \
                    if len(remainder.split(None, 1)) > 1 else ''
                if toc_type == 'SEQUENCE SET':
                    obj = re.sub(r'_(id_)?seq$', '', obj)
                keep = obj in _AUTH_DATA_ALLOW
        if keep:
            kept.append(line)
        else:
            excluded += 1
    # جداول auth موجودة بقيودها في مشروع الاختبار، وترتيب dump قد
    # يضع identities قبل users فيفشل COPY على FK. نعيد ترتيب أسطر
    # TABLE DATA auth فقط داخل مواضعها: users أولًا ثم التوابع
    # المعروفة، والمجهول بعدها بترتيبه الأصلي (sort ثابت).
    _AUTH_DATA_ORDER = (
        'users', 'identities', 'sessions', 'refresh_tokens',
        'mfa_factors', 'mfa_challenges', 'mfa_amr_claims',
        'flow_state', 'one_time_tokens',
    )

    def _auth_data_rank(line):
        match = re.match(
            r'^\d+;\s+\d+\s+\d+\s+TABLE DATA auth (\S+)', line.strip())
        if not match:
            return None
        name = match.group(1)
        return (_AUTH_DATA_ORDER.index(name)
                if name in _AUTH_DATA_ORDER else len(_AUTH_DATA_ORDER))

    slots = [i for i, ln in enumerate(kept)
             if _auth_data_rank(ln) is not None]
    ordered = sorted((kept[i] for i in slots), key=_auth_data_rank)
    for slot, line in zip(slots, ordered):
        kept[slot] = line
    kept_count = sum(1 for ln in kept
                     if ln.strip() and not ln.strip().startswith(';'))
    return '\n'.join(kept) + '\n', kept_count, excluded


def sanitize_pg_error(text, env=None):
    """ينقي stderr: لا URL/كلمة سر/token، أسطر محدودة فقط."""
    cleaned = text or ''
    secrets = []
    for name, value in (env or {}).items():
        if value and any(mark in name.upper() for mark in
                         ('PASSWORD', 'SECRET', 'KEY', 'TOKEN', 'URL')):
            secrets.append(str(value))
            from urllib.parse import unquote, urlparse
            try:
                password = urlparse(str(value)).password
            except ValueError:
                password = None
            if password:
                secrets.append(unquote(password))
    for secret in sorted(set(secrets), key=len, reverse=True):
        if len(secret) >= 4:
            cleaned = cleaned.replace(secret, '[redacted]')
    cleaned = re.sub(r'\b\w+://\S+', '[redacted-url]', cleaned)
    cleaned = re.sub(r'(?i)\b(password|pgpassword|token|secret|api[_-]?key)'
                     r'\s*[:=]\s*\S+', r'\1=[redacted]', cleaned)
    cleaned = re.sub(r'\b[0-9a-f]{32,}\b', '[redacted]', cleaned,
                     flags=re.IGNORECASE)
    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    return ' | '.join(lines[:8])[:500]


def tombstone_plan(account_ids, note, target_url=None, connect=None):
    """خطة تطبيق Tombstones بعد الاستعادة — عدّ وتحقق وجود فقط."""
    plan = {
        'tombstone_note': note,
        'tombstone_count': len(account_ids),
        'apply_steps': [
            'restore_db_to_separate_target',
            'apply_tombstones_delete_or_anonymize_those_accounts',
            'verify_no_tombstoned_account_can_sign_in',
            'verify_file_manifest_against_patient_bucket',
            'only_then_consider_opening_site',
        ],
        'applied': False,
    }
    if account_ids and target_url:
        try:
            if connect is None:
                import psycopg2
                connect = psycopg2.connect
            conn = connect(target_url)
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        'SELECT count(*) FROM users '
                        'WHERE id = ANY(%s)', (list(account_ids),))
                    plan['tombstoned_accounts_present_in_target'] = \
                        cur.fetchone()[0]
            finally:
                conn.close()
        except Exception as exc:
            plan['target_check_failed'] = type(exc).__name__
    return plan


def run_restore(env=None, s3=None, runner=None, apply=False,
                confirm_separate_db=False, object_key=None,
                connect=None):
    """dry-run افتراضيًا؛ apply يستعيد لقاعدة منفصلة فقط."""
    env = os.environ if env is None else env
    runner = subprocess.run if runner is None else runner
    check_env(env)
    fernet, _ = _fernet_from_hex(env['SAHTY_BACKUP_KEY_HEX'])
    s3 = s3 if s3 is not None else _b2_client(env)
    bucket = env['B2_BACKUP_BUCKET_NAME']

    key = pick_backup(s3, bucket, object_key)
    opened = download_and_open(s3, bucket, key, fernet)
    account_ids, tombstone_note = read_tombstones(s3, bucket, env)
    manifest = opened['manifest']

    report = {
        'status': 'dry_run_ok',
        'object_key': opened['object_key'],
        'sha256': opened['sha256'],
        'size_bytes': opened['size_bytes'],
        'backup_created_at': manifest.get('created_at'),
        'roles': manifest.get('roles'),
        'manifest_records': len(manifest.get('file_manifest') or []),
        'archive_members': sorted(opened['members']),
        **tombstone_plan(account_ids, tombstone_note),
    }
    if not apply:
        return report
    if not confirm_separate_db:
        raise BackupError('apply_requires_confirm_separate_db_flag')
    target = assert_separate_target(env)
    with tempfile.TemporaryDirectory() as tmp:
        dump_path = os.path.join(tmp, 'database.dump')
        with open(dump_path, 'wb') as fh:
            fh.write(opened['members']['database.dump'])
        listing = runner(['pg_restore', '--list', dump_path],
                         capture_output=True, text=True, timeout=300)
        if listing.returncode != 0:
            raise BackupError('pg_restore_list_failed:'
                              + sanitize_pg_error(listing.stderr, env))
        toc_text, toc_kept, toc_excluded = filter_restore_toc(
            listing.stdout)
        if toc_kept == 0:
            raise BackupError('pg_restore_toc_empty_after_filter')
        toc_path = os.path.join(tmp, 'restore.list')
        with open(toc_path, 'w', encoding='utf-8') as fh:
            fh.write(toc_text)
        report['toc_kept'] = toc_kept
        report['toc_excluded'] = toc_excluded
        result = _run_pg_tool(
            'pg_restore',
            ['--no-owner', '--no-privileges', '--exit-on-error',
             '--single-transaction', '--use-list', toc_path, dump_path],
            target, runner, timeout=1800)
        if result.returncode != 0:
            raise BackupError('pg_restore_failed:'
                              + sanitize_pg_error(result.stderr, env))
    report['status'] = 'restored_to_separate_db'
    # بعد الاستعادة: تحقق وجود حسابات Tombstone في الهدف (عدّ فقط)
    report.update(tombstone_plan(account_ids, tombstone_note,
                                 target_url=target, connect=connect))
    report['next'] = ('apply tombstones and verify before any '
                      'site opening — see protection-runbook.md')
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Saheaty encrypted backup restore (dry-run default)')
    parser.add_argument('--apply', action='store_true',
                        help='restore into RESTORE_DATABASE_URL '
                             '(separate test DB only)')
    parser.add_argument('--confirm-separate-db', action='store_true',
                        help='confirm target is a separate empty DB')
    parser.add_argument('--object-key', default=None,
                        help='specific weekly/<key>.bin to restore')
    args = parser.parse_args(argv)
    try:
        report = run_restore(apply=args.apply,
                             confirm_separate_db=args.confirm_separate_db,
                             object_key=args.object_key)
    except BackupError as exc:
        print(json.dumps({'status': 'failed', 'error': str(exc)}))
        return 1
    print(json.dumps(report))
    return 0


if __name__ == '__main__':
    sys.exit(main())
