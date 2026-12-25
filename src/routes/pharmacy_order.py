"""
مسارات طلبات الأدوية من الصيدلية — Sprint X Feature 3

POST   /api/pharmacy-orders                      — إنشاء طلب (multipart يدعم رفع صورة وصفة)
GET    /api/pharmacies/providers                 — قائمة الصيدليات المعتمدة على المنصة
GET    /api/pharmacy-orders                      — قائمة طلبات المريض
GET    /api/pharmacy-orders/<id>                 — تفاصيل طلب
PUT    /api/pharmacy-orders/<id>/confirm         — الصيدلية تؤكد الطلب
PUT    /api/pharmacy-orders/<id>/dispense        — الصيدلية تؤكد الصرف (استلام من الصيدلية فقط)
PUT    /api/pharmacy-orders/<id>/assign-courier  — الصيدلية ترسل مندوب توصيل (طلبات التوصيل)
PUT    /api/pharmacy-orders/<id>/delivered       — تأكيد التوصيل (المريض أو الصيدلية)
PUT    /api/pharmacy-orders/<id>/cancel          — إلغاء الطلب
"""
import os
import json
import math
import uuid
from datetime import datetime, timedelta

from flask import Blueprint, request, jsonify, send_from_directory, g
from sqlalchemy import inspect, text
from werkzeug.utils import secure_filename

from src.models.user import db, User
from src.models.patient import Patient
from src.models.provider import ProviderRegistration
from src.models.medication import PharmacyOrder
from src.models.notification import Notification
from src.routes.auth import token_required
from src.geo import distance_km as _geo_distance_km, parse_coords

pharmacy_order_bp = Blueprint('pharmacy_order', __name__)

RETURN_WINDOW_DAYS = 14

_RETURN_COLUMNS = {
    'return_status': "VARCHAR(30) DEFAULT 'none'",
    'return_reason': 'TEXT',
    'return_requested_at': 'TIMESTAMP',
    'return_decision_note': 'TEXT',
    'return_decided_at': 'TIMESTAMP',
    'return_completed_at': 'TIMESTAMP',
}
_return_columns_ready = False


@pharmacy_order_bp.before_request
def _ensure_return_columns():
    """إصلاح ذاتي: أعمدة الاسترجاع قد لا تكون في قاعدة الإنتاج بعد
    (التطبيق لا يشغّل migrations عند الإقلاع على Vercel)."""
    global _return_columns_ready
    if _return_columns_ready:
        return None
    try:
        existing = {c['name'] for c in inspect(db.engine).get_columns('pharmacy_orders')}
        for name, ddl in _RETURN_COLUMNS.items():
            if name not in existing:
                db.session.execute(text(
                    f'ALTER TABLE pharmacy_orders ADD COLUMN {name} {ddl}'))
        db.session.commit()
        _return_columns_ready = True
    except Exception:
        db.session.rollback()
    return None


DEMO_EMAIL_DOMAINS = ('@sahty.app', '@sehaty.com', '@example.com')

def _is_unpublished_admin_registration(reg):
    details = reg.details if isinstance(reg.details, dict) else {}
    return bool(details.get('admin_role_account')) and not details.get('published')


def _is_demo_registration(reg):
    owner = User.query.get(reg.user_id) if reg else None
    email = (owner.email or '').strip().lower() if owner else ''
    name = reg.legal_name or ''
    return email.endswith(DEMO_EMAIL_DOMAINS) or 'تجريبي' in name or 'demo' in name.lower()

def _current_pharmacy_id(current_user):
    registration = ProviderRegistration.query.filter_by(
        user_id=current_user.id,
        provider_type='pharmacy',
        status='approved',
    ).first()
    return registration.id if registration else None


def _can_access_order(current_user, order):
    role = getattr(g, 'current_role', current_user.user_type)
    if role in ('admin', 'super_admin'):
        return True
    if role == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        return bool(patient and order.patient_id == patient.id)
    if role == 'pharmacy':
        pharmacy_id = _current_pharmacy_id(current_user)
        return bool(pharmacy_id and order.preferred_pharmacy_id == pharmacy_id)
    return False


UPLOAD_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'static', 'uploads')
ALLOWED_IMG = {'pdf', 'jpg', 'jpeg', 'png', 'gif', 'webp'}


def _ensure_dir(subdir):
    path = os.path.join(UPLOAD_ROOT, subdir)
    os.makedirs(path, exist_ok=True)
    return path


def _save_file(file_storage, subdir):
    from src.services.legacy_upload import save_legacy_upload
    from src.services.storage_service import StorageError
    try:
        return save_legacy_upload(
            file_storage, subdir, ALLOWED_IMG, UPLOAD_ROOT)
    except StorageError:
        return None, None



def _record_order_event(order, to_status, current_user, previous, note=None):
    from src.models.provider_foundation import record_request_event
    reg = ProviderRegistration.query.get(order.preferred_pharmacy_id) \
        if order.preferred_pharmacy_id else None
    record_request_event(
        'pharmacy_order', order.id, to_status, changed_by=current_user,
        from_status=previous,
        provider_user_id=reg.user_id if reg else None,
        provider_role='pharmacy', note=note)

def _notify(user_id, title, message, ref_id=None):
    db.session.add(Notification(
        user_id=user_id, title=title, message=message,
        type='pharmacy_order', reference_id=ref_id, reference_type='pharmacy_order',
    ))



# ─────────────────────────────────────────
# صيدليات المنصة المعتمدة (لاختيار الصيدلية عند إنشاء الطلب)
# ─────────────────────────────────────────

def _registration_coords(reg):
    """إحداثيات الصيدلية إن حددتها بنفسها — لا اختراع لموقع."""
    return reg.coords


@pharmacy_order_bp.route('/pharmacies/providers', methods=['GET'])
@token_required
def list_pharmacy_providers(current_user):
    """صيدليات المنصة المعتمدة فقط، مع بحث بالاسم/المدينة وترتيب
    بالأقرب عند تمرير lat/lng (لمن سجّلت إحداثياتها فقط)."""
    rows = ProviderRegistration.query.filter_by(
        provider_type='pharmacy',
        status='approved',
    ).order_by(ProviderRegistration.legal_name.asc()).all()
    # مصدر الحقيقة الواحد (Phase 2): ظاهر ويستقبل فعلًا فقط —
    # موقوف الاستقبال/الحذف المعلق لا يظهر في قائمة الاختيار.
    from src.services.provider_approval import provider_status_effective
    rows = [r for r in rows
            if provider_status_effective(r.user_id, 'pharmacy')['accepting_orders']]

    query = (request.args.get('q') or '').strip().lower()
    if query:
        rows = [r for r in rows if query in ' '.join(
            [r.legal_name or '', r.city or '', r.address or '']).lower()]

    user_coords = parse_coords(request.args.get('lat'), request.args.get('lng'))
    has_location = user_coords is not None
    user_lat, user_lng = user_coords if has_location else (None, None)

    result = []
    for r in rows:
        coords = _registration_coords(r)
        from src.routes.provider_foundation import _rating_summary
        result.append({
            'id': r.id, 'user_id': r.user_id,
            'rating_summary': _rating_summary(r.user_id, 'pharmacy'),
            'name': r.legal_name, 'city': r.city or '',
            'address': r.address or '',
            'has_coordinates': coords is not None,
            'has_precise_location': coords is not None,
            'distance_km': (_geo_distance_km(user_lat, user_lng, *coords)
                            if has_location and coords else None),
        })
    if has_location:
        result.sort(key=lambda p: (p['distance_km'] is None,
                                   p['distance_km'] if p['distance_km'] is not None else 0,
                                   p['name']))
    return jsonify(result), 200


def _normalize_medications(meds):
    """بنود الطلب الحر: اسم + تركيز + شكل + كمية + ملاحظات، بحدود واضحة.
    يرجع (قائمة منظفة, رسالة خطأ أو None)."""
    if not isinstance(meds, list):
        return None, 'قائمة الأدوية غير صالحة'
    if len(meds) > 20:
        return None, 'الحد الأقصى 20 دواء في الطلب الواحد'
    cleaned = []
    for item in meds:
        if not isinstance(item, dict):
            return None, 'بيانات دواء غير صالحة في الطلب'
        name = str(item.get('name') or '').strip()
        if not name:
            continue
        # payload قديم: dosage كانت التركيز. جديد: dose جرعة و
        # instructions طريقة، والتركيز مستقل — المفاتيح القديمة تبقى
        dose = str(item.get('dose') or '').strip()
        concentration = str(
            item.get('concentration')
            or ('' if dose else item.get('dosage')) or '').strip()
        cleaned.append({
            'name': name[:200],
            'concentration': concentration[:100],
            'dosage': (dose or concentration)[:200],
            'dose': dose[:200],
            'instructions': str(
                item.get('instructions') or '').strip()[:500],
            'form': str(item.get('form') or '').strip()[:50],
            'quantity': str(item.get('quantity') or '').strip()[:100],
            'notes': str(item.get('notes') or '').strip()[:500],
            'drug_id': item.get('drug_id') if isinstance(
                item.get('drug_id'), int) else None,
            'name_en': str(item.get('name_en') or '').strip()[:300],
            'active_ingredient': str(
                item.get('active_ingredient') or '').strip()[:300],
            'route': str(item.get('route') or '').strip()[:80],
            'reference_price_egp': item.get('reference_price_egp')
            if isinstance(item.get('reference_price_egp'),
                          (int, float)) else None,
            'sensitive': bool(item.get('sensitive')),
            'manual': bool(item.get('manual')),
        })
    return cleaned, None


# ─────────────────────────────────────────
# إنشاء طلب
# ─────────────────────────────────────────

@pharmacy_order_bp.route('/pharmacy-orders', methods=['POST'])
@token_required
def create_pharmacy_order(current_user):
    """
    يقبل multipart/form-data أو JSON.
    order_type: paper_prescription | manual | from_prescription
    """
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'ملف المريض غير موجود'}), 404

    if request.is_json:
        data = request.get_json(silent=True) or {}
    else:
        data = request.form.to_dict()

    order_type = data.get('order_type', 'manual')
    if order_type not in ('paper_prescription', 'manual', 'from_prescription'):
        return jsonify({'message': 'نوع الطلب غير صالح'}), 400
    if order_type == 'paper_prescription' and 'prescription_image' not in request.files:
        return jsonify({'message': 'صورة الروشتة مطلوبة لهذا النوع من الطلبات'}), 400

    # الأدوية (JSON string)
    meds_raw = data.get('medications_json', '[]')
    if isinstance(meds_raw, str):
        try:
            meds = json.loads(meds_raw)
        except Exception:
            meds = []
    else:
        meds = meds_raw if isinstance(meds_raw, list) else []

    # وصفة المنصة: أي ربط بوصفة لازم يكون لوصفة المريض نفسه ونشطة
    # (مش ملغاة ولا مصروفة)، والأدوية بتتسحب من بنودها كما هي —
    # المريض ما يقدرش يعدّل جرعة أو يضيف دواء على طلب وصفة.
    source_rx_id = None
    if data.get('source_prescription_id'):
        try:
            source_rx_id = int(data['source_prescription_id'])
        except (TypeError, ValueError):
            return jsonify({'message': 'الوصفة المختارة غير صالحة'}), 400
    if order_type == 'from_prescription' and not source_rx_id:
        return jsonify({'message': 'اختر الوصفة أولًا لطلب شراء أدويتها'}), 400
    if source_rx_id:
        from src.models.prescription import Prescription, PrescriptionItem
        rx = Prescription.query.get(source_rx_id)
        if not rx:
            return jsonify({'message': 'الوصفة المختارة غير موجودة'}), 404
        if rx.patient_id != patient.id:
            return jsonify({'message': 'هذه الوصفة ليست من وصفاتك'}), 403
        if rx.status == 'cancelled':
            return jsonify({'message': 'هذه الوصفة ملغاة ولا يمكن طلب شراء أدويتها'}), 400
        if rx.status == 'dispensed':
            return jsonify({'message': 'هذه الوصفة تم صرفها بالفعل'}), 400
        if order_type == 'from_prescription':
            items = PrescriptionItem.query.filter_by(prescription_id=rx.id).all()
            meds = [{
                'name': i.drug_name,
                'generic_name': i.generic_name or '',
                'dosage': i.dosage,
                'form': i.form or '',
                'frequency': i.frequency,
                'duration': i.duration or '',
                'quantity': i.quantity or '',
                'notes': i.instructions or '',
            } for i in items]

    if order_type != 'from_prescription':
        meds, meds_error = _normalize_medications(meds)
        if meds_error:
            return jsonify({'message': meds_error}), 400
    if not meds and order_type != 'paper_prescription':
        return jsonify({'message': 'يجب تحديد دواء واحد على الأقل'}), 400

    # الصيدلية المختارة: يجب أن تكون id تسجيل مزوّد معتمَد على المنصة.
    # id منشأة الدليل العام لا يصلح هنا — مساحة id مختلفة تماماً،
    # وكان إرساله هو ما يجعل الصيدلية لا ترى الطلبات الموجّهة إليها.
    if not data.get('preferred_pharmacy_id'):
        return jsonify({'message': 'اختر صيدلية مسجلة على المنصة أولًا. لو مفيش صيدلية متاحة، استخدم دليل الصيدليات للاتصال أو واتساب مباشرة.'}), 400
    preferred_pharmacy_id = None
    if data.get('preferred_pharmacy_id'):
        try:
            preferred_pharmacy_id = int(data['preferred_pharmacy_id'])
        except (TypeError, ValueError):
            return jsonify({'message': 'الصيدلية المختارة غير صالحة'}), 400
        reg = ProviderRegistration.query.filter_by(
            id=preferred_pharmacy_id, provider_type='pharmacy',
        ).first()
        # طلب API مباشر لصيدلية غير ظاهرة/غير مستقبلة يرفضه الخادم
        # 409 بنفس سبب الشارة (Phase 2) — لا طلب في الفراغ.
        from src.services.provider_approval import (
            provider_status_effective)
        _status = (provider_status_effective(reg.user_id, 'pharmacy')
                   if reg else None)
        if not reg or not (_status['visible']
                           and _status['accepting_orders']):
            return jsonify({
                'code': 'ORDER_NO_PROVIDER',
                'message': ('الصيدلية المختارة غير متاحة لاستقبال '
                            'الطلبات حاليًا'
                            + (f" — {_status['reason_ar']}"
                               if _status else '')
                            + '. اختر صيدلية حقيقية مسجلة على المنصة '
                            'أو تواصل من الدليل.'),
                'reason_code': _status['reason_code'] if _status else None,
            }), 409

    fulfillment_method = data.get('fulfillment_method', 'pickup')
    if fulfillment_method not in ('pickup', 'delivery'):
        return jsonify({'message': 'طريقة الاستلام غير صالحة'}), 400
    if fulfillment_method == 'delivery' and not (data.get('delivery_address') or '').strip():
        return jsonify({'message': 'اكتب عنوان التوصيل أولًا'}), 400

    order = PharmacyOrder(
        patient_id=patient.id,
        order_type=order_type,
        source_prescription_id=source_rx_id,
        medications_json=json.dumps(meds, ensure_ascii=False),
        preferred_pharmacy_name=reg.legal_name,
        preferred_pharmacy_id=preferred_pharmacy_id,
        fulfillment_method=fulfillment_method,
        delivery_address=data.get('delivery_address'),
        notes=data.get('notes'),
        flow_status='submitted', submitted_at=datetime.utcnow(),
        status='pending',
    )
    db.session.add(order)
    db.session.flush()

    # رفع صورة الوصفة الورقية
    if order_type == 'paper_prescription' and 'prescription_image' in request.files:
        saved_name, _ = _save_file(request.files['prescription_image'], 'prescription_images')
        if saved_name:
            order.prescription_image_path = saved_name
            order.prescription_image_name = request.files['prescription_image'].filename
    db.session.commit()

    reg = ProviderRegistration.query.get(preferred_pharmacy_id)
    if reg:
        _notify(reg.user_id, 'طلب دواء جديد', f'وصلك طلب دواء جديد رقم #{order.id} على صحتي.', order.id)
    _notify(
        patient.user_id,
        'تم إرسال طلب الدواء',
        f'تم إرسال طلب الدواء رقم #{order.id} إلى الصيدلية. سنخطرك عند التأكيد.',
        order.id,
    )
    db.session.commit()
    return jsonify(order.to_dict()), 201


# ─────────────────────────────────────────
# قائمة الطلبات
# ─────────────────────────────────────────

@pharmacy_order_bp.route('/pharmacy-orders', methods=['GET'])
@token_required
def list_pharmacy_orders(current_user):
    role = getattr(g, 'current_role', current_user.user_type)
    if role == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if not patient:
            return jsonify([]), 200
        q = PharmacyOrder.query.filter_by(patient_id=patient.id)
    elif role == 'pharmacy':
        pharmacy_id = _current_pharmacy_id(current_user)
        if not pharmacy_id:
            return jsonify([]), 200
        q = PharmacyOrder.query.filter_by(preferred_pharmacy_id=pharmacy_id)
    elif role in ('admin', 'super_admin'):
        q = PharmacyOrder.query
    else:
        return jsonify({'message': 'غير مصرح'}), 403

    status_filter = request.args.get('status')
    if status_filter:
        q = q.filter_by(status=status_filter)

    orders = q.order_by(PharmacyOrder.created_at.desc()).all()
    return jsonify([o.to_dict() for o in orders]), 200


@pharmacy_order_bp.route('/pharmacy-orders/<int:order_id>', methods=['GET'])
@token_required
def get_pharmacy_order(current_user, order_id):
    order = PharmacyOrder.query.get_or_404(order_id)
    if not _can_access_order(current_user, order):
        return jsonify({'message': 'غير مصرح'}), 403
    return jsonify(order.to_dict()), 200


# ─────────────────────────────────────────
# إجراءات الصيدلية
# ─────────────────────────────────────────

@pharmacy_order_bp.route('/pharmacy-orders/<int:order_id>/confirm', methods=['PUT'])
@token_required
def confirm_pharmacy_order(current_user, order_id):
    role = getattr(g, 'current_role', current_user.user_type)
    if role not in ('admin', 'super_admin', 'pharmacy'):
        return jsonify({'message': 'غير مصرح'}), 403
    order = PharmacyOrder.query.get_or_404(order_id)
    if role == 'pharmacy' and not _can_access_order(current_user, order):
        return jsonify({'message': 'غير مصرح'}), 403
    if order.status != 'pending':
        return jsonify({'message': 'الطلب ليس في حالة انتظار'}), 400
    _prev = order.status
    order.status = 'confirmed'
    _record_order_event(order, 'confirmed', current_user, _prev)
    order.updated_at = datetime.utcnow()
    db.session.commit()

    patient = Patient.query.get(order.patient_id)
    if patient:
        _notify(patient.user_id, 'تأكيد طلب الدواء', 'تم تأكيد طلب الدواء من الصيدلية. سيتم التحضير قريباً.', order.id)
        db.session.commit()
    return jsonify(order.to_dict()), 200


@pharmacy_order_bp.route('/pharmacy-orders/<int:order_id>/dispense', methods=['PUT'])
@token_required
def dispense_pharmacy_order(current_user, order_id):
    role = getattr(g, 'current_role', current_user.user_type)
    if role not in ('admin', 'super_admin', 'pharmacy'):
        return jsonify({'message': 'غير مصرح'}), 403
    order = PharmacyOrder.query.get_or_404(order_id)
    if role == 'pharmacy' and not _can_access_order(current_user, order):
        return jsonify({'message': 'غير مصرح'}), 403
    if order.status not in ('pending', 'confirmed'):
        return jsonify({'message': 'لا يمكن صرف هذا الطلب في حالته الحالية'}), 400
    if order.fulfillment_method == 'delivery':
        return jsonify({'message': 'طلبات التوصيل تُصرف بإرسال مندوب توصيل، وليس من هنا'}), 400
    _prev = order.status
    order.status = 'dispensed'
    _record_order_event(order, 'dispensed', current_user, _prev)
    order.dispensed_at = datetime.utcnow()
    order.updated_at = datetime.utcnow()
    db.session.commit()

    patient = Patient.query.get(order.patient_id)
    if patient:
        _notify(patient.user_id, 'تم صرف الدواء', 'تم صرف طلب الدواء بنجاح. يمكنك استلامه من الصيدلية.', order.id)
        db.session.commit()
    return jsonify(order.to_dict()), 200



# ─────────────────────────────────────────
# إرسال مندوب توصيل (الصيدلية — طلبات التوصيل فقط)
# ─────────────────────────────────────────

@pharmacy_order_bp.route('/pharmacy-orders/<int:order_id>/assign-courier', methods=['PUT'])
@token_required
def assign_courier(current_user, order_id):
    """الصيدلية ترسل مندوب توصيل: يُصرف الدواء للمندوب ويخرج الطلب للتوصيل."""
    role = getattr(g, 'current_role', current_user.user_type)
    if role not in ('admin', 'super_admin', 'pharmacy'):
        return jsonify({'message': 'غير مصرح'}), 403
    order = PharmacyOrder.query.get_or_404(order_id)
    if role == 'pharmacy' and not _can_access_order(current_user, order):
        return jsonify({'message': 'غير مصرح'}), 403
    if order.status != 'confirmed':
        return jsonify({'message': 'يُرسَل المندوب للطلبات المؤكدة فقط'}), 400
    if order.fulfillment_method != 'delivery':
        return jsonify({'message': 'إرسال المندوب لطلبات التوصيل إلى المنزل فقط'}), 400
    data = request.get_json(silent=True) or {}
    courier_name = (data.get('courier_name') or '').strip()
    courier_phone = (data.get('courier_phone') or '').strip()
    if not courier_name or not courier_phone:
        return jsonify({'message': 'اسم المندوب ورقم هاتفه مطلوبان'}), 400
    order.courier_name = courier_name
    order.courier_phone = courier_phone
    order.courier_notes = data.get('courier_notes') or None
    _prev = order.status
    order.status = 'out_for_delivery'
    _record_order_event(order, 'out_for_delivery', current_user, _prev)
    order.dispensed_at = datetime.utcnow()
    order.out_for_delivery_at = datetime.utcnow()
    order.updated_at = datetime.utcnow()
    db.session.commit()

    patient = Patient.query.get(order.patient_id)
    if patient:
        _notify(patient.user_id, 'طلبك في الطريق',
                f'خرج طلب الدواء للتوصيل مع المندوب {courier_name} ({courier_phone}).', order.id)
        db.session.commit()
    return jsonify(order.to_dict()), 200


# ─────────────────────────────────────────
# تأكيد التوصيل (المريض يؤكد الاستلام، أو الصيدلية تؤكد التوصيل)
# ─────────────────────────────────────────

@pharmacy_order_bp.route('/pharmacy-orders/<int:order_id>/delivered', methods=['PUT'])
@token_required
def mark_delivered(current_user, order_id):
    order = PharmacyOrder.query.get_or_404(order_id)
    if not _can_access_order(current_user, order):
        return jsonify({'message': 'غير مصرح'}), 403
    if order.status != 'out_for_delivery':
        return jsonify({'message': 'الطلب ليس في حالة توصيل'}), 400
    _prev = order.status
    order.status = 'delivered'
    _record_order_event(order, 'delivered', current_user, _prev)
    order.delivered_at = datetime.utcnow()
    order.updated_at = datetime.utcnow()
    db.session.commit()

    role = getattr(g, 'current_role', current_user.user_type)
    if role in ('admin', 'super_admin', 'pharmacy'):
        patient = Patient.query.get(order.patient_id)
        if patient:
            _notify(patient.user_id, 'تم توصيل طلبك', 'تم توصيل طلب الدواء إليك بنجاح.', order.id)
            db.session.commit()
    return jsonify(order.to_dict()), 200


@pharmacy_order_bp.route('/pharmacy-orders/<int:order_id>/cancel', methods=['PUT'])
@token_required
def cancel_pharmacy_order(current_user, order_id):
    order = PharmacyOrder.query.get_or_404(order_id)
    if not _can_access_order(current_user, order):
        return jsonify({'message': 'غير مصرح'}), 403
    if order.status not in ('pending', 'confirmed'):
        return jsonify({'message': 'لا يمكن إلغاء الطلب بعد بدء تنفيذه. للطلب المستلم يمكنك طلب استرجاع.'}), 400
    data = request.get_json(silent=True) or {}
    _prev = order.status
    order.status = 'cancelled'
    _record_order_event(order, 'cancelled', current_user, _prev, data.get('reason'))
    order.cancelled_reason = data.get('reason', '')
    order.updated_at = datetime.utcnow()
    db.session.commit()

    role = getattr(g, 'current_role', current_user.user_type)
    if role == 'patient':
        reg = ProviderRegistration.query.get(order.preferred_pharmacy_id) \
            if order.preferred_pharmacy_id else None
        if reg:
            _notify(reg.user_id, 'إلغاء طلب دواء',
                    f'ألغى المريض طلب الدواء رقم #{order.id}.', order.id)
            db.session.commit()
    else:
        patient = Patient.query.get(order.patient_id)
        if patient:
            _notify(patient.user_id, 'إلغاء طلب الدواء',
                    f'تم إلغاء طلب الدواء رقم #{order.id}.', order.id)
            db.session.commit()
    return jsonify(order.to_dict()), 200


# ─────────────────────────────────────────
# الاسترجاع (خلال 14 يومًا من الاستلام)
# ─────────────────────────────────────────

@pharmacy_order_bp.route('/pharmacy-orders/<int:order_id>/return-request', methods=['POST'])
@token_required
def request_return(current_user, order_id):
    role = getattr(g, 'current_role', current_user.user_type)
    order = PharmacyOrder.query.get_or_404(order_id)
    if role != 'patient' or not _can_access_order(current_user, order):
        return jsonify({'message': 'غير مصرح'}), 403
    if order.status not in ('dispensed', 'delivered'):
        return jsonify({'message': 'الاسترجاع للطلبات المستلمة فقط'}), 400
    received_at = order.delivered_at or order.dispensed_at
    if not received_at or datetime.utcnow() - received_at > timedelta(days=RETURN_WINDOW_DAYS):
        return jsonify({'message': f'انتهت مدة الاسترجاع ({RETURN_WINDOW_DAYS} يومًا من الاستلام)'}), 400
    if (order.return_status or 'none') in ('requested', 'approved', 'completed'):
        return jsonify({'message': 'يوجد طلب استرجاع قائم لهذا الطلب بالفعل'}), 400
    data = request.get_json(silent=True) or {}
    reason = (data.get('reason') or '').strip()
    if not reason:
        return jsonify({'message': 'اكتب سبب الاسترجاع أولًا'}), 400
    order.return_status = 'requested'
    order.return_reason = reason[:1000]
    order.return_requested_at = datetime.utcnow()
    order.return_decision_note = None
    order.return_decided_at = None
    order.updated_at = datetime.utcnow()
    db.session.commit()

    reg = ProviderRegistration.query.get(order.preferred_pharmacy_id) \
        if order.preferred_pharmacy_id else None
    if reg:
        _notify(reg.user_id, 'طلب استرجاع دواء',
                f'طلب المريض استرجاع طلب الدواء رقم #{order.id}. السبب: {reason[:200]}',
                order.id)
        db.session.commit()
    return jsonify(order.to_dict()), 200


@pharmacy_order_bp.route('/pharmacy-orders/<int:order_id>/return-decision', methods=['PUT'])
@token_required
def decide_return(current_user, order_id):
    role = getattr(g, 'current_role', current_user.user_type)
    if role not in ('admin', 'super_admin', 'pharmacy'):
        return jsonify({'message': 'غير مصرح'}), 403
    order = PharmacyOrder.query.get_or_404(order_id)
    if role == 'pharmacy' and not _can_access_order(current_user, order):
        return jsonify({'message': 'غير مصرح'}), 403
    data = request.get_json(silent=True) or {}
    decision = data.get('decision')
    note = (data.get('note') or '').strip()
    if decision in ('approved', 'rejected'):
        if order.return_status != 'requested':
            return jsonify({'message': 'لا يوجد طلب استرجاع بانتظار القرار'}), 400
        if decision == 'rejected' and not note:
            return jsonify({'message': 'اكتب سبب رفض الاسترجاع'}), 400
        order.return_status = decision
        order.return_decision_note = note[:1000] or None
        order.return_decided_at = datetime.utcnow()
    elif decision == 'completed':
        if order.return_status != 'approved':
            return jsonify({'message': 'يُستكمل الاسترجاع بعد موافقة الصيدلية فقط'}), 400
        order.return_status = 'completed'
        order.return_completed_at = datetime.utcnow()
        if note:
            order.return_decision_note = note[:1000]
    else:
        return jsonify({'message': 'قرار الاسترجاع غير صالح'}), 400
    order.updated_at = datetime.utcnow()
    db.session.commit()

    patient = Patient.query.get(order.patient_id)
    if patient:
        titles = {'approved': 'تمت الموافقة على الاسترجاع',
                  'rejected': 'تم رفض طلب الاسترجاع',
                  'completed': 'اكتمل الاسترجاع'}
        message = f'طلب الدواء رقم #{order.id}: {titles[decision]}.'
        if note:
            message += f' {note[:200]}'
        if decision == 'approved':
            message += ' التسوية المالية تتم مع الصيدلية مباشرة.'
        _notify(patient.user_id, titles[decision], message, order.id)
        db.session.commit()
    return jsonify(order.to_dict()), 200
