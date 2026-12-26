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
    from src.models.home_care import ensure_home_care_tables
    from src.models.order_flow import ensure_order_flow_tables
    ensure_order_flow_tables()
    ensure_home_care_tables()
    from src.models.catalog_review import ensure_catalog_phase6
    ensure_catalog_phase6()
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
    if kind == 'home_care':
        from src.services.home_care import (
            advance_dispatch, close_pending_offers,
            expire_stale_offers)
        changed = expire_stale_offers(item)
        # مرحلة 2: توسيع دفعات المنطقة عند استحقاقه وعدم وصول عرض
        if flow in ('submitted', 'under_review', 'needs_action'):
            fresh = advance_dispatch(item)
            if fresh:
                db.session.commit()
                of.notify_order(
                    'home_care', item, 'submitted', fresh,
                    'طلب رعاية منزلية جديد',
                    f'طلب رعاية منزلية مفتوح رقم HOME_CARE-{item.id} '
                    f'في منطقة {item.area_label} — قدّم عرضك بسعر '
                    'ومدة وصلاحية.',
                    dedupe_suffix=f'batch{item.dispatch_batch}')
                changed = False
        # صلاحية home_care لاستقبال العروض قبل القبول فقط — طلب
        # مقبول/مجدول لا ينتهي بانتهاء نافذة العروض.
        if (getattr(item, 'expires_at', None)
                and item.expires_at < datetime.utcnow()
                and flow in ('submitted', 'under_review',
                             'needs_action')):
            close_pending_offers(item, 'انتهت صلاحية استقبال العروض')
            # انتهاء النافذة ينهي التوزيع نفسه — لا دفعة منتظرة
            item.dispatch_next_at = None
            item.dispatch_status = 'expired'
            of.transition(kind, item, 'expired', actor,
                          reason='انتهت صلاحية استقبال العروض')
            changed = True
        if changed:
            db.session.commit()
        return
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
    # Phase 6: فلترة تصنيف/موداليتي/جزء جسم/مادة/شكل خادميًا،
    # وتعمل بلا نص بحث؛ تصنيف غير موجود = فارغ برسالة لا الكل.
    filters = {key: (request.args.get(key) or '').strip()
               for key in ('category', 'modality', 'body_part',
                           'active_ingredient', 'dosage_form')}
    has_filter = any(filters.values())
    if len(q) < 2 and not has_filter:
        return jsonify({'items': [], 'has_more': False})
    items = []
    if kind == 'home_care':
        from src.models.professional import NurseProfile
        from src.services.home_care import (
            active_services_of, nurse_public_dict,
            receiving_eligible_nurse)
        for nurse in NurseProfile.query.filter_by(
                is_active=True).all():
            if receiving_eligible_nurse(nurse.user_id) is None:
                continue
            for svc in active_services_of(nurse.user_id):
                if q.lower() not in (svc.name or '').lower():
                    continue
                items.append({
                    'item_id': svc.id, 'name_ar': svc.name,
                    'name_en': svc.name, 'category': svc.category,
                    'provider_user_id': nurse.user_id,
                    'provider_name': nurse_public_dict(
                        nurse.user_id)['name'],
                    # تقديري موسوم من خدمة المقدم — النهائي بعرض
                    'estimated_price_egp': svc.price,
                    'estimated_label': (
                        f'سعر تقديري {svc.price:g} جنيه'
                        if svc.price is not None
                        else 'السعر يحدد بعرض المقدم'),
                    'duration_minutes': svc.duration_minutes,
                })
        return jsonify({'items': items[offset:offset + limit],
                        'has_more': len(items) > offset + limit})
    if kind in ('lab', 'radiology'):
        from src.models.lab_imaging import ImagingExam, LabTestCatalog
        from src.services.lab_imaging import search_catalog
        model = LabTestCatalog if kind == 'lab' else ImagingExam
        if len(q) >= 2:
            rows = search_catalog(model, q,
                                  limit=offset + limit + 100)
        else:
            rows = model.query.order_by(model.name_ar).limit(
                offset + limit + 100).all()
        def _match(row):
            if filters['category'] and (
                    getattr(row, 'category', None)
                    or getattr(row, 'modality', None)) != \
                    filters['category']:
                return False
            if filters['modality'] and getattr(
                    row, 'modality', None) != filters['modality']:
                return False
            if filters['body_part'] and getattr(
                    row, 'body_part', None) != filters['body_part']:
                return False
            return True
        rows = [row for row in rows if _match(row)]
        for row in rows[offset:offset + limit]:
            items.append({
                'item_id': row.id, 'catalog_item_id': row.id,
                'code': row.code, 'name_ar': row.name_ar,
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
        query = Drug.query
        if len(q) >= 2:
            like = f'%{q}%'
            query = query.filter(or_(
                Drug.name_ar.ilike(like), Drug.name_en.ilike(like),
                Drug.active_ingredient.ilike(like)))
        if filters['active_ingredient']:
            query = query.filter(Drug.active_ingredient.ilike(
                f"%{filters['active_ingredient']}%"))
        if filters['dosage_form']:
            query = query.filter(
                Drug.dosage_form == filters['dosage_form'])
        if filters['category']:
            query = query.filter(
                Drug.dosage_form == filters['category'])
        rows = query.order_by(Drug.name_en).limit(
            offset + limit + 1).all()
        for row in rows[offset:offset + limit]:
            items.append({
                'item_id': row.id, 'catalog_item_id': row.id,
                'active_ingredient': row.active_ingredient,
                'dosage_form': row.dosage_form,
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
    payload = {'items': items, 'has_more': has_more}
    if has_filter and not items:
        payload['message'] = 'لا عناصر مطابقة لهذا التصنيف/الفلتر.'
    return jsonify(payload)


@order_flow_bp.route('/orders/catalog/<kind>/categories',
                     methods=['GET'])
@token_required
def catalog_categories(current_user, kind):
    """Phase 6: تصنيفات من القاموس نفسه — لا تصنيف بلا عناصر."""
    if kind not in ('lab', 'radiology', 'pharmacy'):
        return _err('no_item', 404, 'نوع طلب غير معروف.')
    from sqlalchemy import func
    if kind == 'lab':
        from src.models.lab_imaging import LabTestCatalog
        column = LabTestCatalog.category
    elif kind == 'radiology':
        from src.models.lab_imaging import ImagingExam
        column = ImagingExam.modality
    else:
        from src.models.drugs import Drug, ensure_drug_tables
        ensure_drug_tables()
        column = Drug.dosage_form
    rows = (db.session.query(column, func.count())
            .filter(column.isnot(None), column != '')
            .group_by(column).order_by(column).all())
    return jsonify({'kind': kind, 'categories': [
        {'value': value, 'count': count} for value, count in rows]})


# ── Phase 6: طلب مراجعة قاموس + استيراد قائمة مزود ────────────
@order_flow_bp.route('/orders/catalog-review', methods=['POST'])
@token_required
def create_catalog_review(current_user):
    """«مش لاقي العنصر؟ اطلب مراجعته» — لا يدخل أي طلب حالي."""
    from src.models.catalog_review import CatalogReviewRequest
    data = request.get_json(silent=True) or {}
    kind = data.get('kind')
    name_ar = (data.get('proposed_name_ar') or '').strip()
    name_en = (data.get('proposed_name_en') or '').strip()
    if kind not in ('lab', 'radiology', 'pharmacy'):
        return _err('no_item', 400, 'اختر نوع العنصر أولًا.')
    if not name_ar and not name_en:
        return _err('no_item', 400,
                    'اكتب اسم العنصر المقترح بالعربية أو الإنجليزية.')
    pending = CatalogReviewRequest.query.filter_by(
        requester_user_id=current_user.id, kind=kind,
        status='pending').all()
    wanted = (name_ar or name_en).lower()
    for row in pending:
        existing = (row.proposed_name_ar
                    or row.proposed_name_en or '').lower()
        if existing == wanted:
            return jsonify({
                'code': 'CATALOG_REVIEW_DUPLICATE',
                'message': 'طلب مراجعة هذا العنصر قيد المراجعة '
                           'بالفعل — لا حاجة لتكراره.',
                'review': row.to_dict()}), 409
    row = CatalogReviewRequest(
        kind=kind, proposed_name_ar=name_ar[:300] or None,
        proposed_name_en=name_en[:300] or None,
        details=(data.get('details') or '').strip()[:1000] or None,
        requester_user_id=current_user.id)
    db.session.add(row)
    db.session.commit()
    return jsonify({
        'message': 'وصل طلب مراجعة العنصر — يُراجع لإضافته '
                   'للقاموس، ولا يدخل طلبك الحالي.',
        'review': row.to_dict()}), 201


@order_flow_bp.route('/orders/catalog-review', methods=['GET'])
@token_required
def my_catalog_reviews(current_user):
    from src.models.catalog_review import CatalogReviewRequest
    rows = CatalogReviewRequest.query.filter_by(
        requester_user_id=current_user.id).order_by(
            CatalogReviewRequest.id.desc()).limit(50).all()
    return jsonify({'reviews': [row.to_dict() for row in rows]})


@order_flow_bp.route('/admin/catalog-review', methods=['GET'])
@token_required
def admin_catalog_reviews(current_user):
    from src.models.catalog_review import CatalogReviewRequest
    from src.routes.auth import is_platform_admin
    if not is_platform_admin(current_user):
        return jsonify({'message': 'للإدارة فقط'}), 403
    status = request.args.get('status') or 'pending'
    rows = CatalogReviewRequest.query.filter_by(
        status=status).order_by(
            CatalogReviewRequest.id.desc()).limit(100).all()
    return jsonify({'reviews': [row.to_dict() for row in rows]})


@order_flow_bp.route('/admin/catalog-review/<int:review_id>/decide',
                     methods=['POST'])
@token_required
def decide_catalog_review(current_user, review_id):
    from datetime import datetime as _dt
    from src.models.catalog_review import CatalogReviewRequest
    from src.routes.auth import is_platform_admin
    if not is_platform_admin(current_user):
        return jsonify({'message': 'للإدارة فقط'}), 403
    row = db.session.get(CatalogReviewRequest, review_id)
    if row is None:
        return jsonify({'message': 'طلب المراجعة غير موجود'}), 404
    if row.status != 'pending':
        return jsonify({
            'message': 'هذا الطلب حُسم بالفعل.'}), 409
    data = request.get_json(silent=True) or {}
    if data.get('decision') == 'reject':
        reason = (data.get('decision_note') or '').strip()
        if not reason:
            return jsonify({
                'message': 'سبب عدم الاعتماد مطلوب.'}), 400
        row.status = 'rejected'
        row.decision_note = reason[:1000]
        row.reviewer_user_id = current_user.id
        row.decided_at = _dt.utcnow()
        db.session.commit()
        return jsonify({'message': 'لم يُعتمد العنصر.',
                        'review': row.to_dict()})
    from src.services.catalog_phase6 import approve_review
    item_id, error = approve_review(row, current_user, data)
    if error:
        db.session.rollback()
        return jsonify({'message': error}), 400
    return jsonify({
        'message': 'اعتُمد العنصر وأُضيف للقاموس — الطلبات '
                   'القائمة لم تتغير.',
        'review': row.to_dict(), 'catalog_item_id': item_id})


_IMPORT_PROVIDER_TYPES = {
    'lab': ('lab', 'laboratory'),
    'radiology': ('radiology_center',),
    'pharmacy': ('pharmacy',),
}


def _import_provider(current_user, kind):
    from src.models.provider import ProviderRegistration
    return ProviderRegistration.query.filter(
        ProviderRegistration.user_id == current_user.id,
        ProviderRegistration.provider_type.in_(
            _IMPORT_PROVIDER_TYPES[kind]),
        ProviderRegistration.status == 'approved').first()


@order_flow_bp.route('/provider/catalog-import/<kind>/preview',
                     methods=['POST'])
@token_required
def catalog_import_preview(current_user, kind):
    """معاينة بلا حفظ: أخطاء برقم السطر (قرار أحمد)."""
    if kind not in _IMPORT_PROVIDER_TYPES:
        return _err('no_item', 404, 'نوع قائمة غير معروف.')
    if _import_provider(current_user, kind) is None:
        return jsonify({
            'message': 'استيراد القائمة لجهة مسجلة معتمدة فقط.'}), 403
    from src.services.catalog_phase6 import (
        parse_import_file, preview_import)
    data = request.get_json(silent=True) or {}
    raw_rows, error = parse_import_file(
        data.get('filename'), data.get('content_base64'),
        data.get('content_text'))
    if error:
        return jsonify({'message': error}), 400
    preview, error = preview_import(kind, raw_rows)
    if error:
        return jsonify({'message': error}), 400
    return jsonify({'preview': preview,
                    'message': 'معاينة فقط — لم يُحفظ شيء بعد.'})


@order_flow_bp.route('/provider/catalog-import/<kind>/confirm',
                     methods=['POST'])
@token_required
def catalog_import_confirm(current_user, kind):
    """تأكيد بعد معاينة: يحفظ الصالح فقط ويعيد أخطاء السطور."""
    if kind not in _IMPORT_PROVIDER_TYPES:
        return _err('no_item', 404, 'نوع قائمة غير معروف.')
    reg = _import_provider(current_user, kind)
    if reg is None:
        return jsonify({
            'message': 'استيراد القائمة لجهة مسجلة معتمدة فقط.'}), 403
    data = request.get_json(silent=True) or {}
    if data.get('confirmed') is not True:
        return jsonify({
            'message': 'راجع المعاينة ثم أكّد الحفظ صراحة.'}), 409
    from src.services.catalog_phase6 import (
        apply_import, parse_import_file, preview_import)
    raw_rows, error = parse_import_file(
        data.get('filename'), data.get('content_base64'),
        data.get('content_text'))
    if error:
        return jsonify({'message': error}), 400
    preview, error = preview_import(kind, raw_rows)
    if error:
        return jsonify({'message': error}), 400
    saved = apply_import(kind, current_user, reg, preview['valid'])
    return jsonify({
        'message': f'حُفظ {saved} عنصرًا صالحًا من قائمتك.',
        'saved': saved, 'errors': preview['errors']})


@order_flow_bp.route('/orders/questions', methods=['GET'])
@token_required
def questions(current_user):
    kind = request.args.get('kind')
    item_id = request.args.get('item_id')
    if kind not in ('lab', 'radiology') or not str(item_id).isdigit():
        return jsonify({'questions': []})
    from src.models.patient import Patient
    from src.services.lab_imaging import getQuestionsForExam
    exam_kind = 'lab' if kind == 'lab' else 'imaging'
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    rows = getQuestionsForExam(
        exam_kind, int(item_id), patient=patient)
    return jsonify({'questions': [r.to_dict() for r in rows],
                    'note': 'إجاباتك تراجعها الجهة — لا قرار آلي '
                            'بالتشخيص أو الصبغة أو التخدير.'})


# ── مقدمون يقدمون فعلًا ──────────────────────────────────────
def _provider_offers(kind, reg, item_ids):
    """أسعار الجهة لعناصرها — من مصدر «قابل للطلب» الواحد."""
    from src.services.orderable import item_prices_of
    return item_prices_of(kind, reg, item_ids)

def _item_offers_payload(kind, reg, item_ids):
    from src.services.orderable import item_offers_of
    offers = item_offers_of(kind, reg, item_ids) or {}
    return {str(k): v for k, v in offers.items()}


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


def _eligible_registrations(kind, item_ids=None):
    """جهات قابلة للطلب بالتعريف الواحد — نفس ما تراه النماذج
    وما تعدّه أرقام الإدارة."""
    from src.models.provider import ProviderRegistration
    from src.services.orderable import orderable_providers
    result = orderable_providers(kind, item_ids=item_ids)
    ids = [row['registration_id'] for row in result['providers']
           if row['registration_id']]
    if not ids:
        return []
    rows = ProviderRegistration.query.filter(
        ProviderRegistration.id.in_(ids)).all()
    by_id = {r.id: r for r in rows}
    return [by_id[i] for i in ids if i in by_id]

@order_flow_bp.route('/orders/availability', methods=['GET'])
@token_required
def availability(current_user):
    """توفر كل نموذج من تعريف «قابل للطلب» الواحد + رسالة قفل
    واحدة وفصل الدليل (تواصل فقط) في كل رد."""
    from src.services.orderable import (
        DIRECTORY_CONTACT_ONLY_AR, REGISTERED_ORDERABLE_AR,
        orderable_providers)
    out = {}
    for kind in (*of.CONFIGS, 'doctor', 'hospital'):
        result = orderable_providers(kind)
        out[kind] = {
            'available': result['available'],
            'providers_count': len(result['providers']),
            'message': result['message'],
            'directory_note_ar': DIRECTORY_CONTACT_ONLY_AR,
            'registered_label_ar': REGISTERED_ORDERABLE_AR,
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
    if kind == 'home_care':
        from src.models.professional import NurseProfile
        from src.services.coverage_geo import (
            canonical_city, canonical_governorate,
            governorate_of_city)
        from src.services.home_care import (
            active_services_of, distance_for_provider,
            match_coverage, nurse_public_dict,
            provider_sort_key, receiving_eligible_nurse)
        area = (request.args.get('area') or '').strip()
        category = (request.args.get('category') or '').strip() or None
        governorate = canonical_governorate(
            request.args.get('governorate'))
        city = (canonical_city(governorate, request.args.get('city'))
                if governorate else None)
        if (not governorate or not city) and area:
            gov, cty = governorate_of_city(area)
            governorate = governorate or gov
            city = city or cty
        result = []
        for nurse in NurseProfile.query.filter_by(
                is_active=True).all():
            # لا استقبال/عرض قبل اكتمال التغطية الهندسية
            if receiving_eligible_nurse(
                    nurse.user_id, category) is None:
                continue
            match = None
            if governorate and city:
                match = match_coverage(nurse.user_id, governorate,
                                       city, coords)
                if not match['matched']:
                    continue
            elif area:
                continue  # منطقة خارج القائمة المغلقة: لا تخمين
            public = nurse_public_dict(nurse.user_id)
            if q:
                # بحث بالكتابة باسم الممرض أو محافظة/مدينة تغطيته،
                # بتطبيع الهمزات والتاء المربوطة كي لا يفشل «اسكندريه»
                from src.services.home_care import normalize_area
                haystack = normalize_area(' '.join([
                    public['name'] or '', public['city'] or '',
                    ' '.join(public['service_areas']),
                    ' '.join(f"{c['governorate']} {c['city']}"
                             for c in public['coverage'])]))
                if normalize_area(q) not in haystack:
                    continue
            dist = distance_for_provider(nurse.user_id, coords)
            result.append({
                'registration_id': None,
                'provider_user_id': nurse.user_id,
                'name': public['name'], 'city': public['city'],
                'address': None, 'phone': None,
                'qualification': public['qualification'],
                'service_areas': public['service_areas'],
                'coverage': public['coverage'],
                'coverage_complete': True,
                'match_type': match['match_type'] if match else None,
                'rating_summary': public['rating_summary'],
                'distance_km': dist['distance_km'],
                'distance_label_ar': dist['distance_label_ar'],
                'eta': dist['eta'],
                'services': [{
                    'id': svc.id, 'name': svc.name,
                    'category': svc.category,
                    'estimated_price_egp': svc.price,
                    'estimated_label': (
                        f'سعر تقديري {svc.price:g} جنيه — '
                        'النهائي بعرض مقبول'
                        if svc.price is not None
                        else 'السعر يحدد بعرض المقدم'),
                    'duration_minutes': svc.duration_minutes,
                } for svc in active_services_of(
                    nurse.user_id, category)],
                'home_service': True,
                '_sort': provider_sort_key(nurse.user_id, coords),
            })
        # مسافة ثم تقييم حقيقي ثم آخر نشاط ثم الأقدم
        result.sort(key=lambda p: p.pop('_sort'))
        from src.services.orderable import (
            DIRECTORY_CONTACT_ONLY_AR, LOCK_MESSAGE_AR,
            REGISTERED_ORDERABLE_AR)
        return jsonify({
            'providers': result, 'available': bool(result),
            'message': None if result else LOCK_MESSAGE_AR,
            'directory_note_ar': DIRECTORY_CONTACT_ONLY_AR,
            'registered_label_ar': REGISTERED_ORDERABLE_AR,
        })
    result = []
    for reg in _eligible_registrations(kind, item_ids):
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
            'item_offers': _item_offers_payload(kind, reg, item_ids),
            'service_fee_egp': service_fee,
            'delivery_fee_egp': delivery_fee,
            'home_service': bool(details.get('home_collection')
                                 or details.get('home_service')
                                 or details.get('delivery')),
            'working_hours_note': details.get('working_hours_note'),
        })
    result.sort(key=lambda p: (p['distance_km'] is None,
                               p['distance_km'] or 0, p['name']))
    from src.services.orderable import (
        DIRECTORY_CONTACT_ONLY_AR, LOCK_MESSAGE_AR,
        REGISTERED_ORDERABLE_AR)
    return jsonify({
        'providers': result,
        'available': bool(result),
        'message': None if result else LOCK_MESSAGE_AR,
        'directory_note_ar': DIRECTORY_CONTACT_ONLY_AR,
        'registered_label_ar': REGISTERED_ORDERABLE_AR,
    })


# ── تسعير خادمي ──────────────────────────────────────────────
def _resolve_items(kind, reg, raw_items):
    """Phase 6: عناصر قاموس فقط بـcatalog_item_id ولقطة عرض الجهة."""
    if not isinstance(raw_items, list) or not raw_items:
        return None, _err('no_item')
    if len(raw_items) > 20:
        return None, _err('no_item', 400,
                          'الحد الأقصى 20 عنصرًا في الطلب.')
    resolved = []
    for entry in raw_items:
        if not isinstance(entry, dict):
            return None, _err('no_item', 400, 'بيانات عنصر غير صالحة.')
        item_id = entry.get('catalog_item_id') or entry.get('item_id')
        manual_name = (entry.get('manual_name')
                       or entry.get('name') or '').strip()
        qty = entry.get('quantity') or 1
        if item_id:
            try:
                item_id = int(item_id)
            except (TypeError, ValueError):
                return None, _err('no_item', 400, 'عنصر غير صالح.')
            row = None
            if kind == 'lab':
                from src.models.lab_imaging import LabTestCatalog
                row = db.session.get(LabTestCatalog, item_id)
            elif kind == 'radiology':
                from src.models.lab_imaging import ImagingExam
                row = db.session.get(ImagingExam, item_id)
            else:
                from src.models.drugs import Drug
                row = db.session.get(Drug, item_id)
            name = ((row.name_ar or row.name_en) if row else None)
            if not name:
                return None, _err('no_item', 400,
                                  'العنصر المختار غير موجود.')
            from src.services.orderable import item_offers_of
            offers = item_offers_of(kind, reg, [item_id])
            if offers is None:
                return None, _err(
                    'no_provider', 409,
                    'هذه الجهة لا تقدم العنصر المختار فعلًا — '
                    'اختر جهة أخرى من القائمة.')
            offer = offers.get(item_id) or {}
            resolved.append({
                'name': name, 'item_id': item_id,
                'catalog_item_id': item_id,
                'code': getattr(row, 'code', None),
                'category': (getattr(row, 'category', None)
                             or getattr(row, 'modality', None)
                             or getattr(row, 'dosage_form', None)),
                'duration_minutes': offer.get('duration_minutes'),
                'preparation_note': offer.get('preparation_note'),
                'quantity': qty,
                'unit_price_egp': offer.get('price_egp'),
                'manual': False, 'price_source': 'provider',
            })
        elif manual_name:
            # Phase 6: لا نص حر في طلب جديد — طلب مراجعة قاموس
            # منفصل، والطلبات اليدوية القديمة تبقى مقروءة كما هي.
            return None, _err('catalog_item_required', 400)
        else:
            return None, _err('catalog_item_required', 400)
    return resolved, None


def _patient_ceiling(data):
    """سقف يكتبه المريض صراحة (Phase 7) — موجب محدود أو None."""
    raw = (data or {}).get('patient_ceiling_egp')
    if raw is None or raw == '':
        return None, None
    try:
        value = round(float(raw), 2)
    except (TypeError, ValueError):
        value = -1
    if value <= 0 or value > 1000000:
        return None, _err(
            'price_changed', 400,
            'الحد الأقصى للسعر مبلغ موجب بالجنيه — راجعه.')
    return value, None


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
    if kind == 'home_care':
        quote, err = _home_care_quote(data, current_user)
        if err:
            return err
        from src.services.home_care import nurse_public_dict
        return jsonify({
            'kind': kind, 'dispatch_mode': quote['dispatch_mode'],
            'provider': (nurse_public_dict(quote['nurse'].user_id)
                         if quote['nurse'] else None),
            'covering_count': quote.get('covering_count'),
            'governorate': quote.get('governorate'),
            'city': quote.get('city'),
            'price': {'state': 'estimated',
                      'estimated_egp': quote['estimated_egp'],
                      'estimated_label': quote['estimated_label'],
                      'total_egp': None},
            'note': 'السعر النهائي بعرض مقبول فقط.',
        })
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
                  'breakdown': breakdown,
                  'price_summary': of.price_summary_of(
                      None, of.stamp_price_ceilings(
                          dict(breakdown),
                          _patient_ceiling(data)[0]))},
        'manual_review': any(i['manual']
                             for i in breakdown['items']),
        'note': 'السعر من أسعار الجهة المعلنة؛ إن نقص سعر عنصر '
                'تؤكده الجهة ثم توافق أنت قبل التنفيذ.',
    })


# ── home_care مرحلة 1: إنشاء مباشر/مفتوح ─────────────────────
def _home_care_location(data, current_user=None):
    """محافظة/مدينة الطلب من القائمة المغلقة + إحداثيات عنوان
    موثقة بموافقة صريحة فقط. توافق: area_label مدينة فريدة في
    القائمة يستنتج محافظتها. يرجع (gov, city, coords, error)."""
    from src.services.coverage_geo import (
        canonical_city, canonical_governorate, governorate_of_city)
    governorate = canonical_governorate(data.get('governorate'))
    city = (canonical_city(governorate, data.get('city'))
            if governorate else None)
    area = (data.get('area_label') or '').strip()
    if (not governorate or not city) and area:
        gov, cty = governorate_of_city(area)
        governorate = governorate or gov
        city = city or cty
    if (not governorate or not city) and current_user is not None \
            and data.get('location_mode') != 'this_order':
        from src.services.account_location import (
            saved_location, saved_snapshot)
        _saved = saved_snapshot(saved_location(current_user.id))
        governorate = governorate or canonical_governorate(
            _saved.get('governorate'))
        city = city or (canonical_city(governorate, _saved.get('city'))
                        if governorate else None)
        if not data.get('address_snapshot') and _saved:
            data = dict(data, address_snapshot=_saved)
    if not governorate or not city:
        return None, None, None, _err(
            'bad_location', 400,
            'اختر محافظة ومدينة من القائمة المغلقة لمطابقة '
            'تغطية المقدمين، أو احفظ موقع حسابك أولًا.')
    address = data.get('address_snapshot') or {}
    if not isinstance(address, dict):
        address = {}
    coords = None
    lat = address.get('latitude', data.get('latitude'))
    lng = address.get('longitude', data.get('longitude'))
    consent = address.get('consent') is True or \
        data.get('location_consent') is True
    if lat is not None or lng is not None:
        if not consent:
            return None, None, None, _err(
                'bad_location', 400,
                'إحداثيات العنوان تحتاج موافقتك الصريحة، أو '
                'احذفها واكتفِ بالمحافظة والمدينة.')
        coords = of.valid_coords(lat, lng)
        if coords is None:
            return None, None, None, _err(
                'bad_location', 400,
                'إحداثيات العنوان غير صالحة داخل مصر.')
    return governorate, city, coords, None


def _home_care_quote(data, current_user=None):
    """تقديري موسوم من خدمة مقدم بعينه، أو لا سعر للمفتوح — النهائي
    بعرض مقبول فقط. المطابقة هندسية: خدمة فعلية + معتمد نشط +
    تغطية مكتملة تطابق محافظة/مدينة أو نطاق داخل نفس المحافظة."""
    from src.models.provider_foundation import ProviderService
    from src.services.home_care import (
        SERVICE_CATEGORIES, eligible_covering_nurses,
        match_coverage, receiving_eligible_nurse)
    mode = data.get('dispatch_mode') or 'open'
    category = data.get('service_category') or 'home_visit'
    if mode not in ('open', 'direct'):
        return None, _err('no_item', 400, 'طريقة الطلب غير صالحة.')
    if category not in SERVICE_CATEGORIES:
        return None, _err('no_item', 400, 'تصنيف الخدمة غير صالح.')
    governorate, city, coords, loc_err = _home_care_location(
        data, current_user)
    if loc_err:
        return None, loc_err
    if mode == 'direct':
        nurse = receiving_eligible_nurse(
            data.get('requested_nurse_id'), category)
        if nurse is None:
            return None, _err(
                'no_provider', 409,
                'هذا المقدم غير متاح لاستقبال طلبات جديدة حاليًا '
                '— خدمة غير مفعّلة أو تغطية هندسية غير مكتملة.')
        if not match_coverage(nurse.user_id, governorate, city,
                              coords)['matched']:
            return None, _err(
                'no_provider', 409,
                'محافظة/مدينة الطلب خارج تغطية هذا المقدم '
                'الهندسية المعلنة.')
        service = None
        if data.get('provider_service_id'):
            service = ProviderService.query.filter_by(
                id=data['provider_service_id'], user_id=nurse.user_id,
                role='nurse', is_active=True).first()
            if service is None or service.category != category:
                return None, _err(
                    'no_provider', 409,
                    'هذه الخدمة غير مفعّلة عند المقدم المختار.')
        estimated = service.price if service else None
        return {
            'dispatch_mode': mode, 'service_category': category,
            'nurse': nurse, 'service': service,
            'governorate': governorate, 'city': city,
            'patient_coords': coords,
            'estimated_egp': estimated,
            'estimated_label': (
                f'سعر تقديري {estimated:g} جنيه من خدمة المقدم '
                'المعلنة — النهائي بعرض يقبله المريض'
                if estimated is not None
                else 'لا سعر تقديري — النهائي بعرض مقبول فقط'),
        }, None
    covering = eligible_covering_nurses(
        category=category, governorate=governorate, city=city,
        patient_coords=coords)
    if not covering:
        return None, _err(
            'no_provider', 409,
            'لا يوجد مقدم رعاية منزلية معتمد بتغطية هندسية '
            'مكتملة يغطي هذه المحافظة والمدينة ويقدم هذه '
            'الخدمة حاليًا — الخدمة مقفولة لها حتى يسجل مقدم '
            'معتمد تغطيتها.')
    return {
        'dispatch_mode': mode, 'service_category': category,
        'nurse': None, 'service': None,
        'governorate': governorate, 'city': city,
        'patient_coords': coords,
        'estimated_egp': None,
        'estimated_label': 'لا سعر تقديري للطلب المفتوح — '
                           'النهائي بعرض مقبول فقط',
        'covering_count': len(covering),
    }, None


def _submit_home_care(current_user, data, idem_key):
    from src.models.professional import (
        NursingRequestStatusHistory, NursingServiceRequest)
    from src.services.home_care import (
        CANCELLATION_POLICY, CATEGORY_LABELS_AR,
        eligible_covering_nurses, nurse_public_dict,
        sorted_covering_nurses, start_dispatch)
    quote, err = _home_care_quote(data, current_user)
    if err:
        return err
    service_type = (data.get('service_type') or '').strip()
    if quote['service'] is not None:
        service_type = quote['service'].name
    if not service_type:
        service_type = CATEGORY_LABELS_AR[quote['service_category']]
    area = (data.get('area_label') or '').strip() or (
        f"{quote['city']}، {quote['governorate']}")
    address = data.get('address_snapshot') or {}
    if not isinstance(address, dict):
        address = {}
    detailed = (address.get('address') or data.get('address')
                or '').strip()
    # موقع الحساب افتراضيًا: بلا عنوان/محافظة في الطلب تُؤخذ من
    # المحفوظ؛ المختلف يحتاج تأكيد «لهذا الطلب فقط» صراحة.
    from src.services.account_location import (
        resolve_order_location, saved_location, saved_snapshot)
    _saved_snap = saved_snapshot(saved_location(current_user.id))
    if not detailed and _saved_snap.get('address'):
        detailed = _saved_snap['address'].strip()
    _submitted_snap = dict(address)
    if detailed:
        _submitted_snap['address'] = detailed
    _submitted_snap.setdefault('governorate', quote['governorate'])
    _submitted_snap.setdefault('city', quote['city'])
    if quote.get('patient_coords'):
        _submitted_snap.update({
            'latitude': quote['patient_coords'][0],
            'longitude': quote['patient_coords'][1], 'consent': True})
    _resolved_snap, _loc_err = resolve_order_location(
        current_user.id, data, _submitted_snap)
    if _loc_err:
        return _err('bad_location', 400, _loc_err)
    if not detailed:
        return _err('bad_location', 400,
                    'اكتب العنوان التفصيلي — لا يظهر إلا للمقدم '
                    'المقبول فقط.')
    # لقطة موقع منظفة بقائمة بيضاء: إحداثيات موثقة بموافقة فقط،
    # ومحافظة/مدينة القائمة المغلقة + مصدر الموقع مع الطلب
    address, address_err = _clean_address_snapshot(
        dict(address, address=detailed,
             governorate=quote['governorate'], city=quote['city'],
             **({'latitude': quote['patient_coords'][0],
                 'longitude': quote['patient_coords'][1],
                 'consent': True}
                if quote.get('patient_coords') else {})),
        data)
    if address_err:
        return address_err
    if not quote.get('patient_coords'):
        address.pop('accuracy_m', None)
    address['location_mode'] = _resolved_snap.get(
        'location_mode', 'this_order')
    description = (data.get('description') or '').strip()
    if not description:
        return _err('needs_info', 400,
                    'اكتب وصفًا لازمًا مختصرًا يظهر للمقدمين قبل '
                    'القبول (بلا عنوان تفصيلي أو تواصل).')
    scheduled = _parse_dt(data.get('scheduled_at')
                          or data.get('proposed_datetime'))
    if (data.get('scheduled_at') or data.get('proposed_datetime')) \
            and scheduled is None:
        return _err('appointment_unconfirmed', 400, 'موعد غير صالح.')
    # بند 3: سعر مريض اختياري عند الإنشاء بحدود — لا صفر/سالب،
    # عملة EGP فقط، وتقديري قابل للتفاوض لا سعر نهائي.
    patient_amount = data.get('patient_price_amount',
                              data.get('patient_price_egp'))
    patient_note = (data.get('patient_price_note') or '').strip()[:500] \
        or None
    if data.get('patient_price_currency') not in (None, '', 'EGP'):
        return _err('price_changed', 400,
                    'عملة سعر المريض جنيه مصري (EGP) فقط.')
    if patient_amount is not None and patient_amount != '':
        from types import SimpleNamespace

        from src.services.home_care import validate_patient_price
        patient_amount, price_err = validate_patient_price(
            SimpleNamespace(price_snapshot=quote['estimated_egp']),
            patient_amount)
        if price_err:
            return _err('price_changed', 400, price_err)
    else:
        patient_amount = None
    now = datetime.utcnow()
    # صلاحية استقبال العروض: اختيار المريض، وافتراضي معلن 48 ساعة
    try:
        validity_hours = float(data.get('offer_validity_hours') or 48)
    except (TypeError, ValueError):
        validity_hours = 48
    validity_hours = min(max(validity_hours, 1), 24 * 14)
    expires_at = now + timedelta(hours=validity_hours)
    if scheduled and quote['nurse'] is not None:
        from src.models.provider_foundation import booking_block_reason
        block = booking_block_reason(
            quote['nurse'].user_id, 'nurse', scheduled,
            quote['service'].duration_minutes
            if quote['service'] else None)
        if block:
            return _err('appointment_unconfirmed', 409, block)
    item = NursingServiceRequest(
        patient_id=current_user.id, nurse_id=None,
        requested_by_user_id=current_user.id,
        requester_role='patient', provider_role='nurse',
        request_type=data.get('request_type')
        if data.get('request_type') in (
            'nursing', 'home_visit', 'home_service') else 'home_visit',
        service_type=service_type[:80],
        requested_nurse_id=(quote['nurse'].user_id
                            if quote['nurse'] else None),
        provider_service_id=(quote['service'].id
                             if quote['service'] else None),
        price_snapshot=quote['estimated_egp'],
        description=description[:2000], address=detailed[:1000],
        scheduled_at=scheduled, status='PENDING',
        flow_status='submitted', price_state='estimated',
        appointment_state='proposed' if scheduled else 'none',
        proposed_datetime=scheduled,
        address_snapshot_json=json.dumps(
            dict(address, address=detailed), ensure_ascii=False),
        manual_review=False, expires_at=expires_at,
        idempotency_key=idem_key[:120] or None, submitted_at=now,
        dispatch_mode=quote['dispatch_mode'], area_label=area[:200],
        governorate=quote['governorate'], city=quote['city'],
        service_category=quote['service_category'],
        # سياسة إلغاء محفوظة داخل الطلب وقت التأكيد (مرحلة 2)
        cancellation_policy_json=json.dumps(
            CANCELLATION_POLICY, ensure_ascii=False),
        patient_price_amount=patient_amount,
        patient_price_egp=patient_amount,
        patient_price_currency='EGP',
        patient_price_note=patient_note,
        patient_price_set_at=now if patient_amount is not None
        else None)
    try:
        db.session.add(item)
        db.session.flush()
        db.session.add(NursingRequestStatusHistory(
            request_id=item.id, status='PENDING',
            changed_by=current_user.id,
            note='طلب رعاية منزلية OrderFlow'))
        of.record_event('home_care', item, 'draft', 'submitted',
                        current_user,
                        reason='أكّد المريض الإرسال بعد مراجعة '
                               'السعر التقديري/العروض')
        if idem_key:
            from src.models.order_flow import OrderIdempotencyKey
            db.session.add(OrderIdempotencyKey(
                user_id=current_user.id, key=idem_key[:120],
                kind='home_care', order_id=item.id))
        from src.models.order_flow import OrderDraft
        OrderDraft.query.filter_by(
            user_id=current_user.id, kind='home_care').delete()
        db.session.commit()
    except Exception:
        db.session.rollback()
        return _err('save_failed', 500)
    if quote['dispatch_mode'] == 'direct':
        recipients = [quote['nurse'].user_id]
        message = (f'طلب رعاية منزلية موجّه إليك رقم '
                   f'HOME_CARE-{item.id} في منطقة {area} — قدّم '
                   'عرضك بسعر وصلاحية من صفحة الطلب.')
    else:
        # مرحلة 2: دفعة أولى محدودة مرتبة، وتوسيع لاحق عند
        # عدم وصول عرض — لا إرسال لكل المغطّين دفعة واحدة.
        covering_ids = [n.user_id for n in sorted_covering_nurses(
            area, quote['service_category'],
            exclude_user_id=current_user.id,
            governorate=quote['governorate'], city=quote['city'],
            patient_coords=quote.get('patient_coords'))]
        recipients = start_dispatch(item, covering_ids, now)
        db.session.commit()
        message = (f'طلب رعاية منزلية مفتوح رقم HOME_CARE-{item.id} '
                   f'في منطقة {area} — قدّم عرضك بسعر ومدة وصلاحية.')
    notify = of.notify_order(
        'home_care', item, 'submitted', recipients + [current_user.id],
        'طلب رعاية منزلية جديد', message, dedupe_suffix='v1')
    return jsonify({
        'order': of.serialize_order('home_care', item,
                                    viewer=current_user, detail=True),
        'notification': notify,
        'message': 'أُرسل الطلب — السعر النهائي بعرض تقبله أنت فقط.',
    }), 201




_ADDRESS_TEXT_LIMITS = {
    'address': 1000, 'address_details': 1000,
    'governorate': 120, 'city': 120, 'place_name': 200,
}
_LOCATION_SOURCES = {'gps', 'manual', 'saved', 'gps+manual'}


def _clean_address_snapshot(raw, data=None):
    """لقطة موقع الطلب: الموقع بالتحديد (GPS بموافقة صريحة) أو
    الإدخال اليدوي (محافظة/مدينة/عنوان) يُحفظ مع الطلب نفسه —
    حتى عند الاستلام/الحضور إن أرفقه المريض. قائمة بيضاء بحدود
    طول، إحداثيات صالحة داخل مصر فقط وبموافقة، وبلا موافقة
    تُحذف الإحداثيات وحدها. يرجع (snapshot, error_response)."""
    raw = raw if isinstance(raw, dict) else {}
    data = data if isinstance(data, dict) else {}
    snap = {}
    for key, limit in _ADDRESS_TEXT_LIMITS.items():
        value = raw.get(key)
        if not (isinstance(value, str) and value.strip()):
            value = data.get(key)
        if isinstance(value, str) and value.strip():
            snap[key] = value.strip()[:limit]
    if not snap.get('place_name') and (snap.get('city')
                                       or snap.get('governorate')):
        snap['place_name'] = '، '.join(
            v for v in (snap.get('city'), snap.get('governorate'))
            if v)
    source = raw.get('source') or data.get('location_source')
    if source in _LOCATION_SOURCES:
        snap['source'] = source
    lat = raw.get('latitude', data.get('latitude'))
    lng = raw.get('longitude', data.get('longitude'))
    consent = raw.get('consent') is True or \
        data.get('location_consent') is True
    if (lat is not None or lng is not None) and consent:
        coords = of.valid_coords(lat, lng)
        if coords is None:
            return None, _err(
                'bad_location', 400,
                'إحداثيات الموقع المرفقة غير صالحة داخل مصر — '
                'أعد تحديد موقعك أو اكتفِ بالإدخال اليدوي.')
        snap['latitude'], snap['longitude'] = coords
        snap['consent'] = True
        try:
            accuracy = float(raw.get('accuracy_m'))
        except (TypeError, ValueError):
            accuracy = None
        if accuracy is not None and 0 <= accuracy <= 100000:
            snap['accuracy_m'] = accuracy
        if 'source' not in snap:
            snap['source'] = ('gps+manual' if snap.get('governorate')
                              or snap.get('city') else 'gps')
    elif 'source' not in snap and (snap.get('governorate')
                                   or snap.get('city')
                                   or snap.get('address')):
        snap['source'] = 'manual'
    return snap, None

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
    if kind == 'home_care':
        return _submit_home_care(current_user, data, idem_key)
    reg, breakdown, err = _quote(kind, data)
    if err:
        return err
    patient_ceiling, ceiling_err = _patient_ceiling(data)
    if ceiling_err:
        return ceiling_err
    if not breakdown.get('all_priced') and patient_ceiling is None:
        return _err(
            'price_changed', 400,
            'السعر بعد قبول الجهة — اكتب حدًا أقصى بالجنيه توافق '
            'عليه قبل الإرسال، وأي سعر فوقه يحتاج موافقتك.')
    of.stamp_price_ceilings(breakdown, patient_ceiling)
    fulfillment = data.get('fulfillment') or 'pickup'
    # الموقع بالتحديد أو اليدوي يُحفظ مع الطلب (لقطة منظفة) —
    # العنوان التفصيلي لازم للتوصيل/المنزلي فقط، والمحافظة/
    # المدينة/الإحداثيات الموافق عليها تبقى حتى عند الاستلام.
    address, address_err = _clean_address_snapshot(
        data.get('address_snapshot'), data)
    if address_err:
        return address_err
    from src.services.account_location import resolve_order_location
    address, location_err = resolve_order_location(
        current_user.id, data, address)
    if location_err:
        return _err('bad_location', 400, location_err)
    needs_address = fulfillment in ('delivery', 'home')
    if needs_address and not (address.get('address') or '').strip():
        return _err('bad_location', 400,
                    'اكتب عنوان التوصيل/السحب المنزلي أولًا.')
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
                      'catalog_item_id': i.get('catalog_item_id'),
                      'code': i.get('code'),
                      'category': i.get('category'),
                      'duration_minutes': i.get('duration_minutes'),
                      'preparation_note': i.get('preparation_note'),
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
                collection_lat=(address.get('latitude')
                                if fulfillment == 'home' else None),
                collection_lng=(address.get('longitude')
                                if fulfillment == 'home' else None),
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
                     'catalog_item_id': i.get('catalog_item_id'),
                     'category': i.get('category'),
                     'duration_minutes': i.get('duration_minutes'),
                     'preparation_note': i.get('preparation_note'),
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
                exam_ids, answers, patient=patient)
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
        if k == 'home_care' and not of.is_admin(user):
            if role == 'patient':
                query = query.filter_by(patient_id=user.id)
            elif role == 'nurse':
                rows = query.order_by(
                    model.created_at.desc()).limit(300).all()
                for item in rows:
                    if item.patient_id == user.id:
                        continue
                    if of.can_access_order(user, k, item):
                        _maybe_expire(k, item, user)
                        out.append((k, item))
                continue
            else:
                continue
        elif of.is_admin(user):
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
            # معرف التسجيل الثابت فقط — لا مطابقة بالاسم للطلبات القديمة
            if k == 'pharmacy':
                query = query.filter(model.preferred_pharmacy_id == reg.id)
            else:
                query = query.filter(
                    model.provider_registration_id == reg.id)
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
    return jsonify({'orders': [of.serialize_order(k, i, viewer=current_user)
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
    from src.models.provider_foundation import record_receipt
    for k, i in rows:
        if of.is_assigned_provider(current_user, k, i):
            record_receipt(k, i.id, current_user.id, 'received')
    db.session.commit()
    return jsonify({'orders': [of.serialize_order(k, i, viewer=current_user)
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
    if kind == 'home_care' and item.patient_id != current_user.id:
        from src.services.home_care import access_level_of, log_access
        level = access_level_of(current_user, item) or 'preview'
        fields = (['area_label', 'approx_time', 'description',
                   'service_type', 'offers']
                  if level == 'preview' else
                  ['area_label', 'address', 'contact', 'documents',
                   'description', 'visit_notes'])
        log_access(item, current_user, level, fields)
    if of.is_assigned_provider(current_user, kind, item):
        from src.models.provider_foundation import record_receipt
        record_receipt(kind, item.id, current_user.id, 'opened')
        db.session.commit()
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
    is_patient = bool(patient and item.patient_id == patient.id) or (
        kind == 'home_care' and item.patient_id == current_user.id)
    if kind == 'home_care':
        # القبول فقط بقبول عرض ذريًا؛ مرحلة 2: وصول موثق قبل
        # التنفيذ، وتقرير زيارة قبل ready/الإغلاق، وتأكيد مريض
        # قبل completed.
        if to_flow == 'accepted':
            return _err(
                'invalid_transition', 409,
                'قبول الرعاية المنزلية يكون بقبول عرض المقدم '
                'من المريض فقط — لا قبول مباشر.')
        is_owner = item.patient_id == current_user.id
        if of.is_admin(current_user):
            pass
        elif is_owner:
            if to_flow not in ('cancelled', 'submitted', 'completed'):
                return _err('forbidden', 403,
                            'المريض لا يغيّر حالات تنفيذ الزيارة.')
            if to_flow == 'completed' and not getattr(
                    item, 'visit_report_json', None):
                return _err(
                    'needs_info', 409,
                    'مش هينفع نقفل الطلب قبل تقرير الزيارة.')
        elif is_provider:
            if to_flow not in ('scheduled', 'in_progress', 'ready',
                               'needs_action', 'cancelled'):
                return _err('forbidden', 403,
                            'المقدم المسند لا ينقل الطلب لهذه الحالة.')
            if to_flow == 'in_progress' and not getattr(
                    item, 'arrived_at', None):
                return _err(
                    'needs_info', 409,
                    'سجّل وصولك الأول بزر «وصلت» قبل بدء الخدمة.')
            if to_flow == 'ready' and not getattr(
                    item, 'visit_report_json', None):
                return _err(
                    'needs_info', 409,
                    'مش هينفع تقفل الخدمة قبل ما تكتب تقرير الزيارة.')
        else:
            return _err('forbidden', 403)
        # إلغاء متدرج: مبلغ معلن قبل التنفيذ وتأكيد صريح عند رسوم
        if to_flow == 'cancelled' and is_owner:
            from src.services.home_care import cancellation_quote
            quote = cancellation_quote(item)
            if quote['fee_egp'] and data.get('confirm_fee') is not True:
                return _err(
                    'price_changed', 409,
                    quote['label_ar'] + ' أكّد الإلغاء بالمبلغ أولًا.')
            item.cancellation_fee_egp = quote['fee_egp']
            item.cancellation_fee_percent = quote['percent']
            item.cancelled_by_role = 'patient'
        if to_flow == 'cancelled' and is_provider and \
                of.flow_status_of(kind, item) in (
                    'accepted', 'scheduled'):
            # إلغاء مقدم بعد قبول: إشعار وإعادة نشر، لا إغلاق على
            # المريض — العرض المقبول يُغلق ويُفتح التوزيع من جديد.
            return _home_care_provider_cancel(
                current_user, item, reason)
    elif of.is_admin(current_user):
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
    if kind == 'home_care':
        if to_flow in ('cancelled', 'rejected', 'expired'):
            from src.services.home_care import close_pending_offers
            close_pending_offers(item, reason or 'أُغلق الطلب')
        if to_flow == 'completed' and data.get('visit_notes'):
            item.visit_notes = str(data['visit_notes'])[:2000]
        from src.models.professional import (
            NursingRequestStatusHistory)
        db.session.add(NursingRequestStatusHistory(
            request_id=item.id, status=item.status,
            changed_by=current_user.id, note=reason))
    if is_provider:
        from src.models.provider_foundation import record_receipt
        record_receipt(kind, item.id, current_user.id, 'acted', to_flow)
    db.session.commit()
    reg = of.provider_registration_of(kind, item)
    recipients = [reg.user_id if reg else None]
    owner = None
    if kind == 'home_care':
        recipients = [item.nurse_id or item.requested_nurse_id,
                      item.patient_id]
    else:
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
    return jsonify({'order': of.serialize_order(
        kind, item, viewer=current_user, detail=True),
        'notification': notify})


@order_flow_bp.route('/orders/<kind>/<int:order_id>/price',
                     methods=['POST'])
@token_required
def propose_price(current_user, kind, order_id):
    """الجهة تؤكد/تعدّل سعرًا بسبب — لا تنفيذ إلا بموافقة مريض."""
    if not _kind_or_404(kind):
        return _err('no_item', 404, 'نوع طلب غير معروف.')
    if kind == 'home_care':
        return _err('price_changed', 409,
                    'سعر الرعاية المنزلية يثبت بعرض يقبله المريض '
                    'فقط — لا تعديل سعر مباشر.')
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
    if getattr(item, 'price_state', None) == 'locked':
        return _err('price_changed', 409,
                    'السعر مقفل نهائيًا — لا تعديل بعد القفل.')
    breakdown = of.price_breakdown_of(item) or of.compute_breakdown(
        of.items_of(kind, item))
    ceilings = {k: breakdown.get(k, getattr(item, k, None)) for k in
                ('provider_ceiling_egp', 'patient_ceiling_egp',
                 'max_total_egp')}
    # أسعار عناصر من الجهة بنفس الترتيب — لا إجمالي حر (Phase 7)
    unit_prices = data.get('unit_prices')
    if isinstance(unit_prices, list):
        for line, unit in zip(breakdown['items'], unit_prices):
            if unit is not None:
                try:
                    unit = round(float(unit), 2)
                except (TypeError, ValueError):
                    unit = -1
                if unit < 0:
                    return _err('price_changed', 400,
                                'سعر عنصر لا يكون سالبًا.')
                line['unit_price_egp'] = unit
                line['price_source'] = 'provider'
    service_fee = data.get('service_fee_egp',
                           breakdown.get('service_fee_egp'))
    delivery_fee = data.get('delivery_fee_egp',
                            breakdown.get('delivery_fee_egp'))
    for fee in (service_fee, delivery_fee):
        if fee is not None:
            try:
                fee_ok = float(fee) >= 0
            except (TypeError, ValueError):
                fee_ok = False
            if not fee_ok:
                return _err('price_changed', 400,
                            'الرسوم لا تكون سالبة.')
    breakdown = of.compute_breakdown(
        breakdown['items'], service_fee, delivery_fee)
    breakdown.update(ceilings)
    if breakdown['total_egp'] is None:
        return _err('price_changed', 400,
                    'أدخل أسعار كل العناصر — لا إجمالي حر بلا سطور.')
    if data.get('total_egp') is not None:
        try:
            sent_total = round(float(data['total_egp']), 2)
        except (TypeError, ValueError):
            sent_total = -1
        if sent_total != breakdown['total_egp']:
            return _err(
                'price_changed', 400,
                'الإجمالي المرسل لا يساوي مجموع السطور والرسوم — '
                'صحّح أسعار العناصر.')
    max_total = ceilings['max_total_egp']
    within = max_total is not None and \
        breakdown['total_egp'] <= max_total
    # داخل السقف المتفق: قفل مباشر (موافقة المريض المسبقة بالسقف)
    # فوقه/بلا سقف: بانتظار موافقة صريحة ولا تنفيذ قبلها
    of.set_price(kind, item, breakdown,
                 'locked' if within else 'provider_confirmed',
                 current_user, reason=reason,
                 approved_by=None)
    of.record_event(kind, item, of.flow_status_of(kind, item),
                    of.flow_status_of(kind, item), current_user,
                    reason=f'سعر مؤكد من الجهة: {reason}')
    db.session.commit()
    from src.models.patient import Patient
    patient_row = db.session.get(Patient, item.patient_id)
    notify = of.notify_order(
        kind, item, 'price_provider_confirmed',
        [patient_row.user_id if patient_row else None],
        'سعر نهائي داخل حدك الأقصى' if within
        else 'سعر يحتاج موافقتك',
        f'أكدت الجهة سعر طلب {kind.upper()}-{item.id}: '
        f'{breakdown["total_egp"]:g} جنيه. '
        + ('داخل الحد الأقصى المتفق — أصبح نهائيًا.' if within
           else 'فوق الحد المتفق — لن يُنفَّذ إلا بموافقتك.'),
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
    if kind == 'home_care':
        return _err('price_changed', 409,
                    'وافق على عرض مقدم بعينه من قائمة العروض.')
    item = _load(kind, order_id)
    patient = of.patient_of(current_user)
    if item is None or not patient or item.patient_id != patient.id:
        return _err('forbidden', 404,
                    'الطلب غير موجود أو ليس من طلباتك.')
    if getattr(item, 'price_state', None) != 'provider_confirmed':
        return _err('price_changed', 409,
                    'لا يوجد سعر معدّل بانتظار موافقتك.')
    breakdown = of.price_breakdown_of(item)
    if breakdown.get('total_egp') is not None:
        breakdown['patient_ceiling_egp'] = breakdown['total_egp']
        breakdown['max_total_egp'] = breakdown['total_egp']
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
    is_patient = bool(patient and item.patient_id == patient.id) or (
        kind == 'home_care' and item.patient_id == current_user.id)
    reg = of.provider_registration_of(kind, item)
    if kind == 'home_care' and item.nurse_id:
        from src.models.provider_foundation import booking_block_reason
        block = booking_block_reason(item.nurse_id, 'nurse', when)
        if block:
            return _err('appointment_unconfirmed', 409, block)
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
        if kind == 'home_care':
            if not item.nurse_id:
                return _err('appointment_unconfirmed', 409,
                            'لا موعد مؤكد قبل قبول عرض مقدم.')
            item.scheduled_at = when
        else:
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
    if kind == 'home_care':
        recipients = [item.patient_id, item.nurse_id]
    else:
        from src.models.patient import Patient
        patient_row = db.session.get(Patient, item.patient_id)
        recipients = [patient_row.user_id if patient_row else None,
                      reg.user_id if reg else None]
    notify = of.notify_order(
        kind, item, 'appointment', recipients,
        'موعد طلبك',
        ('تأكد موعد طلب ' if confirm else 'اقترحت الجهة موعدًا '
         'غير مؤكد لطلب ') + f'{kind.upper()}-{item.id}: '
        f'{when.strftime("%Y-%m-%d %H:%M")}.',
        dedupe_suffix=datetime.utcnow().strftime('%Y%m%d%H%M%S%f'))
    return jsonify({'order': of.serialize_order(
        kind, item, viewer=current_user, detail=True),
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
    start = (getattr(item, 'scheduled_at', None)
             if kind == 'home_care'
             else getattr(item, 'scheduled_datetime', None))
    if getattr(item, 'appointment_state', None) != 'confirmed' \
            or not start:
        return _err('appointment_unconfirmed', 409,
                    'ملف التقويم لموعد مؤكد فقط.')
    end = start + timedelta(hours=1)
    fmt = '%Y%m%dT%H%M%SZ'
    body = ('BEGIN:VCALENDAR\r\nVERSION:2.0\r\n'
            'PRODID:-//Saheaty//Orders//AR\r\nBEGIN:VEVENT\r\n'
            f'UID:{kind}-{item.id}@sahty\r\n'
            f'DTSTART:{start.strftime(fmt)}\r\n'
            f'DTEND:{end.strftime(fmt)}\r\n'
            f'SUMMARY:طلب {of.CONFIGS[kind]["label_ar"]} '
            f'{kind.upper()}-{item.id}\r\n'
            'DESCRIPTION:تذكير من صحتي بموعد طلبك. '
            'لمنبه الهاتف نفسه افتح تطبيق الساعة واضبط منبهًا '
            'بموعد الطلب — الموقع لا يضبطه مباشرة.\r\n'
            # تنبيه عرض + منبه صوتي قبل الموعد بـ30 دقيقة وعنده
            'BEGIN:VALARM\r\nACTION:DISPLAY\r\n'
            'DESCRIPTION:بعد 30 دقيقة موعد طلبك\r\n'
            'TRIGGER:-PT30M\r\nEND:VALARM\r\n'
            'BEGIN:VALARM\r\nACTION:AUDIO\r\n'
            'ATTACH;VALUE=URI:Glass\r\n'
            'TRIGGER:-PT30M\r\nREPEAT:2\r\nDURATION:PT1M\r\n'
            'END:VALARM\r\n'
            'BEGIN:VALARM\r\nACTION:DISPLAY\r\n'
            'DESCRIPTION:موعد طلبك الآن\r\n'
            'TRIGGER:PT0M\r\nEND:VALARM\r\n'
            'BEGIN:VALARM\r\nACTION:AUDIO\r\n'
            'ATTACH;VALUE=URI:Glass\r\n'
            'TRIGGER:PT0M\r\nREPEAT:2\r\nDURATION:PT1M\r\n'
            'END:VALARM\r\n'
            'END:VEVENT\r\nEND:VCALENDAR\r\n')
    return Response(body, mimetype='text/calendar', headers={
        'Content-Disposition':
        f'attachment; filename=saheaty-{kind}-{item.id}.ics'})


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
        from src.services.account_location import (
            legacy_address_suggestion)
        return jsonify({
            'location': row.to_dict() if row else None,
            'legacy_address_suggestion':
                legacy_address_suggestion(current_user.id)})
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
    row.governorate = (str(data.get('governorate') or '')
                       .strip()[:120] or None)
    row.city = str(data.get('city') or '').strip()[:120] or None
    row.place_name = ((data.get('place_name') or '')[:200]
                      or '، '.join(v for v in (row.city,
                                                row.governorate)
                                    if v) or None)
    from src.services.account_location import sync_patient_address
    sync_patient_address(current_user.id, row.address)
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


# ── home_care: تغطية هندسية للمقدم + قائمة مغلقة ────────────
@order_flow_bp.route('/orders/home_care/coverage-options',
                     methods=['GET'])
@token_required
def home_care_coverage_options(current_user):
    from src.services.coverage_geo import coverage_options
    return jsonify(coverage_options())


@order_flow_bp.route('/provider/home-care-coverage',
                     methods=['GET', 'PUT'])
@token_required
def provider_home_care_coverage(current_user):
    """تغطية المقدم الهندسية: قراءة حالته ورسالة الاكتمال،
    واستبدال كامل بتحقق خادمي (محافظة/مدينة مغلقة، نطاق
    1–30كم بمركز داخل نفس المحافظة). تعديلها لا يؤثر على
    طلبات قائمة — مستلموها لقطة وقت الإنشاء."""
    from src.services.coverage_geo import coverage_options
    from src.services.home_care import (
        coverage_status_of, replace_coverage)
    if of.current_role(current_user) != 'nurse':
        return _err('forbidden', 403,
                    'التغطية الهندسية لحساب مقدم رعاية منزلية '
                    '(تمريض) فقط.')
    if request.method == 'GET':
        return jsonify({
            **coverage_status_of(current_user.id),
            'options': coverage_options()})
    data = request.get_json(silent=True) or {}
    entries = data.get('coverage')
    if entries is None and data.get('governorate'):
        entries = [data]
    rows, error = replace_coverage(current_user.id, entries)
    if error:
        db.session.rollback()
        return _err('bad_location', 400, error)
    db.session.commit()
    status = coverage_status_of(current_user.id)
    return jsonify({
        **status,
        'message': status['message_ar'],
    })


# ── home_care: عروض وقبول ذري أول-يفوز ───────────────────────
def _home_care_item_or_404(order_id):
    from src.models.professional import NursingServiceRequest
    return db.session.get(NursingServiceRequest, order_id)


@order_flow_bp.route('/orders/home_care/<int:order_id>/offers',
                     methods=['GET', 'POST'])
@token_required
def home_care_offers(current_user, order_id):
    from src.models.home_care import OrderOffer
    from src.services.home_care import (
        covers_order, dispatch_recipients_of, eligible_nurse,
        offer_dict)
    item = _home_care_item_or_404(order_id)
    if item is None or not of.can_access_order(
            current_user, 'home_care', item):
        return _err('forbidden', 404,
                    'الطلب غير موجود أو لا صلاحية لك عليه.')
    _maybe_expire('home_care', item, current_user)
    if request.method == 'GET':
        offers = OrderOffer.query.filter_by(
            kind='home_care', order_id=item.id).order_by(
                OrderOffer.created_at.asc()).all()
        if not of.is_admin(current_user) and \
                item.patient_id != current_user.id:
            offers = [o for o in offers
                      if o.provider_user_id == current_user.id]
        elif item.patient_id == current_user.id:
            # اعتذار مقدم بلا اسم عند المريض — عدد فقط في الطلب
            offers = [o for o in offers if not (
                o.status == 'rejected' and getattr(
                    o, 'decision_by_role', None) == 'provider')]
        return jsonify({'offers': [
            offer_dict(o, viewer=current_user, item=item)
            for o in offers]})
    # تقديم/تحديث عرض: مقدم مؤهل، مباشر موجّه له أو مفتوح يغطيه
    if of.current_role(current_user) != 'nurse' or \
            item.patient_id == current_user.id:
        return _err('forbidden', 403,
                    'العرض من مقدم رعاية منزلية معتمد فقط.')
    if eligible_nurse(current_user.id, item.service_category) is None:
        return _err('no_provider', 403,
                    'حسابك غير مؤهل/منشور أو لا تقدم هذه الخدمة '
                    'مفعّلة حاليًا.')
    if item.dispatch_mode == 'direct' and \
            item.requested_nurse_id != current_user.id:
        return _err('forbidden', 404,
                    'هذا الطلب موجّه لمقدم آخر.')
    # طلب قائم لا يتأثر بتعديل التغطية: من كان ضمن مستلمي
    # التوزيع وقت الإنشاء يقدر يعرض، وغيره لازم يطابق الآن.
    if item.dispatch_mode == 'open' and \
            current_user.id not in dispatch_recipients_of(item) \
            and not covers_order(current_user.id, item):
        return _err('forbidden', 403,
                    'محافظة/مدينة الطلب خارج تغطيتك الهندسية '
                    'المعلنة.')
    if item.dispatch_mode not in ('direct', 'open'):
        return _err('invalid_transition', 409,
                    'طلب قديم بمساره القائم — لا عروض عليه.')
    if of.flow_status_of('home_care', item) not in (
            'submitted', 'under_review', 'needs_action'):
        return _err('invalid_transition', 409,
                    'الطلب لم يعد يستقبل عروضًا.')
    data = request.get_json(silent=True) or {}
    from src.services.home_care import (
        COUNTER_MAX_ROUNDS, patient_price_of)
    patient_amount = patient_price_of(item)
    accept_patient_price = data.get('accept_patient_price') is True \
        or data.get('offer_basis') == 'patient_price'
    wants_counter = data.get('counter') is True \
        or data.get('offer_basis') == 'counter'
    # بند 3: بسعر مريض محدد لا طريق ثالث — اقبل سعره كما هو
    # (لا سعر غيره) أو اقترح سعرًا مختلفًا بسبب إلزامي (مضاد).
    if accept_patient_price:
        if patient_amount is None:
            return _err('price_changed', 409,
                        'المريض لم يحدد سعرًا — قدّم عرضك بسعرك.')
        if data.get('price_egp') is not None:
            try:
                given = round(float(data['price_egp']), 2)
            except (TypeError, ValueError):
                given = None
            if given != round(float(patient_amount), 2):
                return _err(
                    'price_changed', 400,
                    'قبول سعر المريض يكون بسعره كما هو — '
                    'لا سعر غيره. لسعر مختلف استخدم '
                    '«اقترح سعر تاني».')
        price = round(float(patient_amount), 2)
        basis = 'patient_price'
    else:
        try:
            price = round(float(data.get('price_egp')), 2)
        except (TypeError, ValueError):
            return _err('price_changed', 400,
                        'اكتب سعر عرضك الصريح بالجنيه.')
        if price <= 0 or price > 1000000:
            return _err('price_changed', 400,
                        'السعر لازم يكون أكبر من صفر.')
        if patient_amount is not None:
            if price == round(float(patient_amount), 2):
                return _err(
                    'price_changed', 400,
                    'ده نفس سعر المريض — استخدم '
                    '«اقبل سعر المريض».')
            basis = 'counter'
            wants_counter = True
        elif wants_counter:
            return _err('price_changed', 409,
                        'المريض لم يحدد سعرًا — عرضك العادي '
                        'هو البداية، لا سعر مضاد.')
        else:
            basis = 'provider_offer'
    duration = data.get('duration_minutes')
    if duration is None:
        return _err('needs_info', 400,
                    'اكتب مدة الخدمة المتوقعة بالدقائق — '
                    'مفيش عرض من غير مدة.')
    try:
        duration = int(duration)
    except (TypeError, ValueError):
        return _err('needs_info', 400, 'مدة غير صالحة.')
    if duration <= 0 or duration > 60 * 24 * 30:
        return _err('needs_info', 400, 'مدة غير صالحة.')
    price_change_reason = (
        data.get('price_change_reason') or '').strip()[:500] or None
    if basis == 'counter' and not price_change_reason:
        return _err(
            'price_changed', 400,
            'اكتب سبب السعر المختلف عن سعر المريض — '
            'السبب إلزامي عند الاختلاف.')
    proposed = _parse_dt(data.get('proposed_datetime'))
    if data.get('proposed_datetime') and proposed is None:
        return _err('appointment_unconfirmed', 400, 'موعد غير صالح.')
    if proposed:
        from src.models.provider_foundation import booking_block_reason
        block = booking_block_reason(
            current_user.id, 'nurse', proposed, duration)
        if block:
            return _err('appointment_unconfirmed', 409, block)
    service_id = data.get('provider_service_id')
    if service_id:
        from src.models.provider_foundation import ProviderService
        service = ProviderService.query.filter_by(
            id=service_id, user_id=current_user.id, role='nurse',
            is_active=True).first()
        if service is None:
            return _err('no_provider', 409,
                        'الخدمة المختارة غير مفعّلة عندك.')
    now = datetime.utcnow()
    expires_at = _parse_dt(data.get('expires_at')) or item.expires_at
    if expires_at and expires_at <= now:
        return _err('expired', 400, 'صلاحية العرض منتهية.')
    if item.expires_at and expires_at and \
            expires_at > item.expires_at:
        expires_at = item.expires_at
    mine = OrderOffer.query.filter_by(
        kind='home_care', order_id=item.id,
        provider_user_id=current_user.id).order_by(
            OrderOffer.id.asc()).all()
    if any(o.status == 'accepted' for o in mine):
        return _err('invalid_transition', 409, 'عرضك مقبول بالفعل.')
    active = next((o for o in reversed(mine)
                   if o.status == 'pending'), None)
    # سبب تعديل إلزامي عند مخالفة التقديري/سعر عرضك السابق
    # (العرض العادي بلا سعر مريض؛ المضاد سببه مفروض أعلاه)
    if basis == 'provider_offer':
        reference = (active.price_egp if active is not None
                     else item.price_snapshot)
        if reference is not None and price != reference and \
                not price_change_reason:
            return _err(
                'price_changed', 400,
                'اكتب سبب تعديل السعر عن التقديري/السابق — '
                'السبب إلزامي عند الاختلاف.')
    counter_round = 0
    counter_of_id = None
    if basis == 'counter':
        counter_round = max(
            [o.counter_round or 0 for o in mine] + [0]) + 1
        if counter_round > COUNTER_MAX_ROUNDS:
            return _err(
                'price_changed', 409,
                f'خلصت جولات السعر المضاد ({COUNTER_MAX_ROUNDS}) '
                '— تقدر تقبل سعر المريض الحالي أو تعتذر عن '
                'الطلب، والطلب يفضل مفتوحًا.')
        counter_of_id = active.id if active is not None else (
            mine[-1].id if mine and mine[-1].offer_basis
            in ('counter', 'patient_price') else None)
    if basis in ('counter', 'patient_price'):
        # صف جديد دائمًا والسابق النشط superseded — نشط واحد
        # فقط لكل مقدم، والتاريخ محفوظ جولة بجولة.
        if active is not None:
            active.status = 'superseded'
            active.decided_at = now
            active.decision_reason = 'استُبدل بعرض أحدث'
            if basis == 'patient_price':
                counter_of_id = active.id
                counter_round = active.counter_round or 0
        offer = OrderOffer(
            kind='home_care', order_id=item.id,
            provider_user_id=current_user.id,
            version=max([o.version or 1 for o in mine] + [0]) + 1,
            offer_basis=basis, counter_of_offer_id=counter_of_id,
            counter_round=counter_round)
        db.session.add(offer)
    elif active is not None:
        offer = active
        offer.version = (offer.version or 1) + 1
        offer.offer_basis = basis
    else:
        # إعادة عرض بعد رفض/سحب/اعتذار: صف جديد والتاريخ باقٍ
        offer = OrderOffer(
            kind='home_care', order_id=item.id,
            provider_user_id=current_user.id,
            version=max([o.version or 1 for o in mine] + [0]) + 1,
            offer_basis=basis, counter_round=0)
        db.session.add(offer)
    offer.price_change_reason = price_change_reason
    offer.provider_service_id = service_id or item.provider_service_id
    offer.price_egp = price
    offer.duration_minutes = duration
    offer.proposed_datetime = proposed
    offer.note = (data.get('note') or '').strip()[:1000] or None
    offer.status = 'pending'
    offer.expires_at = expires_at
    offer.decided_at = None
    offer.decision_reason = None
    offer.rejection_reason_code = None
    offer.decision_by_role = None
    of.record_event(
        'home_care', item, of.flow_status_of('home_care', item),
        of.flow_status_of('home_care', item), current_user,
        reason={'counter': f'اقترح مقدم سعرًا مضادًا '
                           f'(جولة {counter_round})',
                'patient_price': 'قبل مقدم سعر المريض كما هو',
                }.get(basis, 'قدّم مقدم عرضًا بسعر وصلاحية'))
    db.session.commit()
    notify = of.notify_order(
        'home_care', item,
        'counter_offer' if basis == 'counter' else 'offer_submitted',
        [item.patient_id],
        'سعر مضاد جديد' if basis == 'counter'
        else 'عرض رعاية منزلية جديد',
        (f'وصلك سعر مضاد لطلب HOME_CARE-{item.id} بسعر '
         f'{price:g} جنيه (جولة {counter_round} من '
         f'{COUNTER_MAX_ROUNDS}) — اقبله أو ارفضه أو زوّد سعرك، '
         'ورفضه لا يقفل الطلب.'
         if basis == 'counter' else
         f'وصلك عرض لطلب HOME_CARE-{item.id} بسعر {price:g} جنيه '
         '— قارن العروض واقبل واحدًا فقط.'),
        dedupe_suffix=f'offer{offer.id}-'
        + now.strftime('%Y%m%d%H%M%S%f'))
    return jsonify({'offer': offer_dict(
        offer, viewer=current_user, item=item),
        'notification': notify}), 201

@order_flow_bp.route(
    '/orders/home_care/<int:order_id>/offers/<int:offer_id>/accept',
    methods=['POST'])
@token_required
def home_care_offer_accept(current_user, order_id, offer_id):
    """قبول ذري أول-يفوز: تحديث مشروط واحد على الطلب (nurse_id
    فارغ وحالة مفتوحة وصلاحية سارية) — الثاني يجد صفر صفوف."""
    from sqlalchemy import update as sa_update

    from src.models.home_care import OrderOffer
    from src.models.professional import (
        NursingRequestStatusHistory, NursingServiceRequest)
    from src.services.home_care import close_pending_offers, offer_dict
    item = _home_care_item_or_404(order_id)
    if item is None or item.patient_id != current_user.id:
        return _err('forbidden', 404,
                    'الطلب غير موجود أو ليس من طلباتك.')
    _maybe_expire('home_care', item, current_user)
    offer = db.session.get(OrderOffer, offer_id)
    if offer is None or offer.order_id != item.id or \
            offer.kind != 'home_care':
        return _err('forbidden', 404, 'العرض غير موجود.')
    now = datetime.utcnow()
    if offer.status != 'pending' or (
            offer.expires_at and offer.expires_at <= now):
        return _err('expired', 409,
                    'هذا العرض لم يعد متاحًا للقبول.')
    breakdown = {
        'items': [{'name': item.service_type,
                   'item_id': offer.provider_service_id,
                   'quantity': 1, 'unit_price_egp': offer.price_egp,
                   'line_total_egp': offer.price_egp,
                   'manual': False, 'price_source': 'accepted_offer'}],
        'subtotal_egp': offer.price_egp, 'service_fee_egp': None,
        'delivery_fee_egp': None, 'total_egp': offer.price_egp,
        'all_priced': True, 'currency': 'EGP',
    }
    scheduled_at = offer.proposed_datetime or item.scheduled_at
    result = db.session.execute(
        sa_update(NursingServiceRequest)
        .where(NursingServiceRequest.id == item.id,
               NursingServiceRequest.nurse_id.is_(None),
               NursingServiceRequest.flow_status.in_(
                   ('submitted', 'under_review', 'needs_action')),
               db.or_(NursingServiceRequest.expires_at.is_(None),
                      NursingServiceRequest.expires_at > now))
        .values(nurse_id=offer.provider_user_id,
                flow_status='accepted', status='ACCEPTED',
                accepted_offer_id=offer.id,
                total_egp=offer.price_egp, price_state='locked',
                price_breakdown_json=json.dumps(
                    breakdown, ensure_ascii=False),
                scheduled_at=scheduled_at,
                proposed_datetime=offer.proposed_datetime,
                appointment_state=('proposed'
                                   if offer.proposed_datetime
                                   else item.appointment_state or 'none'))
        .execution_options(synchronize_session=False))
    if result.rowcount != 1:
        db.session.rollback()
        return _err('invalid_transition', 409,
                    'قُبل عرض آخر أو أُغلق الطلب — لم يتغير شيء.')
    offer_result = db.session.execute(
        sa_update(OrderOffer)
        .where(OrderOffer.id == offer.id,
               OrderOffer.status == 'pending',
               db.or_(OrderOffer.expires_at.is_(None),
                      OrderOffer.expires_at > now))
        .values(status='accepted', decided_at=now)
        .execution_options(synchronize_session=False))
    if offer_result.rowcount != 1:
        db.session.rollback()
        return _err('expired', 409, 'انتهت صلاحية العرض.')
    db.session.expire_all()
    item = _home_care_item_or_404(order_id)
    offer = db.session.get(OrderOffer, offer_id)
    losers = [o.provider_user_id for o in OrderOffer.query.filter_by(
        kind='home_care', order_id=item.id, status='pending').all()]
    close_pending_offers(item, 'قُبل عرض آخر')
    from src.models.order_flow import OrderPriceHistory
    db.session.add(OrderPriceHistory(
        kind='home_care', order_id=item.id,
        old_total_egp=item.price_snapshot,
        new_total_egp=offer.price_egp,
        new_breakdown_json=item.price_breakdown_json,
        reason='قبل المريض عرض المقدم — سعر نهائي مقفل',
        price_state='locked', changed_by_user_id=offer.provider_user_id,
        approved_by_user_id=current_user.id, approved_at=now))
    db.session.add(NursingRequestStatusHistory(
        request_id=item.id, status='ACCEPTED',
        changed_by=current_user.id, note='قبول عرض ذري'))
    of.record_event('home_care', item, 'submitted', 'accepted',
                    current_user,
                    reason='قبل المريض عرضًا واحدًا — أُغلقت باقي '
                           'العروض والسعر نهائي')
    db.session.commit()
    notify = of.notify_order(
        'home_care', item, 'offer_accepted',
        [offer.provider_user_id, current_user.id],
        'قُبل عرض الرعاية المنزلية',
        f'قُبل عرض طلب HOME_CARE-{item.id} بسعر نهائي '
        f'{offer.price_egp:g} جنيه — العنوان والتواصل ظاهران '
        'للمقدم المقبول فقط.',
        dedupe_suffix=f'offer{offer.id}')
    if losers:
        of.notify_order(
            'home_care', item, 'offer_closed', losers,
            'أُغلق عرضك',
            f'قُبل عرض آخر لطلب HOME_CARE-{item.id} وأُغلق عرضك.',
            dedupe_suffix=f'offer{offer.id}')
    return jsonify({
        'order': of.serialize_order('home_care', item,
                                    viewer=current_user, detail=True),
        'offer': offer_dict(offer, item=item), 'notification': notify})


@order_flow_bp.route(
    '/orders/home_care/<int:order_id>/offers/<int:offer_id>/reject',
    methods=['POST'])
@token_required
def home_care_offer_reject(current_user, order_id, offer_id):
    from src.models.home_care import OrderOffer
    from src.services.home_care import offer_dict
    item = _home_care_item_or_404(order_id)
    if item is None or item.patient_id != current_user.id:
        return _err('forbidden', 404,
                    'الطلب غير موجود أو ليس من طلباتك.')
    offer = db.session.get(OrderOffer, offer_id)
    if offer is None or offer.order_id != item.id or \
            offer.status != 'pending':
        return _err('invalid_transition', 409,
                    'العرض غير متاح للرفض.')
    reason = ((request.get_json(silent=True) or {}).get('reason')
              or '').strip()[:500] or None
    # رفض المريض عرضًا/مضادًا يرفض العرض فقط — الطلب يبقى
    # مفتوحًا والمقدم يقدر يقترح جولة تالية حتى الحد.
    offer.status = 'rejected'
    offer.decided_at = datetime.utcnow()
    offer.decision_reason = reason
    offer.decision_by_role = 'patient'
    of.record_event('home_care', item,
                    of.flow_status_of('home_care', item),
                    of.flow_status_of('home_care', item),
                    current_user,
                    reason='رفض المريض عرضًا — الطلب يبقى مفتوحًا')
    db.session.commit()
    notify = of.notify_order(
        'home_care', item, 'offer_rejected', [offer.provider_user_id],
        'رُفض عرضك',
        f'رُفض عرضك لطلب HOME_CARE-{item.id}'
        + (f' — {reason}' if reason else '.')
        + ' الطلب لسه مفتوح.',
        dedupe_suffix=f'offer{offer.id}')
    return jsonify({'offer': offer_dict(
        offer, viewer=current_user, item=item),
        'order': of.serialize_order('home_care', item,
                                    viewer=current_user,
                                    detail=True),
        'notification': notify})


@order_flow_bp.route(
    '/orders/home_care/<int:order_id>/offers/<int:offer_id>/withdraw',
    methods=['POST'])
@token_required
def home_care_offer_withdraw(current_user, order_id, offer_id):
    from src.models.home_care import OrderOffer
    from src.services.home_care import offer_dict
    item = _home_care_item_or_404(order_id)
    offer = db.session.get(OrderOffer, offer_id)
    if item is None or offer is None or offer.order_id != item.id or \
            offer.provider_user_id != current_user.id:
        return _err('forbidden', 404, 'العرض غير موجود.')
    if offer.status != 'pending':
        return _err('invalid_transition', 409,
                    'العرض غير متاح للسحب.')
    offer.status = 'withdrawn'
    offer.decided_at = datetime.utcnow()
    offer.decision_by_role = 'provider'
    db.session.commit()
    notify = of.notify_order(
        'home_care', item, 'offer_withdrawn', [item.patient_id],
        'سُحب عرض',
        f'سحب مقدم عرضه لطلب HOME_CARE-{item.id}.',
        dedupe_suffix=f'offer{offer.id}')
    return jsonify({'offer': offer_dict(offer, item=item),
                    'notification': notify})


@order_flow_bp.route('/orders/home_care/<int:order_id>/decline',
                     methods=['POST'])
@token_required
def home_care_decline(current_user, order_id):
    """بند 2: «مش هقدر أخدم الطلب ده» — عرض المقدم وحده
    rejected بسبب من قائمة إلزامية ووقت ومقدم، والطلب يبقى
    submitted/under_review لباقي المقدمين: لا إغلاق ولا إلغاء
    ولا دفعة توزيع جديدة بسبب اعتذار واحد. مباشر ومفتوح."""
    from src.services.home_care import (
        PROVIDER_DECLINE_REASONS, covers_order, decline_offer,
        dispatch_recipients_of, eligible_nurse, offer_dict,
        provider_rejections_of)
    item = _home_care_item_or_404(order_id)
    if item is None or item.patient_id == current_user.id or \
            of.current_role(current_user) != 'nurse' or \
            item.dispatch_mode not in ('direct', 'open') or \
            item.nurse_id is not None or \
            of.flow_status_of('home_care', item) not in (
                'submitted', 'under_review', 'needs_action'):
        return _err('forbidden', 404,
                    'الطلب غير متاح للاعتذار عنه.')
    if item.dispatch_mode == 'direct' and \
            item.requested_nurse_id != current_user.id:
        return _err('forbidden', 404, 'هذا الطلب موجّه لمقدم آخر.')
    if item.dispatch_mode == 'open' and \
            current_user.id not in dispatch_recipients_of(item) \
            and not (eligible_nurse(
                current_user.id, item.service_category)
                and covers_order(current_user.id, item)):
        return _err('forbidden', 403,
                    'محافظة/مدينة الطلب خارج تغطيتك الهندسية '
                    'المعلنة.')
    data = request.get_json(silent=True) or {}
    reason_code = data.get('reason_code')
    # توافق: سبب نصي مطابق لعنوان قائمة يُقبل ككوده
    if reason_code not in PROVIDER_DECLINE_REASONS:
        legacy = (data.get('reason') or '').strip()
        reason_code = next(
            (code for code, label in
             PROVIDER_DECLINE_REASONS.items() if legacy == label),
            reason_code)
    flow_before = of.flow_status_of('home_care', item)
    batch_before = (item.dispatch_batch, item.dispatch_next_at,
                    item.dispatch_recipients_json)
    offer, error = decline_offer(
        item, current_user.id, reason_code,
        note=data.get('note') or data.get('reason_note'))
    if error:
        db.session.rollback()
        return _err('needs_info', 400, error)
    of.record_event(
        'home_care', item, flow_before, flow_before, current_user,
        reason='مقدم خدمة اعتذر عن الطلب — عرضه وحده مرفوض '
               'والطلب يبقى مفتوحًا')
    db.session.commit()
    # تأكيد بنيوي: لا حالة ولا دفعة تغيرت بسبب الاعتذار
    assert of.flow_status_of('home_care', item) == flow_before
    assert (item.dispatch_batch, item.dispatch_next_at,
            item.dispatch_recipients_json) == batch_before
    rejections = provider_rejections_of(item)
    notify = of.notify_order(
        'home_care', item, 'offer_rejected', [item.patient_id],
        'مقدم خدمة اعتذر عن الطلب',
        f'{rejections["message_ar"]} لطلب '
        f'HOME_CARE-{item.id}'
        + (f' — السبب: {rejections["reason_ar"]}'
           if rejections.get('reason_ar') else '')
        + ' — طلبك لسه مفتوح لباقي مقدمي '
        'الخدمة. ابعت لحد تاني أو زوّد السعر من صفحة الطلب.',
        dedupe_suffix=f'decline{offer.id}-'
        + offer.decided_at.strftime('%Y%m%d%H%M%S%f'))
    return jsonify({
        'offer': offer_dict(offer, viewer=current_user, item=item),
        'order': of.serialize_order('home_care', item,
                                    viewer=current_user,
                                    detail=True),
        'provider_rejections': rejections,
        'notification': notify,
        'message': 'اتسجل اعتذارك عن الطلب ده بس — الطلب '
                   'يفضل مفتوحًا لباقي مقدمي الخدمة.'})


# ── home_care مرحلة 2: رفع سعر/إلغاء/تعديل/وصول/تقرير ─────────
def _home_care_owner_item(current_user, order_id):
    item = _home_care_item_or_404(order_id)
    if item is None or item.patient_id != current_user.id:
        return None
    _maybe_expire('home_care', item, current_user)
    return item


@order_flow_bp.route('/orders/home_care/<int:order_id>/price-range',
                     methods=['GET'])
@token_required
def home_care_price_range(current_user, order_id):
    item = _home_care_owner_item(current_user, order_id)
    if item is None:
        return _err('forbidden', 404, 'الطلب غير موجود أو ليس من طلباتك.')
    from src.services.home_care import area_price_range, price_raise_bounds
    from src.services.home_care import patient_price_payload
    return jsonify({'range': area_price_range(item),
                    'bounds': price_raise_bounds(item),
                    'patient_price_egp': item.patient_price_egp,
                    'patient_price': patient_price_payload(item),
                    'raise_count': item.price_raise_count or 0})


@order_flow_bp.route('/orders/home_care/<int:order_id>/price-raise',
                     methods=['POST'])
@token_required
def home_care_price_raise(current_user, order_id):
    """رفع سعر المريض لجذب مقدمين: حدود خادمية وعدد وفاصل، وتنبيه
    «السعر اتغير» للمؤهلين في المنطقة — لا رفع بعد قبول عرض."""
    from src.services.home_care import (
        PRICE_RAISE_MAX_COUNT, PRICE_RAISE_MIN_GAP_MINUTES,
        area_price_range, dispatch_recipients_of, price_raise_bounds)
    item = _home_care_owner_item(current_user, order_id)
    if item is None:
        return _err('forbidden', 404, 'الطلب غير موجود أو ليس من طلباتك.')
    if item.nurse_id or of.flow_status_of(
            'home_care', item) not in (
                'submitted', 'under_review', 'needs_action'):
        return _err('invalid_transition', 409,
                    'مش متاح ترفع السعر بعد قبول عرض.')
    if (item.price_raise_count or 0) >= PRICE_RAISE_MAX_COUNT:
        return _err('price_changed', 409,
                    f'وصلت لحد رفع السعر ({PRICE_RAISE_MAX_COUNT} مرات).')
    now = datetime.utcnow()
    if item.last_price_raise_at and item.last_price_raise_at > \
            now - timedelta(minutes=PRICE_RAISE_MIN_GAP_MINUTES):
        return _err('price_changed', 409,
                    f'استنى {PRICE_RAISE_MIN_GAP_MINUTES} دقائق '
                    'بين كل رفع والتاني.')
    data = request.get_json(silent=True) or {}
    try:
        price = round(float(data.get('price_egp')), 2)
    except (TypeError, ValueError):
        return _err('price_changed', 400, 'اكتب السعر الجديد بالجنيه.')
    bounds = price_raise_bounds(item)
    if price < bounds['min_egp'] or price > bounds['max_egp']:
        return _err(
            'price_changed', 400,
            f"السعر لازم يكون بين {bounds['min_egp']:g} و"
            f"{bounds['max_egp']:g} جنيه.")
    from src.services.home_care import patient_price_of, \
        set_patient_price
    old = patient_price_of(item) or item.price_snapshot
    set_patient_price(item, price, now=now)
    item.price_raise_count = (item.price_raise_count or 0) + 1
    item.last_price_raise_at = now
    from src.models.order_flow import OrderPriceHistory
    db.session.add(OrderPriceHistory(
        kind='home_care', order_id=item.id, old_total_egp=old,
        new_total_egp=price, reason='رفع المريض السعر لجذب مقدمين',
        price_state='estimated',
        changed_by_user_id=current_user.id,
        approved_by_user_id=current_user.id, approved_at=now))
    of.record_event('home_care', item,
                    of.flow_status_of('home_care', item),
                    of.flow_status_of('home_care', item), current_user,
                    reason=f'رفع المريض السعر إلى {price:g} جنيه')
    db.session.commit()
    recipients = dispatch_recipients_of(item)
    if item.dispatch_mode == 'direct' and item.requested_nurse_id:
        recipients = [item.requested_nurse_id]
    notify = of.notify_order(
        'home_care', item, 'price_raised', recipients,
        'السعر اتغير',
        f'السعر اتغير لطلب HOME_CARE-{item.id} في منطقة '
        f'{item.area_label}: بقى {price:g} جنيه — قدّم عرضك.',
        dedupe_suffix=f'raise{item.price_raise_count}')
    return jsonify({
        'order': of.serialize_order('home_care', item,
                                    viewer=current_user, detail=True),
        'range': area_price_range(item), 'notification': notify,
        'message': 'السعر الجديد وصل لمقدمي الخدمة في منطقتك.'
        if notify['notified'] else
        'اتحفظ السعر الجديد، بس محتاج متابعة يدوية عشان يوصل '
        'لمقدمي الخدمة.'})


@order_flow_bp.route('/orders/home_care/<int:order_id>/patient-price',
                     methods=['POST'])
@token_required
def home_care_patient_price(current_user, order_id):
    """بند 3: المريض يحدد/يعدّل/يرفع سعره قبل قبول عرض فقط —
    حدود خادمية بلا صفر/سالب، EGP، ملاحظة ووقت. سعر تقديري
    قابل للتفاوض: المقدم يقبله كما هو أو يقترح مضادًا،
    والنهائي بعرض مقبول فقط. لا تغيير بعد قبول أبدًا."""
    from src.models.home_care import OrderOffer
    from src.services.home_care import (
        dispatch_recipients_of, patient_price_of,
        patient_price_payload, set_patient_price,
        validate_patient_price)
    item = _home_care_owner_item(current_user, order_id)
    if item is None:
        return _err('forbidden', 404,
                    'الطلب غير موجود أو ليس من طلباتك.')
    if item.nurse_id or item.accepted_offer_id or \
            of.flow_status_of('home_care', item) not in (
                'submitted', 'under_review', 'needs_action'):
        return _err('invalid_transition', 409,
                    'مش متاح تغيّر السعر بعد قبول عرض — '
                    'السعر النهائي مقفل بالعرض المقبول.')
    data = request.get_json(silent=True) or {}
    if data.get('patient_price_currency') not in (None, '', 'EGP'):
        return _err('price_changed', 400,
                    'عملة سعر المريض جنيه مصري (EGP) فقط.')
    amount, error = validate_patient_price(
        item, data.get('patient_price_amount',
                       data.get('price_egp')))
    if error:
        return _err('price_changed', 400, error)
    old = patient_price_of(item)
    now = datetime.utcnow()
    set_patient_price(
        item, amount,
        note=(data.get('patient_price_note')
              if 'patient_price_note' in data else None),
        now=now)
    from src.models.order_flow import OrderPriceHistory
    db.session.add(OrderPriceHistory(
        kind='home_care', order_id=item.id, old_total_egp=old,
        new_total_egp=amount,
        reason='حدّد المريض سعره التقديري القابل للتفاوض',
        price_state='estimated',
        changed_by_user_id=current_user.id,
        approved_by_user_id=current_user.id, approved_at=now))
    of.record_event('home_care', item,
                    of.flow_status_of('home_care', item),
                    of.flow_status_of('home_care', item),
                    current_user,
                    reason=f'سعر حدده المريض: {amount:g} جنيه '
                           '(تقديري قابل للتفاوض)')
    db.session.commit()
    recipients = dispatch_recipients_of(item)
    if item.dispatch_mode == 'direct' and item.requested_nurse_id:
        recipients = [item.requested_nurse_id]
    # أصحاب عروض/مضاد نشط يُخطرون بالسعر الجديد دائمًا
    recipients = list({*recipients, *[
        o.provider_user_id for o in OrderOffer.query.filter_by(
            kind='home_care', order_id=item.id,
            status='pending').all() if o.provider_user_id]})
    notify = of.notify_order(
        'home_care', item, 'patient_price_set', recipients,
        'المريض حدّد سعرًا',
        f'سعر حدده المريض لطلب HOME_CARE-{item.id}: '
        f'{amount:g} جنيه — اقبله كما هو أو اقترح سعر تاني '
        'بسبب.',
        dedupe_suffix=now.strftime('%Y%m%d%H%M%S%f'))
    return jsonify({
        'order': of.serialize_order('home_care', item,
                                    viewer=current_user,
                                    detail=True),
        'patient_price': patient_price_payload(item),
        'notification': notify,
        'message': 'اتحفظ سعرك التقديري — النهائي بعرض تقبله.'})


@order_flow_bp.route('/orders/home_care/<int:order_id>/redispatch',
                     methods=['POST'])
@token_required
def home_care_redispatch(current_user, order_id):
    """بند 2 زر «ابعت لحد تاني»: إرسال لمغطّين جدد لم يصلهم
    الطلب (أو إعادة تنبيه المغطّين غير المعتذرين)، وتحويل
    المباشر المعتذر عنه لمفتوح. بلا مغطٍّ متاح: رفض صريح
    والطلب يبقى مفتوحًا كما هو — لا إغلاق ولا ادعاء إرسال."""
    from src.services.home_care import (
        DISPATCH_BATCH_SIZE, declined_provider_ids,
        dispatch_recipients_of, patient_coords_of,
        sorted_covering_nurses)
    item = _home_care_owner_item(current_user, order_id)
    if item is None:
        return _err('forbidden', 404,
                    'الطلب غير موجود أو ليس من طلباتك.')
    if item.nurse_id or of.flow_status_of(
            'home_care', item) not in (
                'submitted', 'under_review', 'needs_action'):
        return _err('invalid_transition', 409,
                    'الطلب لم يعد مفتوحًا للإرسال لمقدمين آخرين.')
    declined = declined_provider_ids(item)
    covering = [n.user_id for n in sorted_covering_nurses(
        item.area_label, item.service_category,
        exclude_user_id=current_user.id,
        governorate=getattr(item, 'governorate', None),
        city=getattr(item, 'city', None),
        patient_coords=patient_coords_of(item))
        if n.user_id not in declined]
    if not covering:
        return _err(
            'no_provider', 409,
            'مفيش مقدم خدمة معتمد تاني يغطي منطقتك دلوقتي — '
            'طلبك لسه مفتوح، جرّب تزوّد السعر أو استنى مقدم '
            'جديد.')
    already = dispatch_recipients_of(item)
    fresh = [uid for uid in covering if uid not in already]
    now = datetime.utcnow()
    if item.dispatch_mode == 'direct':
        # الموجّه له اعتذر/لم يقبل: يتحول لمفتوح لمغطّي المنطقة
        item.dispatch_mode = 'open'
        item.requested_nurse_id = None
        recipients = covering[:DISPATCH_BATCH_SIZE]
        item.dispatch_recipients_json = json.dumps(recipients)
        item.dispatch_batch = 1
        item.dispatch_status = (
            'batch_1' if len(covering) > len(recipients)
            else 'all_covering')
        item.dispatch_next_at = (
            now + timedelta(minutes=20)
            if item.dispatch_status == 'batch_1' else None)
    elif fresh:
        recipients = fresh[:DISPATCH_BATCH_SIZE]
        item.dispatch_recipients_json = json.dumps(
            already + recipients)
        item.dispatch_batch = (item.dispatch_batch or 0) + 1
        item.dispatch_status = f'batch_{item.dispatch_batch}'
        item.dispatch_next_at = (
            now + timedelta(minutes=20)
            if len(fresh) > len(recipients) else None)
    else:
        recipients = covering[:DISPATCH_BATCH_SIZE]
    of.record_event('home_care', item,
                    of.flow_status_of('home_care', item),
                    of.flow_status_of('home_care', item),
                    current_user,
                    reason='أرسل المريض الطلب لمقدمين آخرين')
    db.session.commit()
    notify = of.notify_order(
        'home_care', item, 'submitted', recipients,
        'طلب رعاية منزلية',
        f'طلب رعاية منزلية مفتوح رقم HOME_CARE-{item.id} '
        f'في منطقة {item.area_label} — قدّم عرضك بسعر ومدة '
        'وصلاحية، أو اعتذر من صفحة الطلب.',
        dedupe_suffix='redispatch-'
        + now.strftime('%Y%m%d%H%M%S%f'))
    return jsonify({
        'order': of.serialize_order('home_care', item,
                                    viewer=current_user,
                                    detail=True),
        'recipients_count': len(recipients),
        'notification': notify,
        'message': ('اتبعت طلبك لمقدمين تانيين في منطقتك.'
                    if notify['notified'] else
                    'اتسجل الإرسال لمقدمين تانيين، بس الإشعار '
                    'محتاج متابعة — الطلب ظاهر لهم في لوحتهم.')})


@order_flow_bp.route(
    '/orders/home_care/<int:order_id>/cancellation-quote',
    methods=['GET'])
@token_required
def home_care_cancellation_quote(current_user, order_id):
    item = _home_care_item_or_404(order_id)
    if item is None or not of.can_access_order(
            current_user, 'home_care', item):
        return _err('forbidden', 404, 'الطلب غير موجود أو لا صلاحية لك عليه.')
    from src.services.home_care import cancellation_quote
    return jsonify({'cancellation': cancellation_quote(item)})


def _home_care_provider_cancel(current_user, item, reason):
    """إلغاء مقدم بعد قبول: إشعار فوري وإعادة نشر الطلب بعروض
    جديدة، وتسجيل الحدث — لا إغلاق على المريض ولا سعر مدعى."""
    from src.models.home_care import OrderOffer
    from src.services.home_care import (
        sorted_covering_nurses, start_dispatch)
    now = datetime.utcnow()
    if item.accepted_offer_id:
        offer = db.session.get(OrderOffer, item.accepted_offer_id)
        if offer:
            offer.status = 'closed'
            offer.decided_at = now
            offer.decision_reason = 'ألغى المقدم بعد القبول'
    item.nurse_id = None
    item.accepted_offer_id = None
    item.total_egp = None
    item.price_state = 'estimated'
    item.appointment_state = 'none'
    item.cancelled_by_role = 'provider'
    item.expires_at = now + timedelta(hours=48)
    item.flow_status = 'submitted'
    item.status = 'PENDING'
    from src.services.home_care import patient_coords_of
    covering = [n.user_id for n in sorted_covering_nurses(
        item.area_label, item.service_category,
        exclude_user_id=item.patient_id,
        governorate=getattr(item, 'governorate', None),
        city=getattr(item, 'city', None),
        patient_coords=patient_coords_of(item))]
    covering = [uid for uid in covering if uid != current_user.id]
    recipients = start_dispatch(item, covering, now) \
        if item.dispatch_mode == 'open' else []
    if item.dispatch_mode == 'direct':
        item.dispatch_mode = 'open'
        recipients = start_dispatch(item, covering, now)
    of.record_event('home_care', item, 'accepted', 'submitted',
                    current_user,
                    reason=f'ألغى المقدم بعد القبول وأُعيد نشر '
                           f'الطلب — {reason or ""}')
    db.session.commit()
    notify = of.notify_order(
        'home_care', item, 'provider_cancelled',
        [item.patient_id] + recipients,
        'المقدم ألغى — أعدنا نشر طلبك',
        f'المقدم ألغى طلب HOME_CARE-{item.id} بعد قبوله، '
        'وأعدنا نشره لمقدمين في منطقتك.',
        dedupe_suffix=now.strftime('%Y%m%d%H%M%S%f'))
    return jsonify({
        'order': of.serialize_order('home_care', item,
                                    viewer=current_user, detail=True),
        'notification': notify,
        'message': 'أُلغي اتفاق المقدم وأُعيد نشر الطلب.'})


@order_flow_bp.route('/orders/home_care/<int:order_id>/edit',
                     methods=['POST'])
@token_required
def home_care_edit(current_user, order_id):
    """تعديل مريض قبل القبول: وقت/منطقة/عنوان/وصف. تغيير منطقة
    يغلق عروض غير المغطّين ويعيد التوزيع، ويُخطر أصحاب العروض."""
    from src.models.home_care import OrderOffer
    from src.services.home_care import (
        match_coverage, patient_coords_of, sorted_covering_nurses,
        start_dispatch)
    item = _home_care_owner_item(current_user, order_id)
    if item is None:
        return _err('forbidden', 404, 'الطلب غير موجود أو ليس من طلباتك.')
    if item.nurse_id or of.flow_status_of(
            'home_care', item) not in (
                'submitted', 'under_review', 'needs_action'):
        return _err('invalid_transition', 409,
                    'مش متاح تعدّل الطلب بعد القبول. ابعت طلب '
                    'تغيير لمقدم الخدمة.')
    data = request.get_json(silent=True) or {}
    changed = []
    if data.get('scheduled_at') is not None:
        when = _parse_dt(data.get('scheduled_at'))
        if data.get('scheduled_at') and when is None:
            return _err('appointment_unconfirmed', 400, 'موعد غير صالح.')
        item.scheduled_at = when
        item.proposed_datetime = when
        item.appointment_state = 'proposed' if when else 'none'
        changed.append('الوقت')
    if (data.get('description') or '').strip():
        item.description = data['description'].strip()[:2000]
        changed.append('الوصف')
    address = (data.get('address') or '').strip()
    if address:
        item.address = address[:1000]
        try:
            snap = json.loads(item.address_snapshot_json or '{}')
        except Exception:
            snap = {}
        snap['address'] = address
        item.address_snapshot_json = json.dumps(
            snap, ensure_ascii=False)
        changed.append('العنوان')
    area = (data.get('area_label') or '').strip()
    recipients = []
    # تغيير محافظة/مدينة (أو منطقة تستنتج منهما) من القائمة
    # المغلقة: يتحقق من مغطٍّ قبل أي تعديل، ويغلق عروض من خرج
    # عن تغطيتهم، ويعيد التوزيع — بلا طلب في الفراغ.
    if data.get('governorate') or data.get('city') or (
            area and area != item.area_label):
        loc_data = dict(data)
        loc_data.setdefault('governorate',
                            getattr(item, 'governorate', None))
        gov, cty, coords, loc_err = _home_care_location(loc_data)
        if loc_err:
            db.session.rollback()
            return loc_err
        if (gov, cty) != (getattr(item, 'governorate', None),
                          getattr(item, 'city', None)):
            covering = []
            if item.dispatch_mode == 'open':
                covering = [n.user_id for n in sorted_covering_nurses(
                    category=item.service_category,
                    exclude_user_id=current_user.id,
                    governorate=gov, city=cty,
                    patient_coords=coords or patient_coords_of(item))]
                if not covering:
                    db.session.rollback()
                    return _err(
                        'no_provider', 409,
                        'مفيش مقدم خدمة بتغطية مكتملة في '
                        'المحافظة/المدينة الجديدة دلوقتي — طلبك '
                        'زي ما هو في مكانه الحالي.')
            item.governorate, item.city = gov, cty
            item.area_label = (area or f'{cty}، {gov}')[:200]
            try:
                snap = json.loads(item.address_snapshot_json or '{}')
            except Exception:
                snap = {}
            snap.update({'governorate': gov, 'city': cty})
            if coords:
                snap.update({'latitude': coords[0],
                             'longitude': coords[1],
                             'consent': True})
            item.address_snapshot_json = json.dumps(
                snap, ensure_ascii=False)
            changed.append('المحافظة/المدينة')
            for offer in OrderOffer.query.filter_by(
                    kind='home_care', order_id=item.id,
                    status='pending').all():
                if not match_coverage(
                        offer.provider_user_id, gov, cty,
                        coords or patient_coords_of(item))['matched']:
                    offer.status = 'closed'
                    offer.decided_at = datetime.utcnow()
                    offer.decision_reason = \
                        'خرج العنوان الجديد عن نطاق تغطيتك'
            if covering:
                recipients = start_dispatch(item, covering)
        elif area and area != item.area_label:
            item.area_label = area[:200]
            changed.append('المنطقة')
    if not changed:
        return _err('needs_info', 400, 'مفيش تعديل اتبعت.')
    of.record_event('home_care', item,
                    of.flow_status_of('home_care', item),
                    of.flow_status_of('home_care', item), current_user,
                    reason='عدّل المريض الطلب قبل القبول: '
                    + '، '.join(changed))
    offer_holders = [o.provider_user_id for o in OrderOffer.query
                     .filter_by(kind='home_care', order_id=item.id,
                                status='pending').all()]
    db.session.commit()
    notify = of.notify_order(
        'home_care', item, 'order_edited',
        list({*recipients, *offer_holders}),
        'اتعدّل طلب رعاية منزلية',
        f'المريض عدّل طلب HOME_CARE-{item.id} '
        f'({"، ".join(changed)}) — راجع التفاصيل قبل عرضك.',
        dedupe_suffix=datetime.utcnow().strftime('%Y%m%d%H%M%S%f'))
    return jsonify({
        'order': of.serialize_order('home_care', item,
                                    viewer=current_user, detail=True),
        'notification': notify})


@order_flow_bp.route('/orders/home_care/<int:order_id>/change-request',
                     methods=['POST'])
@token_required
def home_care_change_request(current_user, order_id):
    """طلب تغيير بعد القبول: لا تعديل مباشر، موافقة مقدم صريحة."""
    item = _home_care_owner_item(current_user, order_id)
    if item is None:
        return _err('forbidden', 404, 'الطلب غير موجود أو ليس من طلباتك.')
    if not item.nurse_id or of.flow_status_of(
            'home_care', item) not in ('accepted', 'scheduled'):
        return _err('invalid_transition', 409,
                    'طلب التغيير بعد قبول عرض وقبل بدء الخدمة فقط.')
    data = request.get_json(silent=True) or {}
    when = _parse_dt(data.get('scheduled_at'))
    if data.get('scheduled_at') and when is None:
        return _err('appointment_unconfirmed', 400, 'موعد غير صالح.')
    address = (data.get('address') or '').strip()[:1000] or None
    note = (data.get('note') or '').strip()[:1000] or None
    if not when and not address and not note:
        return _err('needs_info', 400, 'اكتب التغيير المطلوب.')
    item.change_request_json = json.dumps({
        'status': 'pending',
        'scheduled_at': when.isoformat() + 'Z' if when else None,
        'address': address, 'note': note,
        'requested_at': datetime.utcnow().isoformat() + 'Z',
    }, ensure_ascii=False)
    of.record_event('home_care', item,
                    of.flow_status_of('home_care', item),
                    of.flow_status_of('home_care', item), current_user,
                    reason='طلب المريض تغييرًا بعد القبول')
    db.session.commit()
    notify = of.notify_order(
        'home_care', item, 'change_request', [item.nurse_id],
        'طلب تغيير من المريض',
        f'المريض طلب تغييرًا على طلب HOME_CARE-{item.id} — '
        'وافق أو ارفض من صفحة الطلب، الاتفاق الأصلي قائم لحد قرارك.',
        dedupe_suffix=datetime.utcnow().strftime('%Y%m%d%H%M%S%f'))
    return jsonify({
        'order': of.serialize_order('home_care', item,
                                    viewer=current_user, detail=True),
        'notification': notify})


@order_flow_bp.route(
    '/orders/home_care/<int:order_id>/change-request/decide',
    methods=['POST'])
@token_required
def home_care_change_decide(current_user, order_id):
    from src.services.home_care import change_request_of
    item = _home_care_item_or_404(order_id)
    if item is None or item.nurse_id != current_user.id:
        return _err('forbidden', 404, 'الطلب غير موجود أو ليس من طلباتك.')
    change = change_request_of(item)
    if not change or change.get('status') != 'pending':
        return _err('invalid_transition', 409, 'لا طلب تغيير معلق.')
    data = request.get_json(silent=True) or {}
    approve = data.get('approve') is True
    if approve:
        when = _parse_dt(change.get('scheduled_at'))
        if when:
            from src.models.provider_foundation import (
                booking_block_reason)
            block = booking_block_reason(current_user.id, 'nurse', when)
            if block:
                return _err('appointment_unconfirmed', 409, block)
            item.scheduled_at = when
            item.proposed_datetime = when
            item.appointment_state = 'confirmed'
            if of.flow_status_of('home_care', item) == 'accepted':
                item.flow_status = 'scheduled'
                item.status = 'SCHEDULED'
        if change.get('address'):
            item.address = change['address']
            try:
                snap = json.loads(item.address_snapshot_json or '{}')
            except Exception:
                snap = {}
            snap['address'] = change['address']
            item.address_snapshot_json = json.dumps(
                snap, ensure_ascii=False)
    change['status'] = 'approved' if approve else 'rejected'
    change['decided_at'] = datetime.utcnow().isoformat() + 'Z'
    change['decision_reason'] = (
        data.get('reason') or '').strip()[:500] or None
    item.change_request_json = json.dumps(change, ensure_ascii=False)
    of.record_event('home_care', item,
                    of.flow_status_of('home_care', item),
                    of.flow_status_of('home_care', item), current_user,
                    reason=('وافق المقدم على طلب التغيير' if approve
                            else 'رفض المقدم طلب التغيير — الاتفاق '
                                 'الأصلي قائم'))
    db.session.commit()
    notify = of.notify_order(
        'home_care', item, 'change_decided', [item.patient_id],
        'قرار طلب التغيير',
        f'المقدم {"وافق على" if approve else "رفض"} تغيير طلب '
        f'HOME_CARE-{item.id}.',
        dedupe_suffix=datetime.utcnow().strftime('%Y%m%d%H%M%S%f'))
    return jsonify({
        'order': of.serialize_order('home_care', item,
                                    viewer=current_user, detail=True),
        'notification': notify})


@order_flow_bp.route('/orders/home_care/<int:order_id>/arrive',
                     methods=['POST'])
@token_required
def home_care_arrive(current_user, order_id):
    """وصول موثق بزر «وصلت» ووقت — شرط بدء الخدمة."""
    item = _home_care_item_or_404(order_id)
    if item is None or item.nurse_id != current_user.id:
        return _err('forbidden', 404, 'الطلب غير موجود أو ليس من طلباتك.')
    if of.flow_status_of('home_care', item) not in (
            'accepted', 'scheduled'):
        return _err('invalid_transition', 409,
                    'الوصول بعد قبول عرض وتثبيت الاتفاق فقط.')
    now = datetime.utcnow()
    item.arrived_at = now
    error = of.transition('home_care', item, 'in_progress',
                          current_user, reason='سجّل المقدم وصوله')
    if error:
        db.session.rollback()
        return jsonify(error), 409
    from src.models.professional import NursingRequestStatusHistory
    db.session.add(NursingRequestStatusHistory(
        request_id=item.id, status=item.status,
        changed_by=current_user.id, note='وصول موثق'))
    db.session.commit()
    notify = of.notify_order(
        'home_care', item, 'arrived', [item.patient_id],
        'المقدم وصل',
        f'مقدم الخدمة وصل لطلب HOME_CARE-{item.id} وبدأ الخدمة.',
        dedupe_suffix='v1')
    return jsonify({
        'order': of.serialize_order('home_care', item,
                                    viewer=current_user, detail=True),
        'notification': notify,
        'message': 'اتسجل وصولك وبدأت الخدمة.'})


@order_flow_bp.route('/orders/home_care/<int:order_id>/visit-report',
                     methods=['POST'])
@token_required
def home_care_visit_report(current_user, order_id):
    """تقرير زيارة موثق شرط إغلاق: ما تم/ملاحظات/علامات/متابعة.
    بعده ready بانتظار تأكيد المريض، لا إغلاق آلي بالوقت."""
    item = _home_care_item_or_404(order_id)
    if item is None or item.nurse_id != current_user.id:
        return _err('forbidden', 404, 'الطلب غير موجود أو ليس من طلباتك.')
    if of.flow_status_of('home_care', item) != 'in_progress' or \
            not item.arrived_at:
        return _err('invalid_transition', 409,
                    'تقرير الزيارة بعد وصول موثق وبدء الخدمة فقط.')
    data = request.get_json(silent=True) or {}
    done = (data.get('done') or '').strip()[:2000]
    if not done:
        return _err('needs_info', 400,
                    'اكتب ما تم تنفيذه في الزيارة.')
    report = {
        'done': done,
        'notes': (data.get('notes') or '').strip()[:2000] or None,
        'vitals': (data.get('vitals') or '').strip()[:1000] or None,
        'followup': (data.get('followup') or '').strip()[:1000]
        or None,
        'reported_by_user_id': current_user.id,
        'reported_at': datetime.utcnow().isoformat() + 'Z',
    }
    item.visit_report_json = json.dumps(report, ensure_ascii=False)
    item.visit_notes = done
    error = of.transition('home_care', item, 'ready', current_user,
                          reason='انتهت الخدمة وكُتب تقرير الزيارة')
    if error:
        db.session.rollback()
        return jsonify(error), 409
    from src.models.professional import NursingRequestStatusHistory
    db.session.add(NursingRequestStatusHistory(
        request_id=item.id, status=item.status,
        changed_by=current_user.id, note='تقرير زيارة'))
    db.session.commit()
    notify = of.notify_order(
        'home_care', item, 'visit_report', [item.patient_id],
        'تقرير الزيارة جاهز',
        f'تقرير زيارة طلب HOME_CARE-{item.id} جاهز — راجعه وأكّد '
        'الاكتمال لإغلاق الطلب.',
        dedupe_suffix='v1')
    return jsonify({
        'order': of.serialize_order('home_care', item,
                                    viewer=current_user, detail=True),
        'notification': notify,
        'message': 'الخدمة اتسجلت كمنتهية وتقرير الزيارة جاهز.'})


@order_flow_bp.route(
    '/orders/home_care/<int:order_id>/confirm-completion',
    methods=['POST'])
@token_required
def home_care_confirm_completion(current_user, order_id):
    item = _home_care_owner_item(current_user, order_id)
    if item is None:
        return _err('forbidden', 404, 'الطلب غير موجود أو ليس من طلباتك.')
    if of.flow_status_of('home_care', item) != 'ready' or \
            not item.visit_report_json:
        return _err('invalid_transition', 409,
                    'تأكيد الاكتمال بعد تقرير الزيارة فقط.')
    error = of.transition('home_care', item, 'completed',
                          current_user,
                          reason='أكّد المريض اكتمال الزيارة')
    if error:
        db.session.rollback()
        return jsonify(error), 409
    from src.models.professional import NursingRequestStatusHistory
    db.session.add(NursingRequestStatusHistory(
        request_id=item.id, status=item.status,
        changed_by=current_user.id, note='تأكيد مريض'))
    db.session.commit()
    notify = of.notify_order(
        'home_care', item, 'completed', [item.nurse_id],
        'اكتمل الطلب',
        f'المريض أكّد اكتمال طلب HOME_CARE-{item.id}.',
        dedupe_suffix='v1')
    return jsonify({
        'order': of.serialize_order('home_care', item,
                                    viewer=current_user, detail=True),
        'notification': notify})
