// AdminSettingsPanel — push18 (Part B)
// نموذج إدارة إعدادات الموقع (الألوان والمظهر / المحتوى / SEO والصيانة).
// يحفظ عبر PATCH /api/admin/settings بالمفاتيح المتغيرة فقط، ثم يستدعي
// refresh() من SettingsContext فيتحدث الموقع العام فوراً.
// ملاحظة: لا توجد أي واجهة للحصص (quota) هنا أو في أي مكان في push18.

import { useEffect, useMemo, useState } from 'react'
import { Loader2, Save, RotateCcw, Palette, FileText, Search, Wrench, Megaphone } from 'lucide-react'
import { useAuth } from '../contexts/AuthContext'
import { useSettings, DEFAULT_SETTINGS, SETTINGS_KEYS } from '../contexts/SettingsContext'
import { useLanguage } from '../contexts/LanguageContext'

// حقول النموذج: كل مفتاح في عقد الإعدادات المشترك.
const TEXT_FIELDS_B2 = [
  { key: 'site_name', label: 'اسم الموقع', placeholder: 'صحتي' },
  { key: 'site_description', label: 'وصف الموقع', textarea: true, rows: 2, placeholder: 'منصة طبية شاملة للرعاية الصحية' },
  { key: 'hero_badge', label: 'شارة الواجهة الرئيسية', placeholder: 'منصة الرعاية الصحية الشاملة رقم #1' },
  { key: 'hero_title_line1', label: 'عنوان الواجهة — السطر الأول', placeholder: 'صحتك' },
  { key: 'hero_title_line2', label: 'عنوان الواجهة — السطر الثاني', placeholder: 'في أمان' },
  { key: 'hero_subtitle', label: 'العنوان الفرعي للواجهة', textarea: true, rows: 3 },
  { key: 'contact_email', label: 'البريد الإلكتروني للتواصل', inputType: 'email', dir: 'ltr' },
  { key: 'contact_phone', label: 'هاتف التواصل', inputType: 'tel', dir: 'ltr' },
  { key: 'footer_about', label: 'نبذة التذييل (عن المنصة)', textarea: true, rows: 3 },
  { key: 'footer_address', label: 'عنوان التذييل', placeholder: 'الإسكندرية، مصر' },
  { key: 'footer_copyright', label: 'سطر حقوق النشر', placeholder: '© 2026 صحتي. جميع الحقوق محفوظة.' },
  { key: 'footer_developer', label: 'سطر المطوّر', placeholder: 'تم التطوير بواسطة: أحمد حامد أحمد بهنسي | تواصل مع المطور' },
  { key: 'social_facebook', label: 'رابط فيسبوك', inputType: 'url', dir: 'ltr' },
]

const TEXT_FIELDS_B3 = [
  { key: 'seo_title', label: 'عنوان الصفحة (SEO)', placeholder: 'صحتي' },
  { key: 'seo_description', label: 'وصف الصفحة (SEO)', textarea: true, rows: 2, placeholder: 'صحتي - منصة طبية شاملة للرعاية الصحية' },
  { key: 'maintenance_message', label: 'رسالة الصيانة', textarea: true, rows: 2, placeholder: 'الموقع تحت الصيانة حالياً. نعود إليكم قريباً.' },
]

function Field({ label, children, hint }) {
  const { t } = useLanguage()
  return (
    <label className="block">
      <span className="mb-1 block text-sm font-medium text-gray-700">{t(label)}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-gray-400">{t(hint)}</span>}
    </label>
  )
}

function TextInput({ field, value, onChange }) {
  const { t } = useLanguage()
  const common = {
    value: value ?? '',
    onChange: (e) => onChange(field.key, e.target.value),
    dir: field.dir || undefined,
    placeholder: field.placeholder ? t(field.placeholder) : '',
    className: 'w-full rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm text-gray-900 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100',
  }
  return (
    <Field label={field.label}>
      {field.textarea ? <textarea {...common} rows={field.rows || 2} /> : <input type={field.inputType || 'text'} {...common} />}
    </Field>
  )
}

// حقل لون: قيمة oklch نصاً + معاينة لونية (oklch مدعوم في المتصفحات الحديثة).
// لا يوجد تحويل hex ←→ oklch هنا عمداً — القيمة تُحفظ كما كتبها المدير.
function ColorField({ label, value, onChange, fieldKey, hint }) {
  return (
    <Field label={label} hint={hint}>
      <div className="flex items-center gap-2">
        <span
          aria-hidden="true"
          className="h-9 w-9 shrink-0 rounded-lg border border-gray-200"
          style={{ background: value || 'transparent' }}
          title={value}
        />
        <input
          type="text"
          dir="ltr"
          value={value ?? ''}
          onChange={(e) => onChange(fieldKey, e.target.value)}
          placeholder="oklch(0.55 0.18 245)"
          className="w-full rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm text-gray-900 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
        />
      </div>
    </Field>
  )
}

function Toggle({ label, checked, onChange, hint }) {
  const { t } = useLanguage()
  return (
    <label className="flex items-start gap-3 rounded-xl border border-gray-200 bg-gray-50 px-3 py-2.5 cursor-pointer">
      <input
        type="checkbox"
        checked={!!checked}
        onChange={(e) => onChange(e.target.checked)}
        className="mt-0.5 h-4 w-4 shrink-0 accent-blue-600"
      />
      <span>
        <span className="block text-sm font-medium text-gray-700">{t(label)}</span>
        {hint && <span className="block text-xs text-gray-400">{t(hint)}</span>}
      </span>
    </label>
  )
}

function Section({ icon: Icon, title, subtitle, children }) {
  const { t } = useLanguage()
  return (
    <section className="rounded-2xl border border-gray-200 bg-white p-5 shadow-sm">
      <div className="mb-4 flex items-center gap-3">
        <div className="rounded-xl bg-blue-50 p-2 text-blue-600">
          <Icon className="h-5 w-5" />
        </div>
        <div>
          <h2 className="text-base font-bold text-gray-900">{t(title)}</h2>
          {subtitle && <p className="text-xs text-gray-500">{t(subtitle)}</p>}
        </div>
      </div>
      <div className="space-y-4">{children}</div>
    </section>
  )
}

export default function AdminSettingsPanel() {
  const { t } = useLanguage()
  const { settings, loading, refresh } = useSettings()
  const { token } = useAuth()
  const [form, setForm] = useState(null)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState(null)

  // تعبئة النموذج من الإعدادات المحمّلة (أو الافتراضيات عند فشل الجلب).
  useEffect(() => {
    setForm({ ...settings })
  }, [settings])

  const update = (key, value) => {
    setForm((prev) => ({ ...prev, [key]: value }))
    setMessage(null)
  }

  // المفاتيح المتغيرة فقط مقارنةً بآخر إعدادات محمّلة — لا نرسل ما لم يتغير.
  const changedKeys = useMemo(() => {
    if (!form) return []
    return SETTINGS_KEYS.filter((key) => form[key] !== settings[key])
  }, [form, settings])

  const handleReset = () => {
    setForm({ ...settings })
    setMessage(null)
  }

  const handleSave = async () => {
    if (!form || changedKeys.length === 0) {
      setMessage({ type: 'info', text: 'لا توجد تغييرات لحفظها.' })
      return
    }
    setSaving(true)
    setMessage(null)
    try {
      const payload = {}
      for (const key of changedKeys) payload[key] = form[key]
      const res = await fetch('/api/admin/settings', {
        method: 'PATCH',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(payload),
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(data.message || 'تعذّر حفظ الإعدادات')
      await refresh()
      setMessage({ type: 'success', text: 'تم حفظ الإعدادات بنجاح، وظهرت على الموقع فوراً.' })
    } catch (err) {
      setMessage({ type: 'error', text: err.message || 'حدث خطأ أثناء الحفظ. حاول مرة أخرى.' })
    } finally {
      setSaving(false)
    }
  }

  if (loading || !form) {
    return (
      <div className="flex items-center justify-center gap-2 rounded-2xl border border-gray-200 bg-white p-10 text-sm text-gray-500">
        <Loader2 className="h-5 w-5 animate-spin" /> {t('جارٍ تحميل الإعدادات…')}
      </div>
    )
  }

  return (
    <div className="space-y-5">
      {message && (
        <div
          role="status"
          className={`rounded-xl border px-4 py-3 text-sm font-medium ${
            message.type === 'success'
              ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
              : message.type === 'error'
                ? 'border-red-200 bg-red-50 text-red-800'
                : 'border-blue-200 bg-blue-50 text-blue-800'
          }`}
        >
          {t(message.text)}
        </div>
      )}

      {/* B1 — الألوان والمظهر */}
      <Section icon={Palette} title="الألوان والمظهر" subtitle="اللون الأساسي للوضع الفاتح والداكن، والمظهر الافتراضي للزوار الجدد">
        <div className="grid gap-4 sm:grid-cols-2">
          <ColorField
            label="اللون الأساسي — الوضع الفاتح"
            fieldKey="theme_primary"
            value={form.theme_primary}
            onChange={update}
            hint={t('الافتراضي: {value}', { value: DEFAULT_SETTINGS.theme_primary })}
          />
          <ColorField
            label="اللون الأساسي — الوضع الداكن"
            fieldKey="theme_primary_dark"
            value={form.theme_primary_dark}
            onChange={update}
            hint={t('الافتراضي: {value} — احتفظ بقيمة فاتحة هنا حتى لا تختفي الأزرار في الوضع الداكن', { value: DEFAULT_SETTINGS.theme_primary_dark })}
          />
        </div>
        <Field label="المظهر الافتراضي" hint="يُطبَّق على الزوار الجدد فقط — من حفظ تفضيلاً من قبل يبقى تفضيله كما هو">
          <select
            value={form.default_theme || 'light'}
            onChange={(e) => update('default_theme', e.target.value)}
            className="w-full rounded-xl border border-gray-200 bg-white px-3 py-2 text-sm text-gray-900 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
          >
            <option value="light">{t('فاتح')}</option>
            <option value="dark">{t('داكن')}</option>
          </select>
        </Field>
      </Section>

      {/* B2 — المحتوى */}
      <Section icon={FileText} title="المحتوى" subtitle="نصوص الواجهة الرئيسية والتذييل وبيانات التواصل والإعلانات">
        {TEXT_FIELDS_B2.slice(0, 6).map((field) => (
          <TextInput key={field.key} field={field} value={form[field.key]} onChange={update} />
        ))}
        <div className="rounded-xl border border-gray-200 bg-gray-50 p-4">
          <div className="mb-3 flex items-center gap-2 text-sm font-bold text-gray-800">
            <Megaphone className="h-4 w-4 text-blue-600" /> {t('شريط الإعلانات')}
          </div>
          <div className="space-y-3">
            <Toggle
              label="إظهار شريط الإعلانات أعلى الموقع"
              checked={form.announcement_enabled}
              onChange={(value) => update('announcement_enabled', value)}
            />
            <TextInput
              field={{ key: 'announcement_text', label: 'نص الإعلان', textarea: true, rows: 2, placeholder: 'اكتب نص الإعلان هنا…' }}
              value={form.announcement_text}
              onChange={update}
            />
          </div>
        </div>
        {TEXT_FIELDS_B2.slice(6).map((field) => (
          <TextInput key={field.key} field={field} value={form[field.key]} onChange={update} />
        ))}
      </Section>

      {/* B3 — تحسين محركات البحث والصيانة */}
      <Section
        icon={Search}
        title="تحسين محركات البحث والصيانة"
        subtitle="عنوان الصفحة ووصفها يظهران في تبويب المتصفح ونتائج البحث — أما معاينات واتساب/فيسبوك فتقرأ ملف index.html الثابت ولا تتغير من هنا"
      >
        {TEXT_FIELDS_B3.slice(0, 2).map((field) => (
          <TextInput key={field.key} field={field} value={form[field.key]} onChange={update} />
        ))}
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-4">
          <div className="mb-3 flex items-center gap-2 text-sm font-bold text-gray-800">
            <Wrench className="h-4 w-4 text-amber-600" /> {t('وضع الصيانة')}
          </div>
          <div className="space-y-3">
            <Toggle
              label="تفعيل وضع الصيانة"
              checked={form.maintenance_mode}
              onChange={(value) => update('maintenance_mode', value)}
              hint="عند التفعيل يرى الزوار صفحة الصيانة فقط — أما المديرون فيدخلون الموقع بشكل طبيعي"
            />
            <TextInput
              field={TEXT_FIELDS_B3[2]}
              value={form.maintenance_message}
              onChange={update}
            />
          </div>
        </div>
      </Section>

      {/* أزرار الحفظ */}
      <div className="sticky bottom-0 flex items-center gap-3 rounded-2xl border border-gray-200 bg-white/95 p-4 shadow-sm backdrop-blur">
        <button
          type="button"
          onClick={handleSave}
          disabled={saving || changedKeys.length === 0}
          className="flex items-center gap-2 rounded-xl bg-blue-600 px-5 py-2.5 text-sm font-bold text-white shadow-sm transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
          {saving ? t('جارٍ الحفظ…') : t('حفظ الإعدادات')}
        </button>
        <button
          type="button"
          onClick={handleReset}
          disabled={saving || changedKeys.length === 0}
          className="flex items-center gap-2 rounded-xl border border-gray-200 px-4 py-2.5 text-sm font-medium text-gray-600 transition-colors hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <RotateCcw className="h-4 w-4" /> {t('إلغاء التغييرات')}
        </button>
        <span className="mr-auto text-xs text-gray-400">
          {changedKeys.length > 0 ? t(changedKeys.length === 1 ? '{count} حقل متغيّر' : '{count} حقول متغيّرة', { count: changedKeys.length }) : t('لا توجد تغييرات')}
        </span>
      </div>
    </div>
  )
}
