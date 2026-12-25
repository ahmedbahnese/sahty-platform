"""دفعة إصلاحات الملف الطبي 4-9: مخطط ذاتي + قواعد مشتركة لكل مسارات الإدخال.

- تاريخ الميلاد منفصل عن التسجيل؛ الحسابات القديمة التي حُفظ لها يوم
  الإنشاء كتاريخ ميلاد تُفرَّغ وتُعلَّم لتصحيح المستخدم، بلا تاريخ مخترع.
- أدوية الملف مرتبطة بجدول تذكير واحد (نفس جدول صفحة المتابعة).
- تحاليل: تواريخ طلب/عينة/نتيجة + حالة سير عمل + سجل تغيير.
لا alembic عند الإقلاع في الإنتاج، لذا الإنشاء الذاتي هنا مرة واحدة.
"""
import json
import re
from datetime import date, datetime, time

from sqlalchemy import inspect, text

from src.models.user import db

_ensured = False

LAB_WORKFLOW = ('pending', 'in_progress', 'completed', 'cancelled')
LAB_WORKFLOW_LABELS = {
    'pending': 'قيد الانتظار', 'in_progress': 'جارٍ التنفيذ',
    'completed': 'مكتمل', 'cancelled': 'ملغي',
}
# انتقالات مسموحة؛ التصحيح بعد الاكتمال/الإلغاء ممكن لكنه يُسجَّل دائمًا.
LAB_TRANSITIONS = {
    'pending': {'pending', 'in_progress', 'completed', 'cancelled'},
    'in_progress': {'in_progress', 'pending', 'completed', 'cancelled'},
    'completed': {'completed', 'in_progress', 'cancelled'},
    'cancelled': {'cancelled', 'pending'},
}

_NEW_COLUMNS = {
    'patients': {'dob_needs_confirmation': 'BOOLEAN'},
    'medications': {
        'strength': 'VARCHAR(100)', 'route': 'VARCHAR(50)',
        'prescriber_name': 'VARCHAR(200)', 'reminder_enabled': 'BOOLEAN',
        'in_medical_record': 'BOOLEAN DEFAULT TRUE',
    },
    'lab_tests': {
        'requested_date': 'DATE', 'sample_date': 'DATE',
        'result_date': 'DATE', 'workflow_status': 'VARCHAR(20)',
        'status_history': 'TEXT',
    },
}
# أعمدة كانت NOT NULL وتفرض اختراع قيمة (ميلاد/جرعة/تكرار/بداية)
_DROP_NOT_NULL = {
    'patients': ('date_of_birth',),
    'medications': ('dosage', 'frequency', 'start_date'),
}


def ensure_batch2_columns(force=False):
    global _ensured
    if _ensured and not force:
        return
    try:
        inspector = inspect(db.engine)
        tables = set(inspector.get_table_names())
        is_pg = db.engine.dialect.name == 'postgresql'
        for table, columns in _NEW_COLUMNS.items():
            if table not in tables:
                continue
            existing = {c['name'] for c in inspector.get_columns(table)}
            for name, ddl in columns.items():
                if name not in existing:
                    suffix = ' IF NOT EXISTS' if is_pg else ''
                    db.session.execute(text(
                        f'ALTER TABLE {table} ADD COLUMN{suffix} {name} {ddl}'))
        if is_pg:
            for table, columns in _DROP_NOT_NULL.items():
                if table not in tables:
                    continue
                for name in columns:
                    db.session.execute(text(
                        f'ALTER TABLE {table} ALTER COLUMN {name} DROP NOT NULL'))
        db.session.commit()
        _backfill()
        _ensured = True
    except Exception:
        db.session.rollback()


def _backfill():
    """مرة واحدة فعليًا: العلامة NULL تعني لم تُعالج بعد؛ بعدها لا تُلمس
    قيمة أكّدها المستخدم ولو كانت يوم ميلاد حقيقيًا يساوي يوم التسجيل."""
    try:
        db.session.execute(text(
            "UPDATE patients SET date_of_birth = NULL, "
            "dob_needs_confirmation = TRUE "
            "WHERE dob_needs_confirmation IS NULL AND date_of_birth IS NOT NULL "
            "AND created_at IS NOT NULL "
            "AND date_of_birth = DATE(created_at)"))
        db.session.execute(text(
            "UPDATE patients SET dob_needs_confirmation = FALSE "
            "WHERE dob_needs_confirmation IS NULL AND date_of_birth IS NOT NULL"))
        db.session.execute(text(
            "UPDATE patients SET dob_needs_confirmation = TRUE "
            "WHERE dob_needs_confirmation IS NULL"))
        # تحاليل قديمة: نتيجة موجودة = مكتمل وتاريخها هو تاريخ التحليل
        # المسجل؛ بلا نتيجة = قيد الانتظار. لا تواريخ طلب/عينة مخترعة.
        db.session.execute(text(
            "UPDATE lab_tests SET workflow_status = 'completed', "
            "result_date = test_date WHERE workflow_status IS NULL "
            "AND result_value IS NOT NULL AND result_value <> ''"))
        db.session.execute(text(
            "UPDATE lab_tests SET workflow_status = 'pending' "
            "WHERE workflow_status IS NULL"))
        db.session.execute(text(
            "UPDATE lab_tests SET status_history = '[]' "
            "WHERE status_history IS NULL"))
        db.session.execute(text(
            "UPDATE medications SET reminder_enabled = TRUE "
            "WHERE reminder_enabled IS NULL AND id IN "
            "(SELECT medication_id FROM medication_schedules "
            "WHERE is_active = TRUE)"))
        db.session.execute(text(
            "UPDATE medications SET reminder_enabled = FALSE "
            "WHERE reminder_enabled IS NULL"))
        db.session.commit()
    except Exception:
        db.session.rollback()


# ── أدوية: تذكير وإيقاف عند الانتهاء ──────────────────────────────────
_TIME_RE = re.compile(r'^([01]?\d|2[0-3]):([0-5]\d)$')


def parse_schedule_times(raw):
    """(list[time], error|None) — مواعيد كما كتبها المستخدم فقط."""
    if raw in (None, ''):
        return [], None
    if isinstance(raw, str):
        raw = [p.strip() for p in re.split(r'[,،\s]+', raw) if p.strip()]
    if not isinstance(raw, (list, tuple)):
        return None, 'مواعيد التذكير غير صالحة — اكتبها مثل 08:00 و20:00'
    times = []
    for item in raw:
        match = _TIME_RE.match(str(item).strip())
        if not match:
            return None, f'موعد التذكير «{item}» غير صالح — اكتبه مثل 08:00'
        value = time(int(match.group(1)), int(match.group(2)))
        if value not in times:
            times.append(value)
    return sorted(times), None


def sync_medication_schedules(med, times, reminder_enabled, days='keep'):
    """جدول تذكير واحد لكل دواء، أيًا كان مسار الإدخال (ملف/متابعة/مساعد).

    days: قائمة أيام الأسبوع (0=الاثنين..6=الأحد) أو None=كل يوم،
    و'keep' (الافتراضي) يحفظ أيام الجدول الحالي حتى لا يمسحها مسار
    تعديل لا يعرفها.
    """
    from src.models.medication import MedicationSchedule
    if days == 'keep':
        days = None
        for row in MedicationSchedule.query.filter_by(
                medication_id=med.id, is_active=True).all():
            if row.days_of_week:
                try:
                    parsed = json.loads(row.days_of_week)
                except (TypeError, ValueError):
                    parsed = None
                if isinstance(parsed, list) and parsed:
                    days = parsed
                    break
    MedicationSchedule.query.filter_by(medication_id=med.id).delete(
        synchronize_session=False)
    med.reminder_enabled = bool(reminder_enabled and times)
    for value in times or []:
        db.session.add(MedicationSchedule(
            medication_id=med.id, time_of_day=value,
            days_of_week=json.dumps(days) if days else None,
            reminder_enabled=bool(reminder_enabled), is_active=True))


def medication_status(med, today=None):
    today = today or date.today()
    if med.end_date and med.end_date < today:
        return 'completed'
    if med.is_completed:
        return 'completed'
    if not med.is_active:
        return 'stopped'
    if med.start_date and med.start_date > today:
        return 'scheduled'
    return 'active'


def expire_medications(patient_id, today=None):
    """إيقاف تلقائي عند تجاوز تاريخ الانتهاء + إطفاء التذكير."""
    from src.models.medication import Medication, MedicationSchedule
    today = today or date.today()
    changed = False
    for med in Medication.query.filter_by(patient_id=patient_id).all():
        if med.end_date and med.end_date < today and (med.is_active or not med.is_completed):
            med.is_active = False
            med.is_completed = True
            med.reminder_enabled = False
            MedicationSchedule.query.filter_by(medication_id=med.id).update(
                {'is_active': False, 'reminder_enabled': False},
                synchronize_session=False)
            # إلغاء فوري لأي تنبيه مجدول لدواء انتهى.
            from src.services.medication_reminders import cancel_pending
            cancel_pending(med.id)
            changed = True
    if changed:
        db.session.commit()
    return changed


def validate_medication_dates(start, end):
    if start and end and end < start:
        return 'تاريخ الانتهاء قبل تاريخ البداية — راجع التاريخين'
    return None


# ── تحاليل: حالة وتواريخ وسجل تغيير ───────────────────────────────────
def lab_history(test):
    try:
        rows = json.loads(test.status_history or '[]')
        return rows if isinstance(rows, list) else []
    except (TypeError, ValueError):
        return []


def append_lab_history(test, actor_user_id, changes):
    if not changes:
        return
    rows = lab_history(test)
    rows.append({
        'at': datetime.utcnow().isoformat(),
        'by_user_id': actor_user_id,
        'changes': changes,
    })
    test.status_history = json.dumps(rows, ensure_ascii=False)


def validate_lab_dates(requested, sample, result):
    pairs = ((requested, sample, 'تاريخ العينة قبل تاريخ الطلب — راجع التاريخين'),
             (sample, result, 'تاريخ النتيجة قبل تاريخ العينة — راجع التاريخين'),
             (requested, result, 'تاريخ النتيجة قبل تاريخ الطلب — راجع التاريخين'))
    for first, second, message in pairs:
        if first and second and second < first:
            return message
    return None
