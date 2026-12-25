"""بحث قاموس أدوية وبدائل وأسعار صيدليات — RLS خادمي."""
import difflib

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import or_

from src.models.user import db
from src.routes.auth import is_platform_admin, optional_token, token_required

drugs_bp = Blueprint('drugs', __name__)


def _offers(drug_ids):
    from src.models.drugs import PharmacyDrug
    from src.models.provider import ProviderRegistration
    offers = {}
    rows = PharmacyDrug.query.filter(
        PharmacyDrug.drug_id.in_(drug_ids),
        PharmacyDrug.is_available.is_(True)).all() if drug_ids else []
    for row in rows:
        provider = ProviderRegistration.query.filter_by(
            user_id=row.pharmacy_user_id, provider_type='pharmacy',
            status='approved').first()
        if provider is None:
            continue
        offers.setdefault(row.drug_id, []).append({
            'pharmacy_name': provider.legal_name,
            'city': provider.city,
            'price_egp': row.price_egp,
            'stock_quantity': row.stock_quantity,
            'is_available': row.is_available,
        })
    return offers


def _serialize(drug, offers=None):
    from src.services.drug_dictionary import sensitive_warning
    data = drug.to_dict(pharmacy_offers=(offers or {}).get(drug.id, []))
    data.update(sensitive_warning(drug))
    return data


@drugs_bp.route('/drugs/search', methods=['GET'])
def search_drugs():
    """عربي/إنجليزي جزئي وأخطاء، ترتيب تشابه، أفضل 20."""
    from src.models.drugs import Drug, ensure_drug_tables
    ensure_drug_tables()
    q = (request.args.get('q') or '').strip()
    if len(q) < 2:
        return jsonify({'drugs': [], 'query': q})
    from src.services.drug_dictionary import EXPECTED_DRUGS
    import_error = None
    if Drug.query.count() < EXPECTED_DRUGS:
        # استيراد/استكمال دفعات 500 — قابل إعادة وبلا استبدال قائم
        # (انقطاع أول استيراد بمهلة دالة يُستكمل في بحث لاحق)
        try:
            from src.services.drug_dictionary import fetch_and_import
            fetch_and_import(max_inserted=4000)
        except Exception as exc:  # لا فشل صامت: سجل وحالة آمنة
            db.session.rollback()
            import_error = type(exc).__name__
            current_app.logger.exception(
                'drug dictionary import resume failed')
    like = f'%{q}%'
    query = Drug.query.filter(or_(
        Drug.name_ar.ilike(like), Drug.name_en.ilike(like),
        Drug.active_ingredient.ilike(like)))
    # يبدأ بالاسم أولًا حتى لا تضيع المطابقة الدقيقة خارج حد 300
    from sqlalchemy import case, func
    query = query.order_by(case(
        (or_(Drug.name_en.ilike(f'{q}%'), Drug.name_ar.ilike(f'{q}%')), 0),
        else_=1), func.length(Drug.name_en))
    candidates = query.limit(300).all()
    if not candidates and ' ' in q:
        # كلمات متعددة: كل كلمة في أي حقل
        word_query = Drug.query
        for word in q.split():
            word_like = f'%{word}%'
            word_query = word_query.filter(or_(
                Drug.name_ar.ilike(word_like),
                Drug.name_en.ilike(word_like),
                Drug.active_ingredient.ilike(word_like)))
        candidates = word_query.limit(300).all()
    if len(candidates) < 20:
        # أخطاء إملائية: pg_trgm في Postgres أو تشابه Python بديلًا
        if db.engine.dialect.name == 'postgresql':
            try:
                from sqlalchemy import text
                rows = db.session.execute(text(
                    'SELECT id FROM drugs WHERE similarity(name_en, :q) > 0.25 '
                    'OR similarity(name_ar, :q) > 0.25 '
                    'OR similarity(active_ingredient, :q) > 0.25 '
                    'ORDER BY GREATEST(similarity(name_en, :q), '
                    'similarity(name_ar, :q)) DESC LIMIT 50'),
                    {'q': q}).fetchall()
                ids = [r[0] for r in rows]
                extra = Drug.query.filter(Drug.id.in_(ids)).all() if ids else []
            except Exception:
                db.session.rollback()
                extra = []
        else:
            extra = []
        seen = {d.id for d in candidates}
        candidates += [d for d in extra if d.id not in seen]
    q_lower = q.lower()

    def score(drug):
        fields = [drug.name_ar or '', drug.name_en or '',
                  drug.active_ingredient or '']
        best = max(difflib.SequenceMatcher(
            None, q_lower, field.lower()).ratio() for field in fields)
        starts = any(field.lower().startswith(q_lower) for field in fields)
        contains = any(q_lower in field.lower() for field in fields)
        return (0 if starts else 1 if contains else 2, -best,
                len(drug.name_en or ''))

    candidates.sort(key=score)
    top = candidates[:20]
    offers = _offers([d.id for d in top])
    total = Drug.query.count()
    import_status = {'total_in_table': total,
                     'expected': EXPECTED_DRUGS,
                     'complete': total >= EXPECTED_DRUGS}
    if import_error:
        import_status['error_type'] = import_error
    return jsonify({'query': q,
                    'drugs': [_serialize(d, offers) for d in top],
                    'import_status': import_status,
                    'source': 'karem505/egyptian-drug-database CC0'})


@drugs_bp.route('/drugs/<int:drug_id>/alternatives', methods=['GET'])
def drug_alternatives(drug_id):
    """مادة متطابقة تمامًا وتركيبة كاملة، تركيز/شكل/طريقة أولًا."""
    from src.models.drugs import Drug, ensure_drug_tables
    ensure_drug_tables()
    drug = db.session.get(Drug, drug_id)
    if drug is None:
        return jsonify({'message': 'الدواء غير موجود'}), 404
    alternatives = []
    if drug.active_ingredient_normalized:
        rows = Drug.query.filter(
            Drug.active_ingredient_normalized
            == drug.active_ingredient_normalized,
            Drug.id != drug.id).limit(200).all()

        def rank(other):
            return (
                0 if other.strength == drug.strength else 1,
                0 if other.dosage_form == drug.dosage_form else 1,
                0 if other.route == drug.route else 1,
                other.name_en or '')

        rows.sort(key=rank)
        alternatives = rows[:20]
    offers = _offers([d.id for d in alternatives])
    return jsonify({
        'drug': _serialize(drug, _offers([drug.id])),
        'title': 'بدائل بنفس المادة الفعالة',
        'note': 'بدائل بنفس المادة الفعالة لا تعني اعتماد الاستبدال — راجع الصيدلي أو الطبيب.',
        'alternatives': [_serialize(d, offers) for d in alternatives],
    })


@drugs_bp.route('/drugs/pharmacy', methods=['POST'])
@token_required
def set_pharmacy_drug(current_user):
    """صيدلية معتمدة فقط تسعر/تخزن لنفسها — سعرها هو المعتمد."""
    from src.models.drugs import Drug, PharmacyDrug, ensure_drug_tables
    from src.models.provider import ProviderRegistration
    ensure_drug_tables()
    provider = ProviderRegistration.query.filter_by(
        user_id=current_user.id, provider_type='pharmacy',
        status='approved').first()
    if provider is None:
        return jsonify({'message': 'تسعير الأدوية لصيدلية مسجلة معتمدة فقط'}), 403
    data = request.get_json(silent=True) or {}
    drug = db.session.get(Drug, data.get('drug_id') or 0)
    if drug is None:
        return jsonify({'message': 'الدواء غير موجود في القاموس'}), 404
    row = PharmacyDrug.query.filter_by(
        pharmacy_user_id=current_user.id, drug_id=drug.id).first()
    if row is None:
        row = PharmacyDrug(pharmacy_user_id=current_user.id,
                           provider_registration_id=provider.id,
                           drug_id=drug.id)
        db.session.add(row)
    if 'price_egp' in data:
        from src.services.catalog_phase6 import valid_price
        price, error = valid_price(data['price_egp'])
        if error:
            return jsonify({'message': error}), 400
        row.price_egp = price
    if 'stock_quantity' in data:
        row.stock_quantity = data['stock_quantity']
    if 'is_available' in data:
        row.is_available = bool(data['is_available'])
    from src.models.catalog_review import ensure_catalog_phase6
    from src.services.catalog_phase6 import apply_offer_fields
    ensure_catalog_phase6()
    error = apply_offer_fields(row, data)
    if error:
        db.session.rollback()
        return jsonify({'message': error}), 400
    db.session.commit()
    return jsonify({'message': 'حُفظ سعر ومخزون صيدليتك لهذا الدواء',
                    'drug': _serialize(drug, _offers([drug.id]))})


@drugs_bp.route('/drugs/import', methods=['POST'])
@token_required
def import_drugs_endpoint(current_user):
    """استيراد/إعادة استيراد إداري — لا يستبدل أسعارًا أو بيانات محلية."""
    if not is_platform_admin(current_user):
        return jsonify({'message': 'للإدارة فقط'}), 403
    from src.services.drug_dictionary import fetch_and_import
    try:
        result = fetch_and_import()
    except Exception as exc:
        db.session.rollback()
        current_app.logger.exception('drug dictionary import failed')
        return jsonify({'message': 'تعذر جلب قاعدة الأدوية الآن',
                        'error_type': type(exc).__name__}), 502
    return jsonify({'message': 'اكتمل استيراد قاموس الأدوية', **result})
