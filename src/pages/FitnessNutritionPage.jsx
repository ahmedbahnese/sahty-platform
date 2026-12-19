import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Activity, Apple, CalendarCheck, ChevronDown, Dumbbell,
  MessageCircleQuestion, Stethoscope, TriangleAlert,
} from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

const PROBLEMS = [
  {
    id: 'weight',
    label: 'زيادة أو نقص الوزن',
    nutrition: 'ابدأ بوجبات منتظمة فيها بروتين وخضار وألياف، وقلّل المشروبات المحلاة والأكل المصنّع تدريجيًا بدل الحرمان المفاجئ.',
    fitness: 'امشِ يوميًا وزد النشاط بالتدريج، وأضف تمارين مقاومة بسيطة مرتين أسبوعيًا إن كانت حالتك تسمح.',
  },
  {
    id: 'diabetes',
    label: 'السكر ومقاومة الإنسولين',
    nutrition: 'وزّع الكربوهيدرات على الوجبات، واختر الحبوب الكاملة والبقول والخضار، ولا تغيّر جرعة دواء أو نظامًا علاجيًا دون طبيبك.',
    fitness: 'المشي بعد الوجبات والنشاط المنتظم قد يساعدان، مع متابعة قياسات السكر وتعليمات الطبيب المعالج.',
  },
  {
    id: 'pressure',
    label: 'ضغط الدم والقلب',
    nutrition: 'قلّل الملح والأطعمة المصنّعة، وزد الخضار والفواكه والحبوب الكاملة ضمن خطة طبيبك وأدويتك.',
    fitness: 'نشاط هوائي معتدل بالتدريج بعد التأكد أنه مناسب لحالتك، وتوقف واطلب رعاية عاجلة عند ألم صدر أو ضيق نفس.',
  },
  {
    id: 'muscle',
    label: 'ضعف العضلات وقلة النشاط',
    nutrition: 'احرص على مصدر بروتين في كل وجبة وسعرات كافية، ولا تستخدم مكملات دون مراجعة طبيب أو صيدلي.',
    fitness: 'ابدأ بتمارين مقاومة خفيفة وتوازن، وزد الحمل ببطء مع إحماء وتبريد ومراعاة الألم أو الدوخة.',
  },
  {
    id: 'digestive',
    label: 'مشكلات الهضم',
    nutrition: 'كل ببطء، وزد الألياف والماء بالتدريج، ولاحظ الأطعمة التي تثير الأعراض دون حذف مجموعات غذائية كاملة بنفسك.',
    fitness: 'حركة خفيفة منتظمة بعد الأكل قد تكون أريح من الجلوس الطويل، مع مراجعة مختص عند استمرار الأعراض.',
  },
]

const FAQS = [
  {
    q: 'هل أحتاج مكملات غذائية؟',
    a: 'ليس بالضرورة. الغذاء المتوازن هو الأساس، والمكمل يحتاج سببًا واضحًا ومراجعة للأدوية والحالة الصحية مع طبيب أو صيدلي.',
  },
  {
    q: 'كم مرة أتمرن في الأسبوع؟',
    a: 'ابدأ بما تستطيع الاستمرار عليه وزد بالتدريج. الهدف العام للبالغين نشاط هوائي منتظم وتمارين تقوية عضلات، مع تعديله حسب العمر والحالة الصحية.',
  },
  {
    q: 'هل توجد حمية واحدة تناسب الجميع؟',
    a: 'لا. العمر والوزن والأمراض والأدوية والنشاط والهدف كلها تغيّر الخطة، ولذلك تحتاج الحالات الطبية متابعة مختص.',
  },
  {
    q: 'متى أراجع طبيب تغذية بدل النصائح العامة؟',
    a: 'عند وجود سكر أو ضغط أو مرض كلى أو كبد أو حمل أو اضطراب أكل أو نقص/زيادة وزن سريعة أو أعراض مستمرة.',
  },
]

export default function FitnessNutritionPage() {
  const { t } = useLanguage()
  const [problemId, setProblemId] = useState(PROBLEMS[0].id)
  const [openFaq, setOpenFaq] = useState(0)
  const problem = useMemo(
    () => PROBLEMS.find((item) => item.id === problemId) || PROBLEMS[0],
    [problemId],
  )

  return (
    <div className="mx-auto w-full max-w-6xl px-4 py-8" style={{ color: 'var(--text)' }}>
      <header className="mb-6 flex items-start gap-3">
        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl"
          style={{ background: 'var(--info-surface, var(--surface-2))', color: 'var(--brand)' }}>
          <Activity className="h-6 w-6" />
        </span>
        <div>
          <h1 className="text-2xl font-black sm:text-3xl">{t('برامج اللياقة والتغذية')}</h1>
          <p className="mt-1 text-sm leading-7" style={{ color: 'var(--text-muted)' }}>
            {t('إرشادات غذائية ونصائح لياقة وأسئلة وأجوبة فورية، مع توجيهك لمختص عند الحاجة.')}
          </p>
        </div>
      </header>

      <div className="mb-6 flex gap-3 rounded-3xl border p-4 text-sm leading-7"
        style={{ background: 'var(--warning-surface, var(--surface-2))', borderColor: 'var(--border)' }}>
        <TriangleAlert className="mt-1 h-5 w-5 shrink-0" style={{ color: 'var(--warning, var(--brand))' }} />
        <p>{t('هذه إرشادات عامة لا تغني عن استشارة طبيب تغذية، خاصة مع مرض مزمن أو حمل أو أدوية منتظمة.')}</p>
      </div>

      <section className="mb-6 rounded-3xl border p-5 shadow-sm"
        style={{ background: 'var(--surface)', borderColor: 'var(--border)' }}>
        <h2 className="mb-1 text-lg font-black">{t('نصائح حسب مشكلتك')}</h2>
        <p className="mb-4 text-sm" style={{ color: 'var(--text-muted)' }}>
          {t('اختر الأقرب لحالتك لعرض إرشادات عامة مناسبة.')}
        </p>
        <div className="flex flex-wrap gap-2">
          {PROBLEMS.map((item) => (
            <button key={item.id} type="button" onClick={() => setProblemId(item.id)}
              aria-pressed={problemId === item.id}
              className="min-h-11 rounded-full border px-4 py-2 text-sm font-bold transition active:scale-[0.98]"
              style={problemId === item.id
                ? { background: 'var(--brand)', borderColor: 'var(--brand)', color: 'var(--brand-contrast)' }
                : { background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text)' }}>
              {t(item.label)}
            </button>
          ))}
        </div>
        <div className="mt-5 grid gap-4 md:grid-cols-2">
          <article className="rounded-2xl border p-4" style={{ background: 'var(--surface-2)', borderColor: 'var(--border)' }}>
            <h3 className="mb-2 flex items-center gap-2 font-black">
              <Apple className="h-5 w-5" style={{ color: 'var(--brand)' }} /> {t('إرشادات غذائية')}
            </h3>
            <p className="text-sm leading-7" style={{ color: 'var(--text-muted)' }}>{t(problem.nutrition)}</p>
          </article>
          <article className="rounded-2xl border p-4" style={{ background: 'var(--surface-2)', borderColor: 'var(--border)' }}>
            <h3 className="mb-2 flex items-center gap-2 font-black">
              <Dumbbell className="h-5 w-5" style={{ color: 'var(--brand)' }} /> {t('نصائح لياقة')}
            </h3>
            <p className="text-sm leading-7" style={{ color: 'var(--text-muted)' }}>{t(problem.fitness)}</p>
          </article>
        </div>
      </section>

      <div className="grid gap-4 lg:grid-cols-[1.15fr_.85fr]">
        <section className="rounded-3xl border p-5 shadow-sm"
          style={{ background: 'var(--surface)', borderColor: 'var(--border)' }}>
          <h2 className="mb-4 flex items-center gap-2 text-lg font-black">
            <MessageCircleQuestion className="h-5 w-5" style={{ color: 'var(--brand)' }} />
            {t('أسئلة وأجوبة فورية')}
          </h2>
          <div className="space-y-2">
            {FAQS.map((faq, index) => (
              <div key={faq.q} className="overflow-hidden rounded-2xl border" style={{ borderColor: 'var(--border)' }}>
                <button type="button" onClick={() => setOpenFaq(openFaq === index ? -1 : index)}
                  aria-expanded={openFaq === index}
                  className="flex min-h-12 w-full items-center justify-between gap-3 px-4 py-3 text-start text-sm font-bold">
                  {t(faq.q)}
                  <ChevronDown className={`h-4 w-4 shrink-0 transition-transform ${openFaq === index ? 'rotate-180' : ''}`} />
                </button>
                {openFaq === index && (
                  <p className="border-t px-4 py-3 text-sm leading-7"
                    style={{ borderColor: 'var(--border)', color: 'var(--text-muted)' }}>{t(faq.a)}</p>
                )}
              </div>
            ))}
          </div>
          <Link to="/ai-assistant"
            className="mt-4 inline-flex min-h-11 items-center rounded-xl px-4 py-2 text-sm font-bold"
            style={{ background: 'var(--surface-2)', color: 'var(--brand)' }}>
            {t('اسأل المساعد الطبي')}
          </Link>
        </section>

        <section className="rounded-3xl border p-5 shadow-sm"
          style={{ background: 'var(--surface)', borderColor: 'var(--border)' }}>
          <h2 className="mb-2 flex items-center gap-2 text-lg font-black">
            <Stethoscope className="h-5 w-5" style={{ color: 'var(--brand)' }} />
            {t('توجيه لمختص')}
          </h2>
          <p className="text-sm leading-7" style={{ color: 'var(--text-muted)' }}>
            {t('لو عندك مرض مزمن أو هدف علاجي أو أعراض مستمرة، احجز مع طبيب تغذية بدل الاعتماد على النصائح العامة.')}
          </p>
          <Link to={'/doctors?specialization=' + encodeURIComponent('التغذية')}
            className="mt-4 flex min-h-12 items-center justify-center gap-2 rounded-2xl px-4 py-3 font-black transition active:scale-[0.99]"
            style={{ background: 'var(--brand)', color: 'var(--brand-contrast)' }}>
            <CalendarCheck className="h-5 w-5" />
            {t('احجز موعدًا مع أطباء التغذية')}
          </Link>
          <Link to="/doctors"
            className="mt-3 flex min-h-11 items-center justify-center rounded-2xl border px-4 py-2 text-sm font-bold"
            style={{ borderColor: 'var(--border)', color: 'var(--text)' }}>
            {t('تصفح كل الأطباء')}
          </Link>
        </section>
      </div>
    </div>
  )
}
