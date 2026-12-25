import { useEffect, useState } from 'react'
import { BellRing, Play, Volume2, VolumeX } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import {
  NOTIFICATION_SOUND_CATEGORIES,
  loadNotificationSoundSettings,
  previewNotificationSound,
  saveNotificationSoundSettings,
} from '../lib/notificationSound'

// تحكم المستخدم في صوت كل إشعار (طلب أحمد 2026-12-26): تشغيل/
// إيقاف عام، مستوى الصوت، وكل نوع إشعار لوحده، مع تجربة فورية.
// الإعداد محفوظ على هذا الجهاز ويُطبق فوراً على الجرس والتنبيهات.
export default function NotificationSoundSettings() {
  const { t } = useLanguage()
  const [settings, setSettings] = useState(loadNotificationSoundSettings)
  const [previewFailed, setPreviewFailed] = useState(false)

  useEffect(() => {
    saveNotificationSoundSettings(settings)
  }, [settings])

  const preview = async (category) => {
    const played = await previewNotificationSound(category, settings)
    setPreviewFailed(!played)
  }

  const toggleRow = (label, checked, onChange, category) => (
    <div key={label} className="flex min-h-11 items-center gap-3 py-1.5 text-sm text-ink">
      <span className="flex-1">{t(label)}</span>
      {category && (
        <button type="button" onClick={() => preview(category)}
          className="flex min-h-11 items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-bold"
          style={{ background: 'var(--surface-2)', color: 'var(--brand)' }}>
          <Play className="h-3.5 w-3.5" aria-hidden="true" />
          {t('تجربة الصوت')}
        </button>
      )}
      <button type="button" role="switch" aria-checked={checked}
        aria-label={t(label)} onClick={() => onChange(!checked)}
        className="relative h-7 w-12 shrink-0 rounded-full transition-colors"
        style={{ background: checked ? 'var(--brand)' : 'var(--surface-2)' }}>
        <span className="absolute top-1 h-5 w-5 rounded-full bg-white shadow transition-all"
          style={{ insetInlineStart: checked ? '1.5rem' : '0.25rem' }} />
      </button>
      <span className="w-10 text-xs font-bold" style={{ color: 'var(--text-muted)' }}>
        {checked ? t('يعمل') : t('مقفول')}
      </span>
    </div>
  )

  return (
    <div>
      <h2 className="mb-1 flex items-center gap-2 font-bold text-ink">
        <BellRing className="h-5 w-5 text-brand" />
        {t('صوت الإشعارات')}
      </h2>
      <p className="pb-2 text-xs leading-5 text-ink-muted">
        {t('كل إشعار له نغمة خاصة به. تحكم هنا في تشغيل الصوت ومستواه وكل نوع لوحده، ويُحفظ اختيارك على هذا الجهاز ويُطبق فوراً. صوت الإشعار والموقع مقفول يقرره نظام هاتفك.')}
      </p>
      {toggleRow('تشغيل صوت الإشعارات', settings.enabled,
        (enabled) => setSettings((s) => ({ ...s, enabled })), 'system')}
      <div className="flex min-h-11 items-center gap-3 py-1.5 text-sm text-ink">
        {settings.volume > 0
          ? <Volume2 className="h-4 w-4 shrink-0 text-ink-muted" />
          : <VolumeX className="h-4 w-4 shrink-0 text-ink-muted" />}
        <label htmlFor="notification-sound-volume" className="flex-1">
          {t('مستوى الصوت')}
        </label>
        <input id="notification-sound-volume" type="range" min="0" max="100"
          step="5" value={settings.volume}
          disabled={!settings.enabled}
          onChange={(e) => setSettings((s) => ({ ...s, volume: Number(e.target.value) }))}
          onPointerUp={() => preview('system')}
          className="w-36 accent-(--brand) disabled:opacity-40" />
        <span className="w-10 text-xs font-bold" dir="ltr">{settings.volume}%</span>
      </div>
      <div className={settings.enabled ? '' : 'pointer-events-none opacity-40'}>
        {NOTIFICATION_SOUND_CATEGORIES.map(({ id, label }) => toggleRow(
          label, settings.types[id] !== false,
          (on) => setSettings((s) => ({ ...s, types: { ...s.types, [id]: on } })),
          id,
        ))}
      </div>
      {previewFailed && (
        <p className="pt-1 text-xs font-semibold" role="alert"
          style={{ color: 'var(--warning)' }}>
          {t('المتصفح منع تشغيل الصوت الآن. تأكد أن صوت الجهاز يعمل وليس صامتاً، واضغط تجربة الصوت مرة أخرى.')}
        </p>
      )}
    </div>
  )
}
