import { createContext, useCallback, useContext, useEffect, useState } from 'react'

// لغة الواجهة: عربي (افتراضي، RTL) أو إنجليزي (LTR).
// الاختيار يتحفظ في localStorage ويثبت بعد إعادة التحميل.
// الترجمة بقاموس مفتاحه النص العربي نفسه: t('الأطباء') ترجع النص
// الإنجليزي عند اختيار الإنجليزية، وترجع النص كما هو إن لم توجد ترجمة
// (أسماء الأطباء والمنشآت والبيانات الحقيقية لا تُترجم أبدًا).
const LanguageContext = createContext({ lang: 'ar', setLang: () => {}, t: (s) => s })

// القاموس الإنجليزي كبير ولا يحتاجه الوضع العربي الافتراضي، فيُحمَّل
// كجزء منفصل عند اختيار الإنجليزية فقط (سرعة الفتح على الهاتف).
let EN = {}
let enLoading = null
function loadEnglishDictionary(onReady) {
  if (Object.keys(EN).length) { onReady?.(); return Promise.resolve(EN) }
  if (!enLoading) {
    enLoading = import('./enDictionary').then((mod) => {
      EN = mod.EN || {}
      return EN
    }).catch(() => EN)
  }
  return enLoading.then((dict) => { onReady?.(); return dict })
}

export function LanguageProvider({ children }) {
  const [dictionaryReady, setDictionaryReady] = useState(0)
  const [lang, setLangState] = useState(() => {
    try {
      return localStorage.getItem('sahty-lang') === 'en' ? 'en' : 'ar'
    } catch {
      return 'ar'
    }
  })

  useEffect(() => {
    if (lang === 'en') loadEnglishDictionary(() => setDictionaryReady((v) => v + 1))
  }, [lang])

  useEffect(() => {
    document.documentElement.lang = lang
    document.documentElement.dir = lang === 'en' ? 'ltr' : 'rtl'
    try {
      localStorage.setItem('sahty-lang', lang)
    } catch {
      // التخزين المحلي قد يكون معطّلًا — اللغة تعمل للجلسة الحالية فقط
    }
  }, [lang])

  const setLang = useCallback((next) => {
    setLangState(next === 'en' ? 'en' : 'ar')
  }, [])

  const t = useCallback(
    (text, vars) => {
      let out = lang === 'en' ? EN[text] || text : text
      if (vars) {
        for (const [k, v] of Object.entries(vars)) {
          out = out.split(`{${k}}`).join(String(v))
        }
      }
      return out
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [lang, dictionaryReady],
  )

  return (
    <LanguageContext.Provider value={{ lang, setLang, t }}>
      {children}
    </LanguageContext.Provider>
  )
}

export function useLanguage() {
  return useContext(LanguageContext)
}

// مترجم بلغة محددة مستقلة عن لغة الواجهة (التقرير الشامل: يختار
// المستخدم عربي/English للتقرير وحده دون تغيير لغة الموقع).
// يحمّل قاموس الإنجليزية عند الحاجة فقط ويرجع دالة t بنفس التوقيع.
export async function loadTranslator(lang) {
  if (lang === 'en') await loadEnglishDictionary()
  return (text, vars) => {
    let out = lang === 'en' ? EN[text] || text : text
    if (vars) {
      for (const [k, v] of Object.entries(vars)) {
        out = out.split(`{${k}}`).join(String(v))
      }
    }
    return out
  }
}

// ترجمة خارج المكونات (رسائل أخطاء/تنبيهات في ملفات lib وcontexts):
// تقرأ اللغة المحفوظة وتستخدم نفس القاموس.
export function translateText(text, vars) {
  let lang = 'ar'
  try {
    lang = localStorage.getItem('sahty-lang') === 'en' ? 'en' : 'ar'
  } catch {
    lang = 'ar'
  }
  let out = lang === 'en' ? EN[text] || text : text
  if (vars) {
    for (const [k, v] of Object.entries(vars)) {
      out = out.split(`{${k}}`).join(String(v))
    }
  }
  return out
}
