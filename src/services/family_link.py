"""ربط فرد العائلة بحساب صحتي برقم الهاتف — بموافقة صاحب الرقم.

العائلة مرتبطة بأرقام الهاتف: إذا أُنشئ حساب برقم مسجل لفرد عائلة،
أو أُضيف فرد برقم حساب موجود، يُنشأ طلب ربط ويصل صاحب الرقم إشعار
داخل البرنامج. الربط نفسه لا يتم إلا بقبول صاحب الرقم صراحة، ولا
يكشف أي بيانات طبية لأي طرف — فقط يربط الحسابين لإشعارات الطوارئ
والعائلة داخل البرنامج وبإشعار push.
"""

from datetime import datetime

from src.models.user import db, User
from src.models.patient import Patient
from src.models.notification import Notification
from src.models.family_health import FamilyGroup, FamilyMember

_ensured = set()


class FamilyLinkRequest(db.Model):
    __tablename__ = 'family_link_requests'

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey('family_members.id'),
                          nullable=False, index=True)
    owner_user_id = db.Column(db.Integer, db.ForeignKey('users.id'),
                              nullable=False)
    target_user_id = db.Column(db.Integer, db.ForeignKey('users.id'),
                               nullable=False, index=True)
    status = db.Column(db.String(20), default='pending')  # pending/accepted/rejected
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    decided_at = db.Column(db.DateTime)

    def to_dict(self):
        owner = Patient.query.filter_by(user_id=self.owner_user_id).first()
        member = FamilyMember.query.get(self.member_id)
        return {
            'id': self.id,
            'member_id': self.member_id,
            'owner_name': (f'{owner.first_name} {owner.last_name}'.strip()
                           if owner else ''),
            'relationship': member.relationship if member else '',
            'status': self.status,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


def ensure_family_link_table():
    key = id(db.engine)
    if key in _ensured:
        return
    FamilyLinkRequest.__table__.create(db.engine, checkfirst=True)
    _ensured.add(key)


def norm_phone(value):
    digits = ''.join(ch for ch in str(value or '') if ch.isdigit())
    if digits.startswith('0020'):
        digits = digits[4:]
    elif digits.startswith('20') and len(digits) > 10:
        digits = digits[2:]
    if digits and not digits.startswith('0'):
        digits = '0' + digits
    return digits


def _patient_by_phone(phone):
    target = norm_phone(phone)
    if len(target) < 10:
        return None
    for patient in Patient.query.filter(Patient.phone.isnot(None)).all():
        if norm_phone(patient.phone) == target:
            return patient
    return None


def _notify(user_id, title, message, ref_id=None):
    db.session.add(Notification(
        user_id=user_id, title=title, message=message,
        type='family_link', reference_id=ref_id,
        reference_type='family_link'))


def _create_request(member, owner_user_id, target_user_id):
    """طلب ربط معلق واحد لكل فرد وحساب، مع إشعار صاحب الرقم."""
    if not target_user_id or target_user_id == owner_user_id:
        return None
    if member.linked_user_id:
        return None
    ensure_family_link_table()
    existing = FamilyLinkRequest.query.filter_by(
        member_id=member.id, target_user_id=target_user_id,
        status='pending').first()
    if existing:
        return existing
    req = FamilyLinkRequest(member_id=member.id,
                            owner_user_id=owner_user_id,
                            target_user_id=target_user_id)
    db.session.add(req)
    db.session.flush()
    owner = Patient.query.filter_by(user_id=owner_user_id).first()
    owner_name = (f'{owner.first_name} {owner.last_name}'.strip()
                  if owner else 'أحد مستخدمي صحتي')
    _notify(
        target_user_id,
        'طلب ربط عائلة في صحتي',
        f'{owner_name} أضاف رقم هاتفك كفرد في عائلته على صحتي. '
        'اقبل الربط من صفحة صحة الأسرة ليصلك إشعاره عند الطوارئ '
        'داخل البرنامج وبإشعار على جهازك — لن تُشارك أي بيانات طبية. '
        'وإن لم تكن تعرفه، ارفض الطلب.',
        req.id)
    return req


def request_link_for_member(member, owner_user_id):
    """عند إضافة/تعديل فرد برقم حساب موجود: طلب ربط لصاحب الرقم."""
    try:
        patient = _patient_by_phone(member.phone)
        if not patient:
            return None
        req = _create_request(member, owner_user_id, patient.user_id)
        db.session.commit()
        return req
    except Exception:
        db.session.rollback()
        return None


def request_links_for_new_account(user, patient):
    """عند إنشاء حساب أو تحديث هاتفه: طلبات لأفراد مسجلين برقمه."""
    try:
        target = norm_phone(patient.phone if patient else '')
        if len(target) < 10:
            return []
        created = []
        members = FamilyMember.query.filter_by(is_active=True).all()
        for member in members:
            if norm_phone(member.phone) != target or member.linked_user_id:
                continue
            group = FamilyGroup.query.get(member.group_id)
            if not group or group.owner_user_id == user.id:
                continue
            req = _create_request(member, group.owner_user_id, user.id)
            if req:
                created.append(req)
        db.session.commit()
        return created
    except Exception:
        db.session.rollback()
        return []


def decide_link_request(req, target_user, accept):
    """قبول/رفض صاحب الرقم وحده؛ القبول يربط الحسابين فعليًا."""
    member = FamilyMember.query.get(req.member_id)
    req.status = 'accepted' if accept else 'rejected'
    req.decided_at = datetime.utcnow()
    if accept and member:
        patient = Patient.query.filter_by(user_id=target_user.id).first()
        member.linked_user_id = target_user.id
        member.linked_patient_id = patient.id if patient else None
        target_name = (f'{patient.first_name} {patient.last_name}'.strip()
                       if patient else 'فرد عائلتك')
        _notify(req.owner_user_id, 'تم ربط حساب فرد عائلتك',
                f'{target_name} قبل ربط حسابه برقم هاتفه في عائلتك على '
                'صحتي — سيصله إشعارك عند الطوارئ داخل البرنامج '
                'وبإشعار على جهازه.', req.id)
    db.session.commit()
    return req
