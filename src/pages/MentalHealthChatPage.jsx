import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Bot, Send, Heart, AlertTriangle, Calendar, Video, Phone, Loader2, ShieldAlert, RotateCcw } from 'lucide-react'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'
import { buildConversationHistory } from '../lib/conversationContext'

// لا يظهر أي عدّاد للحصة في هذه الصفحة (قرار المنتج): عند نفاد الحصة
// يعرض الشات نص الخطأ 429 كما يصل من الخادم — وفيه وقت التجدد صراحةً.

function ReferralCard() {
  const { t } = useLanguage()
  return (
    <div className="mt-3 rounded-xl border border-violet-200 bg-violet-50 p-4 dark:border-violet-900 dark:bg-violet-950/40">
      <p className="font-bold text-violet-900 dark:text-violet-100">{t('يستحسن فحصك عند طبيب نفسي حقيقي')}</p>
      <p className="mt-1 text-sm text-violet-700 dark:text-violet-200">{t('احجز موعداً حضورياً أو استشارة عن بُعد بغرفة فيديو.')}</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Link to="/doctors?specialization=%D8%B7%D8%A8%20%D9%86%D9%81%D8%B3%D9%8A" className="flex items-center gap-1.5 rounded-xl bg-violet-600 px-4 py-2 text-sm font-bold text-white">
          <Calendar size={16} /> {t('احجز موعد حضوري')}
        </Link>
        <Link to="/consultations" className="flex items-center gap-1.5 rounded-xl bg-white px-4 py-2 text-sm font-bold text-violet-700 border border-violet-300 dark:bg-slate-900 dark:text-violet-200">
          <Video size={16} /> {t('احجز عن بعد')}
        </Link>
      </div>
    </div>
  )
}

function CrisisCard() {
  const { t } = useLanguage()
  return (
    <div className="mt-3 rounded-xl border border-red-300 bg-red-50 p-4 dark:border-red-800 dark:bg-red-950/50">
      <p className="flex items-center gap-2 font-bold text-red-800 dark:text-red-100">
        <AlertTriangle size={18} /> {t('لو تشعر أنك قد تؤذي نفسك الآن — تواصل فوراً')}
      </p>
      <p className="mt-2 text-sm leading-6 text-red-700 dark:text-red-200">
        {t('اتصل بالإسعاف')} <a href="tel:123" dir="ltr" className="font-black underline">123</a> {t('أو بالشرطة')} <a href="tel:122" dir="ltr" className="font-black underline">122</a>{t('، أو تواصل حالاً مع شخص تثق به ولا تبقَ وحدك.')}
      </p>
      <ReferralCard />
    </div>
  )
}

export default function MentalHealthChatPage() {
  const { t } = useLanguage()
  const { token, isAuthenticated } = useAuth()
  const navigate = useNavigate()
  const [messages, setMessages] = useState([
    {
      id: 1, type: 'bot',
      content: t('أهلاً بك، أنا هنا أسمعك بدون أحكام. احكِ لي ما تشعر به — قلق، حزن، توتر، صعوبة في النوم — وسأساعدك خطوة بخطوة. ولو احتجت طبيباً حقيقياً، سأحوّلك إليه.'),
      contextExclude: true,
      timestamp: new Date().toISOString(),
    },
  ])
  const [inputMessage, setInputMessage] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const messagesEndRef = useRef(null)

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const startNewConversation = () => {
    setMessages([{
      id: Date.now(), type: 'bot',
      content: t('أهلاً بك، أنا هنا أسمعك بدون أحكام. احكِ لي ما تشعر به — قلق، حزن، توتر، صعوبة في النوم — وسأساعدك خطوة بخطوة. ولو احتجت طبيباً حقيقياً، سأحوّلك إليه.'),
      contextExclude: true,
      timestamp: new Date().toISOString(),
    }])
    setInputMessage('')
  }

  const pushBot = (content, extra = {}) => {
    setMessages(prev => [...prev, {
      id: Date.now() + Math.random(), type: 'bot', content,
      timestamp: new Date().toISOString(), ...extra,
    }])
  }

  const handleSendMessage = async () => {
    if (!inputMessage.trim() || isLoading) return
    if (!isAuthenticated) { navigate('/login'); return }
    const userMessage = {
      id: Date.now(), type: 'user', content: inputMessage,
      timestamp: new Date().toISOString(),
    }
    setMessages(prev => [...prev, userMessage])
    const text = inputMessage
    setInputMessage('')
    setIsLoading(true)
    try {
      const history = buildConversationHistory(messages)
      const response = await fetch('/api/ai/mental-chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${token || localStorage.getItem('token')}`,
        },
        body: JSON.stringify({ message: text, history }),
      })
      const data = await response.json()
      if (response.status === 401) {
        pushBot(t('سجّل دخولك أولاً لمتابعة المحادثة.'), { contextExclude: true })
      } else if (data.code === 'ai_daily_limit') {
        // نص الخطأ كما يصل من الخادم — فيه وقت التجدد صراحةً.
        // (دفاعياً: لو وصل كمصفوفة من نشر قديم، حوّله لنص.)
        const errText = Array.isArray(data.error) ? data.error.join(' ') : data.error
        pushBot(errText || t('وصلت إلى الحد اليومي، حاول غداً.'), { limitHit: true, contextExclude: true })
      } else if (data.success) {
        pushBot(data.response || t('عذراً، لم أتمكن من الرد. حاول مرة أخرى.'), {
          crisis: !!data.crisis_detected,
          referral: !!data.referral_suggested,
        })
      } else {
        pushBot(data.error || t('عذراً، حدث خطأ. حاول مرة أخرى.'), { contextExclude: true })
      }
    } catch {
      pushBot(t('عذراً، حدث خطأ في الاتصال. حاول مرة أخرى.'), { contextExclude: true })
    } finally {
      setIsLoading(false)
    }
  }

  const handleKeyPress = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSendMessage()
    }
  }

  return (
    <div className="min-h-screen bg-gray-50 py-8">
      <div className="mx-auto max-w-3xl px-4 sm:px-6">
        {/* شريط الأزمة — ظاهر دائماً */}
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-red-200 bg-red-50 p-4 dark:border-red-900 dark:bg-red-950/40">
          <p className="flex items-start gap-2 text-sm font-bold text-red-800 dark:text-red-100">
            <ShieldAlert size={18} className="mt-0.5 shrink-0" />
            <span>{t('هذا الدعم أولي ولا يغني عن تشخيص وعلاج طبيب نفسي حقيقي — في حالة الطوارئ اتصل بـ')} <span dir="ltr">123</span></span>
          </p>
          <a href="tel:123" dir="ltr" className="flex items-center gap-2 rounded-xl bg-red-600 px-4 py-2 text-sm font-bold text-white">
            <Phone size={16} /> 123
          </a>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white shadow-sm dark:border-slate-700 dark:bg-slate-900">
          {/* الرأس */}
          <div className="flex items-center justify-between gap-3 border-b border-slate-100 p-5 dark:border-slate-800">
            <div className="flex items-center gap-3">
              <div className="flex h-11 w-11 items-center justify-center rounded-full bg-violet-100 dark:bg-violet-950">
                <Bot className="h-6 w-6 text-violet-600 dark:text-violet-300" />
              </div>
              <div>
                <h1 className="font-bold text-slate-900 dark:text-white">{t('الطبيب النفسي الذكي')}</h1>
                <p className="text-xs text-slate-500">{t('دعم نفسي أولي — استماع بلا أحكام، في أي وقت')}</p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button type="button" onClick={startNewConversation} disabled={isLoading}
                className="flex min-h-11 items-center gap-1.5 rounded-xl border border-violet-200 px-3 py-2 text-xs font-bold text-violet-700 hover:bg-violet-50 disabled:opacity-40 dark:text-violet-200">
                <RotateCcw size={14} /> {t('محادثة جديدة')}
              </button>
              <Link to="/mental-health" className="flex min-h-11 items-center gap-1.5 rounded-xl border border-violet-200 px-3 py-2 text-xs font-bold text-violet-700 hover:bg-violet-50 dark:text-violet-200">
                <Heart size={14} /> {t('احجز مع طبيب نفسي')}
              </Link>
            </div>
          </div>

          {/* الرسائل */}
          <div className="h-[26rem] overflow-y-auto bg-slate-50 p-4 dark:bg-slate-950/40">
            <div className="space-y-4">
              {messages.map((message) => (
                <div key={message.id} className={`flex ${message.type === 'user' ? 'justify-end' : 'justify-start'}`}>
                  <div className={`max-w-[85%] px-4 py-3 rounded-2xl ${
                    message.type === 'user'
                      ? 'bg-violet-600 text-white'
                      : message.limitHit
                        ? 'bg-amber-50 text-amber-900 border border-amber-200 dark:bg-amber-950/40 dark:text-amber-100 dark:border-amber-800'
                        : 'bg-white text-slate-800 border border-slate-200 dark:bg-slate-900 dark:text-slate-100 dark:border-slate-700'
                  }`}>
                    <div className="whitespace-pre-wrap text-sm leading-7">{message.type === 'bot' ? t(message.content) : message.content}</div>
                    {message.crisis && <CrisisCard />}
                    {!message.crisis && message.referral && <ReferralCard />}
                    <div className="mt-1 text-[11px] opacity-60">
                      {new Date(message.timestamp).toLocaleTimeString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn')}
                    </div>
                  </div>
                </div>
              ))}
              {isLoading && (
                <div className="flex justify-start">
                  <div className="bg-white text-slate-800 border border-slate-200 px-4 py-3 rounded-2xl dark:bg-slate-900 dark:text-slate-100">
                    <div className="flex items-center gap-2 text-sm">
                      <Loader2 className="h-4 w-4 animate-spin text-violet-600" />
                      <span>{t('جاري الكتابة...')}</span>
                    </div>
                  </div>
                </div>
              )}
              <div ref={messagesEndRef} />
            </div>
          </div>

          {/* الإدخال */}
          <div className="border-t border-slate-100 p-4 dark:border-slate-800">
            <div className="flex gap-2">
              <input
                value={inputMessage}
                onChange={(e) => setInputMessage(e.target.value)}
                onKeyPress={handleKeyPress}
                placeholder={t('احكِ ما تشعر به هنا...')}
                disabled={isLoading}
                className="min-w-0 flex-1 rounded-xl border border-slate-200 px-4 py-3 text-sm outline-none focus:ring-2 focus:ring-violet-300 dark:bg-slate-800 dark:border-slate-700 dark:text-white"
              />
              <button
                onClick={handleSendMessage}
                disabled={isLoading || !inputMessage.trim()}
                className="flex items-center gap-2 rounded-xl bg-violet-600 px-5 py-3 text-sm font-bold text-white hover:bg-violet-700 disabled:opacity-50"
              >
                <Send size={16} />
                {t('إرسال')}
              </button>
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              {['أشعر بالقلق', 'لا أستطيع النوم', 'أشعر بالحزن', 'أريد التحدث مع أحد'].map((chip) => (
                <button
                  key={chip}
                  onClick={() => setInputMessage(chip)}
                  className="rounded-full bg-slate-100 px-3 py-1.5 text-xs text-slate-600 hover:bg-violet-100 hover:text-violet-700 dark:bg-slate-800 dark:text-slate-300"
                >
                  {t(chip)}
                </button>
              ))}
            </div>
            <p className="mt-3 text-xs leading-5 text-slate-400">
              {t('محادثتك خاصة ولا تُحفظ على الخادم. هذا الدعم أولي ولا يغني عن تشخيص وعلاج طبيب نفسي حقيقي.')}
            </p>
          </div>
        </div>
      </div>
    </div>
  )
}
