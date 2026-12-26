import { useEffect, useRef, useState } from 'react'
import { Square, Volume2 } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import { voiceProvider, spokenSummary, clampVoiceSpeed } from '../lib/voiceProvider'

// زر «اسمع الرد» تحت كل رد من المساعد: الرد نص دائماً، والصوت
// مجاني من متصفح الجهاز. وجود الزر بضغطة المستخدم يضمن النطق
// حتى لو منع المتصفح النطق التلقائي بعد انتظار الشبكة.

export function assistantVoiceGender() {
  try {
    return localStorage.getItem('sahty-voice-gender') || 'female'
  } catch {
    return 'female'
  }
}

/** نطق رد المساعد تلقائياً بعد رسالة صوتية من المستخدم. */
export function assistantVoiceSpeed() {
  try {
    return clampVoiceSpeed(localStorage.getItem('sahty-voice-speed'))
  } catch {
    return 1
  }
}

export function speakAssistantReply(text) {
  const { spoken } = spokenSummary(text)
  if (!spoken || !voiceProvider.canSpeak) return null
  return voiceProvider.speak(spoken, { gender: assistantVoiceGender(), speed: assistantVoiceSpeed() })
}

export default function SpeakReplyButton({ text }) {
  const { t } = useLanguage()
  const [speaking, setSpeaking] = useState(false)
  const [failed, setFailed] = useState(false)
  const controllerRef = useRef(null)

  useEffect(() => () => controllerRef.current?.interrupt(), [])

  if (!text?.trim()) return null

  const toggle = () => {
    if (speaking) {
      controllerRef.current?.interrupt()
      controllerRef.current = null
      setSpeaking(false)
      return
    }
    setFailed(false)
    if (!voiceProvider.canSpeak) {
      setFailed(true)
      return
    }
    voiceProvider.prime()
    const { spoken } = spokenSummary(text)
    setSpeaking(true)
    controllerRef.current = voiceProvider.speak(spoken || text, {
      gender: assistantVoiceGender(), speed: assistantVoiceSpeed(),
      onDone: () => setSpeaking(false),
      onError: () => { setSpeaking(false); setFailed(true) },
    })
  }

  return (
    <span className="mt-1 inline-flex flex-wrap items-center gap-2">
      <button type="button" onClick={toggle} aria-pressed={speaking}
        className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-gray-100 px-2.5 py-1 text-xs font-bold text-gray-700 hover:bg-gray-200 dark:bg-slate-800 dark:text-slate-100">
        {speaking
          ? <Square className="h-3.5 w-3.5" aria-hidden="true" />
          : <Volume2 className="h-3.5 w-3.5" aria-hidden="true" />}
        {speaking ? t('إيقاف الصوت') : t('اسمع الرد')}
      </button>
      {failed && (
        <span className="text-xs font-semibold text-amber-700" role="alert">
          {t('النطق غير متاح في هذا المتصفح الآن. الرد مكتوب أمامك، وجرّب Chrome لسماعه.')}
        </span>
      )}
    </span>
  )
}
