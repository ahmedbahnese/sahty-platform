"""شعار صحتي وأيقونات التطبيق المثبت — PNG تُرسم من الكود (/icons/v2/)."""
import io
import json
import pathlib

from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _png(client, name):
    res = client.get(f'/icons/v2/{name}')
    assert res.status_code == 200, name
    assert res.mimetype == 'image/png'
    assert 'immutable' in res.headers.get('Cache-Control', '')
    return Image.open(io.BytesIO(res.data))


def test_install_icons_sizes(client):
    assert _png(client, 'icon-512.png').size == (512, 512)
    assert _png(client, 'icon-192.png').size == (192, 192)
    assert _png(client, 'icon-512-maskable.png').size == (512, 512)
    assert _png(client, 'apple-touch-icon.png').size == (180, 180)
    assert _png(client, 'emergency-512.png').size == (512, 512)


def test_maskable_and_apple_are_full_bleed(client):
    # بلا زوايا شفافة: قناع الجهاز وآيفون يقصّان بنفسهما
    for name in ('icon-512-maskable.png', 'apple-touch-icon.png'):
        img = _png(client, name).convert('RGBA')
        assert img.getpixel((2, 2))[3] == 255, name


def test_splash_and_unknown(client):
    assert _png(client, 'splash-1170x2532.png').size == (1170, 2532)
    assert client.get('/icons/v2/nope.png').status_code == 404
    assert client.get('/icons/v2/splash-9999x9999.png').status_code == 404


def test_manifest_points_at_new_logo():
    manifest = json.loads((ROOT / 'public/manifest.webmanifest').read_text())
    srcs = [icon['src'] for icon in manifest['icons']]
    assert '/icons/v2/icon-192.png' in srcs
    assert '/icons/v2/icon-512-maskable.png' in srcs
    purposes = {icon.get('purpose') for icon in manifest['icons']}
    assert {'any', 'maskable'} <= purposes
    index = (ROOT / 'index.html').read_text()
    assert '/icons/v2/apple-touch-icon.png' in index
    assert 'apple-touch-startup-image' in index
    svg = (ROOT / 'public/icons/icon.svg').read_text()
    assert '#14b8a6' in svg  # خط النبض في الشعار الجديد
