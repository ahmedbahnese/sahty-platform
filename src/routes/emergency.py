"""
مسارات API لنظام الطوارئ الطبية.

GET    /api/emergency/qr                  — QR بيانات طوارئ المريض
GET    /api/emergency/patient-card/<tok>  — صفحة عامة لبطاقة الطوارئ
POST   /api/emergency/sos                 — تفعيل SOS
POST   /api/emergency/ambulance           — طلب إسعاف
GET    /api/emergency/alerts              — سجل التنبيهات
PUT    /api/emergency/alerts/<id>/resolve — إغلاق تنبيه
GET    /api/emergency/family-contacts     — قائمة جهات العائلة
POST   /api/emergency/family-contacts     — إضافة جهة عائلة
DELETE /api/emergency/family-contacts/<id>— حذف جهة عائلة
POST   /api/emergency/notify-family/<id>  — إشعار العائلة لتنبيه معين
"""
import io, base64, json, os
from datetime import datetime, timedelta

import qrcode
from flask import Blueprint, request, jsonify

from src.models.user       import db, User
from src.models.patient    import Patient, Allergy
from src.models.medication import Medication
from src.models.notification import Notification
from src.models.medical_record import Disease
from src.models.push_subscription import PushSubscription
from src.models.emergency  import EmergencyAlert, FamilyContact
from src.routes.auth       import token_required

emergency_bp = Blueprint('emergency', __name__)


# ─────────────────────────────────────────────────────────
# مساعدات داخلية
# ─────────────────────────────────────────────────────────

def _make_notification(user_id, title, message, ref_type, ref_id):
    n = Notification(user_id=user_id, title=title, message=message,
                     type=ref_type, reference_id=ref_id, reference_type=ref_type)
    db.session.add(n)


def _patient_emergency_info(patient: Patient) -> dict:
    """بناء قاموس المعلومات الطارئة للمريض."""
    allergies = [a.allergen for a in Allergy.query.filter_by(patient_id=patient.id).all()]
    meds = [m.name for m in
            Medication.query.filter_by(patient_id=patient.id, is_active=True).all()]
    return {
        'name':        f"{patient.first_name} {patient.last_name}",
        'blood_type':  patient.blood_type or '—',
        'dob':         patient.date_of_birth.isoformat() if patient.date_of_birth else '—',
        'phone':       patient.phone,
        'allergies':   allergies[:5],
        'medications': meds[:5],
        'chronic_diseases': [d.name for d in Disease.query.filter_by(patient_id=patient.id).filter(Disease.status.in_(['active', 'chronic'])).all()][:5],
        'ec_name':     patient.emergency_contact_name  or '—',
        'ec_phone':    patient.emergency_contact_phone or '—',
        'national_id': patient.national_id,
    }


def _qr_base64(data: str) -> str:
    """توليد QR وإعادته كـ base64 PNG."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=8,
        border=3,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#c0392b", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return base64.b64encode(buf.getvalue()).decode()



def _normalize_phone(phone):
    """توحيد صيغة رقم الهاتف للمطابقة: أرقام فقط، بدون كود دولة مصر."""
    digits = ''.join(ch for ch in str(phone or '') if ch.isdigit())
    if digits.startswith('0020'):
        digits = digits[4:]
    elif digits.startswith('20') and len(digits) > 10:
        digits = digits[2:]
    if digits and not digits.startswith('0'):
        digits = '0' + digits
    return digits


def _find_user_by_phone(phone):
    """جهة الاتصال المشتركة في صحتي: مطابقة برقم هاتف ملف المريض."""
    target = _normalize_phone(phone)
    if not target:
        return None
    for patient in Patient.query.filter(Patient.phone.isnot(None)).all():
        if _normalize_phone(patient.phone) == target:
            return User.query.get(patient.user_id)
    return None


def _send_push(user_id, title, body, url='/emergency'):
    """إشعار push فوري لأجهزة مستخدم بعينه بمفاتيح المشروع الحالية."""
    private_key = os.environ.get('VAPID_PRIVATE_KEY', '').strip()
    if not private_key:
        return 0
    try:
        from pywebpush import webpush, WebPushException
    except ImportError:
        return 0
    sent = 0
    for sub in PushSubscription.query.filter_by(user_id=user_id).all():
        try:
            webpush(
                subscription_info={
                    'endpoint': sub.endpoint,
                    'keys': {'p256dh': sub.p256dh, 'auth': sub.auth},
                },
                data=json.dumps(
                    {'title': title, 'body': body, 'url': url, 'tag': 'sahty-emergency'},
                    ensure_ascii=False,
                ),
                vapid_private_key=private_key,
                vapid_claims={'sub': 'mailto:saheaty@gmail.com'},
            )
            sent += 1
        except WebPushException as exc:
            if exc.response is not None and exc.response.status_code in (404, 410):
                db.session.delete(sub)
        except Exception:
            pass
    return sent


def _card_summary(patient):
    info = _patient_emergency_info(patient) if patient else {}
    chronic = []
    if patient:
        chronic = [d.name for d in Disease.query.filter_by(patient_id=patient.id)
                   .filter(Disease.status.in_(['active', 'chronic'])).all()][:5]
    lines = [
        f"فصيلة الدم: {info.get('blood_type', '—')}",
        f"الحساسية: {', '.join(info.get('allergies') or []) or 'لا يوجد مسجل'}",
        f"الأمراض المزمنة: {', '.join(chronic) or 'لا يوجد مسجل'}",
        f"الأدوية الحالية: {', '.join(info.get('medications') or []) or 'لا يوجد مسجل'}",
    ]
    return '\n'.join(lines), chronic


# ─────────────────────────────────────────────────────────
# QR — بطاقة الطوارئ
# ─────────────────────────────────────────────────────────

@emergency_bp.route('/emergency/qr', methods=['GET'])
@token_required
def get_emergency_qr(current_user):
    """يُولّد QR يحتوي بيانات الطوارئ الأساسية للمريض."""
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404

    info = _patient_emergency_info(patient)

    # النص المشفّر في QR — ملخص نصي يمكن قراءته بأي هاتف
    qr_text = (
        f"🆘 بطاقة طوارئ طبية\n"
        f"الاسم: {info['name']}\n"
        f"فصيلة الدم: {info['blood_type']}\n"
        f"تاريخ الميلاد: {info['dob']}\n"
        f"الهاتف: {info['phone']}\n"
        f"الحساسية: {', '.join(info['allergies']) if info['allergies'] else 'لا يوجد'}\n"
        f"الأدوية: {', '.join(info['medications']) if info['medications'] else 'لا يوجد'}\n"
        f"اتصال الطوارئ: {info['ec_name']} — {info['ec_phone']}"
    )

    return jsonify({
        'qr_base64': _qr_base64(qr_text),
        'card':      info,
    }), 200


# ─────────────────────────────────────────────────────────
# SOS
# ─────────────────────────────────────────────────────────

@emergency_bp.route('/emergency/sos', methods=['POST'])
@token_required
def trigger_sos(current_user):
    """تفعيل SOS — يحفظ التنبيه ويُشعر جهات الاتصال الأسرية."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'message': 'بيانات SOS يجب أن تكون JSON صحيحة'}), 400
    patient = Patient.query.filter_by(user_id=current_user.id).first()

    alert = EmergencyAlert(
        user_id       = current_user.id,
        patient_id    = patient.id if patient else None,
        alert_type    = 'sos',
        latitude      = data.get('latitude'),
        longitude     = data.get('longitude'),
        location_text = data.get('location_text', ''),
        emergency_type= data.get('emergency_type', 'SOS'),
        severity      = data.get('severity', 'critical'),
        description   = data.get('description', 'طلب مساعدة طارئة'),
        caller_name   = data.get('caller_name', current_user.email),
        caller_phone  = data.get('caller_phone', ''),
        status        = 'active',
    )
    db.session.add(alert)
    db.session.flush()   # نحتاج alert.id للإشعارات

    # حد معقول ضد الإساءة: 3 إنذارات في الساعة للمستخدم الواحد
    recent = EmergencyAlert.query.filter(
        EmergencyAlert.user_id == current_user.id,
        EmergencyAlert.alert_type == 'sos',
        EmergencyAlert.created_at >= datetime.utcnow() - timedelta(hours=1),
    ).count()
    if recent > 3:
        db.session.rollback()
        return jsonify({'message': 'وصلت للحد الأقصى للإنذارات في الساعة (3). للطوارئ الحقيقية اتصل بالإسعاف 123'}), 429

    # جهات الاتصال: جهة طوارئ الملف الطبي + جهات العائلة، بدون تكرار
    contacts = FamilyContact.query.filter_by(user_id=current_user.id).all()
    phones = []
    if patient and patient.emergency_contact_phone:
        phones.append(patient.emergency_contact_phone)
    for fc in contacts:
        if _normalize_phone(fc.phone) not in [_normalize_phone(p) for p in phones]:
            phones.append(fc.phone)

    # الموقع: رابط خرائط + دقة القراءة ووقتها كما أرسلها الجهاز، بلا ادعاء دقة
    accuracy = data.get('accuracy_m')
    located_at = data.get('located_at') or ''
    if alert.latitude and alert.longitude:
        maps_url = f'https://www.google.com/maps?q={alert.latitude},{alert.longitude}'
        if accuracy:
            loc_label = f'{maps_url}\nدقة الموقع: ±{round(float(accuracy))} متر'
            if float(accuracy) > 100:
                loc_label += ' (موقع تقريبي)'
        else:
            loc_label = f'{maps_url}\nدقة الموقع: غير معروفة'
        if located_at:
            loc_label += f'\nوقت قراءة الموقع: {located_at}'
    else:
        loc_label = 'الموقع غير متاح (لم يُسمح بمشاركته أو تعذر تحديده)'

    patient_name = f"{patient.first_name} {patient.last_name}" if patient else current_user.email
    summary, _chronic = _card_summary(patient)
    message = (
        f'{patient_name} يحتاج مساعدة طارئة الآن.\n'
        f'الموقع: {loc_label}\n'
        f'بطاقة الطوارئ:\n{summary}'
    )

    notified = 0
    push_sent = 0
    seen_users = set()
    for phone in phones:
        user_match = _find_user_by_phone(phone)
        if user_match and user_match.id != current_user.id and user_match.id not in seen_users:
            seen_users.add(user_match.id)
            _make_notification(
                user_match.id,
                f'🆘 إنذار طوارئ من {patient_name}',
                message,
                'emergency', alert.id,
            )
            push_sent += _send_push(
                user_match.id,
                f'🆘 إنذار طوارئ من {patient_name}',
                'يحتاج مساعدة طارئة الآن — افتح صحتي لعرض الموقع وبطاقة الطوارئ',
            )
            notified += 1

    # سجل عند المرسل
    _make_notification(
        current_user.id,
        'تم إطلاق إنذار الطوارئ',
        f'وصل الإنذار داخل صحتي إلى {notified} جهة اتصال مشتركة'
        + (f'، وإشعار فوري إلى {push_sent} جهاز' if push_sent else '')
        + '.\n' + message,
        'emergency', alert.id,
    )

    alert.family_notified = notified > 0
    alert.notified_at     = datetime.utcnow() if notified > 0 else None
    db.session.commit()

    return jsonify({
        'message':      'تم إرسال SOS بنجاح',
        'alert':        alert.to_dict(),
        'notified':     notified,
        'push_sent':    push_sent,
        'contacts_count': len(phones),
        'recipient_in_app': notified > 0,
    }), 201


# ─────────────────────────────────────────────────────────
# طلب إسعاف
# ─────────────────────────────────────────────────────────

@emergency_bp.route('/emergency/ambulance', methods=['POST'])
@token_required
def request_ambulance(current_user):
    """تسجيل طلب إسعاف."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'message': 'بيانات طلب الإسعاف يجب أن تكون JSON صحيحة'}), 400
    patient = Patient.query.filter_by(user_id=current_user.id).first()

    if not data.get('location_text') and not (data.get('latitude') and data.get('longitude')):
        return jsonify({'message': 'الموقع مطلوب'}), 400

    alert = EmergencyAlert(
        user_id        = current_user.id,
        patient_id     = patient.id if patient else None,
        alert_type     = 'ambulance_request',
        latitude       = data.get('latitude'),
        longitude      = data.get('longitude'),
        location_text  = data.get('location_text', ''),
        emergency_type = data.get('emergency_type', 'غير محدد'),
        severity       = data.get('severity', 'urgent'),
        description    = data.get('description', ''),
        caller_name    = data.get('caller_name', ''),
        caller_phone   = data.get('caller_phone', ''),
        status         = 'active',
    )
    db.session.add(alert)
    db.session.commit()

    return jsonify({
        'message': 'تم إرسال طلب الإسعاف',
        'alert':   alert.to_dict(),
        'ref_number': f"EMG-{alert.id:05d}",
    }), 201


# ─────────────────────────────────────────────────────────
# سجل التنبيهات
# ─────────────────────────────────────────────────────────

@emergency_bp.route('/emergency/alerts', methods=['GET'])
@token_required
def list_alerts(current_user):
    alerts = EmergencyAlert.query.filter_by(user_id=current_user.id)\
                                 .order_by(EmergencyAlert.created_at.desc()).limit(20).all()
    return jsonify([a.to_dict() for a in alerts]), 200


@emergency_bp.route('/emergency/alerts/<int:alert_id>/resolve', methods=['PUT'])
@token_required
def resolve_alert(current_user, alert_id):
    alert = EmergencyAlert.query.filter_by(id=alert_id, user_id=current_user.id).first_or_404()
    alert.status = 'resolved'
    db.session.commit()
    return jsonify(alert.to_dict()), 200


@emergency_bp.route('/emergency/alerts/<int:alert_id>', methods=['PUT'])
@token_required
def update_alert(current_user, alert_id):
    """تحديث ملاحظات وموقع وبيانات تنبيه الطوارئ قبل إغلاقه."""
    alert = EmergencyAlert.query.filter_by(
        id=alert_id, user_id=current_user.id
    ).first()
    if not alert:
        return jsonify({'message': 'التنبيه غير موجود'}), 404
    if alert.status == 'resolved':
        return jsonify({'message': 'لا يمكن تعديل تنبيه مغلق'}), 400

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'message': 'بيانات التنبيه يجب أن تكون JSON صحيحة'}), 400
    for field in (
        'emergency_type', 'severity', 'description', 'location_text',
        'caller_name', 'caller_phone',
    ):
        if field in data:
            setattr(alert, field, data[field])
    for field in ('latitude', 'longitude'):
        if field in data:
            try:
                setattr(
                    alert,
                    field,
                    float(data[field]) if data[field] not in (None, '') else None,
                )
            except (TypeError, ValueError):
                return jsonify({'message': 'إحداثيات الموقع غير صالحة'}), 400
    db.session.commit()
    return jsonify({'message': 'تم تحديث بيانات الطوارئ', 'alert': alert.to_dict()}), 200


# ─────────────────────────────────────────────────────────
# جهات الاتصال الأسرية
# ─────────────────────────────────────────────────────────

@emergency_bp.route('/emergency/family-contacts', methods=['GET'])
@token_required
def list_family_contacts(current_user):
    contacts = FamilyContact.query.filter_by(user_id=current_user.id).all()
    return jsonify([c.to_dict() for c in contacts]), 200


@emergency_bp.route('/emergency/family-contacts', methods=['POST'])
@token_required
def add_family_contact(current_user):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'message': 'بيانات جهة الاتصال يجب أن تكون JSON صحيحة'}), 400
    if not isinstance(data.get('name'), str) or not isinstance(data.get('phone'), str) or not data.get('name').strip() or not data.get('phone').strip():
        return jsonify({'message': 'الاسم والهاتف مطلوبان'}), 400

    # حد أقصى 5 جهات
    if FamilyContact.query.filter_by(user_id=current_user.id).count() >= 5:
        return jsonify({'message': 'الحد الأقصى 5 جهات أسرية'}), 400

    # إذا طلب الجعلها أساسية، احذف التأشير من الأخريات
    if data.get('is_primary'):
        FamilyContact.query.filter_by(user_id=current_user.id, is_primary=True)\
                           .update({'is_primary': False})

    contact = FamilyContact(
        user_id      = current_user.id,
        name         = data['name'],
        phone        = data['phone'],
        relationship = data.get('relationship', ''),
        is_primary   = bool(data.get('is_primary', False)),
    )
    db.session.add(contact)
    db.session.commit()
    return jsonify(contact.to_dict()), 201


@emergency_bp.route('/emergency/family-contacts/<int:contact_id>', methods=['DELETE'])
@token_required
def delete_family_contact(current_user, contact_id):
    contact = FamilyContact.query.filter_by(id=contact_id, user_id=current_user.id).first_or_404()
    db.session.delete(contact)
    db.session.commit()
    return jsonify({'message': 'تم الحذف'}), 200


@emergency_bp.route('/emergency/notify-family/<int:alert_id>', methods=['POST'])
@token_required
def notify_family(current_user, alert_id):
    """إرسال إشعار داخلي لجهات العائلة المسجلة بالتطبيق."""
    alert   = EmergencyAlert.query.filter_by(id=alert_id, user_id=current_user.id).first_or_404()
    patient = Patient.query.filter_by(user_id=current_user.id).first()

    contacts  = FamilyContact.query.filter_by(user_id=current_user.id).all()
    if not contacts:
        return jsonify({'message': 'لا توجد جهات عائلة مضافة'}), 400

    loc_label    = alert.location_text or (
        f"{alert.latitude:.5f}, {alert.longitude:.5f}" if alert.latitude else 'غير محدد'
    )
    patient_name = f"{patient.first_name} {patient.last_name}" if patient else current_user.email
    notified = 0

    for fc in contacts:
        user_match = User.query.filter(User.email == fc.phone).first()  # fallback email match
        if not user_match:
            user_match = User.query.filter(getattr(User, 'phone', None) == fc.phone).first() \
                         if hasattr(User, 'phone') else None
        if user_match:
            _make_notification(
                user_match.id,
                f'🆘 طوارئ: {patient_name}',
                f'تنبيه طوارئ صادر.\nالنوع: {alert.emergency_type}\nالموقع: {loc_label}',
                'emergency', alert.id,
            )
            notified += 1

    alert.family_notified = True
    alert.notified_at     = datetime.utcnow()
    db.session.commit()

    return jsonify({
        'message':  f'تم إرسال الإشعار لـ {notified} من {len(contacts)} جهة',
        'notified': notified,
        'total':    len(contacts),
        'note':     'يُرسَل الإشعار فقط لجهات مسجلة في التطبيق بنفس رقم الهاتف',
    }), 200


# ─────────────────────────────────────────────────────────
# بطاقة الطوارئ: عرض وتعديل (للمستخدم المسجل، بياناته وحده)
# ─────────────────────────────────────────────────────────

@emergency_bp.route('/emergency/card', methods=['GET'])
@token_required
def get_emergency_card(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    info = _patient_emergency_info(patient)
    info['emergency_contact_name'] = patient.emergency_contact_name or ''
    info['emergency_contact_phone'] = patient.emergency_contact_phone or ''
    info['blood_type'] = patient.blood_type or ''
    return jsonify({'card': info}), 200


@emergency_bp.route('/emergency/card', methods=['PUT'])
@token_required
def update_emergency_card(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    data = request.get_json(silent=True) or {}
    if 'blood_type' in data:
        value = (data['blood_type'] or '').strip().upper()
        if value and value not in ('A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'):
            return jsonify({'message': 'فصيلة دم غير صحيحة'}), 400
        patient.blood_type = value or None
    if 'emergency_contact_name' in data:
        patient.emergency_contact_name = (data['emergency_contact_name'] or '').strip()[:100] or None
    if 'emergency_contact_phone' in data:
        patient.emergency_contact_phone = (data['emergency_contact_phone'] or '').strip()[:20] or None
    db.session.commit()
    info = _patient_emergency_info(patient)
    info['emergency_contact_name'] = patient.emergency_contact_name or ''
    info['emergency_contact_phone'] = patient.emergency_contact_phone or ''
    info['blood_type'] = patient.blood_type or ''
    return jsonify({'success': True, 'card': info}), 200
