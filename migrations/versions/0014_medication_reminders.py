"""Medication reminders: 3 alerts per dose (before/at/after 30m).

- medication_reminder_settings: per-user timezone + follow-up
  preference (send the +30 alert even after confirming taken).
- medication_reminder_events: one row per alert with a unique
  medication + dose UTC + alert type constraint so repeated or
  late pg_cron calls can never duplicate a notification.
  FKs are CASCADE so account/medication deletion is never blocked.

Additive only: no existing table/column is changed or removed
(medication_schedules.days_of_week already exists and is reused
for specific weekdays). The app also creates both tables itself
(checkfirst) because alembic does not run on boot in production;
live alembic_version stays 0006 — verify the tables directly.

Rollback: downgrade drops only the two new tables (scheduled
alerts and reminder settings are lost; medications, schedules,
logs and push subscriptions are untouched). Take a backup and
count rows first; unschedule the pg_cron job before downgrading
so the dispatcher endpoint is not called against old code.

Revision ID: 0014_medication_reminders
Revises: 0013_provider_documents
"""
from alembic import op
import sqlalchemy as sa

revision = "0014_medication_reminders"
down_revision = "0013_provider_documents"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "medication_reminder_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(),
                  sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False, unique=True),
        sa.Column("timezone", sa.String(64), nullable=False,
                  server_default="Africa/Cairo"),
        sa.Column("followup_after_taken", sa.Boolean(), nullable=False,
                  server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "medication_reminder_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("medication_id", sa.Integer(),
                  sa.ForeignKey("medications.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("patient_id", sa.Integer(),
                  sa.ForeignKey("patients.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("user_id", sa.Integer(),
                  sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("dose_at_utc", sa.DateTime(), nullable=False),
        sa.Column("notify_at_utc", sa.DateTime(), nullable=False),
        sa.Column("alert_type", sa.String(20), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False,
                  server_default="pending"),
        sa.Column("dedupe_key", sa.String(120), nullable=False,
                  unique=True),
        sa.Column("attempts", sa.Integer(), nullable=False,
                  server_default="0"),
        sa.Column("last_error", sa.String(200)),
        sa.Column("sent_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "medication_id", "dose_at_utc", "alert_type",
            name="uq_med_reminder_dose_alert"),
    )
    op.create_index("ix_med_reminder_due", "medication_reminder_events",
                    ["status", "notify_at_utc"])
    op.create_index("ix_med_reminder_med_status",
                    "medication_reminder_events",
                    ["medication_id", "status"])


def downgrade():
    op.drop_index("ix_med_reminder_med_status",
                  table_name="medication_reminder_events")
    op.drop_index("ix_med_reminder_due",
                  table_name="medication_reminder_events")
    op.drop_table("medication_reminder_events")
    op.drop_table("medication_reminder_settings")
