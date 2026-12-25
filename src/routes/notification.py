"""
مسارات API لنظام الإشعارات
"""
from flask import Blueprint, request, jsonify
from src.models.user import db
from src.models.notification import Notification, dedupe_notifications
from src.models.push_subscription import PushSubscription
from src.routes.auth import token_required

notification_bp = Blueprint('notification', __name__, url_prefix='/api/notifications')


@notification_bp.route('', methods=['GET'])
@token_required
def list_notifications(current_user):
    """جلب إشعارات المستخدم الحالي"""
    from src.services.site_notifications import ensure_site_notifications
    ensure_site_notifications(current_user)
    page      = max(request.args.get('page', 1, type=int) or 1, 1)
    per_page  = min(max(request.args.get('per_page', 20, type=int) or 20, 1), 50)
    unread_only = request.args.get('unread') == '1'

    query = Notification.query.filter_by(user_id=current_user.id)
    if unread_only:
        query = query.filter_by(is_read=False)

    # التكرار الحرفي المتقارب حدث واحد: يُطوى في العرض والعدّ معًا.
    all_items = dedupe_notifications(
        query.order_by(Notification.created_at.desc()).all())
    total  = len(all_items)
    unread = len(dedupe_notifications(
        Notification.query.filter_by(user_id=current_user.id, is_read=False)
        .order_by(Notification.created_at.desc()).all()))
    items  = all_items[(page - 1) * per_page: page * per_page]

    return jsonify({
        'notifications': [n.to_dict() for n in items],
        'total':         total,
        'unread_count':  unread,
        'page':          page,
        'per_page':      per_page,
    }), 200


@notification_bp.route('/unread-count', methods=['GET'])
@token_required
def unread_count(current_user):
    """عدد الإشعارات غير المقروءة فقط (للـ polling)"""
    from src.services.site_notifications import ensure_site_notifications
    ensure_site_notifications(current_user)
    count = len(dedupe_notifications(
        Notification.query.filter_by(user_id=current_user.id, is_read=False)
        .order_by(Notification.created_at.desc()).all()))
    return jsonify({'unread_count': count}), 200


@notification_bp.route('/mark-read', methods=['POST'])
@token_required
def mark_read(current_user):
    """تعيين إشعارات كمقروءة. body: { ids: [1,2,3] } أو {} لتعيين الكل"""
    data = request.get_json(silent=True)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        return jsonify({'success': False, 'error': 'بيانات الإشعارات يجب أن تكون JSON صحيحة'}), 400
    ids = data.get('ids')
    if ids is not None:
        if not isinstance(ids, list) or not all(isinstance(item, int) and item > 0 for item in ids):
            return jsonify({'success': False, 'error': 'قائمة معرفات الإشعارات غير صالحة'}), 400

    query = Notification.query.filter_by(user_id=current_user.id, is_read=False)
    if ids:
        # تعليم المطويّ معه: التكرار الحرفي المتقارب لنفس الحدث يُعلَّم كله.
        chosen = Notification.query.filter(
            Notification.user_id == current_user.id,
            Notification.id.in_(ids)).all()
        expanded = set(ids)
        for item in chosen:
            for dup in Notification.query.filter_by(
                    user_id=current_user.id, title=item.title,
                    message=item.message, type=item.type,
                    reference_type=item.reference_type,
                    reference_id=item.reference_id).all():
                if (item.created_at and dup.created_at and abs(
                        (item.created_at - dup.created_at).total_seconds()) <= 120):
                    expanded.add(dup.id)
        query = query.filter(Notification.id.in_(expanded))

    updated = query.update({'is_read': True}, synchronize_session=False)
    db.session.commit()
    return jsonify({'success': True, 'updated': updated}), 200


@notification_bp.route('/<int:notif_id>', methods=['DELETE'])
@token_required
def delete_notification(current_user, notif_id):
    """حذف إشعار"""
    notif = Notification.query.filter_by(id=notif_id, user_id=current_user.id).first_or_404()
    db.session.delete(notif)
    db.session.commit()
    return jsonify({'success': True}), 200


@notification_bp.route('/clear', methods=['DELETE'])
@token_required
def clear_all(current_user):
    """حذف جميع الإشعارات المقروءة"""
    deleted = Notification.query.filter_by(user_id=current_user.id, is_read=True).delete()
    db.session.commit()
    return jsonify({'success': True, 'deleted': deleted}), 200

def _ensure_push_table():
    """Create push_subscriptions on first use (the app does not run migrations on Vercel)."""
    from sqlalchemy import text
    try:
        db.session.execute(text("SELECT 1 FROM push_subscriptions LIMIT 1"))
    except Exception:
        db.session.rollback()
        db.session.execute(text("""
            CREATE TABLE IF NOT EXISTS push_subscriptions (
                id SERIAL PRIMARY KEY,
                user_id INTEGER REFERENCES users(id),
                endpoint TEXT NOT NULL UNIQUE,
                p256dh VARCHAR(200) NOT NULL,
                auth VARCHAR(200) NOT NULL,
                created_at TIMESTAMP NOT NULL DEFAULT NOW()
            )
        """))
        db.session.commit()


# مزودو Web Push المعروفون فقط: الخادم يرسل إلى endpoint لاحقًا، فلا يُقبل
# عنوان يختاره العميل بحرية (SSRF/إعادة ربط جهاز لغير صاحبه).
_PUSH_HOSTS = {
    'fcm.googleapis.com',
    'updates.push.services.mozilla.com',
    'web.push.apple.com',
}
_PUSH_HOST_SUFFIXES = ('.notify.windows.com',)


def _valid_push_endpoint(endpoint):
    from urllib.parse import urlparse
    if not endpoint or len(endpoint) > 2048:
        return False
    try:
        parsed = urlparse(endpoint)
        port = parsed.port
    except ValueError:
        return False
    host = (parsed.hostname or '').lower()
    if parsed.scheme != 'https' or parsed.username or parsed.password:
        return False
    if port not in (None, 443):
        return False
    return host in _PUSH_HOSTS or host.endswith(_PUSH_HOST_SUFFIXES)


def _valid_push_key(value, max_len=200):
    import re
    return bool(value) and len(value) <= max_len and bool(
        re.fullmatch(r'[A-Za-z0-9_\-=]+', value))


@notification_bp.route('/push-subscribe', methods=['POST'])
@token_required
def push_subscribe(current_user):
    """Store a Web Push subscription for the signed-in user only.

    A valid server session is required (revoked/disabled/deletion-pending
    sessions are rejected by token_required), the endpoint must belong to a
    known push provider, and an endpoint already bound to another account
    is never silently rebound.
    """
    _ensure_push_table()
    data = request.get_json(silent=True) or {}
    sub = data.get('subscription') or {}
    endpoint = (sub.get('endpoint') or '').strip()
    keys = sub.get('keys') or {}
    p256dh = (keys.get('p256dh') or '').strip()
    auth = (keys.get('auth') or '').strip()
    if not endpoint or not p256dh or not auth:
        return jsonify({'message': 'بيانات الاشتراك غير كاملة'}), 400
    if not _valid_push_endpoint(endpoint):
        return jsonify({'message': 'عنوان اشتراك الإشعارات غير مدعوم'}), 400
    if not _valid_push_key(p256dh) or not _valid_push_key(auth):
        return jsonify({'message': 'مفاتيح اشتراك الإشعارات غير صالحة'}), 400
    existing = PushSubscription.query.filter_by(endpoint=endpoint).first()
    if existing:
        if existing.user_id not in (None, current_user.id):
            return jsonify({
                'message': 'هذا الجهاز مرتبط بحساب آخر، سجّل الخروج منه أولًا',
            }), 409
        existing.user_id = current_user.id
        existing.p256dh = p256dh
        existing.auth = auth
    else:
        db.session.add(PushSubscription(
            user_id=current_user.id, endpoint=endpoint,
            p256dh=p256dh, auth=auth,
        ))
    db.session.commit()
    return jsonify({'success': True}), 200


@notification_bp.route('/push-subscribe', methods=['DELETE'])
@token_required
def push_unsubscribe(current_user):
    """Remove only the signed-in user's own Web Push subscription."""
    _ensure_push_table()
    data = request.get_json(silent=True) or {}
    endpoint = (data.get('endpoint') or '').strip()
    if not endpoint:
        return jsonify({'message': 'الاشتراك غير محدد'}), 400
    PushSubscription.query.filter_by(
        endpoint=endpoint, user_id=current_user.id).delete()
    db.session.commit()
    return jsonify({'success': True}), 200
