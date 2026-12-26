import { test, expect } from '@playwright/test'

async function openHome(page) {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'صحتك كلها في مكان واحد' })).toBeVisible()
}

async function expectNoHorizontalOverflow(page) {
  const hasOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1)
  expect(hasOverflow, `horizontal overflow at ${await page.evaluate(() => window.innerWidth)}px`).toBe(false)
}

test.describe('Saheaty responsive shell', () => {
  test('renders without horizontal overflow at every target viewport', async ({ page }) => {
    await openHome(page)
    await expectNoHorizontalOverflow(page)

    for (const width of [375, 768, 1024, 1440]) {
      await page.setViewportSize({ width, height: 900 })
      await expectNoHorizontalOverflow(page)
    }
  })

  test('shows public desktop navigation on desktop', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    await openHome(page)

    await expect(page.locator('nav a:visible', { hasText: 'الأطباء' }).first()).toBeVisible()
    await expect(page.getByRole('button', { name: 'الخدمات الطبية' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'فتح القائمة' })).toBeHidden()
  })

  test('opens and closes the mobile navigation drawer', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await openHome(page)

    const menuButton = page.getByRole('button', { name: 'فتح القائمة' })
    await expect(menuButton).toBeVisible()
    await menuButton.click()
    await expect(page.getByRole('button', { name: 'إغلاق القائمة' })).toBeVisible()
    await expect(page.locator('nav a:visible', { hasText: 'الأطباء' }).first()).toBeVisible()

    await page.getByRole('button', { name: 'إغلاق القائمة' }).first().click()
    await expect(page.getByRole('button', { name: 'فتح القائمة' })).toBeVisible()
  })

  test('keeps the contact form usable on a narrow phone viewport', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 })
    await openHome(page)

    const form = page.locator('form').last()
    await expect(form).toBeVisible()
    const formBox = await form.boundingBox()
    expect(formBox).not.toBeNull()
    expect(formBox.x).toBeGreaterThanOrEqual(0)
    expect(formBox.x + formBox.width).toBeLessThanOrEqual(375)

    for (const field of await form.locator('input, textarea').all()) {
      const box = await field.boundingBox()
      expect(box).not.toBeNull()
      expect(box.x).toBeGreaterThanOrEqual(0)
      expect(box.x + box.width).toBeLessThanOrEqual(375)
    }
  })

  test('routes the primary CTA to doctors and offers free registration', async ({ page }) => {
    await page.setViewportSize({ width: 768, height: 900 })
    await openHome(page)

    await expect(page.getByRole('link', { name: 'أنشئ حساباً مجانياً' })).toBeVisible()
    await page.getByRole('link', { name: 'ابحث عن طبيب' }).first().click()
    await expect(page).toHaveURL(/\/doctors$/)
  })

  test('applies dark mode to the full page and keeps CTA controls visible', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 })
    await openHome(page)

    await page.getByRole('button', { name: 'تفعيل الوضع الداكن' }).click()
    await expect(page.locator('html')).toHaveClass(/dark/)
    await expect.poll(() => page.evaluate(() => getComputedStyle(document.body).backgroundColor)).not.toBe('rgb(244, 248, 252)')

    const primaryCta = page.getByRole('link', { name: 'ابحث عن طبيب' }).first()
    await expect(primaryCta).toBeVisible()
    const ctaBox = await primaryCta.boundingBox()
    expect(ctaBox).not.toBeNull()
    expect(ctaBox.width).toBeGreaterThan(100)

    await page.getByRole('button', { name: 'تفعيل الوضع الفاتح' }).click()
    await expect(page.locator('html')).not.toHaveClass(/dark/)
  })
})

test('shows trial role shortcuts only in the configured test environment', async ({ page }) => {
  await page.goto('/login')
  const trialPanel = page.getByRole('region', { name: 'حسابات التجربة' })
  await expect(trialPanel).toBeVisible()
  for (const role of ['الطبيب', 'التمريض', 'المستشفى', 'المعمل', 'الصيدلية', 'مركز الأشعة', 'بنك الدم']) {
    await expect(trialPanel.getByRole('button', { name: role })).toBeVisible()
  }
  await trialPanel.getByRole('button', { name: 'الطبيب' }).click()
  await expect(page.locator('#identifier')).toHaveValue('doctor@sehaty.com')
  await expect(page.locator('#password')).toHaveValue('Bahnasy')
})

test('shows a connection banner when the network goes offline and comes back', async ({ page, context }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'صحتك كلها في مكان واحد' })).toBeVisible()
  await context.setOffline(true)
  await expect(page.getByRole('status')).toContainText('دون اتصال')
  await context.setOffline(false)
  await expect(page.getByRole('status')).toContainText('عاد الاتصال')
})
