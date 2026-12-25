"""Manual numbers removal (Phase 4 — 2026-12-26).

- ``license_number`` becomes nullable on ``doctors``,
  ``nurse_profiles`` and ``provider_registrations``: doctor/nurse
  approval is by uploaded licence + ID documents only, with no
  manual number and no invented ``PENDING-*`` placeholder for new
  rows. Facilities still must write a licence number — enforced
  server-side, not by the column.
- Optional reviewer-written verified numbers on
  ``provider_registrations`` (``verified_license_number`` /
  ``verified_syndicate_number`` / ``verified_national_id`` +
  ``verified_numbers_by/at``): written only by the reviewing admin
  from the documents, never shown publicly, every write audited.

Additive/reversible: no value is deleted or rewritten; old manual
and placeholder values stay hidden exactly as before. The app also
applies this itself on Postgres (``ensure_provider_location_columns``)
because alembic does not run on boot in production; live
alembic_version lags — verify columns directly.

Rollback: drop the five verified columns and restore NOT NULL only
after backfilling NULL licence rows (count them first; take a
backup). Restoring NOT NULL without a backfill will fail by design.
"""
from alembic import op
import sqlalchemy as sa

revision = "0016_verified_numbers"
down_revision = "0015_terms_acceptance"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("doctors", "nurse_profiles", "provider_registrations"):
        op.alter_column(table, "license_number", nullable=True)
    op.add_column("provider_registrations",
                  sa.Column("verified_license_number", sa.String(100)))
    op.add_column("provider_registrations",
                  sa.Column("verified_syndicate_number", sa.String(100)))
    op.add_column("provider_registrations",
                  sa.Column("verified_national_id", sa.String(30)))
    op.add_column("provider_registrations",
                  sa.Column("verified_numbers_by", sa.Integer(),
                            sa.ForeignKey("users.id")))
    op.add_column("provider_registrations",
                  sa.Column("verified_numbers_at", sa.DateTime()))


def downgrade():
    for column in ("verified_numbers_at", "verified_numbers_by",
                   "verified_national_id", "verified_syndicate_number",
                   "verified_license_number"):
        op.drop_column("provider_registrations", column)
    # NOT NULL is intentionally not restored here: NULL licence rows
    # are legitimate Phase 4 data and must be backfilled by a
    # reviewed decision first.
