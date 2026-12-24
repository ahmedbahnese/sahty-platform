"""
مسارات Family Health Manager
"""

import json
from datetime import datetime, date

from flask import Blueprint, request, jsonify
from src.routes.auth import token_required
from src.models.user import db
from src.models.family_health import (FamilyGroup, FamilyMember, FamilyMemberHealthRecord,
                                      FamilyHealthGoal, ensure_family_record_details_column)
from src.models.medical_record import (VitalSignsReading, ensure_vital_signs_table,
                                       VisitLog, ensure_visit_logs_table)
from src.services.ai_service import AIService
from src.routes.ai import _require_quota, _consume_quota
from src.services.bmi import parse_body_measure
from src.services.age import parse_dob

family_bp = Blueprint('family', __name__, url_prefix='/api/family')

_ai_service = None
def get_ai_service():
    global _ai_service
    if _ai_service is None:
        _ai_service = AIService()
    return _ai_service


# ─────────────────────────────────────────
# مجموعات الأسرة
# ─────────────────────────────────────────
@family_bp.route('/groups', methods=['GET'])
@token_required
def get_groups(current_user):
    """جلب مجموعات الأسرة للمستخدم"""
    groups = FamilyGroup.query.filter_by(owner_user_id=current_user.id).all()
    return jsonify({'success': True, 'groups': [g.to_dict() for g in groups]})


@family_bp.route('/groups', methods=['POST'])
@token_required
def create_group(current_user):
    """إنشاء مجموعة أسرة جديدة"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'success': False, 'error': 'بيانات المجموعة يجب أن تكون JSON صحيحة'}), 400
    if not data.get('name') or not isinstance(data.get('name'), str):
        return jsonify({'success': False, 'error': 'اسم المجموعة مطلوب'}), 400

    group = FamilyGroup(
        name=data['name'],
        owner_user_id=current_user.id,
        description=data.get('description', '')
    )
    db.session.add(group)
    db.session.commit()
    return jsonify({'success': True, 'group': group.to_dict()}), 201


@family_bp.route('/groups/<int:group_id>', methods=['GET'])
@token_required
def get_group(current_user, group_id):
    group = FamilyGroup.query.filter_by(id=group_id, owner_user_id=current_user.id).first()
    if not group:
        return jsonify({'success': False, 'error': 'المجموعة غير موجودة'}), 404
    members = [m.to_dict() for m in FamilyMember.query.filter_by(group_id=group_id, is_active=True).all()]
    goals = [g.to_dict() for g in FamilyHealthGoal.query.filter_by(group_id=group_id).all()]
    return jsonify({'success': True, 'group': group.to_dict(), 'members': members, 'goals': goals})


@family_bp.route('/groups/<int:group_id>', methods=['PUT'])
@token_required
def update_group(current_user, group_id):
    group = FamilyGroup.query.filter_by(id=group_id, owner_user_id=current_user.id).first()
    if not group:
        return jsonify({'success': False, 'error': 'المجموعة غير موجودة'}), 404
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'success': False, 'error': 'بيانات المجموعة يجب أن تكون JSON صحيحة'}), 400
    if data.get('name'):
        group.name = data['name']
    if 'description' in data:
        group.description = data['description']
    group.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify({'success': True, 'group': group.to_dict()})


@family_bp.route('/groups/<int:group_id>', methods=['DELETE'])
@token_required
def delete_group(current_user, group_id):
    group = FamilyGroup.query.filter_by(id=group_id, owner_user_id=current_user.id).first()
    if not group:
        return jsonify({'success': False, 'error': 'المجموعة غير موجودة'}), 404
    db.session.delete(group)
    db.session.commit()
    return jsonify({'success': True, 'message': 'تم حذف المجموعة'})


# ─────────────────────────────────────────
# أفراد الأسرة
# ─────────────────────────────────────────
@family_bp.route('/groups/<int:group_id>/members', methods=['GET'])
@token_required
def get_members(current_user, group_id):
    group = FamilyGroup.query.filter_by(id=group_id, owner_user_id=current_user.id).first()
    if not group:
        return jsonify({'success': False, 'error': 'المجموعة غير موجودة'}), 404
    members = FamilyMember.query.filter_by(group_id=group_id, is_active=True).all()
    return jsonify({'success': True, 'members': [m.to_dict() for m in members]})


def _norm_name(value):
    return ' '.join(str(value or '').split()).lower()


def _norm_phone(value):
    digits = ''.join(ch for ch in str(value or '') if ch.isdigit())
    if digits.startswith('0020'):
        digits = digits[4:]
    elif digits.startswith('20') and len(digits) > 10:
        digits = digits[2:]
    if digits and not digits.startswith('0'):
        digits = '0' + digits
    return digits


def _find_duplicate_member(group_id, first_name, last_name, phone, dob):
    """نفس الاسم في نفس الأسرة، ولا يتعارض الهاتف أو تاريخ الميلاد.

    يمنع دخول الفرد مرتين عند ضغطة مزدوجة أو إعادة محاولة، ويسمح
    بفردين بنفس الاسم لو اختلف الهاتف أو تاريخ الميلاد فعليًا.
    """
    target_name = (_norm_name(first_name), _norm_name(last_name))
    target_phone = _norm_phone(phone)
    for member in FamilyMember.query.filter_by(group_id=group_id, is_active=True).all():
        if (_norm_name(member.first_name), _norm_name(member.last_name)) != target_name:
            continue
        member_phone = _norm_phone(member.phone)
        if target_phone and member_phone and target_phone != member_phone:
            continue
        if dob and member.date_of_birth and dob != member.date_of_birth:
            continue
        return member
    return None



_RELATIONSHIPS = {'أب', 'أم', 'أخ', 'أخت', 'ابن', 'بنت', 'زوج', 'زوجة',
                  'جد', 'جدة', 'عم', 'خال', 'آخر'}
_BLOOD_TYPES = {'A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'}


def _validate_member(data, partial=False):
    """(fields, error) — رسالة عربية واضحة لكل خطأ، بلا فشل صامت."""
    fields = {}
    for field, label in (('first_name', 'الاسم الأول'),
                         ('last_name', 'الاسم الأخير'),
                         ('relationship', 'صلة القرابة')):
        if field in data or not partial:
            value = str(data.get(field) or '').strip()
            if not value:
                return None, f'{label} مطلوب'
            fields[field] = value
    if fields.get('relationship') and fields['relationship'] not in _RELATIONSHIPS:
        return None, 'اختر صلة القرابة من القائمة'
    if 'date_of_birth' in data or not partial:
        dob, err = parse_dob(data.get('date_of_birth'))
        if err:
            return None, err
        fields['date_of_birth'] = dob
    if 'gender' in data or not partial:
        gender = str(data.get('gender') or '').strip() or None
        if gender and gender not in ('male', 'female'):
            return None, 'اختر الجنس من القائمة أو اتركه فارغًا'
        fields['gender'] = gender
    if 'blood_type' in data or not partial:
        blood = str(data.get('blood_type') or '').strip() or None
        if blood and blood not in _BLOOD_TYPES:
            return None, 'فصيلة الدم غير صالحة — اخترها من القائمة'
        fields['blood_type'] = blood
    if 'phone' in data or not partial:
        phone = str(data.get('phone') or '').strip()
        digits = ''.join(ch for ch in phone if ch.isdigit())
        if phone and not (8 <= len(digits) <= 15):
            return None, 'رقم الهاتف غير صالح — اكتبه أرقامًا (8 إلى 15 رقمًا) أو اتركه فارغًا'
        fields['phone'] = phone or None
    for kind in ('height', 'weight'):
        if kind in data or not partial:
            value, err = parse_body_measure(data.get(kind), kind)
            if err:
                return None, err
            fields[kind] = value
    for field in ('chronic_diseases', 'allergies', 'current_medications'):
        if field in data or not partial:
            value = data.get(field) or []
            if isinstance(value, str):
                value = [v.strip() for v in value.replace('،', ',').split(',')
                         if v.strip()]
            if not isinstance(value, list):
                return None, 'القوائم الصحية يجب أن تكون نصوصًا مفصولة بفاصلة'
            fields[field] = json.dumps(
                [str(v).strip() for v in value if str(v).strip()],
                ensure_ascii=False)
    if 'notes' in data or not partial:
        fields['notes'] = str(data.get('notes') or '').strip()
    return fields, None


@family_bp.route('/groups/<int:group_id>/members', methods=['POST'])
@token_required
def add_member(current_user, group_id):
    group = FamilyGroup.query.filter_by(id=group_id, owner_user_id=current_user.id).first()
    if not group:
        return jsonify({'success': False, 'error': 'المجموعة غير موجودة'}), 404

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'success': False, 'error': 'بيانات العضو يجب أن تكون JSON صحيحة'}), 400
    fields, err = _validate_member(data)
    if err:
        return jsonify({'success': False, 'error': err}), 400
    existing = _find_duplicate_member(
        group_id, fields['first_name'], fields['last_name'],
        fields.get('phone'), fields.get('date_of_birth'))
    if existing:
        return jsonify({
            'success': True,
            'duplicate': True,
            'member': existing.to_dict(),
            'message': 'الفرد موجود بالفعل في هذه الأسرة، فلم تتم إضافته مرة ثانية',
        }), 200
    member = FamilyMember(group_id=group_id, **fields)
    db.session.add(member)
    db.session.commit()
    # رقم الفرد يطابق حسابًا موجودًا؟ طلب ربط لصاحب الرقم بموافقته.
    from src.services.family_link import request_link_for_member
    request_link_for_member(member, current_user.id)
    return jsonify({'success': True, 'member': member.to_dict()}), 201


@family_bp.route('/members/<int:member_id>', methods=['GET'])
@token_required
def get_member(current_user, member_id):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    # مزامنة تلقائية عند فتح ملف الفرد إن كان الربط مقبولًا
    from src.services.family_sync import auto_sync_for_member
    auto_sync_for_member(member_id)
    records = [r.to_dict() for r in FamilyMemberHealthRecord.query.filter_by(member_id=member_id).order_by(
        FamilyMemberHealthRecord.date.desc()).all()]
    return jsonify({'success': True, 'member': member.to_dict(), 'records': records})


@family_bp.route('/members/<int:member_id>', methods=['PUT'])
@token_required
def update_member(current_user, member_id):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'success': False, 'error': 'بيانات العضو يجب أن تكون JSON صحيحة'}), 400
    fields, err = _validate_member(data, partial=True)
    if err:
        db.session.rollback()
        return jsonify({'success': False, 'error': err}), 400
    # نقل الفرد لأسرة أخرى يملكها المستخدم نفسه
    if data.get('group_id'):
        try:
            target_id = int(data['group_id'])
        except (TypeError, ValueError):
            return jsonify({'success': False, 'error': 'اختر الأسرة من القائمة'}), 400
        if target_id != member.group_id:
            target = FamilyGroup.query.filter_by(
                id=target_id, owner_user_id=current_user.id).first()
            if not target:
                return jsonify({'success': False, 'error': 'المجموعة غير موجودة'}), 404
            member.group_id = target.id
    for field, value in fields.items():
        setattr(member, field, value)
    member.updated_at = datetime.utcnow()
    db.session.commit()
    if 'phone' in data and not member.linked_user_id:
        from src.services.family_link import request_link_for_member
        request_link_for_member(member, current_user.id)
    return jsonify({'success': True, 'member': member.to_dict()})


@family_bp.route('/members/<int:member_id>', methods=['DELETE'])
@token_required
def delete_member(current_user, member_id):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    member.is_active = False
    db.session.commit()
    return jsonify({'success': True, 'message': 'تم حذف الفرد'})


# ─────────────────────────────────────────
# سجلات صحية لأفراد الأسرة
# ─────────────────────────────────────────
@family_bp.route('/members/<int:member_id>/records', methods=['GET'])
@token_required
def get_member_records(current_user, member_id):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    records = FamilyMemberHealthRecord.query.filter_by(member_id=member_id).order_by(
        FamilyMemberHealthRecord.date.desc()).all()
    return jsonify({'success': True, 'records': [r.to_dict() for r in records]})


@family_bp.route('/members/<int:member_id>/records', methods=['POST'])
@token_required
def add_member_record(current_user, member_id):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member

    data = request.get_json()
    if not data.get('record_type') or not data.get('title') or not data.get('date'):
        return jsonify({'success': False, 'error': 'النوع والعنوان والتاريخ مطلوبة'}), 400

    try:
        rec_date = date.fromisoformat(data['date'])
    except ValueError:
        return jsonify({'success': False, 'error': 'تنسيق التاريخ غير صحيح'}), 400

    next_due = None
    if data.get('next_due_date'):
        try:
            next_due = date.fromisoformat(data['next_due_date'])
        except ValueError:
            pass

    ensure_family_record_details_column()
    details = data.get('details') if isinstance(data.get('details'), dict) else {}
    record = FamilyMemberHealthRecord(
        member_id=member_id,
        record_type=data['record_type'],
        title=data['title'],
        description=data.get('description'),
        date=rec_date,
        next_due_date=next_due,
        result=data.get('result'),
        doctor_name=data.get('doctor_name'),
        hospital_name=data.get('hospital_name'),
        details=json.dumps(details, ensure_ascii=False) if details else None
    )
    db.session.add(record)
    db.session.commit()
    return jsonify({'success': True, 'record': record.to_dict()}), 201


@family_bp.route('/members/<int:member_id>/records/<int:record_id>', methods=['PUT'])
@token_required
def update_member_record(current_user, member_id, record_id):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    record = FamilyMemberHealthRecord.query.filter_by(
        id=record_id, member_id=member_id
    ).first()
    if not record:
        return jsonify({'success': False, 'error': 'السجل غير موجود'}), 404

    ensure_family_record_details_column()
    data = request.get_json() or {}
    if isinstance(data.get('details'), dict):
        record.details = json.dumps(data['details'], ensure_ascii=False)
    for field in ('record_type', 'title', 'description', 'result', 'doctor_name', 'hospital_name'):
        if field in data:
            setattr(record, field, data[field])
    for field in ('date', 'next_due_date'):
        if field in data:
            value = data[field]
            if value:
                try:
                    setattr(record, field, date.fromisoformat(value))
                except ValueError:
                    return jsonify({'success': False, 'error': 'تنسيق التاريخ غير صحيح'}), 400
            elif field == 'next_due_date':
                record.next_due_date = None
    db.session.commit()
    return jsonify({'success': True, 'record': record.to_dict()})


@family_bp.route('/members/<int:member_id>/records/<int:record_id>', methods=['DELETE'])
@token_required
def delete_member_record(current_user, member_id, record_id):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    record = FamilyMemberHealthRecord.query.filter_by(
        id=record_id, member_id=member_id
    ).first()
    if not record:
        return jsonify({'success': False, 'error': 'السجل غير موجود'}), 404
    db.session.delete(record)
    db.session.commit()
    return jsonify({'success': True, 'message': 'تم حذف السجل'})


# ─────────────────────────────────────────
# العلامات الحيوية لفرد الأسرة (نفس قسم ملف المريض)
# ─────────────────────────────────────────
_VITAL_FIELDS = ('reading_time', 'temperature', 'heart_rate', 'respiratory_rate',
                 'blood_pressure', 'spo2', 'blood_sugar', 'notes')


def _parse_vital_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return None


@family_bp.route('/members/<int:member_id>/vital-signs', methods=['GET'])
@token_required
def get_member_vital_signs(current_user, member_id):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    ensure_vital_signs_table()
    rows = VitalSignsReading.query.filter_by(family_member_id=member_id).order_by(
        VitalSignsReading.reading_date.desc(), VitalSignsReading.created_at.desc()).all()
    return jsonify([r.to_dict() for r in rows]), 200


@family_bp.route('/members/<int:member_id>/vital-signs', methods=['POST'])
@token_required
def add_member_vital_signs(current_user, member_id):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    ensure_vital_signs_table()
    data = request.get_json(silent=True) or {}
    row = VitalSignsReading(
        family_member_id=member_id,
        reading_date=_parse_vital_date(data.get('reading_date')),
        attachment_data=data.get('attachment_data'),
        **{f: data.get(f) for f in _VITAL_FIELDS},
    )
    db.session.add(row)
    db.session.commit()
    return jsonify(row.to_dict()), 201


@family_bp.route('/members/<int:member_id>/vital-signs/<int:rid>', methods=['PUT'])
@token_required
def update_member_vital_signs(current_user, member_id, rid):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    ensure_vital_signs_table()
    row = VitalSignsReading.query.filter_by(id=rid, family_member_id=member_id).first()
    if not row:
        return jsonify({'success': False, 'error': 'القراءة غير موجودة'}), 404
    data = request.get_json(silent=True) or {}
    for f in _VITAL_FIELDS + ('attachment_data',):
        if f in data:
            setattr(row, f, data[f])
    if 'reading_date' in data:
        row.reading_date = _parse_vital_date(data['reading_date'])
    db.session.commit()
    return jsonify(row.to_dict()), 200


@family_bp.route('/members/<int:member_id>/vital-signs/<int:rid>', methods=['DELETE'])
@token_required
def delete_member_vital_signs(current_user, member_id, rid):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    ensure_vital_signs_table()
    row = VitalSignsReading.query.filter_by(id=rid, family_member_id=member_id).first()
    if not row:
        return jsonify({'success': False, 'error': 'القراءة غير موجودة'}), 404
    db.session.delete(row)
    db.session.commit()
    return jsonify({'success': True, 'message': 'تم حذف القراءة'})



_VISIT_FIELDS = ('visit_time', 'provider', 'place', 'reason', 'result_notes')


@family_bp.route('/members/<int:member_id>/visit-log', methods=['GET'])
@token_required
def get_member_visit_log(current_user, member_id):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    from src.services.visit_log_sync import sync_visit_log
    sync_visit_log(family_member_id=member_id)
    rows = VisitLog.query.filter_by(family_member_id=member_id).order_by(
        VisitLog.visit_date.desc(), VisitLog.created_at.desc()).all()
    return jsonify([r.to_dict() for r in rows])


@family_bp.route('/members/<int:member_id>/visit-log', methods=['POST'])
@token_required
def add_member_visit_log(current_user, member_id):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    ensure_visit_logs_table()
    data = request.get_json(silent=True) or {}
    row = VisitLog(
        family_member_id=member_id,
        visit_date=_parse_vital_date(data.get('visit_date')),
        follow_up_date=_parse_vital_date(data.get('follow_up_date')),
        attachment_data=data.get('attachment_data'),
        **{f: data.get(f) for f in _VISIT_FIELDS},
    )
    db.session.add(row)
    db.session.commit()
    return jsonify(row.to_dict()), 201


@family_bp.route('/members/<int:member_id>/visit-log/<int:rid>', methods=['PUT'])
@token_required
def update_member_visit_log(current_user, member_id, rid):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    ensure_visit_logs_table()
    row = VisitLog.query.filter_by(id=rid, family_member_id=member_id).first()
    if not row:
        return jsonify({'success': False, 'error': 'الزيارة غير موجودة'}), 404
    data = request.get_json(silent=True) or {}
    for f in _VISIT_FIELDS:
        if f in data:
            setattr(row, f, data[f])
    if 'attachment_data' in data:
        row.attachment_data = data['attachment_data']
    if 'visit_date' in data:
        row.visit_date = _parse_vital_date(data['visit_date'])
    if 'follow_up_date' in data:
        row.follow_up_date = _parse_vital_date(data['follow_up_date'])
    db.session.commit()
    return jsonify(row.to_dict())


@family_bp.route('/members/<int:member_id>/visit-log/<int:rid>', methods=['DELETE'])
@token_required
def delete_member_visit_log(current_user, member_id, rid):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    ensure_visit_logs_table()
    row = VisitLog.query.filter_by(id=rid, family_member_id=member_id).first()
    if not row:
        return jsonify({'success': False, 'error': 'الزيارة غير موجودة'}), 404
    db.session.delete(row)
    db.session.commit()
    return jsonify({'success': True, 'message': 'تم حذف الزيارة'})


@family_bp.route('/members/<int:member_id>/report', methods=['GET'])
@token_required
def get_member_report(current_user, member_id):
    """تقرير شامل مبسط لفرد الأسرة، مع التحقق من ملكية المجموعة."""
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    ensure_family_record_details_column()
    from src.services.visit_log_sync import sync_visit_log
    sync_visit_log(family_member_id=member_id)
    records = FamilyMemberHealthRecord.query.filter_by(
        member_id=member_id
    ).order_by(FamilyMemberHealthRecord.date.desc()).all()
    return jsonify({
        'success': True,
        'member': member.to_dict(),
        'records': [record.to_dict() for record in records],
        'visit_log': [r.to_dict() for r in VisitLog.query.filter_by(
            family_member_id=member_id).order_by(
            VisitLog.visit_date.desc(), VisitLog.created_at.desc()).all()],
        'vital_signs': [r.to_dict() for r in (
            ensure_vital_signs_table() or VitalSignsReading.query.filter_by(
                family_member_id=member_id).order_by(
                VitalSignsReading.reading_date.desc()).all())],
        'generated_at': datetime.utcnow().isoformat(),
    })


# ─────────────────────────────────────────
# أهداف صحية
# ─────────────────────────────────────────
@family_bp.route('/groups/<int:group_id>/goals', methods=['GET'])
@token_required
def get_goals(current_user, group_id):
    group = FamilyGroup.query.filter_by(id=group_id, owner_user_id=current_user.id).first()
    if not group:
        return jsonify({'success': False, 'error': 'المجموعة غير موجودة'}), 404
    goals = FamilyHealthGoal.query.filter_by(group_id=group_id).all()
    return jsonify({'success': True, 'goals': [g.to_dict() for g in goals]})


@family_bp.route('/groups/<int:group_id>/goals', methods=['POST'])
@token_required
def add_goal(current_user, group_id):
    group = FamilyGroup.query.filter_by(id=group_id, owner_user_id=current_user.id).first()
    if not group:
        return jsonify({'success': False, 'error': 'المجموعة غير موجودة'}), 404

    data = request.get_json()
    if not data.get('title'):
        return jsonify({'success': False, 'error': 'العنوان مطلوب'}), 400

    target_date = None
    if data.get('target_date'):
        try:
            target_date = date.fromisoformat(data['target_date'])
        except ValueError:
            pass

    goal = FamilyHealthGoal(
        group_id=group_id,
        member_id=data.get('member_id'),
        title=data['title'],
        description=data.get('description'),
        target_date=target_date
    )
    db.session.add(goal)
    db.session.commit()
    return jsonify({'success': True, 'goal': goal.to_dict()}), 201


@family_bp.route('/goals/<int:goal_id>/progress', methods=['PUT'])
@token_required
def update_goal_progress(current_user, goal_id):
    goal = FamilyHealthGoal.query.get(goal_id)
    if not goal:
        return jsonify({'success': False, 'error': 'الهدف غير موجود'}), 404

    # تحقق من الملكية
    group = FamilyGroup.query.filter_by(id=goal.group_id, owner_user_id=current_user.id).first()
    if not group:
        return jsonify({'success': False, 'error': 'غير مصرح'}), 403

    data = request.get_json()
    if 'progress' in data:
        goal.progress = max(0, min(100, int(data['progress'])))
    if 'status' in data:
        goal.status = data['status']
    goal.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify({'success': True, 'goal': goal.to_dict()})


# ─────────────────────────────────────────
# تحليل AI لصحة الأسرة
# ─────────────────────────────────────────
@family_bp.route('/groups/<int:group_id>/ai-analysis', methods=['GET'])
@token_required
def family_ai_analysis(current_user, group_id):
    """تحليل ذكي لصحة الأسرة"""
    group = FamilyGroup.query.filter_by(id=group_id, owner_user_id=current_user.id).first()
    if not group:
        return jsonify({'success': False, 'error': 'المجموعة غير موجودة'}), 404

    members = FamilyMember.query.filter_by(group_id=group_id, is_active=True).all()
    if not members:
        return jsonify({'success': False, 'error': 'لا يوجد أفراد في المجموعة'}), 400

    # نفس حصة chat اليومية كباقي الشات — كانت تُتجاوز هنا بالكامل:
    # فحص قبل النموذج، واستهلاك عند النجاح فقط.
    quota_error = _require_quota(current_user, 'chat')
    if quota_error:
        return quota_error
    family_data = [m.to_dict() for m in members]
    result = get_ai_service().analyze_family_health(family_data)
    if result.get('success'):
        _consume_quota(current_user, 'chat')
    if result.get('code') == 'ai_provider_limit':
        return jsonify(result), 429
    return jsonify(result)


# ─────────────────────────────────────────
# helper
# ─────────────────────────────────────────
def _get_member_or_404(current_user, member_id):
    member = FamilyMember.query.get(member_id)
    if not member or not member.is_active:
        return jsonify({'success': False, 'error': 'الفرد غير موجود'}), 404
    group = FamilyGroup.query.filter_by(id=member.group_id, owner_user_id=current_user.id).first()
    if not group:
        return jsonify({'success': False, 'error': 'غير مصرح'}), 403
    return member


# ─────────────────────────────────────────
# ربط العائلة برقم الهاتف — بموافقة صاحب الرقم
# ─────────────────────────────────────────
@family_bp.route('/link-requests', methods=['GET'])
@token_required
def list_link_requests(current_user):
    from src.services.family_link import (
        FamilyLinkRequest, ensure_family_link_table)
    ensure_family_link_table()
    reqs = FamilyLinkRequest.query.filter_by(
        target_user_id=current_user.id, status='pending')\
        .order_by(FamilyLinkRequest.created_at.desc()).all()
    return jsonify({'success': True,
                    'requests': [r.to_dict() for r in reqs]})


@family_bp.route('/link-requests/<int:req_id>/<action>', methods=['POST'])
@token_required
def decide_link_request_route(current_user, req_id, action):
    from src.services.family_link import (
        FamilyLinkRequest, decide_link_request, ensure_family_link_table)
    if action not in ('accept', 'reject'):
        return jsonify({'success': False, 'error': 'إجراء غير صالح'}), 400
    ensure_family_link_table()
    req = FamilyLinkRequest.query.filter_by(
        id=req_id, target_user_id=current_user.id,
        status='pending').first()
    if not req:
        return jsonify({'success': False, 'error': 'الطلب غير موجود'}), 404
    decide_link_request(req, current_user, action == 'accept')
    return jsonify({'success': True, 'request': req.to_dict(),
                    'message': ('تم ربط حسابك بالعائلة' if action == 'accept'
                                else 'تم رفض طلب الربط')})


# ─────────────────────────────────────────
# ملف فرد الأسرة بنفس تبويبات ملف المريض بالضبط
# نفس أقسام وحقول /api/medical-record لكن على سجلات الفرد،
# فتفتح الأمراض والعمليات وغيرها عنده كما تفتح في ملف المريض.
# ─────────────────────────────────────────
def _member_record_dict(record):
    from src.services.family_sync import family_record_to_patient_dict
    return family_record_to_patient_dict(record)


@family_bp.route('/members/<int:member_id>/record/patient-profile', methods=['GET'])
@token_required
def member_record_profile(current_user, member_id):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    return jsonify({
        'id': member.id,
        'first_name': member.first_name,
        'last_name': member.last_name,
        'date_of_birth': member.date_of_birth.isoformat() if member.date_of_birth else None,
        'gender': member.gender,
        'blood_type': member.blood_type,
        'height': member.height,
        'weight': member.weight,
        'phone': member.phone,
    })


@family_bp.route('/members/<int:member_id>/record/history', methods=['GET', 'PUT'])
@token_required
def member_record_history(current_user, member_id):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    ensure_family_record_details_column()
    record = FamilyMemberHealthRecord.query.filter_by(
        member_id=member_id, record_type='history').first()
    if request.method == 'GET':
        data = {}
        if record:
            try:
                data = json.loads(record.details or '{}')
            except Exception:
                data = {}
        data.setdefault('family_history', [])
        return jsonify(data)
    data = request.get_json(silent=True) or {}
    clean = {k: v for k, v in data.items()
             if k not in ('id', 'patient_id', 'created_at', 'updated_at')}
    if record:
        record.details = json.dumps(clean, ensure_ascii=False)
    else:
        record = FamilyMemberHealthRecord(
            member_id=member_id, record_type='history',
            title='التاريخ المرضي', date=date.today(),
            details=json.dumps(clean, ensure_ascii=False))
        db.session.add(record)
    db.session.commit()
    return jsonify({'success': True, **clean})


@family_bp.route('/members/<int:member_id>/record/<section>', methods=['GET', 'POST'])
@token_required
def member_record_section(current_user, member_id, section):
    from src.services.family_sync import SECTIONS, _clean_details, _to_date
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    if section not in SECTIONS:
        return jsonify({'success': False, 'error': 'القسم غير موجود'}), 404
    _, record_type, title_field, date_field = SECTIONS[section]
    ensure_family_record_details_column()
    if request.method == 'GET':
        records = FamilyMemberHealthRecord.query.filter_by(
            member_id=member_id, record_type=record_type).order_by(
            FamilyMemberHealthRecord.date.desc()).all()
        return jsonify([_member_record_dict(r) for r in records])
    data = request.get_json(silent=True) or {}
    details = _clean_details(data)
    title = (details.get(title_field) if title_field else None) or \
        {'blood-gas': 'قراءة غازات دم', 'ecg': 'رسم قلب'}.get(section, 'سجل طبي')
    rec_date = _to_date(details.get(date_field)) if date_field else None
    record = FamilyMemberHealthRecord(
        member_id=member_id, record_type=record_type, title=str(title)[:200],
        date=rec_date or date.today(),
        doctor_name=(details.get('treating_doctor')
                     or details.get('ordering_doctor')
                     or details.get('surgeon')),
        hospital_name=(details.get('hospital') or details.get('facility')
                       or details.get('lab_name')),
        next_due_date=_to_date(details.get('next_due_date')
                               or details.get('follow_up_date')),
        details=json.dumps(details, ensure_ascii=False))
    db.session.add(record)
    db.session.commit()
    return jsonify(_member_record_dict(record)), 201


@family_bp.route('/members/<int:member_id>/record/<section>/bulk',
                 methods=['POST'])
@token_required
def member_record_section_bulk(current_user, member_id, section):
    """إضافة متعددة لملف الفرد كما في ملف المريض: أدوية/تحاليل من
    القاموس مرة واحدة، وتطعيمات محددة بتاريخ واحد للكل.

    الكل أو لا شيء، وتطعيم مسجل قبلًا بنفس الاسم يُتخطى ويُبلَّغ.
    """
    from src.services.family_sync import SECTIONS, _clean_details, _to_date
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    if section not in ('medications', 'lab-tests', 'vaccinations'):
        return jsonify({'success': False,
                        'error': 'الإضافة المتعددة للأدوية والتحاليل والتطعيمات فقط'}), 404
    _, record_type, title_field, date_field = SECTIONS[section]
    data = request.get_json(silent=True) or {}
    items = data.get('items')
    if not isinstance(items, list) or not items:
        return jsonify({'success': False,
                        'error': 'أضف عنصرًا واحدًا على الأقل'}), 400
    if len(items) > 50 or any(not isinstance(i, dict) for i in items):
        return jsonify({'success': False,
                        'error': 'الحد الأقصى 50 عنصرًا في المرة الواحدة'}), 400
    shared_date = None
    if section == 'vaccinations':
        shared_date = _to_date(data.get('date_given'))
        if shared_date is None:
            return jsonify({'success': False,
                            'error': 'اكتب تاريخ التطعيم'}), 400
    # تحقق كامل قبل أي حفظ.
    prepared = []
    for index, item in enumerate(items, 1):
        details = _clean_details(item)
        title = str(details.get(title_field) or '').strip()
        if not title:
            return jsonify({'success': False,
                            'error': f'العنصر رقم {index}: الاسم مطلوب'}), 400
        if section == 'vaccinations':
            details['date_given'] = shared_date.isoformat()
        prepared.append((title, details))
    existing = set()
    if section == 'vaccinations':
        existing = {
            (r.title or '').strip().lower()
            for r in FamilyMemberHealthRecord.query.filter_by(
                member_id=member_id, record_type=record_type).all()}
    ensure_family_record_details_column()
    created, skipped, seen = [], [], set()
    for title, details in prepared:
        key = title.lower()
        if section == 'vaccinations' and (key in existing or key in seen):
            skipped.append(title)
            continue
        seen.add(key)
        rec_date = shared_date or (
            _to_date(details.get(date_field)) if date_field else None)
        record = FamilyMemberHealthRecord(
            member_id=member_id, record_type=record_type,
            title=title[:200], date=rec_date or date.today(),
            doctor_name=(details.get('treating_doctor')
                         or details.get('ordering_doctor')
                         or details.get('surgeon')),
            hospital_name=(details.get('hospital') or details.get('facility')
                           or details.get('lab_name')),
            next_due_date=_to_date(details.get('next_due_date')
                                   or details.get('follow_up_date')),
            details=json.dumps(details, ensure_ascii=False))
        db.session.add(record)
        created.append(record)
    db.session.commit()
    return jsonify({'success': True, 'count': len(created),
                    'skipped': skipped,
                    'items': [_member_record_dict(r) for r in created]}), 201


@family_bp.route('/members/<int:member_id>/record/<section>/<int:record_id>',
                 methods=['PUT', 'DELETE'])
@token_required
def member_record_section_item(current_user, member_id, section, record_id):
    from src.services.family_sync import SECTIONS, _clean_details, _to_date
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    if section not in SECTIONS:
        return jsonify({'success': False, 'error': 'القسم غير موجود'}), 404
    _, record_type, title_field, date_field = SECTIONS[section]
    record = FamilyMemberHealthRecord.query.filter_by(
        id=record_id, member_id=member_id, record_type=record_type).first()
    if not record:
        return jsonify({'success': False, 'error': 'السجل غير موجود'}), 404
    if request.method == 'DELETE':
        db.session.delete(record)
        db.session.commit()
        return jsonify({'success': True, 'message': 'تم حذف السجل'})
    data = request.get_json(silent=True) or {}
    details = _clean_details(data)
    ensure_family_record_details_column()
    record.details = json.dumps(details, ensure_ascii=False)
    if title_field and details.get(title_field):
        record.title = str(details[title_field])[:200]
    if date_field and details.get(date_field):
        parsed = _to_date(details[date_field])
        if parsed:
            record.date = parsed
    record.doctor_name = (details.get('treating_doctor')
                          or details.get('ordering_doctor')
                          or details.get('surgeon'))
    record.hospital_name = (details.get('hospital') or details.get('facility')
                            or details.get('lab_name'))
    record.next_due_date = _to_date(details.get('next_due_date')
                                    or details.get('follow_up_date'))
    db.session.commit()
    return jsonify(_member_record_dict(record))


# ─────────────────────────────────────────
# مزامنة ملف الفرد مع حساب المريض بالرقم القومي
# بموافقة صاحب الحساب على جهازه أو بمسح QR قصير العمر
# ─────────────────────────────────────────
@family_bp.route('/members/<int:member_id>/sync-request', methods=['POST'])
@token_required
def create_member_sync_request(current_user, member_id):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    from src.services.family_sync import create_sync_request
    data = request.get_json(silent=True) or {}
    req, error = create_sync_request(
        member, current_user.id, data.get('national_id'),
        data.get('direction', 'both'))
    if error:
        return jsonify({'success': False, 'error': error}), 400
    # رد عام لا يكشف وجود حساب بالرقم القومي وحده
    return jsonify({
        'success': True,
        'message': 'إن وُجد حساب مسجل بهذا الرقم القومي فسيصل صاحبه '
                   'طلب مزامنة، ولن تتم المزامنة إلا بموافقته على جهازه '
                   'أو بمسح رمز QR الذي تعرضه له.',
        'request': req.to_dict(current_user.id) if req else None,
    }), 202


@family_bp.route('/sync-requests', methods=['GET'])
@token_required
def list_sync_requests(current_user):
    """طلبات واردة لي للموافقة + روابط مقبولة أنا طرف فيها."""
    from src.services.family_sync import (FamilySyncRequest,
                                          ensure_family_sync_tables)
    ensure_family_sync_tables()
    incoming = FamilySyncRequest.query.filter_by(
        target_user_id=current_user.id, status='pending').order_by(
        FamilySyncRequest.created_at.desc()).all()
    linked = FamilySyncRequest.query.filter_by(status='accepted').filter(
        db.or_(FamilySyncRequest.owner_user_id == current_user.id,
               FamilySyncRequest.target_user_id == current_user.id)).all()
    return jsonify({
        'success': True,
        'incoming': [r.to_dict(current_user.id) for r in incoming],
        'linked': [r.to_dict(current_user.id) for r in linked],
    })


@family_bp.route('/members/<int:member_id>/sync-status', methods=['GET'])
@token_required
def member_sync_status(current_user, member_id):
    member = _get_member_or_404(current_user, member_id)
    if isinstance(member, tuple):
        return member
    from src.services.family_sync import (FamilySyncRequest,
                                          ensure_family_sync_tables)
    ensure_family_sync_tables()
    req = FamilySyncRequest.query.filter_by(member_id=member_id).filter(
        FamilySyncRequest.status.in_(('pending', 'accepted'))).order_by(
        FamilySyncRequest.created_at.desc()).first()
    return jsonify({'success': True,
                    'request': req.to_dict(current_user.id) if req else None})


def _sync_request_or_404(req_id):
    from src.services.family_sync import (FamilySyncRequest,
                                          ensure_family_sync_tables)
    ensure_family_sync_tables()
    return FamilySyncRequest.query.get(req_id)


@family_bp.route('/sync-requests/<int:req_id>/qr', methods=['POST'])
@token_required
def sync_request_qr(current_user, req_id):
    req = _sync_request_or_404(req_id)
    if not req or req.owner_user_id != current_user.id or req.status != 'pending':
        return jsonify({'success': False, 'error': 'الطلب غير موجود'}), 404
    from src.services.family_sync import make_qr
    base = request.host_url
    return jsonify({'success': True, **make_qr(req, current_user.id, base)})


@family_bp.route('/sync-requests/<int:req_id>/<action>', methods=['POST'])
@token_required
def sync_request_action(current_user, req_id, action):
    from src.services.family_sync import (decide_sync_request, run_sync,
                                          unlink_sync)
    req = _sync_request_or_404(req_id)
    if not req:
        return jsonify({'success': False, 'error': 'الطلب غير موجود'}), 404
    if action in ('accept', 'reject'):
        # الموافقة لصاحب الحساب وحده على جهازه
        if req.target_user_id != current_user.id or req.status != 'pending':
            return jsonify({'success': False, 'error': 'الطلب غير موجود'}), 404
        result = decide_sync_request(req, current_user, action == 'accept')
        return jsonify({'success': True, 'request': req.to_dict(current_user.id),
                        'result': result,
                        'message': ('تمت الموافقة والمزامنة' if action == 'accept'
                                    else 'تم رفض طلب المزامنة')})
    if action == 'cancel':
        if req.owner_user_id != current_user.id or req.status != 'pending':
            return jsonify({'success': False, 'error': 'الطلب غير موجود'}), 404
        req.status = 'cancelled'
        req.qr_token_hash = None
        req.qr_expires_at = None
        db.session.commit()
        return jsonify({'success': True, 'message': 'تم إلغاء طلب المزامنة'})
    if action == 'sync-now':
        if current_user.id not in (req.owner_user_id, req.target_user_id) \
                or req.status != 'accepted':
            return jsonify({'success': False, 'error': 'الطلب غير موجود'}), 404
        result = run_sync(req, current_user.id)
        return jsonify({'success': True, 'result': result,
                        'request': req.to_dict(current_user.id),
                        'message': 'تمت المزامنة: أُضيف الناقص فقط بلا حذف'})
    if action == 'unlink':
        if current_user.id not in (req.owner_user_id, req.target_user_id) \
                or req.status != 'accepted':
            return jsonify({'success': False, 'error': 'الطلب غير موجود'}), 404
        unlink_sync(req, current_user.id)
        return jsonify({'success': True,
                        'message': 'تم فك الربط وتوقفت المزامنة. ما نُسخ '
                                   'قبلًا يبقى كما هو في كل ملف.'})
    return jsonify({'success': False, 'error': 'إجراء غير صالح'}), 400


@family_bp.route('/sync-requests/by-token', methods=['POST'])
@token_required
def sync_request_by_token(current_user):
    """مسح QR: يظهر الطلب لصاحب الحساب وحده ليقبل أو يرفض على جهازه."""
    from src.services.family_sync import (decide_sync_request,
                                          request_by_qr_token)
    data = request.get_json(silent=True) or {}
    req = request_by_qr_token(data.get('token'))
    if not req or req.target_user_id != current_user.id:
        return jsonify({'success': False,
                        'error': 'رمز QR غير صالح أو انتهت مدته أو ليس '
                                 'لحسابك. اطلب رمزًا جديدًا.'}), 404
    action = data.get('action', 'view')
    if action == 'view':
        return jsonify({'success': True, 'request': req.to_dict(current_user.id)})
    if action in ('accept', 'reject'):
        result = decide_sync_request(req, current_user, action == 'accept',
                                     via_qr=True)
        return jsonify({'success': True, 'request': req.to_dict(current_user.id),
                        'result': result,
                        'message': ('تمت الموافقة والمزامنة' if action == 'accept'
                                    else 'تم رفض طلب المزامنة')})
    return jsonify({'success': False, 'error': 'إجراء غير صالح'}), 400
