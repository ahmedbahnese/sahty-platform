"""Telegram routes: settings linking + webhook all services.

The webhook verifies the secret before reading or writing anything and
never accepts a user_id from Telegram. Private reads/actions require a
linked account; writes need explicit in-bot confirmation (see
telegram_actions).
"""
import hmac
import os

from flask import Blueprint, current_app, jsonify, request

from src.routes.auth import token_required
from src.services import telegram_linking as tg
from src.services import telegram_actions as tga
from src.services import telegram_services as tgs

telegram_bp = Blueprint('telegram', __name__, url_prefix='/api/telegram')


def _error(exc):
    return jsonify({'success': False, 'message': exc.message,
                    'code': exc.code}), exc.status


def _disabled_payload():
    return {
        'enabled': False, 'bot_username': tg.bot_username() or None,
        'linked': False, 'telegram_username': None, 'linked_at': None,
        'preferences': {category: False for category in tg.TELEGRAM_CATEGORIES},
    }


@telegram_bp.route('/settings', methods=['GET'])
@token_required
def telegram_settings(current_user):
    if not tg.telegram_enabled():
        return jsonify({'success': True, 'settings': _disabled_payload()})
    try:
        return jsonify({'success': True,
                        'settings': tg.get_settings(current_user.id)})
    except tg.TelegramError as exc:
        return _error(exc)


@telegram_bp.route('/link-token', methods=['POST'])
@token_required
def telegram_link_token(current_user):
    if not tg.telegram_enabled():
        return _error(tg.TelegramError(
            'ربط تليجرام غير مفعّل بعد', 503, 'TELEGRAM_DISABLED'))
    try:
        return jsonify({'success': True,
                        **tg.create_link_token(current_user.id)})
    except tg.TelegramError as exc:
        return _error(exc)


@telegram_bp.route('/unlink', methods=['POST'])
@token_required
def telegram_unlink(current_user):
    if not tg.telegram_enabled():
        return _error(tg.TelegramError(
            'ربط تليجرام غير مفعّل بعد', 503, 'TELEGRAM_DISABLED'))
    try:
        return jsonify({'success': True,
                        'settings': tg.unlink(current_user.id)})
    except tg.TelegramError as exc:
        return _error(exc)


@telegram_bp.route('/preferences', methods=['PUT'])
@token_required
def telegram_preference(current_user):
    if not tg.telegram_enabled():
        return _error(tg.TelegramError(
            'ربط تليجرام غير مفعّل بعد', 503, 'TELEGRAM_DISABLED'))
    data = request.get_json(silent=True) or {}
    try:
        settings = tg.set_preference(
            current_user.id, data.get('category'), data.get('enabled'))
        return jsonify({'success': True, 'settings': settings})
    except tg.TelegramError as exc:
        return _error(exc)


@telegram_bp.route('/message-log', methods=['DELETE'])
@token_required
def telegram_clear_log(current_user):
    if not tg.telegram_enabled():
        return _error(tg.TelegramError(
            'ربط تليجرام غير مفعّل بعد', 503, 'TELEGRAM_DISABLED'))
    try:
        return jsonify({'success': True,
                        'cleared': tg.clear_message_log(current_user.id)})
    except tg.TelegramError as exc:
        return _error(exc)


def _reply(chat_id, service_type, text_value, actor=None, markup=None):
    if service_type == 'menu':
        # Reply keyboard cannot carry a URL button, so the site
        # button goes first and the closable menu keyboard last.
        tg.send_telegram_message(
            chat_id, 'لو عاوز تفتح صحتي دوس الزر ده 👇',
            tg.site_button_markup())
    message_id = tg.send_telegram_message(chat_id, text_value, markup)
    tg.record_outbound(
        chat_id, service_type, message_id,
        user_id=(actor or {}).get('user_id'),
        link_id=(actor or {}).get('link_id'))
    # رد صوتي بعد النص للمساعد/الصحة النفسية بصوت الحساب المحفوظ
    # (الإعدادات). مختصر، وأي فشل لا يمس الرد النصي.
    if (service_type in ('assistant', 'mental') and message_id
            and (actor or {}).get('user_id') and text_value):
        try:
            from src.models.user import User
            from src.services.tts_service import synthesize_saved_voice
            user = User.query.get(actor['user_id'])
            gender = getattr(user, 'voice_gender', None) or 'female'
            spoken = ' '.join(str(text_value).split()[:40])[:300]
            audio, _voice, _cached = synthesize_saved_voice(
                spoken, gender)
            voice_id = tg.send_telegram_audio(chat_id, audio)
            tg.record_outbound(
                chat_id, f'{service_type}_voice', voice_id,
                user_id=actor.get('user_id'),
                link_id=actor.get('link_id'))
        except Exception:
            pass


@telegram_bp.route('/webhook', methods=['POST'])
def telegram_webhook():
    secret = os.environ.get('TELEGRAM_WEBHOOK_SECRET') or ''
    provided = request.headers.get('X-Telegram-Bot-Api-Secret-Token') or ''
    if not secret or not hmac.compare_digest(provided, secret):
        return jsonify({'success': False, 'message': 'غير مصرح'}), 401
    if not tg.telegram_enabled():
        return jsonify({'success': True, 'ignored': 'disabled'})

    update = request.get_json(silent=True) or {}
    update_id = update.get('update_id')
    callback = update.get('callback_query') or {}
    if callback:
        # Ack first, before any DB work, so the button never spins
        # silently even if handling later fails or is a duplicate.
        tg.answer_callback_query(callback.get('id'))
        cb_message = callback.get('message') or {}
        cb_chat = cb_message.get('chat') or {}
        cb_sender = callback.get('from') or {}
        if (not isinstance(update_id, int)
                or not isinstance(cb_chat.get('id'), int)
                or not isinstance(cb_sender.get('id'), int)
                or cb_chat.get('type') != 'private'):
            return jsonify({'success': True, 'ignored': 'unsupported'})
        actor = None
        try:
            actor = tg.resolve_actor(cb_chat['id'], cb_sender['id'])
            if actor:
                actor['chat_id'] = cb_chat['id']
            if not tg.record_inbound(
                    update_id, cb_chat['id'], 'callback',
                    user_id=(actor or {}).get('user_id'),
                    link_id=(actor or {}).get('link_id')):
                return jsonify({'success': True, 'duplicate': True})
            if not actor:
                _reply(cb_chat['id'], 'unlinked',
                       'حساب تليجرام ده مش مربوط بصحتي.', None,
                       tgs.remove_markup())
                return jsonify({'success': True})
            result = tga.handle_callback(
                actor, callback.get('data') or '', update_id)
            if result[0] == 'menu':
                _reply(cb_chat['id'], 'menu',
                       tgs.menu_text(tg.public_site_url()), actor,
                       tgs.reply_markup())
            else:
                markup = result[2] if len(result) > 2 else None
                _reply(cb_chat['id'], result[0], result[1], actor,
                       markup if markup is not False
                       else None)
            return jsonify({'success': True})
        except Exception:
            current_app.logger.exception('telegram callback failed')
            try:
                _reply(cb_chat['id'], 'fallback',
                       'معلش، حصلت لخبطة عندي لحظة. أنا معاك، '
                       'دوس الاختيار تاني أو اكتب /menu.', actor,
                       tga.flow_markup())
            except Exception:
                pass
            return jsonify({'success': True, 'fallback': True})
    message = update.get('message') or {}
    chat = message.get('chat') or {}
    sender = message.get('from') or {}
    chat_id = chat.get('id')
    telegram_user_id = sender.get('id')
    text_value = (message.get('text') or '').strip()
    location = message.get('location') or {}
    if (not isinstance(update_id, int) or not isinstance(chat_id, int)
            or not isinstance(telegram_user_id, int)
            or chat.get('type') != 'private'):
        return jsonify({'success': True, 'ignored': 'unsupported'})

    tg.ensure_webhook()
    site = tg.public_site_url()
    actor = None
    parts = text_value.split(maxsplit=1)
    command = parts[0].split('@')[0].lower() if parts else ''
    argument = parts[1].strip() if len(parts) > 1 else ''

    try:
        if command == '/start' and argument:
            if not tg.record_inbound(update_id, chat_id, 'link_start'):
                return jsonify({'success': True, 'duplicate': True})
            try:
                actor = tg.consume_link_token(
                    argument, chat_id, telegram_user_id,
                    sender.get('username'))
            except tg.TelegramError:
                _reply(chat_id, 'link_refused',
                       'معذرة، رابط الربط غير صالح أو منتهي أو مستخدم '
                       'قبل كده. اعمل رابط جديد من إعدادات صحتي، '
                       'دوس زر «موقع صحتي» تحت.', None,
                       tg.site_button_markup(
                           f'{site}/account-settings#notifications'))
                return jsonify({'success': True})
            _reply(chat_id, 'link_confirmed',
                   'تم ربط حسابك في صحتي بتليجرام بنجاح ✅\n'
                   'إشعارات تليجرام مقفولة حاليًا، وتقدر تفتح اللي '
                   'تحتاجه من إعدادات صحتي بزر «موقع صحتي» تحت. '
                   'واكتب /menu عشان تفتح القائمة.', actor,
                   tg.site_button_markup(
                       f'{site}/account-settings#notifications'))
            return jsonify({'success': True})

        actor = tg.resolve_actor(chat_id, telegram_user_id)
        if actor:
            actor['chat_id'] = chat_id
        service = 'help' if command in ('/start', '/help') else 'unsupported'
        if not tg.record_inbound(
                update_id, chat_id, service,
                user_id=(actor or {}).get('user_id'),
                link_id=(actor or {}).get('link_id')):
            return jsonify({'success': True, 'duplicate': True})
        if not actor:
            _reply(chat_id, 'unlinked',
                   'حساب تليجرام ده مش مربوط بصحتي. سجّل دخولك وفعّل '
                   'الربط من الإعدادات، دوس زر «موقع صحتي» تحت.',
                   None, tg.site_button_markup(f'{site}/login'))
        elif location.get('latitude') is not None:
            result = tga.directory_location(
                actor, location['latitude'], location['longitude'],
                update_id)
            _reply(chat_id, result[0], result[1], actor, result[2])
        elif text_value == '✖️ إغلاق القائمة':
            _reply(chat_id, 'menu_closed',
                   'تمام، قفلت القائمة. اكتب /menu أو دوس زرار القائمة '
                   'جنب الكيبورد لو عاوز تفتحها تاني.', actor,
                   tgs.remove_markup())
        elif command in ('/start', '/help', '/menu') or text_value in (
                '🏠 القائمة الرئيسية', 'القائمة'):
            tg.ensure_webhook()
            tga.clear_conversation(actor['user_id'])
            _reply(chat_id, 'menu', tgs.menu_text(site), actor,
                   tgs.reply_markup())
        elif text_value in tgs.SECTIONS or command in tgs.SECTIONS:
            section = tgs.SECTIONS.get(text_value) or tgs.SECTIONS[command]
            data = tgs.read_snapshot(actor['user_id'], section)
            paths = {'medical': '/medical-record',
                     'appointments': '/appointments',
                     'orders': '/orders', 'medications': '/medications',
                     'notifications': '/'}
            _reply(chat_id, f'read_{section}',
                   tgs.format_snapshot(data, site), actor,
                   tga.flow_markup(links=[(
                       '🌐 موقع صحتي',
                       site + paths.get(section, ''))]))
        elif text_value == '⚙️ إعدادات الإشعارات':
            _reply(chat_id, 'preferences',
                   tgs.preference_text(tg.get_settings(actor['user_id'])),
                   actor, tga.flow_markup())
        elif tgs.parse_preference(text_value):
            category, enabled = tgs.parse_preference(text_value)
            settings = tg.set_preference(actor['user_id'], category, enabled)
            _reply(chat_id, 'preference_set',
                   tgs.preference_text(settings), actor, tga.flow_markup())
        elif (prompt := tga.menu_prompt(
                actor, text_value, update_id)) is not None:
            if isinstance(prompt, tuple):
                _reply(chat_id, 'service_prompt', prompt[0],
                       actor, prompt[1])
            else:
                _reply(chat_id, 'service_prompt', prompt,
                       actor, tga.flow_markup())
        elif text_value == '🧾 طلب جديد':
            _reply(chat_id, 'order_kind',
                   'تمام، تحب تطلب إيه؟ دوس على الخدمة:',
                   actor, tga.flow_markup(extra_rows=[
                       [{'text': '🧪 تحاليل معمل',
                         'callback_data': 'tg:orderkind:lab'},
                        {'text': '🩻 أشعة',
                         'callback_data': 'tg:orderkind:radiology'}],
                       [{'text': '💊 صيدلية',
                         'callback_data': 'tg:orderkind:pharmacy'},
                        {'text': '🏠 زيارة منزلية',
                         'callback_data': 'tg:orderkind:home'}]]))
        elif text_value == '📖 كل الخدمات':
            _reply(chat_id, 'order_help', tga.HELP, actor,
                   tga.flow_markup())
        elif (action := tga.handle(
                actor, text_value, update_id)) is not None:
            if len(action) > 2:
                markup = action[2]
            elif action[0].endswith('_pending'):
                markup = tga.confirm_markup(
                    links=[('🌐 موقع صحتي', site)])
            else:
                markup = tga.flow_markup(
                    links=[('🌐 موقع صحتي', site)])
            _reply(chat_id, action[0], action[1], actor,
                   markup if markup is not False else None)
        else:
            _reply(chat_id, 'unsupported',
                   'اكتب /menu عشان تفتح القائمة، أو اكتب طلبك بكلامك.',
                   actor, tga.flow_markup())
        return jsonify({'success': True})
    except Exception:
        current_app.logger.exception('telegram webhook failed')
        # Never silence: inbound update_id is already recorded, so a
        # 503 retry would be deduped and the user would hear nothing.
        # Send an Egyptian fallback and ack the update instead.
        try:
            _reply(chat_id, 'fallback',
                   'معلش، حصلت لخبطة عندي لحظة وأنا بجهز الرد. '
                   'أنا معاك، ابعت رسالتك تاني أو اكتب /menu '
                   'ونكمل من مكان ما وقفنا.', actor,
                   tga.flow_markup())
        except Exception:
            pass
        return jsonify({'success': True, 'fallback': True})


@telegram_bp.route('/dispatch-events', methods=['POST'])
def telegram_dispatch_events():
    """Cron/ops trigger: send opted-in event notifications, idempotent."""
    secret = (os.environ.get('CRON_SECRET')
              or os.environ.get('TELEGRAM_WEBHOOK_SECRET') or '')
    provided = (request.headers.get('X-Cron-Secret')
                or request.headers.get('X-Telegram-Bot-Api-Secret-Token')
                or '')
    if not secret or not hmac.compare_digest(provided, secret):
        return jsonify({'success': False, 'message': 'غير مصرح'}), 401
    if not tg.telegram_enabled():
        return jsonify({'success': True, 'sent': 0, 'ignored': 'disabled'})
    return jsonify({'success': True,
                    'sent': tga.dispatch_recent_events(),
                    'webhook': tg.ensure_webhook()})
