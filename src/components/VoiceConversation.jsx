import { useEffect, useRef, useState } from 'react'
import { AudioLines, Check, ChevronLeft, MicOff, Settings, Square, X } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import {
  voiceProvider, spokenSummary, isBargeIn, VOICE_ERROR_MESSAGES,
} from '../lib/voiceProvider'
import { Link } from 'react-router-dom'
import {
  assistantVoiceAutoplay, assistantVoiceGender, assistantVoiceSpeed,
  saveVoicePreference, setAssistantVoiceAutoplay, voiceSampleText,
} from './SpeakReplyButton'

// محادثة صوتية مجانية داخل المساعد (مرحلة 3): استماع مستمر،
// رد منطوق مختصر (أهم 3 نقاط، ≤40 كلمة)، مقاطعة فورية، ثم عودة
// للاستماع. كل الصوت عبر طبقة VoiceProvider وحدها.
// onSend(text) يجب أن يرجع نص الرد الكامل (أو {text}) لينطقه.

export default function VoiceConversation({ onSend, accent = 'blue', compact = false }) {
  const { t } = useLanguage()
  const [state, setState] = useState('idle') // idle|listening|thinking|speaking|error
  const [error, setError] = useState('')
  const [speakError, setSpeakError] = useState('')
  const [menu, setMenu] = useState(null) // null|'main'|'voice'
  const [autoplay, setAutoplay] = useState(assistantVoiceAutoplay)
  const [gender, setGender] = useState(assistantVoiceGender)

  const activeRef = useRef(false)
  const listenerRef = useRef(null)
  const speakerRef = useRef(null)
  const spokenNowRef = useRef('')
  const stateRef = useRef('idle')
  const busyRef = useRef(false)
  const pressTimerRef = useRef(null)
  const longPressedRef = useRef(false)
  const wrapRef = useRef(null)
  stateRef.current = state

  const accentBtn = accent === 'violet'
    ? 'bg-violet-600 hover:bg-violet-700' : 'bg-blue-600 hover:bg-blue-700'

  const stopListener = () => {
    listenerRef.current?.stop()
    listenerRef.current = null
  }
  const stopSpeaker = () => {
    const speaker = speakerRef.current
    speakerRef.current = null
    spokenNowRef.current = ''
    speaker?.interrupt()
  }

  const failToWriting = (code) => {
    const message = VOICE_ERROR_MESSAGES[code]
      || t('تعذرت المحادثة الصوتية حالياً. اكتب رسالتك نصاً.')
    if (!message) return
    activeRef.current = false
    stopListener()
    stopSpeaker()
    setError(t(message))
    setState('error')
  }

  const startListening = () => {
    if (!activeRef.current) return
    setState('listening')
    stopListener()
    listenerRef.current = voiceProvider.listen({
      onInterim: (text) => {
        // مقاطعة أثناء النطق: كلام جديد ليس صدى صوت المساعد.
        if (stateRef.current === 'speaking') {
          if (isBargeIn(text, spokenNowRef.current)) {
            stopSpeaker()
            setState('listening')
          }
          return
        }
      },
      onFinal: (text) => {
        if (stateRef.current === 'speaking'
            && !isBargeIn(text, spokenNowRef.current)) return
        stopSpeaker()
        void handleUtterance(text)
      },
      onError: failToWriting,
      onInterrupted: () => {
        // سطح آخر أخذ الميكروفون: أقفل هذه الجلسة بدل لخبطة جلستين.
        activeRef.current = false
        listenerRef.current = null
        stopSpeaker()
        setState('idle')
      },
    })
  }

  const speakReply = (reply) => {
    const { spoken } = spokenSummary(reply)
    if (!spoken || !assistantVoiceAutoplay()) {
      startListening()
      return
    }
    setSpeakError('')
    setState('speaking')
    const controller = voiceProvider.speak(spoken, {
      gender: assistantVoiceGender(), speed: assistantVoiceSpeed(),
      onSentence: (sentence) => { spokenNowRef.current = sentence },
      onDone: () => {
        spokenNowRef.current = ''
        if (activeRef.current) startListening()
      },
      onError: () => {
        // لا صمت بلا تفسير: الرد مكتوب، ونقول ليه مفيش صوت.
        setSpeakError(t('المتصفح منع نطق الرد. الرد مكتوب تحت، واضغط زر التشغيل لسماعه.'))
        if (activeRef.current) startListening()
      },
      onInterrupted: () => {
        // صوت آخر أخذ القفل من بره الجلسة: لا نكمل استماعاً فوقه.
        // مقاطعتنا الداخلية تمسح speakerRef قبل الإيقاف فلا تصل هنا.
        if (speakerRef.current !== controller) return
        speakerRef.current = null
        spokenNowRef.current = ''
        activeRef.current = false
        stopListener()
        setState('idle')
      },
    })
    speakerRef.current = controller
    // الاستماع يبقى مفتوحاً أثناء النطق لالتقاط المقاطعة،
    // مع تجاهل صدى صوت الجهاز (isBargeIn).
    if (!listenerRef.current) startListeningKeepSpeaking()
  }

  const startListeningKeepSpeaking = () => {
    listenerRef.current = voiceProvider.listen({
      onInterim: (text) => {
        if (isBargeIn(text, spokenNowRef.current)) {
          stopSpeaker()
          setState('listening')
        }
      },
      onFinal: (text) => {
        if (!isBargeIn(text, spokenNowRef.current)) return
        stopSpeaker()
        void handleUtterance(text)
      },
      onError: () => { /* مقاطعة اختيارية — النطق يكمل */ },
      onInterrupted: () => {
        activeRef.current = false
        listenerRef.current = null
        stopSpeaker()
        setState('idle')
      },
    })
  }

  const handleUtterance = async (text) => {
    if (!text.trim() || !activeRef.current || busyRef.current) return
    busyRef.current = true
    setState('thinking')
    try {
      const result = await onSend(text.trim())
      const reply = typeof result === 'string' ? result : result?.text || ''
      if (!activeRef.current) return
      if (reply) speakReply(reply)
      else startListening()
    } catch {
      if (activeRef.current) startListening()
    } finally {
      busyRef.current = false
    }
  }

  const start = () => {
    setError('')
    setSpeakError('')
    // الكلام المنطوق لا يدخل خانة الكتابة أبداً: نفصل التركيز عنها،
    // ونوقف أي صوت آخر قبل فتح الميكروفون.
    try { document.activeElement?.blur?.() } catch { /* اختياري */ }
    voiceProvider.stopAllAudio()
    // تجهيز النطق داخل ضغطة المستخدم حتى لا يمنعه الهاتف لاحقاً.
    voiceProvider.prime()
    if (!voiceProvider.supported) {
      failToWriting('unsupported')
      return
    }
    activeRef.current = true
    startListening()
  }

  const stopAll = () => {
    activeRef.current = false
    stopListener()
    stopSpeaker()
    setState('idle')
  }



  // ضغطة قصيرة: بدء/إيقاف. ضغطة مطولة: خيارات الرد التلقائي
  // وتغيير الصوت — من غير ما تبدأ أو توقف المكالمة.
  const clearPress = () => {
    if (pressTimerRef.current) clearTimeout(pressTimerRef.current)
    pressTimerRef.current = null
  }
  const onPointerDown = () => {
    longPressedRef.current = false
    clearPress()
    pressTimerRef.current = setTimeout(() => {
      longPressedRef.current = true
      setAutoplay(assistantVoiceAutoplay())
      setGender(assistantVoiceGender())
      setMenu('main')
      try { navigator.vibrate?.(15) } catch { /* اختياري */ }
    }, 500)
  }
  const toggle = () => {
    if (longPressedRef.current) { longPressedRef.current = false; return }
    if (menu) { setMenu(null); return }
    if (active) stopAll(); else start()
  }
  const toggleAutoplay = () => {
    const next = !autoplay
    setAutoplay(next)
    setAssistantVoiceAutoplay(next)
    if (!next) stopSpeaker()
  }
  const changeGender = (next) => {
    setGender(next)
    saveVoicePreference(next, assistantVoiceSpeed())
    if (!activeRef.current) {
      voiceProvider.prime()
      voiceProvider.speak(voiceSampleText(),
        { gender: next, speed: assistantVoiceSpeed() })
    }
    setMenu(null)
  }

  useEffect(() => {
    if (!menu) return undefined
    const close = (e) => {
      if (!wrapRef.current?.contains(e.target)) setMenu(null)
    }
    const esc = (e) => { if (e.key === 'Escape') setMenu(null) }
    document.addEventListener('pointerdown', close)
    document.addEventListener('keydown', esc)
    return () => {
      document.removeEventListener('pointerdown', close)
      document.removeEventListener('keydown', esc)
    }
  }, [menu])

  useEffect(() => () => {
    clearPress()
    activeRef.current = false
    listenerRef.current?.stop()
    speakerRef.current?.interrupt()
  }, [])

  const active = state === 'listening' || state === 'thinking' || state === 'speaking'

  // زر مكالمة واحد فقط، أيقونة بلا أي نص: ضغطة تبدأ فوراً وضغطة
  // تانية توقف. لا مربع ولا نصوص حالة — الحالة لون الزر ونبضه بس.
  const itemClass = 'flex w-full items-center gap-2 rounded-lg px-3 py-2 text-start text-sm font-semibold text-ink hover:bg-gray-100 dark:hover:bg-slate-800'

  return (
    <span ref={wrapRef} className="relative inline-flex items-center gap-2">
      <button type="button" onClick={toggle} aria-pressed={active}
        aria-haspopup="menu" aria-expanded={!!menu}
        onPointerDown={onPointerDown} onPointerUp={clearPress}
        onPointerLeave={clearPress} onPointerCancel={clearPress}
        onContextMenu={(e) => e.preventDefault()}
        title={active ? t('إيقاف المحادثة') : t('محادثة صوتية')}
        aria-label={active ? t('إيقاف المحادثة') : t('محادثة صوتية')}
        className={compact
          ? `p-2 rounded-xl transition-colors flex-shrink-0 select-none touch-none ${active ? 'bg-red-600 text-white animate-pulse' : 'bg-gray-100 text-gray-500 hover:bg-gray-200'}`
          : `inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg p-2 text-white select-none touch-none ${active ? 'bg-red-600 hover:bg-red-700 animate-pulse' : accentBtn}`}>
        {active
          ? <Square className="h-4 w-4" />
          : <AudioLines className="h-4 w-4" />}
      </button>
      {menu && (
        <span role="menu" className="absolute bottom-full start-0 z-50 mb-2 block w-56 rounded-2xl border border-gray-200 bg-white p-1.5 shadow-xl dark:border-slate-700 dark:bg-slate-900">
          {menu === 'main' ? (
            <>
              <button type="button" role="menuitemcheckbox" aria-checked={autoplay}
                onClick={toggleAutoplay} className={itemClass}>
                <span className="flex-1">{t('تشغيل الرد تلقائيًا')}</span>
                <span aria-hidden="true" className={`relative h-6 w-11 shrink-0 rounded-full transition-colors ${autoplay ? 'bg-blue-600' : 'bg-gray-300 dark:bg-slate-600'}`}>
                  <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${autoplay ? 'start-[22px]' : 'start-0.5'}`} />
                </span>
              </button>
              <button type="button" role="menuitem"
                onClick={() => setMenu('voice')} className={itemClass}>
                <span className="flex-1">{t('تغيير الصوت')}</span>
                <ChevronLeft className="h-4 w-4 rtl:rotate-0 ltr:rotate-180" aria-hidden="true" />
              </button>
            </>
          ) : (
            <>
              {[{ value: 'male', label: 'رجل' },
                { value: 'female', label: 'امرأة' }].map((option) => (
                <button key={option.value} type="button" role="menuitemradio"
                  aria-checked={gender === option.value}
                  onClick={() => changeGender(option.value)} className={itemClass}>
                  <span className="flex-1">{t(option.label)}</span>
                  {gender === option.value
                    && <Check className="h-4 w-4" aria-hidden="true" />}
                </button>
              ))}
              <Link to="/account-settings#preferences" role="menuitem"
                onClick={() => setMenu(null)} className={itemClass}>
                <Settings className="h-4 w-4" aria-hidden="true" />
                <span className="flex-1">{t('الإعدادات')}</span>
              </Link>
            </>
          )}
        </span>
      )}
      {(error || speakError) && (
        <span role="alert"
          className="absolute bottom-full start-0 z-50 mb-2 flex w-64 max-w-[80vw] items-start gap-2 rounded-2xl border border-amber-200 bg-amber-50 p-3 text-sm font-medium text-amber-800 shadow-xl dark:border-amber-900 dark:bg-amber-950 dark:text-amber-100">
          <MicOff className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span className="flex-1">{error || speakError}</span>
          <button type="button" aria-label={t('إغلاق')}
            onClick={() => { setError(''); setSpeakError('') }}
            className="shrink-0 rounded-full p-0.5 hover:bg-amber-100 dark:hover:bg-amber-900">
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </span>
      )}
    </span>
  )
}
