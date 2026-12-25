"""دفعة السرعة/التخزين: precache أساسي فقط، كاش HTTP عام محدود،
خط Cairo محلي، OG 1200x630، ضغط طبي lossless بلا تصغير، B2 خاص
برابط 5-10 دقائق وchecksum، وخصوصية ملفات."""
import io
import json
import os

from PIL import Image

from src.services.image_compress import compress_image_bytes, is_dicom
from src.services.storage_service import B2Storage

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(rel):
    return open(os.path.join(ROOT, rel), encoding='utf-8').read()


def test_precache_core_only():
    vite = read('vite.config.js')
    assert 'index|react-vendor' in vite
    assert 'English dictionary are excluded' in vite
    sw = read('public/sw.js')
    assert 'sahty-shell-v12' in sw
    assert "'/api/facilities', '/api/facilities/metadata', '/api/doctors'" in sw


def test_public_http_cache_only(client):
    doctors = client.get('/api/doctors')
    assert doctors.status_code == 200
    assert doctors.headers['Cache-Control'] == (
        'public, s-maxage=60, stale-while-revalidate=120')
    meta = client.get('/api/facilities/metadata')
    assert 's-maxage=60' in meta.headers['Cache-Control']
    # مع Authorization أو إحداثيات أو مسار خاص: لا كاش عام أبدًا
    auth = client.get('/api/doctors',
                      headers={'Authorization': 'Bearer x'})
    assert auth.headers['Cache-Control'] == 'private, no-store'
    located = client.get('/api/doctors?lat=30&lng=31')
    assert located.headers['Cache-Control'] == 'private, no-store'
    private = client.get('/api/appointments')
    assert private.headers['Cache-Control'] == 'private, no-store'
    error = client.get('/api/doctors?per_page=abc')
    assert error.headers['Cache-Control'] in (
        'private, no-store',
        'public, s-maxage=60, stale-while-revalidate=120')


def test_local_font_and_og():
    css = read('src/index.css')
    assert 'fonts.googleapis.com' not in css
    assert "url('/fonts/cairo-arabic.woff2')" in css
    assert 'font-display: swap' in css
    assert 'font-weight: 400 900' in css
    index = read('index.html')
    assert '/og-image.png' in index
    assert 'summary_large_image' in index
    assert index.count('rel="preload"') == 1
    import base64
    og = Image.open(io.BytesIO(base64.b64decode(
        read('assets-src/og-image.png.b64'))))
    assert og.size == (1200, 630)
    assert 'materialize-assets' in read('package.json')
    vercel = json.loads(read('vercel.json'))
    csp = vercel['headers'][0]['headers'][0]['value']
    assert 'fonts.googleapis' not in csp and 'fonts.gstatic' not in csp


def test_medical_compression_lossless_no_resize():
    img = Image.new('RGB', (1200, 900), (180, 40, 40))
    for x in range(0, 1200, 37):
        for y in range(0, 900, 41):
            img.putpixel((x, y), (x % 256, y % 256, 128))
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    raw = buf.getvalue()
    out, ext, info = compress_image_bytes(raw, kind='medical')
    assert info['lossless'] is True
    assert info['dimensions'] == [1200, 900]
    if info['compressed']:
        assert ext == 'webp' and len(out) < len(raw)
        check = Image.open(io.BytesIO(out))
        check.load()
        assert check.size == img.size and check.mode == img.mode
        assert check.tobytes() == img.tobytes()  # فك بلا أي فقد
    # DICOM/PDF لا يُمسان
    dicom = b'\0' * 128 + b'DICM' + b'x' * 200
    assert is_dicom(dicom)
    assert compress_image_bytes(dicom, kind='medical')[0] == dicom
    pdf = b'%PDF-1.7\n' + b'x' * 200
    assert compress_image_bytes(pdf, kind='medical')[0] == pdf
    # متصفح: لا lossy طبي
    browser = read('src/lib/compressImage.js')
    assert "image/webp" not in browser and "image/jpeg" not in browser
    assert 'MAX_IMAGE_DIM' not in browser


class _FakeS3:
    def __init__(self):
        self.objects = {}
        self.presign_ttl = None

    def put_object(self, Bucket, Key, Body, ContentType, Metadata):
        self.objects[Key] = (Body, ContentType, Metadata)

    def head_object(self, Bucket, Key):
        body, ctype, meta = self.objects[Key]
        return {'ContentLength': len(body), 'ContentType': ctype,
                'Metadata': meta}

    def generate_presigned_url(self, op, Params, ExpiresIn):
        self.presign_ttl = ExpiresIn
        return 'https://example.invalid/signed'

    def get_paginator(self, name):
        objects = self.objects

        class P:
            def paginate(self, Bucket):
                yield {'Contents': [
                    {'Size': len(v[0])} for v in objects.values()]}
        return P()


def test_b2_checksum_and_short_signed_url():
    fake = _FakeS3()
    env = {'B2_ENDPOINT_URL': 'https://example.invalid',
           'B2_REGION': 'eu', 'B2_BUCKET_NAME': 'private-bucket',
           'B2_KEY_ID': 'id', 'B2_APPLICATION_KEY': 'secret'}
    storage = B2Storage(environ=env, client=fake)
    stored = storage.upload_file(b'medical-bytes', filename='xray.png',
                                 content_type='image/png',
                                 prefix='medical-documents')
    assert stored['sha256']
    assert 'user-' not in stored['key']
    url = storage.presigned_download_url(stored['key'], expires_in=99999)
    assert url and fake.presign_ttl == 600  # سقف 10 دقائق
    storage.presigned_download_url(stored['key'], expires_in=10)
    assert fake.presign_ttl == 300  # حد أدنى 5 دقائق
    status = storage.usage_status()
    assert status['configured'] and status['remaining_bytes'] > 0
    # لا رابط مباشر في رد الاستخراج
    ai = read('src/routes/ai.py')
    assert "'download_url': storage.presigned_download_url" not in ai
    assert 'medical-documents/user-' not in ai
