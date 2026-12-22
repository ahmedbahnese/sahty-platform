"""ضغط صور الرفع — طبي lossless فقط، وغير طبي مصغر.

سياسة الملفات الطبية (أشعة/تقارير): نسخة واحدة بعد تحقق، lossless
أولًا، ولا WebP/AVIF/JPEG lossy كنسخة وحيدة، ولا تقليل أبعاد أو
عمق أو تفاصيل. يُعاد الترميز WebP lossless بنفس الأبعاد والوضع،
ثم يُفك ويُقارن البكسل ببكسل (SHA-256 للبكسل الخام)؛ إن اختلف أي
شيء أو لم يصغر الحجم يُحتفظ بالأصل كما هو. DICOM وPDF لا يُمسان
أبدًا (بيانات وصفية وتوافق محفوظة). الصور الشخصية/العامة فقط
تُصغّر lossy لأنها ليست نسخة تشخيصية.
"""

import hashlib
import io

try:
    from PIL import Image, ImageOps
except Exception:  # pragma: no cover - Pillow is a declared dependency
    Image = None
    ImageOps = None

# kind -> (max dimension px, WebP quality) لغير الطبي فقط
_PROFILES = {
    'profile': (512, 82),
    'general': (1600, 85),
}

_MIME_BY_EXT = {
    'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png',
    'webp': 'image/webp', 'gif': 'image/gif', 'bmp': 'image/bmp',
}


def is_dicom(data):
    """DICOM: بادئة 128 بايت ثم DICM — لا يُعاد ترميزه أبدًا."""
    return bool(data) and len(data) > 132 and data[128:132] == b'DICM'


def is_pdf(data):
    return bool(data) and data[:5] == b'%PDF-'


def _pixel_hash(img):
    return hashlib.sha256(
        f'{img.mode}:{img.size[0]}x{img.size[1]}:'.encode()
        + img.tobytes()).hexdigest()


def _compress_medical_lossless(data, img, info):
    """WebP lossless بنفس الأبعاد/الوضع مع تحقق فك واسترجاع بلا فقد."""
    # أوضاع لا يحفظها WebP lossless بلا تحويل (16-bit/CMYK/لوحة):
    # الاحتفاظ بالأصل آمن، لا تحويل يفقد عمقًا أو تفاصيل.
    if img.mode not in ('RGB', 'RGBA', 'L', 'LA'):
        info['kept_original_reason'] = 'unsupported_mode'
        return data, None, info
    # إطارات متعددة (GIF/TIFF طبي): الأصل كما هو
    if getattr(img, 'n_frames', 1) not in (None, 1):
        info['kept_original_reason'] = 'multi_frame'
        return data, None, info
    try:
        buf = io.BytesIO()
        save_kwargs = {'format': 'WEBP', 'lossless': True, 'method': 6}
        # بيانات وصفية محفوظة قدر ما يدعمه الحاوي
        if img.info.get('exif'):
            save_kwargs['exif'] = img.info['exif']
        if img.info.get('icc_profile'):
            save_kwargs['icc_profile'] = img.info['icc_profile']
        img.save(buf, **save_kwargs)
        out = buf.getvalue()
        # تحقق فك واسترجاع: أبعاد ووضع وبكسل مطابق تمامًا
        check = Image.open(io.BytesIO(out))
        check.load()
        if (check.size != img.size or check.mode != img.mode
                or _pixel_hash(check) != _pixel_hash(img)):
            info['kept_original_reason'] = 'lossless_verify_failed'
            return data, None, info
    except Exception:
        info['kept_original_reason'] = 'lossless_failed'
        return data, None, info
    if len(out) >= len(data):
        info['kept_original_reason'] = 'not_smaller'
        return data, None, info
    info.update({
        'compressed_size': len(out),
        'dimensions': list(img.size),
        'compressed': True,
        'lossless': True,
        'pixel_sha256': _pixel_hash(img),
    })
    return out, 'webp', info


def compress_image_bytes(data, kind='general'):
    """يرجع (bytes, extension, info). الطبي lossless فقط بلا تصغير."""
    info = {
        'original_size': len(data) if data else 0,
        'compressed_size': len(data) if data else 0,
        'original_dimensions': None,
        'dimensions': None,
        'compressed': False,
        'lossless': kind == 'medical',
        'sha256': hashlib.sha256(data).hexdigest() if data else None,
    }
    if not data or Image is None:
        return data, None, info
    if is_dicom(data) or is_pdf(data):
        info['kept_original_reason'] = 'dicom' if is_dicom(data) else 'pdf'
        return data, None, info
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception:
        return data, None, info
    info['original_dimensions'] = list(img.size)
    info['dimensions'] = list(img.size)
    if kind == 'medical':
        return _compress_medical_lossless(data, img, info)
    max_dim, quality = _PROFILES.get(kind, _PROFILES['general'])
    if max(img.size) <= max_dim and len(data) <= 300_000:
        return data, None, info
    try:
        img = ImageOps.exif_transpose(img)
        if img.mode not in ('RGB', 'RGBA'):
            img = img.convert('RGBA' if 'transparency' in img.info else 'RGB')
        if max(img.size) > max_dim:
            img.thumbnail((max_dim, max_dim), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format='WEBP', quality=quality, method=6)
        out = buf.getvalue()
    except Exception:
        return data, None, info
    if len(out) >= len(data):
        return data, None, info
    info.update({
        'compressed_size': len(out),
        'dimensions': list(img.size),
        'compressed': True,
        'lossless': False,
    })
    return out, 'webp', info


def compress_data_url(data_url, kind='medical'):
    """Compress a base64 data URL image; returns (data_url, info)."""
    import base64
    if not data_url or not isinstance(data_url, str) or ',' not in data_url:
        return data_url, {'compressed': False}
    header, payload = data_url.split(',', 1)
    if 'image/' not in header:
        return data_url, {'compressed': False}
    try:
        raw = base64.b64decode(payload)
    except Exception:
        return data_url, {'compressed': False}
    out, ext, info = compress_image_bytes(raw, kind=kind)
    if not info.get('compressed'):
        return data_url, info
    mime = _MIME_BY_EXT.get(ext, 'image/webp')
    return f"data:{mime};base64," + base64.b64encode(out).decode(), info
