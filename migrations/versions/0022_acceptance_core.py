"""Phase 8 acceptance core. Additive; see Supabase SQL twin."""
from alembic import op
import sqlalchemy as sa
revision = "0022_acceptance_core"
down_revision = "0021_telegram_read_snapshot"
branch_labels = None
depends_on = None
def upgrade():
    op.add_column("provider_services", sa.Column("acceptance_mode", sa.String(20)))
    op.execute("UPDATE provider_services SET acceptance_mode=CASE WHEN role='doctor' THEN 'appointment' WHEN role='nurse' THEN 'offer' ELSE 'instant' END WHERE acceptance_mode IS NULL OR acceptance_mode=''")
    op.add_column("appointments", sa.Column("alternative_date", sa.DateTime()))
    op.add_column("appointments", sa.Column("alternative_note", sa.Text()))
    op.add_column("appointments", sa.Column("alternative_status", sa.String(20)))
    op.create_table("order_receipt_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("provider_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("received_at", sa.DateTime(), nullable=False),
        sa.Column("first_opened_at", sa.DateTime()),
        sa.Column("acted_at", sa.DateTime()),
        sa.Column("last_action", sa.String(60), server_default=""),
        sa.UniqueConstraint("kind", "order_id", "provider_user_id", name="uq_order_receipt_provider"))
def downgrade():
    op.drop_table("order_receipt_log")
    op.drop_column("appointments", "alternative_status")
    op.drop_column("appointments", "alternative_note")
    op.drop_column("appointments", "alternative_date")
    op.drop_column("provider_services", "acceptance_mode")
