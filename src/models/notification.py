"""
نموذج الإشعارات داخل التطبيق.

الوقت يُخزَّن UTC بلا منطقة زمنية (نمط المشروع)، ويخرج للواجهة بلاحقة
Z حتى لا يُقرأ بتوقيت هاتف المستخدم فيظهر «منذ ساعتين» لإشعار وصل الآن.
وكل إشعار يحمل target_url: صفحة الحدث نفسه حسب نوعه ودور صاحبه،
فيعمل الضغط عليه كرابط لا مجرد تعليم كمقروء.
"""
from datetime import datetime, timedelta
from src.models.user import db


class Notification(db.Model):
    __tablename__ = 'notifications'

    id             = db.Column(db.Integer, primary_key=True)
    user_id        = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    title          = db.Column(db.String(200), nullable=False)
    message        = db.Column(db.Text, nullable=False)
    # appointment | prescription | system | ...
    type           = db.Column(db.String(50), default='system')
    reference_id   = db.Column(db.Integer)
    reference_type = db.Column(db.String(50))

    is_read    = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User')

    @property
    def target_url(self):
        """صفحة الحدث الذي يخصه الإشعار، حسب نوعه ودور صاحبه."""
        ref = self.reference_type or self.type or 'system'
        rid = self.reference_id
        role = getattr(self.user, 'user_type', None)
        q = f'?request={rid}' if rid else ''

        if ref.startswith('med-rem:'):
            return f'/medications?medication={rid}' if rid else '/medications'
        if ref.startswith('appt-rem:'):
            return f'/appointments?appointment={rid}' if rid else '/appointments'
        if ref.startswith('rate:'):
            entity = ref.split(':')[1] if ':' in ref else ''
            if entity == 'appointment':
                return f'/appointments?appointment={rid}&review=1'
            if entity == 'consultation':
                return f'/consultations/{rid}?review=1'
            if entity == 'lab_request':
                return f'/orders/lab/{rid}?review=1'
            if entity == 'radiology_request':
                return f'/orders/radiology/{rid}?review=1'
            if entity == 'pharmacy_order':
                return f'/orders/pharmacy/{rid}?review=1'
            if entity == 'nursing_request':
                return f'/orders/home_care/{rid}?review=1'
            return '/dashboard'
        if ref == 'appointment':
            return f'/appointments?appointment={rid}' if rid else '/appointments'
        if ref == 'consultation':
            return f'/consultations/{rid}' if rid else '/consultations'
        if ref == 'lab_request':
            if role in ('lab', 'hospital'):
                return f'/provider/orders?kind=lab&order={rid}'
            return f'/orders/lab/{rid}' if rid else '/orders'
        if ref == 'radiology_request':
            if role in ('radiology_center', 'hospital'):
                return f'/provider/orders?kind=radiology&order={rid}'
            return f'/orders/radiology/{rid}' if rid else '/orders'
        if ref == 'pharmacy_order':
            if role == 'pharmacy':
                return f'/provider/orders?kind=pharmacy&order={rid}'
            return f'/orders/pharmacy/{rid}' if rid else '/orders'
        if ref == 'prescription':
            return f'/prescriptions?prescription={rid}' if rid else '/prescriptions'
        if ref == 'nursing_request':
            # تفاصيل الطلب برقمه دائمًا — لا /nursing العامة
            return (f'/orders/home_care/{rid}' if rid
                    else '/provider?tab=inbox' if role == 'nurse'
                    else '/orders')
        if ref == 'hospital_request':
            if role == 'hospital':
                return f'/provider?tab=requests&request={rid}'
            return f'/dashboard?hospital_request={rid}' if rid else '/dashboard'
        if ref == 'provider_review':
            if role in ('doctor', 'nurse', 'lab', 'pharmacy', 'radiology_center'):
                return f'/provider?tab=reviews&review={rid}'
            return f'/dashboard?review={rid}' if rid else '/dashboard'
        if ref == 'blood_request':
            if role == 'blood_bank':
                return f'/provider?tab=blood-requests&request={rid}'
            return f'/blood-bank{q}'
        if ref == 'blood_donation_offer':
            if role == 'blood_bank':
                return f'/provider?tab=blood-donors&offer={rid}'
            return '/blood-bank'
        if ref == 'blood_bank':
            return '/provider?tab=blood-requests' if role == 'blood_bank' else '/blood-bank'
        if ref == 'emergency':
            return f'/emergency?alert={rid}' if rid else '/emergency'
        if ref == 'family_link':
            return '/family-health'
        if ref == 'medication':
            return f'/medications?medication={rid}' if rid else '/medications'
        if ref == 'vaccination':
            return '/vaccinations'
        if ref in ('health_followup', 'personal_assistant'):
            return '/ai-assistant'
        if ref == 'announcement' or ref == 'cms_template':
            return '/dashboard'
        # نظامي/دور مهني: صفحة الحساب حيث حالة الدور والتبديل.
        if 'الدور المهني' in (self.title or ''):
            return '/account-settings'
        return '/dashboard'

    def to_dict(self):
        return {
            'id':             self.id,
            'user_id':        self.user_id,
            'title':          self.title,
            'message':        self.message,
            'type':           self.type,
            'reference_id':   self.reference_id,
            'reference_type': self.reference_type,
            'target_url':     self.target_url,
            'is_read':        self.is_read,
            'created_at':     (self.created_at.isoformat() + 'Z')
                              if self.created_at else None,
        }


def dedupe_notifications(items, window_seconds=120):
    """طيّ التكرار الحرفي المتقارب (ضغطة مزدوجة/إعادة محاولة).

    نفس العنوان والنص والنوع والمرجع خلال دقيقتين حدث واحد، فيظهر مرة
    واحدة بأحدث وقت؛ الأحداث المختلفة أو المتباعدة تبقى كما هي.
    القائمة مرتبة من الأحدث، فيُحتفظ بالأول من كل مجموعة.
    """
    kept = []
    seen = {}
    for item in items:
        key = (item.title, item.message, item.type,
               item.reference_type, item.reference_id)
        previous = seen.get(key)
        if (previous is not None and item.created_at and previous.created_at
                and previous.created_at - item.created_at
                <= timedelta(seconds=window_seconds)):
            continue
        seen[key] = item
        kept.append(item)
    return kept
