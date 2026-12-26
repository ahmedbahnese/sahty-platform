"""Telegram all-services actions (stages 2-3).

Actor identity is resolved first through the restricted Telegram role in
the webhook. Only then is a short-lived internal session minted for that
linked user, existing APIs are called in-process (all their gates, quotas
and confirmations apply), and the session is revoked immediately. The
token never leaves the server and is never sent to Telegram.

Writes are two-step: a command stores a pending action (15 minutes) and
shows a summary; only an explicit «تأكيد» executes it, «إلغاء الإجراء»
discards it. Payloads are cleared on consume/cancel.
"""
import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from flask import current_app
from sqlalchemy import event
from sqlalchemy.orm import Session

from src.models.notification import Notification
from src.models.telegram import (
    MessagingNotificationPreference, MessagingPendingAction, TelegramLink,
    TelegramMessage)
from src.models.user import User, db
from src.services import telegram_linking as tg

PENDING_TTL = timedelta(minutes=15)
# UX v2 session: 30 minutes idle, slots retained 7 days for resume.
# Stored in messaging_pending_actions (action_type='session'); no new
# table — audit proved the existing row shape sufficient.
CONVERSATION_TTL = timedelta(minutes=30)
SESSION_RETAIN = timedelta(days=7)
SESSION_TYPES = ('session', 'conversation')
STICKY_MODES = ('assistant', 'mental')
EXIT_WORDS = ('إنهاء المحادثة', 'انهاء المحادثة', 'خروج', '/exit', '/stop')
# Structured service commands switch out of a sticky conversation.
COMMAND_STARTERS = (
    'دليل ', 'طبيب ', 'أطباء ', 'اطباء ', 'مواعيد طبيب ', 'احجز طبيب ',
    'إلغاء موعد ', 'قبول بديل موعد ', 'رفض بديل موعد ', 'كتالوج ',
    'جهات ', 'طلب ', 'حالة طلب ', 'إلغاء طلب ', 'موافقة سعر ',
    'زيارة منزلية', 'دواء جديد', 'سجل دواء ', 'قيّم طبيب ',
    'شكوى:', 'اقتراح:', 'استفسار:')
KIND_AR = {'معمل': 'lab', 'أشعة': 'radiology', 'صيدلية': 'pharmacy',
           'زيارة': 'home_care', 'منزلية': 'home_care'}
KIND_LABEL = {'lab': 'معمل', 'radiology': 'أشعة', 'pharmacy': 'صيدلية',
              'home_care': 'زيارة منزلية'}
DIRECTORY_TYPES = {
    'مستشفى': 'hospital', 'مستشفيات': 'hospital',
    'صيدلية': 'pharmacy', 'صيدليات': 'pharmacy',
    'معمل': 'laboratory', 'معامل': 'laboratory',
    'أشعة': 'radiology', 'بنك دم': 'blood_bank',
    'إسعاف': 'ambulance', 'عيادة': 'clinic',
}
HOME_CATEGORIES = {
    'زيارة تمريضية': 'home_visit', 'إقامة': 'home_care_stay',
    'إجراء': 'care_task', 'أخرى': 'other',
    'home_visit': 'home_visit', 'home_care_stay': 'home_care_stay',
    'care_task': 'care_task', 'other': 'other',
}
_AR_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')

HELP = (
    'أهلًا بيك 👋 دي خدمات صحتي هنا في تليجرام، اكتب طلبك بكلامك '
    'العادي وأنا هفهمك:\n'
    '«عاوز دكتور قلب» • «مواعيدي» • «طلباتي» • «عندي صداع»\n'
    '👨‍⚕️ طبيب <التخصص> — بحث أطباء | مواعيد طبيب <رقم>\n'
    '📅 احجز طبيب <رقم> <YYYY-MM-DD> <HH:MM> | إلغاء موعد <رقم>\n'
    '🏥 دليل مستشفى/صيدلية/معمل/أشعة/بنك دم <بحث>\n'
    '🧾 كتالوج معمل/أشعة/صيدلية <بحث> | جهات معمل <رقم العنصر>\n'
    'طلب معمل جهة <رقم> عنصر <رقم> [حد أقصى <جنيه>]\n'
    'حالة طلب معمل <رقم> | إلغاء طلب معمل <رقم> <السبب>\n'
    'موافقة سعر معمل <رقم>\n'
    '🏠 زيارة منزلية: المحافظة | المدينة | زيارة تمريضية | الوصف | العنوان\n'
    '💊 دواء جديد: الاسم | الجرعة | التكرار | 08:00,20:00\n'
    'سجل دواء <رقم> أخدته/فاتني/تخطيت\n'
    '🤖 اسأل <سؤالك> | 🧠 صحة نفسية <رسالتك>\n'
    '⭐ قيّم طبيب <رقم الطبيب> موعد <رقم الموعد> <1-5> <تعليق>\n'
    '🛟 شكوى/اقتراح/استفسار: <النص>\n'
    'أي كتابة تحتاج «تأكيد» بعد المراجعة، و«إلغاء الإجراء» للتراجع.')


def _now():
    return datetime.now(timezone.utc)


def _db_now():
    # Stored values stay naive UTC (existing rows/SQLite); only
    # Python-side comparisons normalize to aware via _aware().
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _aware(value):
    # PostgreSQL timestamptz returns aware datetimes; SQLite returns
    # naive. Comparing either against naive utcnow() raised TypeError
    # in production for every linked user with a session row, which
    # the webhook turned into the instant fallback (and stuck state,
    # because /menu clear hit the same comparison).
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _norm(text):
    return (text or '').strip().translate(_AR_DIGITS)


def _api(user_id, method, path, payload=None, params=None):
    """Call an existing API in-process with a revoked-after-use session."""
    from src.routes.auth import _issue_session
    user = db.session.get(User, user_id)
    if not user or not user.is_active:
        return 403, {'message': 'الحساب غير مفعل.'}
    token, session = _issue_session(user)
    db.session.commit()
    try:
        client = current_app.test_client()
        response = client.open(
            path, method=method, json=payload, query_string=params,
            headers={'Authorization': f'Bearer {token}',
                     'User-Agent': 'Saheaty-Telegram-Internal'})
        data = response.get_json(silent=True) or {}
        return response.status_code, data
    finally:
        db.session.rollback()
        row = db.session.get(type(session), session.id)
        if row is not None:
            row.revoked_at = _db_now()
            row.expires_at = _db_now()
            db.session.commit()


def _message_of(data, fallback='معلش، الطلب ده ما كملش دلوقتي. جرّب تاني بعد شوية.'):
    if isinstance(data, dict):
        for key in ('message', 'error', 'reply', 'response', 'answer'):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return fallback


# ── pending actions ──────────────────────────────────────────────────

def _clear_expired(user_id):
    now = _db_now()
    rows = MessagingPendingAction.query.filter(
        MessagingPendingAction.user_id == user_id,
        MessagingPendingAction.consumed_at.is_(None),
        MessagingPendingAction.cancelled_at.is_(None),
        MessagingPendingAction.expires_at <= now).all()
    for row in rows:
        if row.action_type in SESSION_TYPES:
            continue  # slots retained; resume prompt decides
        row.cancelled_at = now
        # Payload kept until retention cleanup so an expired pending
        # action can be re-summarised for a fresh confirmation (never
        # auto-executed).
    if rows:
        db.session.commit()


def _pending(user_id, action_type=None):
    _clear_expired(user_id)
    query = MessagingPendingAction.query.filter(
        MessagingPendingAction.user_id == user_id,
        MessagingPendingAction.channel == 'telegram',
        MessagingPendingAction.consumed_at.is_(None),
        MessagingPendingAction.cancelled_at.is_(None),
        MessagingPendingAction.expires_at > _db_now())
    if action_type:
        query = query.filter_by(action_type=action_type)
    else:
        query = query.filter(
            MessagingPendingAction.action_type.notin_(SESSION_TYPES))
    return query.order_by(MessagingPendingAction.id.desc()).first()


def _store_pending(actor, action_type, payload, update_id):
    # Session row and write-pending row coexist; a new row replaces only
    # its own group (session vs write), never the other.
    if action_type in SESSION_TYPES:
        old = _pending(actor['user_id'], 'session') or _pending(
            actor['user_id'], 'conversation')
    else:
        old = _pending(actor['user_id'])
    if old:
        old.cancelled_at = _db_now()
        old.payload_json = {}
    ttl = (CONVERSATION_TTL if action_type in SESSION_TYPES
           else PENDING_TTL)
    idem = f'tg:{update_id}:{actor["user_id"]}'
    if MessagingPendingAction.query.filter_by(
            idempotency_key=idem).first():
        idem = f'{idem}:{secrets.token_hex(4)}'
    row = MessagingPendingAction(
        user_id=actor['user_id'], channel='telegram',
        link_id=actor['link_id'], action_type=action_type,
        payload_json=payload,
        confirmation_token_hash=hashlib.sha256(
            secrets.token_bytes(32)).digest(),
        idempotency_key=idem,
        expires_at=_db_now() + ttl)
    db.session.add(row)
    db.session.commit()
    return row


def clear_conversation(user_id):
    """Exit sticky assistant/mental mode (menu, other service, unlink
    already cancels pending rows in telegram_linking.unlink)."""
    return clear_session(user_id)


# ── UX v2 session (existing messaging_pending_actions, no new table) ──

def get_session(user_id):
    """(row, expired) — expired sessions keep slots for a resume prompt."""
    row = (MessagingPendingAction.query.filter(
        MessagingPendingAction.user_id == user_id,
        MessagingPendingAction.channel == 'telegram',
        MessagingPendingAction.action_type.in_(SESSION_TYPES),
        MessagingPendingAction.consumed_at.is_(None),
        MessagingPendingAction.cancelled_at.is_(None))
        .order_by(MessagingPendingAction.id.desc()).first())
    if not row:
        return None, False
    payload = row.payload_json or {}
    # Legacy sticky rows: {mode} only.
    if row.action_type == 'conversation' or 'flow' not in payload:
        mode = payload.get('mode')
        flow = {'assistant': 'medical_chat',
                'mental': 'mental_health'}.get(mode, mode or 'menu')
        row.payload_json = {'flow': flow, 'state': 'chat', 'slots': {},
                            'summary': {}, 'version': 1}
    expired = _aware(row.expires_at) <= _now()
    if expired:
        retain = (row.payload_json or {}).get('retain_until')
        if retain and _aware(retain) <= _now():
            _finish_pending(row, consumed=False)
            return None, False
    return row, expired


def set_session(actor, flow, state, slots, summary, update_id):
    row, _expired = get_session(actor['user_id'])
    version = int(((row.payload_json or {}).get('version') or 0)) + 1 \
        if row else 1
    payload = {'flow': flow, 'state': state, 'slots': slots or {},
               'summary': summary or {}, 'version': version,
               'last_at': _now().isoformat(),
               'retain_until': (_now()
                                + SESSION_RETAIN).isoformat()}
    if row and row.action_type == 'session':
        row.payload_json = payload
        row.expires_at = _db_now() + CONVERSATION_TTL
        db.session.commit()
        return row
    return _store_pending(actor, 'session', payload, update_id)


def touch_session(row):
    payload = dict(row.payload_json or {})
    payload['last_at'] = _now().isoformat()
    payload['retain_until'] = (_now()
                               + SESSION_RETAIN).isoformat()
    payload['version'] = int(payload.get('version') or 0) + 1
    row.payload_json = payload
    row.expires_at = _db_now() + CONVERSATION_TTL
    db.session.commit()


def clear_session(user_id):
    row, _expired = get_session(user_id)
    if row:
        _finish_pending(row, consumed=False)
    return row is not None


def _inline(rows):
    return {'inline_keyboard': rows}


def flow_markup(links=None, extra_rows=None):
    """Inline buttons: ≤3 URL buttons + fixed menu/end row."""
    rows = list(extra_rows or [])
    for label, url in (links or [])[:3]:
        rows.append([{'text': label, 'url': url}])
    rows.append([{'text': '↩️ رجوع', 'callback_data': 'tg:menu'},
                 {'text': '🏠 القائمة الرئيسية',
                  'callback_data': 'tg:menu'},
                 {'text': 'إنهاء المحادثة',
                  'callback_data': 'tg:end'}])
    return _inline(rows)


def confirm_markup(links=None):
    return flow_markup(links, extra_rows=[[
        {'text': '✅ تأكيد', 'callback_data': 'tg:confirm'},
        {'text': 'إلغاء الإجراء', 'callback_data': 'tg:cancel'}]])


EMERGENCY_PATTERNS = (
    'انتحار', 'أقتل نفسي', 'اقتل نفسي', 'أنهي حياتي', 'انهي حياتي',
    'أؤذي نفسي', 'اوذي نفسي', 'مش عاوز أعيش', 'مش عايز اعيش',
    'ألم في الصدر', 'الم في الصدر', 'وجع في صدري', 'ألم صدري',
    'ضيق نفس', 'مش قادر أتنفس', 'مش قادر اتنفس', 'اختناق',
    'فقدان الوعي', 'فقد الوعي', 'أغمى', 'اغمى', 'نزيف شديد',
    'بينزف جامد', 'نزيف مش بيقف')
EMERGENCY_TEXT = (
    '🚨 دي حالة طارئة — اتصل بالإسعاف 123 دلوقتي أو روح أقرب طوارئ '
    'فورًا. متبقاش لوحدك، واطلب مساعدة شخص قريب منك يفضل معاك لحد '
    'ما توصل المساعدة.')


def _is_emergency(text):
    return any(p in text for p in EMERGENCY_PATTERNS)


_SYMPTOMS = ('صداع', 'ألم', 'وجع', 'حرارة', 'سخونية', 'كحة', 'دوخة',
             'غثيان', 'قيء', 'إسهال', 'قلق', 'اكتئاب', 'أرق',
             'تعب', 'إرهاق', 'حساسية', 'طفح', 'مغص', 'إمساك',
             'خفقان', 'تنميل', 'تورم', 'حرقان')
_BODY = ('راسي', 'رأسي', 'دماغي', 'بطني', 'ضهري', 'ظهري', 'رجلي',
         'دراعي', 'صدري', 'رقبتي', 'عيني', 'ودني', 'سناني', 'مفاصلي')
_SEVERITY = ('شديد', 'جامد', 'قوي', 'خفيف', 'بسيط', 'متوسط')
_NEGATION = ('مفيش', 'ما فيش', 'مش عندي', 'معنديش', 'لا يوجد', 'بدون')
_REFERENCE = ('ده', 'دي', 'هو', 'هي', 'نفسه', 'نفسها', 'كده', 'الموضوع ده')


def update_summary(summary, text):
    """Structured limited summary only — never raw message text.

    Corrections replace only their field; negations remove a symptom;
    severity/body-part/associated symptoms enrich follow-up context.
    """
    summary = dict(summary or {})
    age = re.search(
        r'(?:عندي|عمري|سنّي|سني|أنا|انا|لأ|لا)?\s*(\d{1,3})\s*سنة', text)
    if age and 0 < int(age.group(1)) < 130:
        summary['age'] = int(age.group(1))
    duration = re.search(
        r'من\s+(يومين|يوم|أسبوع|اسبوع|شهر|ساعتين|ساعة|امبارح|النهارده|'
        r'\d+\s*(?:يوم|أيام|ايام|أسبوع|ساعة|ساعات))', text)
    if duration:
        summary['duration'] = duration.group(1)
    negated = any(n in text for n in _NEGATION)
    found = [x for x in _SYMPTOMS if x in text]
    if negated and found:
        gone = set(found)
        if summary.get('symptom') in gone:
            summary.pop('symptom', None)
        summary['associated'] = [x for x in summary.get('associated', [])
                                 if x not in gone]
        summary['negated'] = sorted(
            set(summary.get('negated', [])) | gone)
    elif found:
        # Keep the established main symptom; a passing word («أقلق»)
        # must not replace it. New symptoms join as associated.
        if not summary.get('symptom'):
            summary['symptom'] = found[0]
            summary.setdefault('topic', found[0])
        extra = [x for x in found
                 if x != summary.get('symptom')
                 and x not in summary.get('associated', [])]
        if extra:
            summary['associated'] = (
                summary.get('associated', []) + extra)[:4]
        summary['negated'] = [x for x in summary.get('negated', [])
                              if x not in found]
    for part in _BODY:
        if part in text:
            summary['body_part'] = part
            break
    for level in _SEVERITY:
        if level in text:
            summary['severity'] = level
            break
    if any(x in text for x in ('بيزيد', 'زاد', 'أسوأ', 'اسوأ')):
        summary['trend'] = 'بيزيد'
    elif any(x in text for x in ('بيقل', 'قلّ', 'أحسن', 'احسن', 'خف')):
        summary['trend'] = 'بيتحسن'
    return summary


def summary_context(summary):
    parts = []
    if summary.get('age'):
        parts.append(f"العمر {summary['age']} سنة")
    if summary.get('symptom'):
        parts.append(f"العرض الأساسي: {summary['symptom']}")
    if summary.get('body_part'):
        parts.append(f"المكان: {summary['body_part']}")
    if summary.get('severity'):
        parts.append(f"الشدة: {summary['severity']}")
    if summary.get('duration'):
        parts.append(f"المدة: {summary['duration']}")
    if summary.get('associated'):
        parts.append('أعراض مصاحبة: ' + '، '.join(summary['associated']))
    if summary.get('negated'):
        parts.append('مش موجود: ' + '، '.join(summary['negated']))
    if summary.get('trend'):
        parts.append(f"الاتجاه: {summary['trend']}")
    if summary.get('gender'):
        parts.append(f"الجنس كما صحّحه المستخدم: {summary['gender']}")
    return '، '.join(parts)


def _is_reference(text):
    return any(re.search(rf'(?:^|\s){re.escape(x)}(?:\s|$|[؟?])', text)
               for x in _REFERENCE)


def profile_name(user_id):
    from src.models.patient import Patient
    patient = Patient.query.filter_by(user_id=user_id).first()
    if patient and patient.first_name:
        return f'{patient.first_name} {patient.last_name or ""}'.strip()
    user = db.session.get(User, user_id)
    return (user.username if user else None) or None


def strip_name_clause(text):
    """Name is never extracted from free text; drop the clause entirely."""
    cleaned = re.sub(r'(?:^|[،,]\s*)(?:أنا\s+)?اسمي\s+\S+(?:\s+\S+)?',
                     ' ', text)
    return re.sub(r'\s+', ' ', cleaned).strip(' ،,')


def _finish_pending(row, consumed=True):
    now = datetime.utcnow()
    if consumed:
        row.consumed_at = now
    else:
        row.cancelled_at = now
    row.payload_json = {}
    db.session.commit()


def _confirm_prompt(summary):
    return (f'تمام، راجع معايا:\n{summary}\n\nلسه ما نفّذتش حاجة (لم يتم التنفيذ بعد). '
            'لو كده صح دوس «تأكيد»، ولو عاوز تغيّر حاجة دوس '
            '«إلغاء الإجراء» ونرجع لنفس الخطوة. التأكيد صالح 15 دقيقة.')


# ── event notifications ──────────────────────────────────────────────

def _category_of(note):
    ref = (note.reference_type or note.type or '').lower()
    title = note.title or ''
    if 'appointment' in ref or 'موعد' in title:
        return 'appointments'
    if any(x in ref for x in ('lab', 'radiology')) or 'نتيجة' in title \
            or 'تقرير الأشعة' in title:
        return 'lab_results'
    if any(x in ref for x in ('lab', 'radiology', 'pharmacy',
                              'home_care', 'nursing', 'order')) \
            or 'طلب' in title:
        return 'order_status'
    return None


def dispatch_notification(note, session=None):
    """Send one in-app notification to Telegram if linked + opted in.

    Idempotent per notification id via telegram_messages metadata.
    Returns True only on a real Telegram send.
    """
    if not tg.telegram_enabled() or note is None or not note.id:
        return False
    category = _category_of(note)
    if not category:
        return False
    sess = session or db.session
    service = f'event:{note.id}'[:40]
    if sess.query(TelegramMessage).filter_by(
            user_id=note.user_id, direction='outbound',
            service_type=service).first():
        return False
    link = sess.query(TelegramLink).filter(
        TelegramLink.user_id == note.user_id,
        TelegramLink.linked_at.isnot(None),
        TelegramLink.revoked_at.is_(None)).first()
    if not link or not link.chat_id:
        return False
    pref = sess.query(MessagingNotificationPreference).filter_by(
        user_id=note.user_id, channel='telegram',
        category=category).first()
    if not pref or not pref.enabled:
        return False
    text = f'🔔 {note.title}\n{note.message}'[:3900]
    message_id = tg.send_telegram_message(
        link.chat_id, text,
        flow_markup(links=[('🌐 موقع صحتي', tg.public_site_url())]))
    if not message_id:
        return False
    if session is not None and db.engine.dialect.name != 'postgresql':
        sess.add(TelegramMessage(
            user_id=note.user_id, link_id=link.id,
            chat_id_hash=tg.chat_hash(link.chat_id),
            direction='outbound', service_type=service, status='sent',
            provider_message_id=message_id))
        sess.commit()
    else:
        tg.record_outbound(link.chat_id, service, message_id,
                           user_id=note.user_id, link_id=link.id)
    return True


def dispatch_recent_events(limit=100):
    notes = Notification.query.filter(
        Notification.created_at >= datetime.utcnow() - timedelta(days=7)
    ).order_by(Notification.id.desc()).limit(limit).all()
    return sum(1 for note in notes if dispatch_notification(note))


_listener_ready = False


def _install_event_listener():
    global _listener_ready
    if _listener_ready:
        return
    _listener_ready = True

    @event.listens_for(Session, 'after_flush')
    def _collect(session, _ctx):
        ids = [obj.id for obj in session.new
               if isinstance(obj, Notification) and obj.id]
        if ids:
            session.info.setdefault('tg_notification_ids', []).extend(ids)

    @event.listens_for(Session, 'after_commit')
    def _send(session):
        ids = session.info.pop('tg_notification_ids', [])
        if not ids or not tg.telegram_enabled():
            return
        # after_commit: the committing session cannot emit SQL, so
        # dispatch through a fresh session on the same bind.
        from sqlalchemy.orm import sessionmaker
        fresh = sessionmaker(bind=session.get_bind())()
        try:
            for note_id in ids:
                note = fresh.get(Notification, note_id)
                if note:
                    dispatch_notification(note, session=fresh)
        except Exception:
            fresh.rollback()
        finally:
            fresh.close()

    @event.listens_for(Session, 'after_rollback')
    def _drop(session):
        session.info.pop('tg_notification_ids', None)


_install_event_listener()


# ── read/search services ─────────────────────────────────────────────

def _directory(user_id, facility_type, query):
    status, data = _api(user_id, 'GET', '/api/facilities', params={
        'type': facility_type, 'search': query, 'per_page': 10})
    rows = data.get('facilities') or []
    if status != 200 or not rows:
        return 'دورت ومفيش نتيجة مطابقة دلوقتي. جرّب اسم أقصر أو مدينة تانية؟'
    lines = ['🏥 نتائج الدليل:']
    for row in rows[:10]:
        name = row.get('name_ar') or row.get('name_en') or 'منشأة'
        place = '، '.join(x for x in (row.get('city'),
                                      row.get('governorate')) if x)
        phone = row.get('phone') or row.get('phone_number')
        lines.append(f'• {name}' + (f' — {place}' if place else '')
                     + (f'\n  📞 {phone}' if phone else '')
                     + (f"\n  {row['address']}" if row.get('address')
                        else ''))
    return '\n'.join(lines)[:3900]


def _doctors(user_id, specialty):
    status, data = _api(user_id, 'POST', '/api/ai/booking/search',
                        {'specialty': specialty})
    rows = data.get('doctors') or []
    if status != 200:
        return _message_of(data)
    if not rows:
        return data.get('message') or 'مفيش دكتور مطابق متاح دلوقتي. تحب أدوّر في تخصص تاني؟'
    lines = ['👨‍⚕️ الأطباء:']
    for row in rows[:10]:
        fee = row.get('consultation_fee')
        lines.append(
            f"• #{row.get('id')} {row.get('name') or 'طبيب'}"
            f" ({row.get('specialization') or ''})"
            + (' — قابل للحجز ✅' if row.get('bookable')
               else ' — تواصل مع العيادة')
            + (f' | الرسوم {fee} جنيه' if fee is not None
               else ' | الرسوم غير معلنة'))
    if data.get('message'):
        lines.append(data['message'])
    lines.append('لمواعيد طبيب: مواعيد طبيب <رقم>')
    return '\n'.join(lines)[:3900]


def _doctor_slots(user_id, doctor_id):
    status, data = _api(
        user_id, 'GET',
        f'/api/ai/booking/doctors/{doctor_id}/availability',
        params={'days': 14})
    slots = data.get('slots') or []
    if status != 200:
        return _message_of(data)
    if not slots:
        return data.get('message') or 'لا مواعيد متاحة حاليًا لهذا الطبيب.'
    lines = [f'📅 مواعيد طبيب #{doctor_id} المتاحة:']
    for slot in slots[:15]:
        lines.append(f"• {slot.get('date')} {slot.get('time')}"
                     f" ({slot.get('day') or ''})")
    fee = data.get('consultation_fee')
    if fee is not None:
        lines.append(f'الرسوم المعلنة: {fee} جنيه')
    lines.append(f'للحجز: احجز طبيب {doctor_id} <YYYY-MM-DD> <HH:MM>')
    return '\n'.join(lines)


def _catalog(user_id, kind, query):
    status, data = _api(user_id, 'GET', f'/api/orders/catalog/{kind}',
                        params={'q': query, 'limit': 10})
    rows = data.get('items') or []
    if status != 200:
        return _message_of(data)
    if not rows:
        return data.get('message') or 'لا عناصر مطابقة في القاموس.'
    lines = [f'🧾 عناصر {KIND_LABEL[kind]}:']
    for row in rows[:10]:
        lines.append(f"• عنصر #{row.get('catalog_item_id')}: "
                     f"{row.get('name_ar') or row.get('name_en')}")
    lines.append(f'للجهات التي تقدم عنصرًا: جهات {KIND_LABEL[kind]} <رقم العنصر>')
    return '\n'.join(lines)


def _providers(user_id, kind, item_id):
    status, data = _api(user_id, 'GET', f'/api/orders/providers/{kind}',
                        params={'item_ids': item_id})
    rows = data.get('providers') or []
    if status != 200:
        return _message_of(data)
    if not rows:
        return data.get('message') or 'لا جهة معتمدة تقدم هذا العنصر حاليًا.'
    lines = [f'🏢 جهات {KIND_LABEL[kind]} لعنصر #{item_id}:']
    for row in rows[:10]:
        prices = row.get('item_prices') or {}
        price = prices.get(str(item_id))
        lines.append(
            f"• جهة #{row.get('registration_id')}: {row.get('name')}"
            + (f" — {row['city']}" if row.get('city') else '')
            + (f' | {price} جنيه' if price is not None
               else ' | السعر يحدد عند الطلب'))
    lines.append(f'للطلب: طلب {KIND_LABEL[kind]} جهة <رقم> عنصر {item_id}')
    return '\n'.join(lines)


def _order_status(user_id, kind, order_id):
    status, data = _api(user_id, 'GET', f'/api/orders/{kind}/{order_id}')
    if status != 200:
        return _message_of(data, 'الطلب غير موجود أو ليس من طلباتك.')
    order = data.get('order') or data
    label = order.get('status_label_ar') or order.get('flow_status') \
        or order.get('status')
    summary = order.get('price_summary') or {}
    total = summary.get('total_egp', order.get('total_egp'))
    return (f"🧾 طلب {KIND_LABEL[kind]} #{order_id}\nالحالة: {label}\n"
            + (f'الإجمالي: {total} جنيه' if total is not None
               else 'السعر يحدد عند الطلب'))


def _assistant(user_id, message, mental=False, context=None):
    path = '/api/ai/mental-chat' if mental else '/api/ai/chat'
    payload = {'message': message}
    guard = ('رد بمصري طبيعي بسيط ومن غير Markdown أو عناوين أو نجوم. '
             'متكتبش أي لينك أو عنوان موقع في الرد. '
             'متخترعش جنس أو حمل أو حالة طبية مش مذكورة، ولو المستخدم '
             'صحّح معلومة اعتمد تصحيحه فورًا ومتكررش السؤال.')
    payload['history'] = [{'role': 'user', 'content': guard}]
    if context:
        # Structured summary only; raw prior messages are never stored
        # or replayed.
        payload['history'].append({'role': 'user', 'content': (
            f'ملخص منظم سابق: {context}. كمّل الحوار من هنا بمصري '
            'طبيعي قصير ودافي، ومتسألش عن معلومة موجودة في الملخص، '
            'ولو صحّح معلومة اعتمد التصحيح، واسأل سؤال متابعة واحد '
            'بس لو محتاج.')})
    status, data = _api(user_id, 'POST', path, payload)
    reply = _message_of(data, '')
    if status != 200 or not reply:
        return reply or 'معلش، الرد اتأخر من عندي. ابعت رسالتك تاني وأنا معاك.'
    return strip_markdown(reply)[:3900]


# ── write execution (after explicit confirmation) ────────────────────

def _execute(actor, row):
    payload = row.payload_json or {}
    user_id = actor['user_id']
    kind = payload.get('kind')
    if row.action_type == 'book':
        status, data = _api(user_id, 'POST', '/api/ai/booking/appointments',
                            {**payload, 'confirmed': True})
        if status not in (200, 201):
            return _message_of(data)
        appt = data.get('appointment') or {}
        return (f"تم إنشاء طلب الحجز ✅ رقم #{appt.get('id')} "
                f"بتاريخ {payload.get('appointment_date')} — "
                'بانتظار تأكيد الطبيب.')
    if row.action_type == 'cancel_appointment':
        status, data = _api(
            user_id, 'POST',
            f"/api/ai/booking/appointments/{payload['appointment_id']}/cancel",
            {'confirmed': True, 'reason': payload.get('reason')})
        return _message_of(data, 'تم إلغاء الموعد.') if status == 200 \
            else _message_of(data)
    if row.action_type == 'alternative':
        status, data = _api(
            user_id, 'POST',
            f"/api/appointments/{payload['appointment_id']}/alternative/respond",
            {'accept': payload.get('accept') is True})
        return _message_of(data) if status == 200 else _message_of(data)
    if row.action_type == 'order':
        body = dict(payload)
        body['confirmed'] = True
        body['idempotency_key'] = f'tg-pending-{row.id}'
        status, data = _api(user_id, 'POST', f'/api/orders/{kind}', body)
        if status not in (200, 201):
            return _message_of(data)
        order = data.get('order') or {}
        return (f"تم إرسال طلب {KIND_LABEL[kind]} ✅ "
                f"رقم #{order.get('id')}. "
                + (data.get('message') or ''))
    if row.action_type == 'cancel_order':
        status, data = _api(
            user_id, 'POST',
            f"/api/orders/{kind}/{payload['order_id']}/transition",
            {'to': 'cancelled', 'reason': payload.get('reason'),
             'confirm_fee': payload.get('confirm_fee') is True})
        if status != 200:
            return _message_of(data)
        return f"تم إلغاء طلب {KIND_LABEL[kind]} #{payload['order_id']}."
    if row.action_type == 'approve_price':
        status, data = _api(
            user_id, 'POST',
            f"/api/orders/{kind}/{payload['order_id']}/price/approve", {})
        return ('تمت الموافقة على السعر وأصبح نهائيًا ✅'
                if status == 200 else _message_of(data))
    if row.action_type == 'medication_add':
        status, data = _api(user_id, 'POST', '/api/medications/', payload)
        if status not in (200, 201):
            return _message_of(data, 'تعذر إضافة الدواء.')
        med = data.get('medication') or {}
        return f"تمت إضافة الدواء ✅ #{med.get('id')} {payload.get('name')}"
    if row.action_type == 'medication_log':
        status, data = _api(
            user_id, 'POST',
            f"/api/medications/{payload['medication_id']}/log",
            {'status': payload['status']})
        return ('تم تسجيل الجرعة ✅' if status in (200, 201)
                else _message_of(data, 'تعذر تسجيل الجرعة.'))
    if row.action_type == 'rate_doctor':
        status, data = _api(
            user_id, 'POST', f"/api/doctors/{payload['doctor_id']}/rate",
            {'appointment_id': payload['appointment_id'],
             'rating': payload['rating'],
             'comment': payload.get('comment') or ''})
        return _message_of(data, 'شكرًا على تقييمك ✅') \
            if status in (200, 201) else _message_of(data)
    if row.action_type == 'support':
        user = db.session.get(User, user_id)
        status, data = _api(user_id, 'POST', '/api/feedback', {
            'name': (user.username if user else 'مستخدم صحتي'),
            'email': (user.email if user else ''),
            'type': payload['type'], 'subject': payload['subject'],
            'message': payload['message']})
        if status not in (200, 201):
            return _message_of(data, 'تعذر إرسال الرسالة الآن.')
        return (f"تم الإرسال ✅ رقم المتابعة: "
                f"{data.get('tracking_number') or data.get('id')}")
    return 'إجراء غير معروف — لم يتم تنفيذ شيء.'



# ── UX v2 flows (slot filling, buttons, pagination) ───────────────────

PAGE_SIZE = 5
SPECIALTIES = ('قلب', 'باطنة', 'أطفال', 'اطفال', 'عظام', 'جلدية',
               'نساء', 'أسنان', 'اسنان', 'عيون', 'أنف وأذن', 'مخ وأعصاب',
               'صدر', 'كلى', 'مسالك', 'جراحة', 'نفسية', 'تغذية')


def _page_buttons(total, page):
    row = []
    if page > 0:
        row.append({'text': '⬅️ السابق', 'callback_data': 'tg:page:prev'})
    if (page + 1) * PAGE_SIZE < total:
        row.append({'text': 'التالي ➡️', 'callback_data': 'tg:page:next'})
    return [row] if row else []


SPECIALTY_ALIASES = {'قلب': 'قلب وأوعية دموية', 'اطفال': 'أطفال',
                     'اسنان': 'أسنان'}


def _doctors_rows(user_id, specialty):
    specialty = SPECIALTY_ALIASES.get(specialty, specialty)
    status, data = _api(user_id, 'POST', '/api/ai/booking/search',
                        {'specialty': specialty})
    if status != 200:
        return None, _message_of(data)
    return data.get('doctors') or [], data.get('message')


def _doctor_list_reply(actor, specialty, rows, page, update_id):
    slots = {'specialty': specialty, 'page': page,
             'results': [{'id': r.get('id'), 'name': r.get('name'),
                          'specialization': r.get('specialization'),
                          'bookable': bool(r.get('bookable')),
                          'fee': r.get('consultation_fee', r.get('fee'))}
                         for r in rows[:20]]}
    set_session(actor, 'booking_doctor', 'pick_doctor', slots, {},
                update_id)
    chunk = slots['results'][page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
    lines = [f'👨‍⚕️ أطباء {specialty} — اختار طبيب:']
    buttons = []
    for r in chunk:
        fee = (f" | {r['fee']} جنيه" if r['fee'] is not None
               else ' | الرسوم غير معلنة')
        lines.append(f"• #{r['id']} {r['name'] or 'طبيب'}{fee}"
                     + ('' if r['bookable'] else ' — تواصل مع العيادة'))
        if r['bookable']:
            buttons.append([{'text': f"احجز مع {r['name'] or r['id']}"[:60],
                             'callback_data': f"tg:doctor:{r['id']}"}])
    buttons += _page_buttons(len(slots['results']), page)
    return 'booking_doctors', '\n'.join(lines), flow_markup(
        extra_rows=buttons)


def start_booking(actor, specialty, update_id):
    if not specialty:
        set_session(actor, 'booking_doctor', 'ask_specialty', {}, {},
                    update_id)
        return ('booking_ask_specialty',
                'تمام، تحب دكتور تخصص إيه؟ دوس على التخصص أو اكتبه:',
                flow_markup(extra_rows=[
                    [{'text': '❤️ قلب', 'callback_data': 'tg:spec:قلب'},
                     {'text': '🩺 باطنة', 'callback_data': 'tg:spec:باطنة'},
                     {'text': '👶 أطفال', 'callback_data': 'tg:spec:أطفال'}],
                    [{'text': '🦴 عظام', 'callback_data': 'tg:spec:عظام'},
                     {'text': '🦷 أسنان', 'callback_data': 'tg:spec:أسنان'},
                     {'text': '👁️ عيون', 'callback_data': 'tg:spec:عيون'}],
                    [{'text': '🧠 نفسية', 'callback_data': 'tg:spec:نفسية'},
                     {'text': '🤰 نساء', 'callback_data': 'tg:spec:نساء'},
                     {'text': '✨ جلدية', 'callback_data': 'tg:spec:جلدية'}]]))
    rows, message = _doctors_rows(actor['user_id'], specialty)
    if rows is None:
        return 'booking_refused', message, flow_markup()
    if not rows:
        set_session(actor, 'booking_doctor', 'ask_specialty', {}, {},
                    update_id)
        return ('booking_none',
                message or 'لا يوجد أطباء مطابقون حاليًا. '
                'جرّب تخصص تاني؟', flow_markup())
    return _doctor_list_reply(actor, specialty, rows, 0, update_id)


def pick_doctor(actor, doctor_id, update_id):
    status, data = _api(
        actor['user_id'], 'GET',
        f'/api/ai/booking/doctors/{doctor_id}/availability',
        params={'days': 14})
    slots_list = data.get('slots') or []
    if status != 200 or not slots_list:
        return ('booking_no_slots',
                _message_of(data, 'لا مواعيد متاحة حاليًا لهذا الطبيب.'),
                flow_markup())
    row, _e = get_session(actor['user_id'])
    slots = dict((row.payload_json or {}).get('slots') or {}) if row else {}
    slots.update({'doctor_id': doctor_id,
                  'available': slots_list[:15]})
    set_session(actor, 'booking_doctor', 'pick_slot', slots, {},
                update_id)
    buttons = [[{'text': f"{x.get('date')} {x.get('time')}",
                 'callback_data':
                 f"tg:slot:{doctor_id}:{x.get('date')}:{x.get('time')}"}]
               for x in slots_list[:8]]
    fee = data.get('consultation_fee')
    text = f'📅 اختار ميعاد مع طبيب #{doctor_id}:'
    if fee is not None:
        text += f'\nالرسوم المعلنة: {fee} جنيه'
    return 'booking_slots', text, flow_markup(extra_rows=buttons)


def pick_slot(actor, doctor_id, date, time, update_id):
    row, _e = get_session(actor['user_id'])
    slots = dict((row.payload_json or {}).get('slots') or {}) if row else {}
    slots.update({'doctor_id': doctor_id, 'date': date, 'time': time})
    name = profile_name(actor['user_id'])
    if not name:
        set_session(actor, 'booking_doctor', 'ask_name', slots, {},
                    update_id)
        return ('booking_ask_name',
                'آخر خطوة صغيرة: أسجل الحجز باسم مين؟ اكتب الاسم بس.',
                flow_markup())
    return _booking_pending(actor, slots, name, update_id)


def _booking_pending(actor, slots, name, update_id):
    payload = {'doctor_id': slots['doctor_id'],
               'appointment_date': f"{slots['date']}T{slots['time']}:00",
               'appointment_type': 'in_person',
               'reason': 'حجز عبر تليجرام'}
    status, data = _api(actor['user_id'], 'POST',
                        '/api/ai/booking/appointments',
                        {**payload, 'confirmed': False})
    if status != 409 or data.get('code') != 'confirmation_required':
        return 'book_refused', _message_of(data), flow_markup()
    set_session(actor, 'booking_doctor', 'await_confirm', slots, {},
                update_id)
    _store_pending(actor, 'book', payload, update_id)
    return ('book_pending', _confirm_prompt(
        f"حجز باسم {name} مع طبيب #{slots['doctor_id']} بتاريخ "
        f"{slots['date']} {slots['time']}"), confirm_markup())


def start_order(actor, kind, query, update_id):
    if not query:
        set_session(actor, f'order_{kind}', 'ask_item', {'kind': kind},
                    {}, update_id)
        return (f'order_{kind}_ask',
                f'اكتب اسم عنصر {KIND_LABEL[kind]} اللي بتدور عليه '
                '(حرفين على الأقل للاقتراحات).', flow_markup())
    status, data = _api(actor['user_id'], 'GET',
                        f'/api/orders/catalog/{kind}',
                        params={'q': query, 'limit': 20})
    rows = data.get('items') or []
    if status != 200 or not rows:
        set_session(actor, f'order_{kind}', 'ask_item', {'kind': kind},
                    {}, update_id)
        return (f'order_{kind}_none',
                _message_of(data, 'لا عناصر مطابقة. جرّب اسم تاني؟'),
                flow_markup())
    slots = {'kind': kind, 'page': 0, 'results': [
        {'id': r.get('catalog_item_id'),
         'name': r.get('name_ar') or r.get('name_en')} for r in rows]}
    set_session(actor, f'order_{kind}', 'pick_item', slots, {},
                update_id)
    return _item_list_reply(kind, slots)


def _item_list_reply(kind, slots):
    page = slots.get('page', 0)
    chunk = slots['results'][page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
    buttons = [[{'text': (r['name'] or f"عنصر {r['id']}")[:60],
                 'callback_data': f"tg:item:{kind}:{r['id']}"}]
               for r in chunk]
    buttons += _page_buttons(len(slots['results']), page)
    return (f'order_{kind}_items',
            f'🧾 اختار عنصر {KIND_LABEL[kind]}:',
            flow_markup(extra_rows=buttons))


def pick_item(actor, kind, item_id, update_id):
    status, data = _api(actor['user_id'], 'GET',
                        f'/api/orders/providers/{kind}',
                        params={'item_ids': item_id})
    rows = data.get('providers') or []
    if status != 200 or not rows:
        return (f'order_{kind}_no_provider',
                _message_of(data, 'لا جهة معتمدة تقدم هذا العنصر حاليًا.'),
                flow_markup())
    slots = {'kind': kind, 'item_id': item_id, 'page': 0, 'results': [
        {'id': r.get('registration_id'), 'name': r.get('name'),
         'city': r.get('city'),
         'price': (r.get('item_prices') or {}).get(str(item_id))}
        for r in rows[:20]]}
    set_session(actor, f'order_{kind}', 'pick_provider', slots, {},
                update_id)
    buttons = []
    for r in slots['results'][:PAGE_SIZE]:
        price = (f" — {r['price']} جنيه" if r['price'] is not None
                 else ' — السعر يحدد عند الطلب')
        buttons.append([{'text': f"{r['name']}{price}"[:60],
                         'callback_data':
                         f"tg:prov:{kind}:{item_id}:{r['id']}"}])
    buttons += _page_buttons(len(slots['results']), 0)
    return (f'order_{kind}_providers', 'تمام، دي الجهات المتاحة — اختار اللي يناسبك:',
            flow_markup(extra_rows=buttons))


def pick_provider(actor, kind, item_id, provider_id, ceiling, update_id):
    payload = {'kind': kind, 'provider_registration_id': provider_id,
               'items': [{'catalog_item_id': item_id, 'quantity': 1}],
               'fulfillment': 'pickup'}
    if ceiling:
        payload['patient_ceiling_egp'] = ceiling
    status, data = _api(actor['user_id'], 'POST', '/api/orders/quote',
                        payload)
    if status != 200:
        return f'order_{kind}_refused', _message_of(data), flow_markup()
    breakdown = ((data.get('price') or {}).get('breakdown') or {})
    if not breakdown.get('all_priced') and not ceiling:
        set_session(actor, f'order_{kind}', 'ask_ceiling',
                    {'kind': kind, 'item_id': item_id,
                     'provider_id': provider_id}, {}, update_id)
        return (f'order_{kind}_ceiling',
                'السعر بعد قبول الجهة. اكتب حدك الأقصى بالجنيه بس، '
                'وأي سعر فوقه يحتاج موافقتك.', flow_markup())
    set_session(actor, f'order_{kind}', 'await_confirm',
                {'kind': kind, 'item_id': item_id,
                 'provider_id': provider_id}, {}, update_id)
    _store_pending(actor, 'order', payload, update_id)
    total = breakdown.get('total_egp')
    provider = (data.get('provider') or {}).get('name') or ''
    return (f'order_{kind}_pending', _confirm_prompt(
        f'طلب {KIND_LABEL[kind]} من {provider}'
        + (f' بإجمالي معلن {total} جنيه' if total is not None
           else f' بحد أقصى {ceiling} جنيه')), confirm_markup())


HOME_STEPS = [('governorate', 'تمام، الزيارة في محافظة إيه؟'),
              ('city', 'والمدينة أو الحي إيه؟'),
              ('category', 'محتاج زيارة تمريضية ولا إقامة ولا إجراء معين؟'),
              ('description', 'احكيلي باختصار محتاج إيه بالظبط؟'),
              ('address', 'وآخر حاجة، العنوان التفصيلي إيه؟')]


def start_home(actor, update_id):
    set_session(actor, 'home_visit', 'home_governorate', {}, {},
                update_id)
    return 'home_ask', HOME_STEPS[0][1], flow_markup()


def home_step(actor, slots, text, update_id):
    keys = [k for k, _q in HOME_STEPS]
    for key, question in HOME_STEPS:
        if key not in slots:
            if key == 'category' and text not in HOME_CATEGORIES:
                return ('home_ask',
                        'التصنيف واحد من: زيارة تمريضية، إقامة، إجراء، أخرى',
                        flow_markup())
            slots[key] = text
            break
    missing = [q for k, q in HOME_STEPS if k not in slots]
    if missing:
        nxt = keys[len(slots)]
        set_session(actor, 'home_visit', f'home_{nxt}', slots, {},
                    update_id)
        markup = flow_markup()
        if nxt == 'category':
            markup = flow_markup(extra_rows=[
                [{'text': '🩺 زيارة تمريضية',
                  'callback_data': 'tg:homecat:زيارة تمريضية'},
                 {'text': '🏠 إقامة', 'callback_data': 'tg:homecat:إقامة'}],
                [{'text': '💉 إجراء', 'callback_data': 'tg:homecat:إجراء'},
                 {'text': '📋 أخرى', 'callback_data': 'tg:homecat:أخرى'}]])
        return 'home_ask', missing[0], markup
    payload = {'kind': 'home_care', 'governorate': slots['governorate'],
               'city': slots['city'],
               'service_category': HOME_CATEGORIES[slots['category']],
               'description': slots['description'],
               'address': slots['address'], 'dispatch_mode': 'open'}
    status, data = _api(actor['user_id'], 'POST', '/api/orders/quote',
                        payload)
    if status != 200:
        return 'home_refused', _message_of(data), flow_markup()
    set_session(actor, 'home_visit', 'await_confirm', slots, {},
                update_id)
    _store_pending(actor, 'order', payload, update_id)
    return ('home_pending', _confirm_prompt(
        f"طلب زيارة منزلية في {slots['city']}، {slots['governorate']} — "
        'السعر النهائي بعرض تقبله أنت فقط'), confirm_markup())


REDIRECT_PATTERNS = (
    ('تفاعل', '/ai-assistant', '🌐 موقع صحتي'),
    ('جرعة', '/medications', '🌐 موقع صحتي'),
    ('تفسير تحليل', '/ai-assistant', '🌐 موقع صحتي'),
    ('نتيجة تحليل', '/ai-assistant', '🌐 موقع صحتي'),
    ('فحص أعراض', '/symptom-checker', '🌐 موقع صحتي'),
    ('فحص الأعراض', '/symptom-checker', '🌐 موقع صحتي'))


def chat_reply(actor, flow, text, update_id):
    site = tg.public_site_url()
    for pattern, path, label in REDIRECT_PATTERNS:
        if pattern in text:
            return ('redirect_site',
                    'دي خدمة آمنة أكتر على الموقع، والمساعد هناك شغال '
                    'زي ما هو. كمّل هنا في أي خدمة تانية عادي.',
                    flow_markup(links=[(label, f'{site}{path}')]))
    row, _e = get_session(actor['user_id'])
    before = (row.payload_json or {}).get('summary') if row else {}
    summary = update_summary(before, text)
    set_session(actor, flow, 'chat', {}, summary, update_id)
    mental = flow == 'mental_health'
    clean = text.strip(' ؟?!.,')
    if clean in ('ازيك', 'إزيك', 'عامل إيه', 'عامل ايه', 'أهلًا',
                 'اهلا', 'السلام عليكم'):
        name = profile_name(actor['user_id'])
        first = f' {name.split()[0]}' if name else ''
        return ('mental' if mental else 'assistant',
                f'أهلًا{first} 👋 أنا معاك. '
                + ('احكيلي، حاسس بإيه دلوقتي؟' if mental else
                   'قولي، إيه اللي تعبك أو أقدر أساعدك في إيه؟'),
                flow_markup())
    if clean in ('شكرًا', 'شكرا', 'تسلم', 'ربنا يخليك'):
        return ('mental' if mental else 'assistant',
                'العفو، ده واجبي 🌿 أنا موجود لو احتجت تكمل أو '
                'تسأل عن حاجة تانية.', flow_markup())
    if re.search(r'(أنا راجل|انا راجل|أنا ذكر|مش حامل|مش ست|مش بنت)', text):
        summary['gender'] = 'ذكر'
        summary.pop('pregnancy', None)
        set_session(actor, flow, 'chat', {}, summary, update_id)
        return ('mental' if mental else 'assistant',
                'تمام، فهمت وصحّحتها عندي. نكمل من مكان ما وقفنا، '
                'قولي إيه اللي مضايقك دلوقتي؟', flow_markup())
    if re.search(r'(أنا ست|انا ست|أنا بنت|انا بنت|أنا أنثى)', text) \
            and 'مش' not in text:
        summary['gender'] = 'أنثى'
        set_session(actor, flow, 'chat', {}, summary, update_id)
        return ('mental' if mental else 'assistant',
                'تمام، فهمت وصحّحتها عندي. نكمل، قوليلي إيه اللي '
                'مضايقك دلوقتي؟', flow_markup())
    message = text
    if _is_reference(text) and summary_context(summary):
        message = (f'{text} (المقصود من كلامنا اللي فات: '
                   f'{summary_context(summary)})')
    if actor.get('chat_id'):
        # Immediate ack: AI can take ~26s (primary+fallback) against a
        # 30s function limit; the user must never face silence.
        tg.send_telegram_message(
            actor['chat_id'],
            'تمام، أنا معاك وبفكر في كلامك… ثواني وأرد عليك 🌿'
            if mental else 'تمام، فهمتك… ثواني وأرد عليك.')
    try:
        reply = _assistant(actor['user_id'], message, mental=mental,
                           context=summary_context(summary) or None)
    except Exception:
        reply = ('معلش، الرد اتأخر عليّا المرة دي. أنا لسه معاك '
                 'وفاكر كلامنا، ابعت آخر رسالة تاني وأرد على طول.')
    # Acknowledge a correction in plain Egyptian before the answer.
    if before.get('age') and summary.get('age') != before.get('age'):
        reply = (f"تمام، عدّلتها عندي: عمرك {summary['age']} سنة.\n"
                 + reply)
    elif summary.get('negated') and not before.get('negated'):
        reply = ('فهمت، شلت ' + ' و'.join(summary['negated'])
                 + ' من اللي فهمناه.\n' + reply)
    return ('mental' if mental else 'assistant'), reply, flow_markup()


def handle_callback(actor, data, update_id):
    user_id = actor['user_id']
    if data == 'tg:menu':
        clear_session(user_id)
        return 'menu', None, None
    if data == 'tg:end':
        clear_session(user_id)
        return ('conversation_exit',
                'تم إنهاء المحادثة. بياناتك وطلباتك المحفوظة زي ما هي.',
                flow_markup())
    if data == 'tg:confirm':
        return handle(actor, 'تأكيد', update_id)
    if data == 'tg:cancel':
        return handle(actor, 'إلغاء الإجراء', update_id)
    if data in ('tg:resume:yes', 'tg:resume:no'):
        row, _e = get_session(user_id)
        if data == 'tg:resume:no' or not row:
            clear_session(user_id)
            return ('resume_no', 'تمام، نبدأ من الأول على راحتك. تحب نعمل إيه؟',
                    flow_markup())
        touch_session(row)
        payload = row.payload_json or {}
        # Expired pending never auto-executes: rebuild + fresh summary.
        pending = _pending(user_id)
        expired_pending = (MessagingPendingAction.query.filter(
            MessagingPendingAction.user_id == user_id,
            MessagingPendingAction.action_type.notin_(SESSION_TYPES),
            MessagingPendingAction.consumed_at.is_(None),
            MessagingPendingAction.expires_at <= datetime.utcnow())
            .order_by(MessagingPendingAction.id.desc()).first())
        if expired_pending and expired_pending.payload_json and not pending:
            fresh = _store_pending(actor, expired_pending.action_type,
                                   expired_pending.payload_json, update_id)
            expired_pending.payload_json = {}
            db.session.commit()
            return ('resume_pending', _confirm_prompt(
                'العملية اللي كانت مستنية تأكيد لسه محفوظة، '
                'ومتنفذتش تلقائيًا. راجع وأكد من جديد لو لسه عاوزها.'),
                confirm_markup())
        return ('resume_yes',
                f"نكمل من مكان ما وقفنا ({payload.get('flow')}). "
                'اكتب رسالتك الجاية.', flow_markup())
    if data == 'tg:name:yes':
        row, _e = get_session(user_id)
        slots = dict((row.payload_json or {}).get('slots') or {}) if row else {}
        return _booking_pending(actor, slots,
                                slots.get('patient_name') or '', update_id)
    if data == 'tg:name:no':
        row, _e = get_session(user_id)
        slots = dict((row.payload_json or {}).get('slots') or {}) if row else {}
        set_session(actor, 'booking_doctor', 'ask_name', slots, {},
                    update_id)
        return 'booking_ask_name', 'اكتب الاسم الصح بس.', flow_markup()
    if data == 'tg:doctors':
        return start_booking(actor, None, update_id)
    if data == 'tg:directory':
        return directory_start(actor, update_id)
    if data.startswith('tg:dir:'):
        return directory_category(actor, data.split(':', 2)[2], update_id)
    if data == 'tg:dirloc:share':
        row, _e = get_session(user_id)
        slots = dict((row.payload_json or {}).get('slots') or {}) if row else {}
        set_session(actor, 'directory', 'await_location', slots, {},
                    update_id)
        return ('directory_share_location',
                'دوس زر «📍 شارك موقعي» تحت عشان أجيب الأقرب ليك. '
                'موقعك بيستخدم للترتيب بس ومش بيتحفظ في المحادثة.',
                {'keyboard': [[{'text': '📍 شارك موقعي',
                                 'request_location': True}],
                              [{'text': '🏠 القائمة الرئيسية'}]],
                 'resize_keyboard': True, 'one_time_keyboard': True})
    if data == 'tg:dirloc:gov':
        return directory_governorates(actor, 0, update_id)
    if data == 'tg:dirloc:manual':
        row, _e = get_session(user_id)
        slots = dict((row.payload_json or {}).get('slots') or {}) if row else {}
        set_session(actor, 'directory', 'ask_manual', slots, {},
                    update_id)
        return ('directory_manual',
                'اكتب اسم المدينة أو المنشأة بس وأنا أدوّر لك.',
                flow_markup())
    if data.startswith('tg:govpage:'):
        return directory_governorates(actor, int(data.rsplit(':',1)[1]), update_id)
    if data.startswith('tg:gov:'):
        return directory_cities(actor, data.split(':',2)[2], 0, update_id)
    if data.startswith('tg:citypage:'):
        row, _e = get_session(user_id)
        slots = dict((row.payload_json or {}).get('slots') or {}) if row else {}
        return directory_cities(actor, slots.get('governorate',''),
                                int(data.rsplit(':',1)[1]), update_id)
    if data.startswith('tg:city:'):
        row, _e = get_session(user_id)
        slots = dict((row.payload_json or {}).get('slots') or {}) if row else {}
        city = data.split(':',2)[2]
        if city:
            slots['city'] = city
        return directory_results(actor, slots, update_id)
    if data.startswith('tg:spec:'):
        return start_booking(actor, data.split(':', 2)[2], update_id)
    if data.startswith('tg:orderkind:'):
        kind = data.split(':', 2)[2]
        if kind == 'home':
            return start_home(actor, update_id)
        return start_order(actor, kind, '', update_id)
    if data.startswith('tg:support:'):
        kind = data.split(':', 2)[2]
        labels = {'complaint': 'شكوى', 'suggestion': 'اقتراح',
                  'inquiry': 'استفسار'}
        set_session(actor, 'support', 'ask_support',
                    {'type': kind, 'label': labels.get(kind, kind)},
                    {}, update_id)
        return ('support_ask',
                f"تمام، اكتب {labels.get(kind, kind)}ك في رسالة واحدة "
                'وأنا أجهزها لك للتأكيد قبل الإرسال.', flow_markup())
    if data.startswith('tg:homecat:'):
        row, _e = get_session(user_id)
        slots = dict((row.payload_json or {}).get('slots') or {}) if row else {}
        return home_step(actor, slots, data.split(':', 2)[2], update_id)
    parts = data.split(':')
    if len(parts) >= 3 and parts[1] == 'doctor':
        return pick_doctor(actor, int(parts[2]), update_id)
    if len(parts) >= 5 and parts[1] == 'slot':
        return pick_slot(actor, int(parts[2]), parts[3], parts[4],
                         update_id)
    if len(parts) >= 4 and parts[1] == 'item':
        return pick_item(actor, parts[2], int(parts[3]), update_id)
    if len(parts) >= 5 and parts[1] == 'prov':
        return pick_provider(actor, parts[2], int(parts[3]),
                             int(parts[4]), None, update_id)
    if len(parts) >= 3 and parts[1] == 'page':
        row, _e = get_session(user_id)
        if not row:
            return 'page_none', 'الجلسة انتهت، ابدأ البحث من جديد.', flow_markup()
        payload = row.payload_json or {}
        slots = dict(payload.get('slots') or {})
        slots['page'] = max(0, slots.get('page', 0)
                            + (1 if parts[2] == 'next' else -1))
        set_session(actor, payload.get('flow'), payload.get('state'),
                    slots, payload.get('summary'), update_id)
        if payload.get('state') == 'pick_doctor':
            return _doctor_list_reply(actor, slots.get('specialty'),
                                      slots.get('results') or [],
                                      slots['page'], update_id)
        if payload.get('state') == 'pick_item':
            return _item_list_reply(slots.get('kind'), slots)
        return 'page', 'صفحة تانية من النتايج.', flow_markup()
    return ('callback_unknown',
            'معلش، الاختيار ده مش متاح دلوقتي. دوس القائمة الرئيسية '
            'أو اكتب طلبك بكلامك.', flow_markup())


def tgs_snapshot(user_id, section):
    from src.services import telegram_services as tgs
    return tgs.format_snapshot(
        tgs.read_snapshot(user_id, section), tg.public_site_url())


# ── command handling ─────────────────────────────────────────────────

def handle(actor, text_value, update_id, _depth=0):
    """Return (service_type, reply[, markup]) or None."""
    text = _norm(text_value)
    user_id = actor['user_id']
    if _is_emergency(text):
        return 'emergency', EMERGENCY_TEXT, False
    text = strip_name_clause(text)
    if not text:
        return ('clarify', 'تحب أساعدك في إيه؟ حجز، طلب، ولا سؤال طبي؟',
                flow_markup())
    # Multi-intent: «احجز دكتور قلب ومواعيدي» — handle both, in order.
    if _depth == 0:
        multi = re.split(
            r'\s+(?:و|وكمان|وبعدين|وبرضه|كمان)\s*(?=(?:احجز|مواعيدي|'
            r'طلباتي|حالة طلب|اسأل|اطلب|زيارة منزلية|عاوز|عايز)\b)',
            text, maxsplit=1)
        if len(multi) == 2 and multi[0] and multi[1]:
            first = handle(actor, multi[0], update_id, _depth=1)
            second = handle(actor, multi[1], update_id, _depth=1)
            parts = [x for x in (first, second) if x]
            if parts:
                markup = parts[-1][2] if len(parts[-1]) > 2 else flow_markup()
                return ('multi_intent',
                        '\n\n'.join(x[1] for x in parts), markup)

    if text in ('تأكيد', 'تاكيد', 'أكد', 'اكد'):
        row = _pending(user_id)
        if not row or row.action_type == 'conversation':
            return 'confirm_none', 'مفيش حاجة مستنية تأكيدك دلوقتي. تحب نبدأ طلب أو حجز؟'
        reply = _execute(actor, row)
        _finish_pending(row, consumed=True)
        return f'action_{row.action_type}', reply, flow_markup()
    if text in ('إلغاء الإجراء', 'الغاء الاجراء', 'إلغاء التأكيد'):
        row = _pending(user_id)
        if row:
            _finish_pending(row, consumed=False)
        row_s, _e = get_session(user_id)
        flow = (row_s.payload_json or {}).get('flow') if row_s else None
        return ('action_cancelled',
                'تمام، لغيت الإجراء وما نفّذتش حاجة.'
                + (f' لسه في نفس الخدمة ({flow})، كمّل أو اختار غيرها.'
                   if flow else ''), flow_markup())
    if text in ('مساعدة الخدمات', '/services', 'كل الخدمات'):
        return 'services_help', HELP
    if text == '✍️ اكتب منطقتي':
        row_s, _e = get_session(user_id)
        slots = dict((row_s.payload_json or {}).get('slots') or {}) \
            if row_s else {'kind': 'hospital'}
        set_session(actor, 'directory', 'await_location', slots, {},
                    update_id)
        return ('directory_ask_area',
                'اكتب منطقتك بس (المحافظة والمدينة أو الحي).',
                {'remove_keyboard': True})
    if text in EXIT_WORDS:
        clear_conversation(user_id)
        return 'conversation_exit', (
            'تم إنهاء المحادثة. اختار خدمة من القائمة تحت، '
            'أو اكتب /menu')

    nearest = nearest_intent(actor, text, update_id)
    if nearest is not None:
        return nearest
    # Explicit assistant/mental commands enter the session flow.
    match = re.match(r'^(?:اسأل|اسال|مساعد)\s+(.+)$', text, re.S)
    if match:
        return chat_reply(actor, 'medical_chat', match.group(1), update_id)
    match = re.match(r'^(?:صحة نفسية|نفسية)\s+(.+)$', text, re.S)
    if match:
        return chat_reply(actor, 'mental_health', match.group(1),
                          update_id)

    # Session state machine: resume, slot answers, sticky chat.
    row_s, expired = get_session(user_id)
    if row_s and expired and not text.startswith('/'):
        payload = row_s.payload_json or {}
        if text in ('نعم', 'أيوه', 'ايوه', 'نكمل'):
            return handle_callback(actor, 'tg:resume:yes', update_id)
        if text in ('لأ', 'لا', 'مش عاوز'):
            return handle_callback(actor, 'tg:resume:no', update_id)
        flow_label = {'booking_doctor': 'حجز دكتور',
                      'medical_chat': 'المساعد الطبي',
                      'mental_health': 'الصحة النفسية',
                      'home_visit': 'زيارة منزلية'}.get(
                          payload.get('flow'), payload.get('flow'))
        return ('resume_prompt',
                f'كنت في نص {flow_label} — نكمل من مكان ما وقفنا؟',
                flow_markup(extra_rows=[[
                    {'text': 'نعم نكمل', 'callback_data': 'tg:resume:yes'},
                    {'text': 'لأ، من الأول',
                     'callback_data': 'tg:resume:no'}]]))
    if row_s and not text.startswith('/'):
        payload = row_s.payload_json or {}
        flow, state = payload.get('flow'), payload.get('state')
        slots = dict(payload.get('slots') or {})
        structured = text.startswith(COMMAND_STARTERS) or bool(
            re.search(r'(احجز|عاوز دكتور|عايز دكتور|طلب جديد|'
                      r'زيارة منزلية|مواعيدي|طلباتي)', text))
        if state == 'ask_manual' and not structured:
            slots['search'] = text
            return directory_results(actor, slots, update_id)
        if state == 'ask_specialty' and not structured:
            return start_booking(actor, text, update_id)
        if state == 'ask_item' and not structured:
            if len(text) < 2:
                return ('clarify', 'اكتب حرفين على الأقل من اسم العنصر.',
                        flow_markup())
            return start_order(actor, slots.get('kind'), text, update_id)
        if state == 'ask_ceiling' and not structured:
            amount = re.search(r'(\d+(?:\.\d+)?)', text)
            if not amount:
                return ('clarify', 'اكتب الحد الأقصى رقمًا بالجنيه بس.',
                        flow_markup())
            return pick_provider(actor, slots['kind'], slots['item_id'],
                                 slots['provider_id'],
                                 float(amount.group(1)), update_id)
        if state and state.startswith('home_') and not structured:
            return home_step(actor, slots, text, update_id)
        if state == 'ask_name' and not structured:
            slots['patient_name'] = text[:80]
            set_session(actor, 'booking_doctor', 'confirm_name', slots,
                        {}, update_id)
            return ('booking_confirm_name',
                    f'أسجلك باسم {text[:80]}؟',
                    flow_markup(extra_rows=[[
                        {'text': 'نعم', 'callback_data': 'tg:name:yes'},
                        {'text': 'لأ', 'callback_data': 'tg:name:no'}]]))
        if state == 'confirm_name' and text in ('نعم', 'أيوه', 'ايوه'):
            return handle_callback(actor, 'tg:name:yes', update_id)
        if state == 'confirm_name' and text in ('لأ', 'لا'):
            return handle_callback(actor, 'tg:name:no', update_id)
        if state == 'ask_support' and not structured:
            if len(text) < 5:
                return ('clarify', 'اكتب الرسالة كاملة شوية عشان '
                        'توصل واضحة لخدمة العملاء.', flow_markup())
            _store_pending(actor, 'support', {
                'type': slots.get('type', 'inquiry'),
                'subject': f"{slots.get('label', 'رسالة')} عبر تليجرام",
                'message': text[:5000]}, update_id)
            return ('support_pending', _confirm_prompt(
                f"إرسال {slots.get('label', 'رسالة')} لخدمة العملاء"),
                confirm_markup())
        if flow in ('medical_chat', 'mental_health') and not structured:
            return chat_reply(actor, flow, text, update_id)
        if structured:
            clear_session(user_id)

    # Natural-language intents (deterministic first).
    if re.search(r'(احجز|حجز|عاوز دكتور|عايز دكتور)', text):
        specialty = next((x for x in SPECIALTIES if x in text), None)
        if not specialty:
            m = re.search(r'(?:دكتور|طبيب)\s+(\S+)', text)
            specialty = m.group(1) if m else None
        return start_booking(actor, specialty, update_id)
    if re.search(r'(زيارة منزلية|تمريض في البيت|رعاية في البيت)', text) \
            and '|' not in text:
        return start_home(actor, update_id)
    order_intent = re.search(
        r'(?:اطلب|عاوز|عايز|محتاج)\s+(?:تحليل|معمل|أشعة|اشعة|دواء|'
        r'صيدلية)\s*(.*)$', text)
    if order_intent:
        kind = ('radiology' if ('أشعة' in text or 'اشعة' in text)
                else 'pharmacy' if ('دواء' in text or 'صيدلية' in text)
                else 'lab')
        return start_order(actor, kind, order_intent.group(1).strip(),
                           update_id)
    if text in ('مواعيدي', 'مواعيدي إيه', 'عندي مواعيد'):
        data = tgs_snapshot(user_id, 'appointments')
        return 'read_appointments', data, flow_markup()
    if text in ('طلباتي', 'حالة طلبي', 'حالة طلباتي'):
        return ('read_orders', tgs_snapshot(user_id, 'orders'),
                flow_markup())
    if re.search(r'(قلقان|مكتئب|نفسيتي|صحة نفسية)', text):
        return chat_reply(actor, 'mental_health', text, update_id)
    if re.search(r'(عندي|ألم|وجع|صداع|حرارة|سخونية|دوخة)', text):
        return chat_reply(actor, 'medical_chat', text, update_id)

    match = re.match(
        r'^دليل\s+(بنك دم|مستشفيات|مستشفى|صيدليات|صيدلية|معامل|معمل|'
        r'أشعة|إسعاف|عيادة)\s*(.*)$', text)
    if match:
        return 'directory', _directory(
            user_id, DIRECTORY_TYPES[match.group(1)], match.group(2))
    match = re.match(r'^(?:طبيب|أطباء|اطباء)\s+(.+)$', text)
    if match:
        return 'doctors', _doctors(user_id, match.group(1))
    match = re.match(r'^مواعيد طبيب\s+(\d+)$', text)
    if match:
        return 'doctor_slots', _doctor_slots(user_id, int(match.group(1)))

    match = re.match(
        r'^احجز طبيب\s+(\d+)\s+(\d{4}-\d{2}-\d{2})\s+'
        r'(\d{1,2}:\d{2})(?:\s+(عن بعد|اونلاين))?$', text)
    if match:
        when = f'{match.group(2)}T{match.group(3)}:00'
        payload = {'doctor_id': int(match.group(1)),
                   'appointment_date': when,
                   'appointment_type': 'telemedicine' if match.group(4)
                   else 'in_person',
                   'reason': 'حجز عبر تليجرام'}
        status, data = _api(user_id, 'POST', '/api/ai/booking/appointments',
                            {**payload, 'confirmed': False})
        # The booking API refuses unconfirmed creation with a summary;
        # any other refusal (unavailable/no fee) stops here, no pending.
        if status != 409 or data.get('code') != 'confirmation_required':
            return 'book_refused', _message_of(data)
        _store_pending(actor, 'book', payload, update_id)
        return 'book_pending', _confirm_prompt(
            f"حجز طبيب #{payload['doctor_id']} بتاريخ "
            f"{match.group(2)} {match.group(3)}")
    match = re.match(r'^إلغاء موعد\s+(\d+)(?:\s+(.+))?$', text)
    if match:
        _store_pending(actor, 'cancel_appointment', {
            'appointment_id': int(match.group(1)),
            'reason': match.group(2) or 'إلغاء عبر تليجرام'}, update_id)
        return 'cancel_appt_pending', _confirm_prompt(
            f'إلغاء الموعد #{match.group(1)}')
    match = re.match(r'^(قبول|رفض) بديل موعد\s+(\d+)$', text)
    if match:
        _store_pending(actor, 'alternative', {
            'appointment_id': int(match.group(2)),
            'accept': match.group(1) == 'قبول'}, update_id)
        return 'alternative_pending', _confirm_prompt(
            f"{match.group(1)} الميعاد البديل للموعد #{match.group(2)}")

    match = re.match(r'^كتالوج\s+(معمل|أشعة|صيدلية)\s+(.+)$', text)
    if match:
        kind = KIND_AR[match.group(1)]
        return 'catalog', _catalog(user_id, kind, match.group(2))
    match = re.match(r'^جهات\s+(معمل|أشعة|صيدلية)\s+(\d+)$', text)
    if match:
        kind = KIND_AR[match.group(1)]
        return 'providers', _providers(user_id, kind, int(match.group(2)))
    match = re.match(
        r'^طلب\s+(معمل|أشعة|صيدلية)\s+جهة\s+(\d+)\s+عنصر\s+(\d+)'
        r'(?:\s+كمية\s+(\d+))?(?:\s+حد أقصى\s+(\d+(?:\.\d+)?))?$', text)
    if match:
        kind = KIND_AR[match.group(1)]
        payload = {'kind': kind,
                   'provider_registration_id': int(match.group(2)),
                   'items': [{'catalog_item_id': int(match.group(3)),
                              'quantity': int(match.group(4) or 1)}],
                   'fulfillment': 'pickup'}
        if match.group(5):
            payload['patient_ceiling_egp'] = float(match.group(5))
        status, data = _api(user_id, 'POST', '/api/orders/quote', payload)
        if status != 200:
            return 'order_refused', _message_of(data)
        breakdown = ((data.get('price') or {}).get('breakdown') or {})
        total = breakdown.get('total_egp')
        if not breakdown.get('all_priced') and not match.group(5):
            return 'order_needs_ceiling', (
                'السعر بعد قبول الجهة — أعد الطلب مع «حد أقصى <جنيه>» '
                'توافق عليه، وأي سعر فوقه يحتاج موافقتك.')
        _store_pending(actor, 'order', payload, update_id)
        provider = (data.get('provider') or {}).get('name') or ''
        return 'order_pending', _confirm_prompt(
            f"طلب {KIND_LABEL[kind]} من {provider} لعنصر "
            f"#{match.group(3)}"
            + (f' بإجمالي معلن {total} جنيه' if total is not None
               else f" بحد أقصى {match.group(5)} جنيه"))
    match = re.match(r'^حالة طلب\s+(معمل|أشعة|صيدلية|زيارة)\s+(\d+)$', text)
    if match:
        kind = KIND_AR[match.group(1)]
        return 'order_status', _order_status(
            user_id, kind, int(match.group(2)))
    match = re.match(
        r'^إلغاء طلب\s+(معمل|أشعة|صيدلية|زيارة)\s+(\d+)\s+(.+)$', text)
    if match:
        kind = KIND_AR[match.group(1)]
        _store_pending(actor, 'cancel_order', {
            'kind': kind, 'order_id': int(match.group(2)),
            'reason': match.group(3), 'confirm_fee': True}, update_id)
        return 'cancel_order_pending', _confirm_prompt(
            f'إلغاء طلب {KIND_LABEL[kind]} #{match.group(2)} — '
            'قد توجد رسوم إلغاء معلنة للزيارات المنزلية حسب مرحلتها')
    match = re.match(r'^موافقة سعر\s+(معمل|أشعة|صيدلية)\s+(\d+)$', text)
    if match:
        kind = KIND_AR[match.group(1)]
        _store_pending(actor, 'approve_price', {
            'kind': kind, 'order_id': int(match.group(2))}, update_id)
        return 'approve_price_pending', _confirm_prompt(
            f'الموافقة على السعر المعدّل لطلب {KIND_LABEL[kind]} '
            f'#{match.group(2)}')

    match = re.match(r'^زيارة منزلية\s*[:：]?\s*(.+)$', text, re.S)
    if match:
        parts = [p.strip() for p in match.group(1).split('|')]
        if len(parts) < 5:
            return 'home_care_help', (
                'اكتب: زيارة منزلية: المحافظة | المدينة | زيارة تمريضية '
                '| وصف مختصر | العنوان التفصيلي')
        category = HOME_CATEGORIES.get(parts[2])
        if not category:
            return 'home_care_help', (
                'التصنيف واحد من: زيارة تمريضية، إقامة، إجراء، أخرى')
        payload = {'kind': 'home_care', 'governorate': parts[0],
                   'city': parts[1], 'service_category': category,
                   'description': parts[3], 'address': parts[4],
                   'dispatch_mode': 'open'}
        status, data = _api(user_id, 'POST', '/api/orders/quote', payload)
        if status != 200:
            return 'home_care_refused', _message_of(data)
        _store_pending(actor, 'order', payload, update_id)
        return 'home_care_pending', _confirm_prompt(
            f'طلب زيارة منزلية في {parts[1]}، {parts[0]} — '
            'السعر النهائي بعرض تقبله أنت فقط')

    match = re.match(r'^دواء جديد\s*[:：]?\s*(.+)$', text, re.S)
    if match:
        parts = [p.strip() for p in match.group(1).split('|')]
        if not parts or not parts[0]:
            return 'med_help', 'اكتب: دواء جديد: الاسم | الجرعة | التكرار | 08:00'
        times = []
        if len(parts) > 3:
            times = [t.strip() for t in parts[3].split(',') if t.strip()]
        payload = {'name': parts[0],
                   'dosage': parts[1] if len(parts) > 1 else None,
                   'frequency': parts[2] if len(parts) > 2 else None,
                   'schedule_times': times,
                   'reminder_enabled': bool(times),
                   'in_medical_record': True}
        _store_pending(actor, 'medication_add', payload, update_id)
        return 'med_pending', _confirm_prompt(
            f"إضافة دواء {parts[0]}"
            + (f' — {payload["dosage"]}' if payload['dosage'] else '')
            + (f' — تذكير {", ".join(times)}' if times else ''))
    match = re.match(
        r'^سجل دواء\s+(\d+)\s+(أخدته|اخدته|فاتني|تخطيت|أجلت)$', text)
    if match:
        status_map = {'أخدته': 'taken', 'اخدته': 'taken',
                      'فاتني': 'missed', 'تخطيت': 'skipped',
                      'أجلت': 'delayed'}
        _store_pending(actor, 'medication_log', {
            'medication_id': int(match.group(1)),
            'status': status_map[match.group(2)]}, update_id)
        return 'med_log_pending', _confirm_prompt(
            f'تسجيل دواء #{match.group(1)}: {match.group(2)}')

    match = re.match(
        r'^قيّم طبيب\s+(\d+)\s+موعد\s+(\d+)\s+([1-5])(?:\s+(.+))?$',
        text, re.S)
    if match:
        _store_pending(actor, 'rate_doctor', {
            'doctor_id': int(match.group(1)),
            'appointment_id': int(match.group(2)),
            'rating': int(match.group(3)),
            'comment': match.group(4) or ''}, update_id)
        return 'rate_pending', _confirm_prompt(
            f'تقييم الطبيب #{match.group(1)} بـ{match.group(3)} من 5')
    match = re.match(r'^(شكوى|اقتراح|استفسار)\s*[:：]\s*(.+)$', text, re.S)
    if match:
        types = {'شكوى': 'complaint', 'اقتراح': 'suggestion',
                 'استفسار': 'inquiry'}
        message = match.group(2).strip()
        if len(message) < 5:
            return 'support_help', 'اكتب نص الرسالة كاملًا بعد النوع.'
        _store_pending(actor, 'support', {
            'type': types[match.group(1)],
            'subject': f'{match.group(1)} عبر تليجرام',
            'message': message[:5000]}, update_id)
        return 'support_pending', _confirm_prompt(
            f'إرسال {match.group(1)} لخدمة العملاء')
    return None


def menu_prompt(actor, label, update_id):
    """Menu buttons that start an in-bot flow instead of a site link."""
    if label == '👨‍⚕️ الأطباء والدليل':
        return ('تمام، تحب إيه؟',
                flow_markup(extra_rows=[
                    [{'text': '👨‍⚕️ دكتور بالتخصص',
                      'callback_data': 'tg:doctors'}],
                    [{'text': '🏥 دليل منشآت (مستشفى/صيدلية/معمل…)',
                      'callback_data': 'tg:directory'}]]))
    if label == '🤖 المساعد الطبي':
        set_session(actor, 'medical_chat', 'chat', {}, {}, update_id)
        return ('أهلًا بيك 👋 أنا معاك، احكيلي إيه اللي تعبك؟ '
                'وكمل رسايلك عادي من غير ما تختارني تاني، '
                'وأنا فاكر سياق كلامنا.')
    if label == '🧠 الصحة النفسية':
        set_session(actor, 'mental_health', 'chat', {}, {}, update_id)
        return ('اتكلم، أنا معاك 🌿 أنا مساعدك النفسي، سامعك ومن غير '
                'أي أحكام. احكيلي براحتك وكمل رسايلك عادي، وأنا فاكر '
                'كلامنا من غير ما تختارني تاني. لو عاوز تخرج دوس '
                '«إنهاء المحادثة» أو «القائمة الرئيسية». ولو في خطر '
                'فوري اتصل بالإسعاف 123.')
    if label == '⭐ التقييم':
        return ('للتقييم بعد اكتمال الموعد اكتب:\n'
                'قيّم طبيب <رقم الطبيب> موعد <رقم الموعد> <1-5> <تعليق>')
    if label == '🛟 خدمة العملاء':
        return ('أهلًا بيك، إحنا سامعينك. دوس نوع الرسالة:',
                flow_markup(extra_rows=[[
                    {'text': '📣 شكوى', 'callback_data': 'tg:support:complaint'},
                    {'text': '💡 اقتراح', 'callback_data': 'tg:support:suggestion'},
                    {'text': '❓ استفسار', 'callback_data': 'tg:support:inquiry'}]]))
    return None


PLACE_ALIASES = {
    'أبيس': 'أبيس', 'ابيس': 'أبيس', 'أبيس الإسكندرية': 'أبيس، الإسكندرية',
    'ابيس اسكندرية': 'أبيس، الإسكندرية',
    'أبيس اسكندرية': 'أبيس، الإسكندرية',
    'إسكندرية': 'الإسكندرية', 'اسكندرية': 'الإسكندرية',
    'الاسكندرية': 'الإسكندرية',
}
FACILITY_WORDS = {
    'مستشفى': 'hospital', 'مستشفيات': 'hospital',
    'صيدلية': 'pharmacy', 'صيدليات': 'pharmacy', 'صيدليه': 'pharmacy',
    'مركز أشعة': 'radiology', 'مركز اشعة': 'radiology',
    'معمل تحاليل': 'laboratory', 'معمل': 'laboratory',
    'معامل': 'laboratory', 'تحاليل': 'laboratory', 'مختبر': 'laboratory',
    'أشعة': 'radiology', 'اشعة': 'radiology', 'راديولوجي': 'radiology',
    'بنك دم': 'blood_bank', 'إسعاف': 'ambulance', 'عيادة': 'clinic',
}


def normalize_place(text):
    value = re.sub(r'\s+', ' ', (text or '').strip(' ؟?!.,'))
    for alias in sorted(PLACE_ALIASES, key=len, reverse=True):
        value = value.replace(alias, PLACE_ALIASES[alias])
    return value


def extract_area(text):
    normalized = normalize_place(text)
    for alias in sorted(PLACE_ALIASES, key=len, reverse=True):
        if alias in text or PLACE_ALIASES[alias] in normalized:
            # Prefer the fuller Abis+Alexandria form when present.
            if 'أبيس' in normalized and 'الإسكندرية' in normalized:
                return 'أبيس، الإسكندرية'
            return PLACE_ALIASES[alias]
    match = re.search(
        r'(?:أنا في|انا في|ساكن في|منطقة|حي|في)\s+([\u0600-\u06FF ]{2,40})$',
        normalized)
    return match.group(1).strip() if match else None


def strip_markdown(text):
    value = text or ''
    value = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', value)
    value = re.sub(r'(\*\*|__)(.+?)\1', r'\2', value, flags=re.S)
    value = re.sub(r'^\s*#{1,6}\s+', '', value, flags=re.M)
    value = re.sub(r'[*_`#]+', '', value)
    value = re.sub(r'^\s*[-•]\s+', '• ', value, flags=re.M)
    return value.strip()


def nearest_intent(actor, text, update_id):
    """Deterministic nearest-facility intent, before any AI chat."""
    kind = next((v for k, v in FACILITY_WORDS.items() if k in text), None)
    nearest = bool(re.search(r'(أقرب|اقرب|قريب|قريبة|جنبي|حواليّ|حواليا|في منطقتي)', text))
    row, _e = get_session(actor['user_id'])
    payload = (row.payload_json or {}) if row else {}
    in_directory = payload.get('flow') == 'directory'
    area = extract_area(text)
    if not nearest and not (in_directory and area):
        return None
    slots = dict(payload.get('slots') or {}) if in_directory else {}
    slots['kind'] = kind or slots.get('kind') or 'hospital'
    if nearest and not area and slots.get('area'):
        area = slots['area']
    if area:
        slots['area'] = area
        slots['search'] = area.split('،')[0]
        if 'الإسكندرية' in area or 'أبيس' in area:
            # أبيس حي في الإسكندرية: governorate enables widening.
            slots['governorate'] = 'الإسكندرية'
        set_session(actor, 'directory', 'results', slots, {}, update_id)
        result = directory_results(actor, slots, update_id)
        return (result[0],
                f'تمام، فهمت إنك في {area}. ' + result[1], result[2])
    set_session(actor, 'directory', 'await_location', slots, {}, update_id)
    label = DIR_LABEL.get(slots['kind'], 'منشأة')
    return ('directory_share_location',
            f'تمام، أجيب لك أقرب {label}. دوس «📍 شارك موقعي» تحت، '
            'أو اكتب منطقتك بس (المحافظة والمدينة أو الحي) وأنا أكمل.',
            {'keyboard': [[{'text': '📍 شارك موقعي',
                             'request_location': True}],
                          [{'text': '✍️ اكتب منطقتي'},
                           {'text': '🏠 القائمة الرئيسية'}]],
             'resize_keyboard': True, 'one_time_keyboard': True})


# ── directory like website: category → location → nearest ────────────

DIR_CATEGORIES = [
    ('hospital', '🏥 مستشفى'), ('pharmacy', '💊 صيدلية'),
    ('laboratory', '🧪 معمل'), ('radiology', '🩻 أشعة'),
    ('blood_bank', '🩸 بنك دم'), ('ambulance', '🚑 إسعاف'),
    ('clinic', '🏨 عيادة')]
DIR_LABEL = dict(DIR_CATEGORIES)


def directory_start(actor, update_id):
    set_session(actor, 'directory', 'pick_category', {}, {}, update_id)
    rows = [[{'text': label, 'callback_data': f'tg:dir:{key}'}
             for key, label in DIR_CATEGORIES[i:i + 2]]
            for i in range(0, len(DIR_CATEGORIES), 2)]
    return ('directory_category',
            'تمام، بتدور على إيه؟ دوس على النوع:', flow_markup(extra_rows=rows))


def directory_category(actor, kind, update_id):
    set_session(actor, 'directory', 'await_location', {'kind': kind}, {},
                update_id)
    label = DIR_LABEL.get(kind, kind)
    return ('directory_share_location',
            f'تمام، أجيب لك أقرب {label} لموقعك. دوس '
            '«📍 شارك موقعي» تحت وأنا أحدد الأقرب تلقائيًا، '
            'أو اكتب منطقتك بس (المحافظة والمدينة أو الحي).',
            {'keyboard': [[{'text': '📍 شارك موقعي',
                             'request_location': True}],
                          [{'text': '✍️ اكتب منطقتي'},
                           {'text': '🏠 القائمة الرئيسية'}]],
             'resize_keyboard': True, 'one_time_keyboard': True})


def _metadata(user_id):
    status, data = _api(user_id, 'GET', '/api/facilities/metadata')
    return data if status == 200 else {}


def directory_governorates(actor, page, update_id):
    row, _e = get_session(actor['user_id'])
    slots = dict((row.payload_json or {}).get('slots') or {}) if row else {}
    govs = _metadata(actor['user_id']).get('governorates') or []
    slots['page'] = page
    set_session(actor, 'directory', 'pick_governorate', slots, {},
                update_id)
    chunk = govs[page * 8:(page + 1) * 8]
    rows = [[{'text': g, 'callback_data': f'tg:gov:{g}'}
             for g in chunk[i:i + 2]] for i in range(0, len(chunk), 2)]
    nav = []
    if page > 0:
        nav.append({'text': '⬅️ السابق',
                    'callback_data': f'tg:govpage:{page - 1}'})
    if (page + 1) * 8 < len(govs):
        nav.append({'text': 'التالي ➡️',
                    'callback_data': f'tg:govpage:{page + 1}'})
    if nav:
        rows.append(nav)
    return ('directory_gov', 'اختار المحافظة:', flow_markup(extra_rows=rows))


def directory_cities(actor, governorate, page, update_id):
    row, _e = get_session(actor['user_id'])
    slots = dict((row.payload_json or {}).get('slots') or {}) if row else {}
    slots.update({'governorate': governorate, 'page': page})
    set_session(actor, 'directory', 'pick_city', slots, {}, update_id)
    cities = (_metadata(actor['user_id']).get('cities_by_governorate')
              or {}).get(governorate) or []
    if not cities:
        return directory_results(actor, slots, update_id)
    chunk = cities[page * 8:(page + 1) * 8]
    rows = [[{'text': c, 'callback_data': f'tg:city:{c}'}
             for c in chunk[i:i + 2]] for i in range(0, len(chunk), 2)]
    nav = [{'text': 'كل المحافظة', 'callback_data': 'tg:city:'}]
    if page > 0:
        nav.append({'text': '⬅️ السابق',
                    'callback_data': f'tg:citypage:{page - 1}'})
    if (page + 1) * 8 < len(cities):
        nav.append({'text': 'التالي ➡️',
                    'callback_data': f'tg:citypage:{page + 1}'})
    rows.append(nav)
    return ('directory_city', f'اختار مدينة في {governorate}:',
            flow_markup(extra_rows=rows))


def directory_results(actor, slots, update_id, lat=None, lng=None):
    def fetch(params):
        status, data = _api(actor['user_id'], 'GET', '/api/facilities',
                            params=params)
        return status, (data.get('facilities') or [])

    params = {'type': slots.get('kind'), 'per_page': 10}
    if slots.get('governorate'):
        params['governorate'] = slots['governorate']
    if slots.get('city'):
        params['city'] = slots['city']
    if slots.get('search'):
        params['search'] = slots['search']
    if lat is not None and lng is not None:
        params.update({'nearest': '1', 'lat': lat, 'lng': lng})
    status, rows = fetch(params)
    widened = False
    if (status != 200 or not rows) and lat is None \
            and slots.get('governorate') \
            and (slots.get('search') or slots.get('city')):
        # No facility registered in the exact district/city (e.g.
        # أبيس): widen to the whole governorate instead of returning
        # nothing. Distance stays honestly unknown without shared
        # coordinates; results are not claimed nearest-sorted.
        wide = {'type': slots.get('kind'), 'per_page': 10,
                'governorate': slots['governorate']}
        status, rows = fetch(wide)
        widened = bool(rows)
    label = DIR_LABEL.get(slots.get('kind'), 'منشآت')
    if status != 200 or not rows:
        area = slots.get('area')
        return ('directory_none',
                f'دورت على {label}'
                + (f' في {area}' if area else '')
                + (f" وفي {slots['governorate']} كلها"
                   if area and slots.get('governorate')
                   and slots['governorate'] not in area else '')
                + ' ومفيش نتيجة مطابقة مسجلة دلوقتي. '
                + ('جرّب منطقة قريبة أو بحث جديد، ومش هسألك عن '
                   'موقعك تاني.' if area else
                   'جرّب مدينة تانية أو شارك موقعك للأقرب.'),
                flow_markup(extra_rows=[[
                    {'text': '📍 الأقرب لموقعي',
                     'callback_data': 'tg:dirloc:share'},
                    {'text': '🗺️ محافظة تانية',
                     'callback_data': 'tg:dirloc:gov'}]]))
    if widened:
        area = slots.get('area') or slots.get('city') or ''
        lines = [
            f"مفيش {label} مسجلة في {area} نفسها، "
            f"فوسّعت البحث لـ{slots['governorate']} كلها. "
            'دي منشآت موثقة هناك، والمسافة منك غير محددة '
            'من غير مشاركة موقعك:']
    elif lat is not None:
        lines = [f'{label} — دي أقرب النتايج:']
    else:
        lines = [f'{label} — دي النتايج:']
    for r in rows[:10]:
        name = r.get('name_ar') or r.get('name_en') or 'منشأة'
        place = '، '.join(x for x in (r.get('city'),
                                      r.get('governorate')) if x)
        dist = r.get('distance_km')
        lines.append(
            f'• {name}' + (f' — {place}' if place else '')
            + (f'\n  📏 {dist:.1f} كم (مسافة مستقيمة)'
               if isinstance(dist, (int, float))
               else ('\n  📏 المسافة غير محددة'
                     if lat is not None or widened
                     or slots.get('area') else ''))
            + (f"\n  📞 {r.get('phone') or r.get('phone_numbers')}"
               if (r.get('phone') or r.get('phone_numbers')) else '')
            + (f"\n  {r.get('address') or r.get('full_address')}"
               if (r.get('address') or r.get('full_address')) else ''))
    return 'directory_results', '\n'.join(lines)[:3900], flow_markup(
        extra_rows=[[
            {'text': '📍 الأقرب لموقعي',
             'callback_data': 'tg:dirloc:share'},
            {'text': '🔄 بحث جديد', 'callback_data': 'tg:directory'}]])

def directory_location(actor, lat, lng, update_id):
    row, _e = get_session(actor['user_id'])
    slots = dict((row.payload_json or {}).get('slots') or {}) if row else {}
    if not slots.get('kind'):
        slots['kind'] = 'hospital'
    for key in ('search', 'city', 'governorate'):
        slots.pop(key, None)
    return directory_results(actor, slots, update_id, lat=lat, lng=lng)
