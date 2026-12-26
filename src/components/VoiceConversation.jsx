import { useEffect, useRef, useState } from 'react'
import { AudioLines, Mic, MicOff, Square, Volume2 } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import {
  voiceProvider, spokenSummary, isBargeIn, VOICE_ERROR_MESSAGES,
} from '../lib/voiceProvider'
import { assistantVoiceGender, assistantVoiceSpeed } from './SpeakReplyButton'

// محادثة صوتية مجانية داخل المساعد (مرحلة 3): استماع مستمر،
// رد منطوق مختصر (أهم 3 نقاط، ≤40 كلمة)، مقاطعة فورية، ثم عودة
// للاستماع. كل الصوت عبر طبقة VoiceProvider وحدها.
// onSend(text) يجب أن يرجع نص الرد الكامل (أو {text}) لينطقه.

export default function VoiceConversation({ onSend, accent = 'blue', compact = false }) {
  const { t } = useLanguage()
  const [state, setState] = useState('idle') // idle|listening|thinking|speaking|error
  const [interim, setInterim] = useState('')
  const [error, setError] = useState('')
  const [speakError, setSpeakError] = useState('')

  const activeRef = useRef(false)
  const listenerRef = useRef(null)
  const speakerRef = useRef(null)
  const spokenNowRef = useRef('')
  const stateRef = useRef('idle')
  const busyRef = useRef(false)
  stateRef.current = state

  const accentBtn = accent === 'violet'
    ? 'bg-violet-600 hover:bg-violet-700' : 'bg-blue-600 hover:bg-blue-700'

  const stopListener = () => {
    listenerRef.current?.stop()
    listenerRef.current = null
  }
  const stopSpeaker = () => {
    speakerRef.current?.interrupt()
    speakerRef.current = null
    spokenNowRef.current = ''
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
    setInterim('')
    stopListener()
    listenerRef.current = voiceProvider.listen({
      onInterim: (text) => {
        // مقاطعة أثناء النطق: كلام جديد ليس صدى صوت المساعد.
        if (stateRef.current === 'speaking') {
          if (isBargeIn(text, spokenNowRef.current)) {
            stopSpeaker()
            setState('listening')
            setInterim(text)
          }
          return
        }
        setInterim(text)
      },
      onFinal: (text) => {
        if (stateRef.current === 'speaking'
            && !isBargeIn(text, spokenNowRef.current)) return
        stopSpeaker()
        void handleUtterance(text)
      },
      onError: failToWriting,
    })
  }

  const speakReply = (reply) => {
    const { spoken } = spokenSummary(reply)
    if (!spoken) {
      startListening()
      return
    }
    setSpeakError('')
    setState('speaking')
    speakerRef.current = voiceProvider.speak(spoken, {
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
    })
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
          setInterim(text)
        }
      },
      onFinal: (text) => {
        if (!isBargeIn(text, spokenNowRef.current)) return
        stopSpeaker()
        void handleUtterance(text)
      },
      onError: () => { /* مقاطعة اختيارية — النطق يكمل */ },
    })
  }

  const handleUtterance = async (text) => {
    if (!text.trim() || !activeRef.current || busyRef.current) return
    busyRef.current = true
    setInterim('')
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
    setInterim('')
    setState('idle')
  }



  useEffect(() => () => {
    activeRef.current = false
    listenerRef.current?.stop()
    speakerRef.current?.interrupt()
  }, [])

  const statusText = {
    idle: '',
    listening: t('بسمعك… اتكلم براحتك'),
    thinking: t('المساعد بيجهز الرد…'),
    speaking: t('المساعد بيتكلم — قاطعه بكلامك'),
    error: '',
  }[state]

  const active = state === 'listening' || state === 'thinking' || state === 'speaking'
  const toggle = () => { if (active) stopAll(); else start() }

  // زر واحد فقط: ضغطة تبدأ فوراً، وضغطة تانية على نفس الزر توقف.
  // لا مربع بدء/إيقاف — الحالة تظهر كنص صغير بجوار الزر.
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <button type="button" onClick={toggle} aria-pressed={active}
        title={active ? t('إيقاف المحادثة') : t('محادثة صوتية')}
        aria-label={active ? t('إيقاف المحادثة') : t('محادثة صوتية')}
        className={compact
          ? `p-2 rounded-xl transition-colors flex-shrink-0 ${active ? 'bg-red-600 text-white animate-pulse' : 'bg-gray-100 text-gray-500 hover:bg-gray-200'}`
          : `inline-flex min-h-11 items-center gap-2 rounded-lg px-4 py-2 text-sm font-bold text-white ${active ? 'bg-red-600 hover:bg-red-700' : accentBtn}`}>
        {active
          ? <Square className={`h-4 w-4 ${compact ? '' : 'animate-pulse'}`} />
          : <AudioLines className="h-4 w-4" />}
        {!compact && (active ? t('إيقاف المحادثة') : t('محادثة صوتية'))}
      </button>
      {statusText && (
        <span className="inline-flex items-center gap-1.5 text-sm font-medium text-gray-700 dark:text-slate-200" role="status">
          {state === 'listening' && <Mic className="h-4 w-4 animate-pulse text-red-500" />}
          {state === 'speaking' && <Volume2 className="h-4 w-4 animate-pulse" />}
          {statusText}
          {interim && state === 'listening' && (
            <span className="text-gray-500" dir="auto">{interim}…</span>
          )}
        </span>
      )}
      {error && (
        <span className="inline-flex items-start gap-1.5 text-sm font-medium text-amber-700" role="alert">
          <MicOff className="mt-0.5 h-4 w-4 shrink-0" /> {error}
        </span>
      )}
      {speakError && (
        <span className="text-xs font-semibold text-amber-700" role="alert">{speakError}</span>
      )}
    </span>
  )
}
