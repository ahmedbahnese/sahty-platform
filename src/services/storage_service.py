"""تخزين الملفات على Backblaze B2 (متوافق مع S3 عبر boto3).

التهيئة من متغيرات البيئة فقط — لا تُكتب أي قيمة سرية في الكود:
    B2_ENDPOINT_URL    مثال: https://s3.eu-central-003.backblazeb2.com
    B2_REGION          مثال: eu-central-003
    B2_BUCKET_NAME     اسم الـbucket (خاص — لا وصول عام)
    B2_KEY_ID          معرّف مفتاح التطبيق
    B2_APPLICATION_KEY مفتاح التطبيق نفسه

لو أي متغير ناقص (أو boto3 غير مثبّت) ترجع الخدمة «غير مهيأة»
(is_configured == False) وكل الدوال ترجع قيمة آمنة (None/False)
بدون أي استثناء — فيبقى سلوك التطبيق الحالي كما هو بالضبط
(المرفقات تُحفظ base64 في قاعدة البيانات).

حارس الحجم: قبل كل رفع يُحسب إجمالي استخدام الـbucket (list مع
cache قصير) ويُرفض الرفع برسالة عربية لو كان سيتجاوز 9GB —
داخل حد B2 المجاني (10GB) بهامش أمان.

الربط الحالي: مسار extract-record في src/routes/ai.py يخزّن صورة
المستند هنا عند التهيئة ويرجع مرجعاً ورابطاً مؤقتاً. الربط الكامل
بحفظ الملف الطبي يحتاج عموداً جديداً (مثل attachment_storage_key)
في جداول الملف الطبي بدل/بجانب attachment_data الحالي، وتمرير
المفتاح من الواجهة عند الحفظ — لم يُغيَّر مخطط قاعدة البيانات هنا.
"""

import hashlib
import os
import re
import time
import uuid

# سقف الاستخدام الآمن: 9GB داخل حد B2 المجاني (10GB).
MAX_BUCKET_BYTES = 9 * 1024 * 1024 * 1024
_USAGE_CACHE_TTL_SECONDS = 60
_DEFAULT_PRESIGN_TTL_SECONDS = 600  # 10 دقائق كحد أقصى

_REQUIRED_ENV = (
    'B2_ENDPOINT_URL',
    'B2_REGION',
    'B2_BUCKET_NAME',
    'B2_KEY_ID',
    'B2_APPLICATION_KEY',
)

_SAFE_EXT_RE = re.compile(r'[^a-z0-9]')
_SAFE_PREFIX_RE = re.compile(r'[^A-Za-z0-9/_-]')


class StorageError(Exception):
    """خطأ تخزين برسالة عربية صالحة للعرض على المستخدم."""


class StorageFullError(StorageError):
    """الرفع سيرفع استخدام الـbucket فوق سقف 9GB الآمن."""


def _safe_extension(filename):
    ext = ''
    if filename and '.' in str(filename):
        ext = _SAFE_EXT_RE.sub('', str(filename).rsplit('.', 1)[1].lower())[:10]
    return ext


def _safe_prefix(prefix):
    cleaned = _SAFE_PREFIX_RE.sub('', str(prefix or 'uploads')).strip('/')
    return cleaned or 'uploads'


class B2Storage:
    """عميل Backblaze B2 عبر واجهة S3. آمن تماماً عند غياب التهيئة."""

    def __init__(self, environ=None, client=None):
        env = os.environ if environ is None else environ
        self._config = {name: (env.get(name) or '').strip()
                        for name in _REQUIRED_ENV}
        self._client = client
        self._usage_cache = None  # (timestamp, total_bytes)

    # ── التهيئة ──────────────────────────────────────
    @property
    def is_configured(self):
        return all(self._config.values())

    @property
    def bucket_name(self):
        return self._config['B2_BUCKET_NAME'] or None

    def _get_client(self):
        if self._client is None:
            try:
                import boto3
            except Exception as exc:  # boto3 غير مثبّت — رجوع آمن
                raise StorageError(
                    'خدمة التخزين غير متاحة حالياً على الخادم.') from exc
            self._client = boto3.client(
                's3',
                endpoint_url=self._config['B2_ENDPOINT_URL'],
                region_name=self._config['B2_REGION'],
                aws_access_key_id=self._config['B2_KEY_ID'],
                aws_secret_access_key=self._config['B2_APPLICATION_KEY'],
            )
        return self._client

    # ── حارس الحجم ───────────────────────────────────
    def bucket_usage_bytes(self, force_refresh=False):
        """إجمالي حجم الـbucket بالبايت (مع cache قصير)، أو None لو غير مهيأ."""
        if not self.is_configured:
            return None
        now = time.monotonic()
        if (not force_refresh and self._usage_cache is not None
                and now - self._usage_cache[0] < _USAGE_CACHE_TTL_SECONDS):
            return self._usage_cache[1]
        client = self._get_client()
        total = 0
        paginator = client.get_paginator('list_objects_v2')
        for page in paginator.paginate(Bucket=self.bucket_name):
            for obj in page.get('Contents') or []:
                total += int(obj.get('Size') or 0)
        self._usage_cache = (now, total)
        return total

    # ── الرفع ────────────────────────────────────────
    def upload_file(self, data, filename=None, content_type=None,
                    prefix='uploads'):
        """يرفع bytes بمفتاح آمن عشوائي.

        يرجع {'key', 'size', 'content_type'} عند النجاح، وNone لو
        الخدمة غير مهيأة (السلوك الحالي يبقى كما هو). يرفع
        StorageFullError برسالة عربية لو الرفع سيتجاوز سقف 9GB،
        وStorageError عند أي فشل آخر في الرفع.
        """
        if not self.is_configured:
            return None
        if not data:
            raise StorageError('الملف فارغ، لا يمكن رفعه.')
        usage = self.bucket_usage_bytes()
        if usage is not None and usage + len(data) > MAX_BUCKET_BYTES:
            raise StorageFullError(
                'مساحة التخزين المجانية ممتلئة تقريباً، لا يمكن رفع '
                'ملفات جديدة حالياً. حاول لاحقاً أو تواصل مع الإدارة.')
        ext = _safe_extension(filename)
        key = f"{_safe_prefix(prefix)}/{uuid.uuid4().hex}"
        if ext:
            key = f"{key}.{ext}"
        mime = (content_type or 'application/octet-stream').strip() \
            or 'application/octet-stream'
        sha256 = hashlib.sha256(data).hexdigest()
        try:
            self._get_client().put_object(
                Bucket=self.bucket_name,
                Key=key,
                Body=data,
                ContentType=mime,
                Metadata={'sha256': sha256},
            )
            # تحقق قراءة بعد الرفع: الحجم وchecksum قبل اعتبار النجاح
            head = self._get_client().head_object(
                Bucket=self.bucket_name, Key=key)
            if (int(head.get('ContentLength') or -1) != len(data)
                    or (head.get('Metadata') or {}).get('sha256') != sha256):
                raise StorageError(
                    'تعذر التحقق من سلامة الملف بعد رفعه — لم يُعتمد الرفع.')
        except StorageError:
            raise
        except StorageError:
            raise
        except Exception as exc:
            raise StorageError(
                'تعذر رفع الملف إلى خدمة التخزين حالياً. '
                'حاول مرة أخرى بعد قليل.') from exc
        # حدّث الـcache محلياً بدل إعادة list بعد كل رفع.
        if self._usage_cache is not None:
            stamp, cached = self._usage_cache
            self._usage_cache = (stamp, cached + len(data))
        return {'key': key, 'size': len(data), 'content_type': mime,
                'sha256': sha256}

    # ── رابط مؤقت للتنزيل ────────────────────────────
    def presigned_download_url(self, key,
                               expires_in=_DEFAULT_PRESIGN_TTL_SECONDS):
        """رابط موقّع 5-10 دقائق فقط — يُصدر خادميًا بعد صلاحية فقط."""
        if not self.is_configured or not key:
            return None
        expires_in = max(300, min(int(expires_in), 600))
        try:
            return self._get_client().generate_presigned_url(
                'get_object',
                Params={'Bucket': self.bucket_name, 'Key': key},
                ExpiresIn=expires_in,
            )
        except Exception as exc:
            raise StorageError(
                'تعذر إنشاء رابط تنزيل الملف حالياً.') from exc

    def usage_status(self):
        """مراقبة حدود مجانية: حجم ومتبقٍ ونسبة وتحذير قبل الحد."""
        usage = self.bucket_usage_bytes()
        if usage is None:
            return {'configured': False}
        ratio = usage / MAX_BUCKET_BYTES if MAX_BUCKET_BYTES else 0
        return {
            'configured': True, 'used_bytes': usage,
            'limit_bytes': MAX_BUCKET_BYTES,
            'remaining_bytes': max(0, MAX_BUCKET_BYTES - usage),
            'used_ratio': round(ratio, 4),
            'warning': ratio >= 0.85, 'notice': ratio >= 0.70,
        }

    def head_file(self, key):
        if not self.is_configured or not key:
            return None
        head = self._get_client().head_object(
            Bucket=self.bucket_name, Key=key)
        return {'size': int(head.get('ContentLength') or 0),
                'sha256': (head.get('Metadata') or {}).get('sha256'),
                'content_type': head.get('ContentType')}

    # ── الحذف ────────────────────────────────────────
    def delete_file(self, key):
        """يحذف ملفاً؛ True عند النجاح، False لو غير مهيأ/بدون مفتاح."""
        if not self.is_configured or not key:
            return False
        try:
            self._get_client().delete_object(
                Bucket=self.bucket_name, Key=key)
        except Exception as exc:
            raise StorageError('تعذر حذف الملف من خدمة التخزين حالياً.') from exc
        self._usage_cache = None
        return True


_storage_service = None


def get_storage_service():
    """Singleton كسول — يقرأ البيئة عند أول استخدام فقط."""
    global _storage_service
    if _storage_service is None:
        _storage_service = B2Storage()
    return _storage_service
