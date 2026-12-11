import { ShieldCheck, Mail } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

const SECTIONS = [
  {
    title: 'ما هي «صحتي»؟',
    paragraphs: [
      '«صحتي» منصة صحية مجانية تساعدك في البحث عن الأطباء والمستشفيات والصيدليات ومعامل التحاليل ومراكز الأشعة، وحجز المواعيد، وحفظ ملفك الطبي، واستخدام مساعد ذكاء اصطناعي وفحص الأعراض ومحادثة الصحة النفسية. توضّح هذه الصفحة بلغة بسيطة ما البيانات التي نجمعها وكيف نستخدمها.',
    ],
  },
  {
    title: 'البيانات التي نجمعها',
    paragraphs: [
      'بيانات الحساب: عند إنشاء حساب نحفظ اسمك وبريدك الإلكتروني، وما تضيفه بنفسك مثل رقم الهاتف وتاريخ الميلاد والنوع إن أدخلتها.',
      'تسجيل الدخول بجوجل: إذا سجّلت الدخول بحساب جوجل، نستلم من جوجل اسمك وبريدك الإلكتروني وصورة حسابك، ونستخدمها فقط لإنشاء حسابك على «صحتي» وتسجيل دخولك. لا نطّلع على كلمة مرور جوجل ولا على بريدك أو ملفاتك.',
      'الملف الطبي: المعلومات الصحية التي تضيفها بنفسك إلى ملفك الطبي، مثل الحالات والأدوية والتقارير التي ترفعها.',
      'الحجوزات والطلبات: بيانات المواعيد والاستشارات وطلبات التحاليل والأشعة والأدوية التي تتم من خلال المنصة، حتى نتمكن من تنفيذها ومتابعتها مع مقدّم الخدمة المعني.',
    ],
  },
  {
    title: 'كيف نستخدم بياناتك',
    paragraphs: [
      'نستخدم بياناتك لتشغيل حسابك، وإتمام الحجوزات والطلبات، وعرض ملفك الطبي لك، وتحسين خدمات المنصة. لا نبيع بياناتك الشخصية لأي جهة، ولا نستخدمها في الإعلانات.',
    ],
  },
  {
    title: 'الذكاء الاصطناعي',
    paragraphs: [
      'عند استخدام المساعد الذكي أو فحص الأعراض أو محادثة الصحة النفسية أو تحليل تقرير طبي، تُرسَل رسائلك أو التقرير الذي ترفعه إلى مزوّدي خدمة ذكاء اصطناعي خارجيين لمعالجتها وتوليد الرد. لا تُرسَل هذه البيانات إلا عند استخدامك لهذه المزايا، ولا تُحفَظ في ملفك الطبي إلا إذا وافقت أنت على إضافتها. ردود الذكاء الاصطناعي للمساعدة والمعلومات العامة، ولا تغني عن مراجعة الطبيب.',
    ],
  },
  {
    title: 'ملفات تعريف الارتباط والتخزين المحلي',
    paragraphs: [
      'نستخدم ملفات تعريف ارتباط وتخزينًا محليًا في متصفحك لإبقائك مسجّل الدخول وحفظ تفضيلاتك مثل المظهر. لا نستخدمها لتتبّعك خارج المنصة أو لعرض إعلانات.',
    ],
  },
  {
    title: 'أين تُحفظ البيانات',
    paragraphs: [
      'تُحفظ بيانات المنصة في قاعدة بيانات لدى خدمة Supabase في منطقة فرانكفورت بأوروبا. ونقصر الوصول إلى بياناتك على ما يلزم لتشغيل الخدمة، مثل مقدّم الخدمة الذي تحجز لديه أو تطلب منه خدمة.',
    ],
  },
  {
    title: 'حقوقك',
    paragraphs: [
      'يمكنك في أي وقت طلب الاطّلاع على بياناتك أو تصحيحها أو حذف حسابك وبياناتك نهائيًا، وذلك بمراسلتنا على البريد الإلكتروني saheaty@gmail.com من البريد المسجّل في حسابك، وسننفّذ طلبك بعد التحقق من هويتك.',
    ],
  },
  {
    title: 'تغييرات هذه السياسة',
    paragraphs: [
      'إذا غيّرنا هذه السياسة، سننشر النسخة المحدّثة على هذه الصفحة مع تحديث تاريخ «آخر تحديث» بالأعلى، ويُعدّ استمرارك في استخدام المنصة بعد النشر قبولًا للنسخة الجديدة.',
    ],
  },
]

export default function PrivacyPage() {
  const { t } = useLanguage()
  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 to-indigo-100 px-4 py-16">
      <div className="mx-auto max-w-3xl w-full">
        <div className="rounded-2xl bg-white shadow-xl overflow-hidden">
          {/* رأس البطاقة */}
          <div className="bg-gradient-to-l from-blue-700 to-indigo-600 px-8 py-10 text-center text-white">
            <div className="mx-auto mb-4 flex h-20 w-20 items-center justify-center rounded-full bg-white/20">
              <ShieldCheck className="h-10 w-10" />
            </div>
            <h1 className="text-3xl font-bold">{t('سياسة الخصوصية')}</h1>
            <p className="mt-2 text-blue-100 text-sm">{t('آخر تحديث: 11 ديسمبر 2026')}</p>
          </div>

          {/* محتوى السياسة */}
          <div className="px-6 py-8 sm:px-10 space-y-8">
            {SECTIONS.map((section) => (
              <section key={section.title} className="space-y-3">
                <h2 className="text-xl font-bold text-gray-900">{t(section.title)}</h2>
                {section.paragraphs.map((paragraph) => (
                  <p key={paragraph.slice(0, 40)} className="text-gray-700 leading-8">
                    {t(paragraph)}
                  </p>
                ))}
              </section>
            ))}

            <section className="space-y-3 border-t border-gray-100 pt-6">
              <h2 className="text-xl font-bold text-gray-900">{t('تواصل معنا')}</h2>
              <p className="text-gray-700 leading-8">
                {t('لأي سؤال عن هذه السياسة أو عن بياناتك، راسلنا على:')}
              </p>
              <a
                href="mailto:saheaty@gmail.com"
                className="inline-flex items-center gap-2 text-blue-700 font-semibold hover:text-blue-900 transition-colors"
                dir="ltr"
              >
                <Mail className="h-5 w-5" />
                saheaty@gmail.com
              </a>
            </section>
          </div>
        </div>
      </div>
    </div>
  )
}
