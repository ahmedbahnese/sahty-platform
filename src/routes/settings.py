"""
Site-control settings API (push 18, part B).

Two blueprints, registered in main.py:
- ``public_settings_bp`` -> GET /api/public/settings (no auth). The frontend
  SettingsProvider fetches this once on load. It lives outside /api/admin/*
  on purpose, and public/sw.js serves /api/public/* network-only (never
  cached) so an admin save reaches every client on the next load.
- ``admin_settings_bp`` -> GET /api/admin/settings + PATCH /api/admin/settings
  (both @admin_only, imported from src.routes.admin -- never redefined here).

Payload shape (both blueprints, GET and PATCH):
    {"success": true, "settings": {<flat contract keys>}}

Only the contract keys below are ever exposed. The dead payment/security
fields on the model (payment_currency, tax_rate, enable_two_factor,
session_timeout, max_login_attempts, ...) are never read or written here
and must not be surfaced in the admin UI either -- no code reads them.

Self-heal: the system_settings table is created empty by the Supabase
bootstrap and no row is seeded anywhere, so the first read creates the
singleton row (copies the _get_or_create_usage pattern from src/routes/ai.py:
try query -> on exception rollback + create table checkfirst + ADD COLUMN
IF NOT EXISTS for the migration-0010 columns + retry -> insert-or-requery
on race). Any NULL column serializes as its contract default, so a
partial/old row still renders correctly.
"""

from flask import Blueprint, jsonify, make_response, request
from sqlalchemy import text

from src.models.admin import Admin, SystemSettings
from src.models.user import db
from src.routes.admin import admin_only

public_settings_bp = Blueprint('public_settings', __name__)
admin_settings_bp = Blueprint('admin_settings', __name__)

# Shared settings contract -- the exact keys + defaults the frontend agent
# uses too. NOTE: site_name's contract default ('صحتي', the live brand)
# deliberately differs from the model's stale Python-side default
# ('صحتك في أمان'); fresh rows are always created with the contract value
# below, and the seed file inserts it explicitly.
# صفحة صحتي الرسمية على فيسبوك — الرابط الثابت للموقع والتطبيق.
OFFICIAL_FACEBOOK_URL = 'https://www.facebook.com/61578753684661'


def normalize_facebook_url(value):
    """فارغ أو رابط مشاركة قديم يرجع للصفحة الرسمية، لا إخفاء ولا إيميل."""
    url = str(value or '').strip()
    if not url or '/share/' in url:
        return OFFICIAL_FACEBOOK_URL
    return url


SETTINGS_DEFAULTS = {
    'site_name': 'صحتي',
    'site_description': 'منصة طبية شاملة للرعاية الصحية',
    'contact_email': 'saheaty@gmail.com',
    'contact_phone': '01063299450',
    'support_email': None,
    'support_phone': None,
    'theme_primary': 'oklch(0.55 0.18 245)',
    'theme_primary_dark': 'oklch(0.55 0.18 245)',
    'default_theme': 'light',
    'hero_badge': 'صحتي — رعايتك الصحية في مكان واحد',
    'hero_title_line1': 'صحتك كلها',
    'hero_title_line2': 'في مكان واحد',
    'hero_subtitle': 'ابحث عن طبيب أو خدمة طبية، تابع ملفك وأدويتك، واسأل المساعد الذكي — من مكان واحد وبدون تعقيد.',
    'announcement_enabled': False,
    'announcement_text': '',
    'seo_title': 'صحتي',
    'seo_description': 'صحتي - منصة طبية شاملة للرعاية الصحية',
    'footer_about': 'منصة طبية شاملة تهدف إلى تقديم أفضل الخدمات الصحية والطبية للمرضى والأطباء في جميع أنحاء مصر والوطن العربي.',
    'footer_address': 'الإسكندرية، مصر',
    'footer_copyright': '© 2026 صحتي. جميع الحقوق محفوظة.',
    'footer_developer': 'تم التطوير بواسطة: أحمد حامد أحمد بهنسي | تواصل مع المطور',
    'social_facebook': OFFICIAL_FACEBOOK_URL,
    'maintenance_mode': False,
    'maintenance_message': 'الموقع تحت الصيانة حالياً. نعود إليكم قريباً.',
}

# Keys whose contract default is NULL -- an admin may clear them back to NULL.
_NULLABLE_KEYS = frozenset({'support_email', 'support_phone'})

# Boolean contract keys (everything else in the contract is a string or NULL).
_BOOLEAN_KEYS = frozenset({'announcement_enabled', 'maintenance_mode'})

# DDL for the migration-0010 columns, used only by the self-heal path when a
# live DB never ran the Alembic upgrade. Values contain no single quotes, so
# the literals below are safe as written; keep them in sync with
# migrations/versions/0010_site_settings.py.
_NEW_COLUMN_DDL = [
    "theme_primary VARCHAR(50) NOT NULL DEFAULT 'oklch(0.55 0.18 245)'",
    "theme_primary_dark VARCHAR(50) NOT NULL DEFAULT 'oklch(0.55 0.18 245)'",
    "default_theme VARCHAR(10) NOT NULL DEFAULT 'light'",
    "hero_badge VARCHAR(200) NOT NULL DEFAULT 'صحتي — رعايتك الصحية في مكان واحد'",
    "hero_title_line1 VARCHAR(100) NOT NULL DEFAULT 'صحتك كلها'",
    "hero_title_line2 VARCHAR(100) NOT NULL DEFAULT 'في مكان واحد'",
    "hero_subtitle TEXT NOT NULL DEFAULT 'ابحث عن طبيب أو خدمة طبية، تابع ملفك وأدويتك، واسأل المساعد الذكي — من مكان واحد وبدون تعقيد.'",
    "announcement_enabled BOOLEAN NOT NULL DEFAULT FALSE",
    "announcement_text TEXT NOT NULL DEFAULT ''",
    "seo_title VARCHAR(100) NOT NULL DEFAULT 'صحتي'",
    "seo_description TEXT NOT NULL DEFAULT 'صحتي - منصة طبية شاملة للرعاية الصحية'",
    "footer_about TEXT NOT NULL DEFAULT 'منصة طبية شاملة تهدف إلى تقديم أفضل الخدمات الصحية والطبية للمرضى والأطباء في جميع أنحاء مصر والوطن العربي.'",
    "footer_address VARCHAR(200) NOT NULL DEFAULT 'الإسكندرية، مصر'",
    "footer_copyright VARCHAR(200) NOT NULL DEFAULT '© 2026 صحتي. جميع الحقوق محفوظة.'",
    "footer_developer VARCHAR(200) NOT NULL DEFAULT 'تم التطوير بواسطة: أحمد حامد أحمد بهنسي | تواصل مع المطور'",
    "social_facebook VARCHAR(500) NOT NULL DEFAULT 'https://www.facebook.com/61578753684661'",
]


def _serialize_settings(row):
    """Flat contract dict; any NULL column falls back to its contract default."""
    out = {}
    for key, default in SETTINGS_DEFAULTS.items():
        value = getattr(row, key, None)
        out[key] = default if value is None else value
    # Contact is unified on the official mailbox; old personal/share
    # values stored in the DB must never reach the public site.
    if not out.get('contact_email') or 'yahoo' in str(out['contact_email']).lower():
        out['contact_email'] = 'saheaty@gmail.com'
    out['social_facebook'] = normalize_facebook_url(out.get('social_facebook'))
    return out


def _get_or_create_settings():
    """Return the singleton SystemSettings row, creating table/row if needed.

    Mirrors _get_or_create_usage in src/routes/ai.py (the app does not run
    migrations on Vercel cold start, so the table or the 0010 columns may be
    missing on the live DB).
    """
    try:
        row = SystemSettings.query.order_by(SystemSettings.id.asc()).first()
    except Exception:
        # The table may not exist yet if the bootstrap/migrations were never
        # applied to this database. Create just this table, then patch any
        # missing 0010 columns idempotently before retrying once.
        db.session.rollback()
        try:
            SystemSettings.__table__.create(db.engine, checkfirst=True)
        except Exception:
            pass
        try:
            for ddl in _NEW_COLUMN_DDL:
                db.session.execute(text(
                    "ALTER TABLE system_settings "
                    "ADD COLUMN IF NOT EXISTS " + ddl
                ))
            db.session.commit()
        except Exception:
            db.session.rollback()
        row = SystemSettings.query.order_by(SystemSettings.id.asc()).first()
    if row is None:
        row = SystemSettings(**SETTINGS_DEFAULTS)
        db.session.add(row)
        try:
            db.session.commit()
        except Exception:
            # Race: two cold starts inserting the singleton at once.
            db.session.rollback()
            row = SystemSettings.query.order_by(SystemSettings.id.asc()).first()
    return row


def _coerce_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ('true', '1', 'yes', 'on'):
            return True
        if lowered in ('false', '0', 'no', 'off', ''):
            return False
    return bool(value)


def _apply_patch(row, data):
    """Apply a partial flat object to the row; only contract keys, rest ignored."""
    for key, value in data.items():
        if key not in SETTINGS_DEFAULTS:
            continue
        if value is None:
            # Clearing a nullable contact resets it to NULL; clearing any
            # other key resets it to its contract default.
            setattr(row, key, None if key in _NULLABLE_KEYS else SETTINGS_DEFAULTS[key])
        elif key in _BOOLEAN_KEYS:
            setattr(row, key, _coerce_bool(value))
        else:
            setattr(row, key, str(value).strip())


@public_settings_bp.route('/settings', methods=['GET'])
def get_public_settings():
    """Public read -- no auth. Safe subset only: exactly the contract keys."""
    row = _get_or_create_settings()
    if row is None:
        return jsonify({'success': False, 'message': 'تعذر تحميل إعدادات الموقع'}), 500
    response = make_response(
        jsonify({'success': True, 'settings': _serialize_settings(row)}), 200)
    response.headers['Cache-Control'] = (
        'public, s-maxage=15, stale-while-revalidate=60')
    return response


@admin_settings_bp.route('/settings', methods=['GET'])
@admin_only
def get_admin_settings(current_user):
    row = _get_or_create_settings()
    if row is None:
        return jsonify({'success': False, 'message': 'تعذر تحميل إعدادات الموقع'}), 500
    return jsonify({'success': True, 'settings': _serialize_settings(row)}), 200


@admin_settings_bp.route('/settings', methods=['PATCH'])
@admin_only
def update_admin_settings(current_user):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'success': False, 'message': 'بيانات غير صالحة'}), 400
    row = _get_or_create_settings()
    if row is None:
        return jsonify({'success': False, 'message': 'تعذر تحميل إعدادات الموقع'}), 500
    _apply_patch(row, data)
    # updated_by references admins.id (not users.id): resolve the Admin row
    # for the signed-in admin; fall back to the token user id if none exists.
    admin_row = Admin.query.filter_by(user_id=current_user.id).first()
    row.updated_by = admin_row.id if admin_row is not None else current_user.id
    db.session.commit()
    return jsonify({'success': True, 'settings': _serialize_settings(row)}), 200
