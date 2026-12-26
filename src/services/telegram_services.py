"""Telegram all-services stage 1: menu + linked-owner read snapshots.

PostgreSQL reads go through sahty_private.telegram_read_snapshot with the
restricted role. SQLite is test-only ORM. No writes except notification
preferences, which reuse telegram_linking.set_preference.
"""
import os
from sqlalchemy import text
from src.models.user import db
from src.services import telegram_linking as tg

MENU = [
    ['🔔 إشعاراتي', '📅 مواعيدي'],
    ['🧾 طلباتي', '💊 أدويتي'],
    ['🩺 ملفي الطبي', '👨‍⚕️ الأطباء والدليل'],
    ['🤖 المساعد الطبي', '🧠 الصحة النفسية'],
    ['⭐ التقييم', '🛟 خدمة العملاء'],
    ['🧾 طلب جديد', '📖 كل الخدمات'],
    ['⚙️ إعدادات الإشعارات', '🏠 القائمة الرئيسية'],
    ['✖️ إغلاق القائمة'],
]
SECTIONS = {
    '🔔 إشعاراتي': 'notifications', '/notifications': 'notifications',
    '📅 مواعيدي': 'appointments', '/appointments': 'appointments',
    '🧾 طلباتي': 'orders', '/orders': 'orders',
    '💊 أدويتي': 'medications', '/medications': 'medications',
    '🩺 ملفي الطبي': 'medical', '/medical': 'medical',
}
PREF_LABELS = {
    'order_status': 'إشعارات الطلبات',
    'appointments': 'إشعارات المواعيد',
    'lab_results': 'إشعارات النتائج',
}
_ensured = False


def reply_markup():
    # Ahmed: menu is NOT always open. It opens only on /menu, /start
    # or the menu button, and hides after a choice (one-time).
    return {'keyboard': [[{'text': x} for x in row] for row in MENU],
            'resize_keyboard': True, 'is_persistent': False,
            'one_time_keyboard': True}


def remove_markup():
    return {'remove_keyboard': True}


def menu_text(site=None):
    # No raw site/link in text (Ahmed): the «موقع صحتي» inline
    # button is sent alongside the menu by the route.
    return ('أهلًا بيك في صحتي على تليجرام ✅\n'
            'اختار خدمة من القائمة تحت. البيانات الخاصة بتظهر '
            'للحساب المربوط بس.')


def _ensure_function():
    global _ensured
    if _ensured or db.engine.dialect.name != 'postgresql':
        return
    path = os.path.join(os.path.dirname(__file__), '..', '..', 'supabase',
                        'migrations',
                        '20261226070000_telegram_read_snapshot.sql')
    with open(path, encoding='utf-8') as handle:
        sql = handle.read()
    with db.engine.begin() as conn:
        conn.execute(text(sql))
    _ensured = True


def read_snapshot(user_id, section):
    if section not in ('notifications', 'appointments', 'orders',
                       'medications', 'medical'):
        raise tg.TelegramError('قسم غير معروف', 400)
    if db.engine.dialect.name == 'postgresql':
        _ensure_function()
        return tg._call('telegram_read_snapshot', [user_id, section])
    return _sqlite_snapshot(user_id, section)


def _sqlite_snapshot(user_id, section):
    from src.models.appointment import Appointment
    from src.models.doctor import Doctor
    from src.models.lab_radiology import LabRequest, RadiologyRequest
    from src.models.medical_record import Disease, Surgery, Vaccination
    from src.models.medication import Medication, PharmacyOrder
    from src.models.notification import Notification
    from src.models.patient import Allergy, Patient
    from src.models.professional import NursingServiceRequest
    from src.models.telegram import TelegramLink
    link = TelegramLink.query.filter(
        TelegramLink.user_id == user_id, TelegramLink.linked_at.isnot(None),
        TelegramLink.revoked_at.is_(None)).first()
    if not link:
        raise tg.TelegramError('اربط تليجرام أولًا', 400,
                               'TELEGRAM_NOT_LINKED')
    patient = Patient.query.filter_by(user_id=user_id).first()
    pid = patient.id if patient else None
    if section == 'notifications':
        rows = Notification.query.filter_by(user_id=user_id).order_by(
            Notification.created_at.desc()).limit(10).all()
        items = [{'title': r.title, 'message': r.message,
                  'is_read': bool(r.is_read)} for r in rows]
    elif section == 'appointments' and pid:
        rows = Appointment.query.filter_by(patient_id=pid).order_by(
            Appointment.appointment_date).limit(10).all()
        items = []
        for r in rows:
            d = db.session.get(Doctor, r.doctor_id)
            items.append({'id': r.id,
                          'doctor': f'{d.first_name} {d.last_name}' if d else '',
                          'specialization': d.specialization if d else None,
                          'appointment_date': str(r.appointment_date),
                          'status': r.status, 'fee': r.fee})
    elif section == 'orders':
        items = []
        for r in LabRequest.query.filter_by(
                requesting_user_id=user_id).limit(10):
            items.append({'kind': 'lab', 'id': r.id, 'title': r.test_name,
                          'status': r.flow_status or r.status,
                          'total_egp': r.total_egp})
        for r in RadiologyRequest.query.filter_by(
                requesting_user_id=user_id).limit(10):
            items.append({'kind': 'radiology', 'id': r.id,
                          'title': r.scan_type,
                          'status': r.flow_status or r.status,
                          'total_egp': r.total_egp})
        if pid:
            for r in PharmacyOrder.query.filter_by(patient_id=pid).limit(10):
                items.append({'kind': 'pharmacy', 'id': r.id,
                              'title': 'طلب صيدلية',
                              'status': r.flow_status or r.status,
                              'total_egp': r.total_egp})
        for r in NursingServiceRequest.query.filter(
                (NursingServiceRequest.patient_id == user_id) |
                (NursingServiceRequest.requested_by_user_id == user_id)
        ).limit(10):
            items.append({'kind': 'home_care', 'id': r.id,
                          'title': r.service_type,
                          'status': r.flow_status or r.status,
                          'total_egp': r.total_egp})
        items = items[:10]
    elif section == 'medications' and pid:
        rows = Medication.query.filter_by(patient_id=pid).filter(
            Medication.is_active.isnot(False)).limit(20).all()
        items = [{'id': r.id, 'name': r.name, 'dosage': r.dosage,
                  'frequency': r.frequency, 'instructions': r.instructions,
                  'reminder_enabled': bool(r.reminder_enabled),
                  'times': sorted(s.time_of_day.strftime('%H:%M')
                                   for s in r.schedules if s.is_active)}
                 for r in rows if not r.is_completed]
    elif section == 'medical' and pid:
        return {'section': section,
                'patient': {'name': f'{patient.first_name} {patient.last_name}',
                            'blood_type': patient.blood_type,
                            'height': patient.height,
                            'weight': patient.weight},
                'allergies': [r.allergen for r in Allergy.query.filter_by(patient_id=pid)],
                'diseases': [r.name for r in Disease.query.filter_by(patient_id=pid)],
                'surgeries': [r.name for r in Surgery.query.filter_by(patient_id=pid)],
                'vaccinations': [r.vaccine_name for r in Vaccination.query.filter_by(patient_id=pid)],
                'medications': [r.name for r in Medication.query.filter_by(patient_id=pid)
                                if r.is_active is not False and not r.is_completed
                                and r.in_medical_record is not False],
                'counts': {}}
    else:
        items = []
    return {'section': section, 'items': items}


def _join(values):
    values = [str(v) for v in (values or []) if v]
    return '، '.join(values) if values else 'غير مسجل'


def format_snapshot(data, site):
    section = data.get('section')
    items = data.get('items') or []
    if section == 'medical':
        p = data.get('patient') or {}
        counts = data.get('counts') or {}
        return ('🩺 ملفي الطبي\n'
                f"الاسم: {p.get('name') or 'غير مسجل'}\n"
                f"فصيلة الدم: {p.get('blood_type') or 'غير مسجلة'}\n"
                f"الطول: {p.get('height') or 'غير مسجل'} | "
                f"الوزن: {p.get('weight') or 'غير مسجل'}\n"
                f"الحساسية: {_join(data.get('allergies'))}\n"
                f"الأمراض: {_join(data.get('diseases'))}\n"
                f"العمليات: {_join(data.get('surgeries'))}\n"
                f"التطعيمات: {_join(data.get('vaccinations'))}\n"
                f"الأدوية: {_join(data.get('medications'))}\n"
                f"تحاليل مسجلة: {counts.get('lab_tests', 0)} | "
                f"أشعة: {counts.get('radiology', 0)} | "
                f"قياسات: {counts.get('vitals', 0)}\n"
                'الملف الكامل تقدر تفتحه من زر «موقع صحتي» تحت.')
    titles = {'notifications': '🔔 إشعاراتي', 'appointments': '📅 مواعيدي',
              'orders': '🧾 طلباتي', 'medications': '💊 أدويتي'}
    if not items:
        return f"{titles.get(section, 'صحتي')}\nلا يوجد شيء مسجل حاليًا."
    lines = [titles.get(section, 'صحتي')]
    kinds = {'lab': 'معمل', 'radiology': 'أشعة', 'pharmacy': 'صيدلية',
             'home_care': 'زيارة منزلية'}
    for item in items[:10]:
        if section == 'notifications':
            mark = '' if item.get('is_read') else '• جديد: '
            lines.append(f"{mark}{item.get('title')}\n{item.get('message')}")
        elif section == 'appointments':
            fee = (f" | الرسوم: {item['fee']} جنيه"
                   if item.get('fee') is not None else ' | الرسوم غير معلنة')
            lines.append(f"#{item.get('id')} {item.get('doctor') or 'طبيب'}"
                         f" ({item.get('specialization') or ''})\n"
                         f"{item.get('appointment_date')} | "
                         f"{item.get('status')}{fee}")
        elif section == 'orders':
            total = (f"{item['total_egp']} جنيه"
                     if item.get('total_egp') is not None
                     else 'السعر يحدد عند الطلب')
            lines.append(f"{kinds.get(item.get('kind'), item.get('kind'))} "
                         f"#{item.get('id')}: {item.get('title')}\n"
                         f"الحالة: {item.get('status')} | {total}")
        elif section == 'medications':
            dose = ' '.join(x for x in [item.get('dosage'),
                                        item.get('frequency')] if x)
            times = '، '.join(item.get('times') or [])
            lines.append(f"{item.get('name')}"
                         + (f" — {dose}" if dose else '')
                         + (f"\nمواعيد التذكير: {times}" if times else ''))
    return '\n\n'.join(lines)[:3900]


def preference_text(settings):
    prefs = settings.get('preferences') or {}
    lines = ['⚙️ إعدادات إشعارات تليجرام']
    for key, label in PREF_LABELS.items():
        lines.append(f"{label}: {'شغالة ✅' if prefs.get(key) else 'مقفولة'}")
    lines.append('للتغيير اكتب مثلًا: تشغيل إشعارات الطلبات أو إيقاف إشعارات المواعيد')
    return '\n'.join(lines)


def parse_preference(text_value):
    value = (text_value or '').strip()
    for key, label in PREF_LABELS.items():
        if value == f'تشغيل {label}':
            return key, True
        if value == f'إيقاف {label}':
            return key, False
    return None
