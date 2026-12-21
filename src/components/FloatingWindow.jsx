import { useCallback, useEffect, useRef, useState } from 'react'
import { GripVertical, Minus, Maximize2, X } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

// نافذة عائمة قابلة للسحب — نفس نمط FloatingAIChat (سحب من الرأس، تصغير،
// إغلاق بـ Escape)، بدون خلفية معتمة حتى تبقى لوحة التحكم ظاهرة خلفها.
// لا تستخدم Radix Dialog: نمط واحد ثابت لكل النوافذ العائمة في الموقع.
export default function FloatingWindow({ title, icon: Icon, onClose, children, footer, wide }) {
  const { t } = useLanguage()
  const [isMinimized, setIsMinimized] = useState(false)
  const [position, setPosition] = useState(null) // {x, y} بالبكسل؛ null = في المنتصف أعلى الصفحة
  const [dragging, setDragging] = useState(false)
  const dragOffset = useRef({ x: 0, y: 0 })
  const windowRef = useRef(null)

  const width = wide ? 560 : 440

  // تمركز أولي عند الفتح (أعلى الصفحة تحت الشريط العلوي، وفوق شريط الهاتف السفلي)
  useEffect(() => {
    const w = Math.min(width, window.innerWidth - 16)
    setPosition({
      x: Math.max(8, Math.round((window.innerWidth - w) / 2)),
      // منتصف الشاشة على سطح المكتب، وتحت الشريط العلوي على الهاتف
      y: window.innerWidth >= 768
        ? Math.max(72, Math.round((window.innerHeight - Math.min(window.innerHeight * 0.8, 640)) / 2))
        : 80,
    })
  }, [width])

  // إغلاق بمفتاح Escape
  useEffect(() => {
    const onKeyDown = (e) => { if (e.key === 'Escape') onClose?.() }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [onClose])

  // إبقاء النافذة داخل الشاشة عند تغيير حجمها
  useEffect(() => {
    const clamp = () => {
      setPosition(current => {
        if (!current) return current
        const el = windowRef.current
        const w = el?.offsetWidth || Math.min(width, window.innerWidth - 16)
        const h = el?.offsetHeight || 200
        return {
          x: Math.max(0, Math.min(current.x, window.innerWidth - w - 8)),
          y: Math.max(72, Math.min(current.y, window.innerHeight - h - 76)),
        }
      })
    }
    window.addEventListener('resize', clamp)
    return () => window.removeEventListener('resize', clamp)
  }, [width])

  const handleHeaderMouseDown = useCallback((e) => {
    if (e.target.closest('button') || e.target.closest('input') || e.target.closest('textarea') || e.target.closest('select')) return
    if (!windowRef.current) return
    const rect = windowRef.current.getBoundingClientRect()
    dragOffset.current = { x: e.clientX - rect.left, y: e.clientY - rect.top }
    setDragging(true)
    e.preventDefault()
  }, [])

  const handleHeaderTouchStart = useCallback((e) => {
    if (e.target.closest('button') || e.target.closest('input') || e.target.closest('textarea') || e.target.closest('select')) return
    if (!windowRef.current) return
    const touch = e.touches[0]
    const rect = windowRef.current.getBoundingClientRect()
    dragOffset.current = { x: touch.clientX - rect.left, y: touch.clientY - rect.top }
    setDragging(true)
  }, [])

  useEffect(() => {
    if (!dragging) return
    const onMouseMove = (e) => {
      const el = windowRef.current
      const w = el?.offsetWidth || width
      const h = el?.offsetHeight || 200
      setPosition({
        x: Math.max(0, Math.min(e.clientX - dragOffset.current.x, window.innerWidth - w)),
        y: Math.max(72, Math.min(e.clientY - dragOffset.current.y, window.innerHeight - h - 76)),
      })
    }
    const onMouseUp = () => setDragging(false)
    document.addEventListener('mousemove', onMouseMove)
    document.addEventListener('mouseup', onMouseUp)
    return () => {
      document.removeEventListener('mousemove', onMouseMove)
      document.removeEventListener('mouseup', onMouseUp)
    }
  }, [dragging, width])

  useEffect(() => {
    if (!dragging) return
    const onTouchMove = (e) => {
      const touch = e.touches[0]
      const el = windowRef.current
      const w = el?.offsetWidth || width
      const h = el?.offsetHeight || 200
      e.preventDefault()
      setPosition({
        x: Math.max(0, Math.min(touch.clientX - dragOffset.current.x, window.innerWidth - w)),
        y: Math.max(72, Math.min(touch.clientY - dragOffset.current.y, window.innerHeight - h - 76)),
      })
    }
    const onTouchEnd = () => setDragging(false)
    document.addEventListener('touchmove', onTouchMove, { passive: false })
    document.addEventListener('touchend', onTouchEnd)
    return () => {
      document.removeEventListener('touchmove', onTouchMove)
      document.removeEventListener('touchend', onTouchEnd)
    }
  }, [dragging, width])

  const style = position
    ? { position: 'fixed', left: position.x, top: position.y, zIndex: 90, width: `min(${width}px, calc(100vw - 16px))` }
    : { position: 'fixed', left: '50%', top: 80, transform: 'translateX(-50%)', zIndex: 90, width: `min(${width}px, calc(100vw - 16px))` }

  return (
    <div
      ref={windowRef}
      style={style}
      role="dialog"
      aria-modal="false"
      aria-label={t(title)}
      className="overflow-hidden rounded-2xl border border-gray-200 bg-white shadow-2xl"
    >
      {/* الرأس — منطقة السحب */}
      <div
        className="flex items-center justify-between gap-2 px-4 py-3 select-none"
        style={{ background: 'linear-gradient(135deg, #0f2444 0%, #2563eb 100%)', cursor: dragging ? 'grabbing' : 'grab' }}
        onMouseDown={handleHeaderMouseDown}
        onTouchStart={handleHeaderTouchStart}
      >
        <div className="flex min-w-0 items-center gap-2">
          <GripVertical className="h-4 w-4 shrink-0 text-white/50" />
          {Icon && <Icon className="h-4 w-4 shrink-0 text-white" />}
          <p className="truncate text-sm font-bold text-white">{t(title)}</p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            onClick={() => setIsMinimized(v => !v)}
            className="rounded-lg p-1.5 text-white/70 transition-colors hover:bg-white/10 hover:text-white"
            title={isMinimized ? t('تكبير') : t('تصغير')}
            aria-label={isMinimized ? t('تكبير النافذة') : t('تصغير النافذة')}
          >
            {isMinimized ? <Maximize2 className="h-4 w-4" /> : <Minus className="h-4 w-4" />}
          </button>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-white/70 transition-colors hover:bg-white/10 hover:text-white"
            title={t('إغلاق')}
            aria-label={t('إغلاق النافذة')}
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      </div>

      {!isMinimized && (
        <>
          <div className="overflow-y-auto p-5" style={{ maxHeight: 'min(520px, calc(100vh - 180px))' }}>
            {children}
          </div>
          {footer && (
            <div className="border-t border-gray-100 bg-gray-50/60 px-5 py-3">
              {footer}
            </div>
          )}
        </>
      )}
    </div>
  )
}
