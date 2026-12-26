-- Phase 7 (2026-12-26): price_summary + two ceilings (item 2).
-- Additive/reversible; no row deleted or rewritten. The app
-- applies the same schema itself on first API request
-- (ensure_order_flow_tables) because alembic does not run on
-- boot; this file documents the exact SQL for review.
-- Effect: 9 nullable FLOAT columns. Old orders keep NULL =
-- no agreed ceiling (shown explicitly, never invented).
-- Rollback: drop the nine columns.

alter table public.lab_requests
  add column if not exists provider_ceiling_egp float,
  add column if not exists patient_ceiling_egp float,
  add column if not exists max_total_egp float;
alter table public.radiology_requests
  add column if not exists provider_ceiling_egp float,
  add column if not exists patient_ceiling_egp float,
  add column if not exists max_total_egp float;
alter table public.pharmacy_orders
  add column if not exists provider_ceiling_egp float,
  add column if not exists patient_ceiling_egp float,
  add column if not exists max_total_egp float;
