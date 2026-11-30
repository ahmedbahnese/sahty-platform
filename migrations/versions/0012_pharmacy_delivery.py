"""Add pharmacy delivery-cycle columns (courier + delivered).

دورة الصيدلية: طلب صرف -> تأكيد -> إرسال مندوب توصيل -> تأكيد التوصيل.
الأعمدة الجديدة على pharmacy_orders فقط؛ لا مساس بجدول prescriptions.

تحذير التسلسل: ملف push18 المرحلي 0010_site_settings يراجع أيضاً
0009_ai_mental_health؛ فإذا وصل 0010 إلى main أولاً، غيّر down_revision
في 0011 إلى "0010_site_settings" أولاً (0012 يبقى مراجعاً لـ 0011).
ويجب تشغيل هذا الترحيل في Supabase قبل/مع نشر الكود، لأن النموذج
يطابق هذه الأعمدة — فأي استعلام على طلبات الصيدلية يفشل حتى توجد
الأعمدة. ولا تُحدَّث قيمة alembic_version (تبقى 0006 حياً) — تحقق من
الأعمدة مباشرة بدل الاعتماد على رقم الإصدار.

Revision ID: 0012_pharmacy_delivery
Revises: 0011_radiology_centre_response
"""
from alembic import op
import sqlalchemy as sa

revision = "0012_pharmacy_delivery"
down_revision = "0011_radiology_centre_response"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "pharmacy_orders",
        sa.Column("courier_name", sa.String(200), nullable=True),
    )
    op.add_column(
        "pharmacy_orders",
        sa.Column("courier_phone", sa.String(50), nullable=True),
    )
    op.add_column(
        "pharmacy_orders",
        sa.Column("courier_notes", sa.Text(), nullable=True),
    )
    op.add_column(
        "pharmacy_orders",
        sa.Column("out_for_delivery_at", sa.DateTime(), nullable=True),
    )
    op.add_column(
        "pharmacy_orders",
        sa.Column("delivered_at", sa.DateTime(), nullable=True),
    )


def downgrade():
    op.drop_column("pharmacy_orders", "delivered_at")
    op.drop_column("pharmacy_orders", "out_for_delivery_at")
    op.drop_column("pharmacy_orders", "courier_notes")
    op.drop_column("pharmacy_orders", "courier_phone")
    op.drop_column("pharmacy_orders", "courier_name")
