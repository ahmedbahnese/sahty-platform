import { useState, useRef, useEffect, useCallback } from 'react'
import { Bot, Send, X, Minus, Maximize2, Mic, Paperclip, FileText, Image as ImageIcon, FlaskConical, RotateCcw, Trash2, Square } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useLanguage } from '../contexts/LanguageContext'
import VoiceRecorder from './VoiceRecorder'
import VoiceConversation from './VoiceConversation'
import SpeakReplyButton, { speakAssistantReply } from './SpeakReplyButton'
import { voiceProvider } from '../lib/voiceProvider'
import RecordBadge from './RecordBadge'
import AssistantBooking from './AssistantBooking'
import VoicePlayer from './VoicePlayer'
import { compressImage, formatFileSize } from '../lib/compressImage'
import { useSerialQueue } from '../lib/chatQueue'
import { buildConversationHistory, currentAuthToken, recordExecutionContext } from '../lib/conversationContext'
import { loadChatState, saveChatState, clearChatState } from '../lib/chatPersistence'

const DOC_TYPES = [
  { value: 'lab', label: 'تحليل مخبري', icon: FlaskConical },
  { value: 'radiology', label: 'أشعة', icon: ImageIcon },
  { value: 'prescription', label: 'وصفة طبية', icon: FileText },
  { value: 'general', label: 'تقرير طبي', icon: FileText },
]

// التوكن يتبعت بس لو موجود — ممنوع Bearer null للضيف
const authHeaders = () => {
  const token = localStorage.getItem('token')
  return token ? { Authorization: `Bearer ${token}` } : {}
}

const nowTime = () => new Date().toLocaleTimeString(
  document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn',
  { hour: '2-digit', minute: '2-digit' }
)

// رد الخادم قد لا يكون JSON أصلاً (مثلاً 413 من Vercel) — لا نفترض JSON
async function readJsonSafe(res) {
  try { return await res.json() } catch { return {} }
}

function serverErrorText(t, res, data, fallback) {
  if (res.status === 413) {
    return t('حجم الملف كبير جداً على الرفع — جرّب صورة أصغر أو ملف PDF أصغر من 4 ميجابايت.')
  }
  return data?.error || data?.message || t(fallback)
}

function audioFileName(mimeType = '') {
  if (mimeType.includes('mp4') || mimeType.includes('m4a') || mimeType.includes('aac')) return 'voice.mp4'
  if (mimeType.includes('mpeg') || mimeType.includes('mp3')) return 'voice.mp3'
  if (mimeType.includes('ogg')) return 'voice.ogg'
  if (mimeType.includes('wav')) return 'voice.wav'
  return 'voice.webm'
}

function formatDuration(totalSec) {
  const sec = Math.max(0, Math.round(totalSec || 0))
  return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`
}

export default function FloatingAIChat() {
  const { t } = useLanguage()
  const [isOpen, setIsOpen] = useState(false)
  const [isMinimized, setIsMinimized] = useState(false)
  const [restored] = useState(() => loadChatState('floating'))
  const [conversationId, setConversationId] = useState(restored?.conversationId || null)
  const [messages, setMessages] = useState(() => restored?.messages || [
    {
      id: 1,
      type: 'bot',
      content: t('مرحباً! أنا مساعدك الطبي الذكي 🩺\nكيف يمكنني مساعدتك اليوم؟\n\nيمكنني أيضاً تحليل التقارير الطبية والتحاليل.'),
      contextExclude: true,
      time: new Date().toLocaleTimeString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn', { hour: '2-digit', minute: '2-digit' })
    }
  ])
  const [input, setInput] = useState('')
  const queue = useSerialQueue()
  const loading = queue.running
  const [showRecorder, setShowRecorder] = useState(false)
  const [position, setPosition] = useState({ x: null, y: null })
  const [dragging, setDragging] = useState(false)

  // File upload state — معاينة قبل الإرسال بدل الرفع الفوري
  const [showDocMenu, setShowDocMenu] = useState(false)
  const [pendingFile, setPendingFile] = useState(null) // {file, previewUrl, isPdf, docType, name, originalSize, finalSize}
  const [preparingFile, setPreparingFile] = useState(false)
  const [fileError, setFileError] = useState(null)
  const fileInputRef = useRef(null)
  const pendingDocType = useRef('general')

  const dragOffset = useRef({ x: 0, y: 0 })
  const dragDist = useRef(0)        // track total movement to distinguish click vs drag
  const chatRef = useRef(null)
  const closedRef = useRef(null)    // ref for the closed-button container
  const messagesEndRef = useRef(null)
  const inputRef = useRef(null)
  const messagesRef = useRef(messages)
  const messagesBoxRef = useRef(null)
  const nearBottomRef = useRef(true)
  const authTokenRef = useRef(currentAuthToken())
  const idSeqRef = useRef(0)
  const nextId = () => Date.now() * 1000 + (++idSeqRef.current % 1000)
  const replaceMessages = (next) => { messagesRef.current = next; setMessages(next) }
  const appendMessage = (msg) => replaceMessages([...messagesRef.current, msg])
  const updateMessage = (id, patch) => replaceMessages(messagesRef.current.map(m => m.id === id ? { ...m, ...patch } : m))

  // المحادثة محفوظة على الجهاز وتُستعاد بعد التحديث (طلب أحمد).
  useEffect(() => {
    saveChatState('floating', { messages, conversationId, saveEnabled: true })
  }, [messages, conversationId])

  useEffect(() => {
    // تمرير داخل صندوق الرسائل فقط، ولو المستخدم قريب من الآخر —
    // ما يسرقش التركيز من خانة الكتابة ولا يزعجه وهو بيكتب/بيقرأ فوق.
    const box = messagesBoxRef.current
    if (box && nearBottomRef.current) box.scrollTo({ top: box.scrollHeight, behavior: 'smooth' })
  }, [messages, loading])

  const welcomeMessage = () => ({
    id: Date.now(),
    type: 'bot',
    content: t('مرحباً! أنا مساعدك الطبي الذكي 🩺\nكيف يمكنني مساعدتك اليوم؟\n\nيمكنني أيضاً تحليل التقارير الطبية والتحاليل.'),
    contextExclude: true,
    time: nowTime(),
  })

  const startNewConversation = () => {
    messages.forEach(m => {
      if (m.audioUrl) URL.revokeObjectURL(m.audioUrl)
      if (m.imageUrl) URL.revokeObjectURL(m.imageUrl)
    })
    if (pendingFile?.previewUrl) URL.revokeObjectURL(pendingFile.previewUrl)
    setPendingFile(null)
    clearChatState('floating')
    setConversationId(null)
    replaceMessages([welcomeMessage()])
    setInput('')
    setShowRecorder(false)
    setShowDocMenu(false)
    setFileError(null)
  }

  // لا ينتقل سياق جلسة لمستخدم آخر على نفس المتصفح: تبديل/خروج الحساب
  // يصفّر المحادثة قبل أي إرسال جديد.
  const historyForRequest = (excludeId = null) => {
    const token = currentAuthToken()
    if (token !== authTokenRef.current) {
      authTokenRef.current = token
      replaceMessages([welcomeMessage()])
      return []
    }
    return buildConversationHistory(messagesRef.current, { excludeId })
  }
  const historySnapshot = historyForRequest

  useEffect(() => {
    try {
      const saved = JSON.parse(localStorage.getItem('sehaty_ai_position') || 'null')
      if (saved && Number.isFinite(saved.x) && Number.isFinite(saved.y)) setPosition(saved)
    } catch { /* ignore invalid local position */ }
  }, [])

  useEffect(() => {
    if (position.x !== null && position.y !== null) localStorage.setItem('sehaty_ai_position', JSON.stringify(position))
  }, [position])

  useEffect(() => {
    const clampSavedPosition = () => {
      setPosition(current => {
        if (current.x === null || current.y === null) return current
        const width = isOpen ? Math.min(370, window.innerWidth - 16) : Math.min(160, window.innerWidth - 16)
        const height = isOpen ? Math.min(isMinimized ? 82 : 540, window.innerHeight - 16) : 52
        return {
          x: Math.max(0, Math.min(current.x, window.innerWidth - width - 8)),
          y: Math.max(0, Math.min(current.y, window.innerHeight - height - 8)),
        }
      })
    }
    clampSavedPosition()
    window.addEventListener('resize', clampSavedPosition)
    return () => window.removeEventListener('resize', clampSavedPosition)
  }, [isOpen, isMinimized])

  useEffect(() => {
    if (isOpen && !isMinimized) {
      setTimeout(() => inputRef.current?.focus(), 100)
    }
  }, [isOpen, isMinimized])

  // Drag functionality — open chat header
  const handleMouseDown = useCallback((e) => {
    if (e.target.closest('button') || e.target.closest('input') || e.target.closest('textarea')) return
    dragDist.current = 0
    setDragging(true)
    const rect = chatRef.current.getBoundingClientRect()
    dragOffset.current = { x: e.clientX - rect.left, y: e.clientY - rect.top }
    e.preventDefault()
  }, [])

  // Drag functionality — closed button container
  const handleClosedMouseDown = useCallback((e) => {
    dragDist.current = 0
    setDragging(true)
    const rect = (closedRef.current || e.currentTarget).getBoundingClientRect()
    dragOffset.current = { x: e.clientX - rect.left, y: e.clientY - rect.top }
    // Don't preventDefault so click still fires if no drag
  }, [])

  useEffect(() => {
    const handleMouseMove = (e) => {
      if (!dragging) return
      dragDist.current += Math.abs(e.movementX || 0) + Math.abs(e.movementY || 0)
      const newX = e.clientX - dragOffset.current.x
      const newY = e.clientY - dragOffset.current.y
      const containerWidth = chatRef.current?.offsetWidth || closedRef.current?.offsetWidth || 160
      const containerHeight = chatRef.current?.offsetHeight || closedRef.current?.offsetHeight || 52
      const maxX = window.innerWidth - containerWidth
      const maxY = window.innerHeight - containerHeight
      setPosition({ x: Math.max(0, Math.min(newX, maxX)), y: Math.max(0, Math.min(newY, maxY)) })
    }
    const handleMouseUp = () => setDragging(false)
    if (dragging) {
      document.addEventListener('mousemove', handleMouseMove)
      document.addEventListener('mouseup', handleMouseUp)
    }
    return () => {
      document.removeEventListener('mousemove', handleMouseMove)
      document.removeEventListener('mouseup', handleMouseUp)
    }
  }, [dragging])

  const handleTouchStart = useCallback((e) => {
    if (e.target.closest('button') || e.target.closest('input') || e.target.closest('textarea')) return
    const touch = e.touches[0]
    dragDist.current = 0
    setDragging(true)
    const el = chatRef.current || closedRef.current
    if (!el) return
    const rect = el.getBoundingClientRect()
    dragOffset.current = { x: touch.clientX - rect.left, y: touch.clientY - rect.top }
  }, [])

  const handleClosedTouchStart = useCallback((e) => {
    const touch = e.touches[0]
    const el = closedRef.current || e.currentTarget
    if (!el) return
    const rect = el.getBoundingClientRect()
    dragDist.current = 0
    dragOffset.current = { x: touch.clientX - rect.left, y: touch.clientY - rect.top }
    setDragging(true)
  }, [])

  useEffect(() => {
    const handleTouchMove = (e) => {
      if (!dragging) return
      const touch = e.touches[0]
      const dragElement = chatRef.current || closedRef.current
      const rect = dragElement?.getBoundingClientRect()
      dragDist.current += Math.abs(touch.clientX - ((rect?.left || 0) + dragOffset.current.x)) + Math.abs(touch.clientY - ((rect?.top || 0) + dragOffset.current.y))
      const width = dragElement?.offsetWidth || 160
      const height = dragElement?.offsetHeight || 52
      const maxX = Math.max(0, window.innerWidth - width)
      const maxY = Math.max(0, window.innerHeight - height)
      e.preventDefault()
      setPosition({
        x: Math.max(0, Math.min(touch.clientX - dragOffset.current.x, maxX)),
        y: Math.max(0, Math.min(touch.clientY - dragOffset.current.y, maxY))
      })
    }
    const handleTouchEnd = () => setDragging(false)
    if (dragging) {
      document.addEventListener('touchmove', handleTouchMove, { passive: false })
      document.addEventListener('touchend', handleTouchEnd)
    }
    return () => {
      document.removeEventListener('touchmove', handleTouchMove)
      document.removeEventListener('touchend', handleTouchEnd)
    }
  }, [dragging])

  const executeText = async (msgId, userInput, signal, opts = {}) => {
    updateMessage(msgId, { queueStatus: 'sending' })
    try {
      const response = await fetch('/api/ai/voice-assistant', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders() },
        body: JSON.stringify({ message: userInput, history: historySnapshot(msgId),
          ...(localStorage.getItem('token')
            ? { save_conversation: true, save_consent: true, conversation_id: conversationId }
            : {}),
          ...(opts.inputSource ? { input_source: opts.inputSource } : {}) }), signal
      })
      const data = await readJsonSafe(response)
      if (data.conversation_id) setConversationId(data.conversation_id)
      updateMessage(msgId, { queueStatus: 'sent' })
      appendMessage({
        id: nextId(), type: 'bot',
        content: data.response || data.error || data.message || t('عذراً، لم أتمكن من معالجة طلبك.'),
        contextContent: recordExecutionContext(data),
        contextKind: data.record_executed ? 'record_action' : undefined,
        contextExclude: !data.response,
        recordState: data.record_state,
        recordSections: Array.isArray(data.record_sections) ? data.record_sections : [],
        urgency: data.urgency_level ?? data.urgency,
        actions: Array.isArray(data.actions) ? data.actions : [],
        booking: data.booking || null,
        time: nowTime()
      })
      if (data.response && !opts.inputSource) speakAssistantReply(data.response, { textReply: true })
      return data.response || ''
    } catch (err) {
      updateMessage(msgId, { queueStatus: 'sent' })
      appendMessage({
        id: nextId(), type: 'bot',
        content: err?.name === 'AbortError' ? t('تم إيقاف الرد.') : t('عذراً، حدث خطأ في الاتصال. يرجى المحاولة مرة أخرى.'),
        contextExclude: true,
        time: nowTime()
      })
    }
  }

  const sendMessage = () => {
    const userInput = input.trim()
    if (!userInput) return
    const msgId = nextId()
    appendMessage({
      id: msgId, type: 'user', content: userInput,
      queueStatus: queue.running ? 'queued' : 'sending',
      time: nowTime()
    })
    setInput('')
    if (inputRef.current) inputRef.current.style.height = 'auto'
    queue.enqueue(msgId, signal => executeText(msgId, userInput, signal))
  }

  const sendVoiceText = (text) => new Promise((resolve) => {
    const msgId = nextId()
    appendMessage({
      id: msgId, type: 'user', content: text,
      queueStatus: queue.running ? 'queued' : 'sending', time: nowTime(),
    })
    queue.enqueue(msgId, async (signal) => {
      resolve(await executeText(msgId, text, signal, { inputSource: 'voice' }))
    })
  })

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage() }
  }

  // ── رسالة صوتية: تسجيل فعلي يتبعت للخادم (تفريغ + رد + أزرار) ──
  const executeVoice = async (msgId, blob, mimeType, signal) => {
    updateMessage(msgId, { queueStatus: 'sending', voiceStatus: 'sending', voiceError: null })
    try {
      const history = historySnapshot(msgId)
      const fd = new FormData()
      fd.append('audio', blob, audioFileName(mimeType))
      fd.append('history', JSON.stringify(history))
      const res = await fetch('/api/ai/analyze-voice', {
        method: 'POST',
        headers: authHeaders(),
        body: fd, signal
      })
      const data = await readJsonSafe(res)
      const reply = data.response || data.analysis || data.message
      if (!res.ok || data.success === false || !reply) {
        throw new Error(serverErrorText(t, res, data, 'عذراً، لم أتمكن من معالجة الرسالة الصوتية. حاول مرة أخرى.'))
      }
      const transcribed = (data.transcribed_text || '').trim()
      updateMessage(msgId, { content: transcribed, transcribedText: transcribed, contextKind: 'voice', voiceStatus: 'sent', voiceError: null, queueStatus: 'sent' })
      appendMessage({
        id: nextId(), type: 'bot',
        content: reply,
        contextContent: recordExecutionContext(data),
        contextKind: data.record_executed ? 'record_action' : undefined,
        recordState: data.record_state,
        recordSections: Array.isArray(data.record_sections) ? data.record_sections : [],
        urgency: data.urgency ?? data.urgency_level,
        actions: Array.isArray(data.actions) ? data.actions : [],
        booking: data.booking || null,
        time: nowTime()
      })
      // رسالة صوتية من المستخدم: الرد صوت ونص معاً.
      speakAssistantReply(reply)
      return data.response || ''
    } catch (err) {
      updateMessage(msgId, { voiceStatus: 'failed', queueStatus: 'sent', voiceError: err?.name === 'AbortError' ? t('تم إيقاف الرد.') : (err?.message || t('عذراً، حدث خطأ في الاتصال أثناء إرسال الصوت.')) })
    }
  }

  const uploadVoice = (msgId, blob, mimeType) => {
    updateMessage(msgId, { queueStatus: queue.running ? 'queued' : 'sending', voiceStatus: queue.running ? 'queued' : 'sending', voiceError: null })
    queue.enqueue(msgId, signal => executeVoice(msgId, blob, mimeType, signal))
  }

  const handleSendVoice = (blob, mimeType, durationSec) => {
    voiceProvider.prime()
    setShowRecorder(false)
    const msgId = nextId()
    appendMessage({
      id: msgId, type: 'user', content: '',
      audioUrl: URL.createObjectURL(blob),
      audioDuration: durationSec,
      voiceBlob: blob,
      voiceMime: mimeType,
      transcribedText: null,
      voiceStatus: queue.running ? 'queued' : 'sending',
      queueStatus: queue.running ? 'queued' : 'sending',
      time: nowTime()
    })
    queue.enqueue(msgId, signal => executeVoice(msgId, blob, mimeType, signal))
  }

  // Document upload & analysis — ضغط ثم معاينة ثم إرسال صريح
  const openDocUpload = (docType) => {
    pendingDocType.current = docType
    setShowDocMenu(false)
    fileInputRef.current?.click()
  }

  const handleFileChange = async (e) => {
    const file = e.target.files[0]
    e.target.value = ''
    if (!file) return
    setFileError(null)
    setPreparingFile(true)
    try {
      const prepared = await compressImage(file)
      setPendingFile(prev => {
        if (prev?.previewUrl) URL.revokeObjectURL(prev.previewUrl)
        return { ...prepared, docType: pendingDocType.current, name: file.name }
      })
    } catch (err) {
      setFileError(err?.message || t('تعذر تجهيز الملف للرفع. جرّب ملفاً آخر.'))
    } finally { setPreparingFile(false) }
  }

  const cancelPendingFile = () => {
    if (pendingFile?.previewUrl) URL.revokeObjectURL(pendingFile.previewUrl)
    setPendingFile(null)
  }

  const executeDocument = async (msgId, file, docType, docTypeLabel, signal) => {
    updateMessage(msgId, { queueStatus: 'sending', docStatus: 'sending', docError: null })
    try {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('doc_type', docType)
      fd.append('history', JSON.stringify(historyForRequest(msgId)))
      const res = await fetch('/api/ai/analyze-document', {
        method: 'POST',
        headers: authHeaders(),
        body: fd, signal
      })
      const data = await readJsonSafe(res)
      const analysis = data.analysis || data.response || data.message
      if (!res.ok || data.success === false || !analysis) {
        throw new Error(serverErrorText(t, res, data, 'عذراً، لم أتمكن من تحليل الملف. حاول مرة أخرى.'))
      }
      updateMessage(msgId, { docStatus: 'sent', docError: null, queueStatus: 'sent' })
      appendMessage({
        id: nextId(), type: 'bot',
        content: `${t('📋 **تحليل {label}**', { label: t(docTypeLabel) })}\n\n${analysis}`,
        contextKind: 'attachment_analysis',
        contextLabel: docTypeLabel,
        urgency: data.urgency_level ?? data.urgency,
        actions: Array.isArray(data.actions) ? data.actions : [],
        booking: data.booking || null,
        time: nowTime()
      })
      return data.response || ''
    } catch (err) {
      updateMessage(msgId, { docStatus: 'failed', queueStatus: 'sent', docError: err?.name === 'AbortError' ? t('تم إيقاف الرد.') : (err?.message || t('عذراً، حدث خطأ في الاتصال أثناء رفع الملف.')) })
    }
  }

  const uploadDocument = (msgId, file, docType, docTypeLabel) => {
    updateMessage(msgId, { queueStatus: queue.running ? 'queued' : 'sending', docStatus: queue.running ? 'queued' : 'sending', docError: null })
    queue.enqueue(msgId, signal => executeDocument(msgId, file, docType, docTypeLabel, signal))
  }

  const sendPendingFile = () => {
    if (!pendingFile) return
    const { file, previewUrl, isPdf, docType, name } = pendingFile
    const docTypeLabel = DOC_TYPES.find(d => d.value === docType)?.label || 'مستند'
    const msgId = nextId()
    // ملكية رابط المعاينة تنتقل للرسالة — لا نلغيه هنا
    setPendingFile(null)
    appendMessage({
      id: msgId, type: 'user',
      content: t('📎 رفع {label}: {fileName}', { label: t(docTypeLabel), fileName: name }),
      contextKind: 'attachment',
      contextLabel: docTypeLabel,
      imageUrl: isPdf ? null : previewUrl,
      docFile: file,
      docType,
      docTypeLabel,
      docStatus: queue.running ? 'queued' : 'sending',
      queueStatus: queue.running ? 'queued' : 'sending',
      time: nowTime()
    })
    queue.enqueue(msgId, signal => executeDocument(msgId, file, docType, docTypeLabel, signal))
  }

  const chatStyle = position.x !== null ? {
    position: 'fixed', left: `${position.x}px`, top: `${position.y}px`, bottom: 'auto', right: 'auto', zIndex: 9999
  } : {
    position: 'fixed', bottom: 'var(--sehaty-fab-bottom, 24px)', left: isOpen ? '8px' : '24px', zIndex: 9999
  }

  const urgencyColor = (urgency) => {
    if (!urgency) return ''
    if (urgency === 'high' || urgency === 'عالي' || urgency === 'عاجل') return 'border-r-4 border-red-500'
    if (urgency === 'medium' || urgency === 'متوسط') return 'border-r-4 border-yellow-500'
    return 'border-r-4 border-green-500'
  }

  if (!isOpen) {
    return (
      <div
        ref={closedRef}
        style={{ ...chatStyle, cursor: dragging ? 'grabbing' : 'grab' }}
        onMouseDown={handleClosedMouseDown}
        onTouchStart={handleClosedTouchStart}
      >
        <button
          onClick={() => { if (dragDist.current < 8) setIsOpen(true) }}
          className="group flex items-center gap-2 text-white rounded-full shadow-2xl transition-all duration-300 hover:scale-105 px-4 py-3 relative"
          style={{ background: 'linear-gradient(135deg, #1e3a5f 0%, #2563eb 100%)', cursor: 'pointer' }}
          title={t('المساعد الطبي الذكي')}
        >
          <Bot className="h-6 w-6" />
          <span className="text-sm font-medium hidden sm:block">{t('المساعد الذكي')}</span>
          <span className="absolute -top-1 -right-1 w-3 h-3 bg-green-400 rounded-full animate-ping" />
          <span className="absolute -top-1 -right-1 w-3 h-3 bg-green-500 rounded-full" />
        </button>
      </div>
    )
  }

  return (
    <div style={chatStyle} ref={chatRef}>
      <div
        className={`bg-white rounded-2xl shadow-2xl flex flex-col overflow-hidden border border-gray-200 transition-all duration-300 ${isMinimized ? 'h-auto' : ''}`}
        style={{ width: 'min(370px, calc(100vw - 16px))', maxWidth: '95vw', height: isMinimized ? 'auto' : 'min(540px, var(--sehaty-chat-max-height, calc(100dvh - 16px)))' }}
      >
        {/* Header */}
        <div
          className="flex items-center justify-between px-4 py-3 cursor-grab active:cursor-grabbing select-none"
          style={{ background: 'linear-gradient(135deg, #1e3a5f 0%, #2563eb 100%)' }}
          onMouseDown={handleMouseDown}
          onTouchStart={handleTouchStart}
        >
          <div className="flex items-center gap-3">
            <div className="relative">
              <div className="w-9 h-9 rounded-full bg-white/20 flex items-center justify-center">
                <Bot className="h-5 w-5 text-white" />
              </div>
              <span className="absolute bottom-0 right-0 w-2.5 h-2.5 bg-green-400 rounded-full border-2 border-white" />
            </div>
            <div>
              <p className="text-white font-semibold text-sm">{t('المساعد الطبي الذكي')}</p>
              <p className="text-blue-200 text-xs">{t('متاح دائماً · يحلل التقارير')}</p>
            </div>
          </div>
          <div className="flex items-center gap-1">
            <button onClick={startNewConversation} disabled={loading}
              className="text-white/70 hover:text-white p-1.5 rounded-lg hover:bg-white/10 transition-colors disabled:opacity-40"
              title={t('محادثة جديدة')} aria-label={t('محادثة جديدة')}>
              <RotateCcw className="h-4 w-4" />
            </button>
            <button onClick={() => setIsMinimized(!isMinimized)}
              className="text-white/70 hover:text-white p-1.5 rounded-lg hover:bg-white/10 transition-colors"
              title={isMinimized ? t('تكبير') : t('تصغير')}>
              {isMinimized ? <Maximize2 className="h-4 w-4" /> : <Minus className="h-4 w-4" />}
            </button>
            <button onClick={() => setIsOpen(false)}
              className="text-white/70 hover:text-white p-1.5 rounded-lg hover:bg-white/10 transition-colors" title={t('إغلاق')}>
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {!isMinimized && (
          <>
            <p className="bg-amber-50 text-amber-800 text-[11px] leading-snug px-3 py-1.5 text-center border-b border-amber-100" role="note">{t('مساعد معلوماتي، مش بديل عن استشارة دكتور. في الطوارئ اتصل بـ 123.')}</p>
            {/* Messages */}
            <div
              ref={messagesBoxRef}
              onScroll={(e) => {
                const el = e.currentTarget
                nearBottomRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80
              }}
              className="flex-1 overflow-y-auto break-words p-4 space-y-3 bg-gray-50">
              {messages.map((msg) => (
                <div key={msg.id} className={`flex ${msg.type === 'user' ? 'justify-start' : 'justify-end'}`}>
                  {msg.type === 'bot' && (
                    <div className="w-7 h-7 rounded-full bg-blue-100 flex items-center justify-center flex-shrink-0 ml-2 mt-1">
                      <Bot className="h-4 w-4 text-blue-700" />
                    </div>
                  )}
                  <div className={`max-w-[78%] ${msg.type === 'user' ? 'order-first' : ''}`}>
                    <div className={`rounded-2xl px-4 py-2.5 text-sm leading-relaxed whitespace-pre-line break-words ${
                      msg.type === 'user'
                        ? 'bg-blue-600 text-white rounded-br-sm'
                        : `bg-white text-gray-800 shadow-sm rounded-bl-sm ${urgencyColor(msg.urgency)}`
                    }`}>
                      {msg.type === 'bot' ? t(msg.content) : (msg.audioUrl ? '' : msg.content)}
                      {msg.audioUrl && (
                        <div>
                          <p className="text-xs opacity-80">{t('🎙️ رسالة صوتية')} · <span dir="ltr">{formatDuration(msg.audioDuration)}</span></p>
                          <VoicePlayer src={msg.audioUrl} durationSec={msg.audioDuration} className="mt-1 w-full max-w-[240px]" />
                          {msg.transcribedText && <p className="mt-1">{msg.transcribedText}</p>}
                          {msg.voiceStatus === 'queued' && <p className="mt-1 text-xs opacity-80">{t('في الانتظار — سيُرسل بعد الرد الحالي')}</p>}
                          {msg.voiceStatus === 'sending' && <p className="mt-1 text-xs opacity-80">{t('جاري إرسال الصوت وتفريغه...')}</p>}
                          {msg.voiceStatus === 'failed' && (
                            <div className="mt-1">
                              <p className="text-xs text-red-100">{msg.voiceError}</p>
                              <button
                                onClick={() => uploadVoice(msg.id, msg.voiceBlob, msg.voiceMime)}
                                className="mt-1.5 inline-flex items-center gap-1 rounded-lg bg-white/20 px-2.5 py-1 text-xs font-semibold text-white hover:bg-white/30 disabled:opacity-40"
                              >
                                <RotateCcw className="h-3.5 w-3.5" /> {t('إعادة المحاولة')}
                              </button>
                            </div>
                          )}
                        </div>
                      )}
                      {msg.imageUrl && (
                        <img src={msg.imageUrl} alt={t('صورة مرفقة')} className="mt-1.5 max-h-40 w-auto rounded-xl object-cover" />
                      )}
                      {msg.docStatus === 'queued' && <p className="mt-1 text-xs opacity-80">{t('في الانتظار — سيُرسل بعد الرد الحالي')}</p>}
                      {msg.docStatus === 'sending' && <p className="mt-1 text-xs opacity-80">{t('جاري رفع الملف وتحليله...')}</p>}
                      {msg.docStatus === 'failed' && (
                        <div className="mt-1">
                          <p className="text-xs text-red-100">{msg.docError}</p>
                          <button
                            onClick={() => uploadDocument(msg.id, msg.docFile, msg.docType, msg.docTypeLabel)}
                            className="mt-1.5 inline-flex items-center gap-1 rounded-lg bg-white/20 px-2.5 py-1 text-xs font-semibold text-white hover:bg-white/30 disabled:opacity-40"
                          >
                            <RotateCcw className="h-3.5 w-3.5" /> {t('إعادة المحاولة')}
                          </button>
                        </div>
                      )}
                      {msg.type === 'bot' && msg.content && (
                        <div><SpeakReplyButton text={msg.content} /></div>
                      )}
                      {msg.type === 'bot' && (
                        <RecordBadge state={msg.recordState} sections={msg.recordSections} />
                      )}
                      {msg.type === 'bot' && (msg.actions || []).map(action => (
                        <Link key={action.key} to={action.path} onClick={() => setIsOpen(false)}
                          className="mt-2 me-2 inline-block rounded-lg bg-blue-600 px-3 py-1.5 text-sm font-semibold text-white">
                          {t(action.label)}
                        </Link>
                      ))}
                      {msg.type === 'bot' && msg.booking && (
                        <AssistantBooking booking={msg.booking}
                          onUpdate={patch => updateMessage(msg.id, patch)} />
                      )}
                    </div>
                    <p className={`text-xs text-gray-400 mt-1 ${msg.type === 'user' ? 'text-right' : 'text-left'}`}>
                      {msg.time}
                      {msg.queueStatus === 'queued' && <span className="ms-2 font-semibold text-blue-600">{t('في الانتظار')}</span>}
                    </p>
                  </div>
                </div>
              ))}
              {loading && (
                <div className="flex justify-end">
                  <div className="w-7 h-7 rounded-full bg-blue-100 flex items-center justify-center flex-shrink-0 ml-2">
                    <Bot className="h-4 w-4 text-blue-700" />
                  </div>
                  <div className="bg-white rounded-2xl rounded-bl-sm px-4 py-3 shadow-sm">
                    <div className="flex gap-2 items-center">
                      <span className="text-xs text-gray-500">{t('المساعد بيكتب...')}</span>
                      <div className="flex gap-1 items-center" aria-hidden="true">
                        {[0, 150, 300].map(d => (
                          <span key={d} className="w-2 h-2 bg-blue-400 rounded-full animate-bounce" style={{ animationDelay: `${d}ms` }} />
                        ))}
                      </div>
                      <button type="button" onClick={() => queue.cancelCurrent()} className="inline-flex items-center gap-1 rounded-lg border border-red-200 px-2 py-1 text-xs font-semibold text-red-600 hover:bg-red-50">
                        <Square className="h-3 w-3" /> {t('إيقاف الرد')}
                      </button>
                    </div>
                  </div>
                </div>
              )}
              <div ref={messagesEndRef} />
            </div>

            {/* Quick suggestions */}
            {messages.length <= 2 && (
              <div className="px-3 py-2 bg-white border-t border-gray-100 flex gap-2 overflow-x-auto">
                {[
                  '🩺 فاحص الأعراض الذكي',
                  'ما هي أعراض الإنفلونزا؟',
                  'كيف أتحكم في ضغط الدم؟',
                  'نصائح للنوم الصحي'
                ].map(s => (
                  <button key={s} onClick={() => {
                    if (s === '🩺 فاحص الأعراض الذكي') {
                      setInput('أريد فحص أعراضي — سأخبرك بالأعراض التي أشعر بها وأحتاج مساعدتك في تحليلها وتقدير درجة الخطورة.')
                    } else {
                      setInput(s)
                    }
                    // ينزل لمنطقة المحادثة ويبقي الإدخال ظاهرًا ومُركّزًا.
                    nearBottomRef.current = true
                    requestAnimationFrame(() => {
                      const box = messagesBoxRef.current
                      if (box) box.scrollTo({ top: box.scrollHeight, behavior: 'smooth' })
                      inputRef.current?.focus()
                    })
                  }}
                    className="text-xs bg-blue-50 text-blue-700 px-3 py-1.5 rounded-full whitespace-nowrap hover:bg-blue-100 transition-colors border border-blue-100 flex-shrink-0">
                    {t(s)}
                  </button>
                ))}
              </div>
            )}

            {/* Doc type dropdown */}
            {showDocMenu && (
              <div className="mx-3 mb-1 bg-white border border-gray-200 rounded-xl shadow-lg overflow-hidden z-10">
                <p className="text-xs text-gray-500 px-3 pt-2 pb-1 font-medium">{t('نوع المستند:')}</p>
                {DOC_TYPES.map(dt => {
                  const Icon = dt.icon
                  return (
                    <button key={dt.value} onClick={() => openDocUpload(dt.value)}
                      className="w-full flex items-center gap-2 px-3 py-2 text-sm text-gray-700 hover:bg-blue-50 hover:text-blue-700 transition-colors">
                      <Icon className="w-4 h-4" /> {t(dt.label)}
                    </button>
                  )
                })}
              </div>
            )}

            {/* تجهيز/معاينة الملف قبل الإرسال */}
            {preparingFile && (
              <div className="mx-3 mb-1 rounded-xl border border-gray-200 bg-gray-50 px-3 py-2 text-sm text-gray-600">
                {t('جاري تجهيز الملف وضغط الصورة إن لزم...')}
              </div>
            )}
            {fileError && (
              <div className="mx-3 mb-1 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700" role="alert">
                <span className="flex-1">{fileError}</span>
                <button onClick={() => setFileError(null)} className="shrink-0 text-red-400 hover:text-red-600" aria-label={t('إغلاق')}>
                  <X className="h-4 w-4" />
                </button>
              </div>
            )}
            {pendingFile && (
              <div className="mx-3 mb-1 flex items-center gap-3 rounded-xl border border-blue-200 bg-blue-50 px-3 py-2">
                {pendingFile.isPdf ? (
                  <FileText className="h-10 w-10 shrink-0 text-red-500" />
                ) : (
                  <img src={pendingFile.previewUrl} alt={t('معاينة الصورة')} className="h-12 w-12 shrink-0 rounded-lg object-cover" />
                )}
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-gray-800">{pendingFile.name}</p>
                  <p className="text-xs text-gray-500">
{formatFileSize(pendingFile.finalSize)}
                  </p>
                </div>
                <button
                  onClick={sendPendingFile}
                  className="inline-flex min-h-[40px] shrink-0 items-center gap-1 rounded-xl bg-blue-600 px-3 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-40"
                >
                  <Send className="h-4 w-4" /> {t('إرسال')}
                </button>
                <button
                  onClick={cancelPendingFile}
                  className="inline-flex min-h-[40px] shrink-0 items-center rounded-xl bg-white px-2.5 text-gray-500 hover:bg-red-50 hover:text-red-600"
                  aria-label={t('حذف الملف')}
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            )}

            {/* المسجّل الصوتي */}
            {showRecorder && (
              <div className="border-t border-gray-200 bg-white p-3">
                <VoiceRecorder
                  compact
                  autoStart
                  onSend={handleSendVoice}
                  onCancel={() => setShowRecorder(false)}
                />
              </div>
            )}

            {/* Input — يختفي أثناء التسجيل ويحل الشريط محله */}
            {!showRecorder && (
            <div className="p-3 bg-white border-t border-gray-200">
              <div className="flex items-end gap-2">
                {/* Attach button */}
                <button
                  onClick={() => setShowDocMenu(m => !m)}
                  className={`p-2 rounded-xl transition-colors flex-shrink-0 ${showDocMenu ? 'bg-blue-100 text-blue-600' : 'bg-gray-100 text-gray-500 hover:bg-gray-200'}`}
                  title={t('رفع مستند طبي')}
                >
                  <Paperclip className="h-4 w-4" />
                </button>

                <button
                  onClick={() => setShowRecorder(v => !v)}
                  className={`p-2 rounded-xl transition-colors flex-shrink-0 ${
                    showRecorder ? 'bg-red-100 text-red-600' : 'bg-gray-100 text-gray-500 hover:bg-gray-200'
                  }`}
                  title={t('تسجيل رسالة صوتية')}
                >
                  <Mic className="h-4 w-4" />
                </button>

                <VoiceConversation onSend={sendVoiceText} accent="blue" compact />

                <textarea
                  ref={inputRef}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={handleKeyDown}
                  placeholder={t('اكتب سؤالك الطبي...')}
                  className="flex-1 resize-none border border-gray-200 rounded-xl px-3 py-2 text-sm focus:outline-none focus:border-blue-400 focus:ring-1 focus:ring-blue-200 transition-all bg-gray-50"
                  rows={1}
                  style={{ maxHeight: '80px', direction: 'rtl' }}
                  onInput={(e) => {
                    e.target.style.height = 'auto'
                    e.target.style.height = Math.min(e.target.scrollHeight, 80) + 'px'
                  }}
                />

                <button
                  onClick={sendMessage}
                  disabled={!input.trim()}
                  className="p-2 rounded-xl text-white transition-all flex-shrink-0 disabled:opacity-40"
                  style={{ background: 'linear-gradient(135deg, #1e3a5f 0%, #2563eb 100%)' }}
                  title={t('إرسال')}
                >
                  <Send className="h-4 w-4" />
                </button>
              </div>
              <p className="text-xs text-gray-400 text-center mt-2">
                {t('⚠️ للاستشارة الأولية فقط — راجع طبيبك دائماً')}
              </p>
            </div>
            )}

            {/* Hidden file input */}
            <input
              ref={fileInputRef}
              type="file"
              accept="image/*,.pdf,.heic,.heif"
              onChange={handleFileChange}
              className="hidden"
            />
          </>
        )}
      </div>
    </div>
  )
}
