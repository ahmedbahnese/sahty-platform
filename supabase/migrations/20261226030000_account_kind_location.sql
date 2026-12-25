-- Phase 5 (2026-12-26): explicit directory-account flag + one
-- account location. Additive/reversible; no row/password deleted.
-- The app applies the same change itself on first API request
-- (ensure_account_kind) because alembic does not run on boot;
-- this file documents the exact SQL for review.
-- Effect: 1 new column with default 'real'; matching directory
-- rows marked 'directory'; their sessions revoked. Location uses
-- the existing user_saved_locations table (no schema change).
-- Rollback: drop column account_kind (code still blocks by the
-- DIR-*/@sahty.directory fingerprint).

alter table public.users
  add column if not exists account_kind varchar(20)
  not null default 'real';

update public.users set account_kind = 'directory'
where account_kind <> 'directory'
  and (lower(email) like '%@sahty.directory'
       or id in (select user_id from public.doctors
                 where license_number like 'DIR-%'
                   and lower(email) like '%@sahty.directory'));

update public.user_sessions set revoked_at = current_timestamp
where revoked_at is null
  and user_id in (select id from public.users
                  where account_kind = 'directory');
