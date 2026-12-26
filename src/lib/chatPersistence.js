// حفظ المحادثة على الجهاز واستعادتها بعد التحديث — طلب أحمد:
// المحادثات لا تتمسح مع كل ريفرش. تُحفظ نصوص الرسائل فقط
// (بلا روابط صوت/صور مؤقتة)، بمفتاح منفصل لكل سطح ولكل حساب
// حتى لا ينتقل سياق مستخدم لآخر على نفس المتصفح.
const MAX_MESSAGES = 120

function accountScope() {
  try {
    const token = localStorage.getItem('token') || ''
    if (!token) return 'guest'
    const payload = JSON.parse(atob(token.split('.')[1]
      .replace(/-/g, '+').replace(/_/g, '/')))
    return `u${payload.sub || payload.user_id || payload.id || 'x'}`
  } catch {
    return 'guest'
  }
}

const keyFor = (surface) => `sahty-chat-${surface}-${accountScope()}`

function sanitize(messages) {
  return (Array.isArray(messages) ? messages : [])
    .filter((m) => m && typeof m.content === 'string' && m.content.trim())
    .slice(-MAX_MESSAGES)
    .map((m) => Object.fromEntries(Object.entries(m)
      .filter(([k]) => !['audioUrl', 'imageUrl', 'previewUrl'].includes(k))))
}

export function loadChatState(surface) {
  try {
    const raw = localStorage.getItem(keyFor(surface))
    if (!raw) return null
    const data = JSON.parse(raw)
    const messages = sanitize(data?.messages)
    if (!messages.length) return null
    return {
      messages,
      conversationId: data.conversationId || null,
      saveEnabled: data.saveEnabled !== false,
    }
  } catch {
    return null
  }
}

export function saveChatState(surface, { messages, conversationId, saveEnabled }) {
  try {
    const clean = sanitize(messages)
    if (!clean.length) return
    localStorage.setItem(keyFor(surface), JSON.stringify({
      messages: clean,
      conversationId: conversationId || null,
      saveEnabled: saveEnabled !== false,
      savedAt: new Date().toISOString(),
    }))
  } catch { /* التخزين المحلي اختياري */ }
}

export function clearChatState(surface) {
  try { localStorage.removeItem(keyFor(surface)) } catch { /* اختياري */ }
}
