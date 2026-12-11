import { ScrollText, Mail } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

const SECTIONS = [
  {
    title: 'ما هي «صحتي»؟',
    paragraphs: [
      '«صحتي» منصة صحية مجانية تساعدك في البحث عن الأطباء والمستشفيات والصيدليات ومعامل التحاليل ومراكز الأشعة، وحجز المواعيد، وحفظ ملفك الطبي، واستخدام مساعد ذكاء اصطناعي وفحص الأعراض ومحادثة الصحة النفسية. باستخدامك المنصة فأنت توافق على هذه الشروط وعلى سياسة الخصوصية.',
    ],
  },
  {
    title: 'حسابك ومسؤوليتك عنه',
    paragraphs: [
      'أنت مسؤول عن صحة البيانات التي تسجّل بها، وعن الحفاظ على سرية كلمة مرورك وعدم مشاركتها مع أي شخص. أي نشاط يتم من حسابك يُعدّ صادرًا عنك، فإذا لاحظت استخدامًا غير مصرح به لحسابك راسلنا فورًا.',
      'بعض الحسابات المهنية (طبيب، مستشفى، صيدلية، معمل، مركز أشعة) تخضع لمراجعة واعتماد قبل تفعيل صلاحياتها المهنية، ويحق لنا رفض أو إيقاف أي حساب يقدّم بيانات غير صحيحة.',
    ],
  },
  {
    title: 'الحجوزات والطلبات',
    paragraphs: [
      'الحجز من خلال المنصة طلب موعد لدى مقدّم الخدمة، ويخضع لتأكيده وتوفره الفعلي. قد تتغير المواعيد أو تُلغى من مقدّم الخدمة، وسنحاول إشعارك بذلك داخل المنصة.',
      'الأسعار المعروضة (إن وُجدت) يحددها مقدّم الخدمة وقد تتغير، والدفع — إن طُلب — يتم وفق ما يعلنه مقدّم الخدمة. «صحتي» وسيط تنظيمي بينك وبين مقدّم الخدمة وليست طرفًا في العلاقة العلاجية.',
    ],
  },
  {
    title: 'المحتوى الطبي والذكاء الاصطناعي',
    paragraphs: [
      'المعلومات الصحية على المنصة، بما فيها ردود المساعد الذكي وفحص الأعراض ومحادثة الصحة النفسية، للتوعية والمساعدة العامة فقط، ولا تغني عن مراجعة الطبيب أو التشخيص أو العلاج. لا تعتمد عليها في الحالات الطارئة؛ عند الطوارئ اتصل بالإسعاف على 123.',
      'قرارك الطبي مسؤوليتك بالتشاور مع طبيبك، ولا تتحمل المنصة مسؤولية أي قرار يُتخذ اعتمادًا على محتوى عام أو رد آلي.',
    ],
  },
  {
    title: 'بيانات الدليل',
    paragraphs: [
      'بيانات المستشفيات والصيدليات والمعامل ومراكز الأشعة وبنوك الدم والأطباء جُمعت من مصادر علنية، وقد تتغير أرقام الهواتف أو المواعيد أو العناوين دون إشعارنا. نحرص على تحديثها، لكننا لا نضمن خلوّها من الخطأ، ويُنصح بالتأكد هاتفيًا قبل التوجه.',
    ],
  },
  {
    title: 'الاستخدام المقبول',
    paragraphs: [
      'يُحظر استخدام المنصة في أي نشاط مخالف للقانون، أو انتحال صفة الغير، أو إدخال بيانات مضللة، أو محاولة اختراق المنصة أو تعطيلها أو الوصول إلى بيانات مستخدمين آخرين. يحق لنا إيقاف أي حساب يخالف هذه الشروط.',
    ],
  },
  {
    title: 'إخلاء المسؤولية وحدودها',
    paragraphs: [
      'تُقدَّم المنصة «كما هي» مجانًا، وقد تتوقف مؤقتًا للصيانة أو لأسباب تقنية خارجة عن إرادتنا. لا نتحمل مسؤولية جودة الخدمة الطبية التي يقدمها الأطباء أو المنشآت المدرجة، فهي مسؤوليتهم المهنية والقانونية.',
    ],
  },
  {
    title: 'تغييرات هذه الشروط',
    paragraphs: [
      'إذا غيّرنا هذه الشروط، سننشر النسخة المحدّثة على هذه الصفحة مع تحديث تاريخ «آخر تحديث» بالأعلى، ويُعدّ استمرارك في استخدام المنصة بعد النشر قبولًا للنسخة الجديدة.',
    ],
  },
]

export default function TermsPage() {
  const { t } = useLanguage()
  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 to-indigo-100 px-4 py-16">
      <div className="mx-auto max-w-3xl w-full">
        <div className="rounded-2xl bg-white shadow-xl overflow-hidden">
          {/* رأس البطاقة */}
          <div className="bg-gradient-to-l from-blue-700 to-indigo-600 px-8 py-10 text-center text-white">
            <div className="mx-auto mb-4 flex h-20 w-20 items-center justify-center rounded-full bg-white/20">
              <ScrollText className="h-10 w-10" />
            </div>
            <h1 className="text-3xl font-bold">{t('شروط الاستخدام')}</h1>
            <p className="mt-2 text-blue-100 text-sm">{t('آخر تحديث: 11 ديسمبر 2026')}</p>
          </div>

          {/* محتوى الشروط */}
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
                {t('لأي سؤال عن هذه الشروط، راسلنا على:')}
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
