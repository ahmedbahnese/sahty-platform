"""رابط فيسبوك الرسمي: افتراضي ثابت، وفارغ/مشاركة قديمة يرجعان له."""
from pathlib import Path

from src.routes.cms import default_document, sanitize_document
from src.routes.settings import (
    OFFICIAL_FACEBOOK_URL, SETTINGS_DEFAULTS, normalize_facebook_url,
)

ROOT = Path(__file__).resolve().parents[1]


def test_official_facebook_is_the_default_everywhere():
    assert OFFICIAL_FACEBOOK_URL == 'https://www.facebook.com/61578753684661'
    assert SETTINGS_DEFAULTS['social_facebook'] == OFFICIAL_FACEBOOK_URL
    assert default_document()['footer']['social_facebook'] == OFFICIAL_FACEBOOK_URL
    assert default_document({'social_facebook': ''})['footer']['social_facebook'] == OFFICIAL_FACEBOOK_URL


def test_empty_and_share_links_fall_back_to_official_page():
    assert normalize_facebook_url('') == OFFICIAL_FACEBOOK_URL
    assert normalize_facebook_url(None) == OFFICIAL_FACEBOOK_URL
    assert normalize_facebook_url('https://www.facebook.com/share/abc') == OFFICIAL_FACEBOOK_URL
    doc = sanitize_document({'footer': {'social_facebook': ''}})
    assert doc['footer']['social_facebook'] == OFFICIAL_FACEBOOK_URL
    doc = sanitize_document({'footer': {'social_facebook': 'https://www.facebook.com/share/abc'}})
    assert doc['footer']['social_facebook'] == OFFICIAL_FACEBOOK_URL


def test_real_admin_facebook_link_is_kept():
    other = 'https://www.facebook.com/Sahtyapp'
    assert normalize_facebook_url(other) == other
    doc = sanitize_document({'footer': {'social_facebook': other}})
    assert doc['footer']['social_facebook'] == other


def test_frontend_surfaces_and_structured_data():
    footer = (ROOT / 'src/components/Footer.jsx').read_text()
    assert 'normalizeFacebookUrl' in footer
    assert "aria-label={t('صفحة صحتي على فيسبوك')}" in footer
    settings = (ROOT / 'src/pages/AccountSettingsPage.jsx').read_text()
    assert 'OFFICIAL_FACEBOOK_URL' in settings
    assert 'صفحة صحتي على فيسبوك' in settings
    index = (ROOT / 'index.html').read_text()
    assert '"sameAs": ["https://www.facebook.com/61578753684661"]' in index
