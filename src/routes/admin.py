import json
import os
import re
import secrets
import string
from datetime import datetime, time as dt_time
from functools import wraps

from flask import Blueprint, jsonify, request
from sqlalchemy import func, or_
from werkzeug.security import generate_password_hash

from src.models.admin import Admin, AuditLog, purge_expired_admin_audit_logs
from src.models.doctor import Doctor, DoctorAvailability
from src.models.patient import Patient
from src.models.provider import PROVIDER_ROLES, ProviderRegistration
from src.models.user import User, UserSession, db
from src.models.professional import (
    Role, UserRole, ProfessionalRoleRequest, NurseProfile,
)
from src.models.notification import Notification
from src.routes.auth import token_required


admin_bp = Blueprint('admin', __name__)


def admin_only(f):
    @wraps(f)
    @token_required
    def decorated(current_user, *args, **kwargs):
        if current_user.user_type not in ('admin', 'super_admin'):
            return jsonify({'message': 'هذه الصفحة متاحة للمدير فقط'}), 403
        return f(current_user, *args, **kwargs)
    return decorated


def _write_audit(admin, action, description, resource_id=None, resource='provider_registrations', commit=True):
    try:
        purge_expired_admin_audit_logs()
        db.session.add(AuditLog(
            user_id=admin.id,
            user_email=admin.email,
            user_type=admin.user_type,
            action=action,
            resource=resource,
            resource_id=resource_id,
            description=description,
            ip_address=request.remote_addr,
            user_agent=request.headers.get('User-Agent'),
        ))
        if commit:
            db.session.commit()
    except Exception:
        if commit:
            db.session.rollback()


def _provider_admin_dict(registration):
    from src.services.provider_documents import documents_summary
    data = registration.to_dict()
    data['needs_info'] = registration.status == 'more_information'
    data.update(documents_summary(
        registration.user_id, registration.provider_type, registration))
    return data


@admin_bp.route('/providers', methods=['GET'])
@admin_only
def list_providers(current_user):
    status = request.args.get('status')
    if status == 'needs_info':
        status = 'more_information'
    provider_type = request.args.get('provider_type')
    query = ProviderRegistration.query.order_by(ProviderRegistration.created_at.desc())
    if status in ('pending', 'approved', 'rejected', 'more_information'):
        query = query.filter_by(status=status)
    # doctor + كل أنواع الجهات ومنها nurse (PROVIDER_ROLES) في الاعتماد.
    if provider_type == 'doctor' or provider_type in PROVIDER_ROLES:
        query = query.filter_by(provider_type=provider_type)
    return jsonify([_provider_admin_dict(r) for r in query.all()])


@admin_bp.route('/role-requests', methods=['GET'])
@admin_only
def list_role_requests(current_user):
    status = request.args.get('status', 'PENDING_APPROVAL')
    query = ProfessionalRoleRequest.query.order_by(ProfessionalRoleRequest.submitted_at.desc())
    if status:
        query = query.filter_by(status=status)
    from src.services.provider_documents import documents_summary
    out = []
    for item in query.all():
        data = item.to_dict()
        data['needs_info'] = item.status == 'MORE_INFORMATION'
        reg = ProviderRegistration.query.filter_by(
            user_id=item.user_id,
            provider_type=item.requested_role).first()
        data.update(documents_summary(item.user_id, item.requested_role, reg))
        out.append(data)
    return jsonify(out)


@admin_bp.route('/role-requests/<int:request_id>/review', methods=['PATCH'])
@admin_only
def review_role_request(current_user, request_id):
    item = db.session.get(ProfessionalRoleRequest, request_id)
    if not item:
        return jsonify({'message': 'طلب الدور غير موجود'}), 404
    data = request.get_json(silent=True) or {}
    decision = data.get('status')
    if decision == 'needs_info':
        decision = 'MORE_INFORMATION'
    if decision not in ('APPROVED', 'REJECTED', 'MORE_INFORMATION'):
        return jsonify({'message': 'حالة الطلب غير صالحة'}), 400
    review_note = str(data.get('review_note') or '').strip() or None
    if decision == 'MORE_INFORMATION' and not review_note:
        return jsonify({'message': (
            'اكتب سبب طلب إعادة الرفع/الاستكمال ليظهر للمقدّم')}), 400
    registration = ProviderRegistration.query.filter_by(
        user_id=item.user_id, provider_type=item.requested_role).first()
    if decision == 'APPROVED':
        from src.services.provider_documents import approval_documents_block
        block = approval_documents_block(
            item.user_id, item.requested_role, registration)
        if block:
            return jsonify({'message': block}), 400

    item.status = decision
    item.reviewed_at = datetime.utcnow()
    item.reviewed_by = current_user.id
    item.rejection_reason = review_note if decision != 'APPROVED' else None
    if registration is not None:
        registration.status = (
            'approved' if decision == 'APPROVED'
            else 'more_information' if decision == 'MORE_INFORMATION'
            else 'rejected')
        registration.review_note = review_note
        registration.reviewed_by = current_user.id
        registration.reviewed_at = datetime.utcnow()

    role = Role.query.filter_by(name=item.requested_role).first()
    if not role:
        role = Role(name=item.requested_role, label_ar=item.requested_role)
        db.session.add(role)
        db.session.flush()
    user_role = UserRole.query.filter_by(user_id=item.user_id, role_id=role.id).first()
    if not user_role:
        user_role = UserRole(user_id=item.user_id, role_id=role.id)
        db.session.add(user_role)
    user_role.status = 'ACTIVE' if decision == 'APPROVED' else (
        'PENDING_APPROVAL' if decision == 'MORE_INFORMATION' else 'REJECTED'
    )
    user_role.activated_at = datetime.utcnow() if decision == 'APPROVED' else None

    if decision == 'APPROVED' and item.requested_role == 'doctor':
        patient = Patient.query.filter_by(user_id=item.user_id).first()
        existing_doctor = Doctor.query.filter_by(user_id=item.user_id).first()
        if existing_doctor:
            existing_doctor.is_verified = True
            existing_doctor.is_active = True
        if patient and not existing_doctor:
            credentials = item.credentials or {}
            db.session.add(Doctor(
                user_id=item.user_id,
                first_name=patient.first_name,
                last_name=patient.last_name,
                email=patient.email,
                phone=patient.phone,
                license_number=credentials.get('license_number') or f'LIC-{item.user_id}',
                specialization=credentials.get('specialization') or '',
                is_verified=True,
                is_active=True,
            ))
    if item.requested_role == 'nurse':
        # تفعيل السجل القائم عند الاعتماد (كان يبقى غير نشط للأبد)،
        # وإيقافه عند الرفض/الاستكمال — لا استقبال قبل approved.
        nurse = NurseProfile.query.filter_by(user_id=item.user_id).first()
        if nurse is not None:
            nurse.is_active = decision == 'APPROVED'
        elif decision == 'APPROVED':
            patient = Patient.query.filter_by(user_id=item.user_id).first()
            credentials = item.credentials or {}
            db.session.add(NurseProfile(
                user_id=item.user_id,
                full_name=credentials.get('full_name') or (
                    f'{patient.first_name} {patient.last_name}'
                    if patient else ''),
                qualification=credentials.get('qualification') or 'غير محدد',
                license_number=credentials.get('license_number') or f'LIC-{item.user_id}',
                credentials={'published': True},
                is_active=True,
            ))
    if item.requested_role == 'doctor' and decision != 'APPROVED':
        existing_doctor = Doctor.query.filter_by(user_id=item.user_id).first()
        if existing_doctor is not None:
            existing_doctor.is_verified = False
            existing_doctor.is_active = False
    from src.services.provider_approval import sync_published
    from src.services.provider_documents import mark_documents_reviewed
    sync_published(item.user_id, item.requested_role,
                   decision == 'APPROVED')
    mark_documents_reviewed(
        item.user_id, item.requested_role,
        'approved' if decision == 'APPROVED'
        else 'needs_info' if decision == 'MORE_INFORMATION' else 'rejected',
        current_user.id, review_note)
    db.session.add(Notification(
        user_id=item.user_id,
        title='تم تحديث طلب الدور المهني',
        message=(
            'تم اعتماد طلبك ويمكنك التبديل إلى الدور الجديد.'
            if decision == 'APPROVED' else
            f'مطلوب استكمال/إعادة رفع مستندات الاعتماد: {review_note}'
            if decision == 'MORE_INFORMATION' else
            'تم رفض طلب الدور المهني.'),
        type='system',
    ))
    db.session.commit()
    return jsonify(item.to_dict()), 200


@admin_bp.route('/providers/<int:registration_id>/review', methods=['PATCH'])
@admin_only
def review_provider(current_user, registration_id):
    registration = db.session.get(ProviderRegistration, registration_id)
    if not registration:
        return jsonify({'message': 'طلب الاعتماد غير موجود'}), 404

    data = request.get_json(silent=True) or {}
    decision = data.get('status')
    if decision == 'needs_info':
        decision = 'more_information'
    if decision not in ('approved', 'rejected', 'more_information'):
        return jsonify({'message': 'حالة الاعتماد غير صالحة'}), 400
    review_note = str(data.get('review_note') or '').strip() or None
    if decision == 'more_information' and not review_note:
        return jsonify({'message': (
            'اكتب سبب طلب إعادة الرفع/الاستكمال ليظهر للمقدّم')}), 400
    if decision == 'approved':
        from src.services.provider_documents import approval_documents_block
        block = approval_documents_block(
            registration.user_id, registration.provider_type, registration)
        if block:
            return jsonify({'message': block}), 400

    registration.status = decision
    registration.review_note = review_note
    registration.reviewed_by = current_user.id
    registration.reviewed_at = datetime.utcnow()
    # Professional approval never disables the base patient account.
    registration.user.is_active = True

    if registration.provider_type == 'doctor':
        doctor = Doctor.query.filter_by(user_id=registration.user_id).first()
        if doctor:
            doctor.is_verified = decision == 'approved'
            doctor.is_active = decision == 'approved'
        elif decision == 'approved':
            patient_row = Patient.query.filter_by(
                user_id=registration.user_id).first()
            details = registration.details or {}
            name_parts = (registration.legal_name or '').split(None, 1)
            db.session.add(Doctor(
                user_id=registration.user_id,
                first_name=(patient_row.first_name if patient_row
                            else name_parts[0] if name_parts else ''),
                last_name=(patient_row.last_name if patient_row
                           else name_parts[1] if len(name_parts) > 1 else ''),
                email=registration.user.email if registration.user else '',
                phone=registration.phone or '',
                license_number=registration.license_number
                or f'LIC-{registration.user_id}',
                specialization=details.get('specialization') or '',
                is_verified=True, is_active=True,
            ))
    if registration.provider_type == 'nurse':
        nurse = NurseProfile.query.filter_by(user_id=registration.user_id).first()
        if nurse:
            nurse.is_active = decision == 'approved'
        elif decision == 'approved':
            details = registration.details or {}
            db.session.add(NurseProfile(
                user_id=registration.user_id,
                full_name=registration.legal_name or '',
                qualification=details.get('qualification') or 'غير محدد',
                license_number=registration.license_number
                or f'LIC-{registration.user_id}',
                credentials={'published': True}, is_active=True))
    from src.services.provider_approval import sync_published
    from src.services.provider_documents import mark_documents_reviewed
    sync_published(registration.user_id, registration.provider_type,
                   decision == 'approved')
    mark_documents_reviewed(
        registration.user_id, registration.provider_type,
        'needs_info' if decision == 'more_information' else decision,
        current_user.id, review_note)

    role = Role.query.filter_by(name=registration.provider_type).first()
    if not role:
        role = Role(name=registration.provider_type, label_ar=registration.provider_type)
        db.session.add(role)
        db.session.flush()
    user_role = UserRole.query.filter_by(
        user_id=registration.user_id, role_id=role.id
    ).first()
    if not user_role:
        user_role = UserRole(user_id=registration.user_id, role_id=role.id)
        db.session.add(user_role)
    user_role.status = (
        'ACTIVE' if decision == 'approved'
        else 'PENDING_APPROVAL' if decision == 'more_information'
        else 'REJECTED'
    )
    user_role.activated_at = datetime.utcnow() if decision == 'approved' else None
    role_request = ProfessionalRoleRequest.query.filter_by(
        user_id=registration.user_id,
        requested_role=registration.provider_type,
    ).order_by(ProfessionalRoleRequest.submitted_at.desc()).first()
    if role_request:
        role_request.status = (
            'APPROVED' if decision == 'approved'
            else 'MORE_INFORMATION' if decision == 'more_information'
            else 'REJECTED'
        )
        role_request.reviewed_at = datetime.utcnow()
        role_request.reviewed_by = current_user.id
        role_request.rejection_reason = registration.review_note if decision != 'approved' else None
    db.session.add(Notification(
        user_id=registration.user_id,
        title='تم تحديث طلب الدور المهني',
        message=(
            'تم اعتماد طلبك المهني.' if decision == 'approved'
            else f'مطلوب استكمال/إعادة رفع مستندات الاعتماد: {review_note}' if decision == 'more_information'
            else 'تم رفض طلبك المهني.'
        ),
        type='system',
    ))

    db.session.commit()
    _write_audit(
        current_user,
        f'provider_{decision}',
        f'تم {decision} طلب {registration.legal_name}',
        registration.id,
    )
    return jsonify(_provider_admin_dict(registration))


@admin_bp.route('/users', methods=['GET'])
@admin_only
def list_users(current_user):
    users = User.query.order_by(User.created_at.desc()).all()
    return jsonify([{
        **user.to_dict(),
        'provider': user.provider_registrations[0].to_dict() if user.provider_registrations else None,
    } for user in users])


@admin_bp.route('/users/<int:user_id>/status', methods=['PATCH'])
@admin_only
def update_user_status(current_user, user_id):
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({'message': 'المستخدم غير موجود'}), 404
    if user.id == current_user.id:
        return jsonify({'message': 'لا يمكن تعطيل حسابك الحالي'}), 400
    if user.user_type == 'super_admin' and current_user.user_type != 'super_admin':
        return jsonify({'message': 'لا يمكن للمدير العادي تعديل مالك النظام'}), 403
    data = request.get_json(silent=True) or {}
    if not isinstance(data.get('is_active'), bool):
        return jsonify({'message': 'قيمة حالة الحساب غير صالحة'}), 400
    user.is_active = data['is_active']
    db.session.commit()
    _write_audit(current_user, 'user_status_changed', f'تغيير حالة {user.email}', user.id)
    return jsonify(user.to_dict())


# ─── إدارة مستخدمي المدير العام ─────────────────────────────────────────────
# إنشاء/حذف/تغيير كلمة سر أي مستخدم: مدير عام فقط في الخادم. حساب
# admin@sahty.app نوعه admin وسجل admins عنده super_admin، لذا الاعتراف
# بالمدير العام يكون من النوع أو سجل الإدارة معًا.
ADMIN_CREATABLE_ROLES = {
    'patient': 'مريض',
    'doctor': 'طبيب',
    **PROVIDER_ROLES,
    'admin': 'مدير',
    'super_admin': 'مدير عام',
}


def _is_super_admin(user):
    if user.user_type == 'super_admin':
        return True
    admin = Admin.query.filter_by(user_id=user.id).first()
    return bool(admin and admin.is_active and (
        admin.is_super_admin or admin.admin_type == 'super_admin'))


def super_admin_only(f):
    @wraps(f)
    @token_required
    def decorated(current_user, *args, **kwargs):
        if not _is_super_admin(current_user):
            return jsonify({'message': 'هذه العملية متاحة للمدير العام فقط'}), 403
        return f(current_user, *args, **kwargs)
    return decorated


def _password_strength_error(password):
    if not isinstance(password, str) or len(password) < 10:
        return 'كلمة المرور يجب أن تكون 10 أحرف على الأقل'
    if not re.search(r'[A-Za-z]', password) or not re.search(r'\d', password):
        return 'كلمة المرور يجب أن تحتوي على حرف ورقم على الأقل'
    return None


def _generate_temporary_password():
    alphabet = string.ascii_letters + string.digits
    while True:
        value = ''.join(secrets.choice(alphabet) for _ in range(16))
        if re.search(r'[A-Za-z]', value) and re.search(r'\d', value):
            return value


def _normalize_phone(phone):
    digits = re.sub(r'\D', '', phone or '')
    if digits.startswith('20') and len(digits) == 12:
        digits = '0' + digits[2:]
    return digits


def _phone_in_use(phone):
    normalized = _normalize_phone(phone)
    if not normalized:
        return False
    candidates = []
    candidates += [row.phone for row in Patient.query.with_entities(Patient.phone).all()]
    candidates += [row.phone for row in Doctor.query.with_entities(Doctor.phone).all()]
    candidates += [row.phone for row in ProviderRegistration.query.with_entities(ProviderRegistration.phone).all()]
    candidates += [row.phone for row in Admin.query.with_entities(Admin.phone).all()]
    return any(_normalize_phone(value) == normalized for value in candidates)


def _split_name(name):
    parts = (name or '').strip().split()
    if not parts:
        return '', ''
    return parts[0], ' '.join(parts[1:]) or parts[0]


def _ensure_active_role(user_id, role_name):
    role = Role.query.filter_by(name=role_name).first()
    if not role:
        role = Role(name=role_name, label_ar=ADMIN_CREATABLE_ROLES.get(role_name, role_name))
        db.session.add(role)
        db.session.flush()
    user_role = UserRole.query.filter_by(user_id=user_id, role_id=role.id).first()
    if not user_role:
        user_role = UserRole(user_id=user_id, role_id=role.id)
        db.session.add(user_role)
    user_role.status = 'ACTIVE'
    user_role.activated_at = datetime.utcnow()


@admin_bp.route('/users', methods=['POST'])
@super_admin_only
def create_user_by_super_admin(current_user):
    data = request.get_json(silent=True) or {}
    name = str(data.get('name') or '').strip()
    email = str(data.get('email') or '').strip().lower()
    phone = str(data.get('phone') or '').strip()
    role_name = str(data.get('role') or data.get('user_type') or '').strip().lower()
    if not name:
        return jsonify({'message': 'اسم المستخدم مطلوب'}), 400
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]{2,}', email):
        return jsonify({'message': 'البريد الإلكتروني غير صالح'}), 400
    if role_name not in ADMIN_CREATABLE_ROLES:
        return jsonify({'message': 'الدور المطلوب غير موجود'}), 400
    if phone and len(_normalize_phone(phone)) < 8:
        return jsonify({'message': 'رقم الهاتف غير صالح'}), 400
    if User.query.filter(func.lower(User.email) == email).first():
        return jsonify({'message': 'البريد الإلكتروني مستخدم بالفعل'}), 409
    if phone and _phone_in_use(phone):
        return jsonify({'message': 'رقم الهاتف مستخدم بالفعل'}), 409

    generated = not data.get('password')
    password = _generate_temporary_password() if generated else data.get('password')
    error = _password_strength_error(password)
    if error:
        return jsonify({'message': error}), 400

    first_name, last_name = _split_name(name)
    base_username = re.sub(r'[^A-Za-z0-9_.-]', '', email.split('@')[0]) or 'user'
    username = base_username
    counter = 1
    while User.query.filter_by(username=username).first():
        username = f'{base_username}{counter}'
        counter += 1

    try:
        user = User(
            username=username,
            email=email,
            password_hash=generate_password_hash(password),
            user_type=role_name,
            is_active=True,
            must_change_password=True,
        )
        db.session.add(user)
        db.session.flush()

        # ملف مريض أساسي لكل حساب كما في التسجيل العام، حتى تعمل
        # الصفحات الشخصية بجانب الدور المعيّن مباشرة.
        db.session.add(Patient(
            user_id=user.id,
            first_name=first_name,
            last_name=last_name,
            email=email,
            phone=phone,
            date_of_birth=None, dob_needs_confirmation=True,
            gender='',
            national_id=f'admin-created-{user.id}',
        ))

        if role_name == 'doctor':
            db.session.add(Doctor(
                user_id=user.id,
                first_name=first_name,
                last_name=last_name,
                email=email,
                phone=phone,
                license_number=str(data.get('license_number') or f'ADMIN-{user.id}'),
                specialization=str(data.get('specialization') or ''),
                is_verified=True,
                is_active=True,
            ))
        if role_name == 'doctor' or role_name in PROVIDER_ROLES:
            db.session.add(ProviderRegistration(
                user_id=user.id,
                provider_type=role_name,
                legal_name=str(data.get('legal_name') or name),
                license_number=str(data.get('license_number') or ''),
                phone=phone,
                address=str(data.get('address') or ''),
                city=str(data.get('city') or ''),
                details={'created_by_super_admin': True},
                status='approved',
                reviewed_by=current_user.id,
                reviewed_at=datetime.utcnow(),
            ))
        if role_name == 'nurse':
            db.session.add(NurseProfile(
                user_id=user.id,
                full_name=name,
                qualification=str(data.get('qualification') or 'غير محدد'),
                license_number=str(data.get('license_number') or f'ADMIN-{user.id}'),
                is_active=True,
            ))
        if role_name in ('admin', 'super_admin'):
            db.session.add(Admin(
                user_id=user.id,
                first_name=first_name,
                last_name=last_name,
                phone=phone,
                email=email,
                admin_type=role_name,
                can_access_dashboard=True,
                can_manage_users=True,
                can_manage_doctors=True,
                can_manage_hospitals=True,
                can_manage_content=True,
                can_view_reports=True,
                can_manage_system_settings=role_name == 'super_admin',
                is_active=True,
                is_super_admin=role_name == 'super_admin',
            ))
        if role_name != 'patient':
            _ensure_active_role(user.id, role_name)

        _write_audit(
            current_user, 'admin_user_created',
            f'إنشاء مستخدم {email} بدور {role_name}',
            user.id, resource='users', commit=False,
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({'message': 'تعذر إنشاء المستخدم. راجع البيانات وحاول مرة أخرى.'}), 500

    response = {
        'message': 'تم إنشاء المستخدم وتعيين دوره مباشرة. سيُطلب منه تغيير كلمة السر المؤقتة عند أول دخول.',
        'user': {**user.to_dict(), 'name': name, 'phone': phone},
        'must_change_password': True,
    }
    if generated:
        # تظهر مرة واحدة في هذه الاستجابة فقط ولا تُحفظ أو تُسجل نصيًا.
        response['temporary_password'] = password
    return jsonify(response), 201


@admin_bp.route('/users/<int:user_id>/password', methods=['PATCH'])
@super_admin_only
def reset_user_password_by_super_admin(current_user, user_id):
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({'message': 'المستخدم غير موجود'}), 404
    data = request.get_json(silent=True) or {}
    password = data.get('new_password')
    if password != data.get('confirm_password'):
        return jsonify({'message': 'كلمتا المرور غير متطابقتين'}), 400
    error = _password_strength_error(password)
    if error:
        return jsonify({'message': error}), 400
    try:
        user.password_hash = generate_password_hash(password)
        user.must_change_password = user.id != current_user.id
        sessions = UserSession.query.filter(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
        )
        if user.id == current_user.id:
            from flask import g
            current_session = getattr(g, 'current_session', None)
            if current_session is not None:
                sessions = sessions.filter(UserSession.id != current_session.id)
        revoked = sessions.update({'revoked_at': datetime.utcnow()})
        _write_audit(
            current_user, 'admin_user_password_reset',
            f'تغيير كلمة سر {user.email} وإبطال {revoked} جلسة',
            user.id, resource='users', commit=False,
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({'message': 'تعذر تغيير كلمة المرور'}), 500
    return jsonify({
        'message': 'تم تغيير كلمة المرور وإبطال جلسات المستخدم القديمة. سيُطلب منه تغييرها عند أول دخول.',
        'revoked_sessions': revoked,
        'must_change_password': bool(user.must_change_password),
    })


def _deletion_impact(user):
    from src.models.appointment import Appointment
    from src.models.consultation import Consultation
    from src.models.lab_radiology import LabRequest, RadiologyRequest
    from src.models.medication import PharmacyOrder
    from src.models.prescription import Prescription

    patient = Patient.query.filter_by(user_id=user.id).first()
    doctor = Doctor.query.filter_by(user_id=user.id).first()
    counts = {
        'appointments': 0,
        'consultations': Consultation.query.filter(or_(
            Consultation.patient_id == user.id,
            Consultation.doctor_id == user.id,
        )).count(),
        'lab_requests': LabRequest.query.filter_by(requesting_user_id=user.id).count(),
        'radiology_requests': RadiologyRequest.query.filter_by(requesting_user_id=user.id).count(),
        'pharmacy_orders': 0,
        'prescriptions': Prescription.query.filter_by(pharmacy_user_id=user.id).count(),
        'notifications': Notification.query.filter_by(user_id=user.id).count(),
        'sessions': UserSession.query.filter_by(user_id=user.id).count(),
    }
    if patient:
        counts['appointments'] += Appointment.query.filter_by(patient_id=patient.id).count()
        counts['lab_requests'] += LabRequest.query.filter_by(patient_id=patient.id).count()
        counts['radiology_requests'] += RadiologyRequest.query.filter_by(patient_id=patient.id).count()
        counts['pharmacy_orders'] += PharmacyOrder.query.filter_by(patient_id=patient.id).count()
        counts['prescriptions'] += Prescription.query.filter_by(patient_id=patient.id).count()
    if doctor:
        counts['appointments'] += Appointment.query.filter_by(doctor_id=doctor.id).count()
        counts['prescriptions'] += Prescription.query.filter_by(doctor_id=doctor.id).count()
    counts['linked_records'] = sum(
        value for key, value in counts.items() if key not in ('sessions', 'notifications'))
    return counts


def _active_super_admin_count():
    ids = {row.id for row in User.query.filter_by(
        user_type='super_admin', is_active=True).all()}
    for admin in Admin.query.filter_by(is_active=True).all():
        if admin.is_super_admin or admin.admin_type == 'super_admin':
            user = db.session.get(User, admin.user_id)
            if user and user.is_active:
                ids.add(user.id)
    return len(ids)


@admin_bp.route('/users/<int:user_id>/deletion-impact', methods=['GET'])
@super_admin_only
def user_deletion_impact(current_user, user_id):
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({'message': 'المستخدم غير موجود'}), 404
    return jsonify({
        'user': user.to_dict(),
        'impact': _deletion_impact(user),
        'mode': 'anonymize',
        'warning': (
            'الحذف هنا يلغي الحساب ويخفي هوية صاحبه نهائيًا، مع إبقاء '
            'السجلات الطبية والطلبات والمواعيد المرتبطة من دون اسم أو '
            'بريد أو هاتف، حفاظًا على سلامة بيانات الطرف الآخر والسجل الطبي.'
        ),
    })


@admin_bp.route('/users/<int:user_id>', methods=['DELETE'])
@super_admin_only
def delete_user_by_super_admin(current_user, user_id):
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({'message': 'المستخدم غير موجود'}), 404
    if user.id == current_user.id:
        return jsonify({'message': 'لا يمكن حذف حسابك الحالي'}), 400
    if _is_super_admin(user) and _active_super_admin_count() <= 1:
        return jsonify({'message': 'لا يمكن حذف آخر مدير عام نشط'}), 400
    data = request.get_json(silent=True) or {}
    confirmation = str(data.get('confirmation') or '').strip()
    if confirmation not in ('حذف', user.email):
        return jsonify({'message': 'اكتب «حذف» أو بريد المستخدم للتأكيد'}), 400
    if data.get('acknowledge_linked_data') is not True:
        return jsonify({'message': 'أكّد أنك راجعت أثر الحذف على البيانات المرتبطة'}), 400

    impact = _deletion_impact(user)
    original_email = user.email
    try:
        from src.services.account_deletion import anonymize_account
        anonymize_account(user)
        _write_audit(
            current_user, 'admin_user_deleted',
            f'حذف وإخفاء هوية {original_email}؛ سجلات مرتبطة محفوظة: {impact["linked_records"]}',
            user.id, resource='users', commit=False,
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({'message': 'تعذر حذف الحساب الآن'}), 500
    return jsonify({
        'message': ('تم حذف الحساب وإخفاء هوية صاحبه نهائيًا، وأُلغي رمز QR '
                    'واشتراكات الإشعارات، مع إبقاء السجلات المرتبطة بطرف آخر '
                    'من دون بيانات تعريفية.'),
        'deleted_user_id': user.id,
        'mode': 'anonymize',
        'impact': impact,
    })



@admin_bp.route('/audit-logs', methods=['GET'])
@admin_only
def audit_logs(current_user):
    # الاحتفاظ 24 ساعة فقط: الحذف التلقائي عند كل قراءة للسجل.
    purge_expired_admin_audit_logs()
    db.session.commit()
    limit = min(max(int(request.args.get('limit', 100)), 1), 500)
    logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(limit).all()
    return jsonify([{
        'id': log.id,
        'user_id': log.user_id,
        'user_email': log.user_email,
        'user_type': log.user_type,
        'action': log.action,
        'resource': log.resource,
        'resource_id': log.resource_id,
        'description': log.description,
        'ip_address': log.ip_address,
        'created_at': (log.created_at.isoformat() + 'Z') if log.created_at else None,
    } for log in logs])


@admin_bp.route('/stats', methods=['GET'])
@admin_only
def stats(current_user):
    users_by_role = {
        role: User.query.filter_by(user_type=role).count()
        for role in ('patient', 'doctor', *PROVIDER_ROLES.keys(), 'admin', 'super_admin')
    }
    provider_counts = {
        provider_type: {
            'total': ProviderRegistration.query.filter_by(provider_type=provider_type).count(),
            'pending': ProviderRegistration.query.filter_by(provider_type=provider_type, status='pending').count(),
            'more_information': ProviderRegistration.query.filter_by(provider_type=provider_type, status='more_information').count(),
            'approved': ProviderRegistration.query.filter_by(provider_type=provider_type, status='approved').count(),
            'rejected': ProviderRegistration.query.filter_by(provider_type=provider_type, status='rejected').count(),
        }
        for provider_type in ('doctor', *PROVIDER_ROLES.keys())
    }
    return jsonify({
        'total_users': User.query.count(),
        'active_users': User.query.filter_by(is_active=True).count(),
        # تعريف واحد: بانتظار الاعتماد = pending + more_information
        # (نفس قائمة تبويب الاعتماد ونفس عدّ قاعدة البيانات).
        'pending_approvals': ProviderRegistration.query.filter(
            ProviderRegistration.status.in_(
                ('pending', 'more_information'))).count(),
        'approved_providers': ProviderRegistration.query.filter_by(
            status='approved').count(),
        'users_by_role': users_by_role,
        'providers': provider_counts,
    })

@admin_bp.route('/emergency-broadcast', methods=['POST'])
@admin_only
def emergency_broadcast(current_user):
    """Send an emergency push notification to every subscribed device.
    Requires VAPID_PRIVATE_KEY in the environment (set by the owner in Vercel)."""
    from src.models.push_subscription import PushSubscription

    data = request.get_json(silent=True) or {}
    title = (data.get('title') or 'تنبيه طوارئ — صحتي').strip()
    body = (data.get('body') or '').strip()
    url = (data.get('url') or '/emergency').strip()
    if not url.startswith('/') or url.startswith('//'):
        return jsonify({'message': 'رابط الإشعار يجب أن يكون صفحة داخل صحتي'}), 400
    if not body:
        return jsonify({'message': 'نص التنبيه مطلوب'}), 400
    private_key = os.environ.get('VAPID_PRIVATE_KEY', '').strip()
    if not private_key:
        return jsonify({'message': 'إشعارات الدفع غير مفعّلة بعد — أضف VAPID_PRIVATE_KEY في إعدادات الخادم'}), 503
    try:
        from pywebpush import webpush, WebPushException
    except ImportError:
        return jsonify({'message': 'مكتبة إشعارات الدفع غير مثبّتة بعد'}), 503
    subs = PushSubscription.query.all()
    sent = 0
    removed = 0
    for sub in subs:
        try:
            webpush(
                subscription_info={
                    'endpoint': sub.endpoint,
                    'keys': {'p256dh': sub.p256dh, 'auth': sub.auth},
                },
                data=json.dumps(
                    {'title': title, 'body': body, 'url': url,
                     'tag': f'sahty-broadcast-{int(datetime.utcnow().timestamp())}',
                     'sent_at': datetime.utcnow().isoformat() + 'Z'},
                    ensure_ascii=False,
                ),
                vapid_private_key=private_key,
                vapid_claims={'sub': 'mailto:saheaty@gmail.com'},
            )
            sent += 1
        except WebPushException as exc:
            if exc.response is not None and exc.response.status_code in (404, 410):
                db.session.delete(sub)
                removed += 1
        except Exception:
            pass
    db.session.commit()
    _write_audit(current_user, 'emergency_broadcast',
                 f'أرسل تنبيه طوارئ إلى {sent} جهاز (حذف {removed} اشتراك منتهي)')
    return jsonify({'success': True, 'sent': sent, 'removed_expired': removed,
                    'total': len(subs)}), 200


# ────────────────────────────────────────────
# إدارة أطباء الدليل: سعر الكشف وأيام التوفر
# (تفعيل الحقول فقط — القيم يملؤها الطبيب أو الأدمن، لا قيم افتراضية)
# ────────────────────────────────────────────

@admin_bp.route('/doctors', methods=['GET'])
@admin_only
def list_admin_doctors(current_user):
    """قائمة أطباء الدليل مع سعر الكشف وأيام التوفر الحالية."""
    doctors = Doctor.query.order_by(Doctor.id).all()
    result = []
    for doctor in doctors:
        availability = DoctorAvailability.query.filter_by(
            doctor_id=doctor.id, is_available=True).all()
        result.append({
            'id': doctor.id,
            'name': f'{doctor.first_name} {doctor.last_name}'.strip(),
            'specialization': doctor.specialization,
            'consultation_fee': doctor.consultation_fee,
            'is_verified': doctor.is_verified,
            'availability': [
                {'day_of_week': a.day_of_week,
                 'start_time': a.start_time.strftime('%H:%M') if a.start_time else None,
                 'end_time': a.end_time.strftime('%H:%M') if a.end_time else None}
                for a in availability
            ],
        })
    return jsonify({'doctors': result}), 200


@admin_bp.route('/doctors/<int:doctor_id>', methods=['PATCH'])
@admin_only
def update_admin_doctor(current_user, doctor_id):
    """تعديل سعر كشف طبيب (أو مسحه بإرسال null)."""
    doctor = Doctor.query.get(doctor_id)
    if not doctor:
        return jsonify({'message': 'الطبيب غير موجود'}), 404
    data = request.get_json() or {}
    if 'consultation_fee' in data:
        fee = data['consultation_fee']
        if fee is not None:
            try:
                fee = float(fee)
            except (TypeError, ValueError):
                return jsonify({'message': 'سعر الكشف يجب أن يكون رقمًا'}), 400
            if fee < 0:
                return jsonify({'message': 'سعر الكشف لا يمكن أن يكون سالبًا'}), 400
        doctor.consultation_fee = fee
    db.session.commit()
    _write_audit(current_user, 'doctor_fee_update',
                 f'عدّل سعر كشف الطبيب #{doctor.id}', resource_id=doctor.id)
    return jsonify({'success': True, 'id': doctor.id,
                    'consultation_fee': doctor.consultation_fee}), 200


@admin_bp.route('/doctors/<int:doctor_id>/availability', methods=['POST'])
@admin_only
def set_admin_doctor_availability(current_user, doctor_id):
    """استبدال أيام توفر طبيب بالكامل: [{day_of_week, start_time, end_time}]."""
    doctor = Doctor.query.get(doctor_id)
    if not doctor:
        return jsonify({'message': 'الطبيب غير موجود'}), 404
    data = request.get_json() or {}
    slots = data.get('availability', [])
    if not isinstance(slots, list):
        return jsonify({'message': 'يجب إرسال قائمة بأيام التوفر'}), 400
    parsed = []
    for slot in slots:
        try:
            day = int(slot['day_of_week'])
            start = dt_time.fromisoformat(slot['start_time'])
            end = dt_time.fromisoformat(slot['end_time'])
        except (KeyError, TypeError, ValueError):
            return jsonify({'message': 'صيغة يوم أو وقت غير صحيحة'}), 400
        if day < 0 or day > 6 or end <= start:
            return jsonify({'message': 'يوم أو وقت غير صالح'}), 400
        parsed.append((day, start, end))
    DoctorAvailability.query.filter_by(doctor_id=doctor.id).delete()
    for day, start, end in parsed:
        db.session.add(DoctorAvailability(
            doctor_id=doctor.id, day_of_week=day,
            start_time=start, end_time=end, is_available=True))
    db.session.commit()
    _write_audit(current_user, 'doctor_availability_update',
                 f'عدّل أيام توفر الطبيب #{doctor.id}', resource_id=doctor.id)
    return jsonify({'success': True, 'id': doctor.id,
                    'availability_count': len(parsed)}), 200


# ────────────────────────────────────────────
# لوحة إدارة المساعد الذكي (دفعة 2)
# حالة المحركات + إحصاء تشغيل/سلامة/حصص مجمع آخر 7 أيام.
# لا قيمة مفتاح، لا نص مستخدم، لا معرّفات أو عناوين ضيوف،
# و«غير مقاس» صراحة حيث لا بيانات مقاسة فعلياً.
# ────────────────────────────────────────────
@admin_bp.route('/ai/overview', methods=['GET'])
@admin_only
def ai_overview(current_user):
    from datetime import timedelta

    from sqlalchemy import case, func

    from src.models.ai_ops import AIModelRun, AISafetyEvent
    from src.models.ai_usage import AIDailyUsage
    from src.services.ai_orchestrator import (
        UNMEASURED, _registry_entries, ensure_ai_ops_tables)

    since = datetime.utcnow() - timedelta(days=7)
    try:
        ensure_ai_ops_tables()
        AIDailyUsage.__table__.create(db.engine, checkfirst=True)
    except Exception:
        db.session.rollback()

    # حالة المحركات من السجلّ: توفر المفتاح bool فقط — القيمة لا تخرج.
    engines = [{
        'provider': entry['provider'],
        'model': entry['model'],
        'kind': entry['kind'],
        'role': entry['role'],
        'capabilities': entry['capabilities'],
        'tasks': entry['tasks'],
        'key_env': entry['key_env'],
        'key_configured': bool(entry['available']),
        'status': entry['status'],
        'cost': UNMEASURED,
    } for entry in _registry_entries()]

    def _avg(value):
        return round(float(value), 1) if value is not None else UNMEASURED

    runs = {'measured': False, 'total': 0, 'success': 0, 'failure': 0,
            'success_rate': UNMEASURED, 'avg_latency_ms': UNMEASURED,
            'by_provider_task': [], 'error_codes': []}
    try:
        total, success, avg_latency = db.session.query(
            func.count(AIModelRun.id),
            func.sum(case((AIModelRun.success.is_(True), 1), else_=0)),
            func.avg(AIModelRun.latency_ms),
        ).filter(AIModelRun.created_at >= since).one()
        runs['total'] = int(total or 0)
        runs['success'] = int(success or 0)
        runs['failure'] = runs['total'] - runs['success']
        runs['measured'] = runs['total'] > 0
        if runs['total']:
            runs['success_rate'] = round(runs['success'] / runs['total'], 4)
            runs['avg_latency_ms'] = _avg(avg_latency)
        grouped = db.session.query(
            AIModelRun.provider, AIModelRun.task,
            func.count(AIModelRun.id),
            func.sum(case((AIModelRun.success.is_(True), 1), else_=0)),
            func.avg(AIModelRun.latency_ms),
            func.max(AIModelRun.created_at),
        ).filter(AIModelRun.created_at >= since).group_by(
            AIModelRun.provider, AIModelRun.task).all()
        runs['by_provider_task'] = [{
            'provider': provider or UNMEASURED,
            'task': task,
            'total': int(count or 0),
            'success': int(ok or 0),
            'failure': int(count or 0) - int(ok or 0),
            'avg_latency_ms': _avg(latency),
            'last_run_at': last.isoformat() if last else None,
        } for provider, task, count, ok, latency, last in grouped]
        runs['error_codes'] = [{
            'error_code': code, 'count': int(count or 0),
        } for code, count in db.session.query(
            AIModelRun.error_code, func.count(AIModelRun.id),
        ).filter(AIModelRun.created_at >= since,
                 AIModelRun.error_code.isnot(None),
        ).group_by(AIModelRun.error_code).all()]
    except Exception:
        db.session.rollback()

    safety = {'measured': False, 'total': 0,
              'by_type': {'emergency': 0, 'crisis': 0, 'dosage_refusal': 0}}
    try:
        for event_type, count in db.session.query(
            AISafetyEvent.event_type, func.count(AISafetyEvent.id),
        ).filter(AISafetyEvent.created_at >= since).group_by(
                AISafetyEvent.event_type).all():
            if event_type in safety['by_type']:
                safety['by_type'][event_type] = int(count or 0)
                safety['total'] += int(count or 0)
        safety['measured'] = safety['total'] > 0
    except Exception:
        db.session.rollback()

    # حصص مجمعة فقط: لا user_id ولا guest_key (عنوان IP) في الرد.
    quota = {'measured': False,
             'totals': {'chat': 0, 'image': 0, 'symptom': 0, 'mental': 0},
             'active_users': 0, 'guest_rows': 0, 'by_day': []}
    try:
        since_date = since.date()
        day_rows = db.session.query(
            AIDailyUsage.usage_date,
            func.sum(AIDailyUsage.chat_count),
            func.sum(AIDailyUsage.image_count),
            func.sum(AIDailyUsage.symptom_count),
            func.sum(AIDailyUsage.mental_count),
            func.count(func.distinct(AIDailyUsage.user_id)),
            func.sum(case((AIDailyUsage.guest_key.isnot(None), 1), else_=0)),
        ).filter(AIDailyUsage.usage_date >= since_date).group_by(
            AIDailyUsage.usage_date).order_by(AIDailyUsage.usage_date).all()
        for usage_date, chat, image, symptom, mental, users, guests in day_rows:
            day = {
                'date': usage_date.isoformat() if usage_date else None,
                'chat': int(chat or 0), 'image': int(image or 0),
                'symptom': int(symptom or 0), 'mental': int(mental or 0),
                'active_users': int(users or 0),
                'guest_rows': int(guests or 0),
            }
            quota['by_day'].append(day)
            for bucket in quota['totals']:
                quota['totals'][bucket] += day[bucket]
            quota['guest_rows'] += day['guest_rows']
        quota['active_users'] = int(db.session.query(
            func.count(func.distinct(AIDailyUsage.user_id)),
        ).filter(AIDailyUsage.usage_date >= since_date).scalar() or 0)
        quota['measured'] = bool(day_rows)
    except Exception:
        db.session.rollback()

    return jsonify({
        'success': True,
        'window_days': 7,
        'since': since.isoformat(),
        'generated_at': datetime.utcnow().isoformat(),
        'engines': engines,
        'runs': runs,
        'safety_events': safety,
        'quota_usage': quota,
        'note': ('أرقام مقاسة فعلياً من سجلات التشغيل آخر 7 أيام؛ '
                 '«غير مقاس» حيث لا بيانات. لا نصوص مستخدمين ولا '
                 'قيم مفاتيح في هذه اللوحة.'),
    })
