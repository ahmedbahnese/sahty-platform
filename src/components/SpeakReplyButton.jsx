import { useEffect, useRef, useState } from 'react'
import { Pause, Play, X } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import {
  voiceProvider, spokenSummary, normalizeVoiceSpeed, nextVoiceSpeed,
} from '../lib/voiceProvider'

// بجوار كل رد: زر تشغيل ▶ يتحول لإيقاف مؤقت ⏸ أثناء التشغيل،
// وشارة سرعة x1 -> x1.5 -> x2 -> x1 محفوظة على الجهاز والحساب.

export function assistantVoiceGender() {
  try {
    return localStorage.getItem('sahty-voice-gender') || 'female'
  } catch {
    return 'female'
  }
}

export function assistantVoiceSpeed() {
  try {
    return normalizeVoiceSpeed(localStorage.getItem('sahty-voice-speed'))
  } catch {
    return 1
  }
}

export function assistantName() {
  try {
    return (localStorage.getItem('sahty-assistant-name') || '').trim()
  } catch {
    return ''
  }
}

/** عيّنة الصوت باسم المساعد الذي اختاره المستخدم — بلا اسم مخترع. */
export function voiceSampleText() {
  const name = assistantName()
  return name
    ? `أهلًا بيك، أنا ${name}، مساعدك في صحتي.`
    : 'أهلًا بيك، أنا مساعدك في صحتي.'
}

export function saveVoicePreference(gender, speed, name) {
  try {
    localStorage.setItem('sahty-voice-gender', gender)
    localStorage.setItem('sahty-voice-speed', String(normalizeVoiceSpeed(speed)))
    if (name !== undefined) {
      localStorage.setItem('sahty-assistant-name', String(name || '').trim())
    }
  } catch { /* التخزين المحلي اختياري */ }
  const token = localStorage.getItem('token')
  if (!token) return
  // حفظ مع الحساب حتى يعمل اختيار الصوت في تليجرام أيضاً.
  fetch('/api/auth/voice-preference', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json',
      Authorization: `Bearer ${token}` },
    body: JSON.stringify({ voice_gender: gender,
      voice_speed: normalizeVoiceSpeed(speed),
      assistant_name: name !== undefined ? String(name || '').trim()
        : assistantName() }),
  }).catch(() => { /* المحلي يكفي للموقع */ })
}

// تشغيل الرد تلقائياً: مفعّل افتراضياً لردود الصوت (مكالمة/رسالة
// صوتية). إيقافه من الضغطة المطولة يوقفها، وتفعيله صراحةً يجعل
// ردود الكتابة أيضاً تُنطق تلقائياً.
export function assistantVoiceAutoplay() {
  try {
    return localStorage.getItem('sahty-voice-autoplay') !== '0'
  } catch {
    return true
  }
}

export function setAssistantVoiceAutoplay(on) {
  try {
    localStorage.setItem('sahty-voice-autoplay', on ? '1' : '0')
  } catch { /* التخزين المحلي اختياري */ }
}

export function speakAssistantReply(text, { textReply = false } = {}) {
  try {
    const pref = localStorage.getItem('sahty-voice-autoplay')
    if (pref === '0') return null
    if (textReply && pref !== '1') return null
  } catch { if (textReply) return null }
  const { spoken } = spokenSummary(text)
  if (!spoken || !voiceProvider.canSpeak) return null
  return voiceProvider.speak(spoken, { gender: assistantVoiceGender(), speed: assistantVoiceSpeed() })
}

export default function SpeakReplyButton({ text }) {
  const { t } = useLanguage()
  const [playing, setPlaying] = useState(false)
  const [paused, setPaused] = useState(false)
  const [failed, setFailed] = useState(false)
  const [speed, setSpeed] = useState(assistantVoiceSpeed)
  const controllerRef = useRef(null)

  useEffect(() => () => controllerRef.current?.interrupt(), [])
  if (!text?.trim()) return null

  const toggle = () => {
    if (playing && !paused) {
      controllerRef.current?.pause()
      setPaused(true)
      return
    }
    if (playing && paused) {
      controllerRef.current?.resume()
      setPaused(false)
      return
    }
    setFailed(false)
    if (!voiceProvider.canSpeak) { setFailed(true); return }
    voiceProvider.prime()
    const { spoken } = spokenSummary(text)
    setPlaying(true)
    setPaused(false)
    controllerRef.current = voiceProvider.speak(spoken || text, {
      gender: assistantVoiceGender(), speed,
      onDone: () => { setPlaying(false); setPaused(false) },
      onError: () => { setPlaying(false); setPaused(false); setFailed(true) },
      onInterrupted: () => { setPlaying(false); setPaused(false) },
    })
  }

  const cycleSpeed = () => {
    const next = nextVoiceSpeed(speed)
    setSpeed(next)
    saveVoicePreference(assistantVoiceGender(), next)
    controllerRef.current?.setSpeed?.(next)
  }

  return (
    <span className="relative mt-1 inline-flex flex-wrap items-center gap-1.5">
      <button type="button" onClick={toggle} aria-pressed={playing && !paused}
        aria-label={playing && !paused ? t('إيقاف مؤقت') : t('تشغيل الرد صوتيًا')}
        title={playing && !paused ? t('إيقاف مؤقت') : t('تشغيل الرد صوتيًا')}
        className="inline-flex h-9 w-9 items-center justify-center rounded-full bg-gray-100 text-gray-700 hover:bg-gray-200 dark:bg-slate-800 dark:text-slate-100">
        {playing && !paused
          ? <Pause className="h-4 w-4" aria-hidden="true" />
          : <Play className="h-4 w-4" aria-hidden="true" />}
      </button>
      <button type="button" onClick={cycleSpeed} dir="ltr"
        aria-label={t('سرعة الصوت')}
        title={t('سرعة الصوت')}
        className="inline-flex h-9 min-w-11 items-center justify-center rounded-full bg-gray-100 px-2 text-xs font-bold text-gray-700 hover:bg-gray-200 dark:bg-slate-800 dark:text-slate-100">
        x{speed}
      </button>
      {failed && (
        <span role="alert"
          className="absolute bottom-full start-0 z-50 mb-2 flex w-64 max-w-[80vw] items-start gap-2 rounded-2xl border border-amber-200 bg-amber-50 p-3 text-sm font-medium text-amber-800 shadow-xl dark:border-amber-900 dark:bg-amber-950 dark:text-amber-100">
          <span className="flex-1">
            {t('النطق غير متاح في هذا المتصفح الآن. الرد مكتوب أمامك، وجرّب Chrome لسماعه.')}
          </span>
          <button type="button" aria-label={t('إغلاق')}
            onClick={() => setFailed(false)}
            className="shrink-0 rounded-full p-0.5 hover:bg-amber-100 dark:hover:bg-amber-900">
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </span>
      )}
    </span>
  )
}
