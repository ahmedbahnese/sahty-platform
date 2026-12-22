// تجهيز صورة طبية للرفع بلا فقد: الأصل كما هو إن كان ضمن حد الرفع،
// أو إعادة ترميز PNG lossless بنفس الأبعاد تمامًا إن صغّرت الحجم
// (لقطات تقارير). لا تصغير أبعاد ولا WebP/JPEG lossy كنسخة وحيدة
// لأشعة/تقرير. إن تجاوز الأصل حد جسم الطلب ولم ينفع lossless،
// خطأ عربي واضح يطلب أصلًا أصغر/PDF بدل تدهور تشخيصي صامت.
// HEIC: فك بالمتصفح ثم PNG lossless بنفس الأبعاد (بكسل بلا فقد).
// PDF يمر كما هو بفحص حجم ~4MB. الإرجاع كما كان.
export const MAX_UPLOAD_BYTES = 4 * 1024 * 1024
export const MAX_PDF_BYTES = 4 * 1024 * 1024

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
    // أصل ضمن حد الرفع: يمر كما هو حرفيًا (HEIC مستثناة لعدم قبول الخادم)
    if (!heic && file.size <= MAX_UPLOAD_BYTES) {
      return {
        file,
        previewUrl: URL.createObjectURL(file),
        originalSize,
        finalSize: file.size,
        isPdf: false,
        lossless: true,
      }
    }
    // إعادة ترميز PNG lossless بنفس الأبعاد تمامًا — بلا تصغير
    const canvas = document.createElement('canvas')
    canvas.width = width
    canvas.height = height
    const ctx = canvas.getContext('2d')
    ctx.drawImage(source, 0, 0, width, height)
    const blob = await canvasToBlob(canvas, 'image/png')
    if (!blob) {
      throw new Error('تعذر تجهيز الصورة للرفع بلا فقد — جرّب ملف PDF أو صورة أصغر أصلًا.')
    }
    if (blob.size > MAX_UPLOAD_BYTES) {
      throw new Error(
        `حجم الصورة كبير (${formatFileSize(file.size)}) ولا يمكن ضغطها بلا فقد ` +
        'للحفاظ على دقة الأشعة/التقرير. ارفع أصلًا أصغر من 4 ميجابايت أو ملف PDF، ' +
        'ولن نصغّر الأبعاد أو نضغط بفقد كنسخة وحيدة.'
      )
    }
    const outFile = renamedFile(file, blob, 'png')
    return {
      file: outFile,
      previewUrl: URL.createObjectURL(outFile),
      originalSize,
      finalSize: outFile.size,
      isPdf: false,
      lossless: true,
    }
  } finally {
    decoded.cleanup()
  }
}

export default compressImage
