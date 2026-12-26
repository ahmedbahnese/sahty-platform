-- Phase 9 (2026-12-26): hospital departments (item 14). Additive/reversible.
-- New department + department catalog tables (RLS, no anon/authenticated);
-- staff/request department_id + frozen items snapshot. Old hospital
-- requests keep department_id null = unclassified, never auto-routed.
create table if not exists public.hospital_provider_departments (
 id serial primary key,
 hospital_user_id integer not null references public.users(id),
 provider_registration_id integer,
 department_type varchar(20) not null,
 name varchar(200) not null default '',
 accepting_orders boolean not null default true,
 is_active boolean not null default true,
 created_at timestamp not null default now(),
 updated_at timestamp not null default now(),
 constraint uq_hospital_department_name unique (hospital_user_id, department_type, name));
create table if not exists public.department_catalog_items (
 id serial primary key,
 department_id integer not null references public.hospital_provider_departments(id),
 catalog_kind varchar(20) not null, catalog_item_id integer not null,
 name_snapshot varchar(300) default '', code_snapshot varchar(100) default '',
 price_egp double precision, duration_minutes integer,
 preparation_note text default '', is_available boolean not null default true,
 created_at timestamp not null default now(), updated_at timestamp not null default now(),
 constraint uq_department_catalog_item unique (department_id, catalog_item_id));
alter table public.provider_staff_members add column if not exists department_id integer;
alter table public.hospital_requests add column if not exists department_id integer;
alter table public.hospital_requests add column if not exists items_snapshot json;
alter table public.hospital_provider_departments enable row level security;
revoke all on table public.hospital_provider_departments from anon;
revoke all on table public.hospital_provider_departments from authenticated;
alter table public.department_catalog_items enable row level security;
revoke all on table public.department_catalog_items from anon;
revoke all on table public.department_catalog_items from authenticated;
-- Rollback: drop 2 tables + 3 added columns.
