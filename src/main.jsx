import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import AppErrorBoundary, { clearShellCaches } from './components/AppErrorBoundary.jsx'
import { installNotificationSoundUnlock, playNotificationSound, categoryForNotification } from './lib/notificationSound.js'

if ('serviceWorker' in navigator && window.location.protocol === 'https:') {
  // updateViaCache 'none': always check for a newer worker on open so a
  // fresh deploy (and its precache) reaches the installed app promptly.
  navigator.serviceWorker.register('/sw.js', { updateViaCache: 'none' })
    .then(registration => registration.update())
    .catch(() => {})
}

// صوت الإشعارات: فك حظر الصوت عند أول تفاعل، وتشغيل نغمة
// الإشعار عند وصول Push والموقع مفتوح (حسب إعدادات المستخدم).
installNotificationSoundUnlock()
if ('serviceWorker' in navigator) {
  navigator.serviceWorker.addEventListener('message', (event) => {
    if (event.data?.type === 'SAHTY_PUSH_SOUND') {
      playNotificationSound(categoryForNotification(event.data))
    }
  })
}

// رسائل تحقق بلغة التطبيق بدل فقاعات المتصفح الإنجليزية
document.addEventListener('invalid', (event) => {
  const el = event.target
  if (!(el instanceof HTMLInputElement || el instanceof HTMLSelectElement || el instanceof HTMLTextAreaElement)) return
  const ar = document.documentElement.lang !== 'en'
  let message = ''
  if (el.validity.valueMissing) message = ar ? 'الحقل ده مطلوب' : 'This field is required'
  else if (el.validity.typeMismatch && el.type === 'email') message = ar ? 'اكتب بريدًا إلكترونيًا صحيحًا' : 'Enter a valid email address'
  else if (el.validity.tooShort) message = ar ? `قصير جدًا — على الأقل ${el.minLength} أحرف` : `Too short — at least ${el.minLength} characters`
  else if (el.validity.patternMismatch) message = ar ? 'الصيغة غير صحيحة' : 'Invalid format'
  else if (el.validity.rangeUnderflow || el.validity.rangeOverflow) message = ar ? 'القيمة خارج النطاق المسموح' : 'Value out of range'
  el.setCustomValidity(message)
}, true)
document.addEventListener('input', (event) => {
  if (event.target && event.target.setCustomValidity) event.target.setCustomValidity('')
}, true)

// فشل تحميل جزء بعد تحديث الموقع (chunk قديم اختفى): استرداد تلقائي
// واحد بمسح كاش الواجهة وإعادة التحميل، وحارس زمني يمنع حلقة إعادة.
window.addEventListener('vite:preloadError', (event) => {
  event.preventDefault()
  let last = 0
  try { last = Number(sessionStorage.getItem('sahty-chunk-recovery') || 0) } catch { /* ignore */ }
  if (Date.now() - last < 60000) return
  try { sessionStorage.setItem('sahty-chunk-recovery', String(Date.now())) } catch { /* ignore */ }
  clearShellCaches().finally(() => window.location.reload())
})

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <AppErrorBoundary>
      <App />
    </AppErrorBoundary>
  </StrictMode>,
)
// علامة نجاح البدء لحارس index.html: لا تظهر رسالة التأخير بعدها.
window.__sahtyBooted = true
if (window.__sahtyBootWatchdog) clearTimeout(window.__sahtyBootWatchdog)
