"""Catalog lists Phase 6 (2026-12-26) — items 11/12/13.

- ``catalog_review_requests``: «مش لاقي العنصر؟ اطلب مراجعته» —
  a review request never enters the current order; approval adds
  the item to the central dictionary and never edits old orders.
- Nullable ``duration_minutes``/``preparation_note`` on provider
  offer tables (lab_test_prices, imaging_prices, pharmacy_drugs):
  declared by the provider only; empty = not declared, never
  invented. Order items snapshot catalog_item_id/code/category/
  duration/preparation at submission (JSON, no schema change).
- New unified orders require catalog_item_id; free-text manual
  items are rejected server-side. Old manual orders stay readable
  as-is (no deletion/rewrite). Barcode deferred and «top 200»
  pending Ahmed/doctor review by his decision.

Additive/reversible. The app applies the same schema itself on
first API request (``ensure_catalog_phase6``) because alembic
does not run on boot; live alembic_version lags — verify directly.
Rollback: drop the review table and the six nullable columns
(order snapshots in JSON remain readable).
"""
from alembic import op
import sqlalchemy as sa

revision = "0018_catalog_phase6"
down_revision = "0017_account_kind_location"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "catalog_review_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("proposed_name_ar", sa.String(300)),
        sa.Column("proposed_name_en", sa.String(300)),
        sa.Column("details", sa.Text()),
        sa.Column("requester_user_id", sa.Integer(),
                  sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False,
                  server_default="pending"),
        sa.Column("reviewer_user_id", sa.Integer(),
                  sa.ForeignKey("users.id")),
        sa.Column("decision_note", sa.Text()),
        sa.Column("catalog_item_id", sa.Integer()),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("decided_at", sa.DateTime()),
        sa.CheckConstraint(
            "kind IN ('lab', 'radiology', 'pharmacy')",
            name="ck_catalog_review_kind"),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_catalog_review_status"),
    )
    for table in ("lab_test_prices", "imaging_prices",
                  "pharmacy_drugs"):
        op.add_column(table, sa.Column(
            "duration_minutes", sa.Integer(), nullable=True))
        op.add_column(table, sa.Column(
            "preparation_note", sa.Text(), nullable=True))


def downgrade():
    for table in ("lab_test_prices", "imaging_prices",
                  "pharmacy_drugs"):
        op.drop_column(table, "preparation_note")
        op.drop_column(table, "duration_minutes")
    op.drop_table("catalog_review_requests")
