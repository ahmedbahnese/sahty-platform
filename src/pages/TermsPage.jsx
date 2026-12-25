import { useEffect, useState } from 'react'
import { ScrollText, Mail } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import SECTIONS from '../lib/termsSections.json'
import { fetchCurrentTerms } from '../lib/terms'

export default function TermsPage() {
  const { t } = useLanguage()
  const [terms, setTerms] = useState(null)
  useEffect(() => {
    fetchCurrentTerms().then(setTerms).catch(() => setTerms(null))
  }, [])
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
            <p className="mt-2 text-blue-100 text-sm">{t('آخر تحديث: 26 ديسمبر 2026')}</p>
            {terms?.version && (
              <p className="mt-1 text-blue-100 text-sm">
                {t('نسخة الشروط الحالية:')} <span dir="ltr">{terms.version}</span>
              </p>
            )}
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
