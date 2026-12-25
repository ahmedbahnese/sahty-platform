import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigationType } from 'react-router-dom'
import LoadMore from '../components/LoadMore'
import { getListRestore, useLoadMoreList, LIST_PER_PAGE } from '../lib/listRestore'
import { useLanguage, translateText } from '../contexts/LanguageContext'
import LocationBar from '../components/LocationBar'
import { formatDistance } from '../lib/location'
import { Scan, Search, MapPin, Navigation, Phone, Clock, Loader2 } from 'lucide-react'

const SCAN_TYPES = ['أشعة X','رنين مغناطيسي','أشعة مقطعية CT','موجات صوتية','ماموجرام','PET Scan']

// Live data only: radiology centres come from the verified directory API
// (/api/facilities?type=Radiology Center). No sample data — a centre must
// never appear in the hospitals, pharmacies or labs lists, and vice versa.
function normalizeCenter(item) {
  return {
    ...item,
    name: item.name_ar || item.name_en || translateText('مركز أشعة غير مسمى'),
    address: item.full_address || [item.city, item.governorate].filter(Boolean).join('، '),
    phone: item.phone_numbers || '',
    hours: item.working_hours || translateText('مواعيد العمل غير متاحة'),
    isOpen: item.is_open,
    types: (item.services || item.specialty || '')
      .split(/[،,]/)
      .map(value => value.trim())
      .filter(Boolean),
  }
}

function CenterCard({ center, nearest }) {
  const { t } = useLanguage()
  const mapsUrl = center.google_maps_url || `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${center.name} ${center.address}`)}`
  const statusLabel = center.isOpen === null || center.isOpen === undefined
    ? t('مواعيد غير معروفة')
    : center.isOpen ? t('● مفتوح') : t('● مغلق')
  const statusClass = center.isOpen === null || center.isOpen === undefined
    ? 'bg-gray-100 text-gray-600'
    : center.isOpen ? 'bg-green-100 text-green-700' : 'bg-red-100 text-red-700'

  return (
    <div data-list-item-id={center.id} tabIndex={-1} className="bg-white rounded-2xl border border-gray-100 shadow-sm p-4 hover:shadow-md transition-shadow focus:outline-none focus:ring-2 focus:ring-purple-400">
      <div className="flex items-start justify-between gap-3 mb-3">
        <div className="flex items-start gap-3 flex-1">
          <div className="w-10 h-10 bg-purple-100 rounded-xl flex items-center justify-center shrink-0">
            <Scan className="w-5 h-5 text-purple-600" />
          </div>
          <div className="flex-1 min-w-0">
            <h3 className="font-bold text-gray-900 text-sm">{center.name}</h3>
            <p className="text-xs text-gray-500 mt-0.5 flex items-center gap-1">
              <MapPin className="w-3 h-3 shrink-0" />
              <span className="truncate">{center.address || t('العنوان غير متاح')}</span>
            </p>
          </div>
        </div>
        <span className={`text-xs px-2 py-1 rounded-lg font-medium shrink-0 ${statusClass}`}>
          {statusLabel}
        </span>
      </div>

      {center.types.length > 0 && (
        <div className="flex flex-wrap gap-1 mb-3">
          {center.types.map(typeName => (
            <span key={typeName} className="text-xs bg-purple-50 text-purple-700 rounded-lg px-2 py-0.5">{typeName}</span>
          ))}
        </div>
      )}

      <div className="flex flex-wrap gap-2 mb-3">
        <div className="flex items-center gap-1 text-xs text-gray-500 bg-gray-50 rounded-lg px-2 py-1">
          <Clock className="w-3 h-3" /> {t(center.hours)}
        </div>
        {center.distance_km !== null && center.distance_km !== undefined && (
          <div className="flex items-center gap-1 text-xs text-purple-600 bg-purple-50 rounded-lg px-2 py-1">
            <Navigation className="w-3 h-3" /> {formatDistance(center.distance_km, t)}
        {nearest && (center.distance_km === null || center.distance_km === undefined) && (
          <span className="text-xs bg-amber-50 text-amber-700 rounded-lg px-2 py-1">{t('المسافة غير محددة — العنوان فقط')}</span>
        )}
          </div>
        )}
      </div>

      <div className="flex gap-2">
        {center.phone ? (
          <a href={`tel:${center.phone}`}
            className="flex-1 flex items-center justify-center gap-1.5 bg-purple-600 hover:bg-purple-700 text-white rounded-xl py-2 text-xs font-medium transition-colors">
            <Phone className="w-3.5 h-3.5" /> {center.phone}
          </a>
        ) : (
          <span className="flex-1 flex items-center justify-center rounded-xl bg-gray-100 py-2 text-xs text-gray-500">{t('الهاتف غير متاح')}</span>
        )}
        <a href={mapsUrl} target="_blank" rel="noopener noreferrer"
          className="flex items-center justify-center gap-1.5 border border-gray-200 hover:bg-gray-50 text-gray-600 rounded-xl px-3 py-2 text-xs transition-colors">
          <Navigation className="w-3.5 h-3.5" /> {t('الاتجاهات')}
        </a>
      </div>
    </div>
  )
}

export default function RadiologyCentersPage() {
  const { t } = useLanguage()
  const navigationType = useNavigationType()
  const restore = useMemo(() => getListRestore('radiology-centers', navigationType), [navigationType])
  const restored = restore?.filters || {}
  const [metadata, setMetadata]         = useState({ governorates: [] })
  const [search, setSearch]             = useState(restored.search || '')
  const [govFilter, setGovFilter]       = useState(restored.govFilter || '')
  const [typeFilter, setTypeFilter]     = useState(restored.typeFilter || '')
  const [openOnly, setOpenOnly]         = useState(Boolean(restored.openOnly))
  const [coords, setCoords]             = useState(restored.coords || null)

  useEffect(() => {
    fetch('/api/facilities/metadata')
      .then(response => response.ok ? response.json() : Promise.reject(new Error('metadata')))
      .then(data => setMetadata(data || { governorates: [] }))
      .catch(() => setMetadata({ governorates: [] }))
  }, [])

  const fetchPage = useCallback(async page => {
    const params = new URLSearchParams({ type: 'Radiology Center', page, per_page: LIST_PER_PAGE })
    if (search.trim()) params.set('search', search.trim())
    if (govFilter) params.set('governorate', govFilter)
    // نوع الأشعة في عمود specialty نفسه (services = specialty في الـ API)
    // فالفلترة على الخادم حتى يصح إجمالي «بيظهر X من Y».
    if (typeFilter) params.set('specialty', typeFilter)
    if (openOnly) params.set('open_now', '1')
    if (coords) {
      params.set('lat', coords.lat)
      params.set('lng', coords.lng)
      params.set('nearest', '1')
    }
    const response = await fetch(`/api/facilities?${params}`)
    if (!response.ok) throw new Error('radiology')
    const data = await response.json()
    return { items: (data.facilities || []).map(normalizeCenter), total: data.total || 0 }
  }, [search, govFilter, typeFilter, openOnly, coords])

  const {
    items: centers, total, loadingInitial: loading, loadingMore,
    initialError, moreError, hasMore, announcement,
    loadMore, retryInitial, nextHref, listRef, handleItemClickCapture,
    restoreMinHeight,
  } = useLoadMoreList({
    listKey: 'radiology-centers',
    filterKey: JSON.stringify([search, govFilter, typeFilter, openOnly, coords]),
    filters: { search, govFilter, typeFilter, openOnly, coords, sort: coords ? 'nearest' : 'name' },
    fetchPage,
    restore,
  })
  const error = initialError ? 'تعذر تحميل دليل مراكز الأشعة حاليًا. حاول مرة أخرى لاحقًا.' : ''
  const filtered = typeFilter
    ? centers.filter(c => c.types.includes(typeFilter))
    : centers

  const onPreciseCoords = reading => {
    setCoords({ lat: reading.lat, lng: reading.lng, accuracy: reading.accuracy })
    setGovFilter('')
  }

  return (
    <div className="min-h-screen bg-gray-50">
      <div className="bg-gradient-to-l from-purple-700 to-purple-500 text-white py-10 px-4">
        <div className="max-w-4xl mx-auto">
          <div className="flex items-center gap-3 mb-2">
            <div className="w-12 h-12 bg-white/20 rounded-2xl flex items-center justify-center">
              <Scan className="w-6 h-6" />
            </div>
            <div>
              <h1 className="text-2xl font-bold">{t('دليل مراكز الأشعة')}</h1>
              <p className="text-purple-100 text-sm">{t('ابحث عن مركز أشعة موثوق بالقرب منك')}</p>
            </div>
          </div>
          <div className="mt-5 flex gap-2">
            <div className="flex-1 relative">
              <Search className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
              <input
                value={search}
                onChange={e => setSearch(e.target.value)}
                placeholder={t('ابحث باسم المركز أو العنوان...')}
                className="w-full pr-10 pl-4 py-3 rounded-xl text-gray-800 text-sm focus:outline-none"
              />
            </div>
            <div className="rounded-2xl bg-white p-3 text-gray-800"><LocationBar onCoords={onPreciseCoords} showManual onManual={({ governorate }) => { setGovFilter(governorate); if (governorate) setCoords(null) }} /></div>
          </div>
        </div>
      </div>

      <div className="max-w-4xl mx-auto px-4 py-6">
        <div className="bg-white rounded-2xl border border-gray-100 shadow-sm p-4 mb-6">
          <div className="flex items-center justify-between flex-wrap gap-3">
            <div className="flex items-center gap-3 flex-wrap">
              <select value={govFilter} onChange={e => setGovFilter(e.target.value)}
                className="border border-gray-200 rounded-xl px-3 py-2 text-sm focus:outline-none">
                <option value="">{t('كل المحافظات')}</option>
                {metadata.governorates.map(g => <option key={g} value={g}>{g}</option>)}
              </select>
              <select value={typeFilter} onChange={e => setTypeFilter(e.target.value)}
                className="border border-gray-200 rounded-xl px-3 py-2 text-sm focus:outline-none">
                <option value="">{t('كل أنواع الأشعة')}</option>
                {SCAN_TYPES.map(scanType => <option key={scanType} value={scanType}>{t(scanType)}</option>)}
              </select>
              <label className="flex items-center gap-2 text-sm text-gray-600 cursor-pointer">
                <input type="checkbox" className="accent-purple-600" checked={openOnly} onChange={e => setOpenOnly(e.target.checked)} />
                {t('مفتوح الآن')}
              </label>
            </div>
            <span className="text-sm text-gray-500">{loading ? t('جار التحميل...') : t('{count} مركز', { count: total })}</span>
          </div>
        </div>

        {error && <div className="mb-5 rounded-xl border border-red-100 bg-red-50 px-4 py-3 text-sm text-red-700">{t(error)} <button type="button" onClick={() => retryInitial()} className="font-bold underline">{t('إعادة المحاولة')}</button></div>}
        {loading ? (
          <div className="flex justify-center py-16" style={restoreMinHeight ? { minHeight: restoreMinHeight } : undefined}><Loader2 className="w-8 h-8 animate-spin text-purple-600" /></div>
        ) : filtered.length === 0 ? (
          <div className="text-center py-16 text-gray-400">
            <Scan className="w-12 h-12 mx-auto mb-3 opacity-30" />
            <p>{t('لا توجد مراكز مطابقة للبحث')}</p>
          </div>
        ) : (
          <div ref={listRef} onClickCapture={handleItemClickCapture} className="grid md:grid-cols-2 gap-4">
            {filtered.map(c => <CenterCard key={c.id} center={c} nearest={!!coords} />)}
          </div>
        )}
        {!loading && !error && filtered.length > 0 && (
          <LoadMore shown={filtered.length} total={total} hasMore={hasMore}
            loadingMore={loadingMore} moreError={moreError} href={nextHref}
            onLoadMore={loadMore} announcement={announcement} />
        )}
      </div>
    </div>
  )
}
