// طلب شبكة بمهلة قصوى: طلب بدء التشغيل (جلسة/إعدادات) لا يجوز أن
// يعلّق الواجهة على شاشة تحميل للأبد عند ضعف الشبكة — بعد المهلة
// يُلغى الطلب ويكمل التطبيق بقيمه الافتراضية أو بلا جلسة مؤكدة.
export async function fetchWithTimeout(url, options = {}, timeoutMs = 8000) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)
  try {
    return await fetch(url, { ...options, signal: controller.signal })
  } finally {
    clearTimeout(timer)
  }
}
