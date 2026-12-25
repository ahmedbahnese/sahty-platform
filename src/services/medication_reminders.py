"""منطق تذكيرات الأدوية: 3 تنبيهات لكل جرعة عبر Web Push القائم.

- قبل الموعد بـ30 دقيقة، عند الموعد، وبعد الموعد بـ30 دقيقة.
- المواعيد تُحسب بمنطقة المستخدم الزمنية (مع DST عبر zoneinfo)
  وتُحفظ UTC؛ معرّف فريد + قيد unique يمنعان التكرار مهما تأخر
  أو تكرر استدعاء pg_cron.
- أي تعديل/إيقاف/حذف يلغي الصفوف المعلّقة فورًا ويعيد إنشاء
  الصحيح، وعند الإرسال يُعاد فحص حالة الدواء والجدول وحالة
  الجرعة، فلا يخرج تنبيه قديم حتى لو فات الإلغاء.
- الإرسال الفعلي Web Push بمفاتيح VAPID القائمة واشتراكات
  push_subscriptions القائمة؛ لا خدمة مدفوعة ولا Vercel cron.
  المستدعي المجدول هو pg_cron داخل Supabase (كل دقيقة) عبر
  مسار خادمي محمي بسرّ في متغيرات البيئة (docs/medication-reminders.md).
"""
import json
import os
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.exc import IntegrityError

from src.models.user import db

ALERT_OFFSETS = (
    ('before_30', timedelta(minutes=-30)),
    ('at_time', timedelta(0)),
    ('after_30', timedelta(minutes=30)),
)
DEFAULT_TIMEZONE = 'Africa/Cairo'
HORIZON_DAYS = 7
# نوافذ الإرسال المتأخر: تنبيه فاتت فائدته لا يُرسل متأخرًا جدًا.
_LATE_WINDOW = {
    'before_30': timedelta(0),        # قبل الجرعة فقط
    'at_time': timedelta(minutes=30),
    'after_30': timedelta(hours=3),
}
_DAY_CODES = ('MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU')


def valid_timezone(name):
    try:
        ZoneInfo(str(name or ''))
        return str(name)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        return None


def parse_reminder_days(raw):
    """(list[int]|None, error): أيام الأسبوع 0=الاثنين..6=الأحد.

    None/قائمة فارغة = كل يوم. قيمة غير صالحة خطأ واضح لا صمت.
    """
    if raw in (None, '', []):
        return None, None
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return None, 'أيام التذكير غير صالحة'
    if not isinstance(raw, (list, tuple)):
        return None, 'أيام التذكير غير صالحة'
    days = []
    for item in raw:
        try:
            day = int(item)
        except (TypeError, ValueError):
            return None, 'أيام التذكير غير صالحة'
        if day < 0 or day > 6:
            return None, 'أيام التذكير غير صالحة'
        if day not in days:
            days.append(day)
    return (sorted(days) or None), None


def schedule_days(schedule):
    days, _err = parse_reminder_days(
        getattr(schedule, 'days_of_week', None))
    return days


def get_settings(user_id, create=False):
    from src.models.medication_reminder import (
        MedicationReminderSettings, ensure_medication_reminder_tables)
    ensure_medication_reminder_tables()
    row = MedicationReminderSettings.query.filter_by(
        user_id=user_id).first()
    if row is None and create:
        row = MedicationReminderSettings(
            user_id=user_id, timezone=DEFAULT_TIMEZONE,
            followup_after_taken=False)
        db.session.add(row)
        db.session.flush()
    return row


def user_timezone(user_id):
    row = get_settings(user_id)
    return (row.timezone if row and row.timezone else DEFAULT_TIMEZONE)


def _patient_user_id(patient_id):
    from src.models.patient import Patient
    patient = db.session.get(Patient, patient_id)
    return patient.user_id if patient else None


def dose_local_to_utc(day, time_of_day, tz_name):
    """موعد جرعة محلي → UTC naive. وقت غير موجود عند قفزة DST
    يُفسَّر بإزاحة ما قبل القفزة (zoneinfo fold=0) فيصل التنبيه
    بعد القفزة مباشرة بدل أن يضيع."""
    local = datetime.combine(day, time_of_day, tzinfo=ZoneInfo(tz_name))
    return local.astimezone(timezone.utc).replace(tzinfo=None)


def iter_doses(med, tz_name, now_utc, horizon_days=HORIZON_DAYS):
    """جرعات قادمة (dose_at_utc, local_date, time) من الجدول الحالي."""
    from src.models.medication import MedicationSchedule
    schedules = MedicationSchedule.query.filter_by(
        medication_id=med.id, is_active=True,
        reminder_enabled=True).all()
    if not schedules:
        return
    tz = ZoneInfo(tz_name)
    first_day = now_utc.replace(tzinfo=timezone.utc).astimezone(tz).date()
    for offset in range(-1, horizon_days + 1):
        day = first_day + timedelta(days=offset)
        if med.start_date and day < med.start_date:
            continue
        if med.end_date and day > med.end_date:
            continue
        for schedule in schedules:
            if not schedule.time_of_day:
                continue
            days = schedule_days(schedule)
            if days is not None and day.weekday() not in days:
                continue
            dose_utc = dose_local_to_utc(day, schedule.time_of_day, tz_name)
            yield dose_utc, day, schedule.time_of_day


def dedupe_key(medication_id, dose_at_utc, alert_type):
    return (f'med-reminder:{medication_id}:'
            f'{dose_at_utc.strftime("%Y-%m-%dT%H:%M:%SZ")}:{alert_type}')


def materialize_medication(med, now_utc=None, horizon_days=HORIZON_DAYS):
    """إنشاء صفوف التنبيهات القادمة لدواء واحد (idempotent).

    يرجع عدد الصفوف الجديدة. صف موجود بنفس المعرّف لا يتكرر أبدًا
    (قيد unique + فحص مسبق + savepoint لكل إدراج متزامن).
    """
    from src.models.medication_reminder import (
        MedicationReminderEvent, ensure_medication_reminder_tables)
    ensure_medication_reminder_tables()
    now_utc = now_utc or datetime.utcnow()
    if not (med.is_active and not med.is_completed
            and med.reminder_enabled):
        return 0
    user_id = _patient_user_id(med.patient_id)
    if not user_id:
        return 0
    tz_name = user_timezone(user_id)
    wanted = {}
    for dose_utc, _day, _t in iter_doses(med, tz_name, now_utc,
                                         horizon_days):
        for alert_type, delta in ALERT_OFFSETS:
            notify_at = dose_utc + delta
            # تنبيه فات موعده وفائدته لا يُنشأ أصلًا.
            if notify_at < now_utc - timedelta(minutes=1) and \
                    now_utc > dose_utc + _LATE_WINDOW[alert_type]:
                continue
            key = dedupe_key(med.id, dose_utc, alert_type)
            wanted[key] = (dose_utc, notify_at, alert_type)
    if not wanted:
        return 0
    existing = {
        row.dedupe_key: row
        for row in MedicationReminderEvent.query.filter(
            MedicationReminderEvent.dedupe_key.in_(list(wanted))).all()}
    created = 0
    for key, (dose_utc, notify_at, alert_type) in wanted.items():
        row = existing.get(key)
        if row is not None:
            # صف أُلغي/تُخطي/انتهى ثم عاد مطلوبًا بعد تعديل: يُحيا
            # معلّقًا بنفس المعرّف (لا صف ثانٍ)، وفحص الإرسال الأخير
            # يوقفه إن كانت حالة الجرعة تمنعه. المُرسل لا يُحيا أبدًا.
            if row.status in ('cancelled', 'skipped', 'expired'):
                row.status = 'pending'
                row.notify_at_utc = notify_at
                row.timezone = tz_name
                row.last_error = None
                created += 1
            continue
        try:
            with db.session.begin_nested():
                db.session.add(MedicationReminderEvent(
                    medication_id=med.id, patient_id=med.patient_id,
                    user_id=user_id, dose_at_utc=dose_utc,
                    notify_at_utc=notify_at, alert_type=alert_type,
                    timezone=tz_name, status='pending', dedupe_key=key))
                db.session.flush()
            created += 1
        except IntegrityError:
            continue  # استدعاء متزامن أنشأه أولًا — هذا هو المطلوب
    return created


def cancel_pending(medication_id, dose_at_utc=None, alert_types=None,
                   reason='cancelled'):
    """إلغاء فوري لكل تنبيه معلّق (أو لجرعة/أنواع محددة)."""
    from src.models.medication_reminder import (
        MedicationReminderEvent, ensure_medication_reminder_tables)
    ensure_medication_reminder_tables()
    query = MedicationReminderEvent.query.filter(
        MedicationReminderEvent.medication_id == medication_id,
        MedicationReminderEvent.status.in_(('pending', 'failed')))
    if dose_at_utc is not None:
        query = query.filter(
            MedicationReminderEvent.dose_at_utc == dose_at_utc)
    if alert_types:
        query = query.filter(
            MedicationReminderEvent.alert_type.in_(tuple(alert_types)))
    count = query.update(
        {'status': reason, 'updated_at': datetime.utcnow()},
        synchronize_session=False)
    return count


def refresh_medication(med, now_utc=None):
    """بعد أي تعديل: إلغاء كل القديم المعلّق ثم إنشاء الصحيح."""
    cancel_pending(med.id)
    return materialize_medication(med, now_utc=now_utc)


def refresh_patient_medications(patient_id, now_utc=None):
    from src.models.medication import Medication
    total = 0
    for med in Medication.query.filter_by(patient_id=patient_id).all():
        total += refresh_medication(med, now_utc=now_utc)
    return total


def on_dose_logged(med, dose_at_utc, status, user_id):
    """ربط حالة الجرعة بالتنبيهات اللاحقة لنفس الجرعة.

    تناولتها/لم أتناولها/تخطيتها: لا تنبيهات باقية لهذه الجرعة،
    إلا متابعة +30 بعد التناول إن فعّلها المستخدم في الإعدادات.
    """
    if dose_at_utc is None:
        return 0
    settings = get_settings(user_id)
    keep_followup = (
        status == 'taken' and settings
        and settings.followup_after_taken)
    if keep_followup:
        return cancel_pending(
            med.id, dose_at_utc=dose_at_utc,
            alert_types=('before_30', 'at_time'), reason='skipped')
    return cancel_pending(med.id, dose_at_utc=dose_at_utc,
                          reason='skipped')


def dose_status(medication_id, dose_at_utc):
    from src.models.medication import MedicationLog
    log = MedicationLog.query.filter_by(
        medication_id=medication_id, scheduled_time=dose_at_utc).first()
    return log.status if log else None


def _event_still_valid(event, now_utc):
    """فحص أخير قبل الإرسال: لا تنبيه لدواء موقوف/منتهٍ/تغيّر
    موعده أو أيامه، ولا متابعة بعد تسجيل حالة الجرعة."""
    from src.models.medication import Medication, MedicationSchedule
    med = db.session.get(Medication, event.medication_id)
    if med is None or not med.is_active or med.is_completed \
            or not med.reminder_enabled:
        return None, 'medication_inactive'
    tz_name = user_timezone(event.user_id)
    local = event.dose_at_utc.replace(
        tzinfo=timezone.utc).astimezone(ZoneInfo(tz_name))
    if med.start_date and local.date() < med.start_date:
        return None, 'before_start'
    if med.end_date and local.date() > med.end_date:
        return None, 'after_end'
    matched = False
    for schedule in MedicationSchedule.query.filter_by(
            medication_id=med.id, is_active=True,
            reminder_enabled=True).all():
        if not schedule.time_of_day:
            continue
        if (schedule.time_of_day.hour, schedule.time_of_day.minute) != \
                (local.hour, local.minute):
            continue
        days = schedule_days(schedule)
        if days is not None and local.weekday() not in days:
            continue
        matched = True
        break
    if not matched:
        return None, 'schedule_changed'
    if event.alert_type == 'after_30':
        status = dose_status(med.id, event.dose_at_utc)
        if status in ('missed', 'skipped', 'delayed'):
            return None, 'dose_logged'
        if status == 'taken':
            settings = get_settings(event.user_id)
            if not (settings and settings.followup_after_taken):
                return None, 'dose_taken'
    elif dose_status(med.id, event.dose_at_utc) in (
            'taken', 'missed', 'skipped'):
        return None, 'dose_logged'
    return med, None


def _alert_text(med, event):
    dose_local = event.dose_at_utc.replace(
        tzinfo=timezone.utc).astimezone(ZoneInfo(event.timezone))
    clock = dose_local.strftime('%H:%M')
    detail = ' — '.join(
        part for part in (med.dosage, med.strength, med.instructions)
        if part)
    if event.alert_type == 'before_30':
        title = f'بعد 30 دقيقة: جرعة {med.name}'
        body = f'موعد جرعتك الساعة {clock}.'
    elif event.alert_type == 'at_time':
        title = f'حان موعد جرعة {med.name}'
        body = f'موعد جرعتك الآن ({clock}). سجّل: تناولتها أو لم أتناولها أو تخطيتها.'
    else:
        title = f'هل تناولت جرعة {med.name}؟'
        body = (f'مرّت 30 دقيقة على موعد جرعتك ({clock}) ولم يُسجَّل '
                'تناولها بعد. سجّل حالتها من صحتي.')
    if detail:
        body = f'{body} {detail}'
    return title, body


def send_push_to_user(user_id, title, body, url, tag,
                      require_interaction=False):
    """Web Push فعلي بمفاتيح VAPID القائمة. يرجع عدد الأجهزة التي
    قبلت خدمة الدفع إرسالها إليها (قبول الخدمة لا إثبات قراءة)."""
    private_key = os.environ.get('VAPID_PRIVATE_KEY', '').strip()
    if not private_key:
        return 0, 'vapid_unconfigured'
    try:
        from pywebpush import webpush, WebPushException
    except ImportError:
        return 0, 'pywebpush_missing'
    from src.models.push_subscription import PushSubscription
    subs = PushSubscription.query.filter_by(user_id=user_id).all()
    if not subs:
        return 0, 'no_push_subscription'
    sent = 0
    for sub in subs:
        try:
            webpush(
                subscription_info={
                    'endpoint': sub.endpoint,
                    'keys': {'p256dh': sub.p256dh, 'auth': sub.auth}},
                data=json.dumps(
                    {'title': title, 'body': body, 'url': url,
                     'tag': tag, 'kind': 'medication',
                     'require_interaction': bool(require_interaction),
                     'sent_at': datetime.utcnow().isoformat() + 'Z'},
                    ensure_ascii=False),
                vapid_private_key=private_key,
                vapid_claims={'sub': 'mailto:saheaty@gmail.com'},
                ttl=3600)
            sent += 1
        except WebPushException as exc:
            if exc.response is not None and \
                    exc.response.status_code in (404, 410):
                db.session.delete(sub)
        except Exception:
            pass
    return sent, (None if sent else 'push_rejected')


def dispatch_due(now_utc=None, limit=200, push_sender=None):
    """استدعاء pg_cron كل دقيقة: تكميل الجدولة ثم إرسال المستحق.

    آمن عند التكرار/التأخر: قيد unique + مطالبة ذرية pending→sending
    + نوافذ فائدة، فلا يصل التنبيه نفسه مرتين من استدعاءين.
    """
    from src.models.medication import Medication
    from src.models.medication_reminder import (
        MedicationReminderEvent, ensure_medication_reminder_tables)
    from src.models.notification import Notification
    ensure_medication_reminder_tables()
    now_utc = now_utc or datetime.utcnow()
    sender = push_sender or send_push_to_user

    # تكميل أفق الجدولة لكل دواء مفعّل (يغطي الأدوية القديمة أيضًا
    # من أول استدعاء، بلا ترحيل بيانات).
    for med in Medication.query.filter_by(
            is_active=True, is_completed=False,
            reminder_enabled=True).all():
        try:
            materialize_medication(med, now_utc=now_utc)
        except Exception:
            db.session.rollback()
    db.session.commit()

    due = MedicationReminderEvent.query.filter(
        MedicationReminderEvent.notify_at_utc <= now_utc,
        db.or_(
            MedicationReminderEvent.status == 'pending',
            # إعادة محاولة الفاشل بعد 10 دقائق لا كل دقيقة.
            db.and_(
                MedicationReminderEvent.status == 'failed',
                MedicationReminderEvent.updated_at
                <= now_utc - timedelta(minutes=10)),
        ),
    ).order_by(MedicationReminderEvent.notify_at_utc).limit(limit).all()
    result = {'due': len(due), 'sent': 0, 'cancelled': 0,
              'expired': 0, 'failed': 0}
    for event in due:
        # مطالبة ذرية: استدعاء متزامن آخر لا يرسل نفس الصف.
        claimed = MedicationReminderEvent.query.filter_by(
            id=event.id, status=event.status).update(
            {'status': 'sending', 'updated_at': now_utc},
            synchronize_session=False)
        db.session.commit()
        if not claimed:
            continue
        db.session.refresh(event)
        if now_utc > event.dose_at_utc + _LATE_WINDOW[event.alert_type]:
            event.status = 'expired'
            result['expired'] += 1
            db.session.commit()
            continue
        med, invalid = _event_still_valid(event, now_utc)
        if invalid:
            event.status = 'cancelled'
            event.last_error = invalid
            result['cancelled'] += 1
            db.session.commit()
            continue
        title, body = _alert_text(med, event)
        dose_param = event.dose_at_utc.strftime('%Y-%m-%dT%H:%M:%SZ')
        url = (f'/medications?dose_med={med.id}'
               f'&dose_at={dose_param}')
        sent, error = sender(
            event.user_id, title, body, url, event.dedupe_key,
            require_interaction=event.alert_type in
            ('at_time', 'after_30'))
        event.attempts = (event.attempts or 0) + 1
        if sent:
            event.status = 'sent'
            event.sent_at = now_utc
            event.last_error = None
            # نسخة داخل التطبيق بمرجع فريد قصير (عمود reference_type
            # حدّه 50 حرفًا والعنوان 200 في PostgreSQL).
            marker = (f"med-rem:{med.id}:"
                      f"{event.dose_at_utc.strftime('%y%m%d%H%M')}:"
                      f"{event.alert_type}")
            if not Notification.query.filter_by(
                    user_id=event.user_id,
                    reference_type=marker).first():
                db.session.add(Notification(
                    user_id=event.user_id, title=title[:200], message=body,
                    type='medication', reference_id=med.id,
                    reference_type=marker))
            result['sent'] += 1
        else:
            event.status = 'failed'
            event.last_error = (error or 'push_failed')[:200]
            result['failed'] += 1
        db.session.commit()
    return result


# ── تقويم ICS ────────────────────────────────────────────────────────

def _ics_escape(text):
    return (str(text or '').replace('\\', '\\\\').replace(';', '\\;')
            .replace(',', '\\,').replace('\r\n', '\\n')
            .replace('\n', '\\n'))


def _ics_fold(line):
    raw = line.encode('utf-8')
    if len(raw) <= 75:
        return line
    parts, current = [], b''
    for char in line:
        encoded = char.encode('utf-8')
        if len(current) + len(encoded) > 74:
            parts.append(current.decode('utf-8'))
            current = b' ' + encoded
        else:
            current += encoded
    parts.append(current.decode('utf-8'))
    return '\r\n'.join(parts)


def build_medication_ics(med, tz_name, today=None):
    """ICS لكل دواء: حدثان منفصلان لكل موعد (تنبيه قبل 30 دقيقة
    وحدث عند الموعد) بتكرار يومي أو أيام محددة، يعمل في تقويم
    الهاتف بلا إنترنت وبلا فتح الموقع. هذا ليس ضبط منبه أصلي —
    تنبيه التقويم يخضع لإعدادات تطبيق التقويم وصوت الهاتف."""
    from src.models.medication import MedicationSchedule
    schedules = MedicationSchedule.query.filter_by(
        medication_id=med.id, is_active=True,
        reminder_enabled=True).all()
    tz = ZoneInfo(tz_name)
    today = today or datetime.now(tz).date()
    first_day = max(med.start_date or today, today)
    sequence = int(med.updated_at.timestamp()) if med.updated_at else 0
    lines = [
        'BEGIN:VCALENDAR', 'VERSION:2.0',
        'PRODID:-//Sahty//Medication Reminders//AR',
        'CALSCALE:GREGORIAN', 'METHOD:PUBLISH',
        f'X-WR-CALNAME:{_ics_escape("أدوية صحتي — " + med.name)}',
        f'X-WR-TIMEZONE:{tz_name}',
    ]
    detail = ' — '.join(
        part for part in (med.dosage, med.strength, med.instructions)
        if part)
    for schedule in schedules:
        if not schedule.time_of_day:
            continue
        days = schedule_days(schedule)
        # أول يوم فعلي مطابق للأيام المحددة.
        start_day = first_day
        if days is not None:
            for step in range(7):
                candidate = first_day + timedelta(days=step)
                if candidate.weekday() in days:
                    start_day = candidate
                    break
        dose_start = datetime.combine(start_day, schedule.time_of_day)
        rrule = 'RRULE:FREQ=' + (
            'WEEKLY;BYDAY=' + ','.join(_DAY_CODES[d] for d in days)
            if days is not None else 'DAILY')
        if med.end_date:
            until = datetime.combine(
                med.end_date, schedule.time_of_day,
                tzinfo=tz).astimezone(timezone.utc)
            rrule += ';UNTIL=' + until.strftime('%Y%m%dT%H%M%SZ')
        clock = schedule.time_of_day.strftime('%H%M')
        for kind, start, summary in (
            ('before30', dose_start - timedelta(minutes=30),
             f'بعد 30 دقيقة: جرعة {med.name}'),
            ('attime', dose_start, f'موعد جرعة {med.name}'),
        ):
            lines += [
                'BEGIN:VEVENT',
                f'UID:sahty-med-{med.id}-{clock}-{kind}@sahty-platform',
                f'SEQUENCE:{sequence}',
                'DTSTAMP:' + datetime.utcnow().strftime('%Y%m%dT%H%M%SZ'),
                f'DTSTART;TZID={tz_name}:' +
                start.strftime('%Y%m%dT%H%M%S'),
                f'DTEND;TZID={tz_name}:' +
                (start + timedelta(minutes=5)).strftime('%Y%m%dT%H%M%S'),
                rrule,
                f'SUMMARY:{_ics_escape(summary)}',
                'DESCRIPTION:' + _ics_escape(
                    (detail + ' ' if detail else '') +
                    'تذكير من صحتي. سجّل تناول الجرعة من التطبيق.'),
                'BEGIN:VALARM', 'ACTION:DISPLAY',
                f'DESCRIPTION:{_ics_escape(summary)}',
                'TRIGGER:PT0M', 'END:VALARM',
                # منبه صوتي بجانب العرض: يرنّ بصوت نظام التقويم
                # قدر ما يسمح به الهاتف، قبل الموعد (حدث قبل 30)
                # وعند الموعد (حدث الموعد). لا يضبط منبه الهاتف
                # الأصلي — ذلك بيد المستخدم من تطبيق الساعة.
                'BEGIN:VALARM', 'ACTION:AUDIO',
                'ATTACH;VALUE=URI:Glass',
                'TRIGGER:PT0M', 'REPEAT:2', 'DURATION:PT1M',
                'END:VALARM',
                'END:VEVENT',
            ]
    lines.append('END:VCALENDAR')
    return '\r\n'.join(_ics_fold(line) for line in lines) + '\r\n'
