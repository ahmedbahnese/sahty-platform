-- ═══════════════════════════════════════════════════════════════════
-- تفعيل جدولة تذكيرات الأدوية: pg_cron + pg_net داخل Supabase
-- (لا Vercel cron، لا خدمة مدفوعة — الامتدادان ضمن خطة Supabase
-- المجانية الحالية، لكن توقّف المشروع المجاني يوقف التذكيرات)
--
-- خطوات جلسة واحدة (أحمد مسجّل دخوله في Supabase وVercel):
-- 1) في Vercel ← مشروع صحتي ← Settings ← Environment Variables:
--    أضف MEDICATION_REMINDER_CRON_SECRET بقيمة عشوائية طويلة
--    (32 حرفًا فأكثر) في Production، ثم أعد النشر/انتظر النشر
--    التالي حتى يقرأها الخادم. لا ترسل القيمة في محادثة أبدًا.
-- 2) في Supabase ← SQL Editor: الصق هذا الملف، واستبدل
--    __PUT_THE_SAME_SECRET_HERE__ بنفس القيمة تمامًا (تُحفظ في
--    Supabase Vault مشفّرة، لا في جدول عادي ولا في الكود)،
--    ثم Run مرة واحدة.
-- 3) تحقق بالاستعلامات في آخر الملف: وظيفة cron واحدة باسم
--    saheaty-medication-reminders كل دقيقة، وبعد دقيقة أو دقيقتين
--    صفوف في net._http_response بحالة 200.
-- 4) اختبار حقيقي: دواء بموعد بعد ~35 دقيقة على هاتف مفعّلة
--    عليه الإشعارات، والموقع مغلق: تنبيه قبل 30، ثم عند الموعد،
--    ثم بعد 30 إن لم تُسجَّل الجرعة.
--
-- إيقاف/تراجع: نفّذ قسم «الإيقاف» في آخر الملف (تعليق) — يحذف
-- وظيفة cron وسرّ Vault فقط، ولا يمس بيانات الأدوية.
-- ═══════════════════════════════════════════════════════════════════

create extension if not exists pg_cron;
create extension if not exists pg_net;

-- حفظ السرّ في Vault (مرة واحدة؛ إن وُجد يُحدَّث لقيمة Vercel نفسها)
do $$
declare
  v_id uuid;
begin
  select id into v_id from vault.secrets
   where name = 'sahty_medication_reminder_cron_secret';
  if v_id is null then
    perform vault.create_secret(
      '__PUT_THE_SAME_SECRET_HERE__',
      'sahty_medication_reminder_cron_secret',
      'Saheaty medication reminder dispatcher secret (same value as Vercel MEDICATION_REMINDER_CRON_SECRET)');
  else
    perform vault.update_secret(v_id, '__PUT_THE_SAME_SECRET_HERE__');
  end if;
end $$;

-- إزالة أي وظيفة سابقة بنفس الاسم حتى لا تتكرر الجدولة
select cron.unschedule(jobid)
  from cron.job
 where jobname = 'saheaty-medication-reminders';

-- كل دقيقة: استدعاء مسار الإرسال الخادمي المحمي بالسرّ.
-- المسار نفسه يكمّل جدولة الأيام القادمة ويرسل المستحق فقط،
-- وآمن عند التكرار/التأخر (قيد unique + مطالبة ذرية).
select cron.schedule(
  'saheaty-medication-reminders',
  '* * * * *',
  $job$
  select net.http_post(
    url := 'https://saheaty.vercel.app/api/medications/reminders/dispatch',
    headers := jsonb_build_object(
      'Content-Type', 'application/json',
      'Authorization', 'Bearer ' || (
        select decrypted_secret
          from vault.decrypted_secrets
         where name = 'sahty_medication_reminder_cron_secret'
      )
    ),
    body := '{}'::jsonb,
    timeout_milliseconds := 25000
  );
  $job$
);

-- ── تحقق (قراءة فقط) ──────────────────────────────────────────────
select jobid, jobname, schedule, active
  from cron.job
 where jobname = 'saheaty-medication-reminders';

-- آخر الاستدعاءات ونتائجها (200 = المسار قبل الاستدعاء؛
-- 401 = السرّ مختلف عن Vercel؛ 503 = متغير Vercel غير مضبوط بعد)
select id, status_code, created
  from net._http_response
 order by created desc
 limit 10;

-- حالة صفوف التنبيهات (الجدول ينشئه التطبيق ذاتيًا عند أول طلب)
select status, count(*)
  from public.medication_reminder_events
 group by status
 order by status;

-- ── الإيقاف (عند الحاجة فقط — فك التعليق ونفّذ) ───────────────────
-- select cron.unschedule(jobid) from cron.job
--  where jobname = 'saheaty-medication-reminders';
-- delete from vault.secrets
--  where name = 'sahty_medication_reminder_cron_secret';
