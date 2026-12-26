"""Price summary ceilings Phase 7 (2026-12-26) — item 2.

Additive nullable FLOAT columns on lab_requests,
radiology_requests, pharmacy_orders: provider_ceiling_egp
(catalog total at submission), patient_ceiling_egp (patient's
declared maximum), max_total_egp (effective agreed ceiling).
Old orders keep NULL = no agreed ceiling, shown as such; no
retroactive ceiling invented, no row deleted/rewritten.
App applies same schema itself (ensure_order_flow_tables)
because alembic does not run on boot.
Rollback: drop the nine columns (JSON snapshots stay readable).
"""
from alembic import op
import sqlalchemy as sa

revision = "0019_price_summary_ceilings"
down_revision = "0018_catalog_phase6"
branch_labels = None
depends_on = None

TABLES = ("lab_requests", "radiology_requests", "pharmacy_orders")
COLUMNS = ("provider_ceiling_egp", "patient_ceiling_egp",
           "max_total_egp")


def upgrade():
    for table in TABLES:
        for column in COLUMNS:
            op.add_column(table, sa.Column(column, sa.Float(),
                                           nullable=True))


def downgrade():
    for table in TABLES:
        for column in COLUMNS:
            op.drop_column(table, column)
