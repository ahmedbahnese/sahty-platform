import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { useLanguage } from '../contexts/LanguageContext'
import {
  enableNotifications, isIOS, isStandalone, notificationPermission,
} from '../lib/push'
import { AlarmClock, Bell, CalendarPlus } from 'lucide-react'

// أيام الأسبوع بترتيب العرض المصري (السبت أولًا) وقيم الخادم
// 0=الاثنين..6=الأحد. لا اختيار = كل يوم.
export const REMINDER_DAY_OPTIONS = [
  { value: 5, label: 'السبت' },
  { value: 6, label: 'الأحد' },
  { value: 0, label: 'الاثنين' },
  { value: 1, label: 'الثلاثاء' },
  { value: 2, label: 'الأربعاء' },
  { value: 3, label: 'الخميس' },
  { value: 4, label: 'الجمعة' },
]

export function browserTimezone() {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'Africa/Cairo'
  } catch {
    return 'Africa/Cairo'
  }
}

export function ReminderDaysPicker({ value, onChange }) {
  const { t } = useLanguage()
  const days = Array.isArray(value) ? value : []
  const toggle = (day) => {
    const next = days.includes(day)
      ? days.filter(d => d !== day)
      : [...days, day].sort((a, b) => a - b)
    onChange(next.length === 7 ? [] : next)
  }
  return (
    <div>
      <p className="text-sm font-medium mb-1">{t('أيام التذكير')}</p>
      <div className="flex flex-wrap gap-1.5">
        <button type="button" onClick={() => onChange([])}
          aria-pressed={days.length === 0}
          className={`px-2.5 py-1 rounded-full text-xs border ${days.length === 0 ? 'bg-blue-600 text-white border-blue-600' : 'border-gray-300 text-gray-700'}`}>
          {t('كل يوم')}
        </button>
        {REMINDER_DAY_OPTIONS.map(day => (
          <button key={day.value} type="button" onClick={() => toggle(day.value)}
            aria-pressed={days.includes(day.value)}
            className={`px-2.5 py-1 rounded-full text-xs border ${days.includes(day.value) ? 'bg-blue-600 text-white border-blue-600' : 'border-gray-300 text-gray-700'}`}>
            {t(day.label)}
          </button>
        ))}
      </div>
      <p className="text-xs text-gray-500 mt-1">
        {t('ثلاثة تنبيهات لكل جرعة: قبل الموعد بـ30 دقيقة، عند الموعد، وبعد الموعد بـ30 دقيقة إن لم تُسجَّل.')}
      </p>
    </div>
  )
}

// زر «أضف للتقويم»: ينزّل ملف ICS بحدثين منفصلين لكل موعد
// (قبل 30 دقيقة وعند الموعد) يعمل في تقويم الهاتف بلا إنترنت
// وبلا فتح الموقع. تنبيه تقويم، لا ضبط منبه أصلي.
// تنزيل ملف تقويم الدواء فعليًا. يرجع { ok } أو { ok:false, error }
// بمفتاح عربي يترجمه المستدعي — الخطأ يظهر ولا يُبتلع. التنزيل لا
// يعني إضافة صامتة لجهاز المستخدم: يفتح الملف في تقويم هاتفه.
export async function downloadMedicationCalendar(medicationId) {
  try {
    const res = await fetch(`/api/medications/${medicationId}/calendar.ics`, {
      headers: { Authorization: `Bearer ${localStorage.getItem('token')}` },
    })
    if (!res.ok) {
      const data = await res.json().catch(() => ({}))
      return { ok: false, error: data.error || 'تعذّر إنشاء ملف التقويم — فعّل التذكير واكتب موعدًا أولًا' }
    }
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `saheaty-medication-${medicationId}.ics`
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
    return { ok: true }
  } catch {
    return { ok: false, error: 'تعذّر إنشاء ملف التقويم — تأكد من الإنترنت وحاول مرة أخرى' }
  }
}

export function AddToCalendarButton({ medicationId, medicationName, onError }) {
  const { t } = useLanguage()
  const [busy, setBusy] = useState(false)
  const download = async () => {
    setBusy(true)
    const result = await downloadMedicationCalendar(medicationId)
    if (!result.ok) onError?.(t(result.error))
    setBusy(false)
  }
  return (
    <Button type="button" size="sm" variant="outline" disabled={busy}
      onClick={download} aria-label={`${t('أضف للتقويم')} ${medicationName || ''}`}>
      <CalendarPlus size={14} className="ml-1" />
      {busy ? t('جاري...') : t('أضف للتقويم')}
    </Button>
  )
}


// طلب ضبط منبه الهاتف نفسه: الموقع لا يستطيع ضبطه مباشرة،
// فالإرشاد صريح بخطوات أندرويد وآيفون، وملف التقويم يحمل
// تنبيهًا صوتيًا قبل الموعد وعنده حسب إعدادات تقويم الهاتف.
export function PhoneAlarmGuide({ className = '' }) {
  const { t } = useLanguage()
  return (
    <div className={`rounded-lg border border-amber-200 bg-amber-50 p-3 ${className}`}>
      <p className="text-sm font-bold text-amber-900 flex items-center gap-2">
        <AlarmClock size={16} /> {t('اضبط منبه هاتفك بالمواعيد')}
      </p>
      <p className="text-sm text-amber-900 mt-1">
        {t('الموقع ما يقدرش يضبط منبه الهاتف نفسه مباشرة. افتح تطبيق الساعة واضبط منبهًا بكل موعد: أندرويد: الساعة ← المنبه ← +، آيفون: الساعة ← المنبه ← +. وملف التقويم فيه تنبيه صوتي قبل الموعد وعنده حسب إعدادات تقويمك وصوت هاتفك.')}
      </p>
    </div>
  )
}

// لوحة صلاحية إشعارات التذكير. تظهر بعد أول دواء فقط — صلاحية
// الإشعارات لا تُطلب عند فتح الموقع، بل بضغطة المستخدم هنا.
export function ReminderPermissionPanel({ hasMedication }) {
  const { t } = useLanguage()
  const [permission, setPermission] = useState(() => notificationPermission())
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)
  const [followup, setFollowup] = useState(false)
  const [settingsLoaded, setSettingsLoaded] = useState(false)

  useEffect(() => {
    if (!hasMedication) return
    fetch('/api/medications/reminder-settings', {
      headers: { Authorization: `Bearer ${localStorage.getItem('token')}` },
    }).then(r => r.json()).then(data => {
      if (data.success) {
        setFollowup(Boolean(data.settings.followup_after_taken))
        setSettingsLoaded(true)
      }
    }).catch(() => {})
  }, [hasMedication])

  if (!hasMedication) return null
  const iosNeedsInstall = isIOS() && !isStandalone()

  const enable = async () => {
    setBusy(true)
    const result = await enableNotifications()
    setPermission(notificationPermission())
    setMsg(result.ok
      ? t('تم تفعيل إشعارات التذكير على هذا الجهاز ✓')
      : (result.reason || t('تعذر تفعيل الإشعارات على هذا الجهاز')))
    setBusy(false)
  }

  const saveFollowup = async (checked) => {
    setFollowup(checked)
    try {
      const res = await fetch('/api/medications/reminder-settings', {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${localStorage.getItem('token')}`,
        },
        body: JSON.stringify({
          followup_after_taken: checked, timezone: browserTimezone(),
        }),
      })
      const data = await res.json().catch(() => ({}))
      if (!data.success) {
        setFollowup(!checked)
        setMsg(t('تعذّر حفظ الإعداد — حاول مرة أخرى'))
      }
    } catch {
      setFollowup(!checked)
      setMsg(t('تعذّر حفظ الإعداد — حاول مرة أخرى'))
    }
  }

  return (
    <section aria-label={t('إشعارات تذكير الأدوية')}
      className="mb-6 rounded-xl border border-blue-200 bg-blue-50 p-4">
      <h3 className="font-bold text-blue-900 flex items-center gap-2">
        <Bell size={18} /> {t('إشعارات تذكير الأدوية على هذا الجهاز')}
      </h3>
      <p className="text-sm text-blue-900 mt-1">
        {t('ثلاثة تنبيهات لكل جرعة: قبل الموعد بـ30 دقيقة، عند الموعد، وبعد الموعد بـ30 دقيقة إن لم تُسجَّل، بصوت واهتزاز قدر ما يسمح به نظام الهاتف.')}
      </p>
      {permission === 'granted' ? (
        <p role="status" className="text-sm font-semibold text-green-700 mt-2">
          {t('الإشعارات مفعّلة على هذا الجهاز ✓')}
        </p>
      ) : iosNeedsInstall ? (
        <p role="status" className="text-sm text-blue-900 mt-2">
          {t('على الآيفون لا تعمل إشعارات التذكير إلا بعد إضافة صحتي إلى الشاشة الرئيسية (iOS 16.4 أو أحدث) وفتحها من الأيقونة، ثم تفعيل الإشعارات من هنا.')}
        </p>
      ) : permission === 'denied' ? (
        <p role="status" className="text-sm text-red-700 mt-2">
          {t('الإشعارات مرفوضة لهذا الموقع. لتفعيلها: افتح إعدادات المتصفح أو الهاتف، ثم إعدادات الموقع/التطبيق، واسمح بالإشعارات لصحتي، ثم ارجع هنا.')}
        </p>
      ) : permission === 'unsupported' ? (
        <p role="status" className="text-sm text-blue-900 mt-2">
          {t('هذا المتصفح لا يدعم إشعارات الدفع. استخدم زر «أضف للتقويم» لكل دواء كبديل يعمل بلا إنترنت.')}
        </p>
      ) : (
        <Button type="button" onClick={enable} disabled={busy}
          className="mt-3 bg-blue-600 hover:bg-blue-700">
          {busy ? t('جاري...') : t('تفعيل إشعارات التذكير')}
        </Button>
      )}
      {msg && <p role="status" className="text-sm font-semibold mt-2">{msg}</p>}
      {settingsLoaded && (
        <label className="flex items-center gap-2 text-sm mt-3 cursor-pointer">
          <input type="checkbox" checked={followup}
            onChange={e => saveFollowup(e.target.checked)}
            className="w-4 h-4 rounded text-blue-600" />
          {t('أرسل تنبيه المتابعة بعد 30 دقيقة حتى لو أكّدت التناول')}
        </label>
      )}
      <PhoneAlarmGuide className="mt-3" />
      <p className="text-xs text-gray-600 mt-3">
        {t('ملاحظة: إذا توقفت قاعدة البيانات المجانية (Supabase) عن العمل تتوقف تنبيهات الدفع حتى تعود؛ تنبيهات تقويم الهاتف بعد إضافتها لا تتأثر.')}
      </p>
    </section>
  )
}
