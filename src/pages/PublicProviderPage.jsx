import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { MapPin, Phone } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import { ReviewsList } from '../components/ProviderReviews'

/**
 * الصفحة العامة لمقدّم خدمة على المنصة (معمل/صيدلية/أشعة/طبيب/تمريض):
 * بروفايل وخدمات مفعّلة وتقييمات حقيقية برد المزود — بلا بيانات حساسة.
 */
export default function PublicProviderPage() {
  const { role, userId } = useParams()
  const { t } = useLanguage()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    fetch(`/api/provider/public/${role}/${userId}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error('not-found'))))
      .then((d) => { if (!cancelled) setData(d) })
      .catch(() => { if (!cancelled) setError(t('المقدّم غير متاح للعامة')) })
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [role, userId])

  const card = {
    background: 'var(--surface)', border: '1px solid var(--border)',
    color: 'var(--text)',
  }

  if (error) {
    return (
      <div className="mx-auto w-full max-w-3xl min-w-0 px-3 py-8 sm:px-6">
        <p role="alert" className="rounded-2xl p-5 text-sm font-bold" style={card}>
          {error}
        </p>
      </div>
    )
  }
  if (!data) {
    return (
      <div className="mx-auto w-full max-w-3xl min-w-0 px-3 py-8 sm:px-6">
        <p className="text-sm" style={{ color: 'var(--text-muted)' }}>{t('جاري التحميل…')}</p>
      </div>
    )
  }

  const { profile, services, reviews, rating_summary: summary } = data
  return (
    <div className="mx-auto w-full max-w-3xl min-w-0 space-y-4 px-3 py-5 sm:px-6">
      <section className="rounded-2xl p-5 shadow-sm" style={card}>
        <p className="text-xs font-bold" style={{ color: 'var(--brand)' }}>
          {t(profile.role_label)}
        </p>
        <h1 className="mt-1 text-2xl font-black">{profile.display_name}</h1>
        {profile.specialty && (
          <p className="mt-1 text-sm" style={{ color: 'var(--text-muted)' }}>
            {profile.specialty}
          </p>
        )}
        {profile.description && <p className="mt-2 text-sm">{profile.description}</p>}
        {(profile.address || profile.city) && (
          <p className="mt-2 flex items-center gap-1.5 text-sm"
            style={{ color: 'var(--text-muted)' }}>
            <MapPin className="h-4 w-4 shrink-0" />
            {[profile.address, profile.city].filter(Boolean).join(' — ')}
          </p>
        )}
        {profile.location_state === 'precise' && profile.map_url && (
          <a href={profile.map_url} target="_blank" rel="noreferrer"
            className="mt-1 flex items-center gap-1.5 text-sm font-bold"
            style={{ color: 'var(--brand)' }}>
            <MapPin className="h-4 w-4" />
            {t('الموقع الدقيق على الخريطة')}
          </a>
        )}
        {profile.location_state === 'address_only' && (
          <p className="mt-1 text-sm"
            style={{ color: 'var(--text-muted)' }}>
            {t('عنوان مكتوب — لا موقع خريطة محدد')}
          </p>
        )}
        {(profile.phones || []).map((phone) => (
          <a key={phone} href={`tel:${phone}`} dir="ltr"
            className="mt-1 flex items-center gap-1.5 text-sm font-bold"
            style={{ color: 'var(--brand)' }}>
            <Phone className="h-4 w-4" /> {phone}
          </a>
        ))}
      </section>

      {services?.length > 0 && (
        <section className="rounded-2xl p-5 shadow-sm" style={card}>
          <h2 className="mb-3 text-base font-bold">{t('الخدمات')}</h2>
          <div className="grid gap-2">
            {services.map((svc) => (
              <div key={svc.id} className="flex min-w-0 flex-wrap items-center gap-2 rounded-xl px-3 py-2.5"
                style={{ background: 'var(--surface-2)' }}>
                <span className="min-w-0 flex-1 text-sm font-bold">{svc.name}</span>
                <span className="text-sm" style={{ color: 'var(--text-muted)' }}>
                  {svc.price != null ? `${svc.price} ${t('جنيه')}` : t('السعر يحدد عند الطلب')}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="rounded-2xl p-5 shadow-sm" style={card}>
        <h2 className="mb-3 text-base font-bold">{t('آراء المرضى')}</h2>
        <ReviewsList reviews={reviews} summary={summary} />
      </section>

      <Link to="/directory" className="inline-block text-sm font-bold"
        style={{ color: 'var(--brand)' }}>
        {t('تصفح الدليل الطبي')}
      </Link>
    </div>
  )
}
