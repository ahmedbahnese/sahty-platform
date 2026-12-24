import test from 'node:test'
import assert from 'node:assert/strict'
import {
  MAX_EXPORT_PX, MAX_ZOOM_FACTOR, clampOffset, coverScale, cropRect,
  exportSize, initialCrop, moveCrop, zoomCrop,
} from '../src/lib/profilePhotoCrop.js'

const FRAME = 300

test('initial crop covers the frame and centers wide and tall photos', () => {
  for (const [w, h] of [[4000, 3000], [3000, 4000], [1000, 1000], [800, 200]]) {
    const crop = initialCrop(w, h, FRAME)
    assert.ok(w * crop.scale >= FRAME && h * crop.scale >= FRAME)
    assert.ok(crop.x <= 0 && crop.x >= FRAME - w * crop.scale)
    assert.ok(crop.y <= 0 && crop.y >= FRAME - h * crop.scale)
    // التوسيط: الفراغ المخفي موزع بالتساوي على الجانبين
    assert.ok(Math.abs(crop.x - (FRAME - w * crop.scale) / 2) < 1e-9)
    assert.ok(Math.abs(crop.y - (FRAME - h * crop.scale) / 2) < 1e-9)
  }
})

test('dragging never exposes empty space inside the circle', () => {
  const crop = initialCrop(4000, 3000, FRAME)
  const far = moveCrop(crop, 99999, -99999, 4000, 3000, FRAME)
  assert.equal(far.x, 0)
  assert.equal(far.y, FRAME - 3000 * far.scale)
  const back = moveCrop(far, -99999, 99999, 4000, 3000, FRAME)
  assert.equal(back.x, FRAME - 4000 * back.scale)
  assert.equal(back.y, 0)
  assert.deepEqual(clampOffset({ x: 50, y: 50 }, 1000, 1000, 0.3, FRAME), { x: 0, y: 0 })
})

test('zoom is clamped between full cover and max factor, focus stays fixed', () => {
  const crop = initialCrop(4000, 3000, FRAME)
  const min = coverScale(4000, 3000, FRAME)
  assert.equal(zoomCrop(crop, min / 10, 4000, 3000, FRAME).scale, min)
  assert.equal(zoomCrop(crop, min * 100, 4000, 3000, FRAME).scale, min * MAX_ZOOM_FACTOR)
  // نقطة المنتصف في الصورة تفضل في منتصف الإطار بعد التكبير
  const zoomed = zoomCrop(crop, min * 2, 4000, 3000, FRAME)
  const centerBefore = { x: (FRAME / 2 - crop.x) / crop.scale, y: (FRAME / 2 - crop.y) / crop.scale }
  const centerAfter = { x: (FRAME / 2 - zoomed.x) / zoomed.scale, y: (FRAME / 2 - zoomed.y) / zoomed.scale }
  assert.ok(Math.abs(centerBefore.x - centerAfter.x) < 1e-9)
  assert.ok(Math.abs(centerBefore.y - centerAfter.y) < 1e-9)
})

test('crop rect is the visible square in source pixels, always inside the photo', () => {
  const crop = initialCrop(4000, 3000, FRAME)
  const rect = cropRect(crop, 4000, 3000, FRAME)
  assert.equal(rect.size, 3000) // كامل الارتفاع عند التغطية الأولى
  assert.equal(rect.sy, 0)
  assert.equal(rect.sx, 500) // (4000-3000)/2 بسبب التوسيط
  const zoomed = zoomCrop(crop, crop.scale * 3, 4000, 3000, FRAME, 0, 0)
  const moved = moveCrop(zoomed, -99999, -99999, 4000, 3000, FRAME)
  const r2 = cropRect(moved, 4000, 3000, FRAME)
  assert.ok(r2.sx >= 0 && r2.sy >= 0)
  assert.ok(r2.sx + r2.size <= 4000 && r2.sy + r2.size <= 3000)
  assert.ok(Math.abs(r2.size - FRAME / moved.scale) < 1e-9)
})

test('export keeps native crop resolution up to the safe cap', () => {
  assert.equal(exportSize(512), 512)
  assert.equal(exportSize(3000), MAX_EXPORT_PX)
  assert.equal(exportSize(0), 1)
})
