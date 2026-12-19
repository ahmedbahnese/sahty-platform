import { useCallback, useEffect, useState } from 'react'
import {
  Globe, RefreshCw, Eye, Save, Rocket, History, Megaphone, Mail,
  Search, LayoutTemplate, Menu, PanelBottom, Fingerprint, Smartphone, Monitor,
} from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

// إدارة محتوى الموقع (Website CMS) — مسودة/معاينة/نشر فوري/نسخ/تدقيق.
// كل التعديلات مسودة حتى «نشر فوري»؛ المعاينة برابط ?cms_preview=1
// ولا يراها الزوار (تتطلب توكن مدير في الخادم).
const TABS = [
  { id: 'identity', label: 'الهوية والشعار', icon: Fingerprint },
  { id: 'home', label: 'أقسام الرئيسية', icon: LayoutTemplate },
  { id: 'nav', label: 'القائمة العلوية', icon: Menu },
  { id: 'footer', label: 'التذييل والروابط', icon: PanelBottom },
  { id: 'seo', label: 'محركات البحث', icon: Search },
  { id: 'announcements', label: 'إعلانات وتنبيهات', icon: Megaphone },
  { id: 'templates', label: 'قوالب الإشعارات', icon: Mail },
  { id: 'versions', label: 'النسخ والتدقيق', icon: History },
]

const inputCls = 'w-full rounded-xl border px-3 py-2 text-sm'
const inputStyle = { background: 'var(--surface)', color: 'var(--text)', borderColor: 'var(--border)' }
const labelCls = 'block text-sm font-semibold mb-1'

function Field({ label, value, onChange, textarea, dir }) {
  const { t } = useLanguage()
  return (
    <label className="block">
      <span className={labelCls} style={{ color: 'var(--text)' }}>{t(label)}</span>
      {textarea
        ? <textarea className={inputCls} style={inputStyle} rows={3} value={value || ''} dir={dir} onChange={(e) => onChange(e.target.value)} />
        : <input className={inputCls} style={inputStyle} value={value || ''} dir={dir} onChange={(e) => onChange(e.target.value)} />}
    </label>
  )
}

function Toggle({ label, checked, onChange }) {
  const { t } = useLanguage()
  return (
    <label className="flex cursor-pointer items-center gap-2 text-sm font-semibold" style={{ color: 'var(--text)' }}>
      <input type="checkbox" checked={Boolean(checked)} onChange={(e) => onChange(e.target.checked)} className="h-4 w-4" />
      {t(label)}
    </label>
  )
}

export default function AdminCmsPanel() {
  const { t } = useLanguage()
  const [tab, setTab] = useState('identity')
  const [doc, setDoc] = useState(null)
  const [meta, setMeta] = useState(null)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState(null)
  const [previewWidth, setPreviewWidth] = useState('phone')
  const [showPreview, setShowPreview] = useState(false)
  const token = localStorage.getItem('token')
  const headers = { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` }

  const load = useCallback(async () => {
    setBusy(true)
    try {
      const res = await fetch('/api/admin/cms', { headers: { Authorization: `Bearer ${token}` } })
      const data = await res.json()
      if (!res.ok) throw new Error(data.message || 'تعذر تحميل محتوى الموقع')
      setDoc(data.draft); setMeta(data)
    } catch (e) { setMessage({ ok: false, text: e.message }) } finally { setBusy(false) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => { load() }, [load])

  const patch = (path, value) => setDoc((prev) => {
    const next = structuredClone(prev)
    let node = next
    for (const key of path.slice(0, -1)) node = node[key]
    node[path[path.length - 1]] = value
    return next
  })

  const call = async (url, method, body, okText) => {
    setBusy(true); setMessage(null)
    try {
      const res = await fetch(url, { method, headers, body: body ? JSON.stringify(body) : undefined })
      const data = await res.json()
      if (!res.ok) throw new Error(data.message || 'تعذر تنفيذ العملية')
      setMessage({ ok: true, text: okText })
      await load()
      return data
    } catch (e) { setMessage({ ok: false, text: e.message }); return null } finally { setBusy(false) }
  }

  const uploadImage = async (path, file) => {
    if (!file) return
    setBusy(true)
    try {
      const form = new FormData(); form.append('file', file)
      const res = await fetch('/api/admin/cms/upload-image', {
        method: 'POST', headers: { Authorization: `Bearer ${token}` }, body: form,
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.message || 'تعذر رفع الصورة')
      patch(path, data.url)
      setMessage({ ok: true, text: 'رُفعت الصورة مضغوطة في المسودة — انشر لتظهر' })
    } catch (e) { setMessage({ ok: false, text: e.message }) } finally { setBusy(false) }
  }

  if (!doc) return <div className="p-6 text-sm" style={{ color: 'var(--text-muted)' }}>{t('جاري تحميل إدارة محتوى الموقع…')}</div>

  const move = (path, index, delta) => {
    const list = [...path.reduce((n, k) => n[k], doc)]
    const target = index + delta
    if (target < 0 || target >= list.length) return
    ;[list[index], list[target]] = [list[target], list[index]]
    patch(path, list)
  }

  const linksEditor = (path, items) => (
    <div className="space-y-3">
      {items.map((item, i) => (
        <div key={i} className="grid gap-2 rounded-2xl border p-3 sm:grid-cols-[1fr_1fr_auto]" style={{ borderColor: 'var(--border)', background: 'var(--surface-2)' }}>
          <Field label="الاسم" value={item.label} onChange={(v) => patch([...path, i, 'label'], v)} />
          <Field label="الرابط" value={item.link} dir="ltr" onChange={(v) => patch([...path, i, 'link'], v)} />
          <div className="flex items-end gap-1 pb-1">
            <Toggle label="ظاهر" checked={item.visible} onChange={(v) => patch([...path, i, 'visible'], v)} />
            <button type="button" className="rounded-lg border px-2 py-1 text-xs" style={inputStyle} onClick={() => move(path, i, -1)}>↑</button>
            <button type="button" className="rounded-lg border px-2 py-1 text-xs" style={inputStyle} onClick={() => move(path, i, 1)}>↓</button>
            <button type="button" className="rounded-lg border px-2 py-1 text-xs" style={{ ...inputStyle, color: 'var(--danger)' }}
              onClick={() => patch(path, items.filter((_, x) => x !== i))}>{t('حذف')}</button>
          </div>
        </div>
      ))}
      <button type="button" className="rounded-xl border px-4 py-2 text-sm font-bold" style={inputStyle}
        onClick={() => patch(path, [...items, { label: '', link: '/', visible: true }])}>
        + {t('إضافة رابط')}
      </button>
    </div>
  )

  return (
    <div className="space-y-4">
      {/* بطاقة العنوان — قريبة من الصورة المرجعية */}
      <section className="rounded-3xl border p-5" style={{ background: 'var(--surface)', borderColor: 'var(--border)' }}>
        <div className="flex flex-wrap items-start gap-4">
          <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl"
            style={{ background: 'var(--info-surface)', color: 'var(--brand)' }}>
            <Globe className="h-7 w-7" />
          </div>
          <div className="min-w-0 flex-1 basis-full sm:basis-auto">
            <h2 className="text-xl font-extrabold sm:text-2xl" style={{ color: 'var(--text)' }}>
              {t('نظام إدارة محتوى الموقع')} (Website CMS)
            </h2>
            <p className="mt-1 text-sm leading-relaxed" style={{ color: 'var(--text-muted)' }}>
              {t('تحكم ديناميكي كامل في كافة نصوص وروابط وصور وبطاقات الموقع العام دون الحاجة لتعديل الكود المصدري. التعديلات مسودة حتى النشر.')}
            </p>
            <p className="mt-1 text-xs" style={{ color: 'var(--text-muted)' }}>
              {t('النسخة المنشورة')}: {meta?.version ?? 0}
              {meta?.published_by ? ` — ${meta.published_by}` : ''}
            </p>
          </div>
          <span className="inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-bold"
            style={{ borderColor: 'var(--success)', color: 'var(--success)', background: 'var(--success-surface, var(--surface-2))' }}>
            <span className="h-2 w-2 rounded-full" style={{ background: 'var(--success)' }} />
            {t('نشر فوري ومباشر')}
          </span>
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          <button type="button" disabled={busy} onClick={load}
            className="inline-flex items-center gap-2 rounded-2xl border px-4 py-2.5 text-sm font-bold disabled:opacity-50" style={inputStyle}>
            <RefreshCw className="h-4 w-4" /> {t('تحديث')}
          </button>
          <button type="button" disabled={busy}
            onClick={async () => { await call('/api/admin/cms/draft', 'PUT', { document: doc }, 'حُفظت المسودة'); setShowPreview(true) }}
            className="inline-flex items-center gap-2 rounded-2xl px-4 py-2.5 text-sm font-bold disabled:opacity-50"
            style={{ background: 'var(--brand)', color: 'var(--brand-contrast)' }}>
            <Eye className="h-4 w-4" /> {t('معاينة الموقع المباشر')}
          </button>
          <button type="button" disabled={busy}
            onClick={() => call('/api/admin/cms/draft', 'PUT', { document: doc }, 'حُفظت المسودة')}
            className="inline-flex items-center gap-2 rounded-2xl border px-4 py-2.5 text-sm font-bold disabled:opacity-50" style={inputStyle}>
            <Save className="h-4 w-4" /> {t('حفظ مسودة')}
          </button>
          <button type="button" disabled={busy}
            onClick={() => { if (window.confirm(t('نشر المسودة فورًا على الموقع العام؟'))) call('/api/admin/cms/publish', 'POST', { document: doc }, 'نُشر المحتوى فورًا على الموقع') }}
            className="inline-flex items-center gap-2 rounded-2xl px-4 py-2.5 text-sm font-bold disabled:opacity-50"
            style={{ background: 'var(--success)', color: 'var(--brand-contrast)' }}>
            <Rocket className="h-4 w-4" /> {t('نشر فوري')}
          </button>
        </div>
        {message && (
          <p className="mt-3 rounded-xl px-3 py-2 text-sm font-semibold" role="status"
            style={{ background: 'var(--surface-2)', color: message.ok ? 'var(--success)' : 'var(--danger)' }}>
            {t(message.text)}
          </p>
        )}
        {showPreview && (
          <div className="mt-4">
            <div className="mb-2 flex items-center gap-2">
              <button type="button" onClick={() => setPreviewWidth('phone')}
                className="inline-flex items-center gap-1 rounded-xl border px-3 py-1.5 text-xs font-bold" style={inputStyle}>
                <Smartphone className="h-4 w-4" /> {t('هاتف')}
              </button>
              <button type="button" onClick={() => setPreviewWidth('desktop')}
                className="inline-flex items-center gap-1 rounded-xl border px-3 py-1.5 text-xs font-bold" style={inputStyle}>
                <Monitor className="h-4 w-4" /> {t('حاسوب')}
              </button>
              <span className="text-xs" style={{ color: 'var(--text-muted)' }}>{t('معاينة مسودة — لا يراها الزوار')}</span>
            </div>
            <div className="mx-auto overflow-hidden rounded-2xl border" style={{ borderColor: 'var(--border)', width: previewWidth === 'phone' ? 390 : '100%', maxWidth: '100%' }}>
              <iframe title={t('معاينة الموقع')} src="/?cms_preview=1" className="h-[640px] w-full" />
            </div>
          </div>
        )}
      </section>

      {/* التبويبات */}
      <div className="flex gap-2 overflow-x-auto pb-1" role="tablist" aria-label={t('إدارة محتوى الموقع')}>
        {TABS.map(({ id, label, icon: Icon }) => (
          <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
            className="inline-flex shrink-0 items-center gap-2 rounded-2xl px-4 py-2.5 text-sm font-bold"
            style={tab === id
              ? { background: 'var(--brand)', color: 'var(--brand-contrast)' }
              : { background: 'var(--surface)', color: 'var(--text)', border: '1px solid var(--border)' }}>
            <Icon className="h-4 w-4" /> {t(label)}
          </button>
        ))}
      </div>

      <section className="rounded-3xl border p-5" style={{ background: 'var(--surface)', borderColor: 'var(--border)' }}>
        {tab === 'identity' && (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="اسم الموقع" value={doc.identity.site_name} onChange={(v) => patch(['identity', 'site_name'], v)} />
            <Field label="وصف الموقع" value={doc.identity.site_description} onChange={(v) => patch(['identity', 'site_description'], v)} />
            {[['logo_url', 'الشعار'], ['favicon_url', 'الأيقونة'], ['hero_image_url', 'صورة الواجهة الرئيسية']].map(([key, label]) => (
              <div key={key}>
                <Field label={`${label} (رابط)`} value={doc.identity[key]?.startsWith('data:') ? '' : doc.identity[key]} dir="ltr"
                  onChange={(v) => patch(['identity', key], v)} />
                <div className="mt-2 flex items-center gap-3">
                  {doc.identity[key] && <img src={doc.identity[key]} alt="" className="h-12 w-12 rounded-xl object-contain" style={{ background: 'var(--surface-2)' }} />}
                  <label className="cursor-pointer rounded-xl border px-3 py-1.5 text-xs font-bold" style={inputStyle}>
                    {t('رفع صورة مضغوطة')}
                    <input type="file" accept="image/*" className="hidden" onChange={(e) => uploadImage(['identity', key], e.target.files?.[0])} />
                  </label>
                  {doc.identity[key] && (
                    <button type="button" className="text-xs font-bold" style={{ color: 'var(--danger)' }}
                      onClick={() => patch(['identity', key], '')}>{t('إزالة')}</button>
                  )}
                </div>
              </div>
            ))}
            <Field label="لون البراند (فاتح)" value={doc.identity.theme_primary} dir="ltr" onChange={(v) => patch(['identity', 'theme_primary'], v)} />
            <Field label="لون البراند (داكن)" value={doc.identity.theme_primary_dark} dir="ltr" onChange={(v) => patch(['identity', 'theme_primary_dark'], v)} />
            <label className="block">
              <span className={labelCls} style={{ color: 'var(--text)' }}>{t('المظهر الافتراضي')}</span>
              <select className={inputCls} style={inputStyle} value={doc.identity.default_theme}
                onChange={(e) => patch(['identity', 'default_theme'], e.target.value)}>
                <option value="light">{t('فاتح')}</option><option value="dark">{t('داكن')}</option>
              </select>
            </label>
          </div>
        )}

        {tab === 'home' && (
          <div className="space-y-5">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="شارة الواجهة" value={doc.home.hero_badge} onChange={(v) => patch(['home', 'hero_badge'], v)} />
              <Field label="العنوان — سطر أول" value={doc.home.hero_title_line1} onChange={(v) => patch(['home', 'hero_title_line1'], v)} />
              <Field label="العنوان — سطر ثانٍ" value={doc.home.hero_title_line2} onChange={(v) => patch(['home', 'hero_title_line2'], v)} />
              <Field label="نص الواجهة" value={doc.home.hero_subtitle} textarea onChange={(v) => patch(['home', 'hero_subtitle'], v)} />
              <Field label="زر رئيسي — نص" value={doc.home.hero_primary_label} onChange={(v) => patch(['home', 'hero_primary_label'], v)} />
              <Field label="زر رئيسي — رابط" value={doc.home.hero_primary_link} dir="ltr" onChange={(v) => patch(['home', 'hero_primary_link'], v)} />
              <Field label="زر ثانوي — نص" value={doc.home.hero_secondary_label} onChange={(v) => patch(['home', 'hero_secondary_label'], v)} />
              <Field label="زر ثانوي — رابط" value={doc.home.hero_secondary_link} dir="ltr" onChange={(v) => patch(['home', 'hero_secondary_link'], v)} />
            </div>
            <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
              {t('إحصاءات الواجهة محسوبة تلقائيًا من بيانات الدليل الفعلية ولا تُكتب يدويًا.')}
            </p>
            {doc.home.sections.map((sec, i) => (
              <div key={sec.id} className="rounded-2xl border p-4" style={{ borderColor: 'var(--border)', background: 'var(--surface-2)' }}>
                <div className="mb-3 flex flex-wrap items-center gap-2">
                  <strong style={{ color: 'var(--text)' }}>{sec.id}</strong>
                  <Toggle label="ظاهر" checked={sec.visible} onChange={(v) => patch(['home', 'sections', i, 'visible'], v)} />
                  <button type="button" className="rounded-lg border px-2 py-1 text-xs" style={inputStyle} onClick={() => move(['home', 'sections'], i, -1)}>↑ {t('أعلى')}</button>
                  <button type="button" className="rounded-lg border px-2 py-1 text-xs" style={inputStyle} onClick={() => move(['home', 'sections'], i, 1)}>↓ {t('أسفل')}</button>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Field label="عنوان القسم" value={sec.title} onChange={(v) => patch(['home', 'sections', i, 'title'], v)} />
                  <Field label="وصف القسم" value={sec.subtitle} onChange={(v) => patch(['home', 'sections', i, 'subtitle'], v)} />
                </div>
                {sec.cards.length > 0 && (
                  <div className="mt-3 space-y-2">
                    {sec.cards.map((card, ci) => (
                      <div key={ci} className="grid gap-2 rounded-xl border p-3 sm:grid-cols-3" style={{ borderColor: 'var(--border)', background: 'var(--surface)' }}>
                        <Field label="بطاقة — عنوان" value={card.title} onChange={(v) => patch(['home', 'sections', i, 'cards', ci, 'title'], v)} />
                        <Field label="بطاقة — نص" value={card.text} onChange={(v) => patch(['home', 'sections', i, 'cards', ci, 'text'], v)} />
                        <Field label="بطاقة — رابط" value={card.link} dir="ltr" onChange={(v) => patch(['home', 'sections', i, 'cards', ci, 'link'], v)} />
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        {tab === 'nav' && (
          <div className="space-y-3">
            <p className="text-sm" style={{ color: 'var(--text-muted)' }}>
              {t('روابط سطح المكتب في الهيدر. إخفاء رابط هنا لا يحذف الصفحة ولا وجهات الموبايل والسايدبار.')}
            </p>
            {linksEditor(['nav', 'links'], doc.nav.links)}
          </div>
        )}

        {tab === 'footer' && (
          <div className="space-y-5">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="نبذة التذييل" value={doc.footer.about} textarea onChange={(v) => patch(['footer', 'about'], v)} />
              <Field label="العنوان" value={doc.footer.address} onChange={(v) => patch(['footer', 'address'], v)} />
              <Field label="البريد" value={doc.footer.contact_email} dir="ltr" onChange={(v) => patch(['footer', 'contact_email'], v)} />
              <Field label="الهاتف" value={doc.footer.contact_phone} dir="ltr" onChange={(v) => patch(['footer', 'contact_phone'], v)} />
              <Field label="حقوق النشر" value={doc.footer.copyright} onChange={(v) => patch(['footer', 'copyright'], v)} />
              <Field label="سطر المطوّر" value={doc.footer.developer} onChange={(v) => patch(['footer', 'developer'], v)} />
              {[['social_facebook', 'فيسبوك'], ['social_x', 'X'], ['social_instagram', 'إنستجرام'],
                ['social_youtube', 'يوتيوب'], ['social_whatsapp', 'واتساب']].map(([key, label]) => (
                <Field key={key} label={`${label} (رابط حقيقي فقط — الفارغ لا يظهر)`} value={doc.footer[key]} dir="ltr"
                  onChange={(v) => patch(['footer', key], v)} />
              ))}
            </div>
            <h3 className="font-bold" style={{ color: 'var(--text)' }}>{t('روابط سريعة')}</h3>
            {linksEditor(['footer', 'links'], doc.footer.links)}
            <h3 className="font-bold" style={{ color: 'var(--text)' }}>{t('روابط قانونية')}</h3>
            {linksEditor(['footer', 'legal_links'], doc.footer.legal_links)}
          </div>
        )}

        {tab === 'seo' && (
          <div className="space-y-3">
            <p className="text-sm" style={{ color: 'var(--text-muted)' }}>
              {t('صفحات الحسابات والسجلات الخاصة ممنوعة من الفهرسة إجباريًا ولا تظهر هنا.')}
            </p>
            {doc.seo.pages.map((page, i) => (
              <div key={page.path} className="grid gap-2 rounded-2xl border p-3 sm:grid-cols-2" style={{ borderColor: 'var(--border)', background: 'var(--surface-2)' }}>
                <strong className="sm:col-span-2" style={{ color: 'var(--text)' }}>{t(page.label)} <span dir="ltr" className="text-xs">{page.path}</span></strong>
                <Field label="العنوان" value={page.title} onChange={(v) => patch(['seo', 'pages', i, 'title'], v)} />
                <Field label="الوصف" value={page.description} onChange={(v) => patch(['seo', 'pages', i, 'description'], v)} />
                <Field label="الرابط الأساسي (Canonical)" value={page.canonical} dir="ltr" onChange={(v) => patch(['seo', 'pages', i, 'canonical'], v)} />
                <Field label="صورة المشاركة" value={page.og_image?.startsWith('data:') ? '' : page.og_image} dir="ltr" onChange={(v) => patch(['seo', 'pages', i, 'og_image'], v)} />
                <Toggle label="السماح بالفهرسة" checked={page.index} onChange={(v) => patch(['seo', 'pages', i, 'index'], v)} />
              </div>
            ))}
          </div>
        )}

        {tab === 'announcements' && (
          <div className="space-y-3">
            {doc.announcements.map((ann, i) => (
              <div key={ann.id} className="grid gap-2 rounded-2xl border p-3 sm:grid-cols-2" style={{ borderColor: 'var(--border)', background: 'var(--surface-2)' }}>
                <Field label="نص الإعلان" value={ann.text} onChange={(v) => patch(['announcements', i, 'text'], v)} />
                <Field label="رابط (اختياري)" value={ann.link} dir="ltr" onChange={(v) => patch(['announcements', i, 'link'], v)} />
                <label className="block"><span className={labelCls} style={{ color: 'var(--text)' }}>{t('الأهمية')}</span>
                  <select className={inputCls} style={inputStyle} value={ann.level} onChange={(e) => patch(['announcements', i, 'level'], e.target.value)}>
                    <option value="info">{t('معلومة')}</option><option value="warning">{t('تنبيه')}</option><option value="urgent">{t('عاجل')}</option>
                  </select></label>
                <label className="block"><span className={labelCls} style={{ color: 'var(--text)' }}>{t('الجمهور')}</span>
                  <select className={inputCls} style={inputStyle} value={ann.audience} onChange={(e) => patch(['announcements', i, 'audience'], e.target.value)}>
                    <option value="all">{t('الكل')}</option><option value="guests">{t('الزوار')}</option>
                    <option value="patients">{t('المرضى')}</option><option value="providers">{t('مقدمو الخدمة')}</option>
                  </select></label>
                <Field label="يبدأ" value={ann.starts_at} dir="ltr" onChange={(v) => patch(['announcements', i, 'starts_at'], v)} />
                <Field label="ينتهي" value={ann.ends_at} dir="ltr" onChange={(v) => patch(['announcements', i, 'ends_at'], v)} />
                <div className="flex items-center gap-3 sm:col-span-2">
                  <Toggle label="مفعّل" checked={ann.enabled} onChange={(v) => patch(['announcements', i, 'enabled'], v)} />
                  <button type="button" disabled={busy} className="rounded-xl border px-3 py-1.5 text-xs font-bold disabled:opacity-50"
                    style={{ ...inputStyle, color: 'var(--danger)' }}
                    onClick={() => call(`/api/admin/cms/announcements/${ann.id}/stop`, 'POST', null, 'أُوقف الإعلان فورًا')}>
                    {t('إيقاف فوري')}
                  </button>
                  <button type="button" className="text-xs font-bold" style={{ color: 'var(--danger)' }}
                    onClick={() => patch(['announcements'], doc.announcements.filter((_, x) => x !== i))}>{t('حذف من المسودة')}</button>
                </div>
              </div>
            ))}
            <button type="button" className="rounded-xl border px-4 py-2 text-sm font-bold" style={inputStyle}
              onClick={() => patch(['announcements'], [...doc.announcements,
                { id: `ann${Date.now() % 100000}`, text: '', link: '', level: 'info', audience: 'all', enabled: true, starts_at: '', ends_at: '' }])}>
              + {t('إعلان جديد')}
            </button>
          </div>
        )}

        {tab === 'templates' && (
          <div className="space-y-3">
            <p className="text-sm" style={{ color: 'var(--text-muted)' }}>
              {t('قوالب توعية وتشغيلية فقط، منفصلة عن رسائل حالة مريض بعينه. الإرسال من النسخة المنشورة وبتأكيد وعدد مستهدفين ظاهر.')}
            </p>
            {doc.templates.map((tpl, i) => (
              <div key={tpl.id} className="grid gap-2 rounded-2xl border p-3 sm:grid-cols-2" style={{ borderColor: 'var(--border)', background: 'var(--surface-2)' }}>
                <Field label="اسم القالب" value={tpl.name} onChange={(v) => patch(['templates', i, 'name'], v)} />
                <Field label="عنوان الرسالة" value={tpl.title} onChange={(v) => patch(['templates', i, 'title'], v)} />
                <Field label="نص الرسالة" value={tpl.body} textarea onChange={(v) => patch(['templates', i, 'body'], v)} />
                <label className="block"><span className={labelCls} style={{ color: 'var(--text)' }}>{t('الجمهور')}</span>
                  <select className={inputCls} style={inputStyle} value={tpl.audience} onChange={(e) => patch(['templates', i, 'audience'], e.target.value)}>
                    <option value="all">{t('الكل')} ({meta?.audience_counts?.all ?? '—'})</option>
                    <option value="patients">{t('المرضى')} ({meta?.audience_counts?.patients ?? '—'})</option>
                    <option value="providers">{t('مقدمو الخدمة')} ({meta?.audience_counts?.providers ?? '—'})</option>
                  </select></label>
                <div className="flex items-center gap-3 sm:col-span-2">
                  <Toggle label="مفعّل" checked={tpl.enabled} onChange={(v) => patch(['templates', i, 'enabled'], v)} />
                  <button type="button" disabled={busy} className="rounded-xl px-3 py-1.5 text-xs font-bold disabled:opacity-50"
                    style={{ background: 'var(--brand)', color: 'var(--brand-contrast)' }}
                    onClick={() => {
                      const count = meta?.audience_counts?.[tpl.audience]
                      if (window.confirm(`${t('إرسال القالب المنشور إلى')} ${count} ${t('مستخدم؟')}`)) {
                        call(`/api/admin/cms/templates/${tpl.id}/send`, 'POST',
                          { confirm: true, audience: tpl.audience, expected_count: count }, 'أُرسل القالب')
                      }
                    }}>
                    {t('إرسال')} ({meta?.audience_counts?.[tpl.audience] ?? '—'})
                  </button>
                </div>
              </div>
            ))}
            <button type="button" className="rounded-xl border px-4 py-2 text-sm font-bold" style={inputStyle}
              onClick={() => patch(['templates'], [...doc.templates,
                { id: `tpl${Date.now() % 100000}`, name: '', title: '', body: '', audience: 'all', enabled: true }])}>
              + {t('قالب جديد')}
            </button>
          </div>
        )}

        {tab === 'versions' && (
          <div className="grid gap-5 lg:grid-cols-2">
            <div>
              <h3 className="mb-2 font-bold" style={{ color: 'var(--text)' }}>{t('نسخ منشورة')}</h3>
              <ul className="space-y-2">
                {(meta?.versions || []).map((v) => (
                  <li key={v.version} className="flex flex-wrap items-center gap-2 rounded-xl border p-3 text-sm"
                    style={{ borderColor: 'var(--border)', color: 'var(--text)' }}>
                    <strong>{t('نسخة')} {v.version}</strong>
                    <span style={{ color: 'var(--text-muted)' }}>{v.published_by} — {v.created_at?.slice(0, 16).replace('T', ' ')}</span>
                    {v.note && <span style={{ color: 'var(--text-muted)' }}>{v.note}</span>}
                    <button type="button" disabled={busy} className="ms-auto rounded-lg border px-2 py-1 text-xs font-bold disabled:opacity-50" style={inputStyle}
                      onClick={() => { if (window.confirm(t('التراجع لهذه النسخة ونشرها فورًا؟'))) call('/api/admin/cms/revert', 'POST', { version: v.version }, 'تم التراجع والنشر') }}>
                      {t('تراجع')}
                    </button>
                  </li>
                ))}
                {!meta?.versions?.length && <li className="text-sm" style={{ color: 'var(--text-muted)' }}>{t('لا نسخ منشورة بعد')}</li>}
              </ul>
            </div>
            <div>
              <h3 className="mb-2 font-bold" style={{ color: 'var(--text)' }}>{t('سجل التدقيق')}</h3>
              <ul className="space-y-2">
                {(meta?.audit || []).map((a, i) => (
                  <li key={i} className="rounded-xl border p-3 text-sm" style={{ borderColor: 'var(--border)', color: 'var(--text)' }}>
                    {a.description}
                    <span className="block text-xs" style={{ color: 'var(--text-muted)' }}>
                      {a.user_email} — {a.created_at?.slice(0, 16).replace('T', ' ')}
                    </span>
                  </li>
                ))}
                {!meta?.audit?.length && <li className="text-sm" style={{ color: 'var(--text-muted)' }}>{t('لا نشاط بعد')}</li>}
              </ul>
            </div>
          </div>
        )}
      </section>
    </div>
  )
}
