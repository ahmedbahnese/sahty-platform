-- Phase 3 (2026-12-26): موافقة شروط خادمية صريحة.
--
-- إضافي وآمن للتكرار، بلا حذف أو تعديل أي جدول/بيانات قائمة:
--   terms_versions(version, published_at, body_hash)
--   user_terms_acceptances(user_id, version, accepted_at, ip_address,
--                          user_agent, source) فريد لكل (مستخدم، نسخة)
-- التطبيق ينشئ الجدولين ذاتيًا (checkfirst) ويزرع النسخة الحالية
-- ويفعّل RLS عند أول طلب API؛ هذا الملف توثيق لنفس المخطط ولا يحتاج
-- تنفيذًا يدويًا في الإنتاج. لا سياسات ولا منح anon/authenticated:
-- الوصول عبر التطبيق الخادمي فقط. IP/User-Agent لإثبات الموافقة فقط
-- ومذكوران في سياسة الخصوصية. حسابات الإدارة والدليل تُسجل داخليًا
-- بمصدر admin_directory_internal ولا تُقفل؛ القدامى يوافقون عند أول
-- دخول بعد التحديث دون إغلاق فوري، ولا موافقة مفترضة بأثر رجعي.

create table if not exists public.terms_versions (
    version varchar(40) primary key,
    published_at timestamp without time zone not null,
    body_hash varchar(64) not null,
    created_at timestamp without time zone not null
);

create table if not exists public.user_terms_acceptances (
    id serial primary key,
    user_id integer not null references public.users(id) on delete cascade,
    version varchar(40) not null references public.terms_versions(version),
    accepted_at timestamp without time zone not null,
    ip_address varchar(45),
    user_agent text,
    source varchar(40) not null check (source in (
        'register', 'google', 'legacy_prompt', 'provider',
        'admin_directory_internal')),
    constraint uq_user_terms_acceptance_user_version
        unique (user_id, version)
);

create index if not exists ix_user_terms_acceptances_user_id
    on public.user_terms_acceptances (user_id);
create index if not exists ix_user_terms_acceptances_version
    on public.user_terms_acceptances (version);

insert into public.terms_versions (version, published_at, body_hash, created_at)
values (
    '2026-12-26',
    timestamp '2026-12-26 00:00:00',
    '461058db52834caff4360db1f37c4bb921805baa85926051e7fc8b40997b7370',
    now() at time zone 'utc'
)
on conflict (version) do nothing;

-- تسجيل داخلي لحسابات الإدارة والدليل القائمة (لا قفل لها).
insert into public.user_terms_acceptances
    (user_id, version, accepted_at, ip_address, user_agent, source)
select id, '2026-12-26', now() at time zone 'utc', null, null,
       'admin_directory_internal'
from public.users
where user_type in ('admin', 'super_admin')
   or lower(email) like '%@sahty.directory'
on conflict (user_id, version) do nothing;

alter table public.terms_versions enable row level security;
alter table public.user_terms_acceptances enable row level security;
revoke all on table public.terms_versions from anon;
revoke all on table public.terms_versions from authenticated;
revoke all on table public.user_terms_acceptances from anon;
revoke all on table public.user_terms_acceptances from authenticated;
-- لا سياسات: الوصول عبر التطبيق الخادمي فقط (لا anon/authenticated).
