"""Automatic image compression on upload.

Every user image (profile photo, lab report, radiology scan, document)
is downscaled to a sensible maximum dimension and re-encoded as WebP at
high quality so it takes the smallest reasonable space without visible
loss. Medical images keep a high readability floor (2048px, quality 88)
so text/numbers stay clear for doctors and AI extraction. Images that
are already small are returned untouched, and if re-encoding would not
shrink the file the original bytes are kept.
"""

import io

try:
    from PIL import Image, ImageOps
except Exception:  # pragma: no cover - Pillow is a declared dependency
    Image = None
    ImageOps = None

# kind -> (max dimension px, WebP quality)
_PROFILES = {
    'profile': (512, 82),
    'medical': (2048, 88),
    'general': (1600, 85),
}

_MIME_BY_EXT = {
    'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png',
    'webp': 'image/webp', 'gif': 'image/gif', 'bmp': 'image/bmp',
}


def compress_image_bytes(data, kind='general'):
    """Compress raw image bytes.

    Returns (out_bytes, extension, info) where info has original_size,
    compressed_size, original_dimensions, dimensions and compressed flag.
    On any failure (not an image, Pillow missing) the original bytes are
    returned unchanged with extension None.
    """
    info = {
        'original_size': len(data) if data else 0,
        'compressed_size': len(data) if data else 0,
        'original_dimensions': None,
        'dimensions': None,
        'compressed': False,
    }
    if not data or Image is None:
        return data, None, info
    max_dim, quality = _PROFILES.get(kind, _PROFILES['general'])
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception:
        return data, None, info
    info['original_dimensions'] = list(img.size)
    info['dimensions'] = list(img.size)
    # Already small enough: keep untouched (never degrade a small image).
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
        # Re-encoding did not help — keep the original.
        return data, None, info
    info.update({
        'compressed_size': len(out),
        'dimensions': list(img.size),
        'compressed': True,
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
