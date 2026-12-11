import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Building2, FlaskConical, Pill, Radio, Search, ShieldCheck, Stethoscope } from 'lucide-react'
import { facilityTypeLabelAr } from '../pages/HealthcareDirectoryPage'
import { useLanguage } from '../contexts/LanguageContext'

const TYPE_ICONS = {
  hospital: Building2,
  pharmacy: Pill,
  laboratory: FlaskConical,
  radiology_center: Radio,
  blood_bank: ShieldCheck,
  ambulance: Building2,
}

// بحث موحد في الرئيسية: خانة واحدة تبحث في الأطباء والمنشآت،
// والنتائج مصنفة — الأطباء لوحدهم وكل فئة منشآت في قسمها، بلا خلط.
export default function UnifiedSearch() {
  const { t } = useLanguage()
  const [query, setQuery] = useState('')
  const [doctors, setDoctors] = useState([])
  const [groups, setGroups] = useState([])
  const [open, setOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const timer = useRef(null)

  useEffect(() => {
    const q = query.trim()
    if (q.length < 2) {
      setDoctors([]); setGroups([]); setOpen(false)
      return
    }
    clearTimeout(timer.current)
    timer.current = setTimeout(async () => {
      setLoading(true)
      try {
        const [docRes, facRes] = await Promise.all([
          fetch(`/api/doctors?search=${encodeURIComponent(q)}&per_page=5`),
          fetch(`/api/facilities?search=${encodeURIComponent(q)}&per_page=30`),
        ])
        const docData = docRes.ok ? await docRes.json() : { doctors: [] }
        const facData = facRes.ok ? await facRes.json() : { facilities: [] }
        setDoctors(docData.doctors || [])
        const byType = {}
        ;(facData.facilities || []).forEach(f => {
          byType[f.facility_type] = byType[f.facility_type] || []
          if (byType[f.facility_type].length < 4) byType[f.facility_type].push(f)
        })
        setGroups(Object.entries(byType))
        setOpen(true)
      } catch {
        setDoctors([]); setGroups([])
      } finally {
        setLoading(false)
      }
    }, 350)
    return () => clearTimeout(timer.current)
  }, [query])

  const hasResults = doctors.length > 0 || groups.length > 0

  return (
    <div className="relative">
      <div className="relative rounded-2xl border border-slate-100 bg-white p-2 shadow-[0_10px_35px_rgba(26,39,74,.08)]">
        <Search className="absolute right-5 top-1/2 h-5 w-5 -translate-y-1/2 text-slate-400" />
        <input
          value={query}
          onChange={e => setQuery(e.target.value)}
          onFocus={() => hasResults && setOpen(true)}
          placeholder={t('ابحث عن طبيب أو تخصص أو مستشفى أو صيدلية أو معمل…')}
          aria-label={t('بحث موحد في الأطباء والمنشآت')}
          className="w-full rounded-xl bg-slate-50 py-3.5 pr-12 pl-3 text-sm outline-none transition focus:bg-blue-50"
        />
      </div>

      {open && query.trim().length >= 2 && (
        <div className="absolute inset-x-0 top-full z-40 mt-2 max-h-[70vh] overflow-y-auto rounded-2xl border border-slate-100 bg-white p-3 shadow-2xl">
          {loading && <p className="py-4 text-center text-sm text-slate-500">{t('جارٍ البحث…')}</p>}
          {!loading && !hasResults && (
            <div className="py-4 text-center text-sm text-slate-600">
              <p className="font-bold">{t('لا توجد نتائج عن «{query}»', { query: query.trim() })}</p>
              <p className="mt-1 text-xs text-slate-500">{t('جرّب اسم تخصص مثل: قلب، أطفال، عيون — أو تصفح:')}</p>
              <div className="mt-3 flex flex-wrap justify-center gap-2">
                <Link to="/doctors" className="rounded-full bg-blue-50 px-3 py-1.5 text-xs font-bold text-blue-700">{t('الأطباء')}</Link>
                <Link to="/directory" className="rounded-full bg-blue-50 px-3 py-1.5 text-xs font-bold text-blue-700">{t('الدليل الطبي')}</Link>
                <Link to="/blood-bank" className="rounded-full bg-blue-50 px-3 py-1.5 text-xs font-bold text-blue-700">{t('بنك الدم')}</Link>
              </div>
            </div>
          )}
          {!loading && doctors.length > 0 && (
            <div className="mb-2">
              <p className="flex items-center gap-1.5 px-2 py-1.5 text-xs font-black text-slate-500">
                <Stethoscope className="h-4 w-4 text-blue-600" /> {t('الأطباء')}
              </p>
              {doctors.map(d => (
                <Link key={d.id} to={`/doctors/${d.id}`} onClick={() => setOpen(false)}
                  className="block rounded-xl px-3 py-2.5 hover:bg-blue-50">
                  <span className="block text-sm font-bold text-slate-900">{t('د.')} {d.first_name} {d.last_name}</span>
                  <span className="block text-xs text-slate-500">{t(d.specialization)}</span>
                </Link>
              ))}
              <Link to={`/doctors?specialization=${encodeURIComponent(query.trim())}`}
                className="block px-3 py-1.5 text-xs font-bold text-blue-700 hover:underline">
                {t('كل الأطباء في «{query}» ←', { query: query.trim() })}
              </Link>
            </div>
          )}
          {!loading && groups.map(([type, items]) => {
            const Icon = TYPE_ICONS[type] || Building2
            return (
              <div key={type} className="mb-2 border-t border-slate-100 pt-2">
                <p className="flex items-center gap-1.5 px-2 py-1.5 text-xs font-black text-slate-500">
                  <Icon className="h-4 w-4 text-blue-600" /> {t(facilityTypeLabelAr(type))}
                </p>
                {items.map(f => (
                  <Link key={f.id} to="/directory" onClick={() => setOpen(false)}
                    className="block rounded-xl px-3 py-2.5 hover:bg-blue-50">
                    <span className="block text-sm font-bold text-slate-900">{f.name_ar}</span>
                    <span className="block text-xs text-slate-500">{f.city}، {f.governorate}</span>
                  </Link>
                ))}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
