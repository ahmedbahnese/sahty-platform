import { useEffect, useRef, useState } from 'react'
import { Camera, Check, Eye, ImagePlus, X, ZoomIn, ZoomOut } from 'lucide-react'
import {
  MAX_ZOOM_FACTOR, coverScale, cropRect, exportSize, initialCrop, moveCrop, zoomCrop,
} from '../lib/profilePhotoCrop'

// بند 14: دائرة الصورة الشخصية بالمنتصف — ضغطها يفتح قائمة
// (عرض الصورة / التقاط صورة / اختيار صورة)، وبعد الالتقاط أو الاختيار
// محرر حدود دائرية: تحريك بالسحب وتكبير بالقرص/العجلة/المنزلق،
// ثم حفظ ما داخل الدائرة بالضبط عبر onSave (آلية صورة الملف الحالية).
// الإلغاء أو فشل الحفظ لا يمسّ الصورة الحالية أبدًا.
const ACCEPT = '.jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp'
const ACCEPTED_TYPES = ['image/jpeg', 'image/png', 'image/webp']
// حد الرفع الحالي في الخادم 8 ميجابايت؛ PNG بلا فقد أولًا، وإن تجاوز
// الحد نعيد الترميز JPEG عالي الجودة بدل فشل الحفظ.
const MAX_UPLOAD_BYTES = 7.5 * 1024 * 1024

export default function ProfilePhotoEditor({ photoUrl, fallbackLetter, onSave, t }) {
  const [menuOpen, setMenuOpen] = useState(false)
  const [viewing, setViewing] = useState(false)
  const [editing, setEditing] = useState(null) // { url, width, height, frame, crop }
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState(null)
  const cameraInputRef = useRef(null)
  const galleryInputRef = useRef(null)
  const imageRef = useRef(null)
  const pointersRef = useRef(new Map())
  const pinchRef = useRef(null)

  const closeEditor = () => {
    if (editing?.url) URL.revokeObjectURL(editing.url)
    setEditing(null)
    setError(null)
    pointersRef.current.clear()
    pinchRef.current = null
  }

  // قفل تمرير الصفحة خلف العرض الكامل/المحرر، وEsc يغلق الأعلى.
  useEffect(() => {
    if (!viewing && !editing && !menuOpen) return undefined
    const previousOverflow = document.body.style.overflow
    if (viewing || editing) document.body.style.overflow = 'hidden'
    const onKey = event => {
      if (event.key !== 'Escape' || saving) return
      if (editing) closeEditor()
      else if (viewing) setViewing(false)
      else setMenuOpen(false)
    }
    document.addEventListener('keydown', onKey)
    return () => {
      document.body.style.overflow = previousOverflow
      document.removeEventListener('keydown', onKey)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [viewing, editing, menuOpen, saving])

  useEffect(() => () => { if (editing?.url) URL.revokeObjectURL(editing.url) }, [editing?.url])

  const openEditor = async file => {
    setMenuOpen(false)
    setError(null)
    if (!file) return
    if (file.type && !ACCEPTED_TYPES.includes(file.type)) {
      setError('تعذر قراءة الصورة — اختر صورة jpg أو png أو webp')
      return
    }
    const url = URL.createObjectURL(file)
    try {
      const img = new Image()
      img.src = url
      await img.decode()
      const frame = Math.max(200, Math.min(300, window.innerWidth - 72))
      setEditing({
        url,
        width: img.naturalWidth,
        height: img.naturalHeight,
        frame,
        crop: initialCrop(img.naturalWidth, img.naturalHeight, frame),
      })
    } catch {
      URL.revokeObjectURL(url)
      setError('تعذر قراءة الصورة — اختر صورة jpg أو png أو webp')
    }
  }

  const onPick = event => {
    const file = event.target.files?.[0]
    event.target.value = '' // اختيار نفس الصورة مجددًا يفتح المحرر
    openEditor(file)
  }

  const setCrop = updater => setEditing(current => (
    current ? { ...current, crop: updater(current.crop, current) } : current
  ))

  const framePoint = event => {
    const rect = event.currentTarget.getBoundingClientRect()
    return { x: event.clientX - rect.left, y: event.clientY - rect.top }
  }

  const onPointerDown = event => {
    event.currentTarget.setPointerCapture(event.pointerId)
    pointersRef.current.set(event.pointerId, framePoint(event))
    if (pointersRef.current.size === 2) {
      const [a, b] = [...pointersRef.current.values()]
      pinchRef.current = { distance: Math.hypot(a.x - b.x, a.y - b.y), scale: editing.crop.scale }
    }
  }

  const onPointerMove = event => {
    if (!pointersRef.current.has(event.pointerId) || !editing) return
    const previous = pointersRef.current.get(event.pointerId)
    const point = framePoint(event)
    pointersRef.current.set(event.pointerId, point)
    if (pointersRef.current.size === 2 && pinchRef.current) {
      const [a, b] = [...pointersRef.current.values()]
      const distance = Math.hypot(a.x - b.x, a.y - b.y)
      if (pinchRef.current.distance > 0) {
        const nextScale = pinchRef.current.scale * (distance / pinchRef.current.distance)
        setCrop((crop, current) => zoomCrop(crop, nextScale, current.width, current.height, current.frame, (a.x + b.x) / 2, (a.y + b.y) / 2))
      }
    } else if (pointersRef.current.size === 1) {
      setCrop((crop, current) => moveCrop(crop, point.x - previous.x, point.y - previous.y, current.width, current.height, current.frame))
    }
  }

  const onPointerEnd = event => {
    pointersRef.current.delete(event.pointerId)
    if (pointersRef.current.size < 2) pinchRef.current = null
  }

  const save = async () => {
    if (!editing || saving) return
    setSaving(true)
    setError(null)
    try {
      const { sx, sy, size } = cropRect(editing.crop, editing.width, editing.height, editing.frame)
      const out = exportSize(size)
      const canvas = document.createElement('canvas')
      canvas.width = out
      canvas.height = out
      const context = canvas.getContext('2d')
      context.imageSmoothingEnabled = true
      context.imageSmoothingQuality = 'high'
      context.drawImage(imageRef.current, sx, sy, size, size, 0, 0, out, out)
      let blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'))
      let name = 'profile-photo.png'
      if (blob && blob.size > MAX_UPLOAD_BYTES) {
        blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.95))
        name = 'profile-photo.jpg'
      }
      if (!blob) throw new Error('تعذر تجهيز الصورة للحفظ')
      await onSave(new File([blob], name, { type: blob.type }))
      closeEditor()
    } catch (saveError) {
      // يبقى المحرر مفتوحًا بقصّته كما هي، والصورة الحالية لم تتغير.
      setError(saveError.message || 'تعذر حفظ الصورة')
    } finally {
      setSaving(false)
    }
  }

  const minScale = editing ? coverScale(editing.width, editing.height, editing.frame) : 1
  const menuItemClass = 'flex w-full items-center gap-2.5 px-4 py-3 text-start text-sm font-semibold text-ink disabled:opacity-50'

  return (
    <div className="flex flex-col items-center">
      <div className="relative">
        <button
          type="button"
          onClick={() => setMenuOpen(open => !open)}
          aria-haspopup="menu"
          aria-expanded={menuOpen}
          aria-label={t('الصورة الشخصية')}
          className="relative block h-24 w-24 rounded-full outline-none focus-visible:ring-2"
          style={{ '--tw-ring-color': 'var(--brand)' }}
        >
          {photoUrl
            ? <img src={photoUrl} alt={t('الصورة الشخصية')} className="h-24 w-24 rounded-full border object-cover" style={{ borderColor: 'var(--border)' }} />
            : (
              <span className="flex h-24 w-24 items-center justify-center rounded-full text-3xl font-bold"
                style={{ background: 'var(--surface-2)', color: 'var(--brand)' }}>
                {(fallbackLetter || 'U').charAt(0).toUpperCase()}
              </span>
            )}
          <span className="absolute bottom-0 flex h-8 w-8 items-center justify-center rounded-full border-2"
            style={{ insetInlineEnd: 0, background: 'var(--brand)', color: 'var(--brand-contrast)', borderColor: 'var(--surface)' }}>
            <Camera className="h-4 w-4" aria-hidden="true" />
          </span>
        </button>

        {menuOpen && (
          <>
            <div className="fixed inset-0 z-40" onClick={() => setMenuOpen(false)} aria-hidden="true" />
            <div role="menu" aria-label={t('الصورة الشخصية')}
              className="absolute left-1/2 top-full z-50 mt-2 w-56 -translate-x-1/2 overflow-hidden rounded-2xl border shadow-lg"
              style={{ background: 'var(--surface)', borderColor: 'var(--border)' }}>
              <button type="button" role="menuitem" disabled={!photoUrl} className={menuItemClass}
                onClick={() => { setMenuOpen(false); setViewing(true) }}>
                <Eye className="h-4 w-4 shrink-0" style={{ color: 'var(--brand)' }} /> {t('عرض الصورة')}
              </button>
              <button type="button" role="menuitem" className={menuItemClass}
                onClick={() => { setMenuOpen(false); cameraInputRef.current?.click() }}>
                <Camera className="h-4 w-4 shrink-0" style={{ color: 'var(--brand)' }} /> {t('التقاط صورة')}
              </button>
              <button type="button" role="menuitem" className={menuItemClass}
                onClick={() => { setMenuOpen(false); galleryInputRef.current?.click() }}>
                <ImagePlus className="h-4 w-4 shrink-0" style={{ color: 'var(--brand)' }} /> {t('اختيار صورة')}
              </button>
            </div>
          </>
        )}
      </div>

      <p className="mt-2 text-sm font-semibold text-ink">{t('الصورة الشخصية')}</p>
      <p className="mt-0.5 text-center text-xs text-ink-muted">{t('هتتضغط تلقائياً لأصغر حجم مع الحفاظ على وضوحها')}</p>
      {error && !editing && (
        <p className="mt-1 text-center text-xs font-semibold" style={{ color: 'var(--danger)' }}>{t(error)}</p>
      )}

      {/* التقاط بالكاميرا على الهاتف، واختيار من المعرض/الملفات */}
      <input ref={cameraInputRef} type="file" accept={ACCEPT} capture="user" onChange={onPick} className="hidden" aria-hidden="true" tabIndex={-1} />
      <input ref={galleryInputRef} type="file" accept={ACCEPT} onChange={onPick} className="hidden" aria-hidden="true" tabIndex={-1} />

      {viewing && photoUrl && (
        <div role="dialog" aria-modal="true" aria-label={t('عرض الصورة')}
          className="fixed inset-0 z-[70] flex items-center justify-center p-4"
          style={{ background: 'color-mix(in srgb, var(--brand-ink) 88%, transparent)' }}
          onClick={() => setViewing(false)}>
          <img src={photoUrl} alt={t('الصورة الشخصية')} className="max-h-[85dvh] max-w-[92vw] rounded-2xl object-contain" />
          <button type="button" aria-label={t('إغلاق')} onClick={() => setViewing(false)}
            className="absolute top-4 flex h-10 w-10 items-center justify-center rounded-full"
            style={{ insetInlineEnd: '1rem', background: 'var(--surface)', color: 'var(--text)' }}>
            <X className="h-5 w-5" />
          </button>
        </div>
      )}

      {editing && (
        <div role="dialog" aria-modal="true" aria-label={t('تعديل الصورة الشخصية')}
          className="fixed inset-0 z-[70] flex items-center justify-center overflow-y-auto p-4"
          style={{ background: 'color-mix(in srgb, var(--brand-ink) 72%, transparent)' }}>
          <div className="w-full max-w-sm rounded-3xl border p-4 shadow-xl"
            style={{ background: 'var(--surface)', borderColor: 'var(--border)' }}>
            <div className="mb-3 flex items-center justify-between">
              <h3 className="font-bold text-ink">{t('تعديل الصورة الشخصية')}</h3>
              <button type="button" aria-label={t('إلغاء')} disabled={saving} onClick={closeEditor}
                className="flex h-9 w-9 items-center justify-center rounded-full disabled:opacity-50"
                style={{ background: 'var(--surface-2)', color: 'var(--text)' }}>
                <X className="h-4 w-4" />
              </button>
            </div>

            <div
              className="relative mx-auto cursor-move touch-none select-none overflow-hidden rounded-2xl"
              style={{ width: editing.frame, height: editing.frame, background: 'var(--surface-2)' }}
              onPointerDown={onPointerDown}
              onPointerMove={onPointerMove}
              onPointerUp={onPointerEnd}
              onPointerCancel={onPointerEnd}
              onWheel={event => {
                const point = framePoint(event)
                setCrop((crop, current) => zoomCrop(crop, crop.scale * Math.exp(-event.deltaY * 0.0015), current.width, current.height, current.frame, point.x, point.y))
              }}
            >
              <img
                ref={imageRef}
                src={editing.url}
                alt=""
                draggable={false}
                className="pointer-events-none absolute left-0 top-0 max-w-none"
                style={{
                  width: editing.width * editing.crop.scale,
                  height: editing.height * editing.crop.scale,
                  transform: `translate(${editing.crop.x}px, ${editing.crop.y}px)`,
                }}
              />
              {/* حدود الدائرة الظاهرة: ما داخلها هو ما سيُحفظ بالضبط */}
              <div aria-hidden="true" className="pointer-events-none absolute inset-0 rounded-full border-2"
                style={{
                  borderColor: 'var(--brand-contrast)',
                  boxShadow: '0 0 0 9999px color-mix(in srgb, var(--brand-ink) 55%, transparent)',
                }} />
            </div>

            <p className="mt-3 text-center text-xs text-ink-muted">{t('حرّك الصورة وكبّرها حتى تظهر كما تريد داخل الدائرة')}</p>

            <div className="mt-2 flex items-center gap-2">
              <button type="button" aria-label={t('تصغير الصورة')} disabled={saving}
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full disabled:opacity-50"
                style={{ background: 'var(--surface-2)', color: 'var(--brand)' }}
                onClick={() => setCrop((crop, current) => zoomCrop(crop, crop.scale / 1.2, current.width, current.height, current.frame))}>
                <ZoomOut className="h-4 w-4" />
              </button>
              <input
                type="range"
                aria-label={t('التكبير')}
                min={minScale}
                max={minScale * MAX_ZOOM_FACTOR}
                step={(minScale * (MAX_ZOOM_FACTOR - 1)) / 100}
                value={editing.crop.scale}
                disabled={saving}
                onChange={event => setCrop((crop, current) => zoomCrop(crop, Number(event.target.value), current.width, current.height, current.frame))}
                className="min-w-0 flex-1"
                style={{ accentColor: 'var(--brand)' }}
              />
              <button type="button" aria-label={t('التكبير')} disabled={saving}
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full disabled:opacity-50"
                style={{ background: 'var(--surface-2)', color: 'var(--brand)' }}
                onClick={() => setCrop((crop, current) => zoomCrop(crop, crop.scale * 1.2, current.width, current.height, current.frame))}>
                <ZoomIn className="h-4 w-4" />
              </button>
            </div>

            {error && (
              <p className="mt-2 text-center text-xs font-semibold" style={{ color: 'var(--danger)' }}>{t(error)}</p>
            )}

            <div className="mt-4 flex gap-2">
              <button type="button" disabled={saving} onClick={closeEditor}
                className="flex-1 rounded-xl border px-4 py-2.5 text-sm font-semibold disabled:opacity-50"
                style={{ borderColor: 'var(--border)', color: 'var(--text)' }}>
                {t('إلغاء')}
              </button>
              <button type="button" disabled={saving} onClick={save}
                className="flex flex-1 items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold disabled:opacity-60"
                style={{ background: 'var(--brand)', color: 'var(--brand-contrast)' }}>
                <Check className="h-4 w-4" /> {saving ? t('جارٍ الرفع...') : t('حفظ الصورة')}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
