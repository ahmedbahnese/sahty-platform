import { useState, useEffect, useRef, useCallback } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Bell, BellRing, Check, Calendar, Droplets, Activity, AlertCircle, X, Volume2, RefreshCw } from 'lucide-react'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'
import { exactTimeAgo, formatCairoDateTime } from '../lib/dateFormat'
import { categoryForNotification, playNotificationSound } from '../lib/notificationSound'

const TYPE_ICON = {
  appointment: Calendar,
  blood_bank:  Droplets,
  system:      Activity,
}
// ألوان من توكينز المرحلة 1 فقط
const TYPE_COLOR = {
  appointment: 'var(--info)',
  blood_bank:  'var(--danger)',
  system:      'var(--text-muted)',
}

export default function NotificationBell() {
  const { t, lang } = useLanguage()
  const navigate = useNavigate()
  const { isAuthenticated, token } = useAuth()
  const [unread, setUnread]           = useState(0)
  const [notifications, setNotifs]    = useState([])
  const [open, setOpen]               = useState(false)
  const [loading, setLoading]         = useState(false)
  const [panelTop, setPanelTop]       = useState(null)
  const [nowTick, setNowTick]         = useState(() => Date.now())
  const [mutedUntil, setMutedUntil]   = useState(() => Number(localStorage.getItem('sehaty_notifications_mute_until') || 0))
  const dropdownRef = useRef(null)
  const buttonRef   = useRef(null)
  const pollRef     = useRef(null)
  const knownUnreadRef = useRef(null)

  const authHeaders = useCallback(() => ({
    'Content-Type': 'application/json',
    Authorization: `Bearer ${token}`,
  }), [token])

  // Poll unread count every 30 seconds
  const fetchUnread = useCallback(async () => {
    if (!isAuthenticated || !token) return
    try {
      const res = await fetch('/api/notifications/unread-count', { headers: authHeaders() })
      if (res.ok) {
        const data = await res.json()
        const count = data.unread_count || 0
        setUnread(count)
        // إشعار جديد وصل والموقع مفتوح: نغمة نوعه حسب إعدادات الصوت.
        // أول قراءة لا تُسمَع (إشعارات قديمة)، والزيادة فقط تُسمَع مرة.
        if (knownUnreadRef.current !== null && count > knownUnreadRef.current) {
          try {
            const listRes = await fetch('/api/notifications?per_page=1', { headers: authHeaders() })
            const list = listRes.ok ? await listRes.json() : null
            const newest = list?.notifications?.[0]
            playNotificationSound(newest ? categoryForNotification(newest) : 'system')
          } catch { playNotificationSound('system') }
        }
        knownUnreadRef.current = count
      }
    } catch { /* silent */ }
  }, [isAuthenticated, token, authHeaders])

  useEffect(() => {
    fetchUnread()
    pollRef.current = setInterval(fetchUnread, 30_000)
    return () => clearInterval(pollRef.current)
  }, [fetchUnread])

  const enableBrowserNotifications = async () => {
    if (!('Notification' in window)) return
    const permission = await Notification.requestPermission()
    if (permission === 'granted') {
      new Notification(t('صحتي'), { body: t('سيتم عرض تنبيهاتك المهمة هنا.') })
    }
  }

  // الوقت النسبي يتحدث حيًا أثناء فتح اللوحة.
  useEffect(() => {
    if (!open) return
    setNowTick(Date.now())
    const timer = setInterval(() => setNowTick(Date.now()), 30_000)
    return () => clearInterval(timer)
  }, [open])

  // Close on outside click / Escape (الموبايل والديسكتوب)
  useEffect(() => {
    if (!open) return
    const handler = (e) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target)) {
        setOpen(false)
      }
    }
    const onKey = (e) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', handler)
    document.addEventListener('touchstart', handler)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', handler)
      document.removeEventListener('touchstart', handler)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  // تحميل القائمة بحد أقصى 8 ثوانٍ للسبينر؛ بعدها (أو عند الخطأ)
  // تظهر الحالة الفاضية مع زر «تحديث» بدل سبينر لا ينتهي.
  const loadNotifications = useCallback(async () => {
    setLoading(true)
    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), 8000)
    try {
      const res = await fetch('/api/notifications?per_page=15', {
        headers: authHeaders(),
        signal: controller.signal,
      })
      if (res.ok) {
        const data = await res.json()
        setNotifs(data.notifications || [])
        setUnread(data.unread_count || 0)
      }
    } catch { /* مهلة/خطأ: الحالة الفاضية + تحديث */ }
    clearTimeout(timer)
    setLoading(false)
  }, [authHeaders])

  const openDropdown = () => {
    if (!open) {
      // الموبايل: البانل fixed، فنحسب مكانه تحت الجرس بـ8px فعليًا
      // (يغطي وجود شريط إعلان فوق الهيدر). الديسكتوب absolute من CSS.
      if (window.innerWidth < 1024 && buttonRef.current) {
        setPanelTop(buttonRef.current.getBoundingClientRect().bottom + 8)
      } else {
        setPanelTop(null)
      }
      loadNotifications()
    }
    setOpen(o => !o)
  }

  const markAllRead = async () => {
    try {
      await fetch('/api/notifications/mark-read', {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify({}),
      })
      setNotifs(prev => prev.map(n => ({ ...n, is_read: true })))
      setUnread(0)
      knownUnreadRef.current = 0
    } catch { /* silent */ }
  }

  const markOne = async (notification) => {
    try {
      await fetch('/api/notifications/mark-read', {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify({ ids: [notification.id] }),
      })
      setNotifs(prev => prev.map(n => n.id === notification.id ? { ...n, is_read: true } : n))
      if (!notification.is_read) setUnread(prev => Math.max(0, prev - 1))
    } catch { /* silent */ }
  }

  // الضغط على الإشعار رابط لصفحة الحدث نفسه، ويعلّمه مقروءًا.
  const openNotification = (notification) => {
    markOne(notification)
    setOpen(false)
    navigate(notification.target_url || '/dashboard')
  }

  const toggleMute = (hours) => {
    const until = hours > 0 ? Date.now() + hours * 60 * 60 * 1000 : 0
    setMutedUntil(until)
    if (until) localStorage.setItem('sehaty_notifications_mute_until', String(until))
    else localStorage.removeItem('sehaty_notifications_mute_until')
  }

  const deleteNotif = async (e, id) => {
    e.stopPropagation()
    try {
      await fetch(`/api/notifications/${id}`, { method: 'DELETE', headers: authHeaders() })
      setNotifs(prev => {
        const removed = prev.find(n => n.id === id)
        if (removed && !removed.is_read) setUnread(u => Math.max(0, u - 1))
        return prev.filter(n => n.id !== id)
      })
    } catch { /* silent */ }
  }

  if (!isAuthenticated) return null

  return (
    <div className="relative shrink-0" ref={dropdownRef}>
      {/* Bell button */}
      <button
        ref={buttonRef}
        type="button"
        onClick={openDropdown}
        className="relative flex h-11 w-11 items-center justify-center rounded-xl transition-colors hover:bg-(--surface-2)"
        style={{ color: 'var(--text-muted)' }}
        aria-label={t('الإشعارات')}
        aria-expanded={open}
      >
        {unread > 0 ? (
          <BellRing className="h-5 w-5" style={{ color: 'var(--brand)' }} />
        ) : (
          <Bell className="h-5 w-5" />
        )}
        {unread > 0 && (
          <span className="absolute -top-0.5 -end-0.5 flex h-[18px] min-w-[18px] items-center justify-center rounded-full px-1 text-[10px] font-bold"
            style={{ background: 'var(--danger-solid)', color: 'var(--brand-contrast)' }}>
            {unread > 99 ? '99+' : unread}
          </span>
        )}
      </button>

      {/* Dropdown — الموضع والحجم في .sahty-notification-panel (App.css) */}
      {open && (
        <div className="sahty-notification-panel z-50 overflow-hidden rounded-2xl shadow-2xl"
          style={panelTop != null ? { top: `${panelTop}px` } : undefined}
          role="dialog" aria-label={t('الإشعارات')}>

          {/* Header */}
          <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3" style={{ borderBottom: '1px solid var(--border)' }}>
            <div className="flex items-center gap-2">
              <h3 className="text-sm font-bold" style={{ color: 'var(--text)' }}>{t('الإشعارات')}</h3>
              {'Notification' in window && Notification.permission !== 'granted' && (
                <button onClick={enableBrowserNotifications} className="text-xs hover:underline" style={{ color: 'var(--brand)' }}>
                  {t('تفعيل المتصفح')}
                </button>
              )}
            </div>
            <div className="flex items-center gap-2">
              {mutedUntil > Date.now() ? <button onClick={() => toggleMute(0)} className="flex items-center gap-1 text-xs" style={{ color: 'var(--warning)' }}><Volume2 className="h-3.5 w-3.5" /> {t('إلغاء الصمت')}</button> : <select onChange={e => toggleMute(Number(e.target.value))} defaultValue="" aria-label={t('صمت')} className="rounded-lg px-1.5 py-1 text-[10px]" style={{ border: '1px solid var(--border)', background: 'var(--surface)', color: 'var(--text-muted)' }}><option value="">{t('صمت')}</option><option value="1">{t('ساعة')}</option><option value="4">{t('4 ساعات')}</option><option value="8">{t('8 ساعات')}</option></select>}
              {unread > 0 && (
              <button onClick={markAllRead}
                className="flex items-center gap-1 text-xs transition-colors" style={{ color: 'var(--brand)' }}>
                <Check className="h-3.5 w-3.5" />
                {t('تعيين الكل كمقروء')}
              </button>
              )}
            </div>
          </div>

          {/* List */}
          <div className="min-h-0 flex-1 overflow-y-auto">
            {loading ? (
              <div className="flex items-center justify-center py-10" role="status" aria-label={t('جارٍ التحميل...')}>
                <div className="h-6 w-6 animate-spin rounded-full border-2"
                  style={{ borderColor: 'var(--border)', borderTopColor: 'var(--brand)' }} />
              </div>
            ) : notifications.length === 0 ? (
              <div className="flex flex-col items-center justify-center gap-2 py-10" style={{ color: 'var(--text-muted)' }}>
                <Bell className="h-8 w-8 opacity-30" />
                <p className="text-sm">{t('مفيش إشعارات جديدة')}</p>
                <button type="button" onClick={loadNotifications}
                  className="mt-1 flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-bold transition-colors hover:bg-(--surface-2)"
                  style={{ color: 'var(--brand)', border: '1px solid var(--border)' }}>
                  <RefreshCw className="h-3.5 w-3.5" />
                  {t('تحديث')}
                </button>
              </div>
            ) : (
              notifications.map(n => {
                const Icon = TYPE_ICON[n.type] || AlertCircle
                const color = TYPE_COLOR[n.type] || 'var(--text-muted)'
                return (
                  <div
                    key={n.id}
                    role="link"
                    tabIndex={0}
                    onClick={() => openNotification(n)}
                    onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openNotification(n) } }}
                    className="group flex cursor-pointer items-start gap-3 px-4 py-3 transition-colors hover:bg-(--surface-2)"
                    style={{
                      borderBottom: '1px solid var(--border)',
                      background: !n.is_read ? 'var(--info-surface)' : undefined,
                    }}
                  >
                    <div className="mt-0.5 shrink-0" style={{ color }}>
                      <Icon className="h-4 w-4" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="break-words text-xs font-semibold leading-relaxed" style={{ color: 'var(--text)' }}>
                        {t(n.title)}
                      </p>
                      <p className="mt-0.5 break-words text-xs leading-relaxed" style={{ color: 'var(--text-muted)' }}>
                        {t(n.message)}
                      </p>
                      <p className="mt-1 text-[10px]" style={{ color: 'var(--text-muted)' }}>
                        {exactTimeAgo(n.created_at, t, nowTick)}
                        {' · '}
                        {formatCairoDateTime(n.created_at, lang)}
                        {' '}
                        {t('بتوقيت القاهرة')}
                      </p>
                    </div>
                    <div className="flex shrink-0 flex-col items-center gap-1">
                      {!n.is_read && (
                        <span className="mt-1 h-2 w-2 rounded-full" style={{ background: 'var(--brand)' }} />
                      )}
                      <button
                        onClick={(e) => deleteNotif(e, n.id)}
                        className="rounded p-0.5 transition-colors"
                        style={{ color: 'var(--text-muted)' }}
                        aria-label={t('حذف الإشعار')}
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </div>
                  </div>
                )
              })
            )}
          </div>

          {/* Footer */}
          {notifications.length > 0 && (
            <div className="px-4 py-2 text-center" style={{ borderTop: '1px solid var(--border)' }}>
              <Link to="/dashboard"
                className="text-xs font-medium hover:underline" style={{ color: 'var(--brand)' }}
                onClick={() => setOpen(false)}>
                {t('عرض جميع الإشعارات')}
              </Link>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
