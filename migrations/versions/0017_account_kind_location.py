"""Account kind + one account location (Phase 5 — 2026-12-26).

- ``users.account_kind`` ('real' default | 'directory'): directory
  doctor accounts (DIR-* licence + @sahty.directory email) stay
  publicly displayed for contact only and can never log in, recover
  a password, link via OAuth, or hold a session. Backfill marks
  matching rows and revokes their sessions; no row or password is
  deleted or changed. A supposedly-real directory account is only
  restored by a documented decision (manual flag change).
- Location needs no schema change: ``user_saved_locations`` already
  exists and becomes the single source of truth in code; order
  snapshots stay frozen, legacy ``patients.address`` is only a
  review suggestion, never silently copied to coordinates.

Additive/reversible. The app applies the column/backfill itself on
first API request (``ensure_account_kind``) because alembic does
not run on boot; live alembic_version lags — verify directly.
Rollback: drop ``account_kind`` (directory blocking then falls back
to the email/licence fingerprint in code).
"""
from alembic import op
import sqlalchemy as sa

revision = "0017_account_kind_location"
down_revision = "0016_verified_numbers"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users",
        sa.Column("account_kind", sa.String(20), nullable=False,
                  server_default="real"))
    op.execute(
        "UPDATE users SET account_kind='directory' WHERE "
        "lower(email) LIKE '%@sahty.directory' OR id IN "
        "(SELECT user_id FROM doctors WHERE "
        "license_number LIKE 'DIR-%' AND "
        "lower(email) LIKE '%@sahty.directory')")
    op.execute(
        "UPDATE user_sessions SET revoked_at=CURRENT_TIMESTAMP "
        "WHERE revoked_at IS NULL AND user_id IN "
        "(SELECT id FROM users WHERE account_kind='directory')")


def downgrade():
    op.drop_column("users", "account_kind")
