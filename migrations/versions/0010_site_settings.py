"""Add site-control columns to system_settings (push 18, part B).

Revision ID: 0010_site_settings
Revises: 0012_pharmacy_delivery

Re-chained 2026-11-30: 0011 (radiology centre response) and 0012 (pharmacy
delivery) landed on main first, both revising 0009, so 0010 now follows
0012 to keep the chain linear: 0009 -> 0011 -> 0012 -> 0010.

Adds the theme / hero / announcement / SEO / footer / social columns that
the admin site-control panel (and the public settings read) need. Server
defaults equal the shared settings contract, so pre-existing rows are
back-filled with the live site's current strings instead of NULLs.
"""
from alembic import op
import sqlalchemy as sa

revision = "0010_site_settings"
down_revision = "0012_pharmacy_delivery"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "system_settings",
        sa.Column("theme_primary", sa.String(50), nullable=False,
                  server_default="oklch(0.55 0.18 245)"),
    )
    op.add_column(
        "system_settings",
        sa.Column("theme_primary_dark", sa.String(50), nullable=False,
                  server_default="oklch(0.922 0 0)"),
    )
    op.add_column(
        "system_settings",
        sa.Column("default_theme", sa.String(10), nullable=False,
                  server_default="light"),
    )
    op.add_column(
        "system_settings",
        sa.Column("hero_badge", sa.String(200), nullable=False,
                  server_default="منصة الرعاية الصحية الشاملة رقم #1"),
    )
    op.add_column(
        "system_settings",
        sa.Column("hero_title_line1", sa.String(100), nullable=False,
                  server_default="صحتك"),
    )
    op.add_column(
        "system_settings",
        sa.Column("hero_title_line2", sa.String(100), nullable=False,
                  server_default="في أمان"),
    )
    op.add_column(
        "system_settings",
        sa.Column("hero_subtitle", sa.Text(), nullable=False,
                  server_default="منصة طبية شاملة تجمع بين أفضل الأطباء والخدمات الصحية المتطورة — احجز مواعيدك واحصل على استشاراتك فورياً"),
    )
    op.add_column(
        "system_settings",
        sa.Column("announcement_enabled", sa.Boolean(), nullable=False,
                  server_default=sa.false()),
    )
    op.add_column(
        "system_settings",
        sa.Column("announcement_text", sa.Text(), nullable=False,
                  server_default=""),
    )
    op.add_column(
        "system_settings",
        sa.Column("seo_title", sa.String(100), nullable=False,
                  server_default="صحتي"),
    )
    op.add_column(
        "system_settings",
        sa.Column("seo_description", sa.Text(), nullable=False,
                  server_default="صحتي - منصة طبية شاملة للرعاية الصحية"),
    )
    op.add_column(
        "system_settings",
        sa.Column("footer_about", sa.Text(), nullable=False,
                  server_default="منصة طبية شاملة تهدف إلى تقديم أفضل الخدمات الصحية والطبية للمرضى والأطباء في جميع أنحاء مصر والوطن العربي."),
    )
    op.add_column(
        "system_settings",
        sa.Column("footer_address", sa.String(200), nullable=False,
                  server_default="الإسكندرية، مصر"),
    )
    op.add_column(
        "system_settings",
        sa.Column("footer_copyright", sa.String(200), nullable=False,
                  server_default="© 2026 صحتي. جميع الحقوق محفوظة."),
    )
    op.add_column(
        "system_settings",
        sa.Column("footer_developer", sa.String(200), nullable=False,
                  server_default="تم التطوير بواسطة: أحمد حامد أحمد بهنسي | تواصل مع المطور"),
    )
    op.add_column(
        "system_settings",
        sa.Column("social_facebook", sa.String(500), nullable=False,
                  server_default="https://www.facebook.com/share/1Ei7ZKXFi6/?mibextid=wwXIfr"),
    )


def downgrade():
    op.drop_column("system_settings", "social_facebook")
    op.drop_column("system_settings", "footer_developer")
    op.drop_column("system_settings", "footer_copyright")
    op.drop_column("system_settings", "footer_address")
    op.drop_column("system_settings", "footer_about")
    op.drop_column("system_settings", "seo_description")
    op.drop_column("system_settings", "seo_title")
    op.drop_column("system_settings", "announcement_text")
    op.drop_column("system_settings", "announcement_enabled")
    op.drop_column("system_settings", "hero_subtitle")
    op.drop_column("system_settings", "hero_title_line2")
    op.drop_column("system_settings", "hero_title_line1")
    op.drop_column("system_settings", "hero_badge")
    op.drop_column("system_settings", "default_theme")
    op.drop_column("system_settings", "theme_primary_dark")
    op.drop_column("system_settings", "theme_primary")
