"""Add mental-health chat daily counter (quota model B: 100/day).

Revision ID: 0009_ai_mental_health
Revises: 0008_push_subscriptions
"""
from alembic import op
import sqlalchemy as sa

revision = "0009_ai_mental_health"
down_revision = "0008_push_subscriptions"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "ai_daily_usage",
        sa.Column("mental_count", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade():
    op.drop_column("ai_daily_usage", "mental_count")
