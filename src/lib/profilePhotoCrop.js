// منطق قصّ الصورة الشخصية (بند 14) — دوال نقية قابلة للاختبار.
// الإطار مربع (يظهر كدائرة)، والصورة تُرسم بمقياس scale (بكسل شاشة لكل
// بكسل مصدر) وإزاحة x/y لزاويتها العلوية بالنسبة للإطار. القيد الدائم:
// الصورة تغطي الإطار كاملًا بلا فراغات، فما يراه المستخدم داخل الدائرة
// هو بالضبط ما يُقصّ ويُحفظ.

export const MAX_ZOOM_FACTOR = 5
export const MAX_EXPORT_PX = 1600

/** أصغر مقياس يجعل الصورة تغطي الإطار المربع كاملًا. */
export function coverScale(imageWidth, imageHeight, frame) {
  if (!imageWidth || !imageHeight || !frame) return 1
  return Math.max(frame / imageWidth, frame / imageHeight)
}

/** تثبيت الإزاحة بحيث لا يظهر فراغ داخل الإطار أبدًا. */
export function clampOffset(offset, imageWidth, imageHeight, scale, frame) {
  const minX = Math.min(0, frame - imageWidth * scale)
  const minY = Math.min(0, frame - imageHeight * scale)
  return {
    x: Math.min(0, Math.max(minX, offset.x)),
    y: Math.min(0, Math.max(minY, offset.y)),
  }
}

/** حالة البداية: تغطية كاملة وتوسيط. */
export function initialCrop(imageWidth, imageHeight, frame) {
  const scale = coverScale(imageWidth, imageHeight, frame)
  return {
    scale,
    ...clampOffset(
      { x: (frame - imageWidth * scale) / 2, y: (frame - imageHeight * scale) / 2 },
      imageWidth, imageHeight, scale, frame,
    ),
  }
}

/**
 * تكبير/تصغير مع تثبيت نقطة الإطار (focusX, focusY) على نفس نقطة الصورة،
 * والمقياس محصور بين التغطية الكاملة وMAX_ZOOM_FACTOR أضعافها.
 */
export function zoomCrop(state, nextScale, imageWidth, imageHeight, frame, focusX = frame / 2, focusY = frame / 2) {
  const min = coverScale(imageWidth, imageHeight, frame)
  const scale = Math.min(min * MAX_ZOOM_FACTOR, Math.max(min, nextScale))
  const ratio = scale / state.scale
  return {
    scale,
    ...clampOffset(
      { x: focusX - (focusX - state.x) * ratio, y: focusY - (focusY - state.y) * ratio },
      imageWidth, imageHeight, scale, frame,
    ),
  }
}

/** تحريك بالإزاحة المطلوبة مع التثبيت داخل الحدود. */
export function moveCrop(state, dx, dy, imageWidth, imageHeight, frame) {
  return {
    scale: state.scale,
    ...clampOffset({ x: state.x + dx, y: state.y + dy }, imageWidth, imageHeight, state.scale, frame),
  }
}

/** مربع القصّ بإحداثيات الصورة الأصلية — ما داخل الإطار بالضبط. */
export function cropRect(state, imageWidth, imageHeight, frame) {
  const size = Math.min(imageWidth, imageHeight, frame / state.scale)
  const sx = Math.min(Math.max(0, -state.x / state.scale), imageWidth - size)
  const sy = Math.min(Math.max(0, -state.y / state.scale), imageHeight - size)
  return { sx, sy, size }
}

/** حجم التصدير: دقة منطقة القصّ الأصلية بلا تصغير، بسقف آمن لحجم الرفع. */
export function exportSize(cropSizePx) {
  return Math.max(1, Math.round(Math.min(cropSizePx, MAX_EXPORT_PX)))
}
