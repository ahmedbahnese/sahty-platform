// ضغط الصور في المتصفح قبل الرفع — نفس قاعدة الملف الطبي:
// أبعاد قصوى 2048px وجودة 0.88 حتى تفضل نصوص التحاليل والأشعة مقروءة،
// والصورة الصغيرة أصلاً تمر كما هي. الهدف الأساسي: صورة موبايل كبيرة
// (5MB+) كانت بتترفض 413 من Vercel قبل ما توصل الخادم أصلاً.
//
// الإخراج WebP، ولو المتصفح لا يدعم إخراج WebP من canvas (سفاري)
// نرجع JPEG تلقائياً. صور HEIC/HEIF (آيفون): نحاول فكّها بالمتصفح
// (سفاري بيفكّها) وتحويلها JPEG/WebP، ولو فشل الفك نرمي خطأ عربياً
// واضحاً يطلب JPG/PNG بدل فشل صامت أو رفض من الخادم.
// ملفات PDF تمر كما هي مع فحص حجم ~4MB (حد جسم الطلب) ورسالة عربية.
//
// الإرجاع: { file, previewUrl, originalSize, finalSize, isPdf }
// previewUrl رابط object URL للمعاينة (null للـPDF) — على المستدعي
// إلغاؤه بـ URL.revokeObjectURL عند الحذف/الاستبدال.

export const MAX_IMAGE_DIM = 2048
export const IMAGE_QUALITY = 0.88
export const MAX_PDF_BYTES = 4 * 1024 * 1024
const SMALL_IMAGE_BYTES = 300 * 1024

export function formatFileSize(bytes) {
  if (!Number.isFinite(bytes)) return ''
  if (bytes < 1024) return `${bytes} بايت`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} كيلوبايت`
  return `${(bytes / (1024 * 1024)).toFixed(1)} ميجابايت`
}

function isPdfFile(file) {
  return file.type === 'application/pdf' || /\.pdf$/i.test(file.name || '')
}

function isHeicFile(file) {
  return /image\/(heic|heif)/i.test(file.type || '') || /\.(heic|heif)$/i.test(file.name || '')
}

function looksLikeImage(file) {
  return (file.type || '').startsWith('image/')
    || /\.(jpe?g|png|gif|webp|bmp|avif|heic|heif)$/i.test(file.name || '')
}

// فك الصورة: createImageBitmap أولاً، ولو فشل (بعض المتصفحات مع HEIC)
// نجرب عنصر <img>. الإرجاع { source, width, height, cleanup }.
async function decodeImage(file) {
  if (typeof createImageBitmap === 'function') {
    try {
      const bitmap = await createImageBitmap(file)
      return {
        source: bitmap,
        width: bitmap.width,
        height: bitmap.height,
        cleanup: () => { try { bitmap.close() } catch { /* ignore */ } },
      }
    } catch { /* نجرب <img> تحت */ }
  }
  const url = URL.createObjectURL(file)
  try {
    const img = new Image()
    await new Promise((resolve, reject) => {
      img.onload = resolve
      img.onerror = reject
      img.src = url
    })
    return {
      source: img,
      width: img.naturalWidth,
      height: img.naturalHeight,
      cleanup: () => URL.revokeObjectURL(url),
    }
  } catch (err) {
    URL.revokeObjectURL(url)
    throw err
  }
}

function canvasToBlob(canvas, type, quality) {
  return new Promise((resolve) => {
    try {
      canvas.toBlob((blob) => resolve(blob), type, quality)
    } catch {
      resolve(null)
    }
  })
}

function renamedFile(file, blob, ext) {
  const base = (file.name || 'image').replace(/\.[^.]+$/, '') || 'image'
  return new File([blob], `${base}.${ext}`, { type: blob.type, lastModified: Date.now() })
}

export async function compressImage(file) {
  if (!file) throw new Error('لم يتم اختيار ملف.')
  const originalSize = file.size

  if (isPdfFile(file)) {
    if (file.size > MAX_PDF_BYTES) {
      throw new Error(
        `حجم ملف PDF كبير (${formatFileSize(file.size)}) — الحد الأقصى حوالي 4 ميجابايت. ` +
        'جرّب ملفاً أصغر أو صوّر الصفحات المهمة كصور وارفعها.'
      )
    }
    return { file, previewUrl: null, originalSize, finalSize: file.size, isPdf: true }
  }

  if (!looksLikeImage(file)) {
    throw new Error('نوع الملف غير مدعوم — ارفع صورة (JPG أو PNG) أو ملف PDF.')
  }

  const heic = isHeicFile(file)
  let decoded
  try {
    decoded = await decodeImage(file)
  } catch {
    if (heic) {
      throw new Error(
        'صورة HEIC من الآيفون لم يستطع المتصفح قراءتها. ' +
        'حوّلها إلى JPG أو PNG ثم ارفعها، أو غيّر إعداد كاميرا الآيفون إلى «الأكثر توافقاً».'
      )
    }
    throw new Error('تعذر قراءة الصورة — تأكد أنها صورة سليمة (JPG أو PNG) وحاول مرة أخرى.')
  }

  try {
    const { source, width, height } = decoded
    if (!width || !height) {
      throw new Error('تعذر قراءة أبعاد الصورة — جرّب صورة أخرى بصيغة JPG أو PNG.')
    }
    const scale = Math.min(1, MAX_IMAGE_DIM / Math.max(width, height))

    // صورة صغيرة أصلاً: تمر كما هي بدون إعادة ترميز (HEIC مستثناة
    // لأن الخادم لا يقبلها، لازم تتحول حتى لو صغيرة).
    if (!heic && scale === 1 && file.size <= SMALL_IMAGE_BYTES) {
      return {
        file,
        previewUrl: URL.createObjectURL(file),
        originalSize,
        finalSize: file.size,
        isPdf: false,
      }
    }

    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(width * scale))
    canvas.height = Math.max(1, Math.round(height * scale))
    const ctx = canvas.getContext('2d')
    // خلفية بيضاء: JPEG لا يدعم الشفافية، والنصوص على خلفية بيضاء أوضح للتحليل
    ctx.fillStyle = '#ffffff'
    ctx.fillRect(0, 0, canvas.width, canvas.height)
    ctx.drawImage(source, 0, 0, canvas.width, canvas.height)

    let blob = await canvasToBlob(canvas, 'image/webp', IMAGE_QUALITY)
    let ext = 'webp'
    // سفاري قد يرجع PNG أو null عند طلب WebP — نتحقق من النوع الفعلي
    if (!blob || blob.type !== 'image/webp') {
      blob = await canvasToBlob(canvas, 'image/jpeg', IMAGE_QUALITY)
      ext = 'jpg'
    }
    if (!blob) {
      throw new Error('تعذر تجهيز الصورة للرفع — جرّب صورة أخرى بصيغة JPG أو PNG.')
    }

    // لو الضغط لم يفد والصورة أصلاً ضمن الأبعاد، الأصل أفضل (إلا HEIC)
    if (!heic && scale === 1 && blob.size >= file.size) {
      return {
        file,
        previewUrl: URL.createObjectURL(file),
        originalSize,
        finalSize: file.size,
        isPdf: false,
      }
    }

    const outFile = renamedFile(file, blob, ext)
    return {
      file: outFile,
      previewUrl: URL.createObjectURL(outFile),
      originalSize,
      finalSize: outFile.size,
      isPdf: false,
    }
  } finally {
    decoded.cleanup()
  }
}

export default compressImage
