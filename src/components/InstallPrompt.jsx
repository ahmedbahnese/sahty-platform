import { useState } from 'react'
import { Download, Share, X, Bell } from 'lucide-react'
import { usePwaInstall, promptInstall } from '../lib/pwaInstall'
import { enableNotifications, notificationPermission } from '../lib/push'
import { useLanguage } from '../contexts/LanguageContext'

// بانر تثبيت لا يظهر كل زيارة: الإغلاق/«لاحقاً» يؤجل 14 يومًا ورفض
// نافذة المتصفح 30 يومًا (localStorage)، وزر التثبيت العلوي متاح
// دائمًا. ألوان الثيم (فاتح/داكن) ومكان فوق الشريط السفلي بهامش آمن.
const DAY = 24 * 60 * 60 * 1000
const SNOOZE_KEY = 'sahty-install-snooze-until'
const NOTIF_SNOOZE_KEY = 'sahty-notif-snooze-until'
const snoozed = (key) => { try { return Number(localStorage.getItem(key) || 0) > Date.now() } catch { return false } }
const snooze = (key, days) => { try { localStorage.setItem(key, String(Date.now() + days * DAY)) } catch { /* ignore */ } }
const shellClass = 'fixed inset-x-4 z-50 mx-auto max-h-[45dvh] overflow-y-auto rounded-2xl border p-4 shadow-2xl sm:max-w-md'
const shellStyle = { bottom: 'calc(5.5rem + env(safe-area-inset-bottom, 0px))', background: 'var(--surface)', color: 'var(--text)', borderColor: 'var(--border)' }
export default function InstallPrompt() {
  const { lang, t } = useLanguage()
  const { installed, canPrompt, isIOS } = usePwaInstall()
  const [dismissed, setDismissed] = useState(
    () => snoozed(SNOOZE_KEY)
  )
  const [declined, setDeclined] = useState(false)
  const [notifMessage, setNotifMessage] = useState('')
  const [notifDone, setNotifDone] = useState(
    () => snoozed(NOTIF_SNOOZE_KEY)
  )

  // أول تشغيل من الأيقونة بعد التثبيت: عرض تفعيل الإشعارات بضغطة مستخدم
  // (شرط المتصفحات، وعلى آيفون لا تعمل إلا من التطبيق المثبّت).
  if (installed && !notifDone && notificationPermission() === 'default') {
    const closeNotif = () => {
      snooze(NOTIF_SNOOZE_KEY, 14)
      setNotifDone(true)
    }
    return (
      <div className={shellClass} style={shellStyle} dir={lang === 'en' ? 'ltr' : 'rtl'}>
        <div className="flex items-start gap-3">
          <div className="rounded-xl p-2" style={{ background: 'var(--surface-2)', color: 'var(--brand)' }}><Bell className="h-5 w-5" /></div>
          <div className="flex-1 text-sm">
            <p className="font-bold">{t('فعّل إشعارات صحتي')}</p>
            <p className="mt-1" style={{ color: 'var(--text-muted)' }}>{t('تنبيهات الطوارئ وتأكيدات الحجز وتذكيرات الأدوية على جهازك.')}</p>
            {notifMessage && <p className="mt-2 text-xs" style={{ color: 'var(--text-muted)' }}>{t(notifMessage)}</p>}
            <div className="mt-3 flex gap-2">
              <button
                onClick={async () => {
                  const result = await enableNotifications()
                  if (result.ok) closeNotif()
                  else setNotifMessage(result.reason)
                }}
                className="min-h-10 rounded-xl px-4 py-2 text-xs font-bold" style={{ background: 'var(--brand)', color: 'var(--brand-contrast)' }}
              >
                {t('تفعيل الإشعارات')}
              </button>
              <button onClick={closeNotif} className="min-h-10 rounded-xl border px-4 py-2 text-xs font-bold" style={{ borderColor: 'var(--border)', color: 'var(--text)' }}>{t('لاحقاً')}</button>
            </div>
          </div>
          <button type="button" onClick={closeNotif} aria-label={t('إغلاق')} title={t('إغلاق')} className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg hover:bg-surface-2"><X className="h-5 w-5" /></button>
        </div>
      </div>
    )
  }

  if (installed || dismissed) return null

  const dismiss = (days = 14) => {
    snooze(SNOOZE_KEY, days)
    setDismissed(true)
  }

  const install = async () => {
    const outcome = await promptInstall()
    if (outcome === 'accepted') {
      // مع تثبيت التطبيق بشكل عام يُطلب إذن الإشعارات مباشرة.
      if (notificationPermission() === 'default') await enableNotifications()
      return // installed=true hides the banner
    }
    if (outcome === 'dismissed') { snooze(SNOOZE_KEY, 30); setDeclined(true) }
  }

  // The user declined from this banner: the native prompt is gone, so show
  // the retry note (the header button stays available for a later retry).
  if (declined && !canPrompt) {
    return (
      <div className={shellClass} style={shellStyle} dir={lang === 'en' ? 'ltr' : 'rtl'}>
        <div className="flex items-start gap-3">
          <div className="rounded-xl p-2" style={{ background: 'var(--surface-2)', color: 'var(--brand)' }}><Download className="h-5 w-5" /></div>
          <div className="flex-1 text-sm">
            <p className="font-bold">{t('رفضت التثبيت — لا مشكلة')}</p>
            <p className="mt-1" style={{ color: 'var(--text-muted)' }}>{t('يمكنك إعادة المحاولة في أي وقت من زر التثبيت في الأعلى.')}</p>
          </div>
          <button type="button" onClick={() => dismiss(14)} aria-label={t('إغلاق')} title={t('إغلاق')} className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg hover:bg-surface-2"><X className="h-5 w-5" /></button>
        </div>
      </div>
    )
  }

  // iOS Safari has no beforeinstallprompt: show manual instructions.
  if (!canPrompt && isIOS) {
    return (
      <div className={shellClass} style={shellStyle} dir={lang === 'en' ? 'ltr' : 'rtl'}>
        <div className="flex items-start gap-3">
          <div className="rounded-xl p-2" style={{ background: 'var(--surface-2)', color: 'var(--brand)' }}><Download className="h-5 w-5" /></div>
          <div className="flex-1 text-sm">
            <p className="font-bold">{t('ثبّت تطبيق صحتي على جهازك')}</p>
            <p className="mt-1" style={{ color: 'var(--text-muted)' }}>{t('من زر المشاركة')} <Share className="inline h-4 w-4" /> {t('اختر «إضافة إلى الشاشة الرئيسية» ليظهر التطبيق على شاشتك ويعمل بدون إنترنت.')}</p>
          </div>
          <button type="button" onClick={() => dismiss(14)} aria-label={t('إغلاق')} title={t('إغلاق')} className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg hover:bg-surface-2"><X className="h-5 w-5" /></button>
        </div>
      </div>
    )
  }

  if (!canPrompt) return null

  return (
    <div className={shellClass} style={shellStyle} dir={lang === 'en' ? 'ltr' : 'rtl'}>
      <div className="flex items-start gap-3">
        <div className="rounded-xl p-2" style={{ background: 'var(--surface-2)', color: 'var(--brand)' }}><Download className="h-5 w-5" /></div>
        <div className="flex-1 text-sm">
          <p className="font-bold">{t('ثبّت تطبيق صحتي على جهازك')}</p>
          <p className="mt-1" style={{ color: 'var(--text-muted)' }}>{t('يظهر على شاشتك الرئيسية ويعمل بدون إنترنت، ومع التثبيت سنطلب تفعيل الإشعارات لتصلك تنبيهات الطوارئ والحجز والأدوية.')}</p>
          <div className="mt-3 flex gap-2">
            <button onClick={install} className="min-h-10 rounded-xl px-4 py-2 text-xs font-bold" style={{ background: 'var(--brand)', color: 'var(--brand-contrast)' }}>{t('تثبيت التطبيق')}</button>
            <button onClick={() => dismiss(14)} className="min-h-10 rounded-xl border px-4 py-2 text-xs font-bold" style={{ borderColor: 'var(--border)', color: 'var(--text)' }}>{t('لاحقاً')}</button>
          </div>
        </div>
        <button type="button" onClick={() => dismiss(14)} aria-label={t('إغلاق')} title={t('إغلاق')} className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg hover:bg-surface-2"><X className="h-5 w-5" /></button>
      </div>
    </div>
  )
}
