"""رفع الملفات القديم (معمل/أشعة/صيدلية/استشارة/بنك دم) بأمان.

فحص محتوى فعلي (magic bytes) لا الامتداد وحده، وحفظ في B2 الخاص
عند تهيئته بدل قرص Vercel المؤقت. المرجع المحفوظ عند B2 يبدأ
بـ``b2:`` ويليه مفتاح التخزين، والتقديم يبقى عبر مسار
``/api/uploads/...`` بعد فحص الصلاحية ثم رابط موقّع قصير.
عند غياب تهيئة B2 (تطوير/اختبار) يبقى الحفظ المحلي كما كان.
"""
import os
import uuid

from src.services.storage_service import StorageError, get_storage_service

_MAGIC = {
    'pdf': lambda c: c.startswith(b'%PDF-'),
    'jpg': lambda c: c.startswith(b'\xff\xd8\xff'),
    'jpeg': lambda c: c.startswith(b'\xff\xd8\xff'),
    'png': lambda c: c.startswith(b'\x89PNG\r\n\x1a\n'),
    'gif': lambda c: c.startswith((b'GIF87a', b'GIF89a')),
    'webp': lambda c: c[:4] == b'RIFF' and c[8:12] == b'WEBP',
    'tif': lambda c: c.startswith((b'II*\x00', b'MM\x00*')),
    'tiff': lambda c: c.startswith((b'II*\x00', b'MM\x00*')),
    'dcm': lambda c: len(c) > 132 and c[128:132] == b'DICM',
}

MIME_BY_EXT = {
    'pdf': 'application/pdf', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg',
    'png': 'image/png', 'gif': 'image/gif', 'webp': 'image/webp',
    'tif': 'image/tiff', 'tiff': 'image/tiff',
    'dcm': 'application/dicom',
}

MAX_LEGACY_BYTES = 10 * 1024 * 1024


def content_matches_extension(content, extension):
    check = _MAGIC.get((extension or '').lower())
    return bool(check and content and check(content))


def save_legacy_upload(file_storage, subdir, allowed_extensions,
                       local_root, max_bytes=MAX_LEGACY_BYTES,
                       local_dir=None):
    """يحفظ ملفًا مرفوعًا ويرجع (stored_ref, url) أو (None, None).

    stored_ref: ``b2:<key>`` عند B2، أو اسم الملف المحلي عند غيابه.
    url: مسار التقديم المحمي ``/api/uploads/<subdir>/<name>`` دائمًا.
    يرفع StorageError برسالة عربية عند فشل B2 — لا ادعاء نجاح.
    """
    if not file_storage or not file_storage.filename:
        return None, None
    if '.' not in file_storage.filename:
        return None, None
    ext = file_storage.filename.rsplit('.', 1)[1].lower()
    if ext not in allowed_extensions:
        return None, None
    content = file_storage.read()
    if not content or len(content) > max_bytes:
        return None, None
    if not content_matches_extension(content, ext):
        return None, None
    unique = f"{uuid.uuid4().hex}.{ext}"
    storage = get_storage_service()
    if storage.is_configured:
        result = storage.upload_file(
            content, filename=unique,
            content_type=MIME_BY_EXT.get(ext, 'application/octet-stream'),
            prefix=f'legacy/{subdir}')
        if not result:
            raise StorageError('تعذر رفع الملف إلى خدمة التخزين حالياً.')
        name = result['key'].rsplit('/', 1)[-1]
        return f"b2:{result['key']}", f"/api/uploads/{subdir}/{name}"
    # local_dir: مجلد الوجهة نفسه عندما يعرّفه المستدعي بثابت خاص به
    # (دم/استشارات)؛ بدونه local_root هو جذر uploads ويُضاف subdir.
    folder = local_dir or os.path.join(local_root, subdir)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, unique), 'wb') as handle:
        handle.write(content)
    return unique, f"/api/uploads/{subdir}/{unique}"


def b2_key_for_reference(stored_ref, subdir, requested_name):
    """مفتاح B2 لمرجع محفوظ أو لطلب تقديم، أو None."""
    ref = str(stored_ref or '')
    if ref.startswith('b2:'):
        return ref[3:]
    if requested_name:
        return f"legacy/{subdir}/{requested_name}"
    return None
