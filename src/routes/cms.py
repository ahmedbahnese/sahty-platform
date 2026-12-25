"""Website CMS API — مسودة/نشر/نسخ/تدقيق/معاينة + إعلانات وقوالب.

- GET  /api/public/cms                 المنشور فقط (لا مسودة أبدًا)
- GET  /api/admin/cms                  مسودة + منشور + نسخ + تدقيق + أعداد جمهور
- PUT  /api/admin/cms/draft            حفظ مسودة (مدير فقط)
- POST /api/admin/cms/publish          نشر المسودة + نسخة + مزامنة إعدادات قديمة
- POST /api/admin/cms/revert           تراجع لنسخة سابقة (ينشرها كنسخة جديدة)
- GET  /api/admin/cms/preview          المسودة لمعاينة المدير فقط
- POST /api/admin/cms/announcements/<id>/stop   إيقاف فوري في المسودة والمنشور
- POST /api/admin/cms/upload-image     رفع صورة مضغوطة -> data URL
- POST /api/admin/cms/templates/<id>/send       إرسال قالب توعية بتأكيد وعدد مطابق

قواعد صارمة: روابط داخلية أو http(s) فقط، ألوان بصيغة آمنة، نصوص
مقصوصة، صفحات الحسابات/السجلات noindex إجباريًا، والإحصاءات في
الرئيسية محسوبة من الدليل الفعلي في الواجهة لا من نص CMS.
"""
import base64
import copy
import re
from datetime import datetime

from flask import Blueprint, jsonify, make_response, request

from src.models.admin import AuditLog, purge_expired_admin_audit_logs
from src.models.cms import SiteCmsDocument, SiteCmsVersion
from src.models.notification import Notification
from src.models.user import User, db
from src.routes.admin import admin_only
from src.routes.settings import (
    _get_or_create_settings, _serialize_settings, normalize_facebook_url,
)

public_cms_bp = Blueprint('public_cms', __name__)
admin_cms_bp = Blueprint('admin_cms', __name__)

# صفحات لا تُفهرس أبدًا مهما اختار المدير (حسابات وسجلات خاصة).
PRIVATE_PATH_PREFIXES = (
    '/dashboard', '/admin', '/medical-record', '/clinical-summary',
    '/account-settings', '/appointments', '/consultations', '/prescriptions',
    '/medications', '/medication-orders', '/lab-requests', '/radiology-orders',
    '/family-health', '/vaccinations', '/mental-health/chat', '/doctor/',
    '/public-record', '/auth/', '/login', '/register', '/forgot-password',
    '/pending', '/nursing',
)

PUBLIC_SEO_PAGES = [
    ('/', 'الرئيسية'), ('/doctors', 'الأطباء'), ('/hospitals', 'الدليل الطبي'),
    ('/services', 'الخدمات'), ('/blood-bank', 'بنك الدم'),
    ('/emergency', 'الطوارئ'), ('/mental-health', 'الصحة النفسية'),
    ('/symptom-checker', 'فاحص الأعراض'), ('/ai-assistant', 'المساعد الذكي'),
    ('/pharmacies', 'الصيدليات'), ('/labs-directory', 'معامل التحاليل'),
    ('/radiology-centers', 'مراكز الأشعة'), ('/privacy', 'الخصوصية'),
    ('/terms', 'الشروط'),
]

# ادعاءات غير مثبتة في النصوص القديمة تُستبدل بنص محايد عند التأسيس.
_CLAIM_REPLACEMENTS = {
    'منصة الرعاية الصحية الشاملة رقم #1': 'منصة الرعاية الصحية الشاملة',
}

_COLOR_RE = re.compile(r'^(#[0-9a-fA-F]{3,8}|oklch\([\d\s.%/]+\)|rgb\(\d{1,3},\s*\d{1,3},\s*\d{1,3}\))$')
_ID_RE = re.compile(r'^[a-z0-9_-]{1,40}$')


def _s(value, cap=500):
    return str(value or '').strip()[:cap]


def _url(value, cap=600):
    v = _s(value, cap)
    if not v:
        return ''
    if v.startswith('/') and not v.startswith('//'):
        return v
    if v.startswith(('https://', 'http://')):
        return v
    if v.startswith('data:image/') and len(v) <= 900_000:
        return v
    return ''


def _color(value, fallback):
    v = _s(value, 60)
    return v if _COLOR_RE.match(v) else fallback


def _bool(value, default=False):
    return value if isinstance(value, bool) else default


def default_document(settings=None):
    s = settings or {}
    badge = _CLAIM_REPLACEMENTS.get(s.get('hero_badge'), s.get('hero_badge') or 'صحتي — رعايتك الصحية في مكان واحد')
    return {
        'identity': {
            'site_name': s.get('site_name') or 'صحتي',
            'site_description': s.get('site_description') or '',
            'logo_url': '', 'favicon_url': '', 'hero_image_url': '',
            'theme_primary': s.get('theme_primary') or 'oklch(0.55 0.18 245)',
            'theme_primary_dark': s.get('theme_primary_dark') or 'oklch(0.55 0.18 245)',
            'default_theme': s.get('default_theme') or 'light',
        },
        'home': {
            'hero_badge': badge,
            'hero_title_line1': s.get('hero_title_line1') or 'صحتك كلها',
            'hero_title_line2': s.get('hero_title_line2') or 'في مكان واحد',
            'hero_subtitle': s.get('hero_subtitle') or 'ابحث عن طبيب أو خدمة طبية، تابع ملفك وأدويتك، واسأل المساعد الذكي — من مكان واحد وبدون تعقيد.',
            'hero_primary_label': 'ابحث عن طبيب', 'hero_primary_link': '/doctors',
            'hero_secondary_label': 'اسأل المساعد الذكي', 'hero_secondary_link': '/ai-assistant',
            'sections': [
                {'id': 'specialties', 'title': 'ابحث حسب التخصص', 'subtitle': '', 'visible': True, 'cards': []},
                {'id': 'features', 'title': 'لماذا تختار صحتي؟', 'subtitle': 'خدمات تساعدك في حياتك الصحية اليومية', 'visible': True, 'cards': [
                    {'title': 'حجز المواعيد', 'text': 'احجز موعدك مع الأطباء المسجلين في المنصة', 'link': '/doctors', 'image_url': ''},
                    {'title': 'استشارات طبية', 'text': 'استشارة طبية عن بُعد مع أطباء معتمدين في المنصة', 'link': '/doctors', 'image_url': ''},
                    {'title': 'الصحة النفسية', 'text': 'تحدث مع مساعد نفسي أو ابحث عن طبيب نفسي', 'link': '/mental-health', 'image_url': ''},
                    {'title': 'المساعد الذكي', 'text': 'مساعد معلوماتي للإجابة عن أسئلتك الصحية العامة', 'link': '/ai-assistant', 'image_url': ''},
                    {'title': 'أمان البيانات', 'text': 'ملفك الطبي لا يظهر إلا لحسابك ومن تسمح له', 'link': '/privacy', 'image_url': ''},
                    {'title': 'الطوارئ', 'text': 'بطاقة طوارئ وتنبيه لجهات اتصالك مع موقعك — وفي الخطر اتصل بـ 123', 'link': '/emergency', 'image_url': ''},
                ]},
                {'id': 'services', 'title': 'خدماتنا الطبية', 'subtitle': 'كل ما تحتاجه في مكان واحد', 'visible': True, 'cards': [
                    {'title': 'التحاليل المخبرية', 'text': 'طلب التحاليل وعرض النتائج', 'link': '/lab-requests', 'image_url': ''},
                    {'title': 'الأشعة والتصوير', 'text': 'طلبات الأشعة ومتابعة النتائج', 'link': '/radiology', 'image_url': ''},
                    {'title': 'متابعة الأدوية', 'text': 'نظّم جرعاتك واستقبل تنبيهات بمواعيدها', 'link': '/medications', 'image_url': ''},
                    {'title': 'الوصفات الطبية', 'text': 'عرض وإدارة وصفاتك الطبية', 'link': '/prescriptions', 'image_url': ''},
                    {'title': 'الملف الطبي', 'text': 'سجلاتك الطبية في مكان واحد', 'link': '/medical-record', 'image_url': ''},
                    {'title': 'صحة الأسرة', 'text': 'متابعة الصحة لجميع أفراد العائلة', 'link': '/family-health', 'image_url': ''},
                ]},
                {'id': 'doctors', 'title': 'أطباء على المنصة', 'subtitle': 'رعاية موثوقة', 'visible': True, 'cards': []},
                {'id': 'contact', 'title': 'خدمة العملاء والشكاوى والاقتراحات', 'subtitle': 'رأيك يهمنا — نتابع جميع الرسائل ونرد عليها في أقرب وقت', 'visible': True, 'cards': []},
                {'id': 'cta', 'title': 'ابدأ رحلتك الصحية اليوم', 'subtitle': 'أنشئ حسابك وتابع ملفك الطبي ومواعيدك من مكان واحد', 'visible': True, 'cards': []},
            ],
        },
        'nav': {'links': [
            {'label': 'الأطباء', 'link': '/doctors', 'visible': True},
            {'label': 'الدليل الطبي', 'link': '/hospitals', 'visible': True},
            {'label': 'الخدمات', 'link': '/services', 'visible': True},
            {'label': 'الطوارئ', 'link': '/emergency', 'visible': True},
        ]},
        'footer': {
            'about': s.get('footer_about') or '', 'address': s.get('footer_address') or '',
            'copyright': s.get('footer_copyright') or '', 'developer': s.get('footer_developer') or '',
            'contact_email': s.get('contact_email') or 'saheaty@gmail.com',
            'contact_phone': s.get('contact_phone') or '',
            'social_facebook': normalize_facebook_url(s.get('social_facebook')),
            'social_x': '', 'social_instagram': '', 'social_youtube': '', 'social_whatsapp': '',
            'links': [],
            'legal_links': [
                {'label': 'سياسة الخصوصية', 'link': '/privacy', 'visible': True},
                {'label': 'الشروط والأحكام', 'link': '/terms', 'visible': True},
            ],
        },
        'seo': {'pages': [
            {'path': path, 'label': label,
             'title': s.get('seo_title') or 'صحتي' if path == '/' else f'{label} | صحتي',
             'description': s.get('seo_description') or '' if path == '/' else '',
             'canonical': '', 'og_image': '', 'index': True}
            for path, label in PUBLIC_SEO_PAGES
        ]},
        'announcements': ([{
            'id': 'legacy', 'text': s.get('announcement_text'), 'link': '',
            'level': 'info', 'audience': 'all', 'enabled': True,
            'starts_at': '', 'ends_at': '',
        }] if s.get('announcement_enabled') and s.get('announcement_text') else []),
        'templates': [
            {'id': 'welcome', 'name': 'ترحيب بالمستخدمين', 'title': 'أهلًا بك في صحتي',
             'body': 'تابع ملفك الطبي ومواعيدك من لوحة التحكم.', 'audience': 'patients', 'enabled': True},
            {'id': 'maintenance', 'name': 'تنبيه صيانة', 'title': 'تنبيه صيانة مجدولة',
             'body': 'قد تتأثر بعض الخدمات مؤقتًا أثناء الصيانة.', 'audience': 'all', 'enabled': True},
        ],
    }


def _clean_links(items, cap=20):
    out = []
    for item in (items or [])[:cap]:
        if not isinstance(item, dict):
            continue
        label, link = _s(item.get('label'), 80), _url(item.get('link'))
        if label and link:
            out.append({'label': label, 'link': link, 'visible': _bool(item.get('visible'), True)})
    return out


def sanitize_document(raw, settings=None, base_document=None):
    """وثيقة نظيفة بالكامل من مدخل غير موثوق — مفاتيح معروفة فقط.

    عند تمرير base_document تُدمج المسودة الجزئية فوقها، فالحقول
    الغائبة تحتفظ بقيمها الحالية بدل الرجوع للافتراضي وتصفيرها.
    """
    base = (sanitize_document(base_document, settings=settings)
            if isinstance(base_document, dict) else default_document(settings))
    if not isinstance(raw, dict):
        return base
    doc = copy.deepcopy(base)

    ident = raw.get('identity') or {}
    if isinstance(ident, dict):
        for key in ('site_name', 'site_description'):
            if key in ident:
                doc['identity'][key] = _s(ident[key], 300)
        for key in ('logo_url', 'favicon_url', 'hero_image_url'):
            if key in ident:
                doc['identity'][key] = _url(ident[key], 900_000)
        doc['identity']['theme_primary'] = _color(ident.get('theme_primary'), doc['identity']['theme_primary'])
        doc['identity']['theme_primary_dark'] = _color(ident.get('theme_primary_dark'), doc['identity']['theme_primary_dark'])
        if ident.get('default_theme') in ('light', 'dark'):
            doc['identity']['default_theme'] = ident['default_theme']

    home = raw.get('home') or {}
    if isinstance(home, dict):
        for key in ('hero_badge', 'hero_title_line1', 'hero_title_line2', 'hero_subtitle',
                    'hero_primary_label', 'hero_secondary_label'):
            if key in home:
                doc['home'][key] = _CLAIM_REPLACEMENTS.get(_s(home[key], 400), _s(home[key], 400))
        for key in ('hero_primary_link', 'hero_secondary_link'):
            if key in home:
                doc['home'][key] = _url(home[key]) or doc['home'][key]
        if isinstance(home.get('sections'), list):
            known = {sec['id']: sec for sec in doc['home']['sections']}
            sections = []
            for item in home['sections'][:12]:
                if not isinstance(item, dict) or item.get('id') not in known:
                    continue
                sec = copy.deepcopy(known[item['id']])
                if 'title' in item:
                    sec['title'] = _s(item.get('title'), 160) or sec['title']
                if 'subtitle' in item:
                    sec['subtitle'] = _s(item.get('subtitle'), 400)
                if 'visible' in item:
                    sec['visible'] = _bool(item.get('visible'), sec['visible'])
                if isinstance(item.get('cards'), list):
                    cards = []
                    for card in item['cards'][:12]:
                        if not isinstance(card, dict):
                            continue
                        title = _s(card.get('title'), 120)
                        if title:
                            cards.append({'title': title, 'text': _s(card.get('text'), 400),
                                          'link': _url(card.get('link')),
                                          'image_url': _url(card.get('image_url'), 900_000)})
                    sec['cards'] = cards
                sections.append(sec)
            # قسم ناقص من المسودة يرجع في آخر الترتيب — لا حذف وظيفة.
            for sec in doc['home']['sections']:
                if sec['id'] not in {x['id'] for x in sections}:
                    sections.append(sec)
            doc['home']['sections'] = sections

    nav = raw.get('nav') or {}
    if isinstance(nav, dict) and isinstance(nav.get('links'), list):
        links = _clean_links(nav['links'], 12)
        if links:
            doc['nav']['links'] = links

    footer = raw.get('footer') or {}
    if isinstance(footer, dict):
        for key in ('about', 'address', 'copyright', 'developer', 'contact_email', 'contact_phone'):
            if key in footer:
                doc['footer'][key] = _s(footer[key], 500)
        if 'yahoo' in doc['footer']['contact_email'].lower():
            doc['footer']['contact_email'] = 'saheaty@gmail.com'
        for key in ('social_facebook', 'social_x', 'social_instagram', 'social_youtube', 'social_whatsapp'):
            if key in footer:
                url = _url(footer[key])
                if key == 'social_facebook':
                    doc['footer'][key] = normalize_facebook_url(url)
                else:
                    doc['footer'][key] = '' if '/share/' in url else url
        if isinstance(footer.get('links'), list):
            doc['footer']['links'] = _clean_links(footer['links'])
        if isinstance(footer.get('legal_links'), list) and _clean_links(footer['legal_links'], 8):
            doc['footer']['legal_links'] = _clean_links(footer['legal_links'], 8)

    seo = raw.get('seo') or {}
    if isinstance(seo, dict) and isinstance(seo.get('pages'), list):
        by_path = {p['path']: p for p in doc['seo']['pages']}
        for item in seo['pages'][:40]:
            if not isinstance(item, dict):
                continue
            path = _s(item.get('path'), 120)
            if path not in by_path:
                continue  # صفحات عامة معروفة فقط؛ الخاصة noindex إجباريًا أدناه
            page = by_path[path]
            if 'title' in item:
                page['title'] = _s(item.get('title'), 160) or page['title']
            if 'description' in item:
                page['description'] = _s(item.get('description'), 400)
            if 'canonical' in item:
                page['canonical'] = _url(item.get('canonical'))
            if 'og_image' in item:
                page['og_image'] = _url(item.get('og_image'), 900_000)
            if 'index' in item:
                page['index'] = _bool(item.get('index'), page['index'])
    for page in doc['seo']['pages']:
        if page['path'].startswith(PRIVATE_PATH_PREFIXES):
            page['index'] = False

    if isinstance(raw.get('announcements'), list):
        items = []
        for item in raw['announcements'][:20]:
            if not isinstance(item, dict) or not _s(item.get('text'), 400):
                continue
            items.append({
                'id': item['id'] if _ID_RE.match(str(item.get('id') or '')) else f"ann{len(items)+1}",
                'text': _s(item.get('text'), 400), 'link': _url(item.get('link')),
                'level': item.get('level') if item.get('level') in ('info', 'warning', 'urgent') else 'info',
                'audience': item.get('audience') if item.get('audience') in ('all', 'guests', 'patients', 'providers') else 'all',
                'enabled': _bool(item.get('enabled'), True),
                'starts_at': _s(item.get('starts_at'), 40), 'ends_at': _s(item.get('ends_at'), 40),
            })
        doc['announcements'] = items

    if isinstance(raw.get('templates'), list):
        items = []
        for item in raw['templates'][:30]:
            if not isinstance(item, dict) or not _s(item.get('title'), 160):
                continue
            items.append({
                'id': item['id'] if _ID_RE.match(str(item.get('id') or '')) else f"tpl{len(items)+1}",
                'name': _s(item.get('name'), 120) or _s(item.get('title'), 120),
                'title': _s(item.get('title'), 160), 'body': _s(item.get('body'), 1000),
                'audience': item.get('audience') if item.get('audience') in ('all', 'patients', 'providers') else 'all',
                'enabled': _bool(item.get('enabled'), True),
            })
        doc['templates'] = items
    return doc


def _ensure_tables():
    for model in (SiteCmsDocument, SiteCmsVersion):
        try:
            model.__table__.create(db.engine, checkfirst=True)
        except Exception:
            db.session.rollback()


def _get_document():
    _ensure_tables()
    try:
        row = SiteCmsDocument.query.order_by(SiteCmsDocument.id.asc()).first()
    except Exception:
        db.session.rollback()
        _ensure_tables()
        row = SiteCmsDocument.query.order_by(SiteCmsDocument.id.asc()).first()
    if row is None:
        settings = _serialize_settings(_get_or_create_settings())
        doc = default_document(settings)
        row = SiteCmsDocument(draft_json=doc, published_json=copy.deepcopy(doc), version=0)
        db.session.add(row)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            row = SiteCmsDocument.query.order_by(SiteCmsDocument.id.asc()).first()
    return row


def _audit(user, action, description):
    try:
        db.session.add(AuditLog(
            user_id=user.id, user_email=user.email, user_type=user.user_type,
            action=action, resource='website_cms', description=description,
            ip_address=request.remote_addr,
            user_agent=(request.headers.get('User-Agent') or '')[:400],
        ))
    except Exception:
        pass


def _active_announcements(doc):
    now = datetime.utcnow().isoformat()
    out = []
    for item in doc.get('announcements') or []:
        if not item.get('enabled'):
            continue
        if item.get('starts_at') and item['starts_at'] > now:
            continue
        if item.get('ends_at') and item['ends_at'] < now:
            continue
        out.append(item)
    return out


def _sync_legacy_settings(doc):
    """مزامنة الحقول القديمة حتى يرى المستهلكون الحاليون النشر فورًا."""
    row = _get_or_create_settings()
    ident, home, footer = doc['identity'], doc['home'], doc['footer']
    row.site_name = ident['site_name'] or row.site_name
    row.site_description = ident['site_description']
    row.theme_primary = ident['theme_primary']
    row.theme_primary_dark = ident['theme_primary_dark']
    row.default_theme = ident['default_theme']
    row.hero_badge = home['hero_badge']
    row.hero_title_line1 = home['hero_title_line1']
    row.hero_title_line2 = home['hero_title_line2']
    row.hero_subtitle = home['hero_subtitle']
    row.footer_about = footer['about']
    row.footer_address = footer['address']
    row.footer_copyright = footer['copyright']
    row.footer_developer = footer['developer']
    row.contact_email = footer['contact_email'] or 'saheaty@gmail.com'
    row.contact_phone = footer['contact_phone']
    row.social_facebook = footer['social_facebook']
    home_seo = next((p for p in doc['seo']['pages'] if p['path'] == '/'), None)
    if home_seo:
        row.seo_title = home_seo['title']
        row.seo_description = home_seo['description']
    active = _active_announcements(doc)
    row.announcement_enabled = bool(active)
    row.announcement_text = active[0]['text'] if active else ''


def _audience_query(audience):
    query = User.query.filter(User.is_active.is_(True))
    if audience == 'patients':
        query = query.filter(User.user_type == 'patient')
    elif audience == 'providers':
        query = query.filter(User.user_type.in_(
            ('doctor', 'pharmacy', 'lab', 'radiology_center', 'hospital', 'nurse', 'blood_bank')))
    else:
        query = query.filter(~User.user_type.in_(('admin', 'super_admin')))
    return query


def _public_cms_payload():
    row = _get_document()
    doc = sanitize_document(row.published_json)
    doc['announcements'] = _active_announcements(doc)
    doc.pop('templates', None)  # قوالب داخلية لا تخرج للزوار
    return row, doc


def _cache_public(response):
    # محتوى عام فقط (إعدادات/CMS منشور) — كاش حافة قصير يخفف
    # ضربات قاعدة البيانات عند كل فتح، والنشر يظهر خلال ثوانٍ.
    response.headers['Cache-Control'] = (
        'public, s-maxage=15, stale-while-revalidate=60')
    return response


@public_cms_bp.route('/cms', methods=['GET'])
def get_public_cms():
    row, doc = _public_cms_payload()
    return _cache_public(make_response(
        jsonify({'success': True, 'version': row.version, 'cms': doc}), 200))


@public_cms_bp.route('/bootstrap', methods=['GET'])
def get_public_bootstrap():
    """إعدادات + CMS المنشور في طلب واحد بدل طلبين عند بدء الموقع."""
    row, doc = _public_cms_payload()
    settings = _serialize_settings(_get_or_create_settings())
    return _cache_public(make_response(jsonify({
        'success': True, 'version': row.version,
        'settings': settings, 'cms': doc,
    }), 200))


@admin_cms_bp.route('/cms', methods=['GET'])
@admin_only
def get_admin_cms(current_user):
    row = _get_document()
    versions = (SiteCmsVersion.query.order_by(SiteCmsVersion.version.desc())
                .limit(20).all())
    purge_expired_admin_audit_logs()
    db.session.commit()
    audit = (AuditLog.query.filter_by(resource='website_cms')
             .order_by(AuditLog.created_at.desc()).limit(30).all())
    return jsonify({
        'success': True, 'version': row.version,
        'draft': sanitize_document(row.draft_json),
        'published': sanitize_document(row.published_json),
        'draft_updated_by': row.draft_updated_by,
        'draft_updated_at': row.draft_updated_at.isoformat() if row.draft_updated_at else None,
        'published_by': row.published_by,
        'published_at': row.published_at.isoformat() if row.published_at else None,
        'versions': [v.meta() for v in versions],
        'audit': [{'action': a.action, 'description': a.description,
                   'user_email': a.user_email,
                   'created_at': (a.created_at.isoformat() + 'Z') if a.created_at else None}
                  for a in audit],
        'audience_counts': {key: _audience_query(key).count()
                            for key in ('all', 'patients', 'providers')},
        'private_paths': list(PRIVATE_PATH_PREFIXES),
    }), 200


@admin_cms_bp.route('/cms/draft', methods=['PUT'])
@admin_only
def save_draft(current_user):
    data = request.get_json(silent=True) or {}
    row = _get_document()
    row.draft_json = sanitize_document(data.get('document'), base_document=row.draft_json)
    row.draft_updated_by = current_user.email
    row.draft_updated_at = datetime.utcnow()
    _audit(current_user, 'cms_draft_save', 'حفظ مسودة محتوى الموقع')
    db.session.commit()
    return jsonify({'success': True, 'draft': row.draft_json}), 200


def _publish(row, user, note=''):
    row.published_json = copy.deepcopy(row.draft_json)
    row.version = (row.version or 0) + 1
    row.published_by = user.email
    row.published_at = datetime.utcnow()
    db.session.add(SiteCmsVersion(
        version=row.version, document_json=copy.deepcopy(row.published_json),
        published_by=user.email, note=_s(note, 200)))
    _sync_legacy_settings(row.published_json)
    _audit(user, 'cms_publish', f'نشر محتوى الموقع نسخة {row.version}')
    db.session.commit()
    return row.version


@admin_cms_bp.route('/cms/publish', methods=['POST'])
@admin_only
def publish(current_user):
    data = request.get_json(silent=True) or {}
    row = _get_document()
    if isinstance(data.get('document'), dict):
        row.draft_json = sanitize_document(data['document'], base_document=row.draft_json)
        row.draft_updated_by = current_user.email
        row.draft_updated_at = datetime.utcnow()
    version = _publish(row, current_user, data.get('note') or '')
    return jsonify({'success': True, 'version': version,
                    'published': row.published_json}), 200


@admin_cms_bp.route('/cms/revert', methods=['POST'])
@admin_only
def revert(current_user):
    data = request.get_json(silent=True) or {}
    try:
        target = int(data.get('version'))
    except (TypeError, ValueError):
        return jsonify({'success': False, 'message': 'رقم نسخة غير صالح'}), 400
    record = SiteCmsVersion.query.filter_by(version=target).first()
    if record is None:
        return jsonify({'success': False, 'message': 'النسخة غير موجودة'}), 404
    row = _get_document()
    row.draft_json = sanitize_document(record.document_json, base_document=row.published_json)
    version = _publish(row, current_user, f'تراجع إلى نسخة {target}')
    return jsonify({'success': True, 'version': version,
                    'published': row.published_json}), 200


@admin_cms_bp.route('/cms/preview', methods=['GET'])
@admin_only
def preview(current_user):
    row = _get_document()
    doc = sanitize_document(row.draft_json)
    doc['announcements'] = _active_announcements(doc)
    doc.pop('templates', None)
    return jsonify({'success': True, 'preview': True, 'cms': doc}), 200


@admin_cms_bp.route('/cms/announcements/<ann_id>/stop', methods=['POST'])
@admin_only
def stop_announcement(current_user, ann_id):
    row = _get_document()
    for field in ('draft_json', 'published_json'):
        doc = sanitize_document(getattr(row, field))
        for item in doc['announcements']:
            if item['id'] == ann_id:
                item['enabled'] = False
        setattr(row, field, doc)
    _sync_legacy_settings(row.published_json)
    _audit(current_user, 'cms_announcement_stop', f'إيقاف إعلان {ann_id} فورًا')
    db.session.commit()
    return jsonify({'success': True}), 200


@admin_cms_bp.route('/cms/upload-image', methods=['POST'])
@admin_only
def upload_image(current_user):
    file = request.files.get('file')
    if file is None:
        return jsonify({'success': False, 'message': 'لا توجد صورة'}), 400
    raw = file.read()
    if not raw or len(raw) > 8 * 1024 * 1024:
        return jsonify({'success': False, 'message': 'حجم الصورة غير مقبول (حتى 8MB)'}), 400
    try:
        from src.services.image_compress import compress_image_bytes
        out, ext, _info = compress_image_bytes(raw, kind='profile')
    except Exception:
        return jsonify({'success': False, 'message': 'ملف غير صالح كصورة'}), 400
    mime = 'image/webp' if ext == 'webp' else f'image/{ext}'
    data_url = f'data:{mime};base64,' + base64.b64encode(out).decode()
    if len(data_url) > 900_000:
        return jsonify({'success': False, 'message': 'الصورة بعد الضغط ما زالت كبيرة'}), 400
    _audit(current_user, 'cms_image_upload', 'رفع صورة محتوى مضغوطة')
    db.session.commit()
    return jsonify({'success': True, 'url': data_url}), 200


@admin_cms_bp.route('/cms/templates/<tpl_id>/send', methods=['POST'])
@admin_only
def send_template(current_user, tpl_id):
    """إرسال توعية/تشغيلية فقط — لا علاقة برسائل حالة مريض بعينه."""
    data = request.get_json(silent=True) or {}
    if data.get('confirm') is not True:
        return jsonify({'success': False,
                        'message': 'يلزم تأكيد صريح قبل الإرسال الجماعي'}), 400
    row = _get_document()
    doc = sanitize_document(row.published_json)
    template = next((t for t in doc['templates'] if t['id'] == tpl_id), None)
    if template is None or not template['enabled']:
        return jsonify({'success': False, 'message': 'القالب غير موجود أو معطّل — انشره أولًا'}), 404
    audience = data.get('audience') if data.get('audience') in ('all', 'patients', 'providers') else template['audience']
    users = _audience_query(audience).all()
    if data.get('expected_count') != len(users):
        return jsonify({'success': False,
                        'message': f'عدد المستهدفين تغيّر ({len(users)}) — راجع وأكّد من جديد',
                        'recipient_count': len(users)}), 409
    for user in users:
        db.session.add(Notification(
            user_id=user.id, title=template['title'], message=template['body'],
            type='announcement', reference_type='cms_template'))
    _audit(current_user, 'cms_template_send',
           f"إرسال قالب {tpl_id} إلى {len(users)} مستخدم ({audience})")
    db.session.commit()
    return jsonify({'success': True, 'sent': len(users)}), 200
