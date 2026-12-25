import { useEffect, useState } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import { Link } from 'react-router-dom'
import { Brain, Calendar, Video, Heart, Phone, ShieldCheck, ArrowLeft } from 'lucide-react'

export default function MentalHealthPage() {
  const { t } = useLanguage()
  const [psychCount, setPsychCount] = useState(null)

  useEffect(() => {
    let cancelled = false
    fetch('/api/doctors?specialization=' + encodeURIComponent('نفسية') + '&per_page=1')
      .then(r => r.ok ? r.json() : null)
      .then(data => { if (!cancelled && data) setPsychCount(data.total || 0) })
      .catch(() => {})
    return () => { cancelled = true }
  }, [])

  return (
    <div className="min-h-screen bg-gray-50 py-8">
      <div className="mx-auto max-w-5xl px-4 sm:px-6 lg:px-8">
        {/* شريط الطوارئ — ظاهر دائماً */}
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-red-200 bg-red-50 p-4 dark:border-red-900 dark:bg-red-950/40">
          <p className="text-sm font-bold text-red-800 dark:text-red-100">
            {t('في حالة طارئ نفسي أو خطر فوري — اتصل بالإسعاف')} <span dir="ltr" className="font-black">123</span> {t('أو بالشرطة')} <span dir="ltr" className="font-black">122</span>
          </p>
          <a href="tel:123" dir="ltr" className="flex items-center gap-2 rounded-xl bg-red-600 px-4 py-2 text-sm font-bold text-white">
            <Phone size={16} /> 123
          </a>
        </div>

        {/* البطل */}
        <header className="text-center">
          <div className="mx-auto mb-4 flex h-16 w-16 items-center justify-center rounded-full bg-violet-100 dark:bg-violet-950">
            <Brain className="h-8 w-8 text-violet-600 dark:text-violet-300" />
          </div>
          <h1 className="text-3xl font-black text-slate-900 dark:text-white sm:text-4xl">{t('الصحة النفسية')}</h1>
          <p className="mx-auto mt-3 max-w-2xl text-lg leading-8 text-slate-600 dark:text-slate-300">
            {t('صحتك النفسية مهمة زي صحتك الجسدية بالظبط. اختر الطريق المناسب لك: احجز مع طبيب نفسي حقيقي، أو تحدّث مع الطبيب النفسي الذكي في أي وقت.')}
          </p>
        </header>

        {/* المساران */}
        <div className="mt-10 grid gap-6 md:grid-cols-2">
          <Link to="/doctors?specialization=%D9%86%D9%81%D8%B3%D9%8A%D8%A9" className="group rounded-2xl border border-slate-200 bg-white p-7 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md dark:border-slate-700 dark:bg-slate-900">
            <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-xl bg-blue-600 text-white transition group-hover:scale-110">
              <Calendar className="h-6 w-6" />
            </div>
            <h2 className="text-xl font-bold text-slate-900 dark:text-white">{t('احجز مع طبيب نفسي حقيقي')}</h2>
            <p className="mt-2 leading-7 text-slate-600 dark:text-slate-300">
              {t('تشخيص وعلاج حقيقي — حضورياً في العيادة أو عن بُعد بغرفة فيديو.')}
              {psychCount !== null && (
                <>{' '}{t('يوجد حالياً {count} {label} في الدليل{suffix}.', { count: psychCount, label: psychCount === 1 ? t('طبيب نفسي') : t('أطباء نفسيين'), suffix: psychCount <= 1 ? t(' — ونعمل على إضافة المزيد') : '' })}</>
              )}
            </p>
            <p className="mt-4 flex items-center gap-1 text-sm font-bold text-blue-600">
              {t('عرض الأطباء النفسيين')} <ArrowLeft size={16} />
            </p>
          </Link>

          <Link to="/mental-health/chat" className="group rounded-2xl border border-violet-200 bg-gradient-to-b from-violet-50 to-white p-7 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md dark:border-violet-900 dark:from-violet-950/40 dark:to-slate-900">
            <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-xl bg-violet-600 text-white transition group-hover:scale-110">
              <Heart className="h-6 w-6" />
            </div>
            <h2 className="text-xl font-bold text-slate-900 dark:text-white">{t('تحدّث مع الطبيب النفسي الذكي')}</h2>
            <p className="mt-2 leading-7 text-slate-600 dark:text-slate-300">
              {t('دعم نفسي أولي في أي وقت — استماع بلا أحكام وأدوات عملية للتعامل مع الضيق، وعند الحاجة يحوّلك لطبيب نفسي حقيقي.')}
            </p>
            <p className="mt-4 flex items-center gap-1 text-sm font-bold text-violet-600">
              {t('ابدأ المحادثة')} <ArrowLeft size={16} />
            </p>
          </Link>
        </div>

        {/* كيف يعمل */}
        <section className="mt-10 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-700 dark:bg-slate-900">
          <h2 className="text-lg font-bold text-slate-900 dark:text-white">{t('كيف يعمل؟')}</h2>
          <ol className="mt-4 grid gap-4 text-sm leading-7 text-slate-600 sm:grid-cols-3 dark:text-slate-300">
            <li className="rounded-xl bg-slate-50 p-4 dark:bg-slate-800">
              <span className="font-black text-violet-600">1 —</span> {t('اختر المسار: حجز طبيب حقيقي أو شات الدعم الذكي.')}
            </li>
            <li className="rounded-xl bg-slate-50 p-4 dark:bg-slate-800">
              <span className="font-black text-violet-600">2 —</span> {t('في الشات، احكِ ما تشعر به بحرية؛ لا تُحفظ محادثاتك إلا لو فعّلت الحفظ بموافقتك.')}
            </li>
            <li className="rounded-xl bg-slate-50 p-4 dark:bg-slate-800">
              <span className="font-black text-violet-600">3 —</span> {t('عند الحاجة، يحوّلك الشات لحجز موعد حضوري أو عن بُعد مع طبيب نفسي.')}
            </li>
          </ol>
        </section>

        {/* ملاحظات */}
        <section className="mt-6 space-y-3 text-sm leading-7 text-slate-500 dark:text-slate-400">
          <p className="flex items-start gap-2 rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-700 dark:bg-slate-900">
            <ShieldCheck size={18} className="mt-1 shrink-0 text-emerald-600" />
            {t('سرية تامة: محادثات الدعم النفسي لا تُحفظ افتراضياً ولا تُضاف إلى ملفك الطبي؛ الحفظ اختياري بموافقتك ويمكنك حذفه أي وقت.')}
          </p>
          <p className="flex items-start gap-2 rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-700 dark:bg-slate-900">
            <Video size={18} className="mt-1 shrink-0 text-blue-600" />
            {t('الاستشارة عن بُعد تتم بغرفة فيديو آمنة، ويؤكد الطبيب الموعد قبلها.')}
          </p>
          <p className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-amber-800 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-100">
            {t('هذا القسم دعم أولي فقط ولا يغني عن تشخيص وعلاج طبيب نفسي حقيقي.')}
          </p>
        </section>
      </div>
    </div>
  )
}
