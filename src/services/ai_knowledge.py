"""مصادر معرفة موثقة ومعلومات دواء من openFDA (دفعة 2).

قاعدة المعرفة الحالية: سجل روابط وتراخيص فقط (medical_knowledge_sources)
من غير نسخ أي محتوى. RAG الكامل — embeddings وفهرس vector واسترجاع
مقاطع للاستشهاد داخل الرد — غير منفذ بعد؛ هو متطلب متبقي لبنية مجانية
موثوقة (نموذج تضمين مجاني ثابت + استضافة متجهات مجانية ضمن الحدود)،
ولا تدّعي الواجهة أو الكود أن المساعد يسترجع من هذه المصادر حالياً.

معلومات الدواء: openFDA drug label API (مجاني، بلا مفتاح؛ حد الاستخدام
بدون مفتاح محدود يومياً لكل IP، لذا توجد ذاكرة مؤقتة قصيرة). نرجع
تحذيرات/موانع/تفاعلات من النشرة الأمريكية مع الاستشهاد والرابط، ولا
نرجع قسم الجرعات إطلاقاً ولا نوصي بجرعة.
"""

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

RAG_STATUS = {
    'implemented': False,
    'note': (
        'قاعدة المعرفة الحالية روابط مصادر موثقة فقط. الاسترجاع الكامل '
        '(RAG بـ embeddings وفهرس vector) غير منفذ بعد — متطلب متبقي '
        'لبنية مجانية موثوقة، والمساعد لا يدّعي حالياً أنه يسترجع '
        'إجاباته من هذه المصادر.'
    ),
}

# روابط تحققت من المصادر الرسمية نفسها (2026-12-19). تراخيص بصياغة
# دقيقة غير مبالغ فيها: لا نسخ محتوى هنا أصلاً، روابط فقط.
KNOWLEDGE_SOURCE_SEED = [
    {
        'name': 'MedlinePlus — المكتبة الوطنية الأمريكية للطب (NLM)',
        'url': 'https://medlineplus.gov/',
        'license': (
            'أعمال الحكومة الأمريكية غير محمية بحقوق نشر ويمكن إعادة '
            'نشرها مع النسب إلى MedlinePlus؛ لكن بعض المحتوى المرخّص من '
            'جهات أخرى (مثل الموسوعة الطبية ومعلومات الأدوية) محمي — '
            'يُربط إليه ولا يُنسخ.'
        ),
        'description': 'معلومات صحية مبسطة للمرضى عن الحالات والفحوصات.',
        'reviewed_at': date(2026, 12, 19),
    },
    {
        'name': 'DailyMed — نشرات الأدوية الرسمية (NLM/FDA)',
        'url': 'https://dailymed.nlm.nih.gov/dailymed/',
        'license': (
            'بيانات حكومية أمريكية من المكتبة الوطنية للطب؛ يُنسب المصدر '
            'بوضوح ولا يُوحى باعتماد NLM أو FDA للمنصة.'
        ),
        'description': 'نشرات الأدوية كما قُدّمت إلى FDA (SPL): تحذيرات وموانع وتفاعلات.',
        'reviewed_at': date(2026, 12, 19),
    },
    {
        'name': 'منظمة الصحة العالمية WHO — الموارد وصحائف الوقائع',
        'url': 'https://www.who.int/resources',
        'license': (
            'محتوى WHO بشروط المنظمة وترخيص كل مادة على حدة (بيانات '
            'data.who.int غالباً CC BY 4.0 مع النسب) — يُراجع ترخيص '
            'المادة قبل أي نسخ؛ هنا روابط فقط من غير نسخ.'
        ),
        'description': 'صحائف وقائع وإرشادات صحة عامة من منظمة الصحة العالمية.',
        'reviewed_at': date(2026, 12, 19),
    },
]

_ensured_engines = set()


def ensure_ai_batch2_tables():
    """إنشاء ذاتي آمن (checkfirst) لجداول دفعة 2 — بنفس نمط المشروع.

    قاعدة الإنتاج قد لا تكون طبّقت أي migration، فأول استخدام ينشئ
    الجداول إن غابت. تُستدعى من المسارات المعنية فقط.
    """
    from src.models.ai_ops import (
        AIConversation, AIMessage, AIReviewRecord, MedicalKnowledgeSource)
    from src.models.user import db

    engine_key = id(db.engine)
    if engine_key in _ensured_engines:
        return
    for model in (AIReviewRecord, AIConversation, AIMessage,
                  MedicalKnowledgeSource):
        model.__table__.create(db.engine, checkfirst=True)
    # مرحلة 3: أعمدة إضافية على جداول قائمة في الإنتاج (consent_at /
    # source) — إضافة فقط، idempotent، بلا حذف أو تعديل بيانات.
    from sqlalchemy import text as _text
    for ddl in (
        "ALTER TABLE ai_conversations ADD COLUMN IF NOT EXISTS "
        "consent_at TIMESTAMP",
        "ALTER TABLE ai_messages ADD COLUMN IF NOT EXISTS "
        "source VARCHAR(10) NOT NULL DEFAULT 'text'",
    ):
        try:
            with db.engine.begin() as conn:
                conn.execute(_text(ddl))
        except Exception:
            # SQLite في الاختبارات ينشئ الأعمدة من النموذج مباشرة
            # ولا يعرف IF NOT EXISTS هنا — الفشل هنا لا يكسر المسار.
            pass
    _ensured_engines.add(engine_key)


def seed_knowledge_sources():
    """بذرة idempotent بالرابط — لا تكرر ولا تنسخ محتوى. ترجع القائمة."""
    from src.models.ai_ops import MedicalKnowledgeSource
    from src.models.user import db

    ensure_ai_batch2_tables()
    existing = {row.url: row for row in MedicalKnowledgeSource.query.all()}
    changed = False
    for item in KNOWLEDGE_SOURCE_SEED:
        row = existing.get(item['url'])
        if row is None:
            db.session.add(MedicalKnowledgeSource(is_active=True, **item))
            changed = True
        else:
            # تحديث الوصف/الترخيص/تاريخ المراجعة فقط إن تغيرت البذرة.
            for field in ('name', 'license', 'description', 'reviewed_at'):
                if getattr(row, field) != item[field]:
                    setattr(row, field, item[field])
                    changed = True
    if changed:
        db.session.commit()
    return (MedicalKnowledgeSource.query.filter_by(is_active=True)
            .order_by(MedicalKnowledgeSource.id).all())


# ──────────────────────────────────────────────
# openFDA drug label — مجاني بلا مفتاح
# ──────────────────────────────────────────────
OPENFDA_LABEL_URL = 'https://api.fda.gov/drug/label.json'
DRUG_SOURCE_NAME = 'FDA DailyMed/openFDA'
_DRUG_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .\-/+']{1,79}$")
_SECTION_LIMIT = 1400
_cache = {}
_CACHE_TTL_SECONDS = 6 * 60 * 60
_CACHE_MAX = 200


class DrugInfoError(Exception):
    """فشل مصدر خارجي — يُعرض صراحة ولا يتحول إلى «لا نتيجة»."""


def valid_drug_name(name):
    return bool(name and _DRUG_NAME_RE.match(name.strip()))


def _fetch_openfda(search):
    """GET واحد إلى openFDA. 404 عنده تعني لا مطابقات -> None.

    يرجع حتى 10 نشرات ليختار lookup الأقرب للاسم المطلوب (بحث
    metformin مثلاً قد يرجع منتجاً مركباً أولاً).
    """
    params = urllib.parse.urlencode({'search': search, 'limit': 10})
    request = urllib.request.Request(
        f'{OPENFDA_LABEL_URL}?{params}',
        headers={'User-Agent': 'Saheaty/1.0 (drug label lookup)'},
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            payload = json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise DrugInfoError(f'openFDA HTTP {exc.code}') from exc
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise DrugInfoError('openFDA unreachable') from exc
    results = payload.get('results') or []
    return results or None


def _pick_label(results, name):
    """أقرب نشرة للاسم: مطابقة تامة، ثم اسم علمي مفرد يبدأ بالاسم."""
    if not results:
        return None
    if isinstance(results, dict):
        return results
    wanted = name.strip().lower()

    def score(label):
        openfda = label.get('openfda') or {}
        generic = (_first(openfda.get('generic_name')) or '').lower()
        brand = (_first(openfda.get('brand_name')) or '').lower()
        if generic == wanted or brand == wanted:
            return (0, len(generic))
        combination = ' and ' in generic or ',' in generic
        starts = generic.startswith(wanted) or brand.startswith(wanted)
        return (1 if starts and not combination else
                2 if not combination else 3, len(generic))

    return min(results, key=score)


def _section_text(label, *fields):
    for field in fields:
        values = label.get(field)
        if isinstance(values, list) and values:
            text = ' '.join(str(v).strip() for v in values if str(v).strip())
            if text:
                truncated = len(text) > _SECTION_LIMIT
                return {
                    'text': text[:_SECTION_LIMIT] + ('…' if truncated else ''),
                    'truncated': truncated,
                }
    return None


def _first(values):
    if isinstance(values, list) and values:
        return str(values[0])
    return None


def parse_drug_label(label, query_name):
    """ملخص تحذيرات/موانع من نشرة openFDA — بلا قسم جرعات إطلاقاً."""
    openfda = label.get('openfda') or {}
    set_id = label.get('set_id') or _first(openfda.get('spl_set_id'))
    source_url = (
        f'https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={set_id}'
        if set_id else 'https://dailymed.nlm.nih.gov/dailymed/'
    )
    sections = {}
    for key, fields in (
        ('boxed_warning', ('boxed_warning',)),
        ('contraindications', ('contraindications',)),
        ('warnings', ('warnings_and_cautions', 'warnings')),
        ('drug_interactions', ('drug_interactions',)),
        ('adverse_reactions', ('adverse_reactions',)),
        ('pregnancy', ('pregnancy',)),
        ('indications', ('indications_and_usage',)),
        # توزيع/حفظ ونصائح للمريض من النشرة نفسها — بلا قسم جرعات.
        ('distribution', ('how_supplied', 'storage_and_handling')),
        ('patient_tips', ('information_for_patients', 'patient_information',
                          'do_not_use', 'ask_doctor', 'ask_doctor_or_pharmacist',
                          'stop_use')),
    ):
        section = _section_text(label, *fields)
        if section:
            sections[key] = section
    return {
        'found': True,
        'query': query_name,
        'brand_name': _first(openfda.get('brand_name')),
        'generic_name': _first(openfda.get('generic_name')),
        'manufacturer': _first(openfda.get('manufacturer_name')),
        'dosage_forms': openfda.get('dosage_form') or [],
        'routes': openfda.get('route') or [],
        'pharm_classes': openfda.get('pharm_class_epc') or [],
        'alternatives': [],
        'sections': sections,
        'source': {'name': DRUG_SOURCE_NAME, 'url': source_url},
        'disclaimer': (
            'معلومات من نشرة دواء أمريكية (FDA) للاطلاع فقط، وقد تختلف '
            'عن المنتج المتاح في مصر. لا جرعات موصوفة هنا — راجع الطبيب '
            'أو الصيدلي قبل أي استخدام أو إيقاف أو تغيير.'
        ),
    }


def lookup_drug_info(name, fetcher=None):
    """بحث بالاسم الإنجليزي: generic دقيق ثم brand دقيق.

    يرجع dict فيه found True/False؛ فشل المصدر يرفع DrugInfoError.
    fetcher قابل للحقن في الاختبارات (لا شبكة في الاختبارات).
    """
    name = (name or '').strip()
    cache_key = name.lower()
    now = time.monotonic()
    if fetcher is None and cache_key in _cache:
        cached_at, cached = _cache[cache_key]
        if now - cached_at < _CACHE_TTL_SECONDS:
            return cached
    fetch = fetcher or _fetch_openfda
    escaped = name.replace('\\', '\\\\').replace('"', '\\"')
    label = None
    for field in ('openfda.generic_name', 'openfda.brand_name'):
        label = _pick_label(fetch(f'{field}:"{escaped}"'), name)
        if label:
            break
    if not label:
        result = {
            'found': False,
            'query': name,
            'message': (
                f'لم يتم العثور على نشرة دواء باسم «{name}» في '
                'FDA DailyMed/openFDA. تأكد من الاسم الإنجليزي (العلمي '
                'أو التجاري الأمريكي) — بعض الأسماء تختلف في أمريكا '
                '(مثل paracetamol واسمه الأمريكي acetaminophen) — '
                'وعدم العثور لا يعني أن الدواء آمن.'
            ),
            'source': {'name': DRUG_SOURCE_NAME,
                       'url': 'https://dailymed.nlm.nih.gov/dailymed/'},
        }
    else:
        result = parse_drug_label(label, name)
        # بدائل بنفس المادة الفعالة: أسماء تجارية أخرى من نشرات openFDA
        # لنفس الاسم العلمي — تُعرض كمعلومة لا كقرار استبدال طبي.
        generic = result.get('generic_name')
        if generic and ' and ' not in generic.lower():
            try:
                esc = generic.replace('\\', '\\\\').replace('"', '\\"')
                others = fetch(f'openfda.generic_name:"{esc}"') or []
                if isinstance(others, dict):
                    others = [others]
                brands = []
                for other in others:
                    of = other.get('openfda') or {}
                    if (_first(of.get('generic_name')) or '').lower() != generic.lower():
                        continue
                    brand = _first(of.get('brand_name'))
                    if brand and brand.lower() != (result.get('brand_name') or '').lower() \
                            and brand not in brands:
                        brands.append(brand)
                result['alternatives'] = brands[:8]
            except (DrugInfoError, AttributeError, TypeError):
                result['alternatives'] = []
    if fetcher is None:
        if len(_cache) >= _CACHE_MAX:
            _cache.clear()
        _cache[cache_key] = (now, result)
    return result


# ── أدوية مصر: قاعدة مفتوحة CC0 + روابط هيئة الدواء الرسمية ─────────────
# لا توجد API رسمية مجانية من هيئة الدواء المصرية (بحثها محمي برمز
# تحقق)، فالبحث بالأسماء التجارية المصرية من قاعدة مجتمعية مفتوحة
# CC0 مع التصريح بحدودها، والتحقق الرسمي بروابط الهيئة. لا أسعار
# ولا توفر: السعر يحدد عند الطلب والتوفر عند الصيدلية نفسها.
EGYPT_DRUGS_CSV_URL = (
    'https://raw.githubusercontent.com/karem505/'
    'egyptian-drug-database/main/data/egyptian-drugs.csv')
EGYPT_DRUGS_SOURCE = {
    'name': 'قاعدة أدوية مصر المفتوحة (CC0) — مصدر مجتمعي غير رسمي، آخر تحديث معلن يونيو 2026',
    'url': 'https://opentoolteam.com/en/karem505/egyptian-drug-database',
    'eda_registered_url': 'https://eservices.edaegypt.gov.eg/EDASearch/SearchRegDrugs.aspx',
    'eda_similars_url': 'http://eservices.edaegypt.gov.eg/EDASimilars/',
    'note': ('الاسم العربي تقريبي للبحث وقد يختلف عن المسجل رسميًا. '
             'المثيل الرسمي يشترط نفس المادة والتركيز والشكل الصيدلي — '
             'تأكد مع الصيدلي، وتحقق من التسجيل في هيئة الدواء المصرية.'),
}
_egypt_cache = {'at': 0.0, 'rows': None}


def _fetch_egypt_csv():
    req = urllib.request.Request(
        EGYPT_DRUGS_CSV_URL, headers={'User-Agent': 'Saheaty/1.0'})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode('utf-8', 'replace')


def _egypt_rows(csv_text=None):
    import csv
    import io
    if csv_text is None:
        now = time.monotonic()
        if _egypt_cache['rows'] is not None and now - _egypt_cache['at'] < 86400:
            return _egypt_cache['rows']
        csv_text = _fetch_egypt_csv()
    rows = []
    for row in csv.DictReader(io.StringIO(csv_text)):
        rows.append({
            'name_en': (row.get('commercial_name_en') or '').strip(),
            'name_ar': (row.get('commercial_name_ar') or '').strip(),
            'scientific': (row.get('scientific_name') or '').strip(),
            'manufacturer': (row.get('manufacturer') or '').strip(),
            'drug_class': (row.get('drug_class') or '').strip(),
            'route': (row.get('route') or '').strip(),
        })
    rows = [r for r in rows if r['name_en'] or r['name_ar']]
    if csv_text is not None and len(rows) > 1000:
        _egypt_cache.update(at=time.monotonic(), rows=rows)
    return rows


def _norm_sci(value):
    parts = [p.strip().lower() for p in re.split(r'[+]', value or '') if p.strip()]
    return ' + '.join(sorted(parts))


def search_egypt_drugs(query, csv_text=None, limit=12):
    """بحث بالاسم التجاري عربي/إنجليزي أو المادة الفعالة في أدوية مصر.

    يرجع المطابقات وأدوية بنفس المادة الفعالة (مثائل محتملة) بلا سعر
    وبلا توفر. fetcher عبر csv_text قابل للحقن في الاختبارات.
    """
    q = (query or '').strip().lower()
    if len(q) < 2:
        return {'found': False, 'matches': [], 'same_scientific': [],
                'source': EGYPT_DRUGS_SOURCE}
    rows = _egypt_rows(csv_text)
    matches = [r for r in rows
               if q in r['name_en'].lower() or q in r['name_ar']
               or q in r['scientific'].lower()]
    # الأقرب: يبدأ بالاسم ثم الأقصر
    matches.sort(key=lambda r: (
        0 if r['name_en'].lower().startswith(q) or r['name_ar'].startswith(q) else 1,
        len(r['name_en'])))
    matches = matches[:limit]
    same = []
    if matches:
        sci = _norm_sci(matches[0]['scientific'])
        if sci:
            seen = {m['name_en'].lower() for m in matches}
            for r in rows:
                if _norm_sci(r['scientific']) == sci \
                        and r['name_en'].lower() not in seen:
                    same.append(r)
                    seen.add(r['name_en'].lower())
                if len(same) >= limit:
                    break
    return {'found': bool(matches), 'query': query, 'matches': matches,
            'same_scientific': same, 'source': EGYPT_DRUGS_SOURCE}
