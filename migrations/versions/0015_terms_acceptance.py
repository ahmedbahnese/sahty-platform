"""Terms acceptance (Phase 3 — 2026-12-26).

- ``terms_versions``: one row per published terms version
  (version + published_at + body_hash of the shared sections text).
- ``user_terms_acceptances``: explicit acceptance per (user, version),
  recorded once with accepted_at, ip_address, user_agent and source
  (register/google/legacy_prompt/provider/admin_directory_internal).
  Admin and directory accounts are recorded internally and never locked.

Additive only: no existing table/column is changed or removed, and no
historical acceptance is deleted. The app also creates both tables
itself (checkfirst) and seeds the current version because alembic does
not run on boot in production; live alembic_version stays behind —
verify the tables directly. On Postgres the app enables RLS with no
anon/authenticated grants.

Rollback: downgrade drops only the two new tables (acceptance proof is
lost; users, sessions and all other data are untouched). Take a backup
and count rows first.
"""
from alembic import op
import sqlalchemy as sa

revision = "0015_terms_acceptance"
down_revision = "0014_medication_reminders"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "terms_versions",
        sa.Column("version", sa.String(40), primary_key=True),
        sa.Column("published_at", sa.DateTime(), nullable=False),
        sa.Column("body_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "user_terms_acceptances",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(),
                  sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("version", sa.String(40),
                  sa.ForeignKey("terms_versions.version"),
                  nullable=False),
        sa.Column("accepted_at", sa.DateTime(), nullable=False),
        sa.Column("ip_address", sa.String(45)),
        sa.Column("user_agent", sa.Text()),
        sa.Column("source", sa.String(40), nullable=False),
        sa.UniqueConstraint(
            "user_id", "version",
            name="uq_user_terms_acceptance_user_version"),
        sa.CheckConstraint(
            "source IN ('register', 'google', 'legacy_prompt', "
            "'provider', 'admin_directory_internal')",
            name="ck_user_terms_acceptance_source"),
    )
    op.create_index("ix_user_terms_acceptances_user_id",
                    "user_terms_acceptances", ["user_id"])
    op.create_index("ix_user_terms_acceptances_version",
                    "user_terms_acceptances", ["version"])


def downgrade():
    op.drop_index("ix_user_terms_acceptances_version",
                  table_name="user_terms_acceptances")
    op.drop_index("ix_user_terms_acceptances_user_id",
                  table_name="user_terms_acceptances")
    op.drop_table("user_terms_acceptances")
    op.drop_table("terms_versions")
