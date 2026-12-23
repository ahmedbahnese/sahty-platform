import { test, expect } from '@playwright/test'

// قبول قاموس الطلبات الذكي نسخة 4 بمحاكاة API الحالية فقط:
// بارامول/صورة دم/سكر صيام/حر/مكرر/صدر/مقطعية صبغة/رنين/كيبورد/
// موبايل 390 وديسكتوب 1280 فاتح وداكن بلا scroll أفقي.
const DRUGS = [{
  id: 1, name_ar: 'بارامول', name_en: 'PARAMOL 500 MG 20 TABS',
  active_ingredient: 'PARACETAMOL', strength: '500 MG',
  dosage_form: 'أقراص', route: 'ORAL.SOLID',
  reference_price_egp: 30, sensitive: false, pharmacy_offers: [],
}]
const LABS = [
  { id: 11, code: 'cbc', name_ar: 'صورة دم كاملة',
    name_en: 'Complete Blood Count', category: 'hematology',
    sample_type: 'blood', preparation: null, provider_offers: [] },
  { id: 12, code: 'fasting_glucose', name_ar: 'سكر الدم الصائم',
    name_en: 'Fasting Blood Glucose', category: 'chemistry',
    sample_type: 'blood', preparation: null, provider_offers: [] },
]
const IMAGING = [
  { id: 21, code: 'chest_xray', name_ar: 'أشعة سينية على الصدر',
    name_en: 'Chest X-Ray', modality: 'xray', body_part: 'chest',
    uses_contrast: false, preparation: null, provider_offers: [] },
  { id: 22, code: 'ct_chest_contrast',
    name_ar: 'أشعة مقطعية بالصبغة على الصدر',
    name_en: 'CT Chest with Contrast', modality: 'ct',
    body_part: 'chest', uses_contrast: true, preparation: null,
    provider_offers: [] },
  { id: 23, code: 'mri_brain', name_ar: 'رنين مغناطيسي على المخ',
    name_en: 'MRI Brain', modality: 'mri', body_part: 'brain',
    uses_contrast: false, preparation: null, provider_offers: [] },
]
const QUESTIONS = {
  'lab:12': [{ id: 101, exam_kind: 'lab', exam_id: 12,
    question_ar: 'هل صمت 8 ساعات قبل سحب العينة؟',
    answer_type: 'choice', options: ['نعم', 'لا', 'لا ينطبق'],
    required: true, blocks_booking: true, code: 'lab_fasting',
    risk_answer: 'لا',
    warning_ar: 'إجابتك تحتاج مراجعة الجهة قبل تأكيد الموعد' }],
  'lab:0': [{ id: 102, exam_kind: 'lab', exam_id: 0,
    question_ar: 'اكتب الأدوية الحالية التي تتناولها إن وجدت',
    answer_type: 'text', options: [], required: false,
    blocks_booking: false, code: 'fallback_medications' }],
  'imaging:21': [{ id: 201, exam_kind: 'imaging', exam_id: 21,
    question_ar: 'هل يوجد احتمال حمل؟', answer_type: 'choice',
    options: ['نعم', 'لا', 'لا ينطبق'], required: true,
    blocks_booking: true, code: 'pregnancy', risk_answer: 'نعم',
    warning_ar: 'إجابتك تحتاج مراجعة الجهة قبل تأكيد الموعد' }],
  'imaging:22': [
    { id: 202, exam_kind: 'imaging', exam_id: 22,
      question_ar: 'هل سبق أن حدثت لك حساسية من صبغة أشعة؟',
      answer_type: 'choice', options: ['نعم', 'لا', 'لا ينطبق'],
      required: true, blocks_booking: true,
      code: 'contrast_allergy', risk_answer: 'نعم',
      warning_ar: 'إجابتك تحتاج مراجعة الجهة قبل تأكيد الموعد' },
    { id: 203, exam_kind: 'imaging', exam_id: 22,
      question_ar: 'هل لديك مرض بالكلى أو قصور في وظائفها؟',
      answer_type: 'choice', options: ['نعم', 'لا', 'لا ينطبق'],
      required: true, blocks_booking: true,
      code: 'contrast_kidney', risk_answer: 'نعم',
      warning_ar: 'إجابتك تحتاج مراجعة الجهة قبل تأكيد الموعد' },
    { id: 204, exam_kind: 'imaging', exam_id: 22,
      question_ar: 'هل يوجد احتمال حمل؟', answer_type: 'choice',
      options: ['نعم', 'لا', 'لا ينطبق'], required: true,
      blocks_booking: true, code: 'pregnancy', risk_answer: 'نعم',
      warning_ar: 'إجابتك تحتاج مراجعة الجهة قبل تأكيد الموعد' },
  ],
  'imaging:23': [
    { id: 205, exam_kind: 'imaging', exam_id: 23,
      question_ar: 'هل لديك أجسام معدنية أو شظايا أو مشابك جراحية؟',
      answer_type: 'choice', options: ['نعم', 'لا', 'لا ينطبق'],
      required: true, blocks_booking: true, code: 'mri_metal',
      risk_answer: 'نعم',
      warning_ar: 'إجابتك تحتاج مراجعة الجهة قبل تأكيد الموعد' },
    { id: 206, exam_kind: 'imaging', exam_id: 23,
      question_ar: 'هل تعاني من الخوف من الأماكن المغلقة؟',
      answer_type: 'choice', options: ['نعم', 'لا', 'لا ينطبق'],
      required: true, blocks_booking: true,
      code: 'mri_claustrophobia', risk_answer: 'نعم',
      warning_ar: 'إجابتك تحتاج مراجعة الجهة قبل تأكيد الموعد' },
  ],
}

async function mockApi(page, { dark = false } = {}) {
  await page.addInitScript((isDark) => {
    localStorage.setItem('token', 'test-token')
    localStorage.setItem('sahty-theme', isDark ? 'dark' : 'light')
    localStorage.setItem('sahty-lang', 'ar')
  }, dark)
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname
    const json = (body) => route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify(body),
    })
    if (path.endsWith('/auth/profile')) {
      return json({ user: {
        id: 1, email: 'patient@test.com', user_type: 'patient',
        profile: { first_name: 'اختبار', gender: 'female',
          date_of_birth: '1996-01-01', weight: 70 },
      } })
    }
    if (path.endsWith('/drugs/search')) return json({ drugs: DRUGS })
    if (path.endsWith('/lab-tests/search')) {
      const q = url.searchParams.get('q') || ''
      return json({ tests: LABS.filter(
        (row) => row.name_ar.includes(q) || q.includes('سكر')
          ? row.code === 'fasting_glucose' || row.name_ar.includes(q)
          : true) })
    }
    if (path.endsWith('/imaging/search')) {
      const q = url.searchParams.get('q') || ''
      const rows = q.includes('مقطعية') ? [IMAGING[1]]
        : q.includes('رنين') ? [IMAGING[2]] : [IMAGING[0]]
      return json({ exams: rows })
    }
    if (path.endsWith('/exam-questions')) {
      const key = `${url.searchParams.get('kind')}:`
        + url.searchParams.get('exam_id')
      return json({ questions: QUESTIONS[key] || [] })
    }
    if (path.endsWith('/facilities')) {
      const type = url.searchParams.get('type')
      return json({ facilities: [{
        id: 1, name_ar: type === 'lab' ? 'معمل اختبار' : 'مركز اختبار',
        city: 'القاهرة',
      }] })
    }
    if (path.endsWith('/lab-requests')
      || path.endsWith('/radiology-requests')) {
      return json([])
    }
    if (path.includes('/pharmacies/providers')) return json([])
    if (path.endsWith('/notifications/unread-count')) {
      return json({ count: 0 })
    }
    return json({})
  })
}

async function expectNoOverflow(page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth + 1)
  expect(overflow).toBe(false)
}

test('drug: paramol keyboard select, suggested dose, add, duplicate-safe list', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 })
  await mockApi(page)
  await page.goto('/medication-orders')
  await page.getByRole('button', { name: 'طلب جديد' }).first().click()
  const search = page.getByRole('combobox',
    { name: 'ابحث عن دواء وأضفه' })
  await search.fill('بارامول')
  await expect(page.getByRole('listbox').getByRole('option').first()).toContainText('بارامول')
  await expect(page.getByRole('listbox').getByRole('option').first())
    .toContainText('قرص كل 6 ساعات')
  await search.press('ArrowDown')
  await expect(search).toHaveAttribute('aria-activedescendant', /.+/)
  await search.press('Enter')
  await expect(page.getByText('معاينة الدواء قبل الإضافة')).toBeVisible()
  await expect(page.getByLabel('الجرعة *'))
    .toHaveValue('قرص كل 6 ساعات عند الحاجة')
  await expect(page.getByLabel('طريقة الاستخدام *'))
    .toHaveValue(/8 أقراص/)
  await page.getByRole('button',
    { name: 'إضافة الدواء إلى الطلب' }).click()
  await expect(page.getByText(/اتضاف: بارامول/)).toBeVisible()
  await expect(page.getByText('الأدوية المضافة (1)')).toBeVisible()
  await expectNoOverflow(page)
})

test('lab: CBC, fasting glucose question, free text, duplicate blocked', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await mockApi(page, { dark: true })
  await page.goto('/lab-requests')
  await expect(page.locator('html')).toHaveClass(/dark/)
  await page.getByRole('button',
    { name: 'طلب تحليل جديد' }).first().click()
  const search = page.getByRole('combobox',
    { name: 'ابحث عن تحليل وأضفه' })
  await search.fill('صورة دم')
  await page.getByRole('listbox').getByRole('option').first().click()
  await expect(page.getByText(/لا يحتاج صيامًا عادة/)).toBeVisible()
  await page.getByRole('button',
    { name: 'إضافة التحليل إلى الطلب' }).click()
  await expect(page.getByText(/اتضاف: صورة دم كاملة/)).toBeVisible()

  // مكرر ممنوع
  await search.fill('صورة دم')
  await page.getByRole('listbox').getByRole('option').first().click()
  await page.getByRole('button',
    { name: 'إضافة التحليل إلى الطلب' }).click()
  await expect(page.getByText(/المكرر غير مسموح/)).toBeVisible()
  await page.getByRole('button', { name: 'تغيير' }).click()

  await search.fill('سكر صيام')
  await page.getByRole('listbox').getByRole('option').first().click()
  await expect(page.getByText(/صيام 8 ساعات/)).toBeVisible()
  await page.getByRole('button',
    { name: 'إضافة التحليل إلى الطلب' }).click()
  await expect(page.getByText('أشد تحضير في القائمة')).toBeVisible()
  await expect(page.getByText(
    'هل صمت 8 ساعات قبل سحب العينة؟ *')).toBeVisible()
  await page.getByRole('button', { name: 'لا', exact: true }).click()
  await expect(page.getByText(/يمكنك إرسال الطلب الآن/)).toBeVisible()

  // كتابة حرة دائمًا
  await page.getByRole('button',
    { name: 'إضافة تحليل آخر' }).click()
  await search.fill('تحليل خاص')
  await page.getByRole('button',
    { name: /مش موجود في القائمة — كتابة حرة/ }).click()
  await expect(page.getByText('معاينة التحليل قبل الإضافة')).toBeVisible()
  await page.getByRole('button',
    { name: 'إضافة التحليل إلى الطلب' }).click()
  await expect(page.getByText(/اتضاف: تحليل خاص/)).toBeVisible()
  await expect(page.getByText(
    'اكتب الأدوية الحالية التي تتناولها إن وجدت')).toBeVisible()
  await expectNoOverflow(page)
})

test('imaging: chest, CT contrast, MRI, fixed contrast badge, no checkboxes', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await mockApi(page)
  await page.goto('/radiology')
  await page.getByRole('button',
    { name: 'طلب أشعة جديد' }).first().click()
  const search = page.getByRole('combobox',
    { name: 'ابحث عن فحص أشعة وأضفه' })
  await search.fill('صدر')
  await page.getByRole('listbox').getByRole('option').first().click()
  await expect(page.getByText('بدون صبغة').first()).toBeVisible()
  await expect(page.getByText(/إزالة المعادن/)).toBeVisible()
  await page.getByRole('button',
    { name: 'إضافة الفحص إلى الطلب' }).click()
  await expect(page.getByText(/اتضاف: أشعة سينية على الصدر/))
    .toBeVisible()
  await expect(page.getByText('هل يوجد احتمال حمل؟ *')).toBeVisible()

  await search.fill('مقطعية')
  await page.getByRole('listbox').getByRole('option').first().click()
  await expect(page.getByText('بصبغة').first()).toBeVisible()
  await expect(page.getByText(/صيام 4–6 ساعات/)).toBeVisible()
  await page.getByRole('button',
    { name: 'إضافة الفحص إلى الطلب' }).click()
  await expect(page.getByText(
    'هل سبق أن حدثت لك حساسية من صبغة أشعة؟ *')).toBeVisible()
  await expect(page.getByText(
    'هل لديك مرض بالكلى أو قصور في وظائفها؟ *')).toBeVisible()

  await search.fill('رنين')
  await page.getByRole('listbox').getByRole('option').first().click()
  await expect(page.getByText(/منظم ضربات قلب/)).toBeVisible()
  await page.getByRole('button',
    { name: 'إضافة الفحص إلى الطلب' }).click()
  await expect(page.getByText('الفحوص المضافة (3)')).toBeVisible()
  await expect(page.getByText(
    'هل لديك أجسام معدنية أو شظايا أو مشابك جراحية؟ *'))
    .toBeVisible()
  // الثلاثة تشيك بوكس القديمة محذوفة من نموذج المريض
  await expect(page.getByLabel('الفحص يحتاج تخديراً')).toHaveCount(0)
  await expect(page.getByLabel('الفحص بصبغة')).toHaveCount(0)
  await expect(page.getByLabel('يحتاج تحضيراً')).toHaveCount(0)
  await expectNoOverflow(page)
})

test('desktop dark lab form has no horizontal overflow', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 })
  await mockApi(page, { dark: true })
  await page.goto('/lab-requests')
  await page.getByRole('button',
    { name: 'طلب تحليل جديد' }).first().click()
  await expect(page.getByRole('combobox',
    { name: 'ابحث عن تحليل وأضفه' })).toBeVisible()
  await expectNoOverflow(page)
})
