from flask import Blueprint, request, jsonify, g, current_app, has_request_context
from werkzeug.security import check_password_hash, generate_password_hash
from functools import wraps
import jwt
import datetime
import hashlib
import secrets
from sqlalchemy import func, text
import base64
import re
from src.models.user import db, User, UserSession
from src.models.patient import Patient
from src.models.doctor import Doctor
from src.models.admin import Admin, AuditLog
from src.models.provider import PROVIDER_ROLES, ProviderRegistration
from src.geo import parse_coords
from src.models.notification import Notification
from src.models.professional import (
    Role, UserRole, ProfessionalRoleRequest, NurseProfile,
)
from src.models.terms import (
    CURRENT_TERMS_VERSION, TERMS_REQUIRED_MESSAGE,
    TERMS_VERSION_MISMATCH_MESSAGE, current_terms_payload,
    is_current_terms_version, is_terms_exempt, record_acceptance,
    record_internal_acceptance, terms_required_for, terms_status_payload,
)
from src.services.account_kind import (
    directory_block_response, is_directory_account,
    is_directory_email)
import os
import json
import urllib.request
import urllib.error

auth_bp = Blueprint('auth', __name__)

# JWT Secret Key
JWT_SECRET = os.environ.get('JWT_SECRET', os.environ.get('SESSION_SECRET'))
if not JWT_SECRET:
    raise RuntimeError('SESSION_SECRET or JWT_SECRET must be configured before starting the API')
SESSION_TTL = datetime.timedelta(hours=24)
PUBLIC_ROLES = {'patient', 'doctor', *PROVIDER_ROLES.keys()}
ROLE_LABELS = {
    'patient': 'مستخدم',
    'doctor': 'طبيب',
    **PROVIDER_ROLES,
    'admin': 'مدير',
    'super_admin': 'مدير النظام',
}
ADMIN_ROLES = ('admin', 'super_admin')
# أدوار يبدّل إليها مدير المنصة كحساب دور كامل (طلب أحمد): مستخدم/طبيب/
# تمريض/مستشفى/معمل/مركز أشعة/بنك دم + الصيدلية القائمة. ليست معاينة:
# سجل دور خاص بالمدير نفسه بصلاحيات الدور، ولا انتحال لحساب شخص آخر.
ADMIN_SWITCH_ROLES = [
    'patient', 'doctor', 'nurse', 'hospital', 'lab',
    'radiology_center', 'blood_bank', 'pharmacy',
]


def active_roles(user):
    roles = ['patient']
    if user.user_type not in ('patient',) and user.user_type not in roles:
        roles.append(user.user_type)
    for user_role in UserRole.query.filter_by(user_id=user.id, status='ACTIVE').all():
        if user_role.role and user_role.role.name not in roles:
            roles.append(user_role.role.name)
    return roles


def switchable_roles(user):
    """Roles this account may switch its interface to.

    Platform admins may switch to every existing role as a full role
    account of their own; everyone else only their own active roles.
    """
    if user.user_type in ADMIN_ROLES:
        return [user.user_type, *ADMIN_SWITCH_ROLES]
    return active_roles(user)


def _profile_data(user, role=None):
    role = role or user.user_type
    if role == 'patient':
        patient = Patient.query.filter_by(user_id=user.id).first()
        if patient:
            data = patient.to_dict()
            data['profile_image_url'] = _get_profile_image(patient.id)
            return data
    elif role == 'doctor':
        doctor = Doctor.query.filter_by(user_id=user.id).first()
        if doctor:
            return doctor.to_dict()
    elif role in ADMIN_ROLES:
        admin = Admin.query.filter_by(user_id=user.id).first()
        if admin:
            return admin.to_dict()
    elif role == 'nurse':
        nurse = NurseProfile.query.filter_by(user_id=user.id).first()
        if nurse:
            return nurse.to_dict()
    elif role in PUBLIC_ROLES - {'patient', 'doctor'}:
        provider = ProviderRegistration.query.filter_by(
            user_id=user.id, provider_type=role).first()
        if provider:
            return provider.to_dict()
    return {}


def _deletion_pending_payload(user):
    try:
        from src.services.account_deletion import pending_deletion
        row = pending_deletion(user.id)
        return row.to_dict() if row else None
    except Exception:
        return None


def _user_payload(user, current_role=None, switched_role=None, profile_data=None):
    _terms = terms_status_payload(user)
    return {
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'user_type': current_role or user.user_type,
        'real_role': user.user_type,
        'is_role_switched': bool(switched_role),
        'switched_role': switched_role,
        # توافق خلفي لعملاء أقدم
        'is_role_preview': bool(switched_role),
        'preview_role': switched_role,
        'active_roles': active_roles(user),
        'switchable_roles': switchable_roles(user),
        'is_active': user.is_active,
        'must_change_password': bool(getattr(user, 'must_change_password', False)),
        'has_local_password': _has_local_password(user),
        'theme_preference': getattr(user, 'theme_preference', None),
        'voice_gender': getattr(user, 'voice_gender', None),
        'voice_speed': getattr(user, 'voice_speed', None),
        'assistant_name': getattr(user, 'assistant_name', None),
        'deletion_pending': _deletion_pending_payload(user),
        # موافقة الشروط (Phase 3): الواجهة تعرض شاشة الموافقة عند
        # required، والخادم يمنع الاستخدام العادي حتى تُسجل.
        'terms': _terms,
        'terms_required': _terms['required'],
        'last_login': user.last_login.isoformat() if user.last_login else None,
        'profile': _profile_data(user, current_role) if profile_data is None else profile_data,
    }


def _has_local_password(user):
    """False لحساب Google/Azure فقط (كلمة محلية عشوائية مجهولة).

    الحسابات القديمة قبل العمود: سجل تسجيل Supabase بمزوّد خارجي وبلا
    تعيين كلمة محلية لاحقًا يعني أنها بلا كلمة محلية معروفة.
    """
    if getattr(user, 'has_local_password', True) is False:
        return False
    try:
        external = AuditLog.query.filter_by(
            user_id=user.id, action='supabase_registration').all()
        if any('(google)' in (row.description or '')
               or '(azure)' in (row.description or '') for row in external):
            local_set = AuditLog.query.filter_by(
                user_id=user.id, action='local_password_set').first()
            return local_set is not None
    except Exception:
        db.session.rollback()
    return True


def _mark_local_password_set(user):
    user.has_local_password = True
    try:
        db.session.add(AuditLog(
            user_id=user.id, user_email=user.email,
            user_type=user.user_type, action='local_password_set',
            description='عيّن المستخدم كلمة مرور محلية',
            ip_address=request.remote_addr if has_request_context() else None,
            user_agent=(request.headers.get('User-Agent')
                        if has_request_context() else None),
        ))
    except Exception:
        pass


def _confirm_identity(user, data):
    """تحقق حذف/استعادة: كلمة محلية، أو كلمة تأكيد لحساب خارجي فقط."""
    data = data or {}
    password = data.get('password')
    if _has_local_password(user):
        return bool(password) and check_password_hash(
            user.password_hash, password)
    confirm = str(data.get('confirm_word') or '').strip().lower()
    return confirm in ('حذف', 'delete', 'استعادة', 'restore', 'تأكيد', 'confirm')


def _hash_token(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def _issue_session(user, selected_role=None, switched_role=None):
    """Create a signed token and a server-side session record.

    A switched-role session is only issued to a platform admin acting in a
    full role account of their own; re-validated on every request.
    """
    session_id = secrets.token_urlsafe(32)
    expires_at = datetime.datetime.utcnow() + SESSION_TTL
    token_payload = {
        'user_id': user.id,
        'email': user.email,
        'user_type': switched_role or selected_role or user.user_type,
        'jti': session_id,
        'exp': expires_at,
    }
    if switched_role:
        token_payload['switched_role'] = switched_role
        token_payload['real_role'] = user.user_type
    token = jwt.encode(token_payload, JWT_SECRET, algorithm='HS256')
    user_session = UserSession(
        user_id=user.id,
        jwt_id=session_id,
        token_hash=_hash_token(token),
        expires_at=expires_at,
        ip_address=request.remote_addr if has_request_context() else None,
        user_agent=request.headers.get('User-Agent') if has_request_context() else None,
    )
    db.session.add(user_session)
    return token, user_session

# ── بوابة الشروط (Phase 3) ───────────────────────────────────────────
# قدامى بلا موافقة على النسخة الحالية: جلسة مقيدة لا تصلح للاستخدام
# العادي حتى الموافقة الصريحة، مع السماح بقراءة الشروط والموافقة
# وتسجيل الخروج ومسارات أمان لازمة فقط. الإدارة والدليل لا يُقفلون.
_TERMS_GATE_ALLOWED = {
    ('GET', '/api/auth/terms/current'),
    ('GET', '/api/auth/terms/status'),
    ('POST', '/api/auth/terms/accept'),
    ('GET', '/api/auth/profile'),
    ('POST', '/api/auth/logout'),
    ('POST', '/api/auth/change-password'),
    ('POST', '/api/auth/account/restore'),
    ('GET', '/api/auth/account/deletion-status'),
    ('DELETE', '/api/auth/account'),
}


def _terms_required_response():
    return jsonify({
        'message': TERMS_REQUIRED_MESSAGE,
        'code': 'TERMS_REQUIRED',
        'terms_required': True,
        'terms_version': CURRENT_TERMS_VERSION,
        'terms': current_terms_payload(),
    }), 422


def _terms_version_error(value):
    """422 عربي إن غابت نسخة الشروط الحالية أو قَدُمت، وإلا None."""
    if is_current_terms_version(value):
        return None
    return jsonify({
        'message': (TERMS_REQUIRED_MESSAGE if not value
                    else TERMS_VERSION_MISMATCH_MESSAGE),
        'code': 'TERMS_REQUIRED',
        'terms_required': True,
        'terms_version': CURRENT_TERMS_VERSION,
        'terms': current_terms_payload(),
    }), 422


def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization')
        if not token:
            return jsonify({'message': 'Token مفقود'}), 401
        try:
            if token.startswith('Bearer '):
                token = token[7:]
            data = jwt.decode(token, JWT_SECRET, algorithms=['HS256'])
            current_user_id = data['user_id']
            current_user = db.session.get(User, current_user_id)
            current_session = UserSession.query.filter_by(
                token_hash=_hash_token(token),
                user_id=current_user_id,
            ).first()
            if not current_user or not current_session or not current_session.is_valid:
                return jsonify({'message': 'مستخدم غير صالح'}), 401
            if data.get('jti') != current_session.jwt_id:
                return jsonify({'message': 'جلسة غير صالحة'}), 401
            if not current_user.is_active:
                return jsonify({'message': 'الحساب غير مفعل'}), 401
            if is_directory_account(current_user):
                return directory_block_response()
            requested_role = data.get('user_type') or current_user.user_type
            switched_role = data.get('switched_role') or data.get('preview_role')
            # Never trust the role claim by itself: a switched-role claim
            # requires the account's real role to still be platform admin.
            if switched_role:
                if (
                    current_user.user_type not in ADMIN_ROLES
                    or switched_role not in ADMIN_SWITCH_ROLES
                    or requested_role != switched_role
                ):
                    return jsonify({'message': 'وضع تبديل الدور متاح لمدير المنصة فقط'}), 403
            elif requested_role not in active_roles(current_user):
                return jsonify({'message': 'الدور غير معتمد لحسابك'}), 403
            g.current_role = requested_role
            g.real_role = current_user.user_type
            g.switched_role = switched_role
            g.role_switched = bool(switched_role)
            g.switched_user_id = current_user.id if switched_role else None
            if switched_role:
                blocked = _switched_blocked_reason()
                if blocked:
                    return jsonify({'message': blocked}), 403
            # بوابة الشروط: لا استخدام عادي قبل موافقة النسخة الحالية.
            if terms_required_for(current_user) and (
                    request.method, request.path) not in _TERMS_GATE_ALLOWED:
                return _terms_required_response()
            if getattr(current_user, 'must_change_password', False):
                allowed_paths = {
                    '/api/auth/change-password',
                    '/api/auth/logout',
                    '/api/auth/profile',
                    '/api/auth/terms/accept',
                    '/api/auth/terms/status',
                    '/api/auth/terms/current',
                }
                if request.path not in allowed_paths:
                    return jsonify({
                        'message': 'غيّر كلمة السر المؤقتة أولًا قبل استخدام الحساب',
                        'must_change_password': True,
                    }), 403
            # حذف بمهلة: داشبورد وخدمات واقفة فورًا، دخول للاستعادة فقط
            _pending = _deletion_pending_payload(current_user)
            if _pending:
                _allowed = {
                    '/api/auth/profile', '/api/auth/logout',
                    '/api/auth/account/restore',
                    '/api/auth/account/deletion-status',
                    '/api/auth/terms/accept', '/api/auth/terms/status',
                    '/api/auth/terms/current',
                }
                if request.path not in _allowed:
                    return jsonify({
                        'message': 'حسابك في انتظار الحذف — استعد حسابك لمتابعة الاستخدام',
                        'account_pending_deletion': True,
                        'deletion': _pending,
                    }), 403
            current_session.last_seen_at = datetime.datetime.utcnow()
            g.current_session = current_session
        except jwt.ExpiredSignatureError:
            return jsonify({'message': 'انتهت صلاحية الجلسة'}), 401
        except jwt.InvalidTokenError:
            return jsonify({'message': 'Token غير صالح'}), 401
        return f(current_user, *args, **kwargs)
    return decorated

def optional_token(f):
    """Like token_required but passes None when no valid token provided."""
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization')
        current_user = None
        if token:
            try:
                if token.startswith('Bearer '):
                    token = token[7:]
                data = jwt.decode(token, JWT_SECRET, algorithms=['HS256'])
                user = db.session.get(User, data['user_id'])
                session = UserSession.query.filter_by(
                    token_hash=_hash_token(token), user_id=data['user_id']
                ).first()
                requested_role = data.get('user_type') or (user.user_type if user else None)
                switched_role = data.get('switched_role') or data.get('preview_role')
                switch_ok = (
                    user
                    and user.user_type in ADMIN_ROLES
                    and switched_role in ADMIN_SWITCH_ROLES
                    and requested_role == switched_role
                )
                if (
                    user
                    and session
                    and session.is_valid
                    and user.is_active
                    and (switch_ok if switched_role else requested_role in active_roles(user))
                    # بلا موافقة الشروط الحالية يُعامل كضيف في المسارات
                    # الاختيارية: لا ربط بملفه الطبي حتى يوافق.
                    and not is_directory_account(user)
                    and not terms_required_for(user)
                ):
                    current_user = user
                    g.current_role = requested_role
                    g.real_role = user.user_type
                    g.switched_role = switched_role
                    g.role_switched = bool(switched_role)
            except Exception:
                pass
        return f(current_user, *args, **kwargs)
    return decorated


def _switched_blocked_reason():
    """Only platform-administration surfaces require the admin role.

    In a switched role the admin acts with that role's full permissions
    (approve/reject/delete/change own password included); managing the
    platform itself (/api/admin, user management) requires switching back.
    """
    path = request.path
    if path.startswith('/api/admin/') or path == '/api/admin':
        return 'إجراءات إدارة المنصة متاحة من دور المدير فقط — ارجع لدور المدير أولًا'
    if path.startswith('/api/users'):
        return 'إدارة المستخدمين متاحة من دور المدير فقط — ارجع لدور المدير أولًا'
    return None

def is_platform_admin(user):
    """مدير منصة فعليًا الآن: دور إداري حقيقي ولسنا في وضع تبديل الدور.

    في وضع التبديل يعمل المدير بحساب الدور المبدَّل إليه كاملًا، فلا
    تُمنح له صلاحيات إدارة المنصة خارج /api/admin أيضًا (مستندات كل
    المرضى، استيراد الأدوية، إدارة المستشفيات...).
    """
    return bool(user) and user.user_type in ADMIN_ROLES and not getattr(
        g, 'role_switched', False)


def admin_required(f):
    @wraps(f)
    def decorated(current_user, *args, **kwargs):
        if getattr(g, 'current_role', current_user.user_type) not in ADMIN_ROLES:
            return jsonify({'message': 'غير مصرح لك بالوصول'}), 403
        return f(current_user, *args, **kwargs)
    return decorated


def role_required(*roles):
    """Restrict an endpoint to one or more user roles."""
    def decorator(f):
        @wraps(f)
        def decorated(current_user, *args, **kwargs):
            if getattr(g, 'current_role', current_user.user_type) not in roles:
                return jsonify({'message': 'غير مصرح لك بالوصول'}), 403
            return f(current_user, *args, **kwargs)
        return decorated
    return decorator

DISPOSABLE_EMAIL_DOMAINS = {
    'mailinator.com', 'tempmail.com', 'temp-mail.org', 'guerrillamail.com',
    '10minutemail.com', 'yopmail.com', 'throwawaymail.com', 'getnada.com',
    'maildrop.cc', 'dispostable.com', 'fakeinbox.com', 'sharklasers.com',
}
FAKE_PHONES = {'01000000000', '01012345678', '01234567890', '01111111111',
               '01000000001', '01999999999'}

def _valid_email(email):
    return bool(re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]{2,}', email or ''))

def _fake_phone(phone):
    digits = re.sub(r'\D', '', phone or '')
    if digits.startswith('20') and len(digits) == 12:
        digits = '0' + digits[2:]
    if not digits:
        return False
    if digits in FAKE_PHONES:
        return True
    # Egyptian mobile with all-identical subscriber digits, e.g. 01000000000
    return bool(re.fullmatch(r'01[0125](\d)\1{7}', digits))

def _supabase_signup(email, password, full_name):
    """Create the Supabase Auth user; Supabase sends the confirmation email.
    Returns (ok, error_message). Only called when Supabase env is configured."""
    supabase_url = (os.environ.get('SUPABASE_URL') or '').rstrip('/')
    anon_key = os.environ.get('SUPABASE_ANON_KEY') or ''
    if not supabase_url or not anon_key:
        return None, None
    payload = json.dumps({
        'email': email, 'password': password,
        'data': {'full_name': full_name},
    }).encode('utf-8')
    req = urllib.request.Request(
        f'{supabase_url}/auth/v1/signup', data=payload, method='POST',
        headers={'apikey': anon_key, 'Content-Type': 'application/json'},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = json.loads(resp.read().decode('utf-8') or '{}')
        # With Confirm email ON, signup returns the user without a session
        # until the emailed link is clicked.
        return True, None
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode('utf-8') or '{}')
        except Exception:
            detail = {}
        msg = str(detail.get('msg') or detail.get('message') or '')
        if 'already registered' in msg or 'already exists' in msg:
            return False, 'البريد الإلكتروني مستخدم بالفعل'
        if exc.code == 429 or 'rate limit' in msg.lower():
            return False, 'وصلنا لحد رسائل التأكيد المجاني مؤقتًا. حاول بعد شوية.'
        return False, 'تعذر إرسال رسالة تأكيد البريد. تأكد من البريد وحاول مرة أخرى.'
    except Exception:
        current_app.logger.exception('Supabase signup failed')
        return False, 'تعذر إرسال رسالة تأكيد البريد الآن. حاول مرة أخرى.'

def _facility_coords_from(data):
    """إحداثيات منشأة اختيارية: (coords|None, accuracy|None, error|None).

    غيابها مقبول (تُحدد لاحقًا من اللوحة)، وحضورها ناقصًا أو خارج مصر
    مرفوض حتى لا تُحفظ نقطة خاطئة تُرتب المنشأة في مدينة أخرى.
    """
    lat = data.get('latitude', data.get('lat'))
    lng = data.get('longitude', data.get('lng'))
    if lat in (None, '') and lng in (None, ''):
        return None, None, None
    coords = parse_coords(lat, lng)
    if not coords:
        return None, None, 'إحداثيات موقع المنشأة غير صالحة أو خارج مصر — حدّد موقعك الحالي داخل المنشأة أو راجع الأرقام.'
    accuracy = data.get('location_accuracy_m', data.get('accuracy_m'))
    try:
        accuracy = float(accuracy) if accuracy not in (None, '') else None
    except (TypeError, ValueError):
        accuracy = None
    if accuracy is not None and not (0 <= accuracy <= 100000):
        accuracy = None
    return coords, accuracy, None


def _apply_facility_coords(provider, coords, accuracy):
    provider.latitude, provider.longitude = coords
    provider.location_accuracy_m = accuracy
    provider.location_updated_at = datetime.datetime.utcnow()
    # نسخة في details لتوافق قارئات أقدم (اختيار الصيدلية الأقرب).
    details = dict(provider.details or {})
    details['latitude'], details['longitude'] = coords
    provider.details = details


@auth_bp.route('/register', methods=['POST'])
def register():
    try:
        # تسجيل مهني يصل multipart بالمستندات الإلزامية؛ المريض JSON كما كان.
        if request.files or request.form:
            data = request.form.to_dict()
        else:
            data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({'message': 'بيانات الطلب يجب أن تكون JSON صحيحة'}), 400
        required_fields = ['email', 'password', 'user_type', 'first_name', 'last_name']
        for field in required_fields:
            if field not in data:
                return jsonify({'message': f'حقل {field} مطلوب'}), 400
        if not all(isinstance(data.get(field), str) for field in ('email', 'password', 'user_type', 'first_name', 'last_name')):
            return jsonify({'message': 'حقول التسجيل النصية غير صالحة'}), 400
        user_type = data['user_type'].strip().lower()
        email = data['email'].strip().lower()
        if not _valid_email(email):
            return jsonify({'message': 'البريد الإلكتروني غير صالح'}), 400
        if is_directory_email(email):
            return directory_block_response()
        if email.rsplit('@', 1)[-1] in DISPOSABLE_EMAIL_DOMAINS:
            return jsonify({'message': 'استخدم بريدًا إلكترونيًا حقيقيًا تقدر تفتحه، لأننا هنبعتلك رابط تأكيد عليه'}), 400
        if _fake_phone(data.get('phone')):
            return jsonify({'message': 'رقم الهاتف شكله غير حقيقي. اكتب رقمك الصحيح.'}), 400
        if user_type not in PUBLIC_ROLES:
            return jsonify({'message': 'نوع الحساب المطلوب غير متاح للتسجيل العام'}), 400
        if len(data['password']) < 8:
            return jsonify({'message': 'كلمة المرور يجب أن تكون 8 أحرف على الأقل'}), 400
        if user_type != 'patient':
            # الطبيب والتمريض: لا رقم ترخيص يدوي — مستند الترخيص
            # المرفوع هو الاعتماد. المرافق تبقى برقم ترخيص مكتوب.
            for field in ('legal_name', 'license_number', 'address', 'city'):
                if user_type in ('doctor', 'nurse') and field == 'license_number':
                    continue
                if user_type != 'nurse' and not data.get(field):
                    return jsonify({'message': f'حقل {field} مطلوب للحساب المهني'}), 400
        from src.services.age import parse_dob
        dob_value, dob_error = parse_dob(data.get('date_of_birth'))
        if dob_error:
            return jsonify({'message': dob_error}), 400
        facility_coords, facility_accuracy, coords_error = _facility_coords_from(data)
        if coords_error:
            return jsonify({'message': coords_error}), 400
        if User.query.filter_by(email=email).first():
            return jsonify({'message': 'البريد الإلكتروني مستخدم بالفعل'}), 400
        # موافقة شروط صريحة بالنسخة الحالية (Phase 3) قبل أي إنشاء
        # حساب أو إرسال تأكيد: غيابها/قدمها = 422 ولا حساب ولا جلسة.
        _terms_error = _terms_version_error(data.get('terms_version'))
        if _terms_error:
            return _terms_error
        # مستندات إلزامية لكل مقدّم (بند 4): ترخيص + وجه/ظهر بطاقة،
        # JPG/PNG/PDF حتى 5MB — تُتحقق قبل إنشاء أي حساب (400 صريح).
        provider_documents = None
        if user_type != 'patient':
            from src.services.provider_documents import (
                ProviderDocumentError, read_document_files)
            from src.services.storage_service import get_storage_service
            try:
                provider_documents = read_document_files(request.files)
            except ProviderDocumentError as exc:
                return jsonify({'message': exc.message}), exc.status
            if not get_storage_service().is_configured:
                return jsonify({'message': (
                    'تخزين المستندات الخاص غير مهيأ حاليًا — لم يُنشأ '
                    'الحساب. حاول لاحقًا أو تواصل مع الإدارة.')}), 503
        # Auto-generate a unique username — never fail the user over a collision
        base = (data.get('username') or email.split('@')[0]).strip() or 'user'
        username = base
        counter = 1
        while User.query.filter_by(username=username).first():
            username = f"{base}{counter}"
            counter += 1
        confirmation_required = bool(
            (os.environ.get('SUPABASE_URL') or '') and (os.environ.get('SUPABASE_ANON_KEY') or ''))
        if confirmation_required:
            ok, error = _supabase_signup(
                email, data['password'],
                f"{data['first_name']} {data['last_name']}")
            if not ok:
                return jsonify({'message': error}), 400
        hashed_password = generate_password_hash(data['password'])
        new_user = User(
            username=username,
            email=email,
            password_hash=hashed_password,
            # Every person gets a patient account. Professional roles are
            # stored separately and become active only after approval.
            user_type='patient',
            # Inactive until the emailed confirmation link is clicked;
            # the Supabase login exchange activates the account then.
            is_active=not confirmation_required,
        )
        db.session.add(new_user)
        db.session.flush()
        patient = Patient(
            user_id=new_user.id,
            first_name=data['first_name'],
            last_name=data['last_name'],
            email=email,
            phone=data.get('phone', ''),
            date_of_birth=dob_value,
            dob_needs_confirmation=dob_value is None,
            gender=data.get('gender', ''),
            national_id=data.get('national_id', str(new_user.id))
        )
        db.session.add(patient)
        # سجل الموافقة الصريحة بنفس معاملة إنشاء الحساب.
        record_acceptance(
            new_user,
            'provider' if user_type != 'patient' else 'register',
            ip_address=request.remote_addr,
            user_agent=request.headers.get('User-Agent'))
        if user_type == 'doctor':
            doctor = Doctor(
                user_id=new_user.id,
                first_name=data['first_name'],
                last_name=data['last_name'],
                email=email,
                phone=data.get('phone', ''),
                license_number=None,  # Phase 4: بالمستند، بلا رقم وهمي
                specialization=data.get('specialization', ''),
                # قبل اعتماد الإدارة: مخفي من الدليل والحجز تمامًا.
                is_verified=False, is_active=False,
            )
            db.session.add(doctor)
        if user_type != 'patient':
            provider = ProviderRegistration(
                user_id=new_user.id,
                provider_type=user_type,
                legal_name=data.get('legal_name') or f'{data["first_name"]} {data["last_name"]}',
                license_number=(None if user_type in ('doctor', 'nurse')
                                else data.get('license_number')),
                phone=data.get('phone', ''),
                address=data.get('address', ''),
                city=data.get('city', ''),
                details={
                    'first_name': data['first_name'],
                    'last_name': data['last_name'],
                    'specialization': data.get('specialization'),
                    'website': data.get('website'),
                    'services': data.get('services'),
                    # المستندات في B2 الخاص + جدول مراجع، لا base64 هنا.
                    'documents_required': True,
                    'published': False,
                },
            )
            if facility_coords:
                _apply_facility_coords(provider, facility_coords, facility_accuracy)
            db.session.add(provider)
            role = Role.query.filter_by(name=user_type).first()
            if not role:
                role = Role(name=user_type, label_ar=ROLE_LABELS.get(user_type, user_type))
                db.session.add(role)
                db.session.flush()
            db.session.add(UserRole(
                user_id=new_user.id, role_id=role.id, status='PENDING_APPROVAL'
            ))
            role_request = ProfessionalRoleRequest(
                user_id=new_user.id,
                requested_role=user_type,
                credentials={
                    'full_name': f'{data["first_name"]} {data["last_name"]}',
                    **({} if user_type in ('doctor', 'nurse') else
                       {'license_number': data.get('license_number')}),
                    'specialization': data.get('specialization'),
                    'qualification': data.get('qualification'),
                },
                documents={'provider_documents': True},
            )
            db.session.add(role_request)
            if user_type == 'nurse':
                db.session.add(NurseProfile(
                    user_id=new_user.id,
                    full_name=f'{data["first_name"]} {data["last_name"]}',
                    qualification=data.get('qualification') or 'غير محدد',
                    license_number=None,  # Phase 4
                    credentials={'published': False},
                ))
            # رفع المستندات للخاص وربطها بالطلب قبل أي commit.
            db.session.flush()
            from src.services.provider_documents import (
                ProviderDocumentError, store_documents)
            try:
                store_documents(
                    new_user.id, user_type, provider_documents,
                    registration=provider, role_request=role_request)
            except ProviderDocumentError as exc:
                db.session.rollback()
                return jsonify({'message': exc.message}), exc.status
        db.session.commit()
        # رقم الحساب الجديد مسجل لفرد عائلة؟ طلب ربط بموافقة صاحبه.
        try:
            from src.services.family_link import request_links_for_new_account
            request_links_for_new_account(new_user, patient)
        except Exception:
            pass
        try:
            audit_log = AuditLog(
                user_id=new_user.id,
                user_email=new_user.email,
                user_type=new_user.user_type,
                action='user_registration',
                description=f'تسجيل مستخدم جديد: {data["first_name"]} {data["last_name"]}',
                new_values={
                    'user_type': user_type,
                    **({} if user_type in ('doctor', 'nurse') else
                       {'license_number': data.get('license_number')}),
                    'legal_name': data.get('legal_name'),
                } if user_type != 'patient' else None,
                ip_address=request.remote_addr,
                user_agent=request.headers.get('User-Agent')
            )
            db.session.add(audit_log)
            db.session.commit()
        except Exception:
            pass
        response_data = {
            'message': (
                'تم استلام طلبك بنجاح، وستتمكن من تسجيل الدخول بعد اعتماد الإدارة '
                f'لحساب {ROLE_LABELS[user_type]}'
            ) if user_type != 'patient' else 'تم التسجيل بنجاح',
            'user_id': new_user.id,
            'user_type': new_user.user_type,
            'pending_review': user_type != 'patient',
            'terms_version': CURRENT_TERMS_VERSION,
            'terms_required': False,
        }
        if confirmation_required:
            response_data['needs_confirmation'] = True
            response_data['message'] = (
                'أرسلنا رسالة تأكيد إلى بريدك الإلكتروني. افتحها واضغط رابط '
                'التأكيد، وبعدها سجّل الدخول بنفس البريد وكلمة المرور.')
            return jsonify(response_data), 201
        response_data['token'], _ = _issue_session(new_user, selected_role='patient')
        db.session.commit()
        response_data['user'] = {
            'id': new_user.id,
            'username': new_user.username,
            'email': new_user.email,
            'user_type': 'patient',
            'is_active': new_user.is_active,
            'terms': terms_status_payload(new_user),
            'terms_required': False,
            'profile': Patient.query.filter_by(user_id=new_user.id).first().to_dict(),
        }
        return jsonify({
            **response_data
        }), 201
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Registration failed')
        return jsonify({'message': 'تعذر إتمام التسجيل'}), 500

@auth_bp.route('/terms/current', methods=['GET'])
def terms_current():
    """النسخة الحالية الواحدة للشروط — مصدر الحقيقة للواجهة."""
    return jsonify({'terms': current_terms_payload()}), 200


@auth_bp.route('/terms/status', methods=['GET'])
@token_required
def terms_status(current_user):
    return jsonify({
        'terms': terms_status_payload(current_user),
        'terms_required': terms_required_for(current_user),
    }), 200


@auth_bp.route('/terms/accept', methods=['POST'])
@token_required
def terms_accept(current_user):
    """موافقة صريحة على النسخة الحالية — تُسجل مرة واحدة لكل نسخة."""
    data = request.get_json(silent=True) or {}
    _terms_error = _terms_version_error(data.get('terms_version'))
    if _terms_error:
        return _terms_error
    if is_terms_exempt(current_user):
        row = record_internal_acceptance(current_user)
        source = 'admin_directory_internal'
    else:
        source = data.get('source')
        if source not in ('legacy_prompt', 'google', 'provider'):
            source = 'legacy_prompt'
        row = record_acceptance(
            current_user, source,
            ip_address=request.remote_addr,
            user_agent=request.headers.get('User-Agent'))
    db.session.commit()
    return jsonify({
        'message': 'تم تسجيل موافقتك على شروط الاستخدام وسياسة الخصوصية',
        'acceptance': row.to_dict() if row else None,
        'terms': terms_status_payload(current_user),
        'terms_required': False,
        'user': _user_payload(current_user),
    }), 200


@auth_bp.route('/resend-confirmation', methods=['POST'])
def resend_confirmation():
    data = request.get_json(silent=True) or {}
    email = (data.get('email') or '').strip().lower()
    if not _valid_email(email):
        return jsonify({'message': 'البريد الإلكتروني غير صالح'}), 400
    supabase_url = (os.environ.get('SUPABASE_URL') or '').rstrip('/')
    anon_key = os.environ.get('SUPABASE_ANON_KEY') or ''
    if not supabase_url or not anon_key:
        return jsonify({'message': 'تأكيد البريد غير مفعّل بعد'}), 503
    payload = json.dumps({'type': 'signup', 'email': email}).encode('utf-8')
    req = urllib.request.Request(
        f'{supabase_url}/auth/v1/resend', data=payload, method='POST',
        headers={'apikey': anon_key, 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=15):
            pass
    except Exception:
        pass  # never reveal whether the address exists
    return jsonify({'message': 'لو البريد مسجل ولسه ما اتأكدش، هتوصلك رسالة تأكيد جديدة.'}), 200


@auth_bp.route('/account', methods=['DELETE'])
@token_required
def delete_own_account(current_user):
    """طلب حذف بمهلة 30 يومًا: إيقاف فوري واستعادة ممكنة قبل النهائي."""
    if current_user.user_type in ('admin', 'super_admin'):
        return jsonify({'message': 'حساب الإدارة لا يُحذف من هنا'}), 403
    data = request.get_json(silent=True) or {}
    if not _confirm_identity(current_user, data):
        return jsonify({'message': 'كلمة المرور أو كلمة التأكيد غير صحيحة'}), 401
    try:
        from src.services.account_deletion import request_account_deletion
        row = request_account_deletion(current_user)
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Account deletion request failed')
        return jsonify({'message': 'تعذر تسجيل طلب الحذف الآن. تواصل معنا على saheaty@gmail.com'}), 500
    return jsonify({
        'message': ('سُجل طلب حذف حسابك. توقفت الخدمات فورًا، ويمكنك الدخول '
                    'واستعادة حسابك خلال 30 يومًا؛ بعدها يُحذف نهائيًا.'),
        'deletion': row.to_dict(),
    }), 200


@auth_bp.route('/account/deletion-status', methods=['GET'])
@token_required
def account_deletion_status(current_user):
    return jsonify({'deletion': _deletion_pending_payload(current_user)})


@auth_bp.route('/account/restore', methods=['POST'])
@token_required
def restore_own_account(current_user):
    """استعادة بعد تحقق كلمة المرور وموافقة صريحة."""
    data = request.get_json(silent=True) or {}
    if data.get('confirm') is not True:
        return jsonify({'message': 'وافق على استعادة الحساب أولًا'}), 400
    if not _confirm_identity(current_user, data):
        return jsonify({'message': 'كلمة المرور أو كلمة التأكيد غير صحيحة'}), 401
    from src.services.account_deletion import restore_account
    row = restore_account(current_user)
    if row is None:
        return jsonify({'message': 'لا يوجد طلب حذف معلق لاستعادته'}), 404
    db.session.commit()
    return jsonify({'message': 'استُعيد حسابك وأُلغي طلب الحذف — كل شيء كما كان',
                    'user': _user_payload(current_user)}), 200


@auth_bp.route('/login', methods=['POST'])
def login():
    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({'message': 'بيانات الطلب يجب أن تكون JSON صحيحة'}), 400
        identifier = data.get('identifier') or data.get('email')
        password = data.get('password')
        if not isinstance(identifier, str) or not identifier.strip() or not isinstance(password, str) or not password:
            return jsonify({'message': 'اسم المستخدم أو الهاتف أو البريد الإلكتروني وكلمة المرور مطلوبة'}), 400
        user = User.query.filter(
            (func.lower(User.email) == identifier.strip().lower()) |
            (User.username == identifier)
        ).first()
        if not user:
            patient = Patient.query.filter_by(phone=identifier).first()
            doctor = Doctor.query.filter_by(phone=identifier).first()
            related = patient or doctor
            user = User.query.get(related.user_id) if related else None
        if not user or not check_password_hash(user.password_hash, password):
            return jsonify({'message': 'بيانات الدخول غير صحيحة'}), 401
        if is_directory_account(user):
            record_internal_acceptance(user)
            db.session.commit()
            return directory_block_response()
        if not user.is_active:
            if user.user_type in PUBLIC_ROLES - {'patient'}:
                provider = ProviderRegistration.query.filter_by(user_id=user.id).first()
                status = provider.status if provider else 'pending'
                return jsonify({
                    'message': 'الحساب بانتظار اعتماد الإدارة قبل تسجيل الدخول',
                    'pending_review': True,
                    'provider_status': status,
                }), 403
            return jsonify({
                'message': 'أكّد بريدك الإلكتروني من رسالة التأكيد أولًا، ثم سجّل الدخول',
                'needs_confirmation': True,
            }), 403
        requested_role = data.get('role') or user.user_type
        if requested_role not in active_roles(user):
            requested_role = 'patient'
        # إدارة/دليل: رضا داخلي مسجل ولا قفل. غيرهم: جلسة مقيدة
        # ببوابة الشروط حتى الموافقة (لا إغلاق فوري للقدامى).
        record_internal_acceptance(user)
        token, _ = _issue_session(user, selected_role=requested_role)
        user.last_login = datetime.datetime.utcnow()
        user.login_count = (user.login_count or 0) + 1
        if user.user_type in ['admin', 'super_admin']:
            admin = Admin.query.filter_by(user_id=user.id).first()
            if admin:
                admin.last_login = datetime.datetime.utcnow()
                admin.login_count = (admin.login_count or 0) + 1
        db.session.commit()
        profile_data = {}
        if user.user_type == 'patient':
            patient = Patient.query.filter_by(user_id=user.id).first()
            if patient:
                profile_data = patient.to_dict()
        elif user.user_type == 'doctor':
            doctor = Doctor.query.filter_by(user_id=user.id).first()
            if doctor:
                profile_data = doctor.to_dict()
        elif user.user_type in ['admin', 'super_admin']:
            admin = Admin.query.filter_by(user_id=user.id).first()
            if admin:
                profile_data = admin.to_dict()
        elif user.user_type in PUBLIC_ROLES - {'patient', 'doctor'}:
            provider = ProviderRegistration.query.filter_by(user_id=user.id).first()
            if provider:
                profile_data = provider.to_dict()
        return jsonify({
            'message': 'تم تسجيل الدخول بنجاح',
            'token': token,
            'user': _user_payload(user, current_role=requested_role, profile_data=profile_data),
        }), 200
    except Exception:
        current_app.logger.exception('Login failed')
        return jsonify({'message': 'تعذر إتمام تسجيل الدخول'}), 500

# ── تسجيل الدخول عبر Supabase Auth (جوجل / ميكروسوفت / بريد إلكتروني) ──────
# الواجهة تحصل على access token من Supabase Auth ثم ترسله هنا. الخادم يتحقق
# منه مباشرة من Supabase (/auth/v1/user) — لا حاجة لسر JWT — ثم يربطه بحساب
# في جدول users الحالي ويصدر جلسة التطبيق المعتادة (_issue_session).
# قواعد الربط:
#   * بريد موجود لحساب مريض عادي  → تسجيل دخول على نفس الحساب.
#   * بريد جديد                   → إنشاء حساب مريض جديد.
#   * حساب مهني أو إداري (طبيب/مستشفى/صيدلية/معمل/أشعة/تمريض/بنك دم/مدير)
#     → رفض: هذه الحسابات تدخل بكلمة المرور فقط ولا تُربط أبدًا بـ OAuth.
SUPABASE_AUTH_PROVIDERS = {'google', 'azure', 'email'}


def _supabase_user(access_token):
    """Verify a Supabase access token and return its user payload, or None."""
    supabase_url = (os.environ.get('SUPABASE_URL') or '').rstrip('/')
    anon_key = os.environ.get('SUPABASE_ANON_KEY') or ''
    if not supabase_url or not anon_key:
        return None, 'not_configured'
    req = urllib.request.Request(
        f'{supabase_url}/auth/v1/user',
        headers={
            'apikey': anon_key,
            'Authorization': f'Bearer {access_token}',
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode('utf-8')), None
    except urllib.error.HTTPError:
        return None, 'invalid_token'
    except Exception:
        current_app.logger.exception('Supabase token verification failed')
        return None, 'unavailable'


def _is_privileged(user):
    """True for admin/professional accounts, which must never link via OAuth."""
    if user.user_type != 'patient':
        return True
    if set(active_roles(user)) - {'patient'}:
        return True
    return Admin.query.filter_by(user_id=user.id).first() is not None


@auth_bp.route('/supabase', methods=['POST'])
def supabase_login():
    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({'message': 'بيانات الطلب يجب أن تكون JSON صحيحة'}), 400
        access_token = data.get('access_token')
        if not isinstance(access_token, str) or not access_token.strip():
            return jsonify({'message': 'رمز الدخول مفقود'}), 400

        supa_user, error = _supabase_user(access_token.strip())
        if error == 'not_configured':
            return jsonify({'message': 'تسجيل الدخول بجوجل وميكروسوفت غير مفعّل بعد'}), 503
        if error == 'unavailable':
            return jsonify({'message': 'تعذر التحقق من حسابك الآن، حاول مرة أخرى'}), 502
        if error or not isinstance(supa_user, dict):
            return jsonify({'message': 'انتهت صلاحية جلسة الدخول، حاول مرة أخرى'}), 401

        email = (supa_user.get('email') or '').strip().lower()
        if not email or '@' not in email:
            return jsonify({'message': 'لم نتمكن من قراءة البريد الإلكتروني من حسابك'}), 401
        # Google/Microsoft verify the email; Supabase email sign-ups must
        # confirm theirs. Never link an unconfirmed address to an account.
        if not supa_user.get('email_confirmed_at'):
            return jsonify({
                'message': 'أكّد بريدك الإلكتروني من الرسالة التي وصلتك أولًا، ثم سجّل الدخول'
            }), 403
        provider = ((supa_user.get('app_metadata') or {}).get('provider') or '').lower()
        if provider and provider not in SUPABASE_AUTH_PROVIDERS:
            return jsonify({'message': 'طريقة الدخول هذه غير متاحة'}), 403

        user = User.query.filter(func.lower(User.email) == email).first()
        is_new = False
        if is_directory_email(email) or (
                user is not None and is_directory_account(user)):
            return directory_block_response()
        if user is not None:
            if _is_privileged(user):
                return jsonify({
                    'message': (
                        'هذا البريد مرتبط بحساب مهني أو إداري في صحتي، '
                        'وهذه الحسابات تسجّل الدخول بكلمة المرور فقط. '
                        'استخدم نموذج تسجيل الدخول العادي.'
                    )
                }), 403
            if not user.is_active:
                # Email just proved confirmed through Supabase: activate.
                user.is_active = True
            # قديم بلا موافقة النسخة الحالية: إن أرسلها صراحة تُسجل
            # الآن، وإلا جلسة مقيدة ببوابة الشروط حتى يوافق.
            if is_current_terms_version(data.get('terms_version')):
                record_acceptance(
                    user,
                    'google' if provider in ('google', 'azure')
                    else 'legacy_prompt',
                    ip_address=request.remote_addr,
                    user_agent=request.headers.get('User-Agent'))
        else:
            # حساب جديد عبر جوجل/Supabase: بلا نسخة شروط حالية لا
            # حساب ولا جلسة — 422 عربي، والواجهة تعرض الموافقة ثم
            # تعيد الإرسال بنفس رمز الدخول والنسخة.
            _terms_error = _terms_version_error(data.get('terms_version'))
            if _terms_error:
                return _terms_error
            metadata = supa_user.get('user_metadata') or {}
            full_name = (
                metadata.get('full_name') or metadata.get('name') or ''
            ).strip()
            name_parts = full_name.split(None, 1)
            first_name = name_parts[0] if name_parts else email.split('@')[0]
            last_name = name_parts[1] if len(name_parts) > 1 else ''
            base = email.split('@')[0].strip() or 'user'
            username = base
            counter = 1
            while User.query.filter_by(username=username).first():
                username = f'{base}{counter}'
                counter += 1
            user = User(
                username=username,
                email=email,
                # Random unusable password: this account signs in through
                # Supabase Auth. The column is NOT NULL, so it cannot be empty.
                password_hash=generate_password_hash(secrets.token_urlsafe(32)),
                has_local_password=(provider == 'email'),
                user_type='patient',
                is_active=True,
            )
            db.session.add(user)
            db.session.flush()
            db.session.add(Patient(
                user_id=user.id,
                first_name=first_name,
                last_name=last_name,
                email=email,
                phone='',
                date_of_birth=None, dob_needs_confirmation=True,
                gender='',
                national_id=str(user.id),
            ))
            is_new = True
            record_acceptance(
                user,
                'google' if provider in ('google', 'azure') else 'register',
                ip_address=request.remote_addr,
                user_agent=request.headers.get('User-Agent'))
            try:
                db.session.add(AuditLog(
                    user_id=user.id,
                    user_email=user.email,
                    user_type=user.user_type,
                    action='supabase_registration',
                    description=f'تسجيل جديد عبر Supabase Auth ({provider or "email"})',
                    ip_address=request.remote_addr,
                    user_agent=request.headers.get('User-Agent'),
                ))
            except Exception:
                pass

        token, _ = _issue_session(user, selected_role='patient')
        user.last_login = datetime.datetime.utcnow()
        user.login_count = (user.login_count or 0) + 1
        db.session.commit()

        patient = Patient.query.filter_by(user_id=user.id).first()
        return jsonify({
            'message': 'تم إنشاء حسابك وتسجيل الدخول بنجاح' if is_new else 'تم تسجيل الدخول بنجاح',
            'token': token,
            'is_new': is_new,
            'user': _user_payload(
                user, current_role='patient',
                profile_data=patient.to_dict() if patient else {},
            ),
        }), 201 if is_new else 200
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Supabase login failed')
        return jsonify({'message': 'تعذر إتمام تسجيل الدخول'}), 500


@auth_bp.route('/reset-password', methods=['POST'])
def reset_password():
    """استعادة: كلمة Supabase والمحلية معًا، وإلغاء كل الجلسات."""
    data = request.get_json(silent=True) or {}
    access_token = data.get('access_token')
    new_password = data.get('new_password')
    if not isinstance(access_token, str) or not access_token.strip():
        return jsonify({'message': 'رابط الاسترجاع غير صالح، اطلب رابطًا جديدًا'}), 400
    if not isinstance(new_password, str) or len(new_password) < 8:
        return jsonify({'message': 'كلمة المرور الجديدة يجب أن تكون 8 أحرف على الأقل'}), 400
    supa_user, error = _supabase_user(access_token.strip())
    if error == 'not_configured':
        return jsonify({'message': 'استرجاع كلمة المرور غير مفعّل بعد'}), 503
    if error or not isinstance(supa_user, dict):
        return jsonify({'message': 'انتهت صلاحية رابط الاسترجاع، اطلب رابطًا جديدًا'}), 401
    email = (supa_user.get('email') or '').strip().lower()
    if not email or not supa_user.get('email_confirmed_at'):
        return jsonify({'message': 'انتهت صلاحية رابط الاسترجاع، اطلب رابطًا جديدًا'}), 401
    _reset_user = User.query.filter(
        func.lower(User.email) == email).first()
    if is_directory_email(email) or (
            _reset_user is not None
            and is_directory_account(_reset_user)):
        return directory_block_response()
    supabase_url = (os.environ.get('SUPABASE_URL') or '').rstrip('/')
    anon_key = os.environ.get('SUPABASE_ANON_KEY') or ''
    payload = json.dumps({'password': new_password}).encode('utf-8')
    req = urllib.request.Request(
        f'{supabase_url}/auth/v1/user', data=payload, method='PUT',
        headers={'apikey': anon_key,
                 'Authorization': f'Bearer {access_token.strip()}',
                 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=15):
            pass
    except urllib.error.HTTPError:
        return jsonify({'message': 'تعذر تعيين كلمة المرور، قد يكون رابط الاسترجاع منتهيًا. اطلب رابطًا جديدًا'}), 400
    except Exception:
        current_app.logger.exception('Supabase password reset failed')
        return jsonify({'message': 'تعذر تعيين كلمة المرور الآن، حاول مرة أخرى'}), 502
    user = User.query.filter(func.lower(User.email) == email).first()
    if user is not None and not _is_privileged(user):
        user.password_hash = generate_password_hash(new_password)
        user.must_change_password = False
        _mark_local_password_set(user)
        UserSession.query.filter(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
        ).update({'revoked_at': datetime.datetime.utcnow()})
        db.session.commit()
    return jsonify({'message': 'تم تعيين كلمة المرور الجديدة، وسُجل خروج كل الجلسات القديمة'}), 200


_PHONE_RE = re.compile(r'^\+?\d{8,15}$')


def _valid_phone(value):
    """Reasonable phone check: optional +, 8-15 digits (spaces/dashes ok)."""
    if value is None:
        return False
    return bool(_PHONE_RE.match(re.sub(r'[\s-]', '', str(value).strip())))


def _ensure_profile_image_column():
    """Self-heal: patients.profile_image_url may not exist on older DBs.

    The column is deliberately NOT on the Patient model, so no other
    patient query can break before it exists; only profile-photo code
    reads/writes it via raw SQL after ensuring it.
    """
    try:
        db.session.execute(text(
            "SELECT profile_image_url FROM patients LIMIT 0"))
        return
    except Exception:
        db.session.rollback()
    try:
        db.session.execute(text(
            "ALTER TABLE patients ADD COLUMN profile_image_url TEXT"))
        db.session.commit()
    except Exception:
        db.session.rollback()


def _get_profile_image(patient_id):
    try:
        row = db.session.execute(
            text("SELECT profile_image_url FROM patients WHERE id = :pid"),
            {'pid': patient_id}).first()
        return row[0] if row else None
    except Exception:
        db.session.rollback()
        _ensure_profile_image_column()
        return None


@auth_bp.route('/theme', methods=['PUT'])
@token_required
def set_theme_preference(current_user):
    """حفظ تفضيل المظهر مع الحساب (فاتح/داكن/حسب النظام)."""
    data = request.get_json(silent=True) or {}
    pref = data.get('theme_preference')
    if pref not in ('light', 'dark', 'system'):
        return jsonify({'message': 'تفضيل مظهر غير صالح'}), 400
    try:
        from src.models.user import ensure_user_security_columns
        ensure_user_security_columns()
    except Exception:
        pass
    current_user.theme_preference = pref
    db.session.commit()
    return jsonify({'message': 'تم حفظ المظهر', 'theme_preference': pref}), 200


@auth_bp.route('/voice-preference', methods=['PUT'])
@token_required
def set_voice_preference(current_user):
    """حفظ صوت الرد وسرعته مع الحساب (الموقع وتليجرام)."""
    data = request.get_json(silent=True) or {}
    gender = data.get('voice_gender')
    if gender not in ('female', 'male'):
        return jsonify({'message': 'اختيار صوت غير صالح'}), 400
    try:
        speed = float(data.get('voice_speed'))
    except (TypeError, ValueError):
        return jsonify({'message': 'سرعة صوت غير صالحة'}), 400
    if speed not in (1, 1.5, 2):
        return jsonify({'message': 'سرعة صوت غير صالحة'}), 400
    try:
        from src.models.user import ensure_user_security_columns
        ensure_user_security_columns()
    except Exception:
        pass
    if 'assistant_name' in data:
        name = str(data.get('assistant_name') or '').strip()
        if len(name) > 30 or any(not (ch.isalpha() or ch.isspace())
                                 for ch in name):
            return jsonify({'message': 'اسم مساعد غير صالح'}), 400
        current_user.assistant_name = name or None
    current_user.voice_gender = gender
    current_user.voice_speed = speed
    db.session.commit()
    return jsonify({'message': 'تم حفظ الصوت', 'voice_gender': gender,
                    'voice_speed': speed,
                    'assistant_name': current_user.assistant_name}), 200


@auth_bp.route('/profile', methods=['GET', 'PUT'])
@token_required
def get_profile(current_user):
    try:
        if request.method == 'PUT':
            data = request.get_json(silent=True) or {}
            patient = Patient.query.filter_by(user_id=current_user.id).first()
            if not patient:
                return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
            allowed = (
                'phone', 'address', 'blood_type', 'height', 'weight',
                'emergency_contact_name', 'emergency_contact_phone',
                'first_name', 'last_name', 'date_of_birth', 'gender',
                'insurance_number', 'insurance_provider',
            )
            if 'email' in data:
                email = str(data['email']).strip().lower()
                if '@' not in email or User.query.filter(User.email == email, User.id != current_user.id).first():
                    return jsonify({'message': 'البريد الإلكتروني غير صالح أو مستخدم بالفعل'}), 400
                current_user.email = email
                patient.email = email
            for field in allowed:
                if field in data:
                    value = data[field]
                    if field in ('first_name', 'last_name'):
                        value = str(value).strip()
                        if not value:
                            return jsonify({'message': 'الاسم لا يمكن أن يكون فارغاً'}), 400
                    if field == 'date_of_birth':
                        from src.services.age import parse_dob
                        value, dob_error = parse_dob(value)
                        if dob_error or value is None:
                            return jsonify({'message': dob_error or 'اكتب تاريخ ميلادك لتصحيحه'}), 400
                    if field in ('phone', 'emergency_contact_phone') and value not in (None, ''):
                        if not _valid_phone(value):
                            return jsonify({'message': 'رقم الهاتف غير صالح — اكتبه أرقاماً (8 إلى 15 رقماً)'}), 400
                        value = re.sub(r'[\s-]', '', str(value).strip())
                    if field == 'gender' and value not in (None, ''):
                        if value not in ('male', 'female'):
                            return jsonify({'message': 'النوع غير صالح'}), 400
                    if field in ('height', 'weight'):
                        from src.services.bmi import parse_body_measure
                        value, err = parse_body_measure(value, field)
                        if err:
                            return jsonify({'message': err}), 400
                    setattr(patient, field, value)
                    if field == 'address':
                        # موقع الحساب مصدر الحقيقة (Phase 5): تعديل
                        # عنوان الملف يحدّث المحفوظ، لا مصدر ثانٍ.
                        from src.models.order_flow import (
                            UserSavedLocation)
                        _loc = UserSavedLocation.query.filter_by(
                            user_id=current_user.id).first()
                        if _loc is None and value:
                            _loc = UserSavedLocation(
                                user_id=current_user.id)
                            db.session.add(_loc)
                        if _loc is not None:
                            _loc.address = (str(value)[:1000]
                                            if value else None)
                    if field == 'date_of_birth':
                        patient.dob_needs_confirmation = False
                    if field in ('first_name', 'last_name') and hasattr(current_user, field):
                        setattr(current_user, field, value)
            db.session.commit()
            if 'phone' in data:
                try:
                    from src.services.family_link import (
                        request_links_for_new_account)
                    request_links_for_new_account(current_user, patient)
                except Exception:
                    pass
            profile = patient.to_dict()
            profile['profile_image_url'] = _get_profile_image(patient.id)
            return jsonify({'message': 'تم تحديث بيانات الملف', 'profile': profile}), 200

        profile_data = {}
        if current_user.user_type == 'patient':
            patient = Patient.query.filter_by(user_id=current_user.id).first()
            if patient:
                profile_data = patient.to_dict()
                profile_data['profile_image_url'] = _get_profile_image(patient.id)
        elif current_user.user_type == 'doctor':
            doctor = Doctor.query.filter_by(user_id=current_user.id).first()
            if doctor:
                profile_data = doctor.to_dict()
        elif current_user.user_type in ['admin', 'super_admin']:
            admin = Admin.query.filter_by(user_id=current_user.id).first()
            if admin:
                profile_data = admin.to_dict()
        elif getattr(g, 'current_role', current_user.user_type) in PUBLIC_ROLES - {'patient', 'doctor'}:
            provider = ProviderRegistration.query.filter_by(
                user_id=current_user.id,
                provider_type=getattr(g, 'current_role', current_user.user_type)).first()
            if provider:
                profile_data = provider.to_dict()
        return jsonify({
            'user': _user_payload(
                current_user,
                current_role=getattr(g, 'current_role', current_user.user_type),
                switched_role=getattr(g, 'switched_role', None),
                profile_data=profile_data,
            )
        }), 200
    except Exception as e:
        return jsonify({'message': f'خطأ في جلب الملف الشخصي: {str(e)}'}), 500



@auth_bp.route('/profile-image', methods=['POST'])
@token_required
def upload_profile_image(current_user):
    """رفع صورة شخصية للمريض — تُضغط تلقائياً وتُحفظ في حسابه فقط."""
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    image = request.files.get('image')
    if not image or not image.filename:
        return jsonify({'message': 'الصورة مطلوبة'}), 400
    raw = image.read()
    if len(raw) > 8 * 1024 * 1024:
        return jsonify({'message': 'الصورة كبيرة جداً — الحد الأقصى 8 ميجابايت'}), 400
    from src.services.image_compress import compress_image_bytes
    out, ext, info = compress_image_bytes(raw, kind='profile')
    if info.get('original_dimensions') is None:
        return jsonify({'message': 'الملف مش صورة صالحة — الامتدادات المسموحة: jpg, jpeg, png, webp'}), 400
    mime = 'image/webp' if ext == 'webp' else (image.mimetype or 'image/jpeg')
    if mime not in ('image/jpeg', 'image/png', 'image/webp'):
        return jsonify({'message': 'الامتدادات المسموحة: jpg, jpeg, png, webp'}), 400
    data_url = f"data:{mime};base64," + base64.b64encode(out).decode()
    _ensure_profile_image_column()
    db.session.execute(
        text("UPDATE patients SET profile_image_url = :url WHERE id = :pid"),
        {'url': data_url, 'pid': patient.id})
    db.session.commit()
    return jsonify({
        'success': True,
        'profile_image_url': data_url,
        'compression': {
            'original_size': info['original_size'],
            'compressed_size': info['compressed_size'],
            'compressed': info['compressed'],
        },
    }), 200


def _ensure_admin_role_profile(user, role):
    """Create/link the admin's own approved record for a switched role.

    Full role account, not a preview: the record is what role endpoints
    act on (requests, appointments, facility edits). Facility/doctor
    records start unpublished — they never appear in the public directory,
    booking or order choices until the admin publishes them explicitly
    with real data (see /role-profile/publish).
    """
    name = (user.username or 'مدير المنصة').strip()
    parts = name.split(None, 1)
    first, last = parts[0][:100], (parts[1][:100] if len(parts) > 1 else '')
    if role == 'patient':
        if not Patient.query.filter_by(user_id=user.id).first():
            # patients.gender is VARCHAR(10) in Postgres: 'unspecified' (11
            # chars) overflowed there and broke admin->patient switching in
            # production only (SQLite does not enforce the length).
            db.session.add(Patient(
                user_id=user.id, first_name=first, last_name=last or first,
                date_of_birth=None, dob_needs_confirmation=True, gender='other',
                national_id=f'ADMIN-{user.id}', phone='', email=user.email,
            ))
    elif role == 'doctor':
        doctor = Doctor.query.filter_by(user_id=user.id).first()
        if not doctor:
            db.session.add(Doctor(
                user_id=user.id, first_name=first, last_name=last or first,
                phone='', email=user.email,
                license_number=f'ADMIN-ROLE-{user.id}',
                specialization='عام', is_verified=True, is_active=True,
            ))
        else:
            doctor.is_active = True
            doctor.is_verified = True
    elif role == 'nurse':
        nurse = NurseProfile.query.filter_by(user_id=user.id).first()
        if not nurse:
            db.session.add(NurseProfile(
                user_id=user.id, full_name=name, qualification='',
                license_number=f'ADMIN-ROLE-{user.id}',
                credentials={'admin_role_account': True, 'published': False},
                is_active=True,
            ))
        else:
            nurse.is_active = True
    elif role in PROVIDER_ROLES:
        from src.models.provider import ensure_provider_location_columns
        ensure_provider_location_columns()
        reg = ProviderRegistration.query.filter_by(
            user_id=user.id, provider_type=role).first()
        if not reg:
            db.session.add(ProviderRegistration(
                user_id=user.id, provider_type=role,
                legal_name=f"{PROVIDER_ROLES[role]} {name}",
                license_number=f'ADMIN-ROLE-{user.id}-{role}',
                phone='', address='', city='',
                details={'admin_role_account': True, 'published': False},
                status='approved', reviewed_by=user.id,
                reviewed_at=datetime.datetime.utcnow(),
            ))
        elif reg.status != 'approved':
            reg.status = 'approved'
    if role != 'patient':
        # علامة دور المدير محفوظة حتى بعد النشر (الطبيب يستبدل
        # ترخيصه الداخلي برقمه الحقيقي عند النشر)
        from src.services.orderable import mark_admin_role_record
        mark_admin_role_record(user.id, role)
    # UserRole assignment so active_roles() reflects the full role too.
    if role not in ('patient',) + ADMIN_ROLES:
        role_row = Role.query.filter_by(name=role).first()
        if not role_row:
            role_row = Role(name=role, label_ar=ROLE_LABELS.get(role, role))
            db.session.add(role_row)
            db.session.flush()
        assignment = UserRole.query.filter_by(
            user_id=user.id, role_id=role_row.id).first()
        if not assignment:
            db.session.add(UserRole(
                user_id=user.id, role_id=role_row.id, status='ACTIVE',
                activated_at=datetime.datetime.utcnow(),
            ))
        elif assignment.status != 'ACTIVE':
            assignment.status = 'ACTIVE'


@auth_bp.route('/switch-role', methods=['POST'])
@token_required
def switch_role(current_user):
    """Switch to a full role account of the caller's own.

    Regular accounts may only pick one of their active roles. A platform
    admin switches to any role as a complete role account (own approved
    record, that role's permissions — not a preview, never another user's
    identity). Platform administration still requires the admin role.
    Every admin switch is audited.
    """
    requested_role = (request.get_json(silent=True) or {}).get('role')
    is_admin = current_user.user_type in ADMIN_ROLES
    switched_role = None
    if is_admin and requested_role in ADMIN_SWITCH_ROLES:
        switched_role = requested_role
        try:
            _ensure_admin_role_profile(current_user, requested_role)
            db.session.flush()
        except Exception:
            db.session.rollback()
            return jsonify({'message': 'تعذّر تجهيز حساب هذا الدور — حاول مرة أخرى'}), 500
    elif requested_role not in active_roles(current_user):
        return jsonify({'message': 'هذا الدور غير معتمد لحسابك'}), 403
    token, _ = _issue_session(
        current_user, selected_role=requested_role, switched_role=switched_role,
    )
    if is_admin:
        db.session.add(AuditLog(
            user_id=current_user.id,
            user_email=current_user.email,
            user_type=current_user.user_type,
            action='admin_role_switch_start' if switched_role else 'admin_role_switch_end',
            resource='role_switch',
            description=(
                f'مدير المنصة بدّل لحساب دور {ROLE_LABELS.get(requested_role, requested_role)} الكامل'
                if switched_role else
                f'مدير المنصة رجع لدور {ROLE_LABELS.get(requested_role, requested_role)}'
            ),
            new_values={
                'real_role': current_user.user_type,
                'switched_role': switched_role,
                'current_role': requested_role,
            },
            ip_address=request.remote_addr,
            user_agent=request.headers.get('User-Agent'),
        ))
    db.session.commit()
    return jsonify({
        'token': token,
        'user': _user_payload(
            current_user, current_role=requested_role, switched_role=switched_role,
        ),
    })


@auth_bp.route('/role-profile/publish-state', methods=['GET'])
@token_required
def role_profile_publish_state(current_user):
    """حالة نشر أدوار مدير المنصة ونواقص كل دور (خيار ب) — قراءة
    فقط، بنفس كلمات لوحة الإدارة. ?role= لدور بعينه."""
    if current_user.user_type not in ADMIN_ROLES:
        return jsonify({'message': 'متاح لمدير المنصة فقط'}), 403
    from src.services.orderable import (
        ADMIN_ROLE_TYPES, admin_role_state, admin_roles_state)
    role = (request.args.get('role') or '').strip()
    if role:
        if role not in ADMIN_ROLE_TYPES:
            return jsonify({'message': 'دور غير معروف'}), 400
        return jsonify({'role_state': admin_role_state(
            current_user.id, role)})
    return jsonify({'roles': admin_roles_state(current_user.id)})


@auth_bp.route('/role-profile/publish', methods=['PUT'])
@token_required
def publish_role_profile(current_user):
    """نشر/إيقاف نشر سجل دور مدير المنصة صراحة (خيار ب).

    الدور الحالي المبدَّل إليه، أو role في الجسم من لوحة الإدارة —
    سجل المدير نفسه فقط أبدًا حساب شخص آخر. النشر بعد استكمال
    البيانات فقط: ناقص = 400 بقائمة النواقص ولا يتغير شيء.
    إيقاف النشر متاح دائمًا. كل نشر/إيقاف مدقَّق."""
    if current_user.user_type not in ADMIN_ROLES:
        return jsonify({'message': 'متاح لمدير المنصة فقط'}), 403
    data = request.get_json(silent=True) or {}
    role = (data.get('role') or '').strip() or getattr(
        g, 'current_role', current_user.user_type)
    if role not in ADMIN_SWITCH_ROLES or role == 'patient':
        return jsonify({
            'message': 'متاح لمدير المنصة لدور من أدواره فقط'}), 403
    published = bool(data.get('published'))
    from src.services.orderable import admin_role_state
    from src.services.provider_approval import (
        ProviderStatusError, set_admin_role_published)
    try:
        profile = set_admin_role_published(
            current_user, role, published,
            license_number=data.get('license_number'))
    except ProviderStatusError as exc:
        db.session.rollback()
        return jsonify({
            'message': exc.message,
            'missing': exc.missing,
            'role_state': admin_role_state(current_user.id, role),
        }), exc.status
    db.session.add(AuditLog(
        user_id=current_user.id, user_email=current_user.email,
        user_type=current_user.user_type,
        action='admin_role_profile_publish' if published else 'admin_role_profile_unpublish',
        resource='role_switch',
        description=f"{'نشر' if published else 'إلغاء نشر'} سجل دور {ROLE_LABELS.get(role, role)} الخاص بمدير المنصة",
        new_values={'switched_role': role, 'published': published},
        ip_address=request.remote_addr,
        user_agent=request.headers.get('User-Agent'),
    ))
    db.session.commit()
    return jsonify({
        'message': 'تم نشر سجل الدور للعامة' if published else 'أُلغي نشر سجل الدور — يعمل داخل حسابك فقط',
        'published': published, 'profile': profile,
        'role_state': admin_role_state(current_user.id, role),
    })

@auth_bp.route('/apply-role', methods=['POST'])
@token_required
def apply_role(current_user):
    """Submit a professional role request without replacing the patient account."""
    data = request.form.to_dict() if (request.files or request.form) \
        else (request.get_json(silent=True) or {})
    requested_role = data.get('role')
    if requested_role not in ('doctor', 'nurse'):
        return jsonify({'message': 'يمكن التقديم كطبيب أو تمريض فقط'}), 400
    # شروط Phase 3: نسخة مرسلة غير حالية = 422؛ وبلا موافقة سابقة
    # على النسخة الحالية بوابة token_required رفضت أصلًا قبل هنا.
    # الموافقة المسجلة الحالية تكفي ولا تُكرر.
    if data.get('terms_version') is not None:
        _terms_error = _terms_version_error(data.get('terms_version'))
        if _terms_error:
            return _terms_error
    elif terms_required_for(current_user):
        return _terms_required_response()
    # مستندات إلزامية (بند 4) قبل أي إنشاء — 400 عند النقص/الصيغة/الحجم.
    from src.services.provider_documents import (
        ProviderDocumentError, read_document_files)
    from src.services.storage_service import get_storage_service
    try:
        provider_documents = read_document_files(request.files)
    except ProviderDocumentError as exc:
        return jsonify({'message': exc.message}), exc.status
    if not get_storage_service().is_configured:
        return jsonify({'message': (
            'تخزين المستندات الخاص غير مهيأ حاليًا — لم يُرسل الطلب. '
            'حاول لاحقًا أو تواصل مع الإدارة.')}), 503
    existing = ProfessionalRoleRequest.query.filter(
        ProfessionalRoleRequest.user_id == current_user.id,
        ProfessionalRoleRequest.requested_role == requested_role,
        ProfessionalRoleRequest.status.in_(
            ('PENDING_APPROVAL', 'MORE_INFORMATION')),
    ).first()
    if existing:
        return jsonify({'message': (
            'يوجد طلب قيد المراجعة لهذا الدور — لاستكمال المستندات '
            'استخدم إعادة الرفع من لوحتك'), 'needs_info': (
                existing.status == 'MORE_INFORMATION')}), 409

    role = Role.query.filter_by(name=requested_role).first()
    if not role:
        role = Role(name=requested_role, label_ar=ROLE_LABELS[requested_role])
        db.session.add(role)
        db.session.flush()
    user_role = UserRole.query.filter_by(
        user_id=current_user.id, role_id=role.id
    ).first()
    if user_role and user_role.status == 'ACTIVE':
        return jsonify({'message': 'هذا الدور معتمد بالفعل'}), 409
    if not user_role:
        user_role = UserRole(user_id=current_user.id, role_id=role.id, status='PENDING_APPROVAL')
        db.session.add(user_role)
    else:
        user_role.status = 'PENDING_APPROVAL'

    request_row = ProfessionalRoleRequest(
        user_id=current_user.id,
        requested_role=requested_role,
        status='PENDING_APPROVAL',
        credentials={
            'full_name': data.get('full_name') or '',
            'qualification': data.get('qualification') or '',
            'specialization': data.get('specialization') or '',
        },
        documents={'provider_documents': True},
    )
    db.session.add(request_row)

    # سجل واحد لكل (مستخدم، نوع) — لا إعادة استخدام تسجيل نوع آخر.
    provider = ProviderRegistration.query.filter_by(
        user_id=current_user.id, provider_type=requested_role).first()
    if provider is not None and provider.status == 'approved':
        db.session.rollback()
        return jsonify({'message': 'هذا الدور معتمد بالفعل'}), 409
    if not provider:
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        full_name = data.get('full_name') or (
            f'{patient.first_name} {patient.last_name}' if patient else current_user.username
        )
        provider = ProviderRegistration(
            user_id=current_user.id,
            provider_type=requested_role,
            legal_name=full_name,
            license_number=None,  # Phase 4: بالمستند
            phone=patient.phone if patient else '',
            address=data.get('address') or '',
            city=data.get('city') or '',
            details={'qualification': data.get('qualification'),
                     'specialization': data.get('specialization'),
                     'documents_required': True, 'published': False},
            status='pending',
        )
        db.session.add(provider)
    else:
        details = dict(provider.details or {})
        details.update(documents_required=True, published=False)
        provider.details = details
        provider.status = 'pending'
        provider.review_note = None
    db.session.flush()
    try:
        from src.services.provider_documents import store_documents
        store_documents(current_user.id, requested_role,
                        provider_documents, registration=provider,
                        role_request=request_row)
    except ProviderDocumentError as exc:
        db.session.rollback()
        return jsonify({'message': exc.message}), exc.status

    db.session.add(Notification(
        user_id=current_user.id,
        title='تم استلام طلب الدور المهني',
        message=f'تم استلام طلبك للتقديم كـ {ROLE_LABELS[requested_role]} وسيتم مراجعته.',
        type='system',
    ))
    db.session.commit()
    return jsonify({
        'message': 'تم إرسال طلبك بنجاح. سيظل حساب المريض متاحاً حتى اعتماد الدور.',
        'request': request_row.to_dict(),
    }), 201

@auth_bp.route('/provider-location', methods=['PUT', 'DELETE'])
@token_required
def provider_location(current_user):
    """حفظ/مسح الموقع الدقيق لمنشأة صاحب الحساب نفسه فقط.

    به تُرتب المنشأة للمرضى بالمسافة الفعلية. لا يُحفظ موقع مريض هنا.
    """
    role = getattr(g, 'current_role', current_user.user_type)
    query = ProviderRegistration.query.filter_by(user_id=current_user.id)
    if role in PROVIDER_ROLES:
        query = query.filter_by(provider_type=role)
    provider = query.first()
    if not provider:
        return jsonify({'message': 'لا توجد منشأة مسجلة لهذا الحساب'}), 404
    if request.method == 'DELETE':
        provider.latitude = provider.longitude = None
        provider.location_accuracy_m = None
        provider.location_updated_at = None
        details = dict(provider.details or {})
        for key in ('latitude', 'longitude', 'lat', 'lng'):
            details.pop(key, None)
        provider.details = details
        db.session.commit()
        return jsonify({'message': 'تم مسح الموقع الدقيق للمنشأة', 'provider': provider.to_dict()}), 200
    data = request.get_json(silent=True) or {}
    coords, accuracy, error = _facility_coords_from(data)
    if error or not coords:
        return jsonify({'message': error or 'إحداثيات موقع المنشأة مطلوبة'}), 400
    _apply_facility_coords(provider, coords, accuracy)
    db.session.commit()
    return jsonify({
        'message': 'تم حفظ الموقع الدقيق للمنشأة — ستظهر للمرضى مرتبة بالمسافة الفعلية',
        'provider': provider.to_dict(),
    }), 200


@auth_bp.route('/logout', methods=['POST'])
@token_required
def logout(current_user):
    try:
        current_session = getattr(g, 'current_session', None)
        if current_session:
            current_session.revoked_at = datetime.datetime.utcnow()
            db.session.commit()

        # Session invalidation is durable even if audit logging is unavailable.
        try:
            audit_log = AuditLog(
                user_id=current_user.id,
                user_email=current_user.email,
                user_type=current_user.user_type,
                action='user_logout',
                description=(
                    'تسجيل خروج أثناء وضع تبديل الدور '
                    f'({ROLE_LABELS.get(getattr(g, "switched_role", None), "")}) — انتهى تبديل الدور'
                    if getattr(g, 'role_switched', False) else 'تسجيل خروج'
                ),
                ip_address=request.remote_addr,
                user_agent=request.headers.get('User-Agent')
            )
            db.session.add(audit_log)
            db.session.commit()
        except Exception:
            db.session.rollback()
        return jsonify({'message': 'تم تسجيل الخروج بنجاح'}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': f'خطأ في تسجيل الخروج: {str(e)}'}), 500

@auth_bp.route('/doctors', methods=['GET'])
@token_required
def list_doctors(current_user):
    """
    قائمة الأطباء النشطين — للمرضى عند حجز المواعيد.
    يُرجع فقط الحقول الضرورية لواجهة الحجز (لا بيانات حساسة).
    """
    from src.models.doctor import Doctor
    from src.services.doctor_visibility import is_bookable_doctor
    # قائمة الحجز: القابلون للحجز فعلًا فقط (معتمد + جدول + رسوم).
    doctors = [d for d in Doctor.query.filter_by(is_active=True).all()
               if is_bookable_doctor(d)]
    safe = [
        {
            'id':                   d.id,
            'first_name':           d.first_name,
            'last_name':            d.last_name,
            'specialization':       d.specialization,
            'sub_specialization':   d.sub_specialization,
            'clinic_name':          d.clinic_name,
            'clinic_address':       d.clinic_address,
            'consultation_fee':     d.consultation_fee,
            'consultation_duration': d.consultation_duration,
            'available_for_telemedicine': d.available_for_telemedicine,
            'rating':               d.rating,
            'total_reviews':        d.total_reviews,
            'is_verified':          d.is_verified,
            'bookable':             True,
        }
        for d in doctors
    ]
    return jsonify({'doctors': safe}), 200


@auth_bp.route('/patients', methods=['GET'])
@token_required
def list_patients(current_user):
    """
    قائمة المرضى — للأطباء عند إنشاء الوصفات.
    يُرجع فقط الحقول الضرورية لتعريف المريض (لا رقم هوية ولا بيانات حساسة).
    مقيد بالأطباء والمديرين فقط.
    """
    # الدور الحالي لا الحقيقي: مدير بدّل لدور طبيب يرى مرضى حساب
    # دوره فقط، ولا اطلاع عام على المرضى لأي مقدّم خدمة.
    role = getattr(g, 'current_role', None) or current_user.user_type
    if role not in ('doctor', 'admin', 'super_admin'):
        return jsonify({'message': 'غير مصرح'}), 403
    from src.models.patient import Patient
    from src.models.appointment import Appointment
    from src.models.doctor import Doctor

    # الأطباء يرون مرضاهم فقط (من لديهم موعد سابق أو حالي معهم)
    if role == 'doctor':
        doctor = Doctor.query.filter_by(user_id=current_user.id).first()
        if not doctor:
            return jsonify({'patients': []}), 200
        patient_ids = db.session.query(Appointment.patient_id)\
            .filter_by(doctor_id=doctor.id).distinct().all()
        patient_ids = [pid for (pid,) in patient_ids]
        patients = Patient.query.filter(Patient.id.in_(patient_ids)).all()
    else:
        patients = Patient.query.all()

    safe = [
        {
            'id':         p.id,
            'first_name': p.first_name,
            'last_name':  p.last_name,
            'phone':      p.phone,
            'gender':     p.gender,
        }
        for p in patients
    ]
    return jsonify({'patients': safe}), 200


@auth_bp.route('/change-password', methods=['POST'])
@token_required
def change_password(current_user):
    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get('new_password'), str):
            return jsonify({'message': 'كلمة المرور الجديدة مطلوبة'}), 400
        if len(data['new_password']) < 8:
            return jsonify({'message': 'كلمة المرور الجديدة يجب أن تكون 8 أحرف على الأقل'}), 400
        if _has_local_password(current_user):
            if not isinstance(data.get('current_password'), str) or not check_password_hash(current_user.password_hash, data['current_password']):
                return jsonify({'message': 'كلمة المرور الحالية غير صحيحة'}), 400
        current_user.password_hash = generate_password_hash(data['new_password'])
        _mark_local_password_set(current_user)
        current_user.must_change_password = False
        UserSession.query.filter(
            UserSession.user_id == current_user.id,
            UserSession.revoked_at.is_(None),
        ).update({'revoked_at': datetime.datetime.utcnow()})
        db.session.commit()
        return jsonify({'message': 'تم تغيير كلمة المرور بنجاح'}), 200
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Password change failed')
        return jsonify({'message': 'تعذر تغيير كلمة المرور'}), 500
