import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { specialtyVisual } from '../src/lib/specialtyVisual.js'
import {
  matchPlaceOption, resolveManualLocation,
} from '../src/lib/location.js'

const read = (rel) => readFileSync(new URL(rel, import.meta.url), 'utf8')

test('item1: each available specialty has its own icon and tone', () => {
  const names = ['قلب', 'صدرية', 'باطنة', 'عظام', 'أطفال', 'عيون',
    'جلدية', 'نساء وتوليد', 'أسنان', 'مخ وأعصاب', 'أنف وأذن وحنجرة',
    'طب القلب', 'طب الصدر والجهاز التنفسي', 'Cardiology',
    'Internal Medicine', 'Orthopedics']
  const icons = names.map(n => specialtyVisual(n).icon)
  assert.equal(specialtyVisual('قلب').icon, 'heart')
  assert.equal(specialtyVisual('صدرية').icon, 'wind')
  assert.equal(specialtyVisual('باطنة').icon, 'stethoscope')
  assert.equal(specialtyVisual('عظام').icon, 'bone')
  // قلب/صدرية/باطنة/عظام أربعة أشكال مختلفة فعلًا
  assert.equal(new Set(icons.slice(0, 4)).size, 4)
  // ألوان متغيرات فقط
  for (const name of names) {
    const v = specialtyVisual(name)
    assert.match(v.color, /^var\(--tone-[a-z]+\)$/)
    assert.match(v.surface, /^var\(--tone-[a-z]+-surface\)$/)
  }
  // تخصص غير معروف لا يدّعي تخصصًا آخر
  assert.equal(specialtyVisual('تخصص نادر جدًا').icon, 'cross')
  const doctors = read('../src/pages/DoctorsPage.jsx')
  assert.match(doctors, /التخصصات المتاحة/)
  assert.match(doctors, /<SpecialtyCapsules items=\{actualSpecs\}/)
  assert.doesNotMatch(doctors, /<Stethoscope className="h-4 w-4" aria-hidden="true" \/>\s*\{t\(name\)\}/)
})

const META = {
  governorates: ['القاهرة', 'الإسكندرية', 'البحيرة'],
  cities: ['مدينة نصر', 'سموحة', 'دمنهور'],
  cities_by_governorate: {
    'القاهرة': ['مدينة نصر', 'المعادي'],
    'الإسكندرية': ['سموحة', 'ميامي'],
    'البحيرة': ['دمنهور'],
  },
}

test('item2: manual location typing resolves, infers, keeps free text', () => {
  assert.equal(matchPlaceOption('الاسكندريه', META.governorates), 'الإسكندرية')
  assert.deepEqual(
    resolveManualLocation({ governorate: 'الاسكندريه', city: 'سموحه' }, META),
    { governorate: 'الإسكندرية', city: 'سموحة' })
  // مدينة فريدة تستنتج محافظتها
  assert.deepEqual(
    resolveManualLocation({ governorate: '', city: 'دمنهور' }, META),
    { governorate: 'البحيرة', city: 'دمنهور' })
  // كتابة حرة خارج الاقتراحات تُحفظ كما هي
  assert.deepEqual(
    resolveManualLocation({ governorate: 'محافظة مكتوبة', city: 'حي مكتوب' }, META),
    { governorate: 'محافظة مكتوبة', city: 'حي مكتوب' })
  const bar = read('../src/components/LocationBar.jsx')
  assert.match(bar, /list=\{`\$\{uid\}-governorates`\}/)
  assert.match(bar, /list=\{`\$\{uid\}-cities`\}/)
  assert.match(bar, /<datalist/)
  assert.doesNotMatch(bar, /<select value=\{manual\./)
  assert.match(bar, /saveManualLocation\(next\)/)
  assert.match(bar, /اكتب المحافظة…/)
  assert.match(bar, /اكتب المدينة…/)
})

test('item3: clear back button and location saved with the order', () => {
  const mine = read('../src/pages/orders/MyOrdersPage.jsx')
  assert.match(mine, /رجوع إلى طلباتي/)
  assert.match(mine, /\{t\('رجوع'\)\}/)
  assert.match(mine, /الموقع المحفوظ مع الطلب/)
  const flow = read('../src/pages/orders/OrderFlowPage.jsx')
  assert.match(flow, /governorate: manualLocation\.governorate/)
  assert.match(flow, /city: manualLocation\.city/)
  // إحداثيات بموافقة تُرسل حتى عند الاستلام (لا شرط pickup)
  assert.doesNotMatch(flow, /coords && fulfillment !== 'pickup'/)
  assert.match(flow, /consent: true/)
  assert.match(flow, /<LocationBar showManual/)
})

test('item10: delete-all/delete/preparation wording in lab, radiology, medication', () => {
  for (const rel of [
    '../src/pages/LabRequestsPage.jsx',
    '../src/pages/RadiologyRequestsPage.jsx',
    '../src/pages/MedicationOrderPage.jsx',
  ]) {
    const src = read(rel)
    assert.match(src, /حذف الكل/, rel)
    assert.doesNotMatch(src, /تفريغ القائمة|شيل/, rel)
  }
  assert.match(read('../src/pages/LabRequestsPage.jsx'),
    /التحضير.*labPreparation\(test\)/)
  assert.match(read('../src/pages/RadiologyRequestsPage.jsx'),
    /التحضير.*imagingPreparation\(exam\)/)
})

test('item11: home care nurse search by name/governorate typing', () => {
  const src = read('../src/pages/orders/HomeCarePage.jsx')
  assert.match(src, /nurseQuery/)
  assert.match(src, /params\.set\('q', nurseQuery\.trim\(\)\)/)
  assert.match(src, /اكتب اسم الممرض أو محافظته…/)
  assert.match(src, /list="home-care-governorates"/)
  assert.match(src, /list="home-care-cities"/)
  assert.doesNotMatch(src, /<select value=\{governorate\}/)
})

test('item15: sidebar customization shows item shape and full name', () => {
  const src = read('../src/components/RoleSidebar.jsx')
  assert.match(src, /const itemShape = \(Icon, label\)/)
  assert.match(src, /itemShape\(Icon, label\)/)
  // الاسم كامل بلا قصّ أثناء الاختيار
  assert.match(src, /break-words text-sm font-bold leading-5 text-ink/)
  // أيقونات مميزة لعناصر كانت مكررة الشكل
  assert.match(src, /'الإشعارات', Bell/)
  assert.match(src, /'الأشعة', ScanLine/)
  assert.match(src, /'تذكير ومتابعة الأدوية', AlarmClock/)
})
