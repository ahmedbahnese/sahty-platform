"""Telegram Phase 2 routes: settings linking + webhook (/start, /help).

No orders, appointments, assistant answers, or event notifications in this
phase. The webhook verifies the secret before reading or writing anything,
never accepts a user_id from Telegram, and replies without medical data.
"""
import hmac
import os

from flask import Blueprint, jsonify, request

from src.routes.auth import token_required
from src.services import telegram_linking as tg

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


def _reply(chat_id, service_type, text_value, actor=None):
    message_id = tg.send_telegram_message(chat_id, text_value)
    tg.record_outbound(
        chat_id, service_type, message_id,
        user_id=(actor or {}).get('user_id'),
        link_id=(actor or {}).get('link_id'))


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
    message = update.get('message') or {}
    chat = message.get('chat') or {}
    sender = message.get('from') or {}
    chat_id = chat.get('id')
    telegram_user_id = sender.get('id')
    text_value = (message.get('text') or '').strip()
    if (not isinstance(update_id, int) or not isinstance(chat_id, int)
            or not isinstance(telegram_user_id, int)
            or chat.get('type') != 'private'):
        return jsonify({'success': True, 'ignored': 'unsupported'})

    site = tg.public_site_url()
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
                       'قبل كده. اعمل رابط جديد من إعدادات صحتي: '
                       f'{site}/account-settings#notifications')
                return jsonify({'success': True})
            _reply(chat_id, 'link_confirmed',
                   'تم ربط حسابك في صحتي بتليجرام بنجاح ✅\n'
                   'إشعارات تليجرام مقفولة حاليًا، وتقدر تفتح اللي '
                   'تحتاجه من إعدادات صحتي: '
                   f'{site}/account-settings#notifications', actor)
            return jsonify({'success': True})

        actor = tg.resolve_actor(chat_id, telegram_user_id)
        service = 'help' if command in ('/start', '/help') else 'unsupported'
        if not tg.record_inbound(
                update_id, chat_id, service,
                user_id=(actor or {}).get('user_id'),
                link_id=(actor or {}).get('link_id')):
            return jsonify({'success': True, 'duplicate': True})
        if not actor:
            _reply(chat_id, 'unlinked',
                   'حساب تليجرام ده مش مربوط بصحتي. سجّل دخولك وفعّل '
                   f'الربط من الإعدادات: {site}/login')
        elif command in ('/start', '/help'):
            _reply(chat_id, 'help',
                   'أهلًا بيك في صحتي. حسابك مربوط ✅\n'
                   'تقدر تدير الربط وإشعارات تليجرام من إعدادات صحتي: '
                   f'{site}/account-settings#notifications', actor)
        else:
            _reply(chat_id, 'unsupported',
                   'الخدمة دي لسه مش متاحة على تليجرام. تقدر تستخدم '
                   f'صحتي من الموقع: {site}', actor)
        return jsonify({'success': True})
    except tg.TelegramError:
        # Never leak internals to Telegram; a 503 lets Telegram retry.
        return jsonify({'success': False, 'message': 'حاول تاني'}), 503
