import { useState, useRef, useEffect, useCallback } from 'react'
import { Bot, Send, X, Minus, Maximize2, Mic, MicOff, Paperclip, FileText, Image as ImageIcon, FlaskConical, Stethoscope } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useLanguage } from '../contexts/LanguageContext'

const DOC_TYPES = [
  { value: 'lab', label: 'تحليل مخبري', icon: FlaskConical },
  { value: 'radiology', label: 'أشعة', icon: ImageIcon },
  { value: 'prescription', label: 'وصفة طبية', icon: FileText },
  { value: 'general', label: 'تقرير طبي', icon: FileText },
]

export default function FloatingAIChat() {
  const { t } = useLanguage()
  const [isOpen, setIsOpen] = useState(false)
  const [isMinimized, setIsMinimized] = useState(false)
  const [messages, setMessages] = useState([
    {
      id: 1,
      type: 'bot',
      content: t('مرحباً! أنا مساعدك الطبي الذكي 🩺\nكيف يمكنني مساعدتك اليوم؟\n\nيمكنني أيضاً تحليل التقارير الطبية والتحاليل.'),
      time: new Date().toLocaleTimeString(document.documentElement.lang === 'en' ? 'en-GB' : 'ar-SA', { hour: '2-digit', minute: '2-digit' })
    }
  ])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [isListening, setIsListening] = useState(false)
  const [position, setPosition] = useState({ x: null, y: null })
  const [dragging, setDragging] = useState(false)

  // File upload state
  const [showDocMenu, setShowDocMenu] = useState(false)
  const [, setUploadingDoc] = useState(false)
  const fileInputRef = useRef(null)
  const pendingDocType = useRef('general')

  const dragOffset = useRef({ x: 0, y: 0 })
  const dragDist = useRef(0)        // track total movement to distinguish click vs drag
  const chatRef = useRef(null)
  const closedRef = useRef(null)    // ref for the closed-button container
  const messagesEndRef = useRef(null)
  const inputRef = useRef(null)

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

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

  const sendMessage = async () => {
    if (!input.trim() || loading) return
    const userMsg = {
      id: Date.now(), type: 'user', content: input.trim(),
      time: new Date().toLocaleTimeString(document.documentElement.lang === 'en' ? 'en-GB' : 'ar-SA', { hour: '2-digit', minute: '2-digit' })
    }
    setMessages(prev => [...prev, userMsg])
    const userInput = input.trim()
    setInput('')
    setLoading(true)

    try {
      const token = localStorage.getItem('token')
      const history = messages
        .filter(m => m.type === 'user' || m.type === 'bot')
        .slice(-8)
        .map(m => ({ role: m.type === 'user' ? 'user' : 'assistant', content: m.content }))

      const response = await fetch('/api/ai/voice-assistant', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
        body: JSON.stringify({ message: userInput, history })
      })
      const data = await response.json()
      setMessages(prev => [...prev, {
        id: Date.now() + 1, type: 'bot',
        content: data.response || t('عذراً، لم أتمكن من معالجة طلبك.'),
        urgency: data.urgency_level,
        actions: Array.isArray(data.actions) ? data.actions : [],
        time: new Date().toLocaleTimeString(document.documentElement.lang === 'en' ? 'en-GB' : 'ar-SA', { hour: '2-digit', minute: '2-digit' })
      }])
    } catch {
      setMessages(prev => [...prev, {
        id: Date.now() + 1, type: 'bot',
        content: t('عذراً، حدث خطأ في الاتصال. يرجى المحاولة مرة أخرى.'),
        time: new Date().toLocaleTimeString(document.documentElement.lang === 'en' ? 'en-GB' : 'ar-SA', { hour: '2-digit', minute: '2-digit' })
      }])
    } finally { setLoading(false) }
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage() }
  }

  const handleVoice = () => {
    if (!('webkitSpeechRecognition' in window || 'SpeechRecognition' in window)) {
      alert(t('المتصفح لا يدعم التعرف على الصوت'))
      return
    }
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition
    const recognition = new SR()
    recognition.lang = document.documentElement.lang === 'en' ? 'en-US' : 'ar-SA'
    recognition.onstart = () => setIsListening(true)
    recognition.onresult = (e) => { setInput(e.results[0][0].transcript); setIsListening(false) }
    recognition.onerror = recognition.onend = () => setIsListening(false)
    recognition.start()
  }

  // Document upload & analysis
  const openDocUpload = (docType) => {
    pendingDocType.current = docType
    setShowDocMenu(false)
    fileInputRef.current?.click()
  }

  const handleFileChange = async (e) => {
    const file = e.target.files[0]
    if (!file) return
    e.target.value = ''

    const docTypeLabel = DOC_TYPES.find(d => d.value === pendingDocType.current)?.label || t('مستند')
    setMessages(prev => [...prev, {
      id: Date.now(), type: 'user',
      content: t('📎 رفع {label}: {fileName}', { label: t(docTypeLabel), fileName: file.name }),
      time: new Date().toLocaleTimeString(document.documentElement.lang === 'en' ? 'en-GB' : 'ar-SA', { hour: '2-digit', minute: '2-digit' })
    }])
    setUploadingDoc(true)
    setLoading(true)

    try {
      const token = localStorage.getItem('token')
      const fd = new FormData()
      fd.append('file', file)
      fd.append('doc_type', pendingDocType.current)

      const res = await fetch('/api/ai/analyze-document', {
        method: 'POST',
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: fd
      })
      const data = await res.json()

      setMessages(prev => [...prev, {
        id: Date.now() + 1, type: 'bot',
        content: data.success
          ? `${t('📋 **تحليل {label}**', { label: t(docTypeLabel) })}\n\n${data.analysis}`
          : t('عذراً، لم أتمكن من تحليل الملف: {error}', { error: t(data.error || t('خطأ غير معروف')) }),
        urgency: data.urgency_level,
        time: new Date().toLocaleTimeString(document.documentElement.lang === 'en' ? 'en-GB' : 'ar-SA', { hour: '2-digit', minute: '2-digit' })
      }])
    } catch {
      setMessages(prev => [...prev, {
        id: Date.now() + 1, type: 'bot',
        content: t('عذراً، حدث خطأ أثناء رفع الملف.'),
        time: new Date().toLocaleTimeString(document.documentElement.lang === 'en' ? 'en-GB' : 'ar-SA', { hour: '2-digit', minute: '2-digit' })
      }])
    } finally { setLoading(false); setUploadingDoc(false) }
  }

  const chatStyle = position.x !== null ? {
    position: 'fixed', left: `${position.x}px`, top: `${position.y}px`, bottom: 'auto', right: 'auto', zIndex: 9999
  } : {
    position: 'fixed', bottom: '24px', left: isOpen ? '8px' : '24px', zIndex: 9999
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
        style={{ width: 'min(370px, calc(100vw - 16px))', maxWidth: '95vw', height: isMinimized ? 'auto' : 'min(540px, calc(100vh - 16px))' }}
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
            {/* Messages */}
            <div className="flex-1 overflow-y-auto p-4 space-y-3 bg-gray-50">
              {messages.map((msg) => (
                <div key={msg.id} className={`flex ${msg.type === 'user' ? 'justify-start' : 'justify-end'}`}>
                  {msg.type === 'bot' && (
                    <div className="w-7 h-7 rounded-full bg-blue-100 flex items-center justify-center flex-shrink-0 ml-2 mt-1">
                      <Bot className="h-4 w-4 text-blue-700" />
                    </div>
                  )}
                  <div className={`max-w-[78%] ${msg.type === 'user' ? 'order-first' : ''}`}>
                    <div className={`rounded-2xl px-4 py-2.5 text-sm leading-relaxed whitespace-pre-line ${
                      msg.type === 'user'
                        ? 'bg-blue-600 text-white rounded-br-sm'
                        : `bg-white text-gray-800 shadow-sm rounded-bl-sm ${urgencyColor(msg.urgency)}`
                    }`}>
                      {msg.type === 'bot' ? t(msg.content) : msg.content}
                      {msg.type === 'bot' && (msg.actions || []).map(action => (
                        <Link key={action.key} to={action.path} onClick={() => setIsOpen(false)}
                          className="mt-2 me-2 inline-block rounded-lg bg-blue-600 px-3 py-1.5 text-sm font-semibold text-white">
                          {t(action.label)}
                        </Link>
                      ))}
                    </div>
                    <p className={`text-xs text-gray-400 mt-1 ${msg.type === 'user' ? 'text-right' : 'text-left'}`}>
                      {msg.time}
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
                    <div className="flex gap-1 items-center">
                      {[0, 150, 300].map(d => (
                        <span key={d} className="w-2 h-2 bg-blue-400 rounded-full animate-bounce" style={{ animationDelay: `${d}ms` }} />
                      ))}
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

            {/* Input */}
            <div className="p-3 bg-white border-t border-gray-200">
              <div className="flex items-end gap-2">
                {/* Attach button */}
                <button
                  onClick={() => setShowDocMenu(m => !m)}
                  disabled={loading}
                  className={`p-2 rounded-xl transition-colors flex-shrink-0 ${showDocMenu ? 'bg-blue-100 text-blue-600' : 'bg-gray-100 text-gray-500 hover:bg-gray-200'}`}
                  title={t('رفع مستند طبي')}
                >
                  <Paperclip className="h-4 w-4" />
                </button>

                <button
                  onClick={handleVoice}
                  className={`p-2 rounded-xl transition-colors flex-shrink-0 ${
                    isListening ? 'bg-red-100 text-red-600 animate-pulse' : 'bg-gray-100 text-gray-500 hover:bg-gray-200'
                  }`}
                  title={t('إدخال صوتي')}
                >
                  {isListening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
                </button>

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
                  disabled={!input.trim() || loading}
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

            {/* Hidden file input */}
            <input
              ref={fileInputRef}
              type="file"
              accept="image/*,.pdf"
              onChange={handleFileChange}
              className="hidden"
            />
          </>
        )}
      </div>
    </div>
  )
}
