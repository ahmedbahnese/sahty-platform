// صوت الإشعارات داخل الموقع (طلب أحمد 2026-12-26): كل إشعار له
// نغمة، والمستخدم يتحكم من الإعدادات: تشغيل/إيقاف عام، مستوى
// الصوت، وتشغيل/إيقاف كل نوع على حدة. النغمات مولّدة بـ WebAudio
// مجاناً بلا ملفات صوت. حدود صادقة: المتصفح لا يسمح بتشغيل صوت
// قبل أول تفاعل من المستخدم مع الصفحة، وإشعار Push والموقع مقفول
// صوته ومستواه من نظام الهاتف (silent:false في عامل الخدمة).

import { voiceProvider } from './voiceProvider.js'

export const NOTIFICATION_SOUND_CATEGORIES = [
  { id: 'medication', label: 'تذكير الأدوية' },
  { id: 'appointment', label: 'مواعيد الأطباء والحجوزات' },
  { id: 'orders', label: 'الطلبات والزيارات المنزلية' },
  { id: 'rating', label: 'تقييم الخدمة' },
  { id: 'emergency', label: 'الطوارئ والتنبيهات المهمة' },
  { id: 'system', label: 'إشعارات عامة' },
]

const CATEGORY_IDS = NOTIFICATION_SOUND_CATEGORIES.map((c) => c.id)
export const NOTIFICATION_SOUND_KEY = 'sahty-notification-sound-settings'
export const NOTIFICATION_SOUND_EVENT = 'sahty-notification-sound-settings-changed'

export const DEFAULT_NOTIFICATION_SOUND_SETTINGS = {
  enabled: true,
  volume: 70,
  types: Object.fromEntries(CATEGORY_IDS.map((id) => [id, true])),
}

/** تطبيع أي قيمة محفوظة/واردة لإعدادات صالحة دائماً. */
export function normalizeNotificationSoundSettings(raw) {
  const base = DEFAULT_NOTIFICATION_SOUND_SETTINGS
  if (!raw || typeof raw !== 'object') {
    return { enabled: base.enabled, volume: base.volume, types: { ...base.types } }
  }
  const volume = Number(raw.volume)
  return {
    enabled: raw.enabled !== false,
    volume: Number.isFinite(volume)
      ? Math.min(100, Math.max(0, Math.round(volume))) : base.volume,
    types: Object.fromEntries(CATEGORY_IDS.map((id) => [
      id, !raw.types || raw.types[id] !== false,
    ])),
  }
}

export function loadNotificationSoundSettings(storage = globalThis.localStorage) {
  try {
    return normalizeNotificationSoundSettings(
      JSON.parse(storage?.getItem(NOTIFICATION_SOUND_KEY) || 'null'))
  } catch {
    return normalizeNotificationSoundSettings(null)
  }
}

export function saveNotificationSoundSettings(settings, storage = globalThis.localStorage) {
  const normalized = normalizeNotificationSoundSettings(settings)
  try {
    storage?.setItem(NOTIFICATION_SOUND_KEY, JSON.stringify(normalized))
  } catch { /* التخزين ممتلئ/محظور: الإعداد يعمل لهذه الجلسة فقط */ }
  try {
    globalThis.dispatchEvent?.(new CustomEvent(NOTIFICATION_SOUND_EVENT,
      { detail: normalized }))
  } catch { /* بيئة بلا أحداث */ }
  return normalized
}

/** تصنيف إشعار الخادم لنوع صوت واحد من الأنواع الستة. */
export function categoryForNotification(notification = {}) {
  const type = String(notification.type || notification.kind || '').toLowerCase()
  const marker = String(notification.reference_type || '').toLowerCase()
  const text = `${type} ${marker}`
  if (/medication|medicine|dose/.test(text)) return 'medication'
  if (/rating|review/.test(text)) return 'rating'
  if (/emergency|blood|alert|error/.test(text)) return 'emergency'
  if (/appointment|consultation|booking|vaccination|checkup/.test(text)) {
    return 'appointment'
  }
  if (/order|home_care|nursing|pharmacy|lab|radiology|hospital|prescription|provider/.test(text)) {
    return 'orders'
  }
  return 'system'
}

export function shouldPlayNotificationSound(category, settings) {
  const normalized = normalizeNotificationSoundSettings(settings)
  return normalized.enabled && normalized.volume > 0
    && normalized.types[category] !== false
}

// نغمة مميزة لكل نوع: ترددات متتابعة (هرتز) ومدة كل نغمة بالثواني.
const TONES = {
  medication: [[880, 0.16], [880, 0.16], [1174.66, 0.28]],
  appointment: [[659.25, 0.16], [987.77, 0.26]],
  orders: [[523.25, 0.14], [783.99, 0.22]],
  rating: [[783.99, 0.13], [987.77, 0.13], [1318.51, 0.24]],
  emergency: [[1046.5, 0.18], [784, 0.18], [1046.5, 0.3]],
  system: [[739.99, 0.15], [1108.73, 0.22]],
}

export function tonesForCategory(category) {
  return TONES[category] || TONES.system
}

let audioContext = null
let unlockInstalled = false

function getAudioContext() {
  const Ctor = globalThis.AudioContext || globalThis.webkitAudioContext
  if (!Ctor) return null
  if (!audioContext) audioContext = new Ctor()
  return audioContext
}

/** فك حظر الصوت عند أول لمس/ضغط — شرط المتصفحات لتشغيل أي صوت. */
export function installNotificationSoundUnlock() {
  if (unlockInstalled || typeof document === 'undefined') return
  unlockInstalled = true
  const unlock = () => {
    const ctx = getAudioContext()
    if (ctx?.state === 'suspended') ctx.resume().catch(() => {})
  }
  document.addEventListener('pointerdown', unlock, { passive: true })
  document.addEventListener('keydown', unlock)
}

/**
 * تشغيل نغمة نوع الإشعار حسب الإعدادات. يرجع true لو بدأ الصوت
 * فعلاً، وfalse لو مقفول من الإعدادات أو المتصفح منع التشغيل.
 */
export async function playNotificationSound(category = 'system', {
  settings, force = false,
} = {}) {
  const effective = settings || loadNotificationSoundSettings()
  if (!force && !shouldPlayNotificationSound(category, effective)) return false
  // ممنوع صوتان معاً: النغمة العادية تنتظر/تُلغى أثناء الكلام،
  // والطوارئ أو معاينة الإعدادات الصريحة توقف الصوت أولاً.
  if (voiceProvider.isAudioActive()) {
    if (!force && category !== 'emergency') return false
    voiceProvider.stopAllAudio()
  }
  const ctx = getAudioContext()
  if (!ctx) return false
  try {
    if (ctx.state === 'suspended') await ctx.resume()
    if (ctx.state !== 'running') return false
    const volume = normalizeNotificationSoundSettings(effective).volume / 100
    const master = ctx.createGain()
    master.gain.value = Math.max(0.02, volume * 0.5)
    master.connect(ctx.destination)
    let at = ctx.currentTime + 0.02
    for (const [frequency, duration] of tonesForCategory(category)) {
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.type = 'sine'
      osc.frequency.value = frequency
      gain.gain.setValueAtTime(0.0001, at)
      gain.gain.exponentialRampToValueAtTime(1, at + 0.02)
      gain.gain.exponentialRampToValueAtTime(0.0001, at + duration)
      osc.connect(gain)
      gain.connect(master)
      osc.start(at)
      osc.stop(at + duration + 0.05)
      at += duration + 0.07
    }
    return true
  } catch {
    return false
  }
}

/** معاينة من الإعدادات: تشتغل حتى لو النوع مقفول، بالمستوى المختار. */
export function previewNotificationSound(category, settings) {
  return playNotificationSound(category, { settings, force: true })
}
