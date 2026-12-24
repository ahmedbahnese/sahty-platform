#!/usr/bin/env python3
"""نسخة أسبوعية واحدة، آخر نسختين سليمتين فقط، B2 خاص منفصل.

pg_dump كامل (schema/data/علاقات/فهارس/قيود/functions/triggers/
views/enums/RLS) + manifest ملفات بلا هوية، ضغط gzip ثم تشفير
Fernet بمفتاح مستقل من بيئة المشغّل (مدير كلمات مرور — لا GitHub
ولا Vercel ولا بجوار النسخة)، SHA-256 وتحقق فك تشفير وضغط وقراءة
راجعة من B2 قبل اعتماد النسخة أو حذف أي قديم. يُشغّل خارج Vercel
(جهاز أحمد/مجدول موثوق) أسبوعيًا؛ بلا مفتاح أو صلاحية DB أو
manifest سليم يتوقف بلا ادعاء نسخة وبلا حذف أي شيء.

ضمانات السلامة:
- كلمة سر DB لا تظهر في argv أبدًا: تُمرر عبر PGPASSWORD فقط،
  وباقي الاتصال (host/port/user/dbname) وسائط منفصلة.
- فشل manifest = فشل النسخة كلها (لا نسخة ناقصة صامتة).
- الاحتفاظ يحسب النسخ «السليمة» فقط: كائن weekly/ له SHA-256
  صالح في metadata. غير السليم لا يُحسب ولا يُحذف تلقائيًا —
  يُبلَّغ عنه في التقرير لمراجعة المشغّل.
- سرد B2 بـpagination كاملة؛ حذف الأقدم من نسختين سليمتين فقط
  وبعد نجاح الجديد وقراءته الراجعة.
- يرفض العمل إن كان bucket النسخ هو نفسه bucket ملفات المرضى.

بيئة مطلوبة (قيمها لا تُطبع أبدًا):
  DATABASE_URL (اتصال مباشر/session pooler منفذ 5432)
  SAHTY_BACKUP_KEY_HEX (32 بايت hex، من مدير كلمات المرور)
  B2_ENDPOINT_URL, B2_REGION
  B2_BACKUP_BUCKET_NAME (منفصل عن bucket المرضى)
  B2_BACKUP_KEY_ID, B2_BACKUP_APPLICATION_KEY (مقيد بالbucket)
اختياري: B2_BUCKET_NAME — إن وُجد وطابق bucket النسخ رُفض العمل.
"""
import base64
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
import uuid
from datetime import datetime, timezone
from urllib.parse import parse_qs, unquote, urlparse

REQUIRED_ENV = ('DATABASE_URL', 'SAHTY_BACKUP_KEY_HEX',
                'B2_ENDPOINT_URL', 'B2_BACKUP_BUCKET_NAME',
                'B2_BACKUP_KEY_ID', 'B2_BACKUP_APPLICATION_KEY')
_SHA256_RE = re.compile(r'^[0-9a-f]{64}$')


class BackupError(Exception):
    """فشل صريح بلا أسرار — رسالته آمنة للطباعة في التقرير."""


def _fernet_from_hex(key_hex, name='backup_key'):
    try:
        raw_key = bytes.fromhex((key_hex or '').strip())
    except ValueError:
        raise BackupError(f'{name}_not_hex')
    if len(raw_key) != 32:
        raise BackupError(f'{name}_must_be_32_bytes')
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(raw_key)), raw_key


def pg_connection_parts(database_url):
    """يفكك DATABASE_URL لوسائط آمنة + بيئة كلمة السر.

    يعيد (args, extra_env): args فيها host/port/user/dbname فقط،
    وكلمة السر في PGPASSWORD داخل extra_env — لا تظهر في argv
    (قائمة العمليات) أبدًا.
    """
    parsed = urlparse(database_url or '')
    if parsed.scheme not in ('postgres', 'postgresql') \
            or not parsed.hostname or not parsed.path.strip('/'):
        raise BackupError('database_url_invalid')
    args = ['--host', parsed.hostname,
            '--port', str(parsed.port or 5432)]
    if parsed.username:
        args += ['--username', unquote(parsed.username)]
    args += ['--dbname', unquote(parsed.path.strip('/'))]
    extra_env = {}
    if parsed.password:
        extra_env['PGPASSWORD'] = unquote(parsed.password)
    sslmode = parse_qs(parsed.query).get('sslmode', [None])[0]
    if sslmode:
        extra_env['PGSSLMODE'] = sslmode
    return args, extra_env


def _run_pg_tool(tool, extra_args, database_url, runner, timeout):
    conn_args, extra_env = pg_connection_parts(database_url)
    env = {**os.environ, **extra_env}
    env.pop('DATABASE_URL', None)
    return runner([tool, *extra_args, *conn_args],
                  capture_output=True, text=True, timeout=timeout,
                  env=env)


def file_manifest(database_url, connect=None):
    """معرف سجل وحجم وSHA ونوع وحالة B2 — بلا هوية.

    أي فشل يرفع BackupError: نسخة بلا manifest موثوق لا تُعتمد
    ولا تحل محل نسخة سابقة.
    """
    try:
        if connect is None:
            import psycopg2
            connect = psycopg2.connect
        conn = connect(database_url)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    'SELECT id, size_bytes, sha256, content_type, '
                    'status FROM medical_documents')
                rows = cur.fetchall()
        finally:
            conn.close()
    except BackupError:
        raise
    except Exception as exc:
        raise BackupError(
            f'file_manifest_failed:{type(exc).__name__}') from exc
    return [{'record_id': str(r[0]), 'size_bytes': r[1],
             'sha256': r[2], 'content_type': r[3],
             'b2_status': r[4]} for r in rows]


def list_all_objects(s3, bucket, prefix):
    """سرد كامل بـpagination — لا افتراض صفحة واحدة."""
    objects, token = [], None
    while True:
        kwargs = {'Bucket': bucket, 'Prefix': prefix}
        if token:
            kwargs['ContinuationToken'] = token
        page = s3.list_objects_v2(**kwargs)
        objects.extend(page.get('Contents', []))
        if not page.get('IsTruncated'):
            return objects
        token = page.get('NextContinuationToken')
        if not token:
            raise BackupError('b2_listing_truncated_without_token')


def split_verified(s3, bucket, objects):
    """يقسم كائنات weekly/ لسليمة (SHA صالح بالmetadata) وغيرها."""
    verified, unverified = [], []
    for obj in objects:
        try:
            head = s3.head_object(Bucket=bucket, Key=obj['Key'])
            sha = (head.get('Metadata') or {}).get('sha256') or ''
        except Exception:
            sha = ''
        target = verified if _SHA256_RE.match(sha) else unverified
        target.append(obj)
    verified.sort(key=lambda o: o['LastModified'], reverse=True)
    return verified, unverified


def apply_retention(s3, bucket, keep=2):
    """يبقي أحدث keep نسخ سليمة؛ يحذف السليمة الأقدم فقط.

    غير السليمة لا تُحسب ضمن الاحتفاظ ولا تُحذف — تُعاد للتبليغ.
    """
    objects = list_all_objects(s3, bucket, 'weekly/')
    verified, unverified = split_verified(s3, bucket, objects)
    retained, expired = verified[:keep], verified[keep:]
    for old in expired:
        s3.delete_object(Bucket=bucket, Key=old['Key'])
    return {'retained_count': len(retained),
            'deleted_expired_count': len(expired),
            'unverified_count': len(unverified),
            'unverified_keys': [o['Key'] for o in unverified]}


def _b2_client(env):
    import boto3
    return boto3.client(
        's3', endpoint_url=env['B2_ENDPOINT_URL'],
        region_name=env.get('B2_REGION'),
        aws_access_key_id=env['B2_BACKUP_KEY_ID'],
        aws_secret_access_key=env['B2_BACKUP_APPLICATION_KEY'])


def check_env(env):
    missing = [name for name in REQUIRED_ENV if not env.get(name)]
    if missing:
        raise BackupError('missing_env:' + ','.join(missing))
    patient_bucket = (env.get('B2_BUCKET_NAME') or '').strip()
    if patient_bucket and \
            patient_bucket == env['B2_BACKUP_BUCKET_NAME'].strip():
        raise BackupError('backup_bucket_must_differ_from_patient_bucket')


def run_backup(env=None, s3=None, runner=None, manifest_fn=None):
    """ينفذ نسخة واحدة ويعيد تقريرًا بلا أسرار. يرفع BackupError."""
    env = os.environ if env is None else env
    runner = subprocess.run if runner is None else runner
    check_env(env)
    fernet, _ = _fernet_from_hex(env['SAHTY_BACKUP_KEY_HEX'])
    started = datetime.now(timezone.utc)

    with tempfile.TemporaryDirectory() as tmp:
        dump_path = os.path.join(tmp, 'database.dump')
        result = _run_pg_tool(
            'pg_dump',
            ['--format=custom', '--no-owner', '--file', dump_path],
            env['DATABASE_URL'], runner, timeout=1800)
        if result.returncode != 0:
            raise BackupError('pg_dump_failed')
        if not os.path.isfile(dump_path) \
                or os.path.getsize(dump_path) == 0:
            raise BackupError('pg_dump_empty')
        roles_path = os.path.join(tmp, 'roles.sql')
        roles = _run_pg_tool(
            'pg_dumpall',
            ['--roles-only', '--no-role-passwords',
             '--file', roles_path],
            env['DATABASE_URL'], runner, timeout=300)
        roles_note = 'included_no_passwords' if roles.returncode == 0 \
            else 'roles_unavailable_insufficient_privilege'

        # فشل manifest يوقف كل شيء قبل أي رفع أو حذف
        manifest = (manifest_fn or file_manifest)(env['DATABASE_URL'])

        tar_buf = io.BytesIO()
        with tarfile.open(fileobj=tar_buf, mode='w') as tar:
            tar.add(dump_path, arcname='database.dump')
            if roles.returncode == 0:
                tar.add(roles_path, arcname='roles.sql')
            meta = json.dumps({
                'created_at': started.isoformat(),
                'roles': roles_note,
                'auth_note': ('auth.users داخل dump إن سمحت الصلاحية؛ '
                              'password hashes لا تُطبع ولا تُسجل، '
                              'ولا جلسات ولا مفاتيح خدمة بالنسخة'),
                'file_manifest': manifest,
            }).encode()
            info = tarfile.TarInfo('manifest.json')
            info.size = len(meta)
            tar.addfile(info, io.BytesIO(meta))
        compressed = gzip.compress(tar_buf.getvalue(), compresslevel=9)
        encrypted = fernet.encrypt(compressed)
        if gzip.decompress(fernet.decrypt(encrypted)) \
                != tar_buf.getvalue():
            raise BackupError('verify_decrypt_failed')
        sha256 = hashlib.sha256(encrypted).hexdigest()

        s3 = s3 if s3 is not None else _b2_client(env)
        bucket = env['B2_BACKUP_BUCKET_NAME']
        key = f"weekly/{uuid.uuid4().hex}.bin"
        s3.put_object(Bucket=bucket, Key=key, Body=encrypted,
                      ContentType='application/octet-stream',
                      Metadata={'sha256': sha256})
        # قراءة راجعة فعلية: المحتوى نفسه لا metadata فقط
        readback = s3.get_object(Bucket=bucket, Key=key)['Body'].read()
        if hashlib.sha256(readback).hexdigest() != sha256:
            raise BackupError('upload_verify_failed_old_backups_kept')

        retention = apply_retention(s3, bucket, keep=2)
        return {
            'status': 'verified', 'object_key': key,
            'size_bytes': len(encrypted), 'sha256': sha256,
            'manifest_records': len(manifest),
            'roles': roles_note,
            **retention,
            'finished_at': datetime.now(timezone.utc).isoformat(),
        }


def main():
    try:
        report = run_backup()
    except BackupError as exc:
        print(json.dumps({'status': 'failed', 'error': str(exc)}))
        return 1
    print(json.dumps(report))
    return 0


if __name__ == '__main__':
    sys.exit(main())
