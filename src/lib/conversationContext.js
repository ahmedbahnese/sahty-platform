// Shared live-conversation context for every Saheaty AI surface.
//
// The whole current session is sent (bounded here for payload size); the
// server keeps recent turns verbatim and progressively summarizes older
// turns, so short follow-ups can refer to symptoms, attachments, voice
// transcripts, context answers and record actions without re-explaining.
//
// Privacy: this only serializes messages already visible in the current
// browser session. It does not persist anything. Mental-health messages use
// the same in-session context but are never saved by the backend.

const MAX_HISTORY_MESSAGES = 80
const MAX_MESSAGE_CHARS = 8000

function messageRole(message) {
  if (message?.role === 'user' || message?.type === 'user') return 'user'
  if (message?.role === 'assistant' || message?.role === 'bot' || message?.type === 'bot') {
    return 'assistant'
  }
  return null
}

function messageContent(message) {
  const parts = []
  const main = typeof message?.content === 'string' ? message.content.trim() : ''
  const transcript = typeof message?.transcribedText === 'string'
    ? message.transcribedText.trim()
    : ''
  const contextNote = typeof message?.contextContent === 'string'
    ? message.contextContent.trim()
    : ''

  if (main) parts.push(main)
  // Voice bubbles display the transcript as content once sent; avoid sending
  // it twice, but include it if the visible content is only a label.
  if (transcript && !main.includes(transcript)) parts.push(transcript)
  if (contextNote && !main.includes(contextNote)) parts.push(contextNote)
  return parts.join('\n').slice(0, MAX_MESSAGE_CHARS).trim()
}

export function buildConversationHistory(messages = [], { excludeId = null } = {}) {
  if (!Array.isArray(messages)) return []
  return messages
    .filter(message => message && !message.contextExclude && message.id !== excludeId && message.queueStatus !== 'queued')
    .filter(message => message.voiceStatus !== 'sending' && message.voiceStatus !== 'failed')
    .filter(message => message.docStatus !== 'sending' && message.docStatus !== 'failed')
    .map(message => {
      const role = messageRole(message)
      const content = messageContent(message)
      if (!role || !content) return null
      const entry = { role, content }
      if (message.contextKind) entry.kind = message.contextKind
      if (message.contextLabel) entry.label = String(message.contextLabel).slice(0, 120)
      return entry
    })
    .filter(Boolean)
    .slice(-MAX_HISTORY_MESSAGES)
}

export function recordExecutionContext(data) {
  const executed = data?.record_executed
  if (!executed || typeof executed !== 'object') return ''
  const parts = []
  if (Array.isArray(executed.saved) && executed.saved.length) {
    parts.push(`نُفّذ وحُفظ في الملف: ${executed.saved.join('، ')}`)
  }
  if (Array.isArray(executed.skipped) && executed.skipped.length) {
    parts.push(`كان مسجلاً من قبل ولم يتكرر: ${executed.skipped.join('، ')}`)
  }
  if (Array.isArray(executed.failed) && executed.failed.length) {
    parts.push(`لم ينجح تنفيذه: ${executed.failed.join('، ')}`)
  }
  return parts.join('\n')
}

export function currentAuthToken() {
  try {
    return localStorage.getItem('token') || ''
  } catch {
    return ''
  }
}
