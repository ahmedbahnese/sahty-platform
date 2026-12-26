import { useState, useRef, useEffect } from 'react'
import { Button } from '@/components/ui/button'
import { useLanguage } from '../contexts/LanguageContext'
import {
  Stethoscope, Send, Upload, X, AlertTriangle, Clock, CheckCircle,
  Mic, Plus, Image as ImageIcon, ChevronRight, AlertCircle, RotateCcw, Square
} from 'lucide-react'
import VoiceRecorder from '../components/VoiceRecorder'
import { compressImage, formatFileSize } from '../lib/compressImage'
import { useSerialQueue } from '../lib/chatQueue'
import { buildConversationHistory } from '../lib/conversationContext'

// التوكن يتبعت بس لو موجود — ممنوع Bearer null للضيف
const authHeaders = () => {
  const token = localStorage.getItem('token')
  return token ? { Authorization: `Bearer ${token}` } : {}
}

// رد الخادم قد لا يكون JSON أصلاً (مثلاً 413 من Vercel) — لا نفترض JSON
async function readJsonSafe(res) {
  try { return await res.json() } catch { return {} }
}

function serverErrorText(t, res, data, fallback) {
  if (res.status === 413) {
    return t('حجم الصورة كبير جداً على الرفع — جرّب صورة أصغر.')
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

const URGENCY_CONFIG = {
  'عاجل':   { color: 'bg-red-50 border-red-200 text-red-800',   icon: AlertTriangle, badge: 'bg-red-100 text-red-700' },
  'متوسط':  { color: 'bg-amber-50 border-amber-200 text-amber-800', icon: Clock, badge: 'bg-amber-100 text-amber-700' },
  'عادي':   { color: 'bg-green-50 border-green-200 text-green-800', icon: CheckCircle, badge: 'bg-green-100 text-green-700' },
}

function UrgencyBadge({ level }) {
  const { t } = useLanguage()
  const cfg = URGENCY_CONFIG[level]
  if (!cfg) return null
  const Icon = cfg.icon
  return (
    <span className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-sm font-semibold ${cfg.badge}`}>
      <Icon className="w-4 h-4" /> {t('مستوى الإلحاح: {level}', { level: t(level) })}
    </span>
  )
}

export default function SymptomCheckerPage() {
  const { t } = useLanguage()
  const [symptoms, setSymptoms] = useState([''])
  const [voiceSymptoms, setVoiceSymptoms] = useState([]) // منطوق: بطاقات مستقلة، لا خانة كتابة
  const [image, setImage] = useState(null)
  const [imagePreview, setImagePreview] = useState(null)
  const [imageInfo, setImageInfo] = useState(null) // {name, originalSize, finalSize}
  const [preparingImage, setPreparingImage] = useState(false)
  const [imageError, setImageError] = useState(null)
  const [messages, setMessages] = useState([]) // chat bubbles
  const queue = useSerialQueue()
  const loading = queue.running
  // هدف التسجيل الصوتي: {kind:'symptom', idx} أو {kind:'followup'}
  const [voiceTarget, setVoiceTarget] = useState(null)
  const transcribing = String(queue.runningId || '').startsWith('voice-') || queue.queuedIds.some(id => String(id).startsWith('voice-'))
  const [voiceError, setVoiceError] = useState(null)
  const [failedVoice, setFailedVoice] = useState(null) // {blob, mimeType, target} لإعادة المحاولة
  const [followUpInput, setFollowUpInput] = useState('')
  const [phase, setPhase] = useState('input') // input | chat

  const fileRef = useRef(null)
  const messagesEndRef = useRef(null)
  const messagesBoxRef = useRef(null)
  const nearBottomRef = useRef(true)
  const messagesRef = useRef([])
  const generationRef = useRef(0)
  const idSeqRef = useRef(0)
  const nextId = () => Date.now() * 1000 + (++idSeqRef.current % 1000)
  const replaceMessages = (next) => { messagesRef.current = next; setMessages(next) }
  const appendMessage = (msg) => replaceMessages([...messagesRef.current, msg])
  const updateMessage = (id, patch) => replaceMessages(messagesRef.current.map(m => m.id === id ? { ...m, ...patch } : m))

  useEffect(() => {
    const box = messagesBoxRef.current
    if (box && nearBottomRef.current) box.scrollTo({ top: box.scrollHeight, behavior: 'smooth' })
  }, [messages, loading])

  const addSymptom = () => setSymptoms(s => [...s, ''])
  const removeSymptom = (i) => setSymptoms(s => s.filter((_, idx) => idx !== i))
  const updateSymptom = (i, v) => setSymptoms(s => s.map((x, idx) => idx === i ? v : x))

  // اختيار صورة: ضغط في المتصفح أولاً ثم معاينة قبل بدء الفحص
  const handleImageUpload = async (e) => {
    const file = e.target.files[0]
    e.target.value = ''
    if (!file) return
    setImageError(null)
    setPreparingImage(true)
    try {
      const prepared = await compressImage(file)
      if (prepared.isPdf) {
        throw new Error(t('ارفع صورة للمنطقة المصابة (JPG أو PNG) وليس ملف PDF.'))
      }
      setImagePreview(prev => {
        if (prev) URL.revokeObjectURL(prev)
        return prepared.previewUrl
      })
      setImage(prepared.file)
      setImageInfo({ name: file.name, originalSize: prepared.originalSize, finalSize: prepared.finalSize })
    } catch (err) {
      setImageError(err?.message || t('تعذر تجهيز الصورة للرفع. جرّب صورة أخرى.'))
    } finally {
      setPreparingImage(false)
    }
  }

  const clearImage = () => {
    if (imagePreview) URL.revokeObjectURL(imagePreview)
    setImage(null)
    setImagePreview(null)
    setImageInfo(null)
    setImageError(null)
  }

  // ── صوت: التفريغ لا يدخل خانة الكتابة أبداً — عرض كرسالة/بطاقة ──
  const executeTranscribe = async (blob, mimeType, target, signal) => {
    setVoiceError(null)
    try {
      const fd = new FormData()
      fd.append('audio', blob, audioFileName(mimeType))
      const res = await fetch('/api/ai/analyze-voice', {
        method: 'POST',
        headers: authHeaders(),
        body: fd, signal
      })
      const data = await readJsonSafe(res)
      if (!res.ok || data.success === false) {
        throw new Error(serverErrorText(t, res, data, 'عذراً، لم أتمكن من معالجة الرسالة الصوتية. حاول مرة أخرى.'))
      }
      const text = (data.transcribed_text || '').trim()
      if (!text) {
        setFailedVoice(null)
        setVoiceError(t('لم أسمع كلاماً واضحاً في التسجيل — جرّب التسجيل مرة أخرى في مكان أهدأ.'))
        return
      }
      setFailedVoice(null)
      if (target.kind === 'symptom') {
        setVoiceSymptoms(prev => [...prev, text])
      } else {
        sendFollowUp(text)
      }
    } catch (err) {
      if (err?.name === 'AbortError') {
        setFailedVoice(null)
        setVoiceError(t('تم إيقاف الرد.'))
      } else {
        setFailedVoice({ blob, mimeType, target })
        setVoiceError(err?.message || t('عذراً، حدث خطأ في الاتصال أثناء إرسال الصوت.'))
      }
    }
  }

  const transcribeVoice = (blob, mimeType, target) => {
    queue.enqueue(`voice-${nextId()}`, signal => executeTranscribe(blob, mimeType, target, signal))
  }

  const handleSendVoice = (blob, mimeType) => {
    const target = voiceTarget
    setVoiceTarget(null)
    if (target) transcribeVoice(blob, mimeType, target)
  }

  const voiceErrorBar = voiceError && (
    <div className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700" role="alert">
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
      <span className="flex-1">{voiceError}</span>
      {failedVoice && (
        <button
          onClick={() => transcribeVoice(failedVoice.blob, failedVoice.mimeType, failedVoice.target)}
          className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-white px-2.5 py-1 text-xs font-semibold text-red-700 hover:bg-red-100 disabled:opacity-40"
        >
          <RotateCcw className="h-3.5 w-3.5" /> {t('إعادة المحاولة')}
        </button>
      )}
      <button onClick={() => { setVoiceError(null); setFailedVoice(null) }} className="shrink-0 text-red-400 hover:text-red-600" aria-label={t('إغلاق')}>
        <X className="h-4 w-4" />
      </button>
    </div>
  )

  const callAPI = async (sympList, historyList, imgFile, signal) => {
    const hdr = authHeaders()
    let res
    if (imgFile) {
      const fd = new FormData()
      sympList.forEach(s => fd.append('symptoms', s))
      fd.append('symptoms', JSON.stringify(sympList))
      fd.append('history', JSON.stringify(historyList))
      fd.append('image', imgFile)
      res = await fetch('/api/ai/symptom-checker-v2', { method: 'POST', headers: hdr, body: fd, signal })
    } else {
      res = await fetch('/api/ai/symptom-checker-v2', {
        method: 'POST',
        headers: { ...hdr, 'Content-Type': 'application/json' },
        body: JSON.stringify({ symptoms: sympList, history: historyList }), signal,
      })
    }
    const data = await readJsonSafe(res)
    if (!res.ok || data.success === false) {
      return { error: serverErrorText(t, res, data, 'عذراً، حدث خطأ أثناء فحص الأعراض. حاول مرة أخرى.') }
    }
    return data
  }

  const executeCheck = async (msgId, valid, imgFile, generation, signal) => {
    updateMessage(msgId, { queueStatus: 'sending' })
    try {
      const data = await callAPI(valid, [], imgFile, signal)
      if (generation !== generationRef.current) return
      const botMsg = {
        id: nextId(), role: 'bot',
        content: data.analysis || data.response || data.error || data.message || t('عذراً، حدث خطأ.'),
        urgency: data.urgency_assessment,
        specialty: data.recommended_specialty,
        contextKind: imgFile ? 'attachment_analysis' : undefined,
        contextLabel: imgFile ? 'صورة المنطقة المصابة' : undefined,
      }
      updateMessage(msgId, { queueStatus: 'sent' })
      appendMessage(botMsg)
    } catch (err) {
      if (generation !== generationRef.current) return
      updateMessage(msgId, { queueStatus: 'sent' })
      appendMessage({ id: nextId(), role: 'bot', content: err?.name === 'AbortError' ? 'تم إيقاف الرد.' : t('حدث خطأ في الاتصال. يرجى المحاولة مرة أخرى.') })
    }
  }

  const startCheck = () => {
    const valid = [...symptoms.filter(s => s.trim()), ...voiceSymptoms]
    if (!valid.length) return
    const generation = generationRef.current
    const userContent = `الأعراض:\n${valid.map(s => `• ${s}`).join('\n')}${image ? '\n(+ صورة مرفقة)' : ''}`
    const msgId = nextId()
    const imgFile = image
    replaceMessages([{ id: msgId, role: 'user', content: userContent, contextKind: imgFile ? 'attachment' : 'symptom', contextLabel: imgFile ? 'صورة المنطقة المصابة' : undefined, queueStatus: queue.running ? 'queued' : 'sending' }])
    setPhase('chat')
    queue.enqueue(msgId, signal => executeCheck(msgId, valid, imgFile, generation, signal))
  }

  const executeFollowUp = async (msgId, userText, generation, signal) => {
    updateMessage(msgId, { queueStatus: 'sending' })
    const priorHistory = buildConversationHistory(messagesRef.current, { excludeId: msgId })
    try {
      const data = await callAPI([userText], priorHistory, null, signal)
      if (generation !== generationRef.current) return
      const botMsg = {
        id: nextId(), role: 'bot',
        content: data.analysis || data.response || data.error || data.message || t('عذراً، حدث خطأ.'),
        urgency: data.urgency_assessment,
        specialty: data.recommended_specialty,
      }
      updateMessage(msgId, { queueStatus: 'sent' })
      appendMessage(botMsg)
    } catch (err) {
      if (generation !== generationRef.current) return
      updateMessage(msgId, { queueStatus: 'sent' })
      appendMessage({ id: nextId(), role: 'bot', content: err?.name === 'AbortError' ? 'تم إيقاف الرد.' : t('حدث خطأ في الاتصال.') })
    }
  }

  const sendFollowUp = (voiceText) => {
    const userText = (typeof voiceText === 'string'
      ? voiceText : followUpInput).trim()
    if (!userText) return
    if (typeof voiceText !== 'string') setFollowUpInput('')
    const generation = generationRef.current
    const msgId = nextId()
    appendMessage({ id: msgId, role: 'user', content: userText, contextKind: 'symptom', queueStatus: queue.running ? 'queued' : 'sending' })
    queue.enqueue(msgId, signal => executeFollowUp(msgId, userText, generation, signal))
  }

  const reset = () => {
    generationRef.current += 1
    queue.clearPending()
    setSymptoms([''])
    setVoiceSymptoms([])
    clearImage()
    replaceMessages([])
    setPhase('input')
    setFollowUpInput('')
    setVoiceTarget(null)
    setVoiceError(null)
    setFailedVoice(null)
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 to-blue-50 py-8">
      <div className="max-w-3xl mx-auto px-4">
        {/* Header */}
        <div className="text-center mb-8">
          <div className="inline-flex items-center justify-center w-16 h-16 rounded-2xl bg-blue-600 mb-4">
            <Stethoscope className="w-8 h-8 text-white" />
          </div>
          <h1 className="text-3xl font-bold text-gray-900 mb-2">{t('فاحص الأعراض الذكي')}</h1>
          <p className="text-gray-500 max-w-md mx-auto">
            {t('صف أعراضك وسيطرح المساعد أسئلة متابعة لتقييم حالتك وتوجيهك للتخصص المناسب')}
          </p>
        </div>

        {/* Disclaimer */}
        <div className="mb-6 bg-amber-50 border border-amber-200 rounded-2xl p-4 flex items-start gap-3">
          <AlertCircle className="w-5 h-5 text-amber-500 shrink-0 mt-0.5" />
          <p className="text-sm text-amber-700">
            <strong>{t('تنبيه هام:')}</strong> {t('هذه الأداة للتوجيه الأولي فقط ولا تُغني عن استشارة طبيب مختص. في حالات الطوارئ اتصل بالإسعاف فوراً.')}
          </p>
        </div>

        {/* Input phase */}
        {phase === 'input' && (
          <div className="bg-white rounded-2xl border border-gray-100 shadow-sm p-6 space-y-5">
            {/* Symptoms */}
            <div>
              <label className="block text-sm font-semibold text-gray-700 mb-2">
                {t('ما الأعراض التي تشعر بها؟ *')}
              </label>
              <div className="space-y-2">
                {symptoms.map((s, i) => (
                  <div key={i} className="flex gap-2">
                    <div className="flex-1 flex items-center gap-2 border border-gray-200 rounded-xl px-3 py-2 bg-gray-50 focus-within:ring-2 focus-within:ring-blue-300 focus-within:border-blue-300 transition-all">
                      <ChevronRight className="w-4 h-4 text-gray-400 shrink-0" />
                      <input
                        value={s}
                        onChange={e => updateSymptom(i, e.target.value)}
                        onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); addSymptom() } }}
                        placeholder={t('العرض {n} (مثل: صداع شديد، حمى...)', { n: i + 1 })}
                        className="flex-1 bg-transparent text-sm outline-none"
                      />
                      <button onClick={() => setVoiceTarget({ kind: 'symptom', idx: i })}
                                      title={t('تسجيل العرض صوتياً')}
                        className={`p-1.5 rounded-lg transition-colors ${voiceTarget?.kind === 'symptom' && voiceTarget.idx === i ? 'text-red-500 bg-red-50' : 'text-gray-400 hover:text-gray-600'}`}>
                        <Mic className="w-4 h-4" />
                      </button>
                    </div>
                    {symptoms.length > 1 && (
                      <button onClick={() => removeSymptom(i)} className="p-2 text-gray-400 hover:text-red-500 transition-colors">
                        <X className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                ))}
              </div>
              {voiceSymptoms.map((text, i) => (
                <div key={`voice-${i}`}
                  className="mt-2 flex items-start gap-2 rounded-xl border border-blue-100 bg-blue-50 px-3 py-2 text-sm text-gray-800">
                  <Mic className="mt-0.5 h-4 w-4 shrink-0 text-blue-600" aria-hidden="true" />
                  <span className="flex-1">{text}</span>
                  <button type="button" aria-label={t('حذف')}
                    onClick={() => setVoiceSymptoms(prev => prev.filter((_, idx) => idx !== i))}
                    className="shrink-0 text-gray-400 hover:text-red-500">
                    <X className="h-4 w-4" aria-hidden="true" />
                  </button>
                </div>
              ))}
              <button onClick={addSymptom} className="mt-2 flex items-center gap-1.5 text-sm text-blue-600 hover:text-blue-700 transition-colors">
                <Plus className="w-4 h-4" /> {t('إضافة عرض آخر')}
              </button>
              {voiceTarget?.kind === 'symptom' && (
                <div className="mt-3">
                  <VoiceRecorder
                    autoStart
                    onSend={handleSendVoice}
                    onCancel={() => setVoiceTarget(null)}
                  />
                </div>
              )}
              {transcribing && phase === 'input' && (
                <p className="mt-2 text-sm text-gray-500">{t('جاري تفريغ التسجيل الصوتي...')}</p>
              )}
              {phase === 'input' && voiceErrorBar && <div className="mt-3">{voiceErrorBar}</div>}
            </div>

            {/* Quick symptom chips */}
            <div>
              <p className="text-xs text-gray-500 mb-2">{t('اضغط لإضافة بسرعة:')}</p>
              <div className="flex flex-wrap gap-2">
                {['صداع', 'حمى', 'سعال', 'ضيق تنفس', 'آلام معدة', 'غثيان', 'دوخة', 'إرهاق', 'ألم صدر', 'طفح جلدي'].map(chip => (
                  <button key={chip} onClick={() => {
                    const empty = symptoms.findIndex(s => !s.trim())
                    if (empty >= 0) updateSymptom(empty, chip)
                    else setSymptoms(s => [...s, chip])
                  }}
                    className="text-xs bg-blue-50 text-blue-700 border border-blue-100 px-3 py-1.5 rounded-full hover:bg-blue-100 transition-colors">
                    {t(chip)}
                  </button>
                ))}
              </div>
            </div>

            {/* Image upload */}
            <div>
              <label className="block text-sm font-semibold text-gray-700 mb-2">
                {t('صورة للمنطقة المصابة (اختياري)')}
              </label>
              {preparingImage && (
                <p className="mb-2 text-sm text-gray-500">{t('جاري تجهيز الصورة وضغطها إن لزم...')}</p>
              )}
              {imageError && (
                <div className="mb-2 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700" role="alert">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                  <span className="flex-1">{imageError}</span>
                  <button onClick={() => setImageError(null)} className="shrink-0 text-red-400 hover:text-red-600" aria-label={t('إغلاق')}>
                    <X className="h-4 w-4" />
                  </button>
                </div>
              )}
              {imagePreview ? (
                <div>
                  <div className="relative inline-block">
                    <img src={imagePreview} alt={t('معاينة الصورة')} className="h-32 rounded-xl object-cover border border-gray-200" />
                    <button onClick={clearImage}
                      className="absolute -top-2 -right-2 w-6 h-6 bg-red-500 text-white rounded-full flex items-center justify-center hover:bg-red-600 transition-colors"
                      aria-label={t('حذف الصورة')}>
                      <X className="w-3 h-3" />
                    </button>
                  </div>
                  {imageInfo && (
                    <p className="mt-1.5 text-xs text-gray-500">
{formatFileSize(imageInfo.finalSize)}
                    </p>
                  )}
                </div>
              ) : (
                <button onClick={() => fileRef.current?.click()}
                  className="flex items-center gap-2 border-2 border-dashed border-gray-200 rounded-xl px-4 py-3 text-sm text-gray-500 hover:border-blue-300 hover:text-blue-600 transition-colors">
                  <ImageIcon className="w-5 h-5" />
                  {t('رفع صورة (JPG, PNG) — تُضغط تلقائياً قبل الرفع')}
                </button>
              )}
              <input ref={fileRef} type="file" accept="image/*,.heic,.heif" onChange={handleImageUpload} className="hidden" />
            </div>

            <Button
              onClick={startCheck}
              disabled={!symptoms.some(s => s.trim()) && !voiceSymptoms.length}
              className="w-full bg-blue-600 hover:bg-blue-700 h-12 text-base font-semibold"
            >
              <Stethoscope className="w-5 h-5 ml-2" />
              {t('ابدأ فحص الأعراض')}
            </Button>
            {!symptoms.some(s => s.trim()) && !voiceSymptoms.length && (
              <p className="mt-2 text-center text-xs" style={{ color: 'var(--text-muted)' }}>{t('اكتب عرضًا واحدًا على الأقل لتفعيل بدء الفحص')}</p>
            )}
          </div>
        )}

        {/* Chat phase */}
        {phase === 'chat' && (
          <div className="bg-white rounded-2xl border border-gray-100 shadow-sm overflow-hidden">
            {/* Chat messages */}
            <div
              ref={messagesBoxRef}
              onScroll={(e) => {
                const el = e.currentTarget
                nearBottomRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80
              }}
              className="p-5 space-y-4 max-h-[500px] overflow-y-auto bg-gray-50">
              {messages.map(msg => (
                <div key={msg.id} className={`flex ${msg.role === 'user' ? 'justify-start' : 'justify-end'}`}>
                  {msg.role === 'bot' && (
                    <div className="w-8 h-8 rounded-full bg-blue-100 flex items-center justify-center shrink-0 ml-2 mt-1">
                      <Stethoscope className="w-4 h-4 text-blue-700" />
                    </div>
                  )}
                  <div className={`max-w-[80%] ${msg.role === 'user' ? 'order-first' : ''}`}>
                    <div className={`rounded-2xl px-4 py-3 text-sm leading-relaxed whitespace-pre-line ${
                      msg.role === 'user'
                        ? 'bg-blue-600 text-white rounded-br-sm'
                        : 'bg-white text-gray-800 shadow-sm rounded-bl-sm border border-gray-100'
                    }`}>
                      {msg.role === 'bot' ? t(msg.content) : msg.content}
                      {msg.queueStatus === 'queued' && <p className="mt-1 text-xs font-semibold opacity-80">{t('في الانتظار — سيُرسل بعد الرد الحالي')}</p>}
                    </div>
                    {msg.role === 'bot' && (msg.urgency || msg.specialty) && (
                      <div className="mt-2 flex flex-wrap gap-2">
                        {msg.urgency && <UrgencyBadge level={msg.urgency} />}
                        {msg.specialty && (
                          <span className="inline-flex items-center gap-1.5 px-3 py-1 bg-blue-50 text-blue-700 text-sm font-medium rounded-full border border-blue-100">
                            {t('التخصص المقترح: {specialty}', { specialty: t(msg.specialty) })}
                          </span>
                        )}
                      </div>
                    )}
                  </div>
                </div>
              ))}
              {loading && (
                <div className="flex justify-end">
                  <div className="w-8 h-8 rounded-full bg-blue-100 flex items-center justify-center shrink-0 ml-2">
                    <Stethoscope className="w-4 h-4 text-blue-700" />
                  </div>
                  <div className="bg-white rounded-2xl rounded-bl-sm px-4 py-3 shadow-sm border border-gray-100">
                    <div className="flex gap-2 items-center">
                      <span className="text-xs text-gray-500">{t('المساعد بيكتب...')}</span>
                      <div className="flex gap-1" aria-hidden="true">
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

            {/* Follow-up input */}
            <div className="p-4 bg-white border-t border-gray-100">
              {voiceTarget?.kind === 'followup' && (
                <div className="mb-3">
                  <VoiceRecorder
                    autoStart
                    onSend={handleSendVoice}
                    onCancel={() => setVoiceTarget(null)}
                  />
                </div>
              )}
              {transcribing && phase === 'chat' && (
                <p className="mb-2 text-sm text-gray-500">{t('جاري تفريغ التسجيل الصوتي...')}</p>
              )}
              {phase === 'chat' && voiceErrorBar && <div className="mb-3">{voiceErrorBar}</div>}
              {voiceTarget?.kind !== 'followup' && (
              <div className="flex gap-2">
                <input
                  value={followUpInput}
                  onChange={e => setFollowUpInput(e.target.value)}
                  onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendFollowUp() } }}
                  placeholder={t('أجب على أسئلة الطبيب أو أضف تفاصيل...')}
                  className="flex-1 border border-gray-200 rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-300 focus:border-blue-300 transition-all bg-gray-50"
                />
                <Button
                  variant="outline"
                  onClick={() => setVoiceTarget({ kind: 'followup' })}
                  className={`rounded-xl ${voiceTarget?.kind === 'followup' ? 'bg-red-50 text-red-600' : 'text-gray-500'}`}
                  title={t('تسجيل الرد صوتياً')}
                >
                  <Mic className="w-4 h-4" />
                </Button>
                <Button onClick={sendFollowUp} disabled={!followUpInput.trim()}
                  className="bg-blue-600 hover:bg-blue-700 px-4 rounded-xl">
                  <Send className="w-4 h-4" />
                </Button>
                <Button variant="outline" onClick={reset} className="rounded-xl text-gray-500">
                  {t('بدء جديد')}
                </Button>
              </div>
              )}
              <p className="text-xs text-gray-400 text-center mt-2">
                {t('⚠️ هذا تقييم أولي فقط — راجع طبيبك دائماً قبل أي إجراء')}
              </p>
            </div>
          </div>
        )}

        {/* Education cards */}
        {phase === 'input' && (
          <div className="mt-6 grid grid-cols-1 sm:grid-cols-3 gap-4">
            {[
              { icon: '🔍', title: 'تحليل دقيق', desc: 'يحلل الأعراض ويطرح أسئلة متابعة لتحسين التقييم' },
              { icon: '⚡', title: 'تقييم الإلحاح', desc: 'يحدد مستوى الإلحاح ومتى تحتاج رعاية طارئة' },
              { icon: '🏥', title: 'التخصص المناسب', desc: 'يوجهك لأنسب التخصصات الطبية لحالتك' },
            ].map((c, i) => (
              <div key={i} className="bg-white rounded-xl border border-gray-100 p-4 text-center shadow-sm">
                <div className="text-2xl mb-2">{c.icon}</div>
                <h3 className="font-semibold text-gray-900 text-sm mb-1">{t(c.title)}</h3>
                <p className="text-xs text-gray-500">{t(c.desc)}</p>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

