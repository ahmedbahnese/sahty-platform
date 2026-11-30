-- Seed 14: default site-control row for the admin settings panel (push 18).
-- Inserts ONE singleton row into public.system_settings with the shared
-- settings-contract defaults (the live site's current strings), and does
-- nothing if a row already exists (safe to re-run).
--
-- RUN AFTER migration 0010_site_settings (migrations/versions/0010_site_settings.py):
-- the theme / hero / announcement / SEO / footer / social columns below do
-- not exist until that migration is applied. If the app is already deployed
-- without the migration, the settings API self-heals instead (creates the
-- table + missing columns + the same default row on first read), so this
-- seed is only needed to make the row visible in Supabase / Table Editor.
-- Values are exactly the shared settings contract; nothing invented here.
-- updated_by is NULL (no admin has edited settings yet).

INSERT INTO public.system_settings (
    site_name,
    site_description,
    contact_email,
    contact_phone,
    support_email,
    support_phone,
    theme_primary,
    theme_primary_dark,
    default_theme,
    hero_badge,
    hero_title_line1,
    hero_title_line2,
    hero_subtitle,
    announcement_enabled,
    announcement_text,
    seo_title,
    seo_description,
    footer_about,
    footer_address,
    footer_copyright,
    footer_developer,
    social_facebook,
    maintenance_mode,
    maintenance_message,
    updated_by
)
SELECT
    'صحتي',
    'منصة طبية شاملة للرعاية الصحية',
    'Ahmedbahnese@yahoo.com',
    '01063299450',
    NULL,
    NULL,
    'oklch(0.55 0.18 245)',
    'oklch(0.922 0 0)',
    'light',
    'منصة الرعاية الصحية الشاملة رقم #1',
    'صحتك',
    'في أمان',
    'منصة طبية شاملة تجمع بين أفضل الأطباء والخدمات الصحية المتطورة — احجز مواعيدك واحصل على استشاراتك فورياً',
    FALSE,
    '',
    'صحتي',
    'صحتي - منصة طبية شاملة للرعاية الصحية',
    'منصة طبية شاملة تهدف إلى تقديم أفضل الخدمات الصحية والطبية للمرضى والأطباء في جميع أنحاء مصر والوطن العربي.',
    'الإسكندرية، مصر',
    '© 2026 صحتي. جميع الحقوق محفوظة.',
    'تم التطوير بواسطة: أحمد حامد أحمد بهنسي | تواصل مع المطور',
    'https://www.facebook.com/share/1Ei7ZKXFi6/?mibextid=wwXIfr',
    FALSE,
    'الموقع تحت الصيانة حالياً. نعود إليكم قريباً.',
    NULL
WHERE NOT EXISTS (SELECT 1 FROM public.system_settings);

-- Verify (expect exactly 1 row):
SELECT id, site_name, theme_primary, default_theme, announcement_enabled, maintenance_mode, updated_by
FROM public.system_settings;
