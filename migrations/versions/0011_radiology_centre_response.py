"""Add radiology centre response columns (approve: preparation + appointment + instructions).

تحذير التسلسل: ملف push18 المرحلي 0010_site_settings يراجع أيضاً
0009_ai_mental_health؛ فإذا وصل 0010 إلى main أولاً، غيّر down_revision
أدناه إلى "0010_site_settings" قبل النشر، وإلا رأى Alembic رأسيْن
(two heads). ويجب تشغيل هذا الترحيل في Supabase قبل/مع نشر الكود،
لأن النموذج يطابق هذه الأعمدة — فأي استعلام على طلبات الأشعة يفشل
حتى توجد الأعمدة.

Revision ID: 0011_radiology_centre_response
Revises: 0009_ai_mental_health
"""
from alembic import op
import sqlalchemy as sa

revision = "0011_radiology_centre_response"
down_revision = "0009_ai_mental_health"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "radiology_requests",
        sa.Column("preparation_instructions", sa.Text(), nullable=True),
    )
    op.add_column(
        "radiology_requests",
        sa.Column("approved_by_user_id", sa.Integer(), nullable=True),
    )
    op.add_column(
        "radiology_requests",
        sa.Column("approved_at", sa.DateTime(), nullable=True),
    )
    op.add_column(
        "radiology_requests",
        sa.Column("approval_notes", sa.Text(), nullable=True),
    )


def downgrade():
    op.drop_column("radiology_requests", "approval_notes")
    op.drop_column("radiology_requests", "approved_at")
    op.drop_column("radiology_requests", "approved_by_user_id")
    op.drop_column("radiology_requests", "preparation_instructions")
