import { useCallback, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  Building2, CalendarClock, ClipboardList, History, Inbox,
  Plus, Save, Trash2,
} from 'lucide-react'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'
import FacilityLocationField from '../components/FacilityLocationField'
import { formatDate, formatDateTime } from '../lib/dateFormat'

// الأساس المشترك لمقدّمي الخدمات (مرحلة 1): ملف مهني، خدمات،
// أيام/ساعات عمل وإغلاقات، وصندوق طلبات موحّد — لكل الأدوار.
// الألوان من متغيرات CSS فقط (فاتح/داكن)، والتواريخ ميلادية.

const DAYS = ['الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد']
const PLACES = [
  ['clinic', 'في العيادة'], ['facility', 'في المنشأة'],
  ['home', 'في المنزل'], ['online', 'عن بُعد'],
  ['delivery', 'توصيل'], ['pickup', 'استلام من المكان'],
]
const STATUS_LABELS = {
  new: 'جديد', under_review: 'قيد المراجعة', accepted: 'مقبول',
  rejected: 'مرفوض', completed: 'مكتمل', cancelled: 'ملغي',
}
const TRANSITION_LABELS = {
  under_review: 'بدء المراجعة', accepted: 'قبول', rejected: 'رفض',
  completed: 'إتمام', cancelled: 'إلغاء',
}

const card = {
  background: 'var(--surface)', border: '1px solid var(--border)',
  color: 'var(--text)',
}
const inputStyle = {
  background: 'var(--surface)', border: '1px solid var(--border)',
  color: 'var(--text)',
}
const muted = { color: 'var(--text-muted)' }
const primaryBtn = {
  background: 'var(--brand)', color: 'var(--brand-contrast)',
}
const ghostBtn = {
  background: 'var(--surface-2)', color: 'var(--text)',
  border: '1px solid var(--border)',
}

function Field({ label, children }) {
  const { t } = useLanguage()
  return (
    <label className="block min-w-0">
      <span className="mb-1 block text-sm font-semibold">{t(label)}</span>
      {children}
    </label>
  )
}

export default function ProviderWorkspacePage() {
  const { user, token } = useAuth()
  const { t, lang } = useLanguage()
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') || 'profile'
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const api = useCallback(async (path, options = {}) => {
    const res = await fetch(path, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
        ...(options.headers || {}),
      },
    })
    const data = await res.json().catch(() => ({}))
    if (!res.ok) throw new Error(data.message || t('تعذر تنفيذ الطلب'))
    return data
  }, [token, t])

  const notify = (text) => { setMessage(text); setError('') }
  const fail = (err) => { setError(err.message); setMessage('') }

  const tabs = [
    ['profile', 'الملف المهني', Building2],
    ['services', 'الخدمات', ClipboardList],
    ['hours', 'أوقات العمل والإغلاقات', CalendarClock],
    ['inbox', 'صندوق الطلبات', Inbox],
  ]

  return (
    <div className="mx-auto w-full max-w-6xl min-w-0 px-3 py-5 sm:px-6" style={{ color: 'var(--text)' }}>
      <h1 className="text-2xl font-black">{t('مساحة مقدّم الخدمة')}</h1>
      <p className="mt-1 text-sm" style={muted}>
        {t('ملفك المهني وخدماتك وأوقات عملك وطلبات جهتك في مكان واحد.')}
      </p>

      <div className="mt-4 flex gap-2 overflow-x-auto pb-1" role="tablist">
        {tabs.map(([key, label, Icon]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key}
            onClick={() => setParams({ tab: key })}
            className="flex shrink-0 items-center gap-1.5 rounded-xl px-3.5 py-2.5 text-sm font-bold"
            style={tab === key ? primaryBtn : ghostBtn}>
            <Icon className="h-4 w-4" /> {t(label)}
          </button>
        ))}
      </div>

      {message && (
        <p role="status" className="mt-3 rounded-xl px-4 py-2.5 text-sm font-semibold"
          style={{ background: 'var(--success-surface)', color: 'var(--success)' }}>
          {t(message)}
        </p>
      )}
      {error && (
        <p role="alert" className="mt-3 rounded-xl px-4 py-2.5 text-sm font-semibold"
          style={{ background: 'var(--danger-surface)', color: 'var(--danger)' }}>
          {error}
        </p>
      )}

      <div className="mt-4 min-w-0">
        {tab === 'profile' && (
          <ProfileTab api={api} token={token} notify={notify} fail={fail} user={user} />
        )}
        {tab === 'services' && (
          <ServicesTab api={api} notify={notify} fail={fail} />
        )}
        {tab === 'hours' && (
          <HoursTab api={api} notify={notify} fail={fail} lang={lang} />
        )}
        {tab === 'inbox' && (
          <InboxTab api={api} notify={notify} fail={fail} lang={lang} />
        )}
      </div>
    </div>
  )
}

function ProfileTab({ api, token, notify, fail }) {
  const { t } = useLanguage()
  const [form, setForm] = useState(null)
  const [phones, setPhones] = useState('')
  const [location, setLocation] = useState({ latitude: null, longitude: null, accuracy_m: null })
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    api('/api/provider/profile').then((data) => {
      setForm(data.profile)
      setPhones((data.profile.phones || []).join('، '))
      setLocation({
        latitude: data.profile.latitude, longitude: data.profile.longitude,
        accuracy_m: data.profile.location_accuracy_m,
      })
    }).catch(fail)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])

  if (!form) return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }))

  const save = async () => {
    setSaving(true)
    try {
      const data = await api('/api/provider/profile', {
        method: 'PUT',
        body: JSON.stringify({
          display_name: form.display_name, description: form.description,
          specialty: form.specialty, address: form.address, city: form.city,
          phones: phones.split(/[،,]/).map((p) => p.trim()).filter(Boolean),
          latitude: location.latitude, longitude: location.longitude,
          location_accuracy_m: location.accuracy_m,
        }),
      })
      setForm(data.profile)
      notify('تم حفظ الملف المهني')
    } catch (err) { fail(err) } finally { setSaving(false) }
  }

  const uploadImage = async (file) => {
    if (!file) return
    const body = new FormData()
    body.append('image', file)
    try {
      const res = await fetch('/api/provider/profile-image', {
        method: 'POST', headers: { Authorization: `Bearer ${token}` }, body,
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(data.message || t('تعذر رفع الصورة'))
      setForm(data.profile)
      notify('تم حفظ الصورة/الشعار')
    } catch (err) { fail(err) }
  }

  return (
    <section className="rounded-2xl p-4 shadow-sm sm:p-6" style={card}>
      <div className="flex flex-wrap items-center gap-4">
        {form.image_url
          ? <img src={form.image_url} alt="" className="h-20 w-20 rounded-2xl object-cover" />
          : (
            <span className="flex h-20 w-20 items-center justify-center rounded-2xl text-2xl font-black"
              style={{ background: 'var(--surface-2)', color: 'var(--brand)' }}>
              {(form.display_name || 'ص').charAt(0)}
            </span>
          )}
        <div className="min-w-0">
          <p className="text-lg font-black">{form.display_name || t(form.role_label)}</p>
          <p className="text-sm" style={muted}>
            {t(form.role_label)}
            {' · '}
            {form.approved ? t('حساب معتمد') : t('بانتظار الاعتماد')}
            {form.approved && !form.published ? ` · ${t('غير منشور للعامة بعد')}` : ''}
          </p>
          <label className="mt-2 inline-block cursor-pointer rounded-xl px-3 py-2 text-sm font-bold" style={ghostBtn}>
            {t('رفع صورة/شعار')}
            <input type="file" accept="image/jpeg,image/png,image/webp" className="hidden"
              onChange={(e) => uploadImage(e.target.files?.[0])} />
          </label>
        </div>
      </div>

      <div className="mt-5 grid gap-4 sm:grid-cols-2">
        <Field label="الاسم المعروض للمرضى">
          <input value={form.display_name || ''} onChange={set('display_name')}
            className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
        </Field>
        <Field label="التخصص أو نوع المنشأة">
          <input value={form.specialty || ''} onChange={set('specialty')}
            className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
        </Field>
        <div className="sm:col-span-2">
          <Field label="وصف مختصر">
            <textarea value={form.description || ''} onChange={set('description')} rows={3}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
        </div>
        <Field label="العنوان">
          <input value={form.address || ''} onChange={set('address')}
            className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
        </Field>
        <Field label="المدينة">
          <input value={form.city || ''} onChange={set('city')}
            className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
        </Field>
        <div className="sm:col-span-2">
          <Field label="أرقام التواصل (افصل بينها بفاصلة)">
            <input value={phones} onChange={(e) => setPhones(e.target.value)} dir="ltr"
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
        </div>
      </div>

      <div className="mt-4">
        <FacilityLocationField value={location} onChange={setLocation} />
      </div>

      <button type="button" onClick={save} disabled={saving}
        className="mt-5 flex items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-bold disabled:opacity-60"
        style={primaryBtn}>
        <Save className="h-4 w-4" /> {saving ? t('جارٍ الحفظ…') : t('حفظ الملف المهني')}
      </button>
    </section>
  )
}

const EMPTY_SERVICE = {
  name: '', description: '', price: '', requirements: '',
  duration_minutes: '', delivery_places: [], is_active: false,
}

function ServicesTab({ api, notify, fail }) {
  const { t } = useLanguage()
  const [services, setServices] = useState(null)
  const [form, setForm] = useState(EMPTY_SERVICE)
  const [editingId, setEditingId] = useState(null)

  const load = useCallback(() => {
    api('/api/provider/services')
      .then((data) => setServices(data.services)).catch(fail)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])
  useEffect(load, [load])

  const save = async () => {
    const payload = {
      ...form,
      price: form.price === '' ? null : Number(form.price),
      duration_minutes: form.duration_minutes === ''
        ? null : Number(form.duration_minutes),
    }
    try {
      if (editingId) {
        await api(`/api/provider/services/${editingId}`, {
          method: 'PUT', body: JSON.stringify(payload),
        })
        notify('تم حفظ الخدمة')
      } else {
        await api('/api/provider/services', {
          method: 'POST', body: JSON.stringify(payload),
        })
        notify('تمت إضافة الخدمة')
      }
      setForm(EMPTY_SERVICE); setEditingId(null); load()
    } catch (err) { fail(err) }
  }

  const toggle = async (service) => {
    try {
      await api(`/api/provider/services/${service.id}`, {
        method: 'PUT', body: JSON.stringify({ is_active: !service.is_active }),
      })
      notify(service.is_active ? 'أُوقفت الخدمة عن الظهور للمرضى' : 'فُعّلت الخدمة وتظهر الآن للمرضى')
      load()
    } catch (err) { fail(err) }
  }

  const remove = async (service) => {
    try {
      await api(`/api/provider/services/${service.id}`, { method: 'DELETE' })
      notify('تم حذف الخدمة'); load()
    } catch (err) { fail(err) }
  }

  const edit = (service) => {
    setEditingId(service.id)
    setForm({
      name: service.name, description: service.description || '',
      price: service.price ?? '', requirements: service.requirements || '',
      duration_minutes: service.duration_minutes ?? '',
      delivery_places: service.delivery_places || [],
      is_active: service.is_active,
    })
  }

  if (!services) return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>

  return (
    <div className="grid min-w-0 gap-4">
      <section className="rounded-2xl p-4 shadow-sm sm:p-6" style={card}>
        <h2 className="font-black">{editingId ? t('تعديل خدمة') : t('إضافة خدمة')}</h2>
        <p className="mt-1 text-sm" style={muted}>
          {t('لا تظهر الخدمة للمرضى إلا بعد تفعيلك لها. اترك السعر فارغًا ليظهر «السعر يحدد عند الطلب».')}
        </p>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field label="اسم الخدمة">
            <input value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          <Field label="السعر بالجنيه (اختياري)">
            <input type="number" min="0" step="any" value={form.price}
              placeholder={t('السعر يحدد عند الطلب')}
              onChange={(e) => setForm({ ...form, price: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          <Field label="المدة بالدقائق (اختياري)">
            <input type="number" min="1" value={form.duration_minutes}
              onChange={(e) => setForm({ ...form, duration_minutes: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          <Field label="متطلبات الخدمة">
            <input value={form.requirements}
              onChange={(e) => setForm({ ...form, requirements: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          <div className="sm:col-span-2">
            <Field label="وصف الخدمة">
              <textarea rows={2} value={form.description}
                onChange={(e) => setForm({ ...form, description: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
          </div>
        </div>
        <p className="mt-4 text-sm font-semibold">{t('أماكن التقديم')}</p>
        <div className="mt-2 flex flex-wrap gap-2">
          {PLACES.map(([key, label]) => {
            const active = form.delivery_places.includes(key)
            return (
              <button key={key} type="button" aria-pressed={active}
                onClick={() => setForm({
                  ...form,
                  delivery_places: active
                    ? form.delivery_places.filter((p) => p !== key)
                    : [...form.delivery_places, key],
                })}
                className="rounded-full px-3 py-1.5 text-sm font-semibold"
                style={active ? primaryBtn : ghostBtn}>
                {t(label)}
              </button>
            )
          })}
        </div>
        <label className="mt-4 flex items-center gap-2 text-sm font-semibold">
          <input type="checkbox" checked={form.is_active}
            onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />
          {t('مفعّلة وتظهر للمرضى')}
        </label>
        <div className="mt-4 flex flex-wrap gap-2">
          <button type="button" onClick={save}
            className="flex items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-bold"
            style={primaryBtn}>
            {editingId ? <Save className="h-4 w-4" /> : <Plus className="h-4 w-4" />}
            {editingId ? t('حفظ الخدمة') : t('إضافة الخدمة')}
          </button>
          {editingId && (
            <button type="button" style={ghostBtn}
              onClick={() => { setEditingId(null); setForm(EMPTY_SERVICE) }}
              className="rounded-xl px-4 py-2.5 text-sm font-bold">
              {t('إلغاء التعديل')}
            </button>
          )}
        </div>
      </section>

      {services.length === 0 && (
        <section className="rounded-2xl p-6 text-center shadow-sm" style={card}>
          <p className="font-bold">{t('لا خدمات بعد')}</p>
          <p className="mt-1 text-sm" style={muted}>
            {t('أضف أول خدمة من النموذج بالأعلى، وفعّلها عندما تكون جاهزة للمرضى.')}
          </p>
        </section>
      )}
      {services.map((service) => (
        <section key={service.id} className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="font-black">{service.name}</p>
              <p className="mt-1 text-sm" style={muted}>
                {service.price != null
                  ? `${service.price} ${t('جنيه')}` : t('السعر يحدد عند الطلب')}
                {service.duration_minutes
                  ? ` · ${service.duration_minutes} ${t('دقيقة')}` : ''}
                {service.delivery_places?.length
                  ? ` · ${service.delivery_places.map(
                    (p) => t(PLACES.find(([k]) => k === p)?.[1] || p)).join('، ')}`
                  : ''}
              </p>
              {service.description && <p className="mt-1 text-sm">{service.description}</p>}
              {service.requirements && (
                <p className="mt-1 text-sm" style={muted}>
                  {t('المتطلبات')}: {service.requirements}
                </p>
              )}
            </div>
            <span className="rounded-full px-3 py-1 text-xs font-bold"
              style={service.is_active
                ? { background: 'var(--success-surface)', color: 'var(--success)' }
                : { background: 'var(--surface-2)', color: 'var(--text-muted)' }}>
              {service.is_active ? t('مفعّلة للمرضى') : t('غير مفعّلة')}
            </span>
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" onClick={() => toggle(service)} style={ghostBtn}
              className="rounded-xl px-3.5 py-2 text-sm font-bold">
              {service.is_active ? t('إيقاف الظهور') : t('تفعيل للمرضى')}
            </button>
            <button type="button" onClick={() => edit(service)} style={ghostBtn}
              className="rounded-xl px-3.5 py-2 text-sm font-bold">{t('تعديل')}</button>
            <button type="button" onClick={() => remove(service)}
              className="flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-sm font-bold"
              style={{ background: 'var(--danger-surface)', color: 'var(--danger)' }}>
              <Trash2 className="h-4 w-4" /> {t('حذف')}
            </button>
          </div>
        </section>
      ))}
    </div>
  )
}

function HoursTab({ api, notify, fail, lang }) {
  const { t } = useLanguage()
  const [rows, setRows] = useState(null)
  const [closures, setClosures] = useState([])
  const [closureForm, setClosureForm] = useState(
    { start_date: '', end_date: '', reason: '' })

  const load = useCallback(() => {
    api('/api/provider/working-hours').then((data) => {
      const byDay = {}
      ;(data.working_hours || []).forEach((r) => { byDay[r.day_of_week] = r })
      setRows(DAYS.map((_, day) => ({
        day_of_week: day,
        start_time: byDay[day]?.start_time || '09:00',
        end_time: byDay[day]?.end_time || '17:00',
        is_open: byDay[day] ? !!byDay[day].is_open : false,
      })))
      setClosures(data.closures || [])
    }).catch(fail)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])
  useEffect(load, [load])

  if (!rows) return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>

  const saveHours = async () => {
    try {
      await api('/api/provider/working-hours', {
        method: 'PUT', body: JSON.stringify({ working_hours: rows }),
      })
      notify('تم حفظ أيام وساعات العمل — الحجز خارجها مرفوض من الخادم')
    } catch (err) { fail(err) }
  }

  const addClosure = async () => {
    try {
      await api('/api/provider/closures', {
        method: 'POST', body: JSON.stringify(closureForm),
      })
      setClosureForm({ start_date: '', end_date: '', reason: '' })
      notify('تمت إضافة فترة الإغلاق'); load()
    } catch (err) { fail(err) }
  }

  const removeClosure = async (id) => {
    try {
      await api(`/api/provider/closures/${id}`, { method: 'DELETE' })
      notify('تم حذف فترة الإغلاق'); load()
    } catch (err) { fail(err) }
  }

  return (
    <div className="grid min-w-0 gap-4">
      <section className="rounded-2xl p-4 shadow-sm sm:p-6" style={card}>
        <h2 className="font-black">{t('أيام وساعات العمل')}</h2>
        <p className="mt-1 text-sm" style={muted}>
          {t('الحجز خارج هذه الأوقات يُرفض من الخادم. إن لم تحدد ساعات بعد، لن يُمنع الحجز بسبب الساعات.')}
        </p>
        <div className="mt-4 grid gap-2">
          {rows.map((row, i) => (
            <div key={row.day_of_week}
              className="flex flex-wrap items-center gap-3 rounded-xl px-3 py-2.5"
              style={{ background: 'var(--surface-2)' }}>
              <label className="flex w-28 items-center gap-2 text-sm font-bold">
                <input type="checkbox" checked={row.is_open}
                  onChange={(e) => setRows(rows.map((r, j) => (
                    j === i ? { ...r, is_open: e.target.checked } : r)))} />
                {t(DAYS[row.day_of_week])}
              </label>
              <input type="time" value={row.start_time} disabled={!row.is_open}
                aria-label={t('وقت الفتح')}
                onChange={(e) => setRows(rows.map((r, j) => (
                  j === i ? { ...r, start_time: e.target.value } : r)))}
                className="rounded-lg px-2 py-1.5 text-sm disabled:opacity-40"
                style={inputStyle} />
              <span className="text-sm" style={muted}>{t('إلى')}</span>
              <input type="time" value={row.end_time} disabled={!row.is_open}
                aria-label={t('وقت الإغلاق')}
                onChange={(e) => setRows(rows.map((r, j) => (
                  j === i ? { ...r, end_time: e.target.value } : r)))}
                className="rounded-lg px-2 py-1.5 text-sm disabled:opacity-40"
                style={inputStyle} />
            </div>
          ))}
        </div>
        <button type="button" onClick={saveHours} style={primaryBtn}
          className="mt-4 flex items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-bold">
          <Save className="h-4 w-4" /> {t('حفظ أوقات العمل')}
        </button>
      </section>

      <section className="rounded-2xl p-4 shadow-sm sm:p-6" style={card}>
        <h2 className="font-black">{t('فترات الإغلاق والإجازات')}</h2>
        <p className="mt-1 text-sm" style={muted}>
          {t('أي حجز داخل فترة إغلاق يُرفض من الخادم. التواريخ ميلادية.')}
        </p>
        <div className="mt-4 grid gap-4 sm:grid-cols-3">
          <Field label="من تاريخ">
            <input type="date" value={closureForm.start_date}
              onChange={(e) => setClosureForm(
                { ...closureForm, start_date: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          <Field label="إلى تاريخ">
            <input type="date" value={closureForm.end_date}
              onChange={(e) => setClosureForm(
                { ...closureForm, end_date: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          <Field label="السبب (اختياري)">
            <input value={closureForm.reason}
              onChange={(e) => setClosureForm(
                { ...closureForm, reason: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
        </div>
        <button type="button" onClick={addClosure} style={primaryBtn}
          className="mt-4 flex items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-bold">
          <Plus className="h-4 w-4" /> {t('إضافة فترة إغلاق')}
        </button>
        {closures.length > 0 && (
          <ul className="mt-4 grid gap-2">
            {closures.map((closure) => (
              <li key={closure.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-xl px-3 py-2.5 text-sm"
                style={{ background: 'var(--surface-2)' }}>
                <span>
                  {formatDate(closure.start_date, lang)} — {formatDate(closure.end_date, lang)}
                  {closure.reason ? ` · ${closure.reason}` : ''}
                </span>
                <button type="button" onClick={() => removeClosure(closure.id)}
                  className="flex items-center gap-1 rounded-lg px-2.5 py-1.5 font-bold"
                  style={{ background: 'var(--danger-surface)', color: 'var(--danger)' }}>
                  <Trash2 className="h-3.5 w-3.5" /> {t('حذف')}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}

function InboxTab({ api, notify, fail, lang }) {
  const { t } = useLanguage()
  const [data, setData] = useState(null)
  const [filter, setFilter] = useState('')
  const [history, setHistory] = useState({})
  const [note, setNote] = useState('')

  const load = useCallback(() => {
    api('/api/provider/inbox').then(setData).catch(fail)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])
  useEffect(load, [load])

  if (!data) return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>
  const items = filter
    ? data.items.filter((i) => i.unified_status === filter) : data.items

  const transition = async (item, toStatus) => {
    try {
      await api(
        `/api/provider/inbox/${item.entity_type}/${item.entity_id}/transition`,
        { method: 'POST', body: JSON.stringify({ to_status: toStatus, note }) })
      setNote('')
      notify('تم تحديث حالة الطلب'); load()
    } catch (err) { fail(err) }
  }

  const showHistory = async (item) => {
    const key = `${item.entity_type}-${item.entity_id}`
    if (history[key]) {
      setHistory((h) => ({ ...h, [key]: null }))
      return
    }
    try {
      const result = await api(
        `/api/provider/inbox/${item.entity_type}/${item.entity_id}/history`)
      setHistory((h) => ({ ...h, [key]: result.history }))
    } catch (err) { fail(err) }
  }

  return (
    <div className="grid min-w-0 gap-4">
      <section className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
        <h2 className="font-black">{t('طلبات جهتك فقط')}</h2>
        <p className="mt-1 text-sm" style={muted}>
          {t('كل طلبات دورك في مكان واحد بحالات موحدة، وبيانات كل مهمة فقط. الإجراءات التفصيلية (نتائج/تقارير/توصيل) من صفحة الطلب الأصلية.')}
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" onClick={() => setFilter('')}
            className="rounded-full px-3 py-1.5 text-sm font-bold"
            style={!filter ? primaryBtn : ghostBtn}>
            {t('الكل')} ({data.items.length})
          </button>
          {Object.entries(STATUS_LABELS).map(([key, label]) => (
            <button key={key} type="button" onClick={() => setFilter(key)}
              className="rounded-full px-3 py-1.5 text-sm font-bold"
              style={filter === key ? primaryBtn : ghostBtn}>
              {t(label)} ({data.counts[key] || 0})
            </button>
          ))}
        </div>
        <input value={note} onChange={(e) => setNote(e.target.value)}
          placeholder={t('ملاحظة اختيارية تُرفق بتغيير الحالة التالي')}
          className="mt-3 w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
      </section>

      {items.length === 0 && (
        <section className="rounded-2xl p-6 text-center shadow-sm" style={card}>
          <p className="font-bold">{t('لا طلبات في هذا التصنيف')}</p>
        </section>
      )}
      {items.map((item) => {
        const key = `${item.entity_type}-${item.entity_id}`
        return (
          <section key={key} className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="font-black">
                  {t(item.entity_label)} #{item.entity_id} — {item.title}
                </p>
                <p className="mt-1 text-sm" style={muted}>
                  {item.patient_name ? `${item.patient_name} · ` : ''}
                  {item.subtitle ? `${item.subtitle} · ` : ''}
                  {item.scheduled_at
                    ? `${t('الموعد')}: ${formatDateTime(item.scheduled_at, lang)} · ` : ''}
                  {t('وصل')}: {formatDateTime(item.created_at, lang)}
                </p>
              </div>
              <span className="rounded-full px-3 py-1 text-xs font-bold"
                style={{ background: 'var(--info-surface)', color: 'var(--info)' }}>
                {t(STATUS_LABELS[item.unified_status] || item.unified_status)}
              </span>
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              {item.allowed_transitions.map((target) => (
                <button key={target} type="button" style={primaryBtn}
                  onClick={() => transition(item, target)}
                  className="rounded-xl px-3.5 py-2 text-sm font-bold">
                  {t(TRANSITION_LABELS[target] || target)}
                </button>
              ))}
              <Link to={item.detail_path} style={ghostBtn}
                className="rounded-xl px-3.5 py-2 text-sm font-bold">
                {t('فتح صفحة الطلب')}
              </Link>
              <button type="button" onClick={() => showHistory(item)} style={ghostBtn}
                className="flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-sm font-bold">
                <History className="h-4 w-4" /> {t('سجل الحالة')}
              </button>
            </div>
            {history[key] && (
              <ul className="mt-3 grid gap-1.5 text-sm">
                {history[key].length === 0 && (
                  <li style={muted}>{t('لا تغييرات مسجلة بعد')}</li>
                )}
                {history[key].map((row, index) => (
                  <li key={index} className="rounded-lg px-3 py-2"
                    style={{ background: 'var(--surface-2)' }}>
                    {t(STATUS_LABELS[row.unified_status] || row.unified_status)}
                    {' · '}{row.changed_by_name || t('النظام')}
                    {' · '}{formatDateTime(row.created_at, lang)}
                    {row.note ? ` · ${row.note}` : ''}
                  </li>
                ))}
              </ul>
            )}
          </section>
        )
      })}
    </div>
  )
}
