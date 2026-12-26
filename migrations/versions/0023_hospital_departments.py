"""Phase 9 hospital departments. Additive; Supabase twin."""
from alembic import op
import sqlalchemy as sa
revision="0023_hospital_departments"; down_revision="0022_acceptance_core"; branch_labels=None; depends_on=None
def upgrade():
    op.create_table("hospital_provider_departments",
      sa.Column("id",sa.Integer(),primary_key=True),
      sa.Column("hospital_user_id",sa.Integer(),sa.ForeignKey("users.id"),nullable=False),
      sa.Column("provider_registration_id",sa.Integer()),
      sa.Column("department_type",sa.String(20),nullable=False),
      sa.Column("name",sa.String(200),nullable=False,server_default=""),
      sa.Column("accepting_orders",sa.Boolean(),nullable=False,server_default=sa.true()),
      sa.Column("is_active",sa.Boolean(),nullable=False,server_default=sa.true()),
      sa.Column("created_at",sa.DateTime(),nullable=False),
      sa.Column("updated_at",sa.DateTime(),nullable=False),
      sa.UniqueConstraint("hospital_user_id","department_type","name",name="uq_hospital_department_name"))
    op.create_table("department_catalog_items",
      sa.Column("id",sa.Integer(),primary_key=True),
      sa.Column("department_id",sa.Integer(),sa.ForeignKey("hospital_provider_departments.id"),nullable=False),
      sa.Column("catalog_kind",sa.String(20),nullable=False),
      sa.Column("catalog_item_id",sa.Integer(),nullable=False),
      sa.Column("name_snapshot",sa.String(300),server_default=""),
      sa.Column("code_snapshot",sa.String(100),server_default=""),
      sa.Column("price_egp",sa.Float()),sa.Column("duration_minutes",sa.Integer()),
      sa.Column("preparation_note",sa.Text(),server_default=""),
      sa.Column("is_available",sa.Boolean(),nullable=False,server_default=sa.true()),
      sa.Column("created_at",sa.DateTime(),nullable=False),
      sa.Column("updated_at",sa.DateTime(),nullable=False),
      sa.UniqueConstraint("department_id","catalog_item_id",name="uq_department_catalog_item"))
    op.add_column("provider_staff_members",sa.Column("department_id",sa.Integer()))
    op.add_column("hospital_requests",sa.Column("department_id",sa.Integer()))
    op.add_column("hospital_requests",sa.Column("items_snapshot",sa.JSON()))
def downgrade():
    op.drop_column("hospital_requests","items_snapshot"); op.drop_column("hospital_requests","department_id")
    op.drop_column("provider_staff_members","department_id")
    op.drop_table("department_catalog_items"); op.drop_table("hospital_provider_departments")
