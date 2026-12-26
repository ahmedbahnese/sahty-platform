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
from datetime import datetime, timedelta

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
# Assistant/mental-health conversation stays sticky until the user exits
# (menu / إنهاء المحادثة) or picks another service; refreshed per message.
CONVERSATION_TTL = timedelta(hours=24)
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
    'خدمات صحتي داخل تليجرام:\n'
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
                     'User-Agent': 'Sahty-Telegram-Internal'})
        data = response.get_json(silent=True) or {}
        return response.status_code, data
    finally:
        db.session.rollback()
        row = db.session.get(type(session), session.id)
        if row is not None:
            row.revoked_at = datetime.utcnow()
            row.expires_at = datetime.utcnow()
            db.session.commit()


def _message_of(data, fallback='تعذر تنفيذ الطلب الآن.'):
    if isinstance(data, dict):
        for key in ('message', 'error', 'reply', 'response', 'answer'):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return fallback


# ── pending actions ──────────────────────────────────────────────────

def _clear_expired(user_id):
    now = datetime.utcnow()
    rows = MessagingPendingAction.query.filter(
        MessagingPendingAction.user_id == user_id,
        MessagingPendingAction.consumed_at.is_(None),
        MessagingPendingAction.cancelled_at.is_(None),
        MessagingPendingAction.expires_at <= now).all()
    for row in rows:
        row.cancelled_at = now
        row.payload_json = {}
    if rows:
        db.session.commit()


def _pending(user_id, action_type=None):
    _clear_expired(user_id)
    query = MessagingPendingAction.query.filter(
        MessagingPendingAction.user_id == user_id,
        MessagingPendingAction.channel == 'telegram',
        MessagingPendingAction.consumed_at.is_(None),
        MessagingPendingAction.cancelled_at.is_(None),
        MessagingPendingAction.expires_at > datetime.utcnow())
    if action_type:
        query = query.filter_by(action_type=action_type)
    return query.order_by(MessagingPendingAction.id.desc()).first()


def _store_pending(actor, action_type, payload, update_id):
    # One live pending action per user: a new command replaces the old.
    old = _pending(actor['user_id'])
    if old:
        old.cancelled_at = datetime.utcnow()
        old.payload_json = {}
    ttl = (CONVERSATION_TTL if action_type == 'conversation'
           else PENDING_TTL)
    row = MessagingPendingAction(
        user_id=actor['user_id'], channel='telegram',
        link_id=actor['link_id'], action_type=action_type,
        payload_json=payload,
        confirmation_token_hash=hashlib.sha256(
            secrets.token_bytes(32)).digest(),
        idempotency_key=f'tg:{update_id}:{secrets.token_hex(8)}',
        expires_at=datetime.utcnow() + ttl)
    db.session.add(row)
    db.session.commit()
    return row


def clear_conversation(user_id):
    """Exit sticky assistant/mental mode (menu, other service, unlink
    already cancels pending rows in telegram_linking.unlink)."""
    conv = _pending(user_id, 'conversation')
    if conv:
        _finish_pending(conv, consumed=False)
    return conv is not None


def _finish_pending(row, consumed=True):
    now = datetime.utcnow()
    if consumed:
        row.consumed_at = now
    else:
        row.cancelled_at = now
    row.payload_json = {}
    db.session.commit()


def _confirm_prompt(summary):
    return (f'{summary}\n\nلم يتم التنفيذ بعد. اكتب «تأكيد» للتنفيذ '
            'أو «إلغاء الإجراء» للتراجع. ينتهي خلال 15 دقيقة.')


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
    message_id = tg.send_telegram_message(link.chat_id, text)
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
        return 'لا توجد نتائج مطابقة في الدليل لهذا البحث.'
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
        return data.get('message') or 'لا يوجد أطباء مطابقون حاليًا.'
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


def _assistant(user_id, message, mental=False):
    path = '/api/ai/mental-chat' if mental else '/api/ai/chat'
    status, data = _api(user_id, 'POST', path, {'message': message})
    reply = _message_of(data, '')
    if status != 200 or not reply:
        return reply or 'تعذر الرد الآن، حاول تاني بعد شوية.'
    return reply[:3900]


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


# ── command handling ─────────────────────────────────────────────────

def handle(actor, text_value, update_id):
    """Return (service_type, reply) or None if not an action command."""
    text = _norm(text_value)
    user_id = actor['user_id']

    if text in ('تأكيد', 'تاكيد', 'أكد', 'اكد'):
        row = _pending(user_id)
        if not row or row.action_type == 'conversation':
            return 'confirm_none', 'لا يوجد إجراء بانتظار التأكيد.'
        reply = _execute(actor, row)
        _finish_pending(row, consumed=True)
        return f'action_{row.action_type}', reply
    if text in ('إلغاء الإجراء', 'الغاء الاجراء', 'إلغاء التأكيد'):
        row = _pending(user_id)
        if row:
            _finish_pending(row, consumed=False)
        return 'action_cancelled', 'تم إلغاء الإجراء — لم يتم تنفيذ شيء.'
    if text in ('مساعدة الخدمات', '/services', 'كل الخدمات'):
        return 'services_help', HELP
    if text in EXIT_WORDS:
        clear_conversation(user_id)
        return 'conversation_exit', (
            'تم إنهاء المحادثة. اختار خدمة من القائمة تحت، '
            'أو اكتب /menu')

    # Explicit assistant/mental commands also enter sticky mode.
    match = re.match(r'^(?:اسأل|اسال|مساعد)\s+(.+)$', text, re.S)
    if match:
        _store_pending(actor, 'conversation', {'mode': 'assistant'},
                       update_id)
        return 'assistant', _assistant(user_id, match.group(1))
    match = re.match(r'^(?:صحة نفسية|نفسية)\s+(.+)$', text, re.S)
    if match:
        _store_pending(actor, 'conversation', {'mode': 'mental'},
                       update_id)
        return 'mental', _assistant(user_id, match.group(1), mental=True)

    # Sticky conversation: assistant/mental keep receiving plain
    # messages until exit/menu/other service. Search modes are one-shot.
    conv = _pending(user_id, 'conversation')
    mode = (conv.payload_json or {}).get('mode') if conv else None
    if mode and not text.startswith('/'):
        if mode in STICKY_MODES and text.startswith(COMMAND_STARTERS):
            clear_conversation(user_id)  # switch to that service below
        elif mode == 'assistant':
            conv.expires_at = datetime.utcnow() + CONVERSATION_TTL
            db.session.commit()
            return 'assistant', _assistant(user_id, text)
        elif mode == 'mental':
            conv.expires_at = datetime.utcnow() + CONVERSATION_TTL
            db.session.commit()
            return 'mental', _assistant(user_id, text, mental=True)
        elif mode == 'doctors':
            _finish_pending(conv, consumed=True)
            return 'doctors', _doctors(user_id, text)
        elif mode == 'directory':
            _finish_pending(conv, consumed=True)
            return 'directory', _directory(user_id, 'hospital', text)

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
        _store_pending(actor, 'conversation', {'mode': 'doctors'},
                       update_id)
        return ('اكتب التخصص أو اسم الطبيب للبحث، أو:\n'
                'دليل مستشفى/صيدلية/معمل/أشعة/بنك دم <بحث>\n'
                'طبيب <التخصص> | مواعيد طبيب <رقم>')
    if label == '🤖 المساعد الطبي':
        _store_pending(actor, 'conversation', {'mode': 'assistant'},
                       update_id)
        return ('اكتب سؤالك للمساعد الطبي، وكمل رسايلك معاه على طول '
                'من غير ما تختاره تاني. للخروج اكتب «إنهاء المحادثة» '
                'أو اختار خدمة تانية من القائمة.')
    if label == '🧠 الصحة النفسية':
        _store_pending(actor, 'conversation', {'mode': 'mental'},
                       update_id)
        return ('اكتب رسالتك وكمل على طول من غير ما تختار الصحة '
                'النفسية تاني. للخروج اكتب «إنهاء المحادثة» أو '
                'اختار خدمة تانية. لو في خطر فوري اتصل بالإسعاف 123.')
    if label == '⭐ التقييم':
        clear_conversation(actor['user_id'])
        return ('للتقييم بعد اكتمال الموعد اكتب:\n'
                'قيّم طبيب <رقم الطبيب> موعد <رقم الموعد> <1-5> <تعليق>')
    if label == '🛟 خدمة العملاء':
        clear_conversation(actor['user_id'])
        return 'اكتب: شكوى: <النص> أو اقتراح: <النص> أو استفسار: <النص>'
    return None
