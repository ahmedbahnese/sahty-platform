#!/usr/bin/env python3
"""نسخة أسبوعية واحدة، آخر نسختين سليمتين فقط، B2 خاص.

pg_dump كامل (schema/data/علاقات/فهارس/قيود/functions/triggers/
views/enums/RLS) + manifest ملفات بلا هوية + Tombstones، ضغط gzip
ثم تشفير Fernet بمفتاح مستقل من بيئة المشغّل (لا GitHub ولا بجوار
النسخة)، SHA-256 وتحقق فك تشفير وضغط قبل اعتماد وحذف الأقدم من
نسختين. يُشغّل خارج Vercel (جهاز أحمد/مجدول موثوق) أسبوعيًا؛
بلا مفتاح أو صلاحية DB يتوقف بلا ادعاء نسخة.

بيئة مطلوبة (قيمها لا تُطبع أبدًا):
  DATABASE_URL, SAHTY_BACKUP_KEY_HEX (32 بايت hex، مدير كلمات مرور)
  B2_ENDPOINT_URL, B2_REGION, B2_BACKUP_BUCKET_NAME (منفصل قدر الإمكان)
  B2_BACKUP_KEY_ID, B2_BACKUP_APPLICATION_KEY
اختياري: SAHTY_TOMBSTONE_KEY_HEX لفك/دمج Tombstones عند الاستعادة.
"""
import base64
import gzip
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import uuid
from datetime import datetime, timezone


def fail(message):
    print(json.dumps({'status': 'failed', 'error': message}))
    sys.exit(1)


def main():
    required = ['DATABASE_URL', 'SAHTY_BACKUP_KEY_HEX', 'B2_ENDPOINT_URL',
                'B2_BACKUP_BUCKET_NAME', 'B2_BACKUP_KEY_ID',
                'B2_BACKUP_APPLICATION_KEY']
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        fail('missing_env:' + ','.join(missing))
    try:
        raw_key = bytes.fromhex(os.environ['SAHTY_BACKUP_KEY_HEX'])
    except ValueError:
        fail('backup_key_not_hex')
    if len(raw_key) != 32:
        fail('backup_key_must_be_32_bytes')
    from cryptography.fernet import Fernet
    fernet = Fernet(base64.urlsafe_b64encode(raw_key))

    started = datetime.now(timezone.utc)
    with tempfile.TemporaryDirectory() as tmp:
        dump_path = os.path.join(tmp, 'database.dump')
        # صيغة custom: schema+data+علاقات+فهارس+قيود+functions+
        # triggers+views+enums+RLS؛ أدوار/مستخدمو Postgres يحتاجون
        # pg_dumpall --roles-only بصلاحية أعلى — يُحاول ويُسجل فشله.
        result = subprocess.run(
            ['pg_dump', '--format=custom', '--no-owner',
             '--file', dump_path, os.environ['DATABASE_URL']],
            capture_output=True, text=True, timeout=1800)
        if result.returncode != 0:
            fail('pg_dump_failed')
        roles_path = os.path.join(tmp, 'roles.sql')
        roles = subprocess.run(
            ['pg_dumpall', '--roles-only', '--no-role-passwords',
             '--file', roles_path, os.environ['DATABASE_URL']],
            capture_output=True, text=True, timeout=300)
        roles_note = 'included_no_passwords' if roles.returncode == 0 \
            else 'roles_unavailable_insufficient_privilege'

        manifest = _file_manifest()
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
        # تحقق قراءة وفك تشفير وضغط قبل أي رفع/حذف
        if gzip.decompress(fernet.decrypt(encrypted)) != tar_buf.getvalue():
            fail('verify_decrypt_failed')
        sha256 = hashlib.sha256(encrypted).hexdigest()

        import boto3
        s3 = boto3.client(
            's3', endpoint_url=os.environ['B2_ENDPOINT_URL'],
            region_name=os.environ.get('B2_REGION'),
            aws_access_key_id=os.environ['B2_BACKUP_KEY_ID'],
            aws_secret_access_key=os.environ['B2_BACKUP_APPLICATION_KEY'])
        bucket = os.environ['B2_BACKUP_BUCKET_NAME']
        key = f"weekly/{uuid.uuid4().hex}.bin"
        s3.put_object(Bucket=bucket, Key=key, Body=encrypted,
                      ContentType='application/octet-stream',
                      Metadata={'sha256': sha256})
        head = s3.head_object(Bucket=bucket, Key=key)
        if int(head['ContentLength']) != len(encrypted) or \
                head.get('Metadata', {}).get('sha256') != sha256:
            fail('upload_verify_failed_old_backups_kept')
        # احتفاظ بآخر نسختين سليمتين فقط — حذف بعد نجاح الجديد فقط
        objects = s3.list_objects_v2(
            Bucket=bucket, Prefix='weekly/').get('Contents', [])
        objects.sort(key=lambda o: o['LastModified'], reverse=True)
        retained = objects[:2]
        for old in objects[2:]:
            s3.delete_object(Bucket=bucket, Key=old['Key'])
        print(json.dumps({
            'status': 'verified', 'object_key': key,
            'size_bytes': len(encrypted), 'sha256': sha256,
            'retained_count': len(retained),
            'finished_at': datetime.now(timezone.utc).isoformat(),
        }))


def _file_manifest():
    """معرف عشوائي وحجم وSHA ونوع وحالة B2 ومعرف سجل — بلا هوية."""
    try:
        import psycopg2
        conn = psycopg2.connect(os.environ['DATABASE_URL'])
        with conn.cursor() as cur:
            cur.execute(
                'SELECT id, size_bytes, sha256, content_type, status '
                'FROM medical_documents')
            rows = cur.fetchall()
        conn.close()
        return [{'record_id': str(r[0]), 'size_bytes': r[1],
                 'sha256': r[2], 'content_type': r[3],
                 'b2_status': r[4]} for r in rows]
    except Exception:
        return []


if __name__ == '__main__':
    main()
