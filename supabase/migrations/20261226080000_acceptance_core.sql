-- Phase 8 (2026-12-26): acceptance core (item 10).
-- Additive/reversible; app self-applies same schema on first use.
-- provider_services.acceptance_mode backfilled by role only;
-- order_receipt_log new (RLS, no anon/authenticated grants);
-- appointments alternative proposal columns. No row deleted.
alter table public.provider_services
  add column if not exists acceptance_mode varchar(20);
update public.provider_services set acceptance_mode = case
  when role='doctor' then 'appointment'
  when role='nurse' then 'offer' else 'instant' end
where acceptance_mode is null or acceptance_mode='';
alter table public.appointments
  add column if not exists alternative_date timestamp,
  add column if not exists alternative_note text,
  add column if not exists alternative_status varchar(20);
create table if not exists public.order_receipt_log (
  id serial primary key,
  kind varchar(40) not null,
  order_id integer not null,
  provider_user_id integer not null references public.users(id),
  received_at timestamp not null default now(),
  first_opened_at timestamp,
  acted_at timestamp,
  last_action varchar(60) default '',
  constraint uq_order_receipt_provider
    unique (kind, order_id, provider_user_id)
);
alter table public.order_receipt_log enable row level security;
revoke all on table public.order_receipt_log from anon;
revoke all on table public.order_receipt_log from authenticated;
-- Rollback: drop table order_receipt_log; drop the 4 added columns.
