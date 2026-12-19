"""شعار صحتي وأيقونات التطبيق المثبت (PWA) — تُرسم من الكود وتُخدم PNG.

النشر عندنا نصي فقط (push-files UTF-8)، فلا يمكن دفع ملفات PNG ثنائية.
الحل مثل نيرس أكاديمي: الأيقونات تُولَّد برمجيًا بـ Pillow (موجودة أصلًا في
requirements) وتُخدم من مسارات /icons/v2/*.png بترويسة كاش طويلة، فيصل
الشعار الجديد لكل جهاز: أندرويد وكروم وإيدج وويندوز وماك من المانيفست،
وآيفون/آيباد من apple-touch-icon وشاشات البداية.

العلامة: قلب أبيض يقطعه خط نبض أزرق→فيروزي على تدرّج كحلي الهوية
(#0f2444) إلى أزرقها (#2563eb) — نفس تصميم public/icons/icon.svg تمامًا.
نسخة الطوارئ نفس العلامة بتدرّج أحمر.

لا بيانات مرضى هنا إطلاقًا: صور ثابتة فقط، وكاشها الطويل آمن. تغيير
التصميم مستقبلًا = رفع رقم النسخة في المسار (v3) لكسر كاش الأجهزة.
"""

import io
import math

from flask import Blueprint, Response, abort

app_icons_bp = Blueprint('app_icons', __name__)

_NAVY = (15, 36, 68)        # #0f2444 كحلي الهوية
_BLUE = (37, 99, 235)       # #2563eb أزرق الهوية (--brand)
_TEAL = (20, 184, 166)      # #14b8a6 لمسة النبض
_WHITE = (255, 255, 255)
_RED_DARK = (127, 29, 29)   # #7f1d1d
_RED = (220, 38, 38)        # #dc2626

# الاسم -> (الحجم, maskable, apple, emergency)
_ICONS = {
    'icon-512.png': (512, False, False, False),
    'icon-192.png': (192, False, False, False),
    'icon-144.png': (144, False, False, False),
    'icon-96.png': (96, False, False, False),
    'icon-48.png': (48, False, False, False),
    'icon-32.png': (32, False, False, False),
    'icon-512-maskable.png': (512, True, False, False),
    'icon-192-maskable.png': (192, True, False, False),
    'apple-touch-icon.png': (180, False, True, False),
    'emergency-512.png': (512, False, False, True),
    'emergency-192.png': (192, False, False, True),
    'emergency-512-maskable.png': (512, True, False, True),
}

# شاشات بداية آيفون/آيباد (apple-touch-startup-image) — المقاسات الشائعة
_SPLASHES = {
    'splash-1290x2796.png': (1290, 2796),
    'splash-1179x2556.png': (1179, 2556),
    'splash-1170x2532.png': (1170, 2532),
    'splash-1125x2436.png': (1125, 2436),
    'splash-828x1792.png': (828, 1792),
    'splash-750x1334.png': (750, 1334),
    'splash-2048x2732.png': (2048, 2732),
    'splash-1668x2388.png': (1668, 2388),
    'splash-1536x2048.png': (1536, 2048),
}

_cache = {}


def _lerp(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _gradient(size, c1, c2):
    from PIL import Image
    small = Image.new('RGB', (64, 64))
    px = small.load()
    for y in range(64):
        for x in range(64):
            px[x, y] = _lerp(c1, c2, x / 63 * 0.55 + y / 63 * 0.45)
    return small.resize(size, Image.BILINEAR)


def _bez(p0, p1, p2, p3, n=40):
    pts = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        pts.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                    u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))
    return pts


def _heart_points(scale):
    # إحداثيات التصميم في فضاء 512 — مطابقة لمسار SVG في icon.svg
    raw = []
    raw += _bez((256, 402), (150, 322), (96, 258), (96, 188))
    raw += _bez((96, 188), (96, 132), (138, 96), (188, 96))
    raw += _bez((188, 96), (224, 96), (248, 114), (256, 142))
    raw += _bez((256, 142), (264, 114), (288, 96), (324, 96))
    raw += _bez((324, 96), (374, 96), (416, 132), (416, 188))
    raw += _bez((416, 188), (416, 258), (362, 322), (256, 402))
    return [(256 + (x - 256) * scale, 256 + (y - 249) * scale) for x, y in raw]


def _draw_icon(size, maskable=False, apple=False, emergency=False, bare=False):
    from PIL import Image, ImageDraw
    ss = 4 if size <= 192 else 2
    big = size * ss
    k = big / 512
    c1, c2 = (_RED_DARK, _RED) if emergency else (_NAVY, _BLUE)
    img = _gradient((big, big), c1, c2).convert('RGBA')
    if bare:  # علامة فقط بلا مربع — لشاشة البداية فوق تدرّجها
        img = Image.new('RGBA', (big, big), (0, 0, 0, 0))
    elif not maskable and not apple:
        mask = Image.new('L', (big, big), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            [0, 0, big - 1, big - 1], radius=int(112 * k), fill=255)
        out = Image.new('RGBA', (big, big), (0, 0, 0, 0))
        out.paste(img, (0, 0), mask)
        img = out
    draw = ImageDraw.Draw(img)
    # maskable: العلامة داخل منطقة الأمان (80%) حتى لا يقصّها قناع الجهاز
    scale = 0.80 if maskable else (0.94 if apple else (1.18 if bare else 1.0))
    draw.polygon([(x * k, y * k) for x, y in _heart_points(scale)],
                 fill=_WHITE + (255,))

    def point(x, y):
        return ((256 + (x - 256) * scale) * k, (256 + (y - 249) * scale) * k)

    pulse = [point(128, 248), point(196, 248), point(224, 192),
             point(264, 304), point(294, 248), point(384, 248)]
    width = max(2, int(30 * scale * k))
    pc1, pc2 = (_RED, _RED_DARK) if emergency else (_BLUE, _TEAL)
    total = sum(math.dist(pulse[i], pulse[i + 1]) for i in range(len(pulse) - 1))
    done = 0.0
    for i in range(len(pulse) - 1):
        seg = math.dist(pulse[i], pulse[i + 1])
        steps = max(2, int(seg / (4 * k)))
        for s in range(steps):
            t0, t1 = s / steps, (s + 1) / steps
            a = (pulse[i][0] + (pulse[i + 1][0] - pulse[i][0]) * t0,
                 pulse[i][1] + (pulse[i + 1][1] - pulse[i][1]) * t0)
            b = (pulse[i][0] + (pulse[i + 1][0] - pulse[i][0]) * t1,
                 pulse[i][1] + (pulse[i + 1][1] - pulse[i][1]) * t1)
            color = _lerp(pc1, pc2, (done + seg * t0) / total) + (255,)
            draw.line([a, b], fill=color, width=width)
            draw.ellipse([a[0] - width / 2, a[1] - width / 2,
                          a[0] + width / 2, a[1] + width / 2], fill=color)
        done += seg
    end = pulse[-1]
    r = max(2, int(17 * scale * k))
    draw.ellipse([end[0] - r, end[1] - r, end[0] + r, end[1] + r],
                 fill=pc2 + (255,))
    return img.resize((size, size), Image.LANCZOS)


def _draw_splash(width, height):
    from PIL import Image
    img = _gradient((width, height), _NAVY, _BLUE).convert('RGBA')
    mark_size = int(min(width, height) * 0.42)
    mark = _draw_icon(512, bare=True).resize((mark_size, mark_size), Image.LANCZOS)
    img.paste(mark, ((width - mark_size) // 2, (height - mark_size) // 2), mark)
    return img


def _png_bytes(name):
    if name not in _cache:
        if name in _ICONS:
            size, maskable, apple, emergency = _ICONS[name]
            img = _draw_icon(size, maskable, apple, emergency)
        else:
            img = _draw_splash(*_SPLASHES[name])
        buf = io.BytesIO()
        img.save(buf, 'PNG', optimize=True)
        _cache[name] = buf.getvalue()
    return _cache[name]


@app_icons_bp.get('/icons/v2/<name>')
def app_icon(name):
    if name not in _ICONS and name not in _SPLASHES:
        abort(404)
    response = Response(_png_bytes(name), mimetype='image/png')
    # صورة ثابتة لا تتغير إلا برفع رقم النسخة في المسار — كاش طويل آمن
    response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
    return response
