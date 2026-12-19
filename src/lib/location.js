// تحديد موقع دقيق وصادق + مسافات فعلية (خط مستقيم) بين المستخدم والمنشأة.
//
// سبب «المدينة الغلط» سابقًا: قراءة واحدة من getCurrentPosition غالبًا ما
// تكون أول تثبيت تقريبي (شبكة/Wi-Fi قبل قفل GPS)، وكانت الدقة تُتجاهل،
// ثم تُستنتج المدينة من أقرب منشأة مسجلة — وهي قد تكون في مدينة مجاورة.
// هنا: قراءات متكررة عبر watchPosition بدقة عالية وبلا كاش، نختار أدق
// قراءة، ونعرض دقتها بالمتر، ولا نستنتج مدينة المستخدم من منشأة أبدًا.
// لا يُستخدم IP لتحديد مدينة، ولا يُحفظ الموقع على الخادم من هنا.

export const EGYPT_BOUNDS = { minLat: 22.0, maxLat: 31.75, minLng: 24.6, maxLng: 37.0 }

export function isInEgypt(lat, lng) {
  return Number.isFinite(lat) && Number.isFinite(lng)
    && lat >= EGYPT_BOUNDS.minLat && lat <= EGYPT_BOUNDS.maxLat
    && lng >= EGYPT_BOUNDS.minLng && lng <= EGYPT_BOUNDS.maxLng
}

export function haversineKm(lat1, lng1, lat2, lng2) {
  const rad = d => (d * Math.PI) / 180
  const a = Math.sin(rad(lat2 - lat1) / 2) ** 2
    + Math.cos(rad(lat1)) * Math.cos(rad(lat2)) * Math.sin(rad(lng2 - lng1) / 2) ** 2
  return 6371 * 2 * Math.asin(Math.min(1, Math.sqrt(a)))
}

/** عرض المسافة: متر تحت الكيلومتر، وكم برقم عشري واحد فوقه. */
export function formatDistance(km, t) {
  if (km == null || !Number.isFinite(km)) return null
  if (km < 1) return t('{distance} متر', { distance: Math.max(10, Math.round(km * 1000 / 10) * 10) })
  return t('{distance} كم', { distance: km.toFixed(1) })
}

/** جودة الدقة: good ≤ 50م، medium ≤ 200م، weak فوق ذلك. */
export function accuracyQuality(accuracy) {
  if (accuracy == null || !Number.isFinite(accuracy)) return 'unknown'
  if (accuracy <= 50) return 'good'
  if (accuracy <= 200) return 'medium'
  return 'weak'
}

/**
 * قراءة موقع دقيقة: watchPosition بدقة عالية وmaximumAge=0 (لا كاش)،
 * نجمع القراءات حتى تصل الدقة لهدف (30م) أو تنتهي المهلة (12 ثانية)،
 * ونرجع أدق قراءة. onProgress يستقبل كل قراءة لتحسين العرض لحظيًا.
 * يرفض بـ {code} عند الرفض/عدم الدعم/انتهاء المهلة بلا أي قراءة.
 */
export function getAccuratePosition({ onProgress, maxWaitMs = 12000, targetAccuracy = 30 } = {}) {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) { reject({ code: 'unsupported' }); return }
    let best = null
    let settled = false
    const finish = () => {
      if (settled) return
      settled = true
      navigator.geolocation.clearWatch(watchId)
      clearTimeout(timer)
      if (best) resolve(best)
      else reject({ code: 'timeout' })
    }
    const timer = setTimeout(finish, maxWaitMs)
    const watchId = navigator.geolocation.watchPosition(
      pos => {
        const reading = {
          lat: pos.coords.latitude,
          lng: pos.coords.longitude,
          accuracy: pos.coords.accuracy,
          at: pos.timestamp || Date.now(),
        }
        if (!best || reading.accuracy < best.accuracy) best = reading
        if (onProgress) onProgress(best)
        if (best.accuracy <= targetAccuracy) finish()
      },
      err => {
        // خطأ مؤقت أثناء الانتظار لا يلغي قراءة جيدة وصلت فعلًا.
        if (best) { finish(); return }
        if (settled) return
        settled = true
        navigator.geolocation.clearWatch(watchId)
        clearTimeout(timer)
        reject({ code: err && err.code === 1 ? 'denied' : 'unavailable' })
      },
      { enableHighAccuracy: true, maximumAge: 0, timeout: maxWaitMs },
    )
  })
}

/**
 * ترتيب بالمسافة الفعلية: من لها إحداثيات دقيقة أولًا بالأقرب، ومن
 * بلا إحداثيات بعدها كما هي (distance_km = null) — لا مسافة مخترعة.
 */
export function sortByDistance(items, coords, getLatLng = item => [item.latitude, item.longitude]) {
  const withDistance = items.map(item => {
    const [lat, lng] = getLatLng(item) || []
    const distance = coords && isInEgypt(Number(lat), Number(lng))
      ? haversineKm(coords.lat, coords.lng, Number(lat), Number(lng))
      : null
    return { ...item, distance_km: distance }
  })
  if (!coords) return withDistance
  return withDistance.sort((a, b) => {
    if (a.distance_km == null && b.distance_km == null) return 0
    if (a.distance_km == null) return 1
    if (b.distance_km == null) return -1
    return a.distance_km - b.distance_km
  })
}

// الاختيار اليدوي (محافظة/مدينة) يُحفظ على الجهاز فقط باختيار المستخدم،
// وإحداثيات GPS لا تُحفظ ولا تُستعاد تلقائيًا حتى لا تظهر مدينة قديمة.
const MANUAL_KEY = 'sahty_manual_location'

export function loadManualLocation() {
  try {
    const raw = localStorage.getItem(MANUAL_KEY)
    const parsed = raw ? JSON.parse(raw) : null
    if (parsed && (parsed.governorate || parsed.city)) return parsed
  } catch { /* ignore */ }
  return null
}

export function saveManualLocation(choice) {
  try {
    if (choice && (choice.governorate || choice.city)) {
      localStorage.setItem(MANUAL_KEY, JSON.stringify({
        governorate: choice.governorate || '',
        city: choice.city || '',
      }))
    } else {
      localStorage.removeItem(MANUAL_KEY)
    }
  } catch { /* ignore */ }
}
