"""مرحلة 2: الرئيسية تُفهم في 5 ثوانٍ — قيمة واضحة وخدمات مميزة وبلا ادعاءات."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def _read(*parts):
    return (ROOT.joinpath(*parts)).read_text(encoding='utf-8')

def test_hero_value_copy_is_default_everywhere():
    for rel in [('src','contexts','SettingsContext.jsx'),
                ('src','routes','settings.py'), ('src','models','admin.py')]:
        text = _read(*rel)
        assert 'صحتك كلها' in text and 'في مكان واحد' in text
        assert 'ابحث عن طبيب أو خدمة طبية، تابع ملفك وأدويتك' in text
    cms = _read('src','routes','cms.py')
    assert "'hero_primary_label': 'ابحث عن طبيب'" in cms
    assert "'hero_secondary_link': '/ai-assistant'" in cms

def test_home_highlights_and_quick_services_have_real_destinations():
    home = _read('src','pages','HomePage.jsx')
    hero = _read('src','components','HomeHero.jsx')
    for link in ("'/ai-assistant'", "'/mental-health'", "'/medications'",
                 "'/medical-record'", "'/doctors'", "'/directory'",
                 "'/lab-requests'", "'/radiology'", "'/medication-orders'",
                 "'/services'"):
        assert link in home or link in hero, link
    for title in ('المساعد الذكي', 'الصحة النفسية', 'تذكير ومتابعة'):
        assert title in home
    # المقدمة بلا كارت طبيب: الاستخدامات واضحة في أول 5 ثوانٍ
    assert 'احجز طبيب، اطلب تحليل وأشعة ودواء' in hero
    assert 'ابدأ الآن' in hero

def test_home_has_no_invented_stats_or_claims():
    home = _read('src','pages','HomePage.jsx')
    assert 'fallbackStats' not in home
    assert '24/7' not in home
    assert 'أفضل الأطباء بسهولة' not in home
    # التقييم والحجز من بيانات الطبيب الفعلية فقط
    assert 'doctor.bookable' in home
    assert "t('لا تقييمات بعد')" in home

def test_legacy_cms_defaults_upgrade_but_custom_copy_survives():
    home = _read('src','pages','HomePage.jsx')
    hero = _read('src','components','HomeHero.jsx')
    # الهيرو الجديد حل محل هيرو CMS القديم عمدًا (أجزاء 2026-12-25)
    assert 'HomeHero' in home
    assert "isAuthenticated ? '/dashboard' : '/doctors'" in hero
    # وجهة لوحة التحكم للمستخدم المسجل لا تذهب لتسجيل الدخول
    assert "isAuthenticated ? '/dashboard' : '/login'" in home
