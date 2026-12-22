"""فحص تفاعلات دوائية مصدري حتمي — مكونات من مصادر، لا من النموذج.

كل اسم يُحل عبر قاعدة أدوية مصر (scientific_name) أو openFDA
(generic_name)، تُفكك المكونات، ويُكشف تكرار المادة وخريطة
حساسية→عائلة حتميًا. الاسم غير المحلول = «فحص غير مكتمل» بلا حكم
سلامة وبلا اختراع مكونات. النموذج يشرح النتائج الحتمية ونصوص
النشرة فقط (في ai_service)، ولا قرار إيقاف/تغيير أبدًا.
"""

import re

from src.services.medical_context import norm_text

# مرادفات مادة واحدة بأسماء مختلفة — التكرار يُكشف بعد التوحيد.
INGREDIENT_ALIASES = {
    'acetaminophen': 'paracetamol',
    'paracetamol': 'paracetamol',
    'asa': 'aspirin',
    'acetylsalicylic acid': 'aspirin',
    'aspirin': 'aspirin',
}

# عائلات حساسية: مصطلحات الحساسية المسجلة ← مكونات تنتمي للعائلة.
ALLERGY_FAMILIES = (
    {
        'family': 'penicillin',
        'family_label': 'عائلة البنسلين',
        'allergen_terms': ('بنسلين', 'penicillin', 'اموكسيسيلين',
                           'amoxicillin', 'امبيسيلين', 'ampicillin',
                           'اوجمنتين', 'augmentin', 'بيتا لاكتام',
                           'beta lactam'),
        'ingredients': ('amoxicillin', 'ampicillin', 'penicillin',
                        'benzathine penicillin', 'phenoxymethylpenicillin',
                        'flucloxacillin', 'dicloxacillin', 'piperacillin',
                        'ticarcillin', 'oxacillin', 'nafcillin'),
    },
    {
        'family': 'sulfonamide',
        'family_label': 'عائلة السلفا (سلفوناميد)',
        'allergen_terms': ('سلفا', 'sulfa', 'sulfonamide',
                           'سلفاميثوكسازول', 'sulfamethoxazole'),
        'ingredients': ('sulfamethoxazole', 'sulfadiazine',
                        'sulfasalazine', 'sulfisoxazole'),
    },
    {
        'family': 'nsaid',
        'family_label': 'مضادات الالتهاب غير الستيرويدية (NSAIDs)',
        'allergen_terms': ('اسبرين', 'أسبرين', 'aspirin',
                           'مضادات الالتهاب', 'nsaid', 'بروفين',
                           'ibuprofen', 'ديكلوفيناك', 'diclofenac'),
        'ingredients': ('aspirin', 'ibuprofen', 'diclofenac',
                        'ketoprofen', 'naproxen', 'indomethacin',
                        'meloxicam', 'celecoxib', 'etoricoxib'),
    },
    {
        'family': 'paracetamol',
        'family_label': 'الباراسيتامول',
        'allergen_terms': ('باراسيتامول', 'paracetamol', 'acetaminophen',
                           'اسيتامينوفين'),
        'ingredients': ('paracetamol',),
    },
)

_STRENGTH_RE = re.compile(
    r'\b\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|iu|%|ملجم|مجم|جرام)?\b')


def canonical_ingredient(name):
    s = re.sub(r'\s+', ' ', str(name or '').strip().lower())
    s = _STRENGTH_RE.sub('', s).strip(' -')
    s = re.sub(r'\s+', ' ', s).strip()
    # أملاح شائعة لا تغير المادة: amoxicillin trihydrate → amoxicillin
    for salt in (' trihydrate', ' monohydrate', ' hydrochloride', ' hcl',
                 ' sodium', ' potassium', ' sulfate', ' sulphate',
                 ' maleate', ' mesylate', ' besylate', ' fumarate'):
        if s.endswith(salt):
            s = s[:-len(salt)].strip()
    return INGREDIENT_ALIASES.get(s, s)


def split_components(scientific_name):
    """تفكيك اسم علمي مركب إلى مكونات موحدة بلا تكرار."""
    raw = str(scientific_name or '')
    parts = re.split(r'[+/]| and |,|&', raw, flags=re.IGNORECASE)
    components = []
    for part in parts:
        canon = canonical_ingredient(part)
        if canon and canon not in components:
            components.append(canon)
    return components


def _egypt_match(name, egypt_csv_text=None, egypt_search=None):
    """مطابقة دقيقة/قريبة في قاعدة أدوية مصر أو None."""
    if egypt_search is not None:
        result = egypt_search(name)
    else:
        from src.services.ai_knowledge import search_egypt_drugs
        result = search_egypt_drugs(name, csv_text=egypt_csv_text)
    matches = (result or {}).get('matches') or []
    if not matches:
        return None
    wanted = norm_text(name)
    for row in matches:
        if wanted in (norm_text(row.get('name_en')),
                      norm_text(row.get('name_ar')),
                      norm_text(row.get('scientific'))):
            return row
    # أقرب مطابقة تبدأ بالاسم المطلوب (كونجستال/كونجستال أقراص…)
    for row in matches:
        if norm_text(row.get('name_en')).startswith(wanted) or \
                norm_text(row.get('name_ar')).startswith(wanted):
            return row
    return None


def resolve_drug(name, egypt_csv_text=None, egypt_search=None,
                 openfda_lookup=None):
    """حل اسم دواء إلى مكونات بمصدر كل مكون، أو unresolved صريح."""
    name = str(name or '').strip()
    result = {'input': name, 'resolved': False, 'components': [],
              'source': None, 'label_sections': {}, 'note': None}
    if not name:
        result['note'] = 'اسم فارغ'
        return result
    # 1) قاعدة أدوية مصر — أسماء تجارية مصرية عربي/إنجليزي.
    try:
        row = _egypt_match(name, egypt_csv_text=egypt_csv_text,
                           egypt_search=egypt_search)
    except Exception:
        row = None
        result['note'] = 'تعذر الوصول إلى قاعدة أدوية مصر'
    if row and row.get('scientific'):
        components = split_components(row['scientific'])
        if components:
            from src.services.ai_knowledge import EGYPT_DRUGS_SOURCE
            result.update(
                resolved=True,
                components=[{'name': c, 'source': EGYPT_DRUGS_SOURCE['name']}
                            for c in components],
                source=EGYPT_DRUGS_SOURCE['name'],
                matched_name=row.get('name_en') or row.get('name_ar'),
                scientific_name=row.get('scientific'),
            )
            return result
    # 2) openFDA generic_name — أسماء إنجليزية فقط.
    if re.search(r'[A-Za-z]', name):
        try:
            if openfda_lookup is not None:
                info = openfda_lookup(name)
            else:
                from src.services.ai_knowledge import lookup_drug_info
                info = lookup_drug_info(name)
        except Exception:
            info = None
            result['note'] = 'تعذر الوصول إلى openFDA'
        if info and info.get('found') and info.get('generic_name'):
            components = split_components(info['generic_name'])
            if components:
                source_name = (info.get('source') or {}).get(
                    'name', 'FDA DailyMed/openFDA')
                sections = {}
                for key in ('drug_interactions', 'contraindications',
                            'warnings', 'boxed_warning'):
                    section = (info.get('sections') or {}).get(key)
                    if section and section.get('text'):
                        sections[key] = section['text']
                result.update(
                    resolved=True,
                    components=[{'name': c, 'source': source_name}
                                for c in components],
                    source=source_name,
                    matched_name=info.get('brand_name') or name,
                    scientific_name=info.get('generic_name'),
                    label_sections=sections,
                )
                return result
    if not result['note']:
        result['note'] = 'لم يُحل الاسم في قاعدة أدوية مصر ولا openFDA'
    return result


def allergy_family_matches(allergies, resolved_drugs):
    """تعارض حساسية مسجلة مع مكونات محلولة — حتمي بخريطة العائلات."""
    findings = []
    for allergen in allergies or []:
        allergen_text = norm_text(allergen)
        if not allergen_text:
            continue
        for family in ALLERGY_FAMILIES:
            if not any(norm_text(t) in allergen_text
                       for t in family['allergen_terms']):
                continue
            for drug in resolved_drugs:
                hits = [c['name'] for c in drug['components']
                        if c['name'] in family['ingredients']]
                if hits:
                    findings.append({
                        'type': 'allergy_conflict',
                        'allergen': allergen,
                        'family': family['family'],
                        'family_label': family['family_label'],
                        'drug': drug['input'],
                        'ingredients': hits,
                    })
    return findings


def duplicate_ingredient_matches(resolved_drugs):
    """نفس المادة في أكثر من دواء (باراسيتامول = acetaminophen)."""
    by_ingredient = {}
    for drug in resolved_drugs:
        for component in drug['components']:
            by_ingredient.setdefault(component['name'], []).append(
                drug['input'])
    findings = []
    for ingredient, drugs in sorted(by_ingredient.items()):
        unique = list(dict.fromkeys(drugs))
        if len(unique) > 1:
            findings.append({
                'type': 'duplicate_ingredient',
                'ingredient': ingredient,
                'drugs': unique,
            })
    return findings


def check_drug_safety(medications, allergies=None, current_medications=None,
                      egypt_csv_text=None, egypt_search=None,
                      openfda_lookup=None):
    """فحص حتمي كامل: حل + تكرار + حساسية + اكتمال.

    الأدوية الحالية المسجلة تدخل الفحص أيضًا (تكرار/حساسية ضدها).
    """
    requested = [str(m).strip() for m in (medications or []) if str(m).strip()]
    current = [str(m).strip() for m in (current_medications or [])
               if str(m).strip() and str(m).strip() not in requested]
    resolved = [resolve_drug(name, egypt_csv_text=egypt_csv_text,
                             egypt_search=egypt_search,
                             openfda_lookup=openfda_lookup)
                for name in requested + current]
    unresolved = [d['input'] for d in resolved if not d['resolved']]
    findings = (duplicate_ingredient_matches(
                    [d for d in resolved if d['resolved']])
                + allergy_family_matches(
                    allergies, [d for d in resolved if d['resolved']]))
    return {
        'resolved': resolved,
        'unresolved': unresolved,
        'findings': findings,
        'complete': not unresolved,
        'allergies_considered': list(allergies or []),
        'current_medications_considered': current,
    }


def deterministic_report(check):
    """نص عربي حتمي من نتائج الفحص — يظهر كما هو قبل أي شرح نموذج."""
    lines = []
    for drug in check['resolved']:
        if drug['resolved']:
            comps = ' + '.join(
                f"{c['name']} (المصدر: {c['source']})"
                for c in drug['components'])
            lines.append(f"• {drug['input']}: مكوناته المحلولة: {comps}.")
        else:
            lines.append(
                f"• {drug['input']}: لم يُحل إلى مكونات موثقة "
                f"({drug.get('note') or 'غير موجود في المصادر'}) — "
                'لا نخترع مكوناته.')
    for finding in check['findings']:
        if finding['type'] == 'duplicate_ingredient':
            lines.append(
                f"⚠ تكرار مادة فعالة: «{finding['ingredient']}» موجودة في "
                f"{' و'.join(finding['drugs'])} معًا — الجمع بينها قد يرفع "
                'الجرعة الكلية للمادة دون قصد. راجع الصيدلي/الطبيب قبل '
                'الجمع، ولا توقف أو تغيّر أي دواء من نفسك.')
        elif finding['type'] == 'allergy_conflict':
            lines.append(
                f"⚠ تعارض مع حساسية مسجلة: عندك حساسية «{finding['allergen']}» "
                f"و«{finding['drug']}» يحتوي {' + '.join(finding['ingredients'])} "
                f"من {finding['family_label']}. لا تتناوله دون تقييم طبي "
                'مباشر، وأخبر الطبيب/الصيدلي بالحساسية المسجلة.')
    if not check['complete']:
        lines.append(
            'فحص غير مكتمل: تعذر حل '
            + '، '.join(check['unresolved'])
            + ' إلى مكونات موثقة، فلا يمكن الحكم على سلامة الجمع بين '
              'هذه الأدوية من هذا الفحص. راجع الصيدلي بالاسم/العلبة '
              'نفسها قبل الاستخدام.')
    elif not check['findings']:
        lines.append(
            'لم يكشف الفحص الحتمي تكرار مادة أو تعارضًا مع حساسية '
            'مسجلة ضمن المكونات المحلولة — وهذا ليس إثبات أمان ولا '
            'ينفي تفاعلات أخرى. راجع الصيدلي/الطبيب قبل الجمع بين '
            'أدوية جديدة.')
    return '\n'.join(lines)
