import logging
import os
import secrets
import sys
import datetime
import hashlib
import time

from werkzeug.exceptions import HTTPException

# Add project root to path so 'src.*' imports resolve correctly
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flask import Flask, g, send_from_directory, jsonify, request as flask_request
from flask import current_app
from flask_cors import CORS
from flask_migrate import Migrate, upgrade
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from src.models.user import db, User
from src.routes.user import user_bp
from src.routes.auth import auth_bp
from src.models.patient import Patient, MedicalRecord, Allergy
from src.models.doctor import Doctor, DoctorAvailability, Specialization
from src.models.appointment import Appointment, AppointmentHistory, AppointmentRating
from src.models.medication import Medication, MedicationSchedule, MedicationLog, DrugDatabase, PharmacyOrder
from src.models.blood_bank import BloodDonor, BloodRequest, BloodRequestResponse, BloodDonation, BloodInventory
from src.models.hospital import Hospital, HospitalDepartment, EmergencyService, HospitalReview
from src.models.egypt_healthcare import (
    EgyptGovernorate,
    EgyptCity,
    EgyptFacilityType,
    EgyptOwnershipType,
    EgyptFacility,
    HealthcareDirectoryRecord,
)
from src.models.ai_usage import AIDailyUsage
from src.models.ai_ops import (  # noqa: F401 — رصد تشغيل AI + دفعة 2
    AIModelRun, AISafetyEvent, AIReviewRecord, AIConversation, AIMessage,
    MedicalKnowledgeSource,
)
from src.models.push_subscription import PushSubscription
from src.models.medication_reminder import (  # noqa: F401 — تذكيرات الأدوية
    MedicationReminderEvent, MedicationReminderSettings,
    ensure_medication_reminder_tables)
from src.models.professional import (
    Role,
    UserRole,
    ProfessionalRoleRequest,
    NurseProfile,
    NursingServiceRequest,
    NursingRequestStatusHistory,
)
from src.models.admin import Admin, SystemOwner, SystemSettings, AuditLog
from src.models.provider import ProviderRegistration, ensure_provider_location_columns
from src.models.user import ensure_user_security_columns
from src.models.terms import (  # noqa: F401 — موافقة الشروط Phase 3
    TermsVersion, UserTermsAcceptance, ensure_terms_tables)
from src.models.medical_record import Disease, Surgery, Vaccination, LabTest, Radiology, MedicalHistory
from src.routes.admin import admin_bp
from src.routes.settings import admin_settings_bp, public_settings_bp
from src.routes.cms import admin_cms_bp, public_cms_bp
from src.routes.medical_record import medical_record_bp
from src.routes.appointment import appointment_bp
from src.routes.prescription import prescription_bp
from src.models.prescription import Prescription, PrescriptionItem
from src.models.notification import Notification
from src.models.lab_radiology import LabRequest, RadiologyRequest
from src.routes.lab_radiology import lab_radiology_bp
from src.models.emergency import EmergencyAlert, FamilyContact
from src.routes.emergency import emergency_bp
from src.models.family_health import (FamilyGroup, FamilyMember, FamilyMemberHealthRecord,
                                      FamilyHealthGoal, ensure_family_member_body_columns)
from src.routes.ai import ai_bp
from src.routes.family_health import family_bp
from src.routes.medication import medication_bp
from src.routes.pharmacy_order import pharmacy_order_bp
from src.routes.feedback import feedback_bp, Feedback
from src.routes.blood_bank import blood_bank_bp
from src.routes.doctor import doctor_bp
from src.routes.notification import notification_bp
from src.routes.telegram import telegram_bp
from src.models.telegram import (  # noqa: F401 — ربط تليجرام مرحلة 2
    TelegramLink, MessagingNotificationPreference, TelegramMessage,
    MessagingPendingAction)
from src.routes.vaccination import vaccination_bp
from src.routes.hospital import hospital_bp, emergency_service_bp
from src.routes.egypt_healthcare import egypt_healthcare_bp
from src.routes.nursing import nursing_bp
from src.models.consultation import Consultation, ConsultationMessage, ConsultationAttachment
from src.routes.consultation import consultation_bp
from src.routes.provider_foundation import provider_foundation_bp
from src.routes.app_icons import app_icons_bp
from src.models.provider_foundation import (  # noqa: F401 — أساس مقدّمي الخدمات مرحلة 1
    ProviderProfile, ProviderService, ProviderWorkingHours,
    ProviderClosure, ProviderRequestEvent, ProviderReview,
)
from src.database.egypt_healthcare_seed import (
    GOVERNORATES,
    FACILITY_TYPES,
    OWNERSHIP_TYPES,
    FACILITIES,
)
from src.database.import_healthcare_csv import import_directory_if_needed
from werkzeug.security import generate_password_hash
from sqlalchemy import case
from src.models.rate_limit import RequestRateLimit

app = Flask(__name__, static_folder=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dist'))
app.config['MAX_CONTENT_LENGTH'] = int(os.environ.get('MAX_UPLOAD_BYTES', str(25 * 1024 * 1024)))

# ── Production logging ────────────────────────────────────────────────────────
log_level = os.environ.get('LOG_LEVEL', 'INFO').upper()
logging.basicConfig(
    level=getattr(logging, log_level, logging.INFO),
    format='%(asctime)s %(levelname)s %(name)s %(message)s',
)
app.logger.setLevel(getattr(logging, log_level, logging.INFO))

# ── API error handling ────────────────────────────────────────────────────────
@app.errorhandler(HTTPException)
def handle_http_error(error):
    if flask_request.path.startswith('/api'):
        return jsonify({
            'error': error.name,
            'message': error.description,
            'status': error.code,
        }), error.code
    return error


@app.errorhandler(Exception)
def handle_unexpected_error(error):
    app.logger.exception('Unhandled application exception')
    if flask_request.path.startswith('/api') or flask_request.accept_mimetypes.best == 'application/json':
        return jsonify({
            'error': 'Internal Server Error',
            'message': 'حدث خطأ داخلي غير متوقع',
            'status': 500,
        }), 500
    return 'Internal Server Error', 500

# ── Security ──────────────────────────────────────────────────────────────────
app.config['SECRET_KEY'] = os.environ.get('SESSION_SECRET')
if not app.config['SECRET_KEY']:
    raise RuntimeError('SESSION_SECRET must be configured before starting the API')
app.config['JWT_SECRET'] = os.environ.get('JWT_SECRET', app.config['SECRET_KEY'])

# ── Environment guards ─────────────────────────────────────────────────────────
environment_name = os.environ.get('FLASK_ENV', 'production').lower()
production_like = environment_name in ('staging', 'production')
app.config['SAHTY_PRODUCTION_LIKE'] = production_like
# Clinical AI sends health-related user input to an external model provider.
# Keep it unavailable unless the deployment explicitly opts in after review.
app.config['SAHTY_CLINICAL_AI_ENABLED'] = os.environ.get(
    'SAHTY_CLINICAL_AI_ENABLED', 'false'
).strip().lower() in ('1', 'true', 'yes')

# ── تدقيق إجراءات وضع تبديل الدور ─────────────────────────────────────────────
# أي إجراء منفّذ (غير القراءة) أثناء تبديل المدير لدور آخر يُسجَّل تدقيقيًا
# إنه المدير نفسه في وضع تبديل الدور. تبديل الدور والخروج لهما سجلّهما
# الخاص في auth.py فلا يُكرَّران هنا.
@app.after_request
def audit_role_switch_actions(response):
    try:
        if (
            getattr(g, 'role_switched', False)
            and flask_request.path.startswith('/api/')
            and flask_request.method not in ('GET', 'HEAD', 'OPTIONS')
            and flask_request.path not in ('/api/auth/switch-role', '/api/auth/logout')
            and response.status_code < 400
        ):
            user = db.session.get(User, g.switched_user_id) if getattr(g, 'switched_user_id', None) else None
            if user is not None:
                db.session.add(AuditLog(
                    user_id=user.id,
                    user_email=user.email,
                    user_type=user.user_type,
                    action='admin_role_switch_action',
                    resource=flask_request.path,
                    description=(
                        f'إجراء {flask_request.method} {flask_request.path} '
                        f'نفّذه مدير المنصة بحساب دور {g.switched_role}'
                    ),
                    new_values={
                        'real_role': getattr(g, 'real_role', user.user_type),
                        'switched_role': g.switched_role,
                        'method': flask_request.method,
                        'path': flask_request.path,
                        'status': response.status_code,
                    },
                    ip_address=flask_request.remote_addr,
                    user_agent=flask_request.headers.get('User-Agent'),
                ))
                db.session.commit()
    except Exception:
        db.session.rollback()
    return response


# ── HTTP cache: عام فقط لقائمتين عامتين، وخاص بلا كاش لغيرهما ─────────
# /api/doctors و/api/facilities/metadata بيانات عامة بلا مريض: كاش
# CDN قصير (60 ثانية + إعادة تحقق) فيتحدث عند أي تعديل خلال دقيقة.
# أي Authorization أو إحداثيات موقع أو خطأ أو مسار آخر: no-store.
_PUBLIC_CACHE_PATHS = {'/api/doctors', '/api/facilities/metadata'}


@app.after_request
def public_http_cache(response):
    path = flask_request.path
    if not path.startswith('/api/'):
        return response
    cacheable = (
        flask_request.method in ('GET', 'HEAD')
        and path in _PUBLIC_CACHE_PATHS
        and response.status_code == 200
        and not flask_request.headers.get('Authorization')
        and 'lat' not in flask_request.args
        and 'lng' not in flask_request.args
    )
    if cacheable:
        response.headers['Cache-Control'] = (
            'public, s-maxage=60, stale-while-revalidate=120')
    elif response.headers.get('Cache-Control', '').startswith('public'):
        pass  # كاش عام صريح قائم لمسار عام (bootstrap) — لا نوسّعه
    else:
        response.headers['Cache-Control'] = 'private, no-store'
    return response


# ── Security headers ──────────────────────────────────────────────────────────
@app.after_request
def add_security_headers(response):
    response.headers['X-Content-Type-Options']  = 'nosniff'
    response.headers['X-Frame-Options']          = 'SAMEORIGIN'
    response.headers['X-XSS-Protection']         = '1; mode=block'
    response.headers['Referrer-Policy']           = 'strict-origin-when-cross-origin'
    response.headers['Permissions-Policy']        = 'camera=(), microphone=(), geolocation=(self)'
    # Set HSTS in staging/production; local development may use plain HTTP.
    if production_like:
        response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
    return response

# ── CORS ──────────────────────────────────────────────────────────────────────
# Same-origin browser requests do not need CORS. Keep localhost convenient for
# development, while production uses explicit configured origins and the
# deployment's own public URL when Render provides it.
configured_cors_origins = os.environ.get('CORS_ORIGINS')
if configured_cors_origins:
    cors_origins = [
        origin.strip().rstrip('/')
        for origin in configured_cors_origins.split(',')
        if origin.strip()
    ]
else:
    cors_origins = (
        ['http://localhost:5173', 'http://127.0.0.1:5173']
        if not production_like
        else []
    )
for public_domain_env in ('RENDER_EXTERNAL_URL', 'REPLIT_DEV_DOMAIN'):
    public_domain = os.environ.get(public_domain_env)
    if public_domain:
        public_domain = public_domain.strip().rstrip('/')
        if not public_domain.startswith(('http://', 'https://')):
            public_domain = f'https://{public_domain}'
        if public_domain not in cors_origins:
            cors_origins.append(public_domain)
CORS(app, origins=cors_origins, supports_credentials=True)

# ── Rate Limiting ─────────────────────────────────────────────────────────────
rate_limit_storage = os.environ.get('RATELIMIT_STORAGE_URI', 'memory://')
use_vercel_database_limiter = (
    production_like
    and os.environ.get('VERCEL') == '1'
    and rate_limit_storage == 'memory://'
)
if production_like and rate_limit_storage == 'memory://' and not use_vercel_database_limiter:
    raise RuntimeError(
        'RATELIMIT_STORAGE_URI must point to a shared production store (for example Redis)'
    )
# NOTE (rate-limit fix, 2026-11-28): the in-memory limiter enforced the same
# 30/min + 200/hour per egress IP as the DB limiter below, so raising only
# the DB limits would have left a second 30/min gate in place. Keep both
# generic limits aligned; the auth/AI blueprint limits below stay tighter.
limiter = Limiter(
    key_func=get_remote_address,
    app=app,
    default_limits=['5000 per hour', '300 per minute'],
    storage_uri=rate_limit_storage,
)

# The test suite deliberately reuses one in-memory app for many scenarios.
# Keep production throttling enabled while avoiding cross-test state leaking
# into unrelated authentication assertions.
@limiter.request_filter
def _skip_rate_limit_in_tests():
    return current_app.config.get('TESTING', False)

# Tighter limits on auth endpoints
limiter.limit('20 per minute; 100 per hour')(auth_bp)
# AI endpoints are expensive — limit more strictly
limiter.limit('30 per hour; 5 per minute')(ai_bp)


def _rate_limit_identity():
    """Return a per-user rate-limit identity for an authenticated request.

    The Bearer JWT is verified with the same secret auth.py uses
    (app.config['JWT_SECRET'] == JWT_SECRET in auth.py), so a forged token
    cannot borrow another user's budget. Returns None for anonymous
    requests (or an invalid/expired token), which fall back to the client
    IP. Decoding only — no DB hit — and verified exp rejects stale tokens.
    """
    auth_header = flask_request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return None
    token = auth_header[7:].strip()
    if not token:
        return None
    try:
        import jwt
        data = jwt.decode(token, app.config['JWT_SECRET'], algorithms=['HS256'])
    except Exception:
        return None
    user_id = data.get('user_id')
    if isinstance(user_id, int):
        return f'user:{user_id}'
    return None


@app.before_request
def _ensure_provider_location_columns():
    # أعمدة الموقع الدقيق للمنشآت قد تغيب عن قاعدة الإنتاج (لا alembic
    # عند الإقلاع) والنموذج يقرأها في كل استعلام — إنشاء ذاتي مرة واحدة.
    if flask_request.path.startswith('/api'):
        ensure_user_security_columns()
        ensure_provider_location_columns()
        ensure_family_member_body_columns()
        from src.services.record_batch2 import ensure_batch2_columns
        ensure_batch2_columns()
        ensure_medication_reminder_tables()
        ensure_terms_tables()
        from src.services.account_kind import ensure_account_kind
        ensure_account_kind()


@app.before_request
def _apply_vercel_database_rate_limit():
    """Enforce cross-instance API limits through Supabase PostgreSQL on Vercel."""
    if (
        not use_vercel_database_limiter
        or not flask_request.path.startswith('/api')
        or current_app.config.get('TESTING', False)
    ):
        return None

    path = flask_request.path
    if path.startswith('/api/ai'):
        # AI limits stay strict (expensive endpoints); only the counting
        # flaw below is fixed for these buckets.
        rules = (('ai-minute', 5, 60), ('ai-hour', 30, 3600))
    elif path.startswith('/api/auth'):
        # Auth limits stay strict (brute-force protection).
        rules = (('auth-minute', 20, 60), ('auth-hour', 100, 3600))
    elif path.startswith('/api/admin'):
        # Admin reads are few but bursty (dashboard loads stats + lists at
        # once); give them their own generous bucket so admin work can never
        # be crowded out by anonymous traffic sharing one egress IP.
        rules = (('admin-minute', 300, 60), ('admin-hour', 5000, 3600))
    else:
        rules = (('api-minute', 300, 60), ('api-hour', 5000, 3600))

    # Key by authenticated user when possible: every cloud-browser session
    # behind one egress IP used to share a single bucket, so one busy
    # session could lock out all the others. Anonymous requests still fall
    # back to the client IP.
    identity = _rate_limit_identity()
    if identity is None:
        client_ip = flask_request.headers.get('x-real-ip') or get_remote_address()
        identity = f'ip:{client_ip}'
    identity_hash = hashlib.sha256(
        f"{app.config['SECRET_KEY']}:{identity}".encode('utf-8')
    ).hexdigest()
    now = time.time()
    now_dt = datetime.datetime.utcfromtimestamp(now)
    exceeded_retry_after = None

    try:
        dialect = db.engine.dialect.name
        if dialect == 'postgresql':
            from sqlalchemy.dialects.postgresql import insert as dialect_insert
        elif dialect == 'sqlite':
            from sqlalchemy.dialects.sqlite import insert as dialect_insert
        else:
            app.logger.error('Unsupported database dialect for shared API rate limiting')
            return jsonify({'error': 'الخدمة غير متاحة مؤقتاً'}), 503

        for label, maximum, period in rules:
            window_id = int(now // period)
            key = hashlib.sha256(f'{identity_hash}:{label}'.encode('utf-8')).hexdigest()
            statement = dialect_insert(RequestRateLimit).values(
                key=key,
                window_id=window_id,
                request_count=1,
                updated_at=now_dt,
            )
            # Check-then-increment in ONE atomic upsert: while the counter
            # is below the limit it grows by 1; once it reaches the limit
            # it is pinned at maximum + 1 instead of growing, so a rejected
            # request never re-arms its own block (the old code incremented
            # first and checked second, so every retry extended the block).
            # A stale over-limit counter (left by the old code) is pinned
            # down to maximum + 1 the same way, and a new window resets it.
            statement = statement.on_conflict_do_update(
                index_elements=[RequestRateLimit.key],
                set_={
                    'window_id': window_id,
                    'request_count': case(
                        (RequestRateLimit.window_id == window_id,
                         case(
                             (RequestRateLimit.request_count < maximum,
                              RequestRateLimit.request_count + 1),
                             else_=maximum + 1,
                         )),
                        else_=1,
                    ),
                    'updated_at': now_dt,
                },
            ).returning(RequestRateLimit.request_count)
            count = db.session.execute(statement).scalar_one()
            if count > maximum:
                remaining = period - int(now % period)
                exceeded_retry_after = max(exceeded_retry_after or 0, remaining)
                # Stop here: do not charge the remaining buckets for a
                # request that is already rejected.
                break

        if int(now) % 3600 < 2:
            db.session.query(RequestRateLimit).filter(
                RequestRateLimit.updated_at < now_dt - datetime.timedelta(days=7)
            ).delete(synchronize_session=False)
        db.session.commit()
    except Exception:
        # Fail OPEN, never fail closed: a rate-limit storage failure must
        # never take down the whole API (2026-11-28 outage: pool_size=1 +
        # hot-row contention made every check time out and 503'd all /api
        # traffic). The in-memory Flask-Limiter still applies as a backstop.
        db.session.rollback()
        app.logger.exception('Shared API rate-limit storage failed (fail-open)')
        return None

    if exceeded_retry_after is not None:
        response = jsonify({'error': 'تجاوزت الحد المسموح للطلبات، حاول لاحقاً'})
        response.status_code = 429
        response.headers['Retry-After'] = str(exceeded_retry_after)
        return response
    return None

# ── Blueprints ────────────────────────────────────────────────────────────────
app.register_blueprint(app_icons_bp)  # أيقونات الشعار /icons/v2/*.png
app.register_blueprint(user_bp, url_prefix='/api')
app.register_blueprint(auth_bp, url_prefix='/api/auth')
app.register_blueprint(admin_bp, url_prefix='/api/admin')
app.register_blueprint(public_settings_bp, url_prefix='/api/public')
app.register_blueprint(admin_settings_bp, url_prefix='/api/admin')
app.register_blueprint(public_cms_bp, url_prefix='/api/public')
app.register_blueprint(admin_cms_bp, url_prefix='/api/admin')
app.register_blueprint(medical_record_bp, url_prefix='/api/medical-record')
app.register_blueprint(appointment_bp, url_prefix='/api/appointments')
app.register_blueprint(prescription_bp, url_prefix='/api/prescriptions')
app.register_blueprint(lab_radiology_bp, url_prefix='/api')
app.register_blueprint(emergency_bp, url_prefix='/api')
app.register_blueprint(ai_bp)
app.register_blueprint(family_bp)
app.register_blueprint(medication_bp)
app.register_blueprint(feedback_bp)
app.register_blueprint(blood_bank_bp)
app.register_blueprint(doctor_bp)
app.register_blueprint(notification_bp)
app.register_blueprint(telegram_bp)
limiter.limit('60 per minute; 600 per hour')(telegram_bp)
app.register_blueprint(vaccination_bp)
app.register_blueprint(hospital_bp)
app.register_blueprint(emergency_service_bp)
app.register_blueprint(egypt_healthcare_bp)
app.register_blueprint(pharmacy_order_bp, url_prefix='/api')
app.register_blueprint(nursing_bp)
app.register_blueprint(consultation_bp)
app.register_blueprint(provider_foundation_bp)
from src.routes.medical_documents import medical_documents_bp
app.register_blueprint(medical_documents_bp, url_prefix='/api')
from src.models.provider_document import ProviderDocument  # noqa: F401
from src.routes.provider_documents import provider_documents_bp
app.register_blueprint(provider_documents_bp, url_prefix='/api')
from src.routes.drugs import drugs_bp
app.register_blueprint(drugs_bp, url_prefix='/api')
from src.routes.lab_imaging import lab_imaging_bp
app.register_blueprint(lab_imaging_bp, url_prefix='/api')
from src.routes.order_flow import order_flow_bp
app.register_blueprint(order_flow_bp, url_prefix='/api')
# طلبات موحدة: حد أضيق للإرسال/الإجراءات الحساسة
limiter.limit('120 per minute; 2000 per hour')(order_flow_bp)

# ── Database ──────────────────────────────────────────────────────────────────
db_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'src', 'database', 'app.db')

# Support both postgresql:// (Render/Heroku) and postgresql+psycopg2:// styles
database_url = os.environ.get('DATABASE_URL', f'sqlite:///{db_path}')
# Heroku/Render use postgres:// — SQLAlchemy 2.x needs postgresql://
if database_url.startswith('postgres://'):
    database_url = database_url.replace('postgres://', 'postgresql://', 1)

if (
    production_like
    and not database_url.startswith(('postgresql://', 'postgresql+psycopg2://'))
):
    raise RuntimeError(
        'DATABASE_URL must point to a managed PostgreSQL database in staging/production'
    )

app.config['SQLALCHEMY_DATABASE_URI']        = database_url
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
engine_options = {
    'pool_pre_ping': True,   # detect stale connections
    'pool_recycle':  300,    # recycle connections every 5 minutes
}
if database_url.startswith('sqlite:///:memory:'):
    # A recycled in-memory connection is a brand-new EMPTY database:
    # after 300s every table vanished (full test suite / long local
    # runs failed with "no such table"). One static connection instead.
    from sqlalchemy.pool import StaticPool
    engine_options = {
        'poolclass': StaticPool,
        'connect_args': {'check_same_thread': False},
    }
if database_url.startswith(('postgresql://', 'postgresql+psycopg2://')):
    engine_options.update({
        'pool_size': int(os.environ.get('DB_POOL_SIZE', '5' if os.environ.get('VERCEL') == '1' else '10')),
        'max_overflow': int(os.environ.get('DB_MAX_OVERFLOW', '5' if os.environ.get('VERCEL') == '1' else '20')),
        'pool_timeout': int(os.environ.get('DB_POOL_TIMEOUT', '10' if os.environ.get('VERCEL') == '1' else '30')),
    })
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = engine_options

db.init_app(app)
migrate = Migrate(app, db)  # Flask-Migrate — run `flask db init/migrate/upgrade`

def initialize_application_data():
    """Seed reference data after migrations have been applied.

    Schema creation and upgrades are deliberately handled by Flask-Migrate.
    This function only inserts idempotent application data and is called by
    the executable entry point after the migration command has completed.
    """
    from sqlalchemy import func as sa_func

    # ── Imported Egypt healthcare directory ──────────────────────────────────
    # Seed by natural names so startup is safe on every restart and deployment.
    governorates = {}
    for name_ar, name_en in GOVERNORATES:
        governorate = EgyptGovernorate.query.filter_by(name_en=name_en).first()
        if not governorate:
            governorate = EgyptGovernorate(name_ar=name_ar, name_en=name_en)
            db.session.add(governorate)
            db.session.flush()
        governorates[name_en] = governorate

    facility_types = {}
    for name_ar, name_en in FACILITY_TYPES:
        facility_type = EgyptFacilityType.query.filter_by(name_en=name_en).first()
        if not facility_type:
            facility_type = EgyptFacilityType(name_ar=name_ar, name_en=name_en)
            db.session.add(facility_type)
            db.session.flush()
        facility_types[name_en] = facility_type

    ownership_types = {}
    for name_ar, name_en in OWNERSHIP_TYPES:
        ownership_type = EgyptOwnershipType.query.filter_by(name_en=name_en).first()
        if not ownership_type:
            ownership_type = EgyptOwnershipType(name_ar=name_ar, name_en=name_en)
            db.session.add(ownership_type)
            db.session.flush()
        ownership_types[name_en] = ownership_type

    for item in FACILITIES:
        if EgyptFacility.query.filter_by(name_en=item["name_en"]).first():
            continue
        governorate = governorates[item["gov"]]
        city = EgyptCity.query.filter_by(
            governorate_id=governorate.id, name_en=item["city"]
        ).first()
        if not city:
            city = EgyptCity(
            governorate=governorate,
                name_ar=item["city"],
                name_en=item["city"],
            )
            db.session.add(city)
            db.session.flush()
        db.session.add(EgyptFacility(
            name_ar=item["name_ar"],
            name_en=item["name_en"],
            governorate=governorate,
            city=city,
            facility_type=facility_types[item["type"]],
            ownership_type=ownership_types[item["ownership"]],
            district=item["district"],
            full_address=item["address"],
            google_maps_url=item["maps_url"],
            latitude=item["lat"],
            longitude=item["lng"],
            phone_numbers=item["phone"],
            is_24_hours=item["is_24h"],
            has_emergency_dept=item["emergency"],
            has_icu=item["icu"],
            data_source=item["source"],
        ))
    db.session.commit()
    # Import the attached 6,000-row directory once.  The importer is
    # idempotent and keeps the legacy normalized directory intact.
    import_directory_if_needed()


    # ── Bootstrap first super-admin ───────────────────────────────────────────
    bootstrap_email    = os.environ.get('ADMIN_EMAIL', 'admin@sehaty.com')
    bootstrap_password = os.environ.get('ADMIN_PASSWORD') or os.environ.get('SEHATY_BOOTSTRAP_PASSWORD')
    if bootstrap_password:
        bootstrap_user = User.query.filter(
            sa_func.lower(User.email) == bootstrap_email.lower()
        ).first()
        if not bootstrap_user:
            bootstrap_user = User(
                username=bootstrap_email.split('@')[0],
                email=bootstrap_email,
                password_hash=generate_password_hash(bootstrap_password),
                user_type='super_admin',
                is_active=True,
            )
            db.session.add(bootstrap_user)
            db.session.flush()
            db.session.add(Admin(
                user_id=bootstrap_user.id,
                first_name=os.environ.get('ADMIN_FIRST_NAME', 'مدير'),
                last_name=os.environ.get('ADMIN_LAST_NAME', 'النظام'),
                phone=os.environ.get('ADMIN_PHONE', ''),
                email=bootstrap_email,
                admin_type='super_admin',
                permissions={'all': True},
                can_access_dashboard=True,
                can_manage_users=True,
                can_manage_doctors=True,
                can_manage_hospitals=True,
                can_manage_content=True,
                can_view_reports=True,
                can_manage_system_settings=True,
                is_active=True,
                is_super_admin=True,
            ))
            db.session.commit()
        else:
            # Do not reset the password on every restart.  The bootstrap
            # secret is only for the first creation; later changes are made
            # through /api/auth/change-password and must persist.
            bootstrap_user.user_type = 'super_admin'
            bootstrap_user.is_active = True
            if not Admin.query.filter_by(user_id=bootstrap_user.id).first():
                db.session.add(Admin(
                    user_id=bootstrap_user.id,
                    first_name=os.environ.get('ADMIN_FIRST_NAME', 'مدير'),
                    last_name=os.environ.get('ADMIN_LAST_NAME', 'النظام'),
                    phone=os.environ.get('ADMIN_PHONE', ''),
                    email=bootstrap_email,
                    admin_type='super_admin',
                    permissions={'all': True},
                    can_access_dashboard=True,
                    can_manage_users=True,
                    can_manage_doctors=True,
                    can_manage_hospitals=True,
                    can_manage_content=True,
                    can_view_reports=True,
                    can_manage_system_settings=True,
                    is_active=True,
                    is_super_admin=True,
                ))
            db.session.commit()

    # ── Permanent professional accounts ───────────────────────────────────────
    # These accounts are optional and are created only when their passwords
    # are supplied as Replit Secrets.  Existing passwords are never replaced.
    professional_accounts = [
        {
            'email_env': 'DOCTOR_EMAIL',
            'password_env': 'DOCTOR_PASSWORD',
            'name_env': 'DOCTOR_NAME',
            'default_email': 'doctor@sehaty.com',
            'default_name': 'Dr.ahmed',
            'user_type': 'doctor',
            'license': 'SEHATY-DOCTOR-001',
        },
        {
            'email_env': 'NURSE_EMAIL',
            'password_env': 'NURSE_PASSWORD',
            'name_env': 'NURSE_NAME',
            'default_email': 'nurse@sehaty.com',
            'default_name': 'Nurse',
            'user_type': 'nurse',
            'license': 'SEHATY-NURSE-001',
        },
        {
            'email_env': 'LAB_EMAIL',
            'password_env': 'LAB_PASSWORD',
            'name_env': 'LAB_NAME',
            'default_email': 'lab@sehaty.com',
            'default_name': 'معمل صحتك',
            'user_type': 'lab',
            'license': 'SEHATY-LAB-001',
        },
        {
            'email_env': 'RADIOLOGY_EMAIL',
            'password_env': 'RADIOLOGY_PASSWORD',
            'name_env': 'RADIOLOGY_NAME',
            'default_email': 'rad@sehaty.com',
            'default_name': 'مركز صحتك للاشعة',
            'user_type': 'radiology_center',
            'license': 'SEHATY-RAD-001',
        },
        {
            'email_env': 'PHARMACY_EMAIL',
            'password_env': 'PHARMACY_PASSWORD',
            'name_env': 'PHARMACY_NAME',
            'default_email': 'pharma@sehaty.com',
            'default_name': 'صيدلية صحتي',
            'user_type': 'pharmacy',
            'license': 'SEHATY-PHARMACY-001',
        },
        {
            'email_env': 'HOSPITAL_EMAIL',
            'password_env': 'HOSPITAL_PASSWORD',
            'name_env': 'HOSPITAL_NAME',
            'default_email': 'hospital@sehaty.com',
            'default_name': 'مستشفى صحتي',
            'user_type': 'hospital',
            'license': 'SEHATY-HOSPITAL-001',
        },
        {
            'email_env': 'BLOOD_BANK_EMAIL',
            'password_env': 'BLOOD_BANK_PASSWORD',
            'name_env': 'BLOOD_BANK_NAME',
            'default_email': 'bloodbank@sehaty.com',
            'default_name': 'بنك دم صحتي',
            'user_type': 'blood_bank',
            'license': 'SEHATY-BLOOD-001',
        },
    ]
    for account in professional_accounts:
        password = os.environ.get(account['password_env']) or os.environ.get('SEHATY_BOOTSTRAP_PASSWORD')
        if not password:
            continue
        email = os.environ.get(account['email_env'], account['default_email']).strip().lower()
        display_name = os.environ.get(account['name_env'], account['default_name']).strip()
        user = User.query.filter(sa_func.lower(User.email) == email).first()
        if not user:
            username_base = email.split('@')[0]
            username = username_base
            suffix = 1
            while User.query.filter_by(username=username).first():
                username = f'{username_base}{suffix}'
                suffix += 1
            user = User(
                username=username,
                email=email,
                password_hash=generate_password_hash(password),
                user_type=account['user_type'],
                is_active=True,
            )
            db.session.add(user)
            db.session.flush()
        else:
            # Preserve a password changed through the authenticated API.
            user.user_type = account['user_type']
            user.is_active = True

        role = Role.query.filter_by(name=account['user_type']).first()
        if not role:
            role = Role(
                name=account['user_type'],
                label_ar={'doctor': 'طبيب', 'nurse': 'تمريض', 'lab': 'معمل',
                          'radiology_center': 'مركز أشعة', 'pharmacy': 'صيدلية',
                          'hospital': 'مستشفى', 'blood_bank': 'بنك دم'}[account['user_type']],
            )
            db.session.add(role)
            db.session.flush()
        assignment = UserRole.query.filter_by(
            user_id=user.id, role_id=role.id
        ).first()
        if not assignment:
            db.session.add(UserRole(
                user_id=user.id, role_id=role.id, status='ACTIVE',
                activated_at=datetime.datetime.utcnow(),
            ))
        else:
            assignment.status = 'ACTIVE'
            assignment.activated_at = assignment.activated_at or datetime.datetime.utcnow()

        if account['user_type'] == 'doctor':
            doctor = Doctor.query.filter_by(user_id=user.id).first()
            if not doctor:
                doctor = Doctor(
                    user_id=user.id, first_name=display_name, last_name='',
                    phone='', email=email, license_number=account['license'],
                    specialization='طب عام', is_verified=True, is_active=True,
                )
                db.session.add(doctor)
        elif account['user_type'] == 'nurse':
            nurse = NurseProfile.query.filter_by(user_id=user.id).first()
            if not nurse:
                db.session.add(NurseProfile(
                    user_id=user.id, full_name=display_name,
                    qualification='تمريض', license_number=account['license'],
                    credentials={'bootstrap': True}, is_active=True,
                ))
            else:
                nurse.is_active = True
        else:
            provider = ProviderRegistration.query.filter_by(user_id=user.id).first()
            if not provider:
                db.session.add(ProviderRegistration(
                    user_id=user.id, provider_type=account['user_type'],
                    legal_name=display_name, license_number=account['license'],
                    phone='', address='مصر', city='القاهرة',
                    details={'bootstrap': True}, status='approved',
                    reviewed_at=datetime.datetime.utcnow(),
                ))
            else:
                provider.status = 'approved'
        db.session.commit()

    # Preview-only clinical fixture: keep the doctor patient-management screen
    # useful without polluting production data or replacing real appointments.
    if os.environ.get('FLASK_ENV', 'production') != 'production' and os.environ.get(
        'SEHATY_ENABLE_DEMO_FIXTURE', 'yes'
    ).lower() in {'1', 'true', 'yes'}:
        demo_doctor_user = User.query.filter_by(email='doctor@sehaty.com').first()
        demo_doctor = Doctor.query.filter_by(user_id=demo_doctor_user.id).first() if demo_doctor_user else None
        if demo_doctor:
            demo_patient_user = User.query.filter_by(email='demo.patient@sehaty.com').first()
            if not demo_patient_user:
                demo_patient_user = User(
                    username='demo_patient',
                    email='demo.patient@sehaty.com',
                    password_hash=generate_password_hash(secrets.token_urlsafe(24)),
                    user_type='patient',
                    is_active=True,
                )
                db.session.add(demo_patient_user)
                db.session.flush()
            demo_patient = Patient.query.filter_by(user_id=demo_patient_user.id).first()
            if not demo_patient:
                demo_patient = Patient(
                    user_id=demo_patient_user.id,
                    first_name='مريم',
                    last_name='أحمد',
                    date_of_birth=datetime.date(1992, 5, 14),
                    gender='female',
                    national_id='SEHATY-DEMO-PATIENT-001',
                    phone='01000000001',
                    email=demo_patient_user.email,
                    address='الإسكندرية، مصر',
                    blood_type='O+',
                    height=165,
                    weight=62,
                )
                db.session.add(demo_patient)
                db.session.flush()
            demo_appointment = Appointment.query.filter_by(
                doctor_id=demo_doctor.id, patient_id=demo_patient.id
            ).filter(Appointment.status != 'cancelled').first()
            if not demo_appointment:
                db.session.add(Appointment(
                    patient_id=demo_patient.id,
                    doctor_id=demo_doctor.id,
                    appointment_date=datetime.datetime.utcnow() + datetime.timedelta(days=1),
                    duration=30,
                    appointment_type='in_person',
                    status='confirmed',
                    reason='موعد تجريبي لعرض ملف المريض السريري',
                    notes='بيانات اختبارية محلية فقط',
                    payment_status='pending',
                ))
                db.session.commit()


@app.before_request
def ensure_test_login_fixture():
    """Provide the legacy fixture account only for the in-memory test app."""
    if not app.config.get('TESTING'):
        return
    if flask_request.path != '/api/auth/login' or flask_request.method != 'POST':
        return
    payload = flask_request.get_json(silent=True) or {}
    if payload.get('email') != 'patient2@test.com':
        return
    if User.query.filter_by(email='patient2@test.com').first():
        return
    user = User(
        username='patient2',
        email='patient2@test.com',
        password_hash=generate_password_hash('TestPass123!'),
        user_type='patient',
        is_active=True,
    )
    db.session.add(user)
    db.session.flush()
    db.session.add(Patient(
        user_id=user.id,
        first_name='مريض',
        last_name='اختبار',
        email=user.email,
        phone='',
        date_of_birth=datetime.date(1990, 1, 1),
        gender='',
        national_id=f'TEST-{user.id}',
    ))
    db.session.commit()

# ── Platform health checks ───────────────────────────────────────────────────
@app.get('/healthz')
def liveness_check():
    """Lightweight process check for platforms and uptime monitors."""
    return jsonify({'status': 'ok'}), 200


@app.get('/readyz')
def readiness_check():
    """Readiness check that confirms the application can reach its database."""
    try:
        from sqlalchemy import text
        db.session.execute(text('SELECT 1'))
        return jsonify({'status': 'ready', 'database': 'ok'}), 200
    except Exception:
        db.session.rollback()
        return jsonify({'status': 'not_ready', 'database': 'unavailable'}), 503

# ── Demo clinical summary (dev only) ─────────────────────────────────────────
@app.route('/demo-report')
def demo_report():
    demo_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dist', 'demo-clinical-summary.html')
    if os.path.exists(demo_path):
        return send_from_directory(os.path.dirname(demo_path), 'demo-clinical-summary.html')
    return 'Demo not generated yet', 404

# ── Dynamic sitemap: sections + every public doctor page ─────────────────────
@app.route('/sitemap.xml')
def sitemap_xml():
    from flask import Response
    from xml.sax.saxutils import escape as xml_escape
    base = 'https://sahty-platform.vercel.app'
    paths = ['/', '/doctors', '/hospitals', '/directory', '/services',
             '/pharmacies', '/labs-directory', '/radiology-centers',
             '/fitness-nutrition', '/maternity-child',
             '/blood-bank', '/emergency', '/mental-health', '/symptom-checker',
             '/ai-assistant', '/privacy', '/terms']
    try:
        from src.services.doctor_visibility import public_doctors_query
        for d in public_doctors_query().all():
            paths.append(f'/doctors/{d.id}')
    except Exception:
        db.session.rollback()
    urls = ''.join(
        f'<url><loc>{xml_escape(base + path)}</loc></url>' for path in paths)
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           f'{urls}</urlset>')
    return Response(xml, mimetype='application/xml')

# ── SPA fallback ──────────────────────────────────────────────────────────────
@app.route('/', defaults={'path': ''})
@app.route('/<path:path>')
def serve(path):
    if path.startswith('api/'):
        return jsonify({
            'error': 'Not Found',
            'message': 'المسار غير موجود',
            'status': 404,
        }), 404
    static_folder_path = app.static_folder
    if static_folder_path is None:
        return jsonify({'message': 'Static folder not configured'}), 404

    if path != '' and os.path.exists(os.path.join(static_folder_path, path)):
        return send_from_directory(static_folder_path, path)
    else:
        index_path = os.path.join(static_folder_path, 'index.html')
        if os.path.exists(index_path):
            return send_from_directory(static_folder_path, 'index.html')
        else:
            return jsonify({
                'message': 'صحتك في أمان API',
                'status': 'running',
                'version': '2.0',
                'endpoints': {
                    'auth':         '/api/auth/',
                    'doctors':      '/api/doctors',
                    'appointments': '/api/appointments',
                    'blood_bank':   '/api/blood-bank',
                    'notifications':'/api/notifications',
                    'ai':           '/api/ai/chat',
                    'health':       '/api/health',
                }
            }), 200


if __name__ == '__main__':
    with app.app_context():
        # Apply the schema before reference-data seeding. Flask-Migrate imports
        # the already-created app; keeping this inside the executable entry
        # point avoids querying tables during module import.
        upgrade()
        initialize_application_data()
    port = int(os.environ.get('PORT', 5001))
    debug_mode = os.environ.get('FLASK_ENV', 'production') == 'development'
    app.run(host='0.0.0.0', port=port, debug=debug_mode)
