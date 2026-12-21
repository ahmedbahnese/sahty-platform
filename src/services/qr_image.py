"""توليد QR محليًا على الخادم — لا يُرسل رابط الملف الطبي لأي
خدمة خارجية أبدًا (كان يُرسل لخدمة خارجية فيسرب رمز
المشاركة الكامل لطرف ثالث). نفس مكتبة بطاقة الطوارئ."""
import base64
import io

import qrcode


def qr_png_base64(data: str, fill_color: str = '#0f2444') -> str:
    """QR كـ base64 PNG بتصحيح خطأ عالٍ (H) للطباعة والمسح."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=8,
        border=3,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color=fill_color, back_color='white')
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return base64.b64encode(buf.getvalue()).decode()
