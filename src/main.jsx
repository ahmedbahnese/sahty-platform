import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'

if ('serviceWorker' in navigator && window.location.protocol === 'https:') {
  // updateViaCache 'none': always check for a newer worker on open so a
  // fresh deploy (and its precache) reaches the installed app promptly.
  navigator.serviceWorker.register('/sw.js', { updateViaCache: 'none' }).catch(() => {})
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

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
