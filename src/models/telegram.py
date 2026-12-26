"""Telegram linking tables (Phase 2: database + linking only).

Additive only. No message text or medical data is stored. The tables are
created by the Alembic/Supabase migrations; the app does not auto-create
them in production, so publishing this code with TELEGRAM_ENABLED=false
changes nothing until the test-database migration and secrets are in place.
"""
from datetime import datetime

from sqlalchemy import Index, text

from src.models.user import db

TELEGRAM_CATEGORIES = ('order_status', 'appointments', 'lab_results')

# BigInteger identity on PostgreSQL; plain Integer so SQLite tests autoincrement.
BigId = db.BigInteger().with_variant(db.Integer, 'sqlite')


class TelegramLink(db.Model):
    __tablename__ = 'telegram_links'

    id = db.Column(BigId, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    chat_id = db.Column(db.BigInteger)
    telegram_user_id = db.Column(db.BigInteger)
    telegram_username = db.Column(db.String(64))
    link_token_hash = db.Column(db.LargeBinary, nullable=False, unique=True)
    token_expires_at = db.Column(db.DateTime(timezone=True), nullable=False)
    token_consumed_at = db.Column(db.DateTime(timezone=True))
    token_invalidated_at = db.Column(db.DateTime(timezone=True))
    linked_at = db.Column(db.DateTime(timezone=True))
    revoked_at = db.Column(db.DateTime(timezone=True))
    revoke_reason = db.Column(db.String(40))
    created_at = db.Column(
        db.DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True), default=datetime.utcnow,
        onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.CheckConstraint(
            'linked_at IS NULL OR (chat_id IS NOT NULL AND '
            'telegram_user_id IS NOT NULL AND token_consumed_at IS NOT NULL)',
            name='ck_telegram_links_linked_fields'),
        db.CheckConstraint(
            'revoked_at IS NULL OR linked_at IS NOT NULL',
            name='ck_telegram_links_revoked_after_link'),
        db.CheckConstraint(
            'token_consumed_at IS NULL OR token_invalidated_at IS NULL',
            name='ck_telegram_links_token_state'),
        Index(
            'telegram_links_one_active_user', 'user_id', unique=True,
            sqlite_where=text('linked_at IS NOT NULL AND revoked_at IS NULL'),
            postgresql_where=text(
                'linked_at IS NOT NULL AND revoked_at IS NULL')),
        Index(
            'telegram_links_one_active_chat', 'chat_id', unique=True,
            sqlite_where=text('linked_at IS NOT NULL AND revoked_at IS NULL'),
            postgresql_where=text(
                'linked_at IS NOT NULL AND revoked_at IS NULL')),
        Index(
            'telegram_links_one_active_telegram_user', 'telegram_user_id',
            unique=True,
            sqlite_where=text('linked_at IS NOT NULL AND revoked_at IS NULL'),
            postgresql_where=text(
                'linked_at IS NOT NULL AND revoked_at IS NULL')),
        Index('telegram_links_user_created_idx', 'user_id', 'created_at'),
    )


class MessagingNotificationPreference(db.Model):
    __tablename__ = 'messaging_notification_preferences'

    user_id = db.Column(
        db.Integer, db.ForeignKey('users.id'), primary_key=True)
    channel = db.Column(db.String(24), primary_key=True)
    category = db.Column(db.String(32), primary_key=True)
    enabled = db.Column(db.Boolean, nullable=False, default=False)
    updated_at = db.Column(
        db.DateTime(timezone=True), default=datetime.utcnow,
        onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.CheckConstraint(
            "channel IN ('telegram')", name='ck_messaging_pref_channel'),
        db.CheckConstraint(
            "category IN ('order_status', 'appointments', 'lab_results')",
            name='ck_messaging_pref_category'),
    )


class TelegramMessage(db.Model):
    """Metadata only: no text, payload, or medical data."""

    __tablename__ = 'telegram_messages'

    id = db.Column(BigId, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    link_id = db.Column(
        db.BigInteger, db.ForeignKey('telegram_links.id'), index=True)
    chat_id_hash = db.Column(db.LargeBinary)
    direction = db.Column(db.String(12), nullable=False)
    service_type = db.Column(db.String(40), nullable=False)
    status = db.Column(db.String(24), nullable=False)
    telegram_update_id = db.Column(db.BigInteger, unique=True)
    provider_message_id = db.Column(db.BigInteger)
    created_at = db.Column(
        db.DateTime(timezone=True), default=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.CheckConstraint(
            "direction IN ('inbound', 'outbound')",
            name='ck_telegram_messages_direction'),
        db.CheckConstraint(
            "status IN ('received', 'completed', 'refused', 'failed', "
            "'sent')",
            name='ck_telegram_messages_status'),
        Index('telegram_messages_user_created_idx', 'user_id', 'created_at'),
    )


class MessagingPendingAction(db.Model):
    __tablename__ = 'messaging_pending_actions'

    id = db.Column(BigId, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    channel = db.Column(db.String(24), nullable=False)
    link_id = db.Column(
        db.BigInteger, db.ForeignKey('telegram_links.id'), nullable=False)
    action_type = db.Column(db.String(40), nullable=False)
    entity_type = db.Column(db.String(40))
    entity_id = db.Column(db.BigInteger)
    payload_json = db.Column(db.JSON, nullable=False, default=dict)
    confirmation_token_hash = db.Column(
        db.LargeBinary, nullable=False, unique=True)
    idempotency_key = db.Column(db.String(160), nullable=False, unique=True)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=False)
    consumed_at = db.Column(db.DateTime(timezone=True))
    cancelled_at = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(
        db.DateTime(timezone=True), default=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.CheckConstraint(
            "channel IN ('telegram')", name='ck_messaging_action_channel'),
        db.CheckConstraint(
            'consumed_at IS NULL OR cancelled_at IS NULL',
            name='ck_messaging_action_state'),
        Index(
            'messaging_pending_actions_user_expiry_idx',
            'user_id', 'expires_at',
            sqlite_where=text(
                'consumed_at IS NULL AND cancelled_at IS NULL'),
            postgresql_where=text(
                'consumed_at IS NULL AND cancelled_at IS NULL')),
    )
