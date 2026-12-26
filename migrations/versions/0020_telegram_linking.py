"""Telegram linking (Phase 2 — database + linking only).

Additive only: telegram_links, messaging_notification_preferences,
telegram_messages (metadata only), messaging_pending_actions. On
PostgreSQL the matching Supabase SQL also creates the restricted
sahty_telegram_app role (no password in repo) and the SECURITY DEFINER
functions in sahty_private; apply it only in the approved production SQL step. The app does
not auto-create these tables, and TELEGRAM_ENABLED defaults to false.

Rollback: disable TELEGRAM_ENABLED, revoke EXECUTE / disable the role
login, keep tables for audit; drop only by a separate explicit decision.
"""
import os

from alembic import op
import sqlalchemy as sa

revision = "0020_telegram_linking"
down_revision = "0019_price_summary_ceilings"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        path = os.path.join(
            os.path.dirname(__file__), "..", "..", "supabase",
            "migrations", "20261226060000_telegram_linking.sql")
        with open(path, encoding="utf-8") as handle:
            op.execute(handle.read())
        return
    op.create_table(
        "telegram_links",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("user_id", sa.Integer(),
                  sa.ForeignKey("users.id"), nullable=False),
        sa.Column("chat_id", sa.BigInteger()),
        sa.Column("telegram_user_id", sa.BigInteger()),
        sa.Column("telegram_username", sa.String(64)),
        sa.Column("link_token_hash", sa.LargeBinary(),
                  nullable=False, unique=True),
        sa.Column("token_expires_at", sa.DateTime(timezone=True),
                  nullable=False),
        sa.Column("token_consumed_at", sa.DateTime(timezone=True)),
        sa.Column("token_invalidated_at", sa.DateTime(timezone=True)),
        sa.Column("linked_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("revoke_reason", sa.String(40)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "messaging_notification_preferences",
        sa.Column("user_id", sa.Integer(),
                  sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("channel", sa.String(24), primary_key=True),
        sa.Column("category", sa.String(32), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False,
                  server_default=sa.false()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "telegram_messages",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("link_id", sa.BigInteger(),
                  sa.ForeignKey("telegram_links.id")),
        sa.Column("chat_id_hash", sa.LargeBinary()),
        sa.Column("direction", sa.String(12), nullable=False),
        sa.Column("service_type", sa.String(40), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("telegram_update_id", sa.BigInteger(), unique=True),
        sa.Column("provider_message_id", sa.BigInteger()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "messaging_pending_actions",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("user_id", sa.Integer(),
                  sa.ForeignKey("users.id"), nullable=False),
        sa.Column("channel", sa.String(24), nullable=False),
        sa.Column("link_id", sa.BigInteger(),
                  sa.ForeignKey("telegram_links.id"), nullable=False),
        sa.Column("action_type", sa.String(40), nullable=False),
        sa.Column("entity_type", sa.String(40)),
        sa.Column("entity_id", sa.BigInteger()),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("confirmation_token_hash", sa.LargeBinary(),
                  nullable=False, unique=True),
        sa.Column("idempotency_key", sa.String(160),
                  nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    # Keep link/audit history by default; dropping needs a separate
    # explicit decision after a backup (see module docstring).
    pass
