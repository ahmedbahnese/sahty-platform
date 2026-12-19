-- كلمة سر مؤقتة عيّنها المدير العام: إجبار تغييرها عند أول دخول.
-- التطبيق ينشئ العمود ذاتيًا عند أول طلب API أيضًا (لا alembic عند الإقلاع).
ALTER TABLE public.users
  ADD COLUMN IF NOT EXISTS must_change_password BOOLEAN NOT NULL DEFAULT FALSE;
