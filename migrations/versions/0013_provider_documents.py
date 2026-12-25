"""Provider approval documents + published backfill (items 1+4).

- جدول provider_documents: مراجع مستندات الاعتماد الإلزامية
  (license/id_front/id_back) — نوع/مسار خاص B2/حالة/تواريخ،
  مرتبط بتسجيل الجهة و/أو طلب الدور. الملفات نفسها في B2 الخاص
  تحت provider-documents/{provider_id}/{doc_type}/... بلا رابط عام.
  (تعذّر إنشاء Supabase bucket خاص بلا جلسة؛ B2 الخاص قائم ومفعّل.)
- backfill: published يتزامن مع الاعتماد للقدماء (ممرضون وجهات)،
  عدا سجلات دور مدير المنصة غير المنشورة صراحة. published يبقى
  حقلًا متزامنًا ولا يعود شرط ظهور مستقلًا للممرض.

إضافي فقط: لا حذف/دمج/تغيير جدول قائم. التطبيق ينشئ الجدول
ذاتيًا (checkfirst) أيضًا، ولا تُحدَّث alembic_version حيًا
(تبقى 0006) — تحقق من الجدول مباشرة بدل رقم الإصدار.

Rollback: downgrade يحذف provider_documents فقط؛ قيم published
المُزامَنة تبقى (غير ضارة: القارئات القديمة تراها صحيحة، والجديدة
لا تعتمد عليها شرطًا). ملفات B2 لا تُحذف بالتراجع — تبقى خاصة
بلا مراجع ولا روابط؛ حذفها قرار يدوي منفصل بعد التأكد.
قبل أي تراجع: نسخة احتياطية، وعدّ صفوف provider_documents،
وإيقاف تسجيل مقدّمين جدد حتى يعود الكود السابق.

Revision ID: 0013_provider_documents
Revises: 0010_site_settings
"""
from alembic import op
import sqlalchemy as sa

revision = "0013_provider_documents"
down_revision = "0010_site_settings"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "provider_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provider_user_id", sa.Integer(),
                  sa.ForeignKey("users.id"), nullable=False),
        sa.Column("provider_type", sa.String(40), nullable=False),
        sa.Column("provider_registration_id", sa.Integer(),
                  sa.ForeignKey("provider_registrations.id")),
        sa.Column("role_request_id", sa.Integer(),
                  sa.ForeignKey("professional_role_requests.id")),
        sa.Column("doc_type", sa.String(30), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column("content_type", sa.String(80), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64)),
        sa.Column("original_filename", sa.String(255)),
        sa.Column("status", sa.String(30), nullable=False,
                  server_default="pending"),
        sa.Column("review_note", sa.Text()),
        sa.Column("reviewed_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("reviewed_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "provider_user_id", "provider_type", "doc_type",
            name="uq_provider_document_user_type_doc"),
    )
    op.create_index("ix_provider_documents_provider_user_id",
                    "provider_documents", ["provider_user_id"])
    op.create_index("ix_provider_documents_provider_registration_id",
                    "provider_documents", ["provider_registration_id"])
    op.create_index("ix_provider_documents_role_request_id",
                    "provider_documents", ["role_request_id"])
    op.create_index("ix_provider_documents_status",
                    "provider_documents", ["status"])
    # backfill published = الاعتماد (Postgres jsonb) — عدا دور المدير.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.execute(sa.text(
            "UPDATE provider_registrations SET details = "
            "COALESCE(details, '{}'::json)::jsonb || "
            "jsonb_build_object('published', status = 'approved') "
            "WHERE COALESCE(details->>'admin_role_account', '') <> 'true'"))
        bind.execute(sa.text(
            "UPDATE nurse_profiles n SET credentials = "
            "COALESCE(n.credentials, '{}'::json)::jsonb || "
            "jsonb_build_object('published', n.is_active AND NOT EXISTS ("
            "  SELECT 1 FROM provider_registrations r "
            "  WHERE r.user_id = n.user_id AND r.provider_type = 'nurse' "
            "  AND r.status <> 'approved')) "
            "WHERE COALESCE(n.credentials->>'admin_role_account', '') "
            "<> 'true'"))


def downgrade():
    op.drop_index("ix_provider_documents_status",
                  table_name="provider_documents")
    op.drop_index("ix_provider_documents_role_request_id",
                  table_name="provider_documents")
    op.drop_index("ix_provider_documents_provider_registration_id",
                  table_name="provider_documents")
    op.drop_index("ix_provider_documents_provider_user_id",
                  table_name="provider_documents")
    op.drop_table("provider_documents")
    # published المُزامَن يبقى عمدًا (انظر Rollback أعلى الملف).
