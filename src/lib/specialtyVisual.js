// شكل كل تخصص في «التخصصات المتاحة»: أيقونة ولون مختلفان لكل
// تخصص معروف (قلب/صدرية/باطنة/عظام...) بدل أيقونة سماعة واحدة
// للكل. الألوان متغيرات CSS فقط (tone-*) فتتبع المظهر الفاتح/الداكن.
// التصنيف بالاسم العربي أو الإنجليزي كما يأتي من الخادم؛ تخصص
// غير معروف يرجع للسماعة العامة بلا ادعاء تخصص آخر.

const RULES = [
  // ترتيب مهم: الأخص أولًا (قلب أطفال قبل أطفال، جراحة قلب قبل جراحة)
  { icon: 'heart', tone: 'rose', words: ['قلب', 'cardio', 'heart'] },
  { icon: 'wind', tone: 'sky', words: ['صدر', 'رئة', 'تنفس', 'pulmon', 'chest', 'respir'] },
  { icon: 'bone', tone: 'cyan', words: ['عظام', 'عظم', 'مفاصل', 'روماتيزم', 'ortho', 'bone', 'rheum'] },
  { icon: 'brain', tone: 'violet', words: ['مخ', 'أعصاب', 'عصبي', 'neuro', 'brain'] },
  { icon: 'eye', tone: 'amber', words: ['عيون', 'عين', 'رمد', 'بصريات', 'ophthal', 'eye', 'optom'] },
  { icon: 'ear', tone: 'teal', words: ['أنف', 'أذن', 'حنجرة', 'سمع', 'تخاطب', 'ear nose', 'ear', 'audiolog', 'speech'] },
  { icon: 'baby', tone: 'emerald', words: ['أطفال', 'طفل', 'حديثي الولادة', 'مبتسرين', 'pediatr', 'neonat', 'child'] },
  { icon: 'venus', tone: 'pink', words: ['نساء', 'توليد', 'حمل', 'ولادة', 'gynec', 'obstet', 'women'] },
  { icon: 'sparkles', tone: 'purple', words: ['جلدية', 'جلد', 'تجميل', 'ليزر', 'dermat', 'skin', 'cosmetic'] },
  { icon: 'smile', tone: 'lime', words: ['أسنان', 'اسنان', 'ضرس', 'لثة', 'فم', 'dental', 'dentist', 'oral'] },
  { icon: 'droplets', tone: 'blue', words: ['كلى', 'مسالك', 'بول', 'nephro', 'urolog', 'kidney'] },
  { icon: 'activity', tone: 'orange', words: ['غدد', 'سكري', 'سكر', 'هرمون', 'endocrin', 'diabet'] },
  { icon: 'waves', tone: 'indigo', words: ['هضمي', 'جهاز هضمي', 'كبد', 'مناظير', 'gastro', 'hepat', 'digest'] },
  { icon: 'moon-star', tone: 'fuchsia', words: ['نفسية', 'نفسي', 'طب نفسي', 'psychiatr', 'mental'] },
  { icon: 'dna', tone: 'red', words: ['أورام', 'ورم', 'سرطان', 'oncolog', 'cancer', 'tumor', 'tumour'] },
  { icon: 'droplet', tone: 'red', words: ['دم', 'أمراض دم', 'hematolog', 'blood'] },
  { icon: 'syringe', tone: 'green', words: ['تطعيم', 'لقاح', 'مناعة', 'حساسية', 'allerg', 'immun'] },
  { icon: 'salad', tone: 'green', words: ['تغذية', 'سمنة', 'نحافة', 'حمية', 'nutrition', 'diet'] },
  { icon: 'dumbbell', tone: 'yellow', words: ['علاج طبيعي', 'تأهيل', 'فيزيائي', 'physio', 'rehab'] },
  { icon: 'scan-line', tone: 'violet', words: ['أشعة', 'تصوير', 'رنين', 'مقطعية', 'radiolog', 'imaging'] },
  { icon: 'flask', tone: 'teal', words: ['تحاليل', 'معمل', 'مختبر', 'باثولوجي', 'patholog', 'laboratory'] },
  { icon: 'pill', tone: 'indigo', words: ['صيدلة', 'أدوية', 'pharmac'] },
  { icon: 'siren', tone: 'red', words: ['طوارئ', 'إسعاف', 'عناية مركزة', 'emergency', 'critical'] },
  { icon: 'hand', tone: 'amber', words: ['يد', 'جراحة يد', 'hand'] },
  { icon: 'bandage', tone: 'orange', words: ['جراحة', 'جراح', 'surgery', 'surgical'] },
  { icon: 'accessibility', tone: 'cyan', words: ['مسنين', 'شيخوخة', 'geriatr', 'elderly'] },
  { icon: 'stethoscope', tone: 'blue', words: ['باطنة', 'باطني', 'طب عام', 'عام', 'general medicine', 'internal medicine', 'internist'] },
]

const FALLBACK = { icon: 'cross', tone: 'indigo' }

function normalize(name) {
  return String(name || '')
    .toLowerCase()
    .replace(/[إأآ]/g, 'ا')
    .replace(/ى/g, 'ي')
    .replace(/ة/g, 'ه')
    .trim()
}

/**
 * يرجع { icon, tone, color, surface } — color/surface متغيرات CSS
 * جاهزة للاستعمال في style بلا ألوان ثابتة في المكوّنات.
 */
export function specialtyVisual(name) {
  const text = normalize(name)
  const rule = text
    ? RULES.find(r => r.words.some(w => text.includes(normalize(w))))
    : null
  const { icon, tone } = rule || FALLBACK
  return {
    icon,
    tone,
    color: `var(--tone-${tone})`,
    surface: `var(--tone-${tone}-surface)`,
  }
}
