"""OrderFlow API: منظومة طلبات موحدة فوق الجداول القائمة.

POST /api/orders/quote            مراجعة سعر خادمية قبل التأكيد
POST /api/orders/<kind>           إرسال بعد تأكيد مريض صريح فقط
GET  /api/orders                  طلباتي (أو المسند لجهتي)
GET  /api/orders/<kind>/<id>      تفاصيل /orders/{kind}/{id}
POST /api/orders/<kind>/<id>/transition|price|price/approve|
     appointment|cancel           إجراءات مقيدة بالدور والإسناد
GET  /api/provider/orders         لوحة جهة: المسند فقط
GET/PUT/DELETE /api/orders/drafts/<kind>   مسودة مستقلة
GET/PUT/DELETE /api/orders/location        موقع موحد بموافقة
لا طلب في الفراغ: جهة غير مسجلة/غير معتمدة/لا تقدم العنصر = رفض
خادمي صريح، والواجهة تقفل الزر بنفس الرسالة.
"""
import json
from datetime import datetime, timedelta

from flask import Blueprint, Response, g, jsonify, request
from sqlalchemy import or_

from src.models.user import db
from src.routes.auth import token_required
from src.services import order_flow as of

order_flow_bp = Blueprint('order_flow', __name__)


@order_flow_bp.before_request
def _ensure():
    from src.models.order_flow import ensure_order_flow_tables
    ensure_order_flow_tables()
    return None


def _err(key, status=400, message=None):
    return jsonify(of.error_payload(key, message)), status


def _kind_or_404(kind):
    return kind if kind in of.CONFIGS else None


def _load(kind, order_id):
    return db.session.get(of.order_model(kind), order_id)


def _parse_dt(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(
            str(value).replace('Z', '+00:00'))
        return parsed.replace(tzinfo=None)
    except (TypeError, ValueError):
        return None


def _maybe_expire(kind, item, actor=None):
    flow = of.flow_status_of(kind, item)
    if (getattr(item, 'expires_at', None)
            and item.expires_at < datetime.utcnow()
            and flow in ('submitted', 'under_review', 'needs_action',
                         'accepted', 'scheduled')):
        of.transition(kind, item, 'expired', actor,
                      reason='انتهت صلاحية الطلب دون استكمال')
        db.session.commit()


# ── كتالوج وبحث واحد عربي/إنجليزي ────────────────────────────
@order_flow_bp.route('/orders/catalog/<kind>', methods=['GET'])
@token_required
def catalog(current_user, kind):
    if not _kind_or_404(kind):
        return _err('no_item', 404, 'نوع طلب غير معروف.')
    q = (request.args.get('q') or '').strip()
    try:
        limit = min(50, max(1, int(request.args.get('limit', 10))))
        offset = max(0, int(request.args.get('offset', 0)))
    except ValueError:
        limit, offset = 10, 0
    if len(q) < 2:
        return jsonify({'items': [], 'has_more': False})
    items = []
    if kind in ('lab', 'radiology'):
        from src.models.lab_imaging import ImagingExam, LabTestCatalog
        from src.services.lab_imaging import search_catalog
        model = LabTestCatalog if kind == 'lab' else ImagingExam
        rows = search_catalog(model, q, limit=offset + limit + 1)
        for row in rows[offset:offset + limit]:
            items.append({
                'item_id': row.id, 'name_ar': row.name_ar,
                'name_en': row.name_en,
                'category': getattr(row, 'category', None)
                or getattr(row, 'modality', None),
                'body_part': getattr(row, 'body_part', None),
                'uses_contrast': bool(getattr(row, 'uses_contrast',
                                              False)),
                # تحضير فقط بمصدر مراجع، وإلا فارغ
                'preparation': row.preparation if
                row.preparation_source else None,
                'preparation_source': row.preparation_source,
            })
        has_more = len(rows) > offset + limit
    else:
        from src.models.drugs import Drug, ensure_drug_tables
        ensure_drug_tables()
        like = f'%{q}%'
        rows = Drug.query.filter(or_(
            Drug.name_ar.ilike(like), Drug.name_en.ilike(like),
            Drug.active_ingredient.ilike(like))).limit(
                offset + limit + 1).all()
        for row in rows[offset:offset + limit]:
            items.append({
                'item_id': row.id,
                'name_ar': row.name_ar or row.name_en,
                'name_en': row.name_en,
                'category': row.dosage_form,
                'strength': row.strength,
                # مرجعي فقط — سعر الصيدلية هو المعتمد
                'reference_price_egp': row.reference_price_egp,
                'reference_price_note': 'سعر مرجعي — سعر الصيدلية '
                                        'هو المعتمد',
            })
        has_more = len(rows) > offset + limit
    return jsonify({'items': items, 'has_more': has_more})


@order_flow_bp.route('/orders/questions', methods=['GET'])
@token_required
def questions(current_user):
    kind = request.args.get('kind')
    item_id = request.args.get('item_id')
    if kind not in ('lab', 'radiology') or not str(item_id).isdigit():
        return jsonify({'questions': []})
    from src.services.lab_imaging import questions_for
    exam_kind = 'lab' if kind == 'lab' else 'imaging'
    rows = questions_for(exam_kind, int(item_id))
    return jsonify({'questions': [r.to_dict() for r in rows],
                    'note': 'إجاباتك تراجعها الجهة — لا قرار آلي '
                            'بالتشخيص أو الصبغة أو التخدير.'})


# ── مقدمون يقدمون فعلًا ──────────────────────────────────────
def _provider_offers(kind, reg, item_ids):
    """أسعار/توافر الجهة لعناصرها فقط؛ None إن لا تقدم عنصرًا مطلوبًا."""
    prices = {}
    if not item_ids:
        return prices
    if kind == 'lab':
        from src.models.lab_imaging import LabTestPrice
        rows = LabTestPrice.query.filter(
            LabTestPrice.lab_id == reg.id,
            LabTestPrice.test_id.in_(item_ids),
            LabTestPrice.in_stock.is_(True)).all()
        prices = {r.test_id: r.price_egp for r in rows}
    elif kind == 'radiology':
        from src.models.lab_imaging import ImagingPrice
        rows = ImagingPrice.query.filter(
            ImagingPrice.center_id == reg.id,
            ImagingPrice.exam_id.in_(item_ids),
            ImagingPrice.available.is_(True)).all()
        prices = {r.exam_id: r.price_egp for r in rows}
    else:
        from src.models.drugs import PharmacyDrug
        rows = PharmacyDrug.query.filter(
            or_(PharmacyDrug.provider_registration_id == reg.id,
                PharmacyDrug.pharmacy_user_id == reg.user_id),
            PharmacyDrug.drug_id.in_(item_ids),
            PharmacyDrug.is_available.is_(True)).all()
        prices = {r.drug_id: r.price_egp for r in rows}
    if set(item_ids) - set(prices):
        return None
    return prices


def _fees_of(reg, fulfillment):
    """رسوم من بيانات الجهة نفسها فقط — فارغ يعني تؤكدها الجهة."""
    details = reg.details if isinstance(reg.details, dict) else {}

    def num(key):
        value = details.get(key)
        return float(value) if isinstance(value, (int, float)) \
            and value >= 0 else None
    service = num('service_fee_egp')
    delivery = None
    if fulfillment in ('delivery', 'home'):
        delivery = num('delivery_fee_egp')
        if delivery is None:
            delivery = num('home_collection_fee_egp')
    return service, delivery


def _eligible_registrations(kind):
    from src.models.provider import ProviderRegistration
    rows = ProviderRegistration.query.filter_by(
        provider_type=of.CONFIGS[kind]['provider_type'],
        status='approved').all()
    return [r for r in rows
            if of.eligible_provider(kind, r.id) is not None]


@order_flow_bp.route('/orders/availability', methods=['GET'])
@token_required
def availability(current_user):
    out = {}
    for kind in of.CONFIGS:
        regs = _eligible_registrations(kind)
        out[kind] = {
            'available': bool(regs), 'providers_count': len(regs),
            'message': None if regs else of.ERRORS['no_provider'][1],
        }
    return jsonify({'services': out})


@order_flow_bp.route('/orders/providers/<kind>', methods=['GET'])
@token_required
def providers(current_user, kind):
    if not _kind_or_404(kind):
        return _err('no_provider', 404, 'نوع طلب غير معروف.')
    item_ids = [int(x) for x in
                (request.args.get('item_ids') or '').split(',')
                if x.strip().isdigit()]
    fulfillment = request.args.get('fulfillment') or 'pickup'
    coords = of.valid_coords(request.args.get('lat'),
                             request.args.get('lng'))
    q = (request.args.get('q') or '').strip().lower()
    result = []
    for reg in _eligible_registrations(kind):
        if q and q not in ' '.join(
                [reg.legal_name or '', reg.city or '',
                 reg.address or '']).lower():
            continue
        prices = _provider_offers(kind, reg, item_ids)
        if prices is None:
            continue  # لا تقدم العنصر فعلًا — لا تظهر
        service_fee, delivery_fee = _fees_of(reg, fulfillment)
        reg_coords = reg.coords
        details = reg.details if isinstance(reg.details, dict) else {}
        result.append({
            'registration_id': reg.id, 'name': reg.legal_name,
            'city': reg.city, 'address': reg.address,
            'phone': reg.phone,
            'distance_km': (of.distance_km(
                coords[0], coords[1], *reg_coords)
                if coords and reg_coords else None),
            'item_prices': {str(k): v for k, v in prices.items()},
            'service_fee_egp': service_fee,
            'delivery_fee_egp': delivery_fee,
            'home_service': bool(details.get('home_collection')
                                 or details.get('home_service')
                                 or details.get('delivery')),
            'working_hours_note': details.get('working_hours_note'),
        })
    result.sort(key=lambda p: (p['distance_km'] is None,
                               p['distance_km'] or 0, p['name']))
    return jsonify({
        'providers': result,
        'available': bool(result),
        'message': None if result else of.ERRORS['no_provider'][1],
    })


# ── تسعير خادمي ──────────────────────────────────────────────
def _resolve_items(kind, reg, raw_items):
    """عناصر من كتالوج/قاموس بأسعار الجهة، أو نص حر يدوي للمراجعة."""
    if not isinstance(raw_items, list) or not raw_items:
        return None, _err('no_item')
    if len(raw_items) > 20:
        return None, _err('no_item', 400,
                          'الحد الأقصى 20 عنصرًا في الطلب.')
    resolved = []
    for entry in raw_items:
        if not isinstance(entry, dict):
            return None, _err('no_item', 400, 'بيانات عنصر غير صالحة.')
        item_id = entry.get('item_id')
        manual_name = (entry.get('manual_name')
                       or entry.get('name') or '').strip()
        qty = entry.get('quantity') or 1
        if item_id:
            try:
                item_id = int(item_id)
            except (TypeError, ValueError):
                return None, _err('no_item', 400, 'عنصر غير صالح.')
            name = None
            if kind == 'lab':
                from src.models.lab_imaging import LabTestCatalog
                row = db.session.get(LabTestCatalog, item_id)
                name = row.name_ar if row else None
            elif kind == 'radiology':
                from src.models.lab_imaging import ImagingExam
                row = db.session.get(ImagingExam, item_id)
                name = row.name_ar if row else None
            else:
                from src.models.drugs import Drug
                row = db.session.get(Drug, item_id)
                name = (row.name_ar or row.name_en) if row else None
            if not name:
                return None, _err('no_item', 400,
                                  'العنصر المختار غير موجود.')
            prices = _provider_offers(kind, reg, [item_id])
            if prices is None:
                return None, _err(
                    'no_provider', 409,
                    'هذه الجهة لا تقدم العنصر المختار فعلًا — '
                    'اختر جهة أخرى من القائمة.')
            resolved.append({
                'name': name, 'item_id': item_id, 'quantity': qty,
                'unit_price_egp': prices.get(item_id),
                'manual': False, 'price_source': 'provider',
            })
        elif manual_name:
            resolved.append({
                'name': manual_name[:200], 'item_id': None,
                'quantity': qty, 'unit_price_egp': None,
                'manual': True, 'price_source': None,
            })
        else:
            return None, _err('no_item')
    return resolved, None


def _quote(kind, data):
    reg = of.eligible_provider(
        kind, data.get('provider_registration_id'))
    if reg is None:
        return None, None, _err('no_provider', 409)
    fulfillment = data.get('fulfillment') or 'pickup'
    items, err = _resolve_items(kind, reg, data.get('items'))
    if err:
        return None, None, err
    service_fee, delivery_fee = _fees_of(reg, fulfillment)
    breakdown = of.compute_breakdown(items, service_fee, delivery_fee)
    return reg, breakdown, None


@order_flow_bp.route('/orders/quote', methods=['POST'])
@token_required
def quote(current_user):
    data = request.get_json(silent=True) or {}
    kind = data.get('kind')
    if not _kind_or_404(kind):
        return _err('no_item', 404, 'نوع طلب غير معروف.')
    reg, breakdown, err = _quote(kind, data)
    if err:
        return err
    return jsonify({
        'kind': kind,
        'provider': {'registration_id': reg.id,
                     'name': reg.legal_name, 'city': reg.city,
                     'address': reg.address, 'phone': reg.phone},
        'price': {'state': 'estimated',
                  'state_label_ar': of.PRICE_LABELS_AR['estimated'],
                  'breakdown': breakdown},
        'manual_review': any(i['manual']
                             for i in breakdown['items']),
        'note': 'السعر من أسعار الجهة المعلنة؛ إن نقص سعر عنصر '
                'تؤكده الجهة ثم توافق أنت قبل التنفيذ.',
    })


# ── إرسال بعد تأكيد المريض ───────────────────────────────────
@order_flow_bp.route('/orders/<kind>', methods=['POST'])
@token_required
def submit(current_user, kind):
    if not _kind_or_404(kind):
        return _err('no_item', 404, 'نوع طلب غير معروف.')
    data = request.get_json(silent=True) or {}
    if data.get('confirmed') is not True:
        return _err('not_confirmed_by_patient', 409)
    patient = of.patient_of(current_user)
    if patient is None:
        return _err('forbidden', 403,
                    'الطلب الموحد من حساب مريض له ملف طبي.')
    from src.models.order_flow import OrderIdempotencyKey
    idem_key = (data.get('idempotency_key')
                or request.headers.get('Idempotency-Key') or '').strip()
    if idem_key:
        existing = OrderIdempotencyKey.query.filter_by(
            user_id=current_user.id, key=idem_key[:120]).first()
        if existing and existing.order_id:
            item = _load(existing.kind, existing.order_id)
            if item:
                return jsonify({
                    'order': of.serialize_order(existing.kind, item,
                                                detail=True),
                    'duplicate': True,
                    'message': 'هذا الطلب أُرسل من قبل — لم يُكرر.',
                }), 200
    reg, breakdown, err = _quote(kind, data)
    if err:
        return err
    fulfillment = data.get('fulfillment') or 'pickup'
    address = data.get('address_snapshot') or {}
    if not isinstance(address, dict):
        address = {}
    needs_address = fulfillment in ('delivery', 'home')
    if needs_address and not (address.get('address') or '').strip():
        return _err('bad_location', 400,
                    'اكتب عنوان التوصيل/السحب المنزلي أولًا.')
    # إحداثيات خام فقط عند الحاجة وبموافقة صريحة
    if not (needs_address and address.get('consent') is True):
        address = {k: v for k, v in address.items()
                   if k not in ('latitude', 'longitude',
                                'accuracy_m')}
    proposed = _parse_dt(data.get('proposed_datetime'))
    if data.get('proposed_datetime') and proposed is None:
        return _err('appointment_unconfirmed', 400,
                    'الموعد المقترح غير صالح.')
    if proposed:
        from src.models.provider_foundation import booking_block_reason
        block = booking_block_reason(
            reg.user_id, of.CONFIGS[kind]['provider_type'], proposed)
        if block:
            return _err('appointment_unconfirmed', 409, block)
    manual = any(i['manual'] for i in breakdown['items'])
    now = datetime.utcnow()
    details = reg.details if isinstance(reg.details, dict) else {}
    expiry_days = details.get('order_expiry_days')
    expires_at = (now + timedelta(days=float(expiry_days))
                  if isinstance(expiry_days, (int, float))
                  and expiry_days > 0 else None)
    common = {
        'flow_status': 'submitted', 'price_state': 'estimated',
        'appointment_state': 'proposed' if proposed else 'none',
        'proposed_datetime': proposed,
        'address_snapshot_json': json.dumps(address,
                                            ensure_ascii=False),
        'manual_review': manual, 'expires_at': expires_at,
        'idempotency_key': idem_key[:120] or None,
        'submitted_at': now,
    }
    try:
        if kind == 'lab':
            from src.models.lab_radiology import LabRequest
            tests = [{'name': i['name'], 'test_id': i['item_id'],
                      'quantity': i['quantity'],
                      'manual': i['manual']}
                     for i in breakdown['items']]
            item = LabRequest(
                patient_id=patient.id,
                requesting_user_id=current_user.id,
                test_name=tests[0]['name'],
                tests_json=json.dumps(tests, ensure_ascii=False),
                lab_center_name=reg.legal_name,
                provider_registration_id=reg.id,
                catalog_test_id=next(
                    (i['item_id'] for i in breakdown['items']
                     if i['item_id']), None),
                clinical_notes=(data.get('notes') or '')[:2000] or None,
                home_collection=fulfillment == 'home',
                collection_address=address.get('address')
                if fulfillment == 'home' else None,
                collection_lat=address.get('latitude'),
                collection_lng=address.get('longitude'),
                status='requested', **common)
        elif kind == 'radiology':
            from src.models.lab_radiology import RadiologyRequest
            first = breakdown['items'][0]
            exam = None
            if first['item_id']:
                from src.models.lab_imaging import ImagingExam
                exam = db.session.get(ImagingExam, first['item_id'])
            item = RadiologyRequest(
                patient_id=patient.id,
                requesting_user_id=current_user.id,
                scan_type=(exam.modality if exam else
                           (data.get('scan_type') or 'manual')),
                body_part=(exam.body_part if exam and exam.body_part
                           else (data.get('body_part')
                                 or first['name'])),
                radiology_center_name=reg.legal_name,
                provider_registration_id=reg.id,
                exam_id=first['item_id'],
                uses_contrast=bool(exam.uses_contrast) if exam
                else bool(data.get('uses_contrast')),
                clinical_reason=(data.get('notes') or '')[:2000]
                or None,
                home_service=fulfillment == 'home',
                home_address=address.get('address')
                if fulfillment == 'home' else None,
                status='requested', **common)
        else:
            from src.models.medication import PharmacyOrder
            meds = [{'name': i['name'], 'drug_id': i['item_id'],
                     'quantity': i['quantity'],
                     'manual': i['manual']}
                    for i in breakdown['items']]
            item = PharmacyOrder(
                patient_id=patient.id, order_type='manual',
                medications_json=json.dumps(meds, ensure_ascii=False),
                preferred_pharmacy_name=reg.legal_name,
                preferred_pharmacy_id=reg.id,
                fulfillment_method=('delivery'
                                    if fulfillment == 'delivery'
                                    else 'pickup'),
                delivery_address=address.get('address')
                if fulfillment == 'delivery' else None,
                notes=(data.get('notes') or '')[:2000] or None,
                status='pending', **common)
        db.session.add(item)
        db.session.flush()
        # أسئلة ما قبل الفحص بلقطة نص/اختيارات (exam_answers القائم)
        answers = data.get('answers') or []
        if kind in ('lab', 'radiology') and answers:
            from src.services.lab_imaging import save_answers
            exam_ids = [i['item_id'] for i in breakdown['items']
                        if i['item_id']]
            error, needs_review = save_answers(
                kind, item.id, patient.id,
                'lab' if kind == 'lab' else 'imaging',
                exam_ids, answers)
            if error:
                db.session.rollback()
                return _err('needs_info', 400, error)
            if needs_review:
                item.review_state = 'needs_center_review'
                item.flow_status = 'under_review'
                item.manual_review = True
        if manual and kind in ('lab', 'radiology'):
            item.review_state = 'needs_center_review'
        of.set_price(kind, item, breakdown, 'estimated',
                     current_user, reason='سعر عند الإرسال')
        of.record_event(kind, item, 'draft',
                        item.flow_status, current_user,
                        reason='أكّد المريض الإرسال بعد مراجعة السعر')
        if idem_key:
            db.session.add(OrderIdempotencyKey(
                user_id=current_user.id, key=idem_key[:120],
                kind=kind, order_id=item.id))
        # حذف مسودة هذا النوع بعد إرسال ناجح فقط
        from src.models.order_flow import OrderDraft
        OrderDraft.query.filter_by(
            user_id=current_user.id, kind=kind).delete()
        db.session.commit()
    except Exception:
        db.session.rollback()
        return _err('save_failed', 500)
    label = of.CONFIGS[kind]['label_ar']
    notify = of.notify_order(
        kind, item, 'submitted', [reg.user_id, current_user.id],
        f'طلب {label} جديد',
        f'طلب رقم {kind.upper()}-{item.id} لدى {reg.legal_name} '
        f'بحالة «{of.STATUS_LABELS_AR[item.flow_status]}».',
        dedupe_suffix='v1')
    return jsonify({
        'order': of.serialize_order(kind, item, detail=True),
        'notification': notify,
        'message': 'أُرسل الطلب إلى الجهة المختارة.',
    }), 201


# ── قوائم وتفاصيل ────────────────────────────────────────────
_GROUPS = {
    'needs_action': {'needs_action'},
    'in_progress': {'submitted', 'under_review', 'accepted',
                    'scheduled', 'in_progress', 'ready'},
    'completed': {'completed'},
    'closed': {'cancelled', 'rejected', 'expired'},
}


def _visible_orders(user, kind=None):
    role = of.current_role(user)
    kinds = [kind] if kind else list(of.CONFIGS)
    out = []
    for k in kinds:
        model = of.order_model(k)
        query = model.query
        if of.is_admin(user):
            pass
        elif role == 'patient':
            patient = of.patient_of(user)
            if not patient:
                continue
            query = query.filter_by(patient_id=patient.id)
        elif role in of.CONFIGS[k]['provider_roles']:
            from src.models.provider import ProviderRegistration
            reg = ProviderRegistration.query.filter_by(
                user_id=user.id,
                provider_type=of.CONFIGS[k]['provider_type'],
                status='approved').first()
            if not reg:
                continue
            if k == 'pharmacy':
                query = query.filter(or_(
                    model.preferred_pharmacy_id == reg.id,
                    model.preferred_pharmacy_name == reg.legal_name))
            else:
                name_col = (model.lab_center_name if k == 'lab'
                            else model.radiology_center_name)
                query = query.filter(or_(
                    model.provider_registration_id == reg.id,
                    name_col == reg.legal_name))
        else:
            continue
        for item in query.order_by(model.created_at.desc()).limit(
                200).all():
            _maybe_expire(k, item, user)
            out.append((k, item))
    out.sort(key=lambda pair: pair[1].created_at or datetime.min,
             reverse=True)
    return out


@order_flow_bp.route('/orders', methods=['GET'])
@token_required
def list_orders(current_user):
    group = request.args.get('filter') or 'all'
    kind = request.args.get('kind')
    if kind and not _kind_or_404(kind):
        return _err('no_item', 404, 'نوع طلب غير معروف.')
    rows = _visible_orders(current_user, kind)
    if group in _GROUPS:
        rows = [(k, i) for k, i in rows
                if of.flow_status_of(k, i) in _GROUPS[group]]
    return jsonify({'orders': [of.serialize_order(k, i)
                               for k, i in rows]})


@order_flow_bp.route('/provider/orders', methods=['GET'])
@token_required
def provider_orders(current_user):
    role = of.current_role(current_user)
    kind = request.args.get('kind')
    allowed = [k for k in of.CONFIGS
               if role in of.CONFIGS[k]['provider_roles']]
    if not allowed and not of.is_admin(current_user):
        return _err('forbidden', 403,
                    'لوحة طلبات الجهة لحسابات الجهات المعتمدة فقط.')
    rows = []
    for k in ([kind] if kind in allowed else allowed):
        rows.extend(_visible_orders(current_user, k))
    group = request.args.get('filter') or 'all'
    if group in _GROUPS:
        rows = [(k, i) for k, i in rows
                if of.flow_status_of(k, i) in _GROUPS[group]]
    return jsonify({'orders': [of.serialize_order(k, i)
                               for k, i in rows]})


@order_flow_bp.route('/orders/<kind>/<int:order_id>', methods=['GET'])
@token_required
def detail(current_user, kind, order_id):
    if not _kind_or_404(kind):
        return _err('no_item', 404, 'نوع طلب غير معروف.')
    item = _load(kind, order_id)
    if item is None or not of.can_access_order(current_user, kind, item):
        return _err('forbidden', 404,
                    'الطلب غير موجود أو لا صلاحية لك عليه.')
    _maybe_expire(kind, item, current_user)
    return jsonify({'order': of.serialize_order(
        kind, item, viewer=current_user, detail=True)})


# ── انتقالات وإجراءات ────────────────────────────────────────
_PROVIDER_TRANSITIONS = {'under_review', 'needs_action', 'accepted',
                         'rejected', 'in_progress', 'ready',
                         'completed', 'cancelled', 'expired'}
_PATIENT_TRANSITIONS = {'cancelled', 'submitted'}


@order_flow_bp.route('/orders/<kind>/<int:order_id>/transition',
                     methods=['POST'])
@token_required
def transition(current_user, kind, order_id):
    if not _kind_or_404(kind):
        return _err('no_item', 404, 'نوع طلب غير معروف.')
    item = _load(kind, order_id)
    if item is None or not of.can_access_order(current_user, kind, item):
        return _err('forbidden', 404,
                    'الطلب غير موجود أو لا صلاحية لك عليه.')
    data = request.get_json(silent=True) or {}
    to_flow = data.get('to')
    reason = (data.get('reason') or '').strip() or None
    role = of.current_role(current_user)
    is_provider = of.is_assigned_provider(current_user, kind, item)
    patient = of.patient_of(current_user)
    is_patient = bool(patient and item.patient_id == patient.id)
    if of.is_admin(current_user):
        pass
    elif is_provider and role != 'patient':
        if to_flow not in _PROVIDER_TRANSITIONS:
            return _err('forbidden', 403,
                        'الجهة لا تنقل الطلب لهذه الحالة.')
    elif is_patient:
        if to_flow not in _PATIENT_TRANSITIONS:
            return _err('forbidden', 403,
                        'المريض لا يغيّر حالات تشغيل الجهة.')
    else:
        return _err('forbidden', 403)
    if to_flow in ('rejected', 'needs_action', 'cancelled') \
            and not reason:
        return _err('needs_info', 400,
                    'اكتب السبب ليظهر للطرف الآخر.')
    if to_flow == 'accepted':
        # قبول ≠ موعد/سعر نهائي؛ ومراجعة مختص/كلى تمنع التأكيد
        if kind in ('lab', 'radiology'):
            from src.services.lab_imaging import confirmation_block
            block = confirmation_block(kind, item)
            if block:
                return _err('needs_info', 409, block)
        if getattr(item, 'price_state', None) == 'provider_confirmed':
            return _err('price_changed', 409,
                        'السعر المعدّل بانتظار موافقة المريض — '
                        'لا قبول/تنفيذ قبله.')
    if to_flow in ('in_progress', 'ready', 'completed') \
            and getattr(item, 'price_state', None) \
            == 'provider_confirmed':
        return _err('price_changed', 409)
    _has_doc = False
    if to_flow == 'ready' and kind in ('lab', 'radiology'):
        try:
            from src.models.protection import MedicalDocument
            _has_doc = MedicalDocument.query.filter_by(
                order_type=kind, order_id=item.id,
                status='completed').first() is not None
        except Exception:
            db.session.rollback()
    if to_flow == 'ready' and kind == 'lab' and not (
            item.result_uploaded_at or item.result_file_path
            or item.result_value or _has_doc):
        return _err('needs_info', 409,
                    'ارفع نتيجة التحليل أولًا قبل «جاهز».')
    if to_flow == 'ready' and kind == 'radiology' and not (
            item.report_uploaded_at or item.report_file_path
            or item.impression or item.findings or _has_doc):
        return _err('needs_info', 409,
                    'ارفع تقرير الأشعة أولًا قبل «جاهز».')
    error = of.transition(kind, item, to_flow, current_user,
                          reason=reason)
    if error:
        db.session.rollback()
        return jsonify(error), 409
    if to_flow == 'needs_action' and kind in ('lab', 'radiology'):
        item.review_state = 'needs_info'
    if to_flow == 'submitted' and kind in ('lab', 'radiology'):
        item.review_state = 'none'
    if kind == 'pharmacy' and to_flow == 'ready':
        item.dispensed_at = datetime.utcnow()
    if kind == 'pharmacy' and to_flow == 'completed':
        item.delivered_at = datetime.utcnow()
    db.session.commit()
    reg = of.provider_registration_of(kind, item)
    recipients = [reg.user_id if reg else None]
    owner = None
    from src.models.patient import Patient
    patient_row = db.session.get(Patient, item.patient_id)
    if patient_row:
        recipients.append(patient_row.user_id)
    notify = of.notify_order(
        kind, item, f'transition:{to_flow}', recipients,
        f'تحديث طلب {of.CONFIGS[kind]["label_ar"]}',
        f'طلب {kind.upper()}-{item.id}: '
        f'{of.STATUS_LABELS_AR[to_flow]}'
        + (f' — {reason}' if reason else '.'),
        dedupe_suffix=datetime.utcnow().strftime('%Y%m%d%H%M%S%f'))
    return jsonify({'order': of.serialize_order(kind, item,
                                                detail=True),
                    'notification': notify})


@order_flow_bp.route('/orders/<kind>/<int:order_id>/price',
                     methods=['POST'])
@token_required
def propose_price(current_user, kind, order_id):
    """الجهة تؤكد/تعدّل سعرًا بسبب — لا تنفيذ إلا بموافقة مريض."""
    if not _kind_or_404(kind):
        return _err('no_item', 404, 'نوع طلب غير معروف.')
    item = _load(kind, order_id)
    if item is None or not of.is_assigned_provider(
            current_user, kind, item):
        return _err('forbidden', 404,
                    'الطلب غير موجود أو ليس من طلبات جهتك.')
    data = request.get_json(silent=True) or {}
    reason = (data.get('reason') or '').strip()
    if not reason:
        return _err('price_changed', 400,
                    'اكتب سبب تأكيد/تعديل السعر.')
    breakdown = of.price_breakdown_of(item) or of.compute_breakdown(
        of.items_of(kind, item))
    # أسعار عناصر من الجهة (بنفس ترتيب العناصر) أو إجمالي صريح
    unit_prices = data.get('unit_prices')
    if isinstance(unit_prices, list):
        for line, unit in zip(breakdown['items'], unit_prices):
            if unit is not None:
                line['unit_price_egp'] = round(float(unit), 2)
                line['price_source'] = 'provider'
    service_fee = data.get('service_fee_egp',
                           breakdown.get('service_fee_egp'))
    delivery_fee = data.get('delivery_fee_egp',
                            breakdown.get('delivery_fee_egp'))
    breakdown = of.compute_breakdown(
        breakdown['items'], service_fee, delivery_fee)
    if data.get('total_egp') is not None:
        breakdown['total_egp'] = round(float(data['total_egp']), 2)
        breakdown['all_priced'] = True
    if breakdown['total_egp'] is None:
        return _err('price_changed', 400,
                    'أدخل أسعار كل العناصر أو إجماليًا مؤكدًا.')
    of.set_price(kind, item, breakdown, 'provider_confirmed',
                 current_user, reason=reason)
    of.record_event(kind, item, of.flow_status_of(kind, item),
                    of.flow_status_of(kind, item), current_user,
                    reason=f'سعر مؤكد من الجهة: {reason}')
    db.session.commit()
    from src.models.patient import Patient
    patient_row = db.session.get(Patient, item.patient_id)
    notify = of.notify_order(
        kind, item, 'price_provider_confirmed',
        [patient_row.user_id if patient_row else None],
        'سعر يحتاج موافقتك',
        f'أكدت الجهة سعر طلب {kind.upper()}-{item.id}: '
        f'{breakdown["total_egp"]:g} جنيه. لن يُنفَّذ إلا بموافقتك.',
        dedupe_suffix=datetime.utcnow().strftime('%Y%m%d%H%M%S%f'))
    return jsonify({'order': of.serialize_order(kind, item,
                                                detail=True),
                    'notification': notify})


@order_flow_bp.route('/orders/<kind>/<int:order_id>/price/approve',
                     methods=['POST'])
@token_required
def approve_price(current_user, kind, order_id):
    if not _kind_or_404(kind):
        return _err('no_item', 404, 'نوع طلب غير معروف.')
    item = _load(kind, order_id)
    patient = of.patient_of(current_user)
    if item is None or not patient or item.patient_id != patient.id:
        return _err('forbidden', 404,
                    'الطلب غير موجود أو ليس من طلباتك.')
    if getattr(item, 'price_state', None) != 'provider_confirmed':
        return _err('price_changed', 409,
                    'لا يوجد سعر معدّل بانتظار موافقتك.')
    breakdown = of.price_breakdown_of(item)
    of.set_price(kind, item, breakdown, 'patient_accepted',
                 current_user, reason='وافق المريض على السعر',
                 approved_by=current_user)
    # بعد موافقة المريض على سعر الجهة يصبح مقفلًا للتنفيذ
    item.price_state = 'locked'
    of.record_event(kind, item, of.flow_status_of(kind, item),
                    of.flow_status_of(kind, item), current_user,
                    reason='وافق المريض على السعر — أصبح نهائيًا')
    db.session.commit()
    reg = of.provider_registration_of(kind, item)
    notify = of.notify_order(
        kind, item, 'price_patient_accepted',
        [reg.user_id if reg else None], 'وافق المريض على السعر',
        f'وافق المريض على سعر طلب {kind.upper()}-{item.id}.',
        dedupe_suffix=datetime.utcnow().strftime('%Y%m%d%H%M%S%f'))
    return jsonify({'order': of.serialize_order(kind, item,
                                                detail=True),
                    'notification': notify})


@order_flow_bp.route('/orders/<kind>/<int:order_id>/appointment',
                     methods=['POST'])
@token_required
def appointment(current_user, kind, order_id):
    """اقتراح/تأكيد موعد منفصل عن القبول؛ غير المؤكد لا يعرض مؤكدًا."""
    if not _kind_or_404(kind) or kind == 'pharmacy':
        return _err('appointment_unconfirmed', 400,
                    'طلب الصيدلية بلا موعد فحص.')
    item = _load(kind, order_id)
    if item is None or not of.can_access_order(current_user, kind, item):
        return _err('forbidden', 404,
                    'الطلب غير موجود أو لا صلاحية لك عليه.')
    data = request.get_json(silent=True) or {}
    when = _parse_dt(data.get('datetime'))
    if when is None:
        return _err('appointment_unconfirmed', 400, 'موعد غير صالح.')
    is_provider = of.is_assigned_provider(current_user, kind, item)
    patient = of.patient_of(current_user)
    is_patient = bool(patient and item.patient_id == patient.id)
    reg = of.provider_registration_of(kind, item)
    if reg:
        from src.models.provider_foundation import booking_block_reason
        block = booking_block_reason(
            reg.user_id, of.CONFIGS[kind]['provider_type'], when)
        if block:
            return _err('appointment_unconfirmed', 409, block)
    confirm = data.get('confirm') is True
    if confirm and not (is_provider or is_patient):
        return _err('forbidden', 403)
    if confirm and is_patient and not (
            item.proposed_datetime
            and abs((item.proposed_datetime - when).total_seconds())
            < 60):
        return _err('appointment_unconfirmed', 409,
                    'المريض يؤكد موعدًا اقترحته الجهة فقط.')
    if confirm and kind in ('lab', 'radiology'):
        from src.services.lab_imaging import confirmation_block
        block = confirmation_block(kind, item)
        if block:
            return _err('needs_info', 409, block)
    if confirm:
        item.scheduled_datetime = when
        item.proposed_datetime = None
        item.appointment_state = 'confirmed'
        if of.flow_status_of(kind, item) in ('accepted',
                                             'submitted',
                                             'under_review'):
            error = of.transition(
                kind, item, 'scheduled', current_user,
                reason='تأكيد موعد', force=of.flow_status_of(
                    kind, item) != 'accepted')
            if error:
                db.session.rollback()
                return jsonify(error), 409
        else:
            of.record_event(kind, item, of.flow_status_of(kind, item),
                            of.flow_status_of(kind, item),
                            current_user, reason='تأكيد موعد')
    else:
        if not is_provider and not of.is_admin(current_user):
            return _err('forbidden', 403,
                        'الجهة المسندة تقترح الموعد.')
        item.proposed_datetime = when
        item.appointment_state = 'proposed'
        of.record_event(kind, item, of.flow_status_of(kind, item),
                        of.flow_status_of(kind, item), current_user,
                        reason='اقتراح موعد — غير مؤكد بعد')
    db.session.commit()
    from src.models.patient import Patient
    patient_row = db.session.get(Patient, item.patient_id)
    notify = of.notify_order(
        kind, item, 'appointment', [
            patient_row.user_id if patient_row else None,
            reg.user_id if reg else None],
        'موعد طلبك',
        ('تأكد موعد طلب ' if confirm else 'اقترحت الجهة موعدًا '
         'غير مؤكد لطلب ') + f'{kind.upper()}-{item.id}: '
        f'{when.strftime("%Y-%m-%d %H:%M")}.',
        dedupe_suffix=datetime.utcnow().strftime('%Y%m%d%H%M%S%f'))
    return jsonify({'order': of.serialize_order(kind, item,
                                                detail=True),
                    'notification': notify})


@order_flow_bp.route('/orders/<kind>/<int:order_id>/ics',
                     methods=['GET'])
@token_required
def ics(current_user, kind, order_id):
    if not _kind_or_404(kind):
        return _err('no_item', 404, 'نوع طلب غير معروف.')
    item = _load(kind, order_id)
    if item is None or not of.can_access_order(current_user, kind, item):
        return _err('forbidden', 404,
                    'الطلب غير موجود أو لا صلاحية لك عليه.')
    if getattr(item, 'appointment_state', None) != 'confirmed' \
            or not getattr(item, 'scheduled_datetime', None):
        return _err('appointment_unconfirmed', 409,
                    'ملف التقويم لموعد مؤكد فقط.')
    start = item.scheduled_datetime
    end = start + timedelta(hours=1)
    fmt = '%Y%m%dT%H%M%SZ'
    body = ('BEGIN:VCALENDAR\r\nVERSION:2.0\r\n'
            'PRODID:-//Sahty//Orders//AR\r\nBEGIN:VEVENT\r\n'
            f'UID:{kind}-{item.id}@sahty\r\n'
            f'DTSTART:{start.strftime(fmt)}\r\n'
            f'DTEND:{end.strftime(fmt)}\r\n'
            f'SUMMARY:طلب {of.CONFIGS[kind]["label_ar"]} '
            f'{kind.upper()}-{item.id}\r\n'
            'END:VEVENT\r\nEND:VCALENDAR\r\n')
    return Response(body, mimetype='text/calendar', headers={
        'Content-Disposition':
        f'attachment; filename=sahty-{kind}-{item.id}.ics'})


# ── مسودة وموقع موحد ─────────────────────────────────────────
@order_flow_bp.route('/orders/drafts/<kind>', methods=['GET', 'PUT',
                                                        'DELETE'])
@token_required
def draft(current_user, kind):
    if not _kind_or_404(kind):
        return _err('no_item', 404, 'نوع طلب غير معروف.')
    from src.models.order_flow import OrderDraft
    row = OrderDraft.query.filter_by(
        user_id=current_user.id, kind=kind).first()
    if request.method == 'GET':
        if not row:
            return jsonify({'draft': None})
        try:
            payload = json.loads(row.payload_json or '{}')
        except Exception:
            payload = {}
        return jsonify({'draft': {'kind': kind, 'step': row.step,
                                  'payload': payload,
                                  'status': 'draft',
                                  'updated_at': row.updated_at
                                  .isoformat() + 'Z'
                                  if row.updated_at else None}})
    if request.method == 'DELETE':
        if row:
            db.session.delete(row)
            db.session.commit()
        return jsonify({'message': 'حُذفت المسودة.'})
    data = request.get_json(silent=True) or {}
    payload = data.get('payload') or {}
    if not isinstance(payload, dict) or len(json.dumps(payload)) > 50000:
        return _err('save_failed', 400, 'مسودة غير صالحة.')
    if row is None:
        row = OrderDraft(user_id=current_user.id, kind=kind)
        db.session.add(row)
    row.step = str(data.get('step') or 'items')[:40]
    row.payload_json = json.dumps(payload, ensure_ascii=False)
    db.session.commit()
    return jsonify({'draft': {'kind': kind, 'step': row.step,
                              'status': 'draft'}})


@order_flow_bp.route('/orders/location', methods=['GET', 'PUT',
                                                  'DELETE'])
@token_required
def location(current_user):
    from src.models.order_flow import UserSavedLocation
    row = UserSavedLocation.query.filter_by(
        user_id=current_user.id).first()
    if request.method == 'GET':
        return jsonify({'location': row.to_dict() if row else None})
    if request.method == 'DELETE':
        if row:
            db.session.delete(row)
            db.session.commit()
        return jsonify({'message': 'حُذف موقعك المحفوظ.'})
    data = request.get_json(silent=True) or {}
    coords = None
    if data.get('latitude') is not None or \
            data.get('longitude') is not None:
        if data.get('consent') is not True:
            return _err('bad_location', 400,
                        'حفظ الإحداثيات يحتاج موافقتك الصريحة.')
        coords = of.valid_coords(data.get('latitude'),
                                 data.get('longitude'))
        if coords is None:
            return _err('bad_location', 400)
    if row is None:
        row = UserSavedLocation(user_id=current_user.id)
        db.session.add(row)
    if coords:
        row.latitude, row.longitude = coords
        row.accuracy_m = data.get('accuracy_m')
        row.consent_at = datetime.utcnow()
    row.address = (data.get('address') or '')[:1000] or None
    row.address_details = (data.get('address_details')
                           or '')[:1000] or None
    row.place_name = (data.get('place_name') or '')[:200] or None
    db.session.commit()
    return jsonify({'location': row.to_dict()})


@order_flow_bp.route('/orders/notifications/run-due',
                     methods=['POST'])
@token_required
def run_due_notifications(current_user):
    """إعادة محاولة مهام مستحقة (إدارة) — queue موثوقة بلا تكرار."""
    if not of.is_admin(current_user):
        return _err('forbidden', 403, 'للإدارة فقط.')
    from src.models.order_flow import OrderNotificationJob
    jobs = OrderNotificationJob.query.filter(
        OrderNotificationJob.status == 'queued',
        or_(OrderNotificationJob.next_attempt_at.is_(None),
            OrderNotificationJob.next_attempt_at
            <= datetime.utcnow())).limit(100).all()
    sent = failed = 0
    for job in jobs:
        of.run_notification_job(job)
        db.session.commit()
        if job.status == 'sent':
            sent += 1
        elif job.status == 'failed':
            failed += 1
    return jsonify({'processed': len(jobs), 'sent': sent,
                    'failed': failed})
