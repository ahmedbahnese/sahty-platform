"""Telegram read snapshot (all-services stage 1).
Additive: one SECURITY DEFINER function in Supabase SQL; app self-applies
idempotently on PostgreSQL before first restricted read. Rollback revoke/drop.
"""
import os
from alembic import op
revision = "0021_telegram_read_snapshot"
down_revision = "0020_telegram_linking"
branch_labels = None
depends_on = None

def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        path = os.path.join(os.path.dirname(__file__), "..", "..", "supabase",
                            "migrations",
                            "20261226070000_telegram_read_snapshot.sql")
        with open(path, encoding="utf-8") as handle:
            op.execute(handle.read())

def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("revoke execute on function "
                   "sahty_private.telegram_read_snapshot(integer,text) "
                   "from sahty_telegram_app")
        op.execute("drop function if exists "
                   "sahty_private.telegram_read_snapshot(integer,text)")
