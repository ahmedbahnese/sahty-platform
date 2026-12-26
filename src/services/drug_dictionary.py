"""استيراد وبحث وبدائل قاموس أدوية مصر — mapping أعمدة فعلية فقط.

commercial_name_ar/en، scientific_name، manufacturer، drug_class،
route، price_egp. الشكل/التركيز يُستخرجان من الاسم الإنجليزي كما
هو مكتوب فيه، وغيابهما يبقى فارغًا بلا اختراع.
"""
import csv
import io
import re
import urllib.request

CSV_URL = ('https://raw.githubusercontent.com/karem505/'
           'egyptian-drug-database/main/data/egyptian-drugs.csv')
# سجلات فريدة في المصدر الحالي — الاستكمال لا يتوقف قبلها
EXPECTED_DRUGS = 25066

_FORM_PATTERNS = [
    (r'\bF\.?C\.?\s*TABS?\b|\bTABLETS?\b|\bTABS?\b', 'أقراص'),
    (r'\bCAPS?(ULES?)?\b', 'كبسولات'),
    (r'\bSUSP', 'معلق'),
    (r'\bSYRUP\b', 'شراب'),
    (r'\bAMP', 'أمبول'),
    (r'\bVIAL\b', 'فيال'),
    (r'\bINJ', 'حقن'),
    (r'\bCREAM\b', 'كريم'),
    (r'\bOINT', 'مرهم'),
    (r'\bDROPS?\b', 'نقط'),
    (r'\bSPRAY\b', 'بخاخ'),
    (r'\bEFF', 'فوار'),
    (r'\bSUPP', 'لبوس'),
    (r'\bPATCH', 'لاصقة'),
    (r'\bGEL\b', 'جل'),
    (r'\bLOTION\b', 'لوشن'),
    (r'\bPOWDER\b', 'بودرة'),
    (r'\bSACHETS?\b', 'أكياس'),
]
_STRENGTH_RE = re.compile(
    r'(\d+(?:\.\d+)?\s*(?:MG|GM|G|MCG|ML|IU|%|MG/ML|GM/ML))', re.I)

SENSITIVE_INGREDIENTS = {
    'warfarin': 'وارفارين',
    'levothyroxine': 'ليفوثيروكسين',
    'levetiracetam': 'أدوية صرع', 'carbamazepine': 'أدوية صرع',
    'valproate': 'أدوية صرع', 'valproic acid': 'أدوية صرع',
    'phenytoin': 'أدوية صرع', 'lamotrigine': 'أدوية صرع',
    'topiramate': 'أدوية صرع', 'gabapentin': 'أدوية صرع',
    'pregabalin': 'أدوية صرع', 'clonazepam': 'أدوية صرع',
    'insulin': 'إنسولين',
    'tacrolimus': 'مثبطات مناعة', 'ciclosporin': 'مثبطات مناعة',
    'cyclosporine': 'مثبطات مناعة', 'mycophenolate': 'مثبطات مناعة',
    'azathioprine': 'مثبطات مناعة', 'methotrexate': 'مثبطات مناعة',
    'sirolimus': 'مثبطات مناعة', 'everolimus': 'مثبطات مناعة',
}
SENSITIVE_MESSAGE = (
    'هذا دواء حساس للتبديل — لا تبدّل بين الشركات أو الأشكال إلا '
    'بموافقة الطبيب أو الصيدلي ومتابعة التحاليل/الحالة.')


def normalize_ingredient(value):
    """lowercase وترتيب مكونات وتوحيد مسافات/أقواس."""
    parts = []
    for part in re.split(r'[+]', value or ''):
        part = re.sub(r'\s+', ' ', part.strip().lower())
        part = part.replace('(acetaminophen)', '').strip()
        if part:
            parts.append(part)
    return ' + '.join(sorted(parts))


def parse_form_strength(name_en):
    upper = (name_en or '').upper()
    form = None
    for pattern, label in _FORM_PATTERNS:
        if re.search(pattern, upper):
            form = label
            break
    match = _STRENGTH_RE.search(upper)
    strength = re.sub(r'\s+', ' ', match.group(1)).strip() if match else None
    return form, strength


def map_row(row):
    name_en = (row.get('commercial_name_en') or '').strip()
    if not name_en:
        return None
    form, strength = parse_form_strength(name_en)
    price = row.get('price_egp')
    try:
        price = float(price) if str(price).strip() not in ('', 'None') else None
    except (TypeError, ValueError):
        price = None
    ingredient = (row.get('scientific_name') or '').strip() or None
    dedupe = '|'.join([
        name_en.lower(),
        normalize_ingredient(ingredient),
        (row.get('manufacturer') or '').strip().lower(),
    ])
    return {
        'name_ar': (row.get('commercial_name_ar') or '').strip() or None,
        'name_en': name_en,
        'active_ingredient': ingredient,
        'active_ingredient_normalized': normalize_ingredient(ingredient) or None,
        'dosage_form': form,
        'strength': strength,
        'manufacturer': (row.get('manufacturer') or '').strip() or None,
        'drug_class': (row.get('drug_class') or '').strip() or None,
        'route': (row.get('route') or '').strip() or None,
        'reference_price_egp': price,
        'dedupe_key': dedupe[:700],
    }


def import_drugs(rows, batch_size=500, max_inserted=None):
    """دفعات 500، منع تكرار، قابل إعادة، بلا استبدال قائم/محلي."""
    from src.models.drugs import Drug, ensure_drug_tables
    from src.models.user import db
    ensure_drug_tables()
    existing = {key for (key,) in db.session.query(Drug.dedupe_key).all()}
    inserted = skipped = 0
    batch = []
    for row in rows:
        mapped = map_row(row)
        if mapped is None or mapped['dedupe_key'] in existing:
            skipped += 1
            continue
        if max_inserted is not None and inserted + len(batch) >= max_inserted:
            break
        existing.add(mapped['dedupe_key'])
        batch.append(Drug(**mapped))
        if len(batch) >= batch_size:
            db.session.add_all(batch)
            db.session.commit()
            inserted += len(batch)
            batch = []
    if batch:
        db.session.add_all(batch)
        db.session.commit()
        inserted += len(batch)
    total = Drug.query.count()
    return {'inserted': inserted, 'skipped': skipped,
            'total_in_table': total,
            'complete': total >= EXPECTED_DRUGS}


def fetch_and_import(max_inserted=None):
    req = urllib.request.Request(CSV_URL, headers={'User-Agent': 'Saheaty/1.0'})
    with urllib.request.urlopen(req, timeout=60) as resp:
        text = resp.read().decode('utf-8', 'replace')
    return import_drugs(csv.DictReader(io.StringIO(text)),
                        max_inserted=max_inserted)


def sensitive_warning(drug):
    normalized = drug.active_ingredient_normalized or ''
    for key, label in SENSITIVE_INGREDIENTS.items():
        if key in normalized:
            return {'sensitive': True, 'group': label,
                    'message': SENSITIVE_MESSAGE}
    return {'sensitive': False}
