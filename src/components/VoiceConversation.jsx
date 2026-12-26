import { useEffect, useRef, useState } from 'react'
import { Mic, MicOff, Square, Volume2, VolumeX, Keyboard } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import {
  voiceProvider, spokenSummary, isBargeIn, VOICE_ERROR_MESSAGES,
  VOICE_SPEEDS, clampVoiceSpeed,
} from '../lib/voiceProvider'

// محادثة صوتية مجانية داخل المساعد (مرحلة 3): استماع مستمر،
// رد منطوق مختصر (أهم 3 نقاط، ≤40 كلمة)، مقاطعة فورية، ثم عودة
// للاستماع. كل الصوت عبر طبقة VoiceProvider وحدها.
// onSend(text) يجب أن يرجع نص الرد الكامل (أو {text}) لينطقه.

export default function VoiceConversation({ onSend, accent = 'blue' }) {
  const { t } = useLanguage()
  const [state, setState] = useState('idle') // idle|listening|thinking|speaking|error
  const [interim, setInterim] = useState('')
  const [error, setError] = useState('')
  const [muted, setMuted] = useState(false)
  const [gender, setGender] = useState(
    () => localStorage.getItem('sahty-voice-gender') || 'female')
  const [speed, setSpeed] = useState(
    () => clampVoiceSpeed(localStorage.getItem('sahty-voice-speed')))
  const [lastReply, setLastReply] = useState('')
  const [speakError, setSpeakError] = useState('')
  const [latency, setLatency] = useState(null)

  const activeRef = useRef(false)
  const mutedRef = useRef(false)
  const genderRef = useRef(gender)
  const speedRef = useRef(speed)
  const listenerRef = useRef(null)
  const speakerRef = useRef(null)
  const spokenNowRef = useRef('')
  const stateRef = useRef('idle')
  const busyRef = useRef(false)
  stateRef.current = state
  mutedRef.current = muted
  genderRef.current = gender
  speedRef.current = speed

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
      onFinal: (text, meta) => {
        if (stateRef.current === 'speaking'
            && !isBargeIn(text, spokenNowRef.current)) return
        stopSpeaker()
        setLatency(meta?.endpointLatencyMs ?? null)
        void handleUtterance(text)
      },
      onError: failToWriting,
    })
  }

  const speakReply = (reply) => {
    const { spoken } = spokenSummary(reply)
    if (mutedRef.current || !spoken) {
      startListening()
      return
    }
    setSpeakError('')
    setState('speaking')
    speakerRef.current = voiceProvider.speak(spoken, {
      gender: genderRef.current, speed: speedRef.current,
      onSentence: (sentence) => { spokenNowRef.current = sentence },
      onDone: () => {
        spokenNowRef.current = ''
        if (activeRef.current) startListening()
      },
      onError: () => {
        // لا صمت بلا تفسير: الرد مكتوب، ونقول ليه مفيش صوت.
        setSpeakError(t('المتصفح منع نطق الرد. الرد مكتوب تحت، واضغط «اسمع الرد» لسماعه.'))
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
      setLastReply(reply)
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
    setLastReply('')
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

  const interrupt = () => {
    stopSpeaker()
    if (activeRef.current) startListening()
  }

  const toggleMute = () => {
    const next = !muted
    setMuted(next)
    if (next) {
      stopSpeaker()
      if (activeRef.current && stateRef.current === 'speaking') {
        startListening()
      }
    }
  }

  const changeGender = (next) => {
    setGender(next)
    genderRef.current = next
    localStorage.setItem('sahty-voice-gender', next)
    // اسمع الفرق فوراً: لو فيه رد بيتنطق أعد نطقه بالصوت الجديد،
    // وإلا عيّنة قصيرة — اختيار بلا سماع كان بيبان كأنه ما اشتغلش.
    if (mutedRef.current) return
    voiceProvider.prime()
    if (stateRef.current === 'speaking' && lastReply) {
      stopSpeaker()
      speakReply(lastReply)
    } else if (stateRef.current !== 'speaking') {
      voiceProvider.speak(
        next === 'female' ? 'أهلًا، أنا معاك.' : 'أهلًا، أنا معاك.',
        { gender: next, speed: speedRef.current })
    }
  }

  const changeSpeed = (next) => {
    const value = clampVoiceSpeed(next)
    setSpeed(value)
    speedRef.current = value
    localStorage.setItem('sahty-voice-speed', String(value))
    if (mutedRef.current) return
    voiceProvider.prime()
    if (stateRef.current === 'speaking' && lastReply) {
      stopSpeaker()
      speakReply(lastReply)
    } else if (stateRef.current !== 'speaking') {
      voiceProvider.speak('أهلًا، أنا معاك.',
        { gender: genderRef.current, speed: value })
    }
  }

  useEffect(() => () => {
    activeRef.current = false
    listenerRef.current?.stop()
    speakerRef.current?.interrupt()
  }, [])

  const statusText = {
    idle: t('محادثة صوتية مجانية — اضغط واتكلم، والمساعد يرد صوتاً باختصار.'),
    listening: t('بسمعك… اتكلم براحتك'),
    thinking: t('المساعد بيجهز الرد…'),
    speaking: t('المساعد بيتكلم — قاطعه في أي وقت بكلامك أو بالزر'),
    error: '',
  }[state]

  return (
    <div className="rounded-lg border border-gray-200 bg-white px-3 py-3 dark:border-slate-700 dark:bg-slate-900">
      <div className="flex flex-wrap items-center gap-2">
        {state === 'idle' || state === 'error' ? (
          <button type="button" onClick={start}
            className={`inline-flex min-h-11 items-center gap-2 rounded-lg px-4 py-2 text-sm font-bold text-white ${accentBtn}`}>
            <Mic className="h-4 w-4" /> {t('ابدأ محادثة صوتية')}
          </button>
        ) : (
          <>
            {state === 'speaking' && (
              <button type="button" onClick={interrupt}
                className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-red-600 px-4 py-2 text-sm font-bold text-white hover:bg-red-700">
                <Mic className="h-4 w-4" /> {t('قاطع وتكلم')}
              </button>
            )}
            <button type="button" onClick={stopAll}
              className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-gray-900 px-4 py-2 text-sm font-bold text-white hover:bg-gray-700">
              <Square className="h-4 w-4" /> {t('إيقاف المحادثة')}
            </button>
            <button type="button" onClick={toggleMute} aria-pressed={muted}
              className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-gray-100 px-3 py-2 text-sm font-semibold text-gray-700 hover:bg-gray-200">
              {muted ? <VolumeX className="h-4 w-4" /> : <Volume2 className="h-4 w-4" />}
              {muted ? t('الصوت مكتوم') : t('كتم الصوت')}
            </button>
            <button type="button" onClick={stopAll}
              className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-gray-100 px-3 py-2 text-sm font-semibold text-gray-700 hover:bg-gray-200">
              <Keyboard className="h-4 w-4" /> {t('عودة للكتابة')}
            </button>
          </>
        )}
        <label className="inline-flex min-h-11 items-center gap-2 text-sm text-gray-600">
          {t('صوت الرد')}
          <select value={gender} onChange={(e) => changeGender(e.target.value)}
            className="min-h-11 rounded-lg border border-gray-200 bg-white px-2 py-2 text-sm dark:bg-slate-800">
            <option value="female">{t('امرأة')}</option>
            <option value="male">{t('رجل')}</option>
          </select>
        </label>
        <label className="inline-flex min-h-11 items-center gap-2 text-sm text-gray-600">
          {t('سرعة الصوت')}
          <select value={speed} onChange={(e) => changeSpeed(e.target.value)}
            className="min-h-11 rounded-lg border border-gray-200 bg-white px-2 py-2 text-sm dark:bg-slate-800">
            {VOICE_SPEEDS.map((value) => (
              <option key={value} value={value} dir="ltr">x{value}</option>
            ))}
          </select>
        </label>
      </div>

      {statusText && (
        <p className="mt-2 flex items-center gap-2 text-sm font-medium text-gray-700" role="status">
          {state === 'listening' && <Mic className="h-4 w-4 animate-pulse text-red-500" />}
          {state === 'speaking' && <Volume2 className="h-4 w-4 animate-pulse" />}
          {statusText}
          {latency != null && state !== 'idle' && (
            <span className="text-xs text-gray-400">
              ({t('كشف نهاية الجملة')} ~{Math.round(latency / 100) / 10} {t('ثانية')})
            </span>
          )}
        </p>
      )}
      {interim && state === 'listening' && (
        <p className="mt-1 text-sm text-gray-500" dir="auto">{interim}…</p>
      )}
      {error && (
        <p className="mt-2 flex items-start gap-2 rounded-lg bg-amber-50 px-3 py-2 text-sm font-medium text-amber-800" role="alert">
          <MicOff className="mt-0.5 h-4 w-4 shrink-0" /> {error}
        </p>
      )}
      {lastReply && (
        <div className="mt-2 whitespace-pre-wrap rounded-lg bg-gray-50 px-3 py-2 text-sm leading-7 text-gray-800 dark:bg-slate-800 dark:text-slate-100">
          <span className="mb-1 block text-xs font-bold text-gray-500">{t('رد المساعد مكتوباً:')}</span>
          {lastReply}
          <span className="mt-2 flex flex-wrap items-center gap-2">
            <button type="button" onClick={() => { voiceProvider.prime(); speakReply(lastReply) }}
              className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-gray-200 px-2.5 py-1 text-xs font-bold text-gray-700 hover:bg-gray-300 dark:bg-slate-700 dark:text-slate-100">
              <Volume2 className="h-3.5 w-3.5" aria-hidden="true" /> {t('اسمع الرد')}
            </button>
            {speakError && (
              <span className="text-xs font-semibold text-amber-700" role="alert">{speakError}</span>
            )}
          </span>
        </div>
      )}
      <p className="mt-2 text-xs leading-5 text-gray-400">
        {t('صوت الرد مسجل محفوظ في صحتي لامرأة ورجل وسرعته من x1 إلى x2، وعند تعذره يرجع صوت متصفحك؛ التعرف على الكلام قد يحتاج إنترنت ويعالجه متصفحك. Chrome على أندرويد الأفضل، وSafari على آيفون محدود. الرد المنطوق مختصر، والتفاصيل كاملة نصاً في المحادثة.')}
      </p>
    </div>
  )
}
