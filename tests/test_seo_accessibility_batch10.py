"""دفعة 10: SEO/robots وOG ووصولية وترجمة Hero — فحوص نصية ثابتة."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding='utf-8') as handle:
        return handle.read()


def test_robots_disallows_orders_and_provider_area():
    robots = _read('public', 'robots.txt')
    assert 'Disallow: /orders\n' in robots
    assert 'Disallow: /provider/\n' in robots
    assert 'Disallow: /provider$\n' in robots
    # لا حجب للصفحات العامة المشابهة في الاسم
    assert 'Disallow: /providers' not in robots


def test_index_og_core_tags_text_only():
    index = _read('index.html')
    for tag in ('og:image:secure_url', 'og:image:type', 'og:image:alt',
                'og:image:width', 'og:image:height', 'twitter:image:alt',
                'twitter:url', 'name="robots"'):
        assert tag in index, tag
    assert '/og-image.png' in index


def test_app_syncs_og_and_twitter_without_stale_home_tags():
    app = _read('src', 'App.jsx')
    for selector in ('og:url', 'og:image:alt', 'og:image:secure_url',
                     'twitter:title', 'twitter:image', 'twitter:image:alt'):
        assert selector in app, selector


def test_login_has_single_h1_and_labelled_password_toggle():
    login = _read('src', 'pages', 'LoginPage.jsx')
    assert login.count('<h1') == 1
    assert "t('إظهار كلمة المرور')" in login
    assert "t('إخفاء كلمة المرور')" in login
    assert 'aria-pressed={showPassword}' in login
    assert 'autoComplete="current-password"' in login
    assert 'h-11 w-11' in login  # هدف لمس زر إظهار كلمة المرور


def test_logo_alt_and_header_touch_targets():
    navbar = _read('src', 'components', 'Navbar.jsx')
    assert navbar.count("alt={t('شعار صحتي')}") == 2
    assert 'alt=""' not in navbar
    assert 'h-11 w-11' in navbar
    splash = _read('src', 'components', 'SplashScreen.jsx')
    assert "alt={t('شعار صحتي')}" in splash


def test_hero_english_translation_complete_for_defaults():
    dictionary = _read('src', 'contexts', 'enDictionary.js')
    for key in ('صحتي — رعايتك الصحية في مكان واحد', 'صحتك كلها', 'في مكان واحد',
                'ابحث عن طبيب', 'اسأل المساعد الذكي', 'إظهار كلمة المرور',
                'إخفاء كلمة المرور'):
        assert f"'{key}':" in dictionary, key
    subtitle = ('ابحث عن طبيب أو خدمة طبية، تابع ملفك وأدويتك، واسأل المساعد '
                'الذكي — من مكان واحد وبدون تعقيد.')
    assert f"'{subtitle}':" in dictionary
