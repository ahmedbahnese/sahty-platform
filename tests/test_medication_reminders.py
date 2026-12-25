"""مرحلة تذكير الأدوية: 3 تنبيهات/جرعة، unique، إلغاء، حالة،
ICS، منطقة زمنية/DST، ومسار إرسال pg_cron المحمي."""
import uuid
from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from src.models.medication import Medication, MedicationSchedule
from src.models.medication_reminder import (
    MedicationReminderEvent, MedicationReminderSettings)
from src.models.patient import Patient
from src.models.terms import CURRENT_TERMS_VERSION
from src.models.user import db
from src.services.medication_reminders import (
    build_medication_ics, dispatch_due, dose_local_to_utc,
    materialize_medication, refresh_medication)
from src.services.record_batch2 import sync_medication_schedules


def _register(client):
    email = f"mr{uuid.uuid4().hex[:8]}@example.org"
    r = client.post('/api/auth/register', json={
        'first_name': 'أحمد', 'last_name': 'تجربة', 'email': email,
        'password': 'password123', 'phone': '01098765432',
        'gender': 'male', 'user_type': 'patient',
        'terms_version': CURRENT_TERMS_VERSION})
    assert r.status_code in (200, 201), r.get_json()
    return {'Authorization': f"Bearer {r.get_json()['token']}"}, email


def _patient(email):
    return Patient.query.filter_by(email=email).first()


def _make_med(patient, times=(time(8, 0),), days=None, tz='Africa/Cairo',
              start=date(2026, 12, 20), end=None, name='دواء تجربة'):
    settings = MedicationReminderSettings.query.filter_by(
        user_id=patient.user_id).first()
    if settings is None:
        settings = MedicationReminderSettings(user_id=patient.user_id)
        db.session.add(settings)
    settings.timezone = tz
    med = Medication(patient_id=patient.id, name=name, dosage='قرص واحد',
                     start_date=start, end_date=end, is_active=True)
    db.session.add(med)
    db.session.flush()
    sync_medication_schedules(med, list(times), True, days=days)
    db.session.commit()
    return med


def _events(med_id, status=None):
    query = MedicationReminderEvent.query.filter_by(medication_id=med_id)
    if status:
        query = query.filter_by(status=status)
    return query.order_by(MedicationReminderEvent.notify_at_utc).all()


# ── جدولة 3 تنبيهات + منع تكرار ──────────────────────────────────────
def test_three_alerts_per_dose_and_no_duplicates(client, app):
    _h, email = _register(client)
    with app.app_context():
        med = _make_med(_patient(email))
        now = datetime(2026, 12, 25, 0, 0)  # UTC؛ القاهرة +2 شتاءً
        created = materialize_medication(med, now_utc=now)
        db.session.commit()
        assert created > 0
        dose = datetime(2026, 12, 25, 6, 0)  # 08:00 القاهرة
        alerts = [e for e in _events(med.id) if e.dose_at_utc == dose]
        assert [(e.alert_type, e.notify_at_utc) for e in alerts] == [
            ('before_30', dose - timedelta(minutes=30)),
            ('at_time', dose),
            ('after_30', dose + timedelta(minutes=30)),
        ]
        assert alerts[0].dedupe_key == (
            f'med-reminder:{med.id}:2026-12-25T06:00:00Z:before_30')
        # إعادة الاستدعاء (pg_cron متكرر/متأخر) لا تكرر شيئًا
        assert materialize_medication(med, now_utc=now) == 0
        db.session.commit()
        keys = [e.dedupe_key for e in _events(med.id)]
        assert len(keys) == len(set(keys))
        # قيد unique نفسه يرفض صفًا مكررًا يدويًا
        db.session.add(MedicationReminderEvent(
            medication_id=med.id, patient_id=med.patient_id,
            user_id=_patient(email).user_id, dose_at_utc=dose,
            notify_at_utc=dose, alert_type='at_time',
            timezone='Africa/Cairo', status='pending',
            dedupe_key='med-reminder:manual-duplicate'))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_specific_weekdays_only(client, app):
    _h, email = _register(client)
    with app.app_context():
        # الاثنين والأربعاء فقط (0 و2)
        med = _make_med(_patient(email), days=[0, 2])
        materialize_medication(med, now_utc=datetime(2026, 12, 25, 0, 0))
        db.session.commit()
        from zoneinfo import ZoneInfo
        weekdays = {
            e.dose_at_utc.replace(tzinfo=__import__('datetime').timezone.utc)
            .astimezone(ZoneInfo('Africa/Cairo')).weekday()
            for e in _events(med.id)}
        assert weekdays == {0, 2}


def test_timezone_and_dst_conversion():
    # نيويورك: قفزة الربيع 2026-03-08 — 09:00 محلي يتحول من
    # 14:00 UTC إلى 13:00 UTC.
    assert dose_local_to_utc(date(2026, 3, 7), time(9, 0),
                             'America/New_York') == datetime(2026, 3, 7, 14, 0)
    assert dose_local_to_utc(date(2026, 3, 8), time(9, 0),
                             'America/New_York') == datetime(2026, 3, 8, 13, 0)
    # القاهرة: شتاء +2 وصيف +3 (توقيت صيفي مصري)
    assert dose_local_to_utc(date(2026, 1, 15), time(8, 0),
                             'Africa/Cairo') == datetime(2026, 1, 15, 6, 0)
    assert dose_local_to_utc(date(2026, 7, 15), time(8, 0),
                             'Africa/Cairo') == datetime(2026, 7, 15, 5, 0)


# ── تعديل/إيقاف/حذف يلغي القديم ─────────────────────────────────────
def test_update_stop_delete_cancel_pending(client, app):
    h, email = _register(client)
    r = client.post('/api/medications', headers=h, json={
        'name': 'دواء تعديل', 'schedule_times': ['08:00'],
        'reminder_enabled': True, 'reminder_days': [0, 2],
        'timezone': 'Africa/Cairo'})
    assert r.status_code == 201, r.get_json()
    med_id = r.get_json()['medication']['id']
    assert r.get_json()['medication']['reminder_days'] == [0, 2]
    with app.app_context():
        old_pending = {e.dedupe_key for e in _events(med_id, 'pending')}
        assert old_pending
    # تعديل الموعد والأيام: القديم يُلغى والجديد يُنشأ
    r = client.put(f'/api/medications/{med_id}', headers=h, json={
        'schedule_times': ['21:30'], 'reminder_days': [],
        'reminder_enabled': True, 'timezone': 'Africa/Cairo'})
    assert r.status_code == 200, r.get_json()
    with app.app_context():
        cancelled = {e.dedupe_key for e in _events(med_id, 'cancelled')}
        pending = {e.dedupe_key for e in _events(med_id, 'pending')}
        assert old_pending <= cancelled
        assert pending and not (pending & old_pending)
    # إيقاف التذكير يلغي كل المعلّق
    r = client.put(f'/api/medications/{med_id}', headers=h, json={
        'reminder_enabled': False})
    assert r.status_code == 200, r.get_json()
    with app.app_context():
        assert _events(med_id, 'pending') == []
    # إعادة تفعيل ثم حذف (إلغاء تفعيل) يلغي أيضًا
    client.put(f'/api/medications/{med_id}', headers=h, json={
        'reminder_enabled': True, 'schedule_times': ['09:00']})
    with app.app_context():
        assert _events(med_id, 'pending')
    r = client.delete(f'/api/medications/{med_id}', headers=h)
    assert r.status_code == 200
    with app.app_context():
        assert _events(med_id, 'pending') == []


def test_medical_record_edit_and_delete_cancel(client, app):
    h, _email = _register(client)
    r = client.post('/api/medical-record/medications', headers=h, json={
        'name': 'دواء ملف', 'schedule_times': ['07:00'],
        'reminder_enabled': True, 'reminder_days': [5, 6],
        'timezone': 'Africa/Cairo'})
    assert r.status_code == 201, r.get_json()
    med_id = r.get_json()['id']
    with app.app_context():
        assert _events(med_id, 'pending')
    r = client.delete(f'/api/medical-record/medications/{med_id}',
                      headers=h)
    assert r.status_code == 200, r.get_json()
    with app.app_context():
        # لا صفوف معلّقة لدواء محذوف (إلغاء ثم حذف متسلسل)
        assert _events(med_id, 'pending') == []


# ── حالة الجرعة ومتابعة +30 ─────────────────────────────────────────
def test_dose_status_cancels_followup_and_setting_keeps_it(client, app):
    h, email = _register(client)
    with app.app_context():
        med = _make_med(_patient(email))
        now = datetime.utcnow()
        refresh_medication(med, now_utc=now - timedelta(days=1))
        db.session.commit()
        dose = next(e.dose_at_utc for e in _events(med.id, 'pending')
                    if e.alert_type == 'after_30'
                    and e.dose_at_utc > now)
        med_id = med.id
    dose_iso = dose.isoformat() + 'Z'
    r = client.post(f'/api/medications/{med_id}/log', headers=h, json={
        'status': 'taken', 'dose_at': dose_iso})
    assert r.status_code == 201, r.get_json()
    with app.app_context():
        followup = [e for e in _events(med_id)
                    if e.dose_at_utc == dose
                    and e.alert_type == 'after_30']
        assert followup and followup[0].status == 'skipped'
    # تفعيل إعداد المتابعة حتى بعد التناول: جرعة تالية تبقى متابعتها
    r = client.put('/api/medications/reminder-settings', headers=h, json={
        'followup_after_taken': True, 'timezone': 'Africa/Cairo'})
    assert r.status_code == 200, r.get_json()
    with app.app_context():
        med = db.session.get(Medication, med_id)
        refresh_medication(med)
        db.session.commit()
        dose2 = next(e.dose_at_utc for e in _events(med_id, 'pending')
                     if e.alert_type == 'after_30'
                     and e.dose_at_utc > dose)
    r = client.post(f'/api/medications/{med_id}/log', headers=h, json={
        'status': 'taken', 'dose_at': dose2.isoformat() + 'Z'})
    assert r.status_code == 201, r.get_json()
    with app.app_context():
        followup = [e for e in _events(med_id)
                    if e.dose_at_utc == dose2
                    and e.alert_type == 'after_30']
        assert followup and followup[0].status == 'pending'
    # تخطيتها توقف متابعتها دائمًا
    with app.app_context():
        dose3 = next(e.dose_at_utc for e in _events(med_id, 'pending')
                     if e.alert_type == 'after_30'
                     and e.dose_at_utc > dose2)
    client.post(f'/api/medications/{med_id}/log', headers=h, json={
        'status': 'skipped', 'dose_at': dose3.isoformat() + 'Z'})
    with app.app_context():
        followup = [e for e in _events(med_id)
                    if e.dose_at_utc == dose3
                    and e.alert_type == 'after_30']
        assert followup and followup[0].status == 'skipped'


# ── إرسال مجدول: مرة واحدة، لا قديم، لا منتهي الفائدة ───────────────
def test_dispatch_sends_once_and_never_stale(client, app):
    _h, email = _register(client)
    sent = []

    def fake_sender(user_id, title, body, url, tag,
                    require_interaction=False):
        sent.append((title, tag, require_interaction))
        return 1, None

    with app.app_context():
        med = _make_med(_patient(email))
        dose = datetime(2026, 12, 25, 6, 0)
        materialize_medication(med, now_utc=datetime(2026, 12, 24, 0, 0))
        db.session.commit()
        # عند موعد تنبيه قبل 30
        result = dispatch_due(now_utc=dose - timedelta(minutes=30),
                              push_sender=fake_sender)
        mine = [s for s in sent if f':{med.id}:' in s[1]]
        assert len(mine) == 1 and mine[0][1].endswith(':before_30')
        assert result['sent'] >= 1
        # إعادة الاستدعاء لا ترسل نفس التنبيه ثانية
        dispatch_due(now_utc=dose - timedelta(minutes=29),
                     push_sender=fake_sender)
        assert len([s for s in sent if f':{med.id}:' in s[1]]) == 1
        # تغيير الجدول مباشرة (فات الإلغاء): فحص الإرسال يوقف القديم
        sync_medication_schedules(med, [time(22, 0)], True, days=None)
        db.session.commit()
        dispatch_due(now_utc=dose, push_sender=fake_sender)
        assert len([s for s in sent if f':{med.id}:' in s[1]]) == 1
        at_time = [e for e in _events(med.id)
                   if e.dose_at_utc == dose and e.alert_type == 'at_time']
        assert at_time[0].status == 'cancelled'
        assert at_time[0].last_error == 'schedule_changed'


def test_dispatch_expires_useless_late_alerts(client, app):
    _h, email = _register(client)
    sent = []
    with app.app_context():
        med = _make_med(_patient(email), name='دواء متأخر')
        materialize_medication(med, now_utc=datetime(2026, 12, 24, 0, 0))
        db.session.commit()
        # بعد الجرعة بساعات: لا قبل-30 ولا عند-الموعد متأخرين جدًا
        dispatch_due(
            now_utc=datetime(2026, 12, 25, 12, 0),
            push_sender=lambda *a, **k: sent.append(a) or (1, None))
        dose = datetime(2026, 12, 25, 6, 0)
        mine = {e.alert_type: e.status for e in _events(med.id)
                if e.dose_at_utc == dose}
        assert mine['before_30'] == 'expired'
        assert mine['at_time'] == 'expired'


def test_dispatch_endpoint_secret_gate(client, monkeypatch):
    monkeypatch.delenv('MEDICATION_REMINDER_CRON_SECRET', raising=False)
    r = client.post('/api/medications/reminders/dispatch', json={})
    assert r.status_code == 503
    monkeypatch.setenv('MEDICATION_REMINDER_CRON_SECRET', 'test-secret')
    r = client.post('/api/medications/reminders/dispatch', json={},
                    headers={'Authorization': 'Bearer wrong'})
    assert r.status_code == 401
    r = client.post('/api/medications/reminders/dispatch', json={},
                    headers={'Authorization': 'Bearer test-secret'})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()['success'] is True


# ── ICS ─────────────────────────────────────────────────────────────
def test_ics_two_events_weekdays_until(client, app):
    _h, email = _register(client)
    with app.app_context():
        med = _make_med(_patient(email), times=(time(8, 0), time(20, 0)),
                        days=[0, 2], end=date(2027, 1, 31))
        ics = build_medication_ics(med, 'Africa/Cairo',
                                   today=date(2026, 12, 25))
    # حدثان منفصلان لكل موعد: 2 موعد × 2 = 4 أحداث
    assert ics.count('BEGIN:VEVENT') == 4
    # عرض + منبه صوتي لكل حدث (قبل 30 وعند الموعد)
    assert ics.count('BEGIN:VALARM') == 8
    assert ics.count('ACTION:AUDIO') == 4
    assert ics.count('ACTION:DISPLAY') == 4
    assert 'RRULE:FREQ=WEEKLY;BYDAY=MO,WE;UNTIL=' in ics
    assert 'DTSTART;TZID=Africa/Cairo:' in ics
    # حدث قبل 30 يبدأ 07:30 وحدث الموعد 08:00
    assert 'T073000' in ics and 'T080000' in ics
    assert 'بعد 30 دقيقة' in ics and 'موعد جرعة' in ics
    assert ics.endswith('END:VCALENDAR\r\n')


def test_ics_endpoint_requires_reminder(client):
    h, _email = _register(client)
    r = client.post('/api/medications', headers=h, json={
        'name': 'دواء تقويم', 'schedule_times': ['08:00'],
        'reminder_enabled': True, 'timezone': 'Africa/Cairo'})
    med_id = r.get_json()['medication']['id']
    r = client.get(f'/api/medications/{med_id}/calendar.ics', headers=h)
    assert r.status_code == 200
    assert 'text/calendar' in r.content_type
    assert b'BEGIN:VCALENDAR' in r.data
    # بلا تسجيل دخول لا ملف
    assert client.get(
        f'/api/medications/{med_id}/calendar.ics').status_code in (401, 403)


# ── تقويم تلقائي ثم سؤال الملف الطبي ─────────────────────────────
def test_tracking_med_waits_for_medical_record_answer(client, app):
    h, email = _register(client)
    # واجهة المتابعة تحفظ الدواء خارج الملف حتى جواب المستخدم
    r = client.post('/api/medications', headers=h, json={
        'name': 'دواء سؤال الملف', 'schedule_times': ['08:00'],
        'reminder_enabled': True, 'in_medical_record': False,
        'timezone': 'Africa/Cairo'})
    assert r.status_code == 201, r.get_json()
    med = r.get_json()['medication']
    assert med['in_medical_record'] is False
    # في المتابعة، وليس في الملف الطبي
    tracking = client.get('/api/medications?status=all',
                          headers=h).get_json()['medications']
    assert [m['id'] for m in tracking] == [med['id']]
    record = client.get('/api/medical-record/medications',
                        headers=h).get_json()
    assert record == []
    # ملف التقويم جاهز فور الحفظ (الخطوة التلقائية)
    ics = client.get(f"/api/medications/{med['id']}/calendar.ics", headers=h)
    assert ics.status_code == 200 and b'BEGIN:VCALENDAR' in ics.data
    # جواب غير منطقي يُرفض صراحة ولا يغيّر شيئًا
    bad = client.put(f"/api/medications/{med['id']}/medical-record",
                     headers=h, json={'in_medical_record': 'yes'})
    assert bad.status_code == 400
    assert client.get('/api/medical-record/medications',
                      headers=h).get_json() == []
    # مستخدم آخر لا يقرر عن دواء غيره
    h2, _ = _register(client)
    assert client.put(f"/api/medications/{med['id']}/medical-record",
                      headers=h2,
                      json={'in_medical_record': True}).status_code == 403
    # نعم: نفس الصف يظهر في الملف مرة واحدة بلا تكرار
    yes = client.put(f"/api/medications/{med['id']}/medical-record",
                     headers=h, json={'in_medical_record': True})
    assert yes.status_code == 200
    assert yes.get_json()['medication']['in_medical_record'] is True
    record = client.get('/api/medical-record/medications',
                        headers=h).get_json()
    assert [m['id'] for m in record] == [med['id']]
    with app.app_context():
        patient = _patient(email)
        assert Medication.query.filter_by(
            patient_id=patient.id, name='دواء سؤال الملف').count() == 1
    # بلا الحقل (مسارات أخرى/قديم) يبقى ظاهرًا كما كان
    r2 = client.post('/api/medications', headers=h, json={
        'name': 'دواء بلا سؤال', 'schedule_times': ['09:00'],
        'reminder_enabled': True, 'timezone': 'Africa/Cairo'})
    assert r2.get_json()['medication']['in_medical_record'] is True
    names = [m['name'] for m in client.get(
        '/api/medical-record/medications', headers=h).get_json()]
    assert 'دواء بلا سؤال' in names
