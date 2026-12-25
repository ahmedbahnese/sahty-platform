-- Phase 4 (2026-12-26): manual licence numbers removed for
-- doctor/nurse (documents only); optional reviewer-written verified
-- numbers. Additive/reversible, no value deleted or rewritten.
-- The app applies the same change itself on first API request
-- (ensure_provider_location_columns) because alembic does not run
-- on boot; this file documents the exact SQL for review.
-- Effect: 3 columns become nullable; 5 new nullable columns.
-- Facilities still require a written licence number server-side.
-- Rollback: drop the 5 verified columns; restore NOT NULL only
-- after a reviewed backfill of NULL licence rows (count first).

alter table public.doctors
  alter column license_number drop not null;
alter table public.nurse_profiles
  alter column license_number drop not null;
alter table public.provider_registrations
  alter column license_number drop not null;

alter table public.provider_registrations
  add column if not exists verified_license_number varchar(100),
  add column if not exists verified_syndicate_number varchar(100),
  add column if not exists verified_national_id varchar(30),
  add column if not exists verified_numbers_by integer references public.users(id),
  add column if not exists verified_numbers_at timestamp;
