"""منظومة المستندات الطبية: تحقق نوع حقيقي ومعالجة lossless.

PDF/JPG/PNG/WebP فقط (لا DICOM)، حد 10MB، magic bytes.
نسخة واحدة بعد معالجة: PNG بلا فقد (oxipng إن توفر وإلا Pillow
lossless بنفس الوضع/الأبعاد)، JPEG بـjpegtran إن توفر وإلا الأصل
كما رفع، PDF بـqpdf إن توفر مع تكافؤ صفحات+نص+render hash وإلا
الأصل، WebP lossless بنفس البكسل. أي فشل تكافؤ: الأصل وحيد.
مصغرة 200px للكروت فقط؛ الكامل للطبيب/المساعد/التنزيل.
"""
import hashlib
import io
import shutil
import subprocess
import tempfile
import os

MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
CATEGORIES = {'lab', 'radiology', 'prescription', 'pharmacy_receipt', 'home_care'}


def detect_type(data):
    """magic bytes فقط — لا ثقة بامتداد أو Content-Type العميل."""
    if not data:
        return None
    if data[:5] == b'%PDF-':
        return 'application/pdf', 'pdf'
    if data[:3] == b'\xff\xd8\xff':
        return 'image/jpeg', 'jpg'
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return 'image/png', 'png'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'image/webp', 'webp'
    return None


def _pixel_hash(img):
    return hashlib.sha256(
        f'{img.mode}:{img.size[0]}x{img.size[1]}:'.encode()
        + img.tobytes()).hexdigest()


def _run_tool(name, args, data, suffix):
    """تشغيل oxipng/qpdf/jpegtran إن توفرت؛ None عند غياب/فشل."""
    exe = shutil.which(name)
    if not exe:
        return None
    try:
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, f'in.{suffix}')
            dst = os.path.join(tmp, f'out.{suffix}')
            with open(src, 'wb') as fh:
                fh.write(data)
            cmd = [exe] + [a.format(src=src, dst=dst) for a in args]
            subprocess.run(cmd, check=True, timeout=60,
                           capture_output=True)
            with open(dst, 'rb') as fh:
                return fh.read()
    except Exception:
        return None


def _pdf_fingerprint(data):
    """صفحات + نص + render hash لكل صفحة إن توفرت أدوات؛ None = تعذر."""
    try:
        import fitz  # PyMuPDF — render فعلي لكل صفحة
        doc = fitz.open(stream=data, filetype='pdf')
        pages = []
        for page in doc:
            pix = page.get_pixmap(dpi=72)
            pages.append({
                'text_sha256': hashlib.sha256(
                    page.get_text().encode()).hexdigest(),
                'render_sha256': hashlib.sha256(pix.samples).hexdigest(),
                'size': [pix.width, pix.height],
            })
        return {'pages': len(pages), 'page_fingerprints': pages}
    except Exception:
        return None


def process_document(data, content_type):
    """يرجع (bytes, info). لا اعتماد مضغوط إلا تكافؤ كامل."""
    info = {
        'original_size': len(data),
        'original_sha256': hashlib.sha256(data).hexdigest(),
        'processed': False,
        'method': 'original',
    }
    if content_type == 'application/pdf':
        candidate = _run_tool(
            'qpdf', ['--object-streams=generate', '{src}', '{dst}'],
            data, 'pdf')
        if candidate and len(candidate) < len(data):
            before, after = _pdf_fingerprint(data), _pdf_fingerprint(candidate)
            if before and before == after:
                info.update(processed=True, method='qpdf-lossless')
                return candidate, info
            info['method'] = 'original-pdf-equivalence-unverified'
        return data, info

    try:
        from PIL import Image
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception:
        return data, info
    if getattr(img, 'n_frames', 1) not in (None, 1):
        return data, info
    info['dimensions'] = list(img.size)
    before_hash = _pixel_hash(img)

    candidate, method = None, None
    if content_type == 'image/png':
        candidate = _run_tool(
            'oxipng', ['-o', '2', '--strip', 'safe', '{src}', '--out',
                       '{dst}'], data, 'png')
        method = 'oxipng-lossless'
        if not candidate:
            try:
                buf = io.BytesIO()
                img.save(buf, format='PNG', optimize=True)
                candidate, method = buf.getvalue(), 'png-lossless'
            except Exception:
                candidate = None
    elif content_type == 'image/jpeg':
        candidate = _run_tool(
            'jpegtran', ['-copy', 'all', '-optimize', '-outfile', '{dst}',
                         '{src}'], data, 'jpg')
        method = 'jpegtran-lossless'
        if not candidate:
            info['method'] = 'original-jpegtran-unavailable'
            return data, info
    elif content_type == 'image/webp':
        if img.mode in ('RGB', 'RGBA'):
            try:
                buf = io.BytesIO()
                img.save(buf, format='WEBP', lossless=True, method=6)
                candidate, method = buf.getvalue(), 'webp-lossless'
            except Exception:
                candidate = None

    if not candidate or len(candidate) >= len(data):
        return data, info
    # تكافؤ بصمة بكسل + أبعاد + وضع قبل اعتماد أي مضغوط
    try:
        from PIL import Image
        check = Image.open(io.BytesIO(candidate))
        check.load()
        if (check.size != img.size or check.mode != img.mode
                or _pixel_hash(check) != before_hash):
            info['method'] = 'original-equivalence-failed'
            return data, info
    except Exception:
        return data, info
    info.update(processed=True, method=method, pixel_sha256=before_hash)
    return candidate, info


def make_thumbnail(data, content_type, size=200):
    """مصغرة كروت 200px WebP؛ None عند فشل (تُصنع لاحقًا)."""
    if content_type == 'application/pdf':
        try:
            import fitz
            from PIL import Image
            doc = fitz.open(stream=data, filetype='pdf')
            pix = doc[0].get_pixmap(dpi=72)
            img = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
        except Exception:
            return None
    else:
        try:
            from PIL import Image
            img = Image.open(io.BytesIO(data))
            img.load()
            img = img.convert('RGBA' if img.mode in ('RGBA', 'LA', 'P')
                              else 'RGB')
        except Exception:
            return None
    try:
        img.thumbnail((size, size))
        buf = io.BytesIO()
        img.save(buf, format='WEBP', quality=80, method=4)
        return buf.getvalue()
    except Exception:
        return None


def audit(document_id, user_id, action, result):
    from src.models.protection import DocumentAuditLog, ensure_protection_tables
    from src.models.user import db
    ensure_protection_tables()
    db.session.add(DocumentAuditLog(
        document_id=document_id, user_id=user_id,
        action=action, result=result))
