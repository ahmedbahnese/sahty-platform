-- Telegram Phase 2 (2026-12-26): database + linking only.
-- Approved production step (not auto-applied by app). Additive/reversible,
-- no existing table
-- or data changed. The restricted role is created without a password; the
-- operator sets its password outside the repo and puts the resulting
-- TELEGRAM_DATABASE_URL only in Vercel. No bot token/secret in this file.

begin;

create schema if not exists sahty_private;
revoke all on schema sahty_private from public;
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'revoke all on schema sahty_private from anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'revoke all on schema sahty_private from authenticated';
  end if;
end $$;

create table if not exists public.telegram_links (
  id bigint generated always as identity primary key,
  user_id integer not null references public.users(id),
  chat_id bigint,
  telegram_user_id bigint,
  telegram_username varchar(64),
  link_token_hash bytea not null unique,
  token_expires_at timestamptz not null,
  token_consumed_at timestamptz,
  token_invalidated_at timestamptz,
  linked_at timestamptz,
  revoked_at timestamptz,
  revoke_reason varchar(40),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  check (linked_at is null or (
    chat_id is not null and telegram_user_id is not null
    and token_consumed_at is not null)),
  check (revoked_at is null or linked_at is not null),
  check (token_consumed_at is null or token_invalidated_at is null)
);
create unique index if not exists telegram_links_one_active_user
  on public.telegram_links(user_id)
  where linked_at is not null and revoked_at is null;
create unique index if not exists telegram_links_one_active_chat
  on public.telegram_links(chat_id)
  where linked_at is not null and revoked_at is null;
create unique index if not exists telegram_links_one_active_telegram_user
  on public.telegram_links(telegram_user_id)
  where linked_at is not null and revoked_at is null;
create index if not exists telegram_links_user_created_idx
  on public.telegram_links(user_id, created_at desc);

create table if not exists public.messaging_notification_preferences (
  user_id integer not null references public.users(id),
  channel varchar(24) not null,
  category varchar(32) not null,
  enabled boolean not null default false,
  updated_at timestamptz not null default now(),
  primary key (user_id, channel, category),
  check (channel in ('telegram')),
  check (category in ('order_status','appointments','lab_results'))
);

create table if not exists public.telegram_messages (
  id bigint generated always as identity primary key,
  user_id integer references public.users(id),
  link_id bigint references public.telegram_links(id),
  chat_id_hash bytea,
  direction varchar(12) not null,
  service_type varchar(40) not null,
  status varchar(24) not null,
  telegram_update_id bigint unique,
  provider_message_id bigint,
  created_at timestamptz not null default now(),
  check (direction in ('inbound','outbound')),
  check (status in ('received','completed','refused','failed','sent'))
);
create index if not exists telegram_messages_user_created_idx
  on public.telegram_messages(user_id, created_at desc);

create table if not exists public.messaging_pending_actions (
  id bigint generated always as identity primary key,
  user_id integer not null references public.users(id),
  channel varchar(24) not null,
  link_id bigint not null references public.telegram_links(id),
  action_type varchar(40) not null,
  entity_type varchar(40),
  entity_id bigint,
  payload_json jsonb not null default '{}'::jsonb,
  confirmation_token_hash bytea not null unique,
  idempotency_key varchar(160) not null unique,
  expires_at timestamptz not null,
  consumed_at timestamptz,
  cancelled_at timestamptz,
  created_at timestamptz not null default now(),
  check (channel in ('telegram')),
  check (consumed_at is null or cancelled_at is null)
);
create index if not exists messaging_pending_actions_user_expiry_idx
  on public.messaging_pending_actions(user_id, expires_at)
  where consumed_at is null and cancelled_at is null;

alter table public.telegram_links enable row level security;
alter table public.messaging_notification_preferences enable row level security;
alter table public.telegram_messages enable row level security;
alter table public.messaging_pending_actions enable row level security;

do $$
declare t text;
begin
  foreach t in array array[
    'telegram_links','messaging_notification_preferences',
    'telegram_messages','messaging_pending_actions'] loop
    execute format('revoke all on table public.%I from public', t);
    if exists (select 1 from pg_roles where rolname = 'anon') then
      execute format('revoke all on table public.%I from anon', t);
    end if;
    if exists (select 1 from pg_roles where rolname = 'authenticated') then
      execute format('revoke all on table public.%I from authenticated', t);
    end if;
  end loop;
end $$;

do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'sahty_telegram_app') then
    create role sahty_telegram_app login
      nosuperuser nocreatedb nocreaterole nobypassrls;
  end if;
end $$;
revoke all on all tables in schema public from sahty_telegram_app;
revoke all on all sequences in schema public from sahty_telegram_app;
grant usage on schema sahty_private to sahty_telegram_app;

create or replace function sahty_private.telegram_get_settings(p_user_id integer)
returns jsonb language sql security definer
set search_path = pg_catalog, public, sahty_private as $$
  select jsonb_build_object(
    'link', (select jsonb_build_object(
        'telegram_username', telegram_username, 'linked_at', linked_at)
      from public.telegram_links
      where user_id = p_user_id and linked_at is not null
        and revoked_at is null),
    'preferences', coalesce((select jsonb_object_agg(category, enabled)
      from public.messaging_notification_preferences
      where user_id = p_user_id and channel = 'telegram'), '{}'::jsonb))
$$;

create or replace function sahty_private.telegram_create_link_token(
  p_user_id integer, p_token_hash bytea, p_expires_at timestamptz)
returns jsonb language plpgsql security definer
set search_path = pg_catalog, public, sahty_private as $$
begin
  if not exists (select 1 from public.users
                 where id = p_user_id and is_active) then
    raise exception 'TELEGRAM_ACCOUNT_INACTIVE';
  end if;
  if exists (select 1 from public.telegram_links
             where user_id = p_user_id and linked_at is not null
               and revoked_at is null) then
    raise exception 'TELEGRAM_ALREADY_LINKED';
  end if;
  update public.telegram_links
     set token_invalidated_at = now(), updated_at = now()
   where user_id = p_user_id and linked_at is null
     and token_consumed_at is null and token_invalidated_at is null;
  insert into public.telegram_links(user_id, link_token_hash, token_expires_at)
  values (p_user_id, p_token_hash, p_expires_at);
  return jsonb_build_object('created', true);
end $$;

create or replace function sahty_private.telegram_consume_link_token(
  p_token_hash bytea, p_chat_id bigint, p_telegram_user_id bigint,
  p_username text)
returns jsonb language plpgsql security definer
set search_path = pg_catalog, public, sahty_private as $$
declare v_link public.telegram_links%rowtype;
begin
  select * into v_link from public.telegram_links
   where link_token_hash = p_token_hash for update;
  if not found or v_link.token_consumed_at is not null
     or v_link.token_invalidated_at is not null
     or v_link.token_expires_at <= now() or v_link.linked_at is not null then
    raise exception 'TELEGRAM_TOKEN_INVALID';
  end if;
  if not exists (select 1 from public.users
                 where id = v_link.user_id and is_active) then
    raise exception 'TELEGRAM_ACCOUNT_INACTIVE';
  end if;
  if exists (select 1 from public.telegram_links
             where linked_at is not null and revoked_at is null
               and (chat_id = p_chat_id
                    or telegram_user_id = p_telegram_user_id)) then
    raise exception 'TELEGRAM_CHAT_TAKEN';
  end if;
  update public.telegram_links
     set chat_id = p_chat_id, telegram_user_id = p_telegram_user_id,
         telegram_username = nullif(left(coalesce(p_username, ''), 64), ''),
         token_consumed_at = now(), linked_at = now(), updated_at = now()
   where id = v_link.id;
  update public.messaging_notification_preferences
     set enabled = false, updated_at = now()
   where user_id = v_link.user_id and channel = 'telegram';
  return jsonb_build_object('user_id', v_link.user_id, 'link_id', v_link.id);
exception when unique_violation then
  raise exception 'TELEGRAM_CHAT_TAKEN';
end $$;

create or replace function sahty_private.telegram_unlink(p_user_id integer)
returns jsonb language plpgsql security definer
set search_path = pg_catalog, public, sahty_private as $$
begin
  update public.telegram_links
     set revoked_at = now(), revoke_reason = 'user_unlink', updated_at = now()
   where user_id = p_user_id and linked_at is not null and revoked_at is null;
  update public.telegram_links
     set token_invalidated_at = now(), updated_at = now()
   where user_id = p_user_id and linked_at is null
     and token_consumed_at is null and token_invalidated_at is null;
  update public.messaging_pending_actions
     set cancelled_at = now()
   where user_id = p_user_id and consumed_at is null
     and cancelled_at is null;
  update public.messaging_notification_preferences
     set enabled = false, updated_at = now()
   where user_id = p_user_id and channel = 'telegram';
  return jsonb_build_object('unlinked', true);
end $$;

create or replace function sahty_private.telegram_resolve_actor(
  p_chat_id bigint, p_telegram_user_id bigint)
returns jsonb language sql security definer
set search_path = pg_catalog, public, sahty_private as $$
  select jsonb_build_object(
    'user_id', l.user_id, 'link_id', l.id,
    'telegram_username', l.telegram_username, 'linked_at', l.linked_at)
  from public.telegram_links l
  join public.users u on u.id = l.user_id and u.is_active
  where l.chat_id = p_chat_id
    and l.telegram_user_id = p_telegram_user_id
    and l.linked_at is not null and l.revoked_at is null
$$;

create or replace function sahty_private.telegram_set_preference(
  p_user_id integer, p_category text, p_enabled boolean)
returns jsonb language plpgsql security definer
set search_path = pg_catalog, public, sahty_private as $$
begin
  if p_enabled and not exists (
      select 1 from public.telegram_links
      where user_id = p_user_id and linked_at is not null
        and revoked_at is null) then
    raise exception 'TELEGRAM_NOT_LINKED';
  end if;
  insert into public.messaging_notification_preferences(
    user_id, channel, category, enabled)
  values (p_user_id, 'telegram', p_category, p_enabled)
  on conflict (user_id, channel, category)
  do update set enabled = excluded.enabled, updated_at = now();
  return jsonb_build_object('saved', true);
end $$;

create or replace function sahty_private.telegram_record_message(
  p_user_id integer, p_link_id bigint, p_chat_id_hash bytea,
  p_direction text, p_service_type text, p_status text,
  p_update_id bigint, p_provider_message_id bigint)
returns jsonb language plpgsql security definer
set search_path = pg_catalog, public, sahty_private as $$
declare v_id bigint;
begin
  insert into public.telegram_messages(
    user_id, link_id, chat_id_hash, direction, service_type, status,
    telegram_update_id, provider_message_id)
  values (p_user_id, p_link_id, p_chat_id_hash, p_direction,
          left(p_service_type, 40), p_status, p_update_id,
          p_provider_message_id)
  on conflict (telegram_update_id) do nothing
  returning id into v_id;
  return jsonb_build_object('recorded', v_id is not null);
end $$;

create or replace function sahty_private.telegram_clear_message_log(
  p_user_id integer)
returns jsonb language plpgsql security definer
set search_path = pg_catalog, public, sahty_private as $$
declare v_count integer;
begin
  update public.telegram_messages
     set user_id = null, link_id = null, chat_id_hash = null,
         service_type = 'cleared'
   where user_id = p_user_id;
  get diagnostics v_count = row_count;
  return jsonb_build_object('cleared', v_count);
end $$;

do $$
declare f text;
begin
  foreach f in array array[
    'telegram_get_settings(integer)',
    'telegram_create_link_token(integer,bytea,timestamptz)',
    'telegram_consume_link_token(bytea,bigint,bigint,text)',
    'telegram_unlink(integer)',
    'telegram_resolve_actor(bigint,bigint)',
    'telegram_set_preference(integer,text,boolean)',
    'telegram_record_message(integer,bigint,bytea,text,text,text,bigint,bigint)',
    'telegram_clear_message_log(integer)'] loop
    execute format('revoke all on function sahty_private.%s from public', f);
    if exists (select 1 from pg_roles where rolname = 'anon') then
      execute format('revoke all on function sahty_private.%s from anon', f);
    end if;
    if exists (select 1 from pg_roles where rolname = 'authenticated') then
      execute format(
        'revoke all on function sahty_private.%s from authenticated', f);
    end if;
    execute format(
      'grant execute on function sahty_private.%s to sahty_telegram_app', f);
  end loop;
end $$;

commit;
