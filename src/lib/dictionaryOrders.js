// قاموس الطلبات الذكي نسخة 4 — بذرة تحضير/جرعات مرجعية وترجمات
// أكواد القاموس لعرض عربي، بلا اختراع: ما لا بذرة له يرجع لتعليمات
// الجهة، والجرعة المقترحة للأدوية المذكورة فقط وقابلة للتعديل دائمًا.

export const normalizeText = (value) => String(value || '')
  .trim().toLowerCase()
  .replace(/[إأآا]/g, 'ا').replace(/ة/g, 'ه').replace(/ى/g, 'ي')
  .replace(/\s+/g, ' ')

// ── الدواء: route مترجم ─────────────────────────────────────
const ROUTE_LABELS = {
  oral: 'عن طريق الفم', 'oral.solid': 'عن طريق الفم',
  'oral.liquid': 'عن طريق الفم', 'oral solid': 'عن طريق الفم',
  'oral liquid': 'عن طريق الفم', po: 'عن طريق الفم',
  topical: 'موضعي على الجلد', dermal: 'موضعي على الجلد',
  ophthalmic: 'في العين', otic: 'في الأذن', nasal: 'في الأنف',
  inhalation: 'استنشاق', respiratory: 'استنشاق',
  rectal: 'عن طريق الشرج', vaginal: 'مهبلي',
  injection: 'حقن', intravenous: 'حقن وريدي', iv: 'حقن وريدي',
  intramuscular: 'حقن عضلي', im: 'حقن عضلي',
  subcutaneous: 'حقن تحت الجلد', sc: 'حقن تحت الجلد',
  transdermal: 'لاصقة على الجلد', sublingual: 'تحت اللسان',
}
export const routeLabel = (route) => {
  if (!route) return ''
  return ROUTE_LABELS[normalizeText(route)] || route
}

// بذرة جرعة مرجعية OTC فقط: مطابقة بالمادة والتركيز والشكل،
// لا بالاسم التجاري وحده. أي دواء خارجها: «حسب الوصفة» بلا اقتراح.
const OTC_SEED = [
  { ingredient: ['paracetamol', 'acetaminophen'], strength: '500',
    forms: ['أقراص', 'كبسولات', 'tablet', 'capsule'],
    dose: 'قرص كل 6 ساعات عند الحاجة',
    instructions: 'لا تتجاوز 8 أقراص في اليوم، وراجع الصيدلي إن استمر الألم أو الحرارة' },
  { ingredient: ['ibuprofen'], strength: '400',
    forms: ['أقراص', 'كبسولات', 'tablet', 'capsule'],
    dose: 'قرص كل 8 ساعات عند الحاجة',
    instructions: 'بعد الأكل، ولا تتجاوز 3 أقراص في اليوم' },
  { ingredient: ['diclofenac'], strength: '50',
    forms: ['أقراص', 'كبسولات', 'tablet', 'capsule'],
    dose: 'قرص كل 8 ساعات عند الحاجة',
    instructions: 'بعد الأكل ولأقصر مدة ممكنة' },
  { ingredient: ['cetirizine'], strength: '10',
    forms: ['أقراص', 'كبسولات', 'tablet', 'capsule'],
    dose: 'قرص مرة واحدة يوميًا',
    instructions: 'في نفس الموعد كل يوم' },
  { ingredient: ['loratadine'], strength: '10',
    forms: ['أقراص', 'كبسولات', 'tablet', 'capsule'],
    dose: 'قرص مرة واحدة يوميًا',
    instructions: 'في نفس الموعد كل يوم' },
  { ingredient: ['omeprazole'], strength: '20',
    forms: ['أقراص', 'كبسولات', 'tablet', 'capsule'],
    dose: 'كبسولة مرة واحدة يوميًا',
    instructions: 'قبل الفطار بنصف ساعة' },
  { ingredient: ['ambroxol'], strength: '',
    forms: ['شراب', 'syrup'],
    dose: 'حسب تعليمات العلبة',
    instructions: 'حسب تعليمات العلبة أو إرشاد الصيدلي' },
  { ingredient: ['oral rehydration', 'rehydration salts', 'ors'],
    strength: '', forms: ['أكياس', 'بودرة', 'sachet', 'powder'],
    dose: 'كيس على كوب ماء',
    instructions: 'بعد كل مرة إسهال، مع شرب سوائل كافية' },
]

const strengthNumber = (value) => {
  const match = String(value || '').match(/\d+(?:\.\d+)?/)
  return match ? match[0].replace(/\.0$/, '') : ''
}

// يرجع {dose, instructions, suggested} أو null خارج البذرة.
// طفل بلا وزن: فارغ دائمًا مع نص الوزن — لا حساب جرعة أطفال هنا.
export function referenceDose(drug, { age = null, weight = null } = {}) {
  const isChild = age != null && age < 12
  if (isChild) {
    return {
      dose: '', instructions: '', suggested: false, child: true,
      note: weight
        ? 'جرعة الطفل حسب الوزن والعمر — يحددها الطبيب أو الصيدلي'
        : 'جرعة الطفل حسب الوزن — اكتب وزن الطفل للصيدلي ليحدد الجرعة',
    }
  }
  const ingredient = normalizeText(
    drug?.active_ingredient || drug?.generic_name || '')
  const name = normalizeText(`${drug?.name_en || ''} ${drug?.name_ar || ''}`)
  const form = normalizeText(drug?.dosage_form || drug?.form || '')
  const strength = strengthNumber(drug?.strength || drug?.concentration)
  for (const seed of OTC_SEED) {
    const ingredientHit = seed.ingredient.some(
      (key) => ingredient.includes(key) || name.includes(key))
    if (!ingredientHit) continue
    // مادة مركبة (بانادول إكسترا + كافيين) خارج البذرة البسيطة
    if (ingredient.includes('+')) continue
    if (seed.strength && strength !== seed.strength) continue
    if (seed.forms.length
        && !seed.forms.some((f) => form.includes(normalizeText(f)))) {
      continue
    }
    return { dose: seed.dose, instructions: seed.instructions,
      suggested: true, child: false,
      note: 'جرعة مرجعية مقترحة — عدّلها حسب إرشاد الطبيب أو الصيدلي' }
  }
  return { dose: 'حسب الوصفة', instructions: 'حسب الوصفة',
    suggested: false, child: false,
    note: 'لا جرعة مقترحة لهذا الدواء — الجرعة حسب الوصفة' }
}

// ── التحاليل: تصنيف/عينة/تحضير ──────────────────────────────
export const LAB_CATEGORY_LABELS = {
  hematology: 'أمراض دم', coagulation: 'تجلط', chemistry: 'كيمياء حيوية',
  hormones: 'هرمونات', vitamins: 'فيتامينات', immunology: 'مناعة',
  microbiology: 'ميكروبيولوجي', urine: 'بول', stool: 'براز',
  semen: 'سائل منوي', blood_bank: 'بنك دم', genetics: 'جينات',
  blood: 'دم', culture: 'مزرعة', biochemistry: 'كيمياء حيوية',
  other: 'أخرى',
}
export const SAMPLE_LABELS = {
  blood: 'دم', urine: 'بول', stool: 'براز', semen: 'سائل منوي',
  swab: 'مسحة', sputum: 'بلغم', csf: 'سائل نخاعي', tissue: 'نسيج',
}
export const labCategoryLabel = (value) =>
  LAB_CATEGORY_LABELS[value] || value || 'أخرى'
export const sampleLabel = (value) => SAMPLE_LABELS[value] || value || '—'

// بذرة تحضير بأكواد القاموس؛ fastingHours لترتيب «أشد تحضير».
const LAB_PREP_SEED = {
  cbc: { text: 'لا يحتاج صيامًا عادة', fastingHours: 0 },
  fasting_glucose: { text: 'صيام 8 ساعات (ماء مسموح)', fastingHours: 8 },
  lipid_profile: { text: 'صيام 9–12 ساعة (ماء مسموح)', fastingHours: 12 },
  cholesterol_total: { text: 'صيام 9–12 ساعة (ماء مسموح)', fastingHours: 12 },
  triglycerides: { text: 'صيام 9–12 ساعة (ماء مسموح)', fastingHours: 12 },
  liver_function_tests: { text: 'لا يحتاج صيامًا عادة', fastingHours: 0 },
  kidney_function_tests: { text: 'لا يحتاج صيامًا عادة', fastingHours: 0 },
  tsh: { text: 'يفضل سحب العينة صباحًا', fastingHours: 0 },
  free_t4: { text: 'يفضل سحب العينة صباحًا', fastingHours: 0 },
  free_t3: { text: 'يفضل سحب العينة صباحًا', fastingHours: 0 },
  total_t4: { text: 'يفضل سحب العينة صباحًا', fastingHours: 0 },
  total_t3: { text: 'يفضل سحب العينة صباحًا', fastingHours: 0 },
  urine_analysis: {
    text: 'عينة بول منتصف التبول من أول بول صباحي', fastingHours: 0 },
  hba1c: { text: 'لا يحتاج صيامًا', fastingHours: 0 },
}
const LAB_PREP_BY_NAME = [
  [/صورة دم|complete blood|\bcbc\b/, LAB_PREP_SEED.cbc],
  [/سكر.*صائم|سكر صيام|fasting.*glucose/, LAB_PREP_SEED.fasting_glucose],
  [/دهون|lipid|كولسترول|cholesterol/, LAB_PREP_SEED.lipid_profile],
  [/وظائف الكبد|liver function/, LAB_PREP_SEED.liver_function_tests],
  [/وظائف الكلى|kidney function/, LAB_PREP_SEED.kidney_function_tests],
  [/غدة درقية|thyroid|\btsh\b/, LAB_PREP_SEED.tsh],
  [/تحليل بول|urine analysis/, LAB_PREP_SEED.urine_analysis],
  [/هيموجلوبين سكري|سكر تراكمي|hba1c/, LAB_PREP_SEED.hba1c],
]

// تحضير خاص من القاموس أولًا، ثم البذرة، ثم تعليمات المعمل —
// بلا صيام 8 افتراضي لأي تحليل.
export function labPreparation(test) {
  if (test?.preparation) {
    return { text: test.preparation, source: 'special',
      fastingHours: fastingHoursOf(test.preparation) }
  }
  const seed = LAB_PREP_SEED[test?.code]
    || LAB_PREP_BY_NAME.find(([re]) => re.test(normalizeText(
      `${test?.name_ar || test?.name || ''} ${test?.name_en || ''}`)))?.[1]
  if (seed) return { ...seed, source: 'seed' }
  return { text: 'التحضير حسب تعليمات المعمل', source: 'lab',
    fastingHours: 0 }
}

export function fastingHoursOf(text) {
  const match = String(text || '').match(/صيام\s*(\d+)(?:\s*[–-]\s*(\d+))?/)
  if (!match) return 0
  return Number(match[2] || match[1]) || 0
}

// أشد تحضير في القائمة: أطول صيام أولًا، وباقي التعليمات كما هي.
export function strictestPreparation(items, prepOf) {
  const preps = (items || []).map((item) => ({
    name: item.name_ar || item.name || '', ...prepOf(item),
  })).filter((prep) => prep.text)
  if (!preps.length) return null
  const sorted = [...preps].sort(
    (a, b) => (b.fastingHours || 0) - (a.fastingHours || 0))
  const texts = [...new Set(sorted.map((prep) => prep.text))]
  return { strictest: sorted[0], texts }
}

// ── الأشعة: نوع/جزء عربي وتحضير ─────────────────────────────
export const MODALITY_LABELS = {
  xray: 'أشعة سينية', ct: 'أشعة مقطعية', mri: 'رنين مغناطيسي',
  ultrasound: 'موجات صوتية', mammography: 'ماموجرام (تصوير ثدي)',
  dexa: 'قياس كثافة عظام', fluoroscopy: 'أشعة بالباريوم/صبغة',
  nuclear: 'مسح ذري', pet: 'بيت سكان', mammo: 'ماموجرام (تصوير ثدي)',
  other: 'فحص أشعة آخر',
}
export const BODY_PART_LABELS = {
  chest: 'الصدر', abdomen: 'البطن', abdomen_pelvis: 'البطن والحوض',
  brain: 'المخ', head: 'الرأس', neck: 'الرقبة', pelvis: 'الحوض',
  spine: 'العمود الفقري', cervical_spine: 'الفقرات العنقية',
  thoracic_spine: 'الفقرات الصدرية', lumbar_spine: 'الفقرات القطنية',
  knee: 'الركبة', shoulder: 'الكتف', hip: 'مفصل الفخذ',
  ankle: 'الكاحل', foot: 'القدم',
  hand: 'اليد', wrist: 'الرسغ', elbow: 'الكوع', skull: 'الجمجمة',
  sinus: 'الجيوب الأنفية', sinuses: 'الجيوب الأنفية',
  teeth: 'الأسنان', breast: 'الثدي', thyroid: 'الغدة الدرقية',
  heart: 'القلب', liver_gallbladder: 'الكبد والمرارة',
  kidney: 'الكلى', kidneys: 'الكليتان',
  urinary_tract: 'المسالك البولية', prostate: 'البروستاتا',
  uterus: 'الرحم', uterus_fallopian_tubes: 'الرحم والأنابيب',
  whole_body: 'الجسم كاملًا', bones: 'العظام', other: 'جزء آخر',
}
export const modalityLabel = (value) =>
  MODALITY_LABELS[value] || value || 'فحص أشعة'
export const bodyPartLabel = (value) =>
  BODY_PART_LABELS[value] || value || ''
// قيمة scan_type القديمة من نوع القاموس — لا تُعرض أكواد للمريض.
export const scanTypeOf = (modality) => (
  modality === 'mammography' ? 'mammo'
    : ['xray', 'mri', 'ct', 'ultrasound'].includes(modality)
      ? modality : 'other')

export function imagingPreparation(exam) {
  if (exam?.preparation) {
    return { text: exam.preparation, source: 'special',
      fastingHours: fastingHoursOf(exam.preparation) }
  }
  const modality = exam?.modality || exam?.scan_type
  const body = exam?.body_part_code || exam?.body_part || ''
  const contrast = Boolean(exam?.uses_contrast)
  if (modality === 'xray') {
    return { text: 'إزالة المعادن والمجوهرات من منطقة الفحص',
      source: 'seed', fastingHours: 0 }
  }
  if (modality === 'ct' && contrast) {
    return { text: 'صيام 4–6 ساعات، ومراجعة وظائف الكلى قبل الصبغة',
      source: 'seed', fastingHours: 6 }
  }
  if (modality === 'ct') {
    return { text: 'صيام 4 ساعات', source: 'seed', fastingHours: 4 }
  }
  if (modality === 'mri') {
    return {
      text: 'إزالة المعادن وإبلاغ المركز بأي منظم ضربات قلب أو جهاز مزروع',
      source: 'seed', fastingHours: 0 }
  }
  if (modality === 'ultrasound'
      && ['abdomen', 'abdomen_pelvis', 'liver_gallbladder']
        .includes(body)) {
    return { text: 'صيام 6 ساعات', source: 'seed', fastingHours: 6 }
  }
  if (contrast) {
    return { text: 'مراجعة وظائف الكلى قبل الصبغة، والتحضير حسب تعليمات المركز',
      source: 'seed', fastingHours: 0 }
  }
  return { text: 'التحضير حسب تعليمات المركز', source: 'center',
    fastingHours: 0 }
}

export const labDuplicateKey = (test) => (test?.test_id
  ? `id:${test.test_id}`
  : `name:${normalizeText(test?.name_ar || test?.name)}`)
export const imagingDuplicateKey = (exam) => (exam?.exam_id
  ? `id:${exam.exam_id}`
  : `free:${normalizeText(exam?.modality_label || exam?.modality)}|`
    + `${normalizeText(exam?.body_part_label || exam?.body_part)}|`
    + `${exam?.uses_contrast ? 'contrast' : 'plain'}`)
