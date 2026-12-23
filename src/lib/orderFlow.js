// OrderFlow: عميل API موحد لطلبات المعمل والأشعة والصيدلية والرعاية المنزلية.
export const ORDER_KINDS = {
  lab: { label: 'تحاليل معملية', newPath: '/orders/new/lab', directory: '/labs-directory' },
  radiology: { label: 'أشعة', newPath: '/orders/new/radiology', directory: '/radiology-centers' },
  pharmacy: { label: 'صيدلية', newPath: '/orders/new/pharmacy', directory: '/pharmacies' },
  home_care: { label: 'رعاية منزلية', newPath: '/orders/new/home_care', directory: '/nursing' },
}

export async function orderApi(token, path, options = {}) {
  const res = await fetch(`/api${path}`, {
    ...options,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(options.body && !(options.body instanceof FormData)
        ? { 'Content-Type': 'application/json' } : {}),
      ...(options.headers || {}),
    },
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const err = new Error(data.message || 'حدث خطأ غير متوقع')
    err.code = data.code
    err.status = res.status
    throw err
  }
  return data
}

export function formatDateTime(iso, lang = 'ar') {
  if (!iso) return '—'
  try {
    return new Intl.DateTimeFormat(lang === 'ar' ? 'ar-EG' : 'en-GB', {
      dateStyle: 'medium', timeStyle: 'short',
    }).format(new Date(iso))
  } catch {
    return iso
  }
}

export function money(value) {
  return value == null ? 'يحدد عند الطلب' : `${Number(value).toLocaleString('ar-EG')} جنيه`
}
