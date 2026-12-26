import { useState, useEffect, useRef } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Alert, AlertDescription } from '@/components/ui/alert'
import {
  Bot,
  Send,
  Mic,
  Upload,
  Image as ImageIcon,
  FileText,
  Heart,
  Brain,
  Stethoscope,
  Pill,
  Activity,
  User,
  Clock,
  CheckCircle,
  AlertCircle,
  Camera,
  X,
  Save,
  ShieldAlert,
  FileCheck,
  RotateCcw,
  BookOpen,
  Trash2,
  ExternalLink,
  Square
} from 'lucide-react'
import { Link } from 'react-router-dom'
import PersonalAssistantPanel from '../components/PersonalAssistantPanel'
import RecordBadge from '../components/RecordBadge'
import AssistantBooking from '../components/AssistantBooking'
import VoiceRecorder from '../components/VoiceRecorder'
import VoiceConversation from '../components/VoiceConversation'
import SpeakReplyButton, { speakAssistantReply } from '../components/SpeakReplyButton'
import { voiceProvider } from '../lib/voiceProvider'
import VoicePlayer from '../components/VoicePlayer'
import { compressImage, formatFileSize } from '../lib/compressImage'
import { useLanguage } from '../contexts/LanguageContext'
import { useSerialQueue } from '../lib/chatQueue'
import { buildConversationHistory, currentAuthToken, recordExecutionContext } from '../lib/conversationContext'
import { loadChatState, saveChatState, clearChatState } from '../lib/chatPersistence'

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

export default function AIAssistantPage() {
  const { t } = useLanguage()
  const [activeTab, setActiveTab] = useState('chat')
  const [messages, setMessages] = useState([])
  const [inputMessage, setInputMessage] = useState('')
  const queue = useSerialQueue()
  const isLoading = queue.running
  const [showRecorder, setShowRecorder] = useState(false)
  const [selectedImage, setSelectedImage] = useState(null)
  const [imagePreview, setImagePreview] = useState(null)
  const [selectedFileInfo, setSelectedFileInfo] = useState(null) // {isPdf, name, originalSize, finalSize}
  const [preparingImage, setPreparingImage] = useState(false)
  const [imageError, setImageError] = useState(null)
  const [symptoms, setSymptoms] = useState([''])
  const [analysisResult, setAnalysisResult] = useState(null)
  const [docType, setDocType] = useState('general')
  const [extraction, setExtraction] = useState(null)
  const [extractionError, setExtractionError] = useState(null)
  const [nameMatch, setNameMatch] = useState(null)
  const [docPatientName, setDocPatientName] = useState(null)
  const [accountName, setAccountName] = useState(null)
  const [nameAck, setNameAck] = useState(false)
  const [isExtracting, setIsExtracting] = useState(false)
  const [isSavingRecord, setIsSavingRecord] = useState(false)
  const [saveResult, setSaveResult] = useState(null)
  const [drugInputs, setDrugInputs] = useState(['', ''])
  const [drugResult, setDrugResult] = useState(null)
  const [isCheckingDrugs, setIsCheckingDrugs] = useState(false)
  const [reportResult, setReportResult] = useState(null)
  // حفظ المحادثة اختياري صريح — افتراضياً لا حفظ (خصوصية)
  const [isLoggedIn] = useState(() => !!localStorage.getItem('token'))
  const [restored] = useState(() => loadChatState('assistant'))
  const [saveEnabled, setSaveEnabled] = useState(
    () => restored ? restored.saveEnabled : !!localStorage.getItem('token'))
  const [conversationId, setConversationId] = useState(restored?.conversationId || null)
  const [savedConversations, setSavedConversations] = useState([])
  const [saveNotice, setSaveNotice] = useState('')
  const [drugInfoName, setDrugInfoName] = useState('')
  const [drugInfo, setDrugInfo] = useState(null)
  const [isLoadingDrugInfo, setIsLoadingDrugInfo] = useState(false)
  const [knowledge, setKnowledge] = useState(null)
  const [isLoadingKnowledge, setIsLoadingKnowledge] = useState(false)
  const [isLoadingReport, setIsLoadingReport] = useState(false)
  const messagesEndRef = useRef(null)
  const chatSectionRef = useRef(null)
  const messagesBoxRef = useRef(null)
  const nearBottomRef = useRef(true)
  const messagesRef = useRef([])
  const authTokenRef = useRef(currentAuthToken())
  const idSeqRef = useRef(0)
  const nextId = () => Date.now() * 1000 + (++idSeqRef.current % 1000)
  const replaceMessages = (next) => { messagesRef.current = next; setMessages(next) }
  const appendMessage = (msg) => replaceMessages([...messagesRef.current, msg])
  const updateMessage = (id, patch) => replaceMessages(messagesRef.current.map(m => m.id === id ? { ...m, ...patch } : m))
  const historySnapshot = (excludeId = null) => {
    const token = currentAuthToken()
    if (token !== authTokenRef.current) {
      authTokenRef.current = token
      replaceMessages(welcomeMessages)
      setConversationId(null)
      setSaveEnabled(false)
      return []
    }
    return buildConversationHistory(messagesRef.current, { excludeId })
  }
  const historyForRequest = historySnapshot
  const fileInputRef = useRef(null)

  // رسائل ترحيبية
  const welcomeMessages = [
    {
      id: 1,
      type: 'bot',
      content: t('مرحباً بك في المساعد الطبي الذكي! أنا هنا لمساعدتك في الاستشارات الطبية الأولية.'),
      contextExclude: true,
      timestamp: new Date().toISOString()
    },
    {
      id: 2,
      type: 'bot',
      content: t('يمكنني مساعدتك في:\n• الإجابة على الأسئلة الطبية\n• تحليل الأعراض\n• فحص الصور الطبية\n• تقديم نصائح صحية\n• فحص تفاعل الأدوية\n• قراءة تقاريرك الطبية وحفظها في ملفك بعد تأكيدك'),
      contextExclude: true,
      timestamp: new Date().toISOString()
    }
  ]

  useEffect(() => {
    replaceMessages(restored?.messages || welcomeMessages)
  // welcomeMessages is an immutable initial value for this component.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // المحادثة محفوظة على الجهاز وتُستعاد بعد التحديث (طلب أحمد)،
  // وتُحفظ في الحساب افتراضياً للمسجل حتى يوقف الحفظ بنفسه.
  useEffect(() => {
    if (messages.length) {
      saveChatState('assistant', { messages, conversationId, saveEnabled })
    }
  }, [messages, conversationId, saveEnabled])

  useEffect(() => {
    const box = messagesBoxRef.current
    if (box && nearBottomRef.current) box.scrollTo({ top: box.scrollHeight, behavior: 'smooth' })
  }, [messages, isLoading])

  const startNewConversation = () => {
    messagesRef.current.forEach(m => { if (m.audioUrl) URL.revokeObjectURL(m.audioUrl) })
    replaceMessages(welcomeMessages.map(m => ({ ...m, timestamp: new Date().toISOString() })))
    setInputMessage('')
    clearChatState('assistant')
    setConversationId(null)
    setSaveEnabled(isLoggedIn)
    setSaveNotice(t('بدأت محادثة جديدة — سياق المحادثة السابقة لم يعد يُرسل للمساعد.'))
    setShowRecorder(false)
  }

  const executeText = async (msgId, text, signal, opts = {}) => {
    updateMessage(msgId, { queueStatus: 'sending' })
    try {
      const response = await fetch('/api/ai/voice-assistant', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders() },
        body: JSON.stringify({
          message: text,
          history: historySnapshot(msgId),
          ...(saveEnabled && isLoggedIn
            ? { save_conversation: true, save_consent: true, conversation_id: conversationId }
            : {}),
          ...(opts.inputSource ? { input_source: opts.inputSource } : {}),
        }), signal
      })
      const data = await readJsonSafe(response)
      if (data.conversation_id) setConversationId(data.conversation_id)
      if (saveEnabled && data.conversation_saved === false) {
        setSaveNotice(t('تعذر حفظ هذه الرسالة في سجل المحادثات.'))
      } else if (saveEnabled && data.conversation_saved) {
        loadConversations()
      }
      updateMessage(msgId, { queueStatus: 'sent' })
      const replyContent = data.code === 'ai_daily_limit'
          ? (data.error || data.message)
          : (data.response || data.error || data.message || t('عذراً، لم أتمكن من فهم سؤالك. يرجى المحاولة مرة أخرى.'))
      appendMessage({
        id: nextId(),
        type: 'bot',
        content: replyContent,
        contextContent: recordExecutionContext(data),
        contextKind: data.record_executed ? 'record_action' : undefined,
        contextExclude: !data.response,
        urgency: data.urgency_level ?? data.urgency,
        specialty: data.recommended_specialty,
        recordState: data.record_state,
        recordSections: Array.isArray(data.record_sections) ? data.record_sections : [],
        actions: Array.isArray(data.actions) ? data.actions : [],
        booking: data.booking || null,
        timestamp: new Date().toISOString()
      })
      if (data.response && !opts.inputSource) speakAssistantReply(data.response, { textReply: true })
      return data.response || ''
    } catch (error) {
      console.error('خطأ في إرسال الرسالة:', error)
      updateMessage(msgId, { queueStatus: 'sent' })
      appendMessage({
        id: nextId(),
        type: 'bot',
        content: error?.name === 'AbortError' ? t('تم إيقاف الرد.') : t('عذراً، حدث خطأ في النظام. يرجى المحاولة مرة أخرى.'),
        contextExclude: true,
        timestamp: new Date().toISOString()
      })
    }
  }

  // ضغط زر من «مساعدك الطبي الشخصي» ينزل تلقائيًا للمحادثة:
  // منطقة الرسائل لآخرها والصفحة لموضع المحادثة والإدخال ظاهر.
  const scrollToChat = () => {
    nearBottomRef.current = true
    requestAnimationFrame(() => {
      const box = messagesBoxRef.current
      if (box) box.scrollTo({ top: box.scrollHeight, behavior: 'smooth' })
      chatSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
    })
  }
  const askFromPanel = (prompt) => {
    setActiveTab('chat')
    handleSendMessage(prompt)
    scrollToChat()
    setTimeout(scrollToChat, 350)
  }

  const handleSendMessage = (preset) => {
    const text = typeof preset === 'string' ? preset : inputMessage
    if (!text.trim()) return
    const msgId = nextId()
    appendMessage({
      id: msgId,
      type: 'user',
      content: text,
      queueStatus: queue.running ? 'queued' : 'sending',
      timestamp: new Date().toISOString()
    })
    if (typeof preset !== 'string') setInputMessage('')
    queue.enqueue(msgId, signal => executeText(msgId, text, signal))
  }

  const handleKeyPress = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSendMessage()
    }
  }

  // محادثة صوتية حية (مرحلة 3): النص المفرّغ يدخل نفس طابور الشات
  // ونفس حفظ الاختيار، ويرجع نص الرد لينطقه VoiceConversation.
  const sendVoiceText = (text) => new Promise((resolve) => {
    const msgId = nextId()
    appendMessage({
      id: msgId, type: 'user', content: text,
      queueStatus: queue.running ? 'queued' : 'sending',
      timestamp: new Date().toISOString(),
    })
    queue.enqueue(msgId, async (signal) => {
      resolve(await executeText(msgId, text, signal, { inputSource: 'voice' }))
    })
  })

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
        id: nextId(),
        type: 'bot',
        content: reply,
        contextContent: recordExecutionContext(data),
        contextKind: data.record_executed ? 'record_action' : undefined,
        urgency: data.urgency ?? data.urgency_level,
        specialty: data.recommended_specialty,
        recordState: data.record_state,
        recordSections: Array.isArray(data.record_sections) ? data.record_sections : [],
        actions: Array.isArray(data.actions) ? data.actions : [],
        booking: data.booking || null,
        timestamp: new Date().toISOString()
      })
      if (transcribed) persistTurn(transcribed, reply, 'voice')
      // رسالة صوتية من المستخدم: الرد صوت ونص معاً.
      speakAssistantReply(reply)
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
      id: msgId,
      type: 'user',
      content: '',
      audioUrl: URL.createObjectURL(blob),
      audioDuration: durationSec,
      voiceBlob: blob,
      voiceMime: mimeType,
      transcribedText: null,
      voiceStatus: queue.running ? 'queued' : 'sending',
      queueStatus: queue.running ? 'queued' : 'sending',
      timestamp: new Date().toISOString()
    })
    queue.enqueue(msgId, signal => executeVoice(msgId, blob, mimeType, signal))
  }

  // اختيار ملف: ضغط الصورة في المتصفح أولاً ثم معاينة قبل التحليل
  const handleImageUpload = async (event) => {
    const file = event.target.files[0]
    event.target.value = ''
    if (!file) return
    setImageError(null)
    setPreparingImage(true)
    try {
      const prepared = await compressImage(file)
      setImagePreview(prev => {
        if (prev) URL.revokeObjectURL(prev)
        return prepared.previewUrl
      })
      setSelectedImage(prepared.file)
      setSelectedFileInfo({
        isPdf: prepared.isPdf,
        name: file.name,
        originalSize: prepared.originalSize,
        finalSize: prepared.finalSize,
      })
      setAnalysisResult(null)
    } catch (err) {
      setImageError(err?.message || t('تعذر تجهيز الملف للرفع. جرّب ملفاً آخر.'))
    } finally {
      setPreparingImage(false)
    }
  }

  const clearSelectedFile = () => {
    if (imagePreview) URL.revokeObjectURL(imagePreview)
    setSelectedImage(null)
    setImagePreview(null)
    setSelectedFileInfo(null)
    setImageError(null)
    setAnalysisResult(null)
    setExtraction(null)
    setExtractionError(null)
    setNameMatch(null)
    setSaveResult(null)
    setNameAck(false)
  }

  // أقسام المسودة المستخرجة: مسار الحفظ والحقول المطلوبة لكل قسم
  const RECORD_SECTIONS = [
    {
      key: 'lab_tests', title: 'تحاليل مخبرية', endpoint: '/api/medical-record/lab-tests',
      required: ['test_name'],
      toBody: (e) => ({
        test_name: e.test_name,
        result_value: e.value ?? null,
        unit: e.unit ?? null,
        reference_range: e.reference_range ?? null,
        test_date: e.test_date ?? null,
        lab_name: e.lab_name ?? null,
        status: e.abnormal ? 'abnormal' : 'normal',
        notes: e.notes ?? null,
      }),
    },
    {
      key: 'medications', title: 'أدوية', endpoint: '/api/medical-record/medications',
      required: ['name', 'dosage', 'frequency'],
      toBody: (e) => ({
        name: e.name,
        dosage: e.dosage,
        frequency: e.frequency,
        start_date: e.start_date ?? null,
        instructions: [e.prescribing_doctor ? `الطبيب المعالج: ${e.prescribing_doctor}` : null, e.notes ?? null].filter(Boolean).join(' — ') || null,
      }),
    },
    {
      key: 'diseases', title: 'أمراض وتشخيصات', endpoint: '/api/medical-record/diseases',
      required: ['name'],
      toBody: (e) => ({
        name: e.name,
        status: e.status ?? 'active',
        diagnosis_date: e.diagnosis_date ?? null,
        treating_doctor: e.treating_doctor ?? null,
        hospital: e.hospital ?? null,
        notes: e.notes ?? null,
      }),
    },
    {
      key: 'vaccinations', title: 'تطعيمات', endpoint: '/api/medical-record/vaccinations',
      required: ['vaccine_name'],
      toBody: (e) => ({
        vaccine_name: e.vaccine_name,
        disease_prevented: e.disease_prevented ?? null,
        dose_number: e.dose_number ?? 1,
        date_given: e.date_given ?? null,
        provider: e.provider ?? null,
        notes: e.notes ?? null,
      }),
    },
    {
      key: 'radiology', title: 'أشعة', endpoint: '/api/medical-record/radiology',
      required: ['scan_type', 'body_part'],
      toBody: (e) => ({
        scan_type: e.scan_type,
        body_part: e.body_part,
        scan_date: e.scan_date ?? null,
        facility: e.facility ?? null,
        findings: e.findings ?? null,
        impression: e.impression ?? null,
        recommendation: e.recommendation ?? null,
        notes: e.notes ?? null,
      }),
    },
    {
      key: 'allergies', title: 'حساسية', endpoint: '/api/medical-record/allergies',
      required: ['allergen'],
      toBody: (e) => ({
        allergen: e.allergen,
        severity: e.severity ?? null,
        reaction: e.reaction ?? null,
        notes: e.notes ?? null,
      }),
    },
  ]

  const extractionEntries = extraction
    ? RECORD_SECTIONS.flatMap((section) => (extraction[section.key] || []).map((entry) => ({ section, entry })))
    : []
  const extractionSavable = extractionEntries.filter(({ section, entry }) =>
    section.required.every((f) => entry[f]))
  // اختلاف الاسم أو غيابه على التقرير يتطلب إقراراً صريحاً قبل الحفظ
  const nameCheckNeedsAck = nameMatch === false || nameMatch === null
  const canSaveRecord = extractionSavable.length > 0 && (!nameCheckNeedsAck || nameAck) && !isSavingRecord

  const extractionEntryText = (key, entry) => {
    switch (key) {
      case 'lab_tests':
        return `${entry.test_name}: ${entry.value ?? '—'}${entry.unit ? ` ${entry.unit}` : ''}${entry.reference_range ? ` (${t('المعدل:')} ${entry.reference_range})` : ''}${entry.test_date ? ` — ${entry.test_date}` : ''}${entry.abnormal ? ` ⚠ ${t('خارج المعدل')}` : ''}`
      case 'medications':
        return `${entry.name} — ${entry.dosage ?? '—'} — ${entry.frequency ?? '—'}${entry.start_date ? ` — ${t('من')} ${entry.start_date}` : ''}`
      case 'diseases':
        return `${entry.name}${entry.status ? ` (${entry.status})` : ''}${entry.diagnosis_date ? ` — ${entry.diagnosis_date}` : ''}`
      case 'vaccinations':
        return `${entry.vaccine_name}${entry.date_given ? ` — ${entry.date_given}` : ''}`
      case 'radiology':
        return `${entry.scan_type} — ${entry.body_part}${entry.scan_date ? ` — ${entry.scan_date}` : ''}${entry.impression ? ` — ${entry.impression}` : ''}`
      case 'allergies':
        return `${entry.allergen}${entry.severity ? ` (${entry.severity})` : ''}${entry.reaction ? ` — ${entry.reaction}` : ''}`
      default:
        return JSON.stringify(entry)
    }
  }

  // استخراج مسودة منظمة من المستند — لا يحفظ شيئاً، للمراجعة فقط
  const handleExtractRecord = async (file) => {
    if (!file) return
    setIsExtracting(true)
    setExtraction(null)
    setExtractionError(null)
    setNameMatch(null)
    setDocPatientName(null)
    setAccountName(null)
    setNameAck(false)
    setSaveResult(null)
    const formData = new FormData()
    formData.append('file', file)
    formData.append('doc_type', docType)
    try {
      const response = await fetch('/api/ai/extract-record', {
        method: 'POST',
        headers: authHeaders(),
        body: formData
      })
      const data = await readJsonSafe(response)
      if (response.ok && data.success && data.extraction) {
        setExtraction(data.extraction)
        setNameMatch(data.name_match ?? null)
        setDocPatientName(data.patient_name_on_document ?? null)
        setAccountName(data.account_name ?? null)
      } else {
        setExtractionError(serverErrorText(t, response, data, 'تعذر استخراج البيانات من المستند'))
      }
    } catch (error) {
      console.error('خطأ في استخراج البيانات:', error)
      setExtractionError(t('حدث خطأ في استخراج البيانات'))
    } finally {
      setIsExtracting(false)
    }
  }

  // الحفظ يتم فقط بضغطة تأكيد صريحة من المريض — عنصراً عنصراً
  const handleConfirmSaveRecord = async () => {
    if (!canSaveRecord) return
    setIsSavingRecord(true)
    let saved = 0
    let skipped = 0
    let failed = 0
    for (const { section, entry } of extractionEntries) {
      if (!section.required.every((f) => entry[f])) {
        skipped += 1
        continue
      }
      try {
        const res = await fetch(section.endpoint, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            ...authHeaders()
          },
          body: JSON.stringify(section.toBody(entry))
        })
        if (res.ok) saved += 1
        else failed += 1
      } catch {
        failed += 1
      }
    }
    setIsSavingRecord(false)
    setSaveResult({ saved, skipped, failed })
    // مسح المسودة بعد الحفظ حتى لا تُرسل مرتين
    setExtraction(null)
    setNameAck(false)
  }

  const executeImageAnalysis = async (file, isPdf, type, signal) => {
    const selectedImage = file
    const docType = type
    const formData = new FormData()
    // PDF يروح لمسار المستندات، والصورة لمسار تحليل الصور — الاثنان يقبلان الضيف
    if (isPdf) {
      formData.append('file', selectedImage)
      formData.append('doc_type', docType)
    } else {
      formData.append('image', selectedImage)
      formData.append('image_type', docType)
    }
    formData.append('history', JSON.stringify(historyForRequest()))

    try {
      const response = await fetch(isPdf ? '/api/ai/analyze-document' : '/api/ai/analyze-image', {
        method: 'POST',
        headers: authHeaders(),
        body: formData, signal
      })

      const data = await readJsonSafe(response)
      const analysis = data.analysis || data.response || data.message
      if (response.ok && data.success !== false && analysis) {
        setAnalysisResult({
          success: true,
          analysis,
          urgency_level: data.urgency_level ?? data.urgency,
          recommendations: data.recommendations,
        })
        const attachmentLabel = {
          lab: 'تحليل مخبري', radiology: 'أشعة',
          prescription: 'وصفة طبية', general: 'تقرير طبي',
        }[docType] || 'مستند طبي'
        const attachmentText = `📎 رفع ${attachmentLabel}: ${selectedFileInfo?.name || ''}`.trim()
        replaceMessages([...messagesRef.current,
          {
            id: nextId(), type: 'user', content: attachmentText,
            contextKind: 'attachment', contextLabel: attachmentLabel,
            timestamp: new Date().toISOString(),
          },
          {
            id: nextId(), type: 'bot', content: analysis,
            contextKind: 'attachment_analysis', contextLabel: attachmentLabel,
            urgency: data.urgency_level ?? data.urgency,
            timestamp: new Date().toISOString(),
          },
        ])
        persistTurn(attachmentText, analysis)
        // استخراج مسودة منظمة لمراجعة المريض وحفظها في ملفه —
        // للمسجلين فقط (الضيف لا ملف له، ولا نعرض له خطأ استخراج)
        if (!isPdf && localStorage.getItem('token')) {
          handleExtractRecord(selectedImage)
        }
      } else {
        setAnalysisResult({
          success: false,
          error: serverErrorText(t, response, data, 'عذراً، لم أتمكن من تحليل الملف. حاول مرة أخرى.'),
        })
      }
    } catch (error) {
      console.error('خطأ في تحليل الصورة:', error)
      setAnalysisResult({
        success: false,
        error: error?.name === 'AbortError' ? t('تم إيقاف الرد.') : t('حدث خطأ في الاتصال أثناء التحليل — تأكد من الإنترنت وحاول مرة أخرى.'),
      })
    }
  }

  const handleImageAnalysis = () => {
    if (!selectedImage) return
    const jobId = `image-${nextId()}`
    queue.enqueue(jobId, signal => executeImageAnalysis(selectedImage, selectedFileInfo?.isPdf, docType, signal))
  }

  const handleSymptomChange = (index, value) => {
    const newSymptoms = [...symptoms]
    newSymptoms[index] = value
    setSymptoms(newSymptoms)
  }

  const addSymptom = () => {
    setSymptoms([...symptoms, ''])
  }

  const removeSymptom = (index) => {
    if (symptoms.length > 1) {
      const newSymptoms = symptoms.filter((_, i) => i !== index)
      setSymptoms(newSymptoms)
    }
  }

  const executeSymptomCheck = async (validSymptoms, signal) => {

    try {
      const response = await fetch('/api/ai/symptom-checker', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...authHeaders()
        },
        body: JSON.stringify({
          symptoms: validSymptoms
        }), signal
      })

      const data = await readJsonSafe(response)
      if (response.ok && data.success !== false) {
        setAnalysisResult(data)
        const symptomText = `الأعراض:\n${validSymptoms.map(s => `• ${s}`).join('\n')}`
        const symptomReply = data.analysis || data.response || data.message || ''
        if (symptomReply) {
          replaceMessages([...messagesRef.current,
            {
              id: nextId(), type: 'user', content: symptomText,
              contextKind: 'symptom', timestamp: new Date().toISOString(),
            },
            {
              id: nextId(), type: 'bot', content: symptomReply,
              urgency: data.urgency_assessment ?? data.urgency_level,
              timestamp: new Date().toISOString(),
            },
          ])
          persistTurn(symptomText, symptomReply)
        }
      } else {
        setAnalysisResult({
          success: false,
          error: serverErrorText(t, response, data, 'عذراً، لم أتمكن من فحص الأعراض. حاول مرة أخرى.'),
        })
      }
    } catch (error) {
      console.error('خطأ في فحص الأعراض:', error)
      setAnalysisResult({
        success: false,
        error: error?.name === 'AbortError' ? t('تم إيقاف الرد.') : t('حدث خطأ في الاتصال أثناء الفحص — تأكد من الإنترنت وحاول مرة أخرى.'),
      })
    }
  }

  const handleSymptomCheck = () => {
    const validSymptoms = symptoms.filter(s => s.trim())
    if (validSymptoms.length === 0) return
    queue.enqueue(`symptoms-${nextId()}`, signal => executeSymptomCheck(validSymptoms, signal))
  }

  // ── سجل المحادثات: حفظ اختياري صريح لمسجل فقط ──
  const loadConversations = async () => {
    if (!isLoggedIn) return
    try {
      const response = await fetch('/api/ai/conversations?kind=chat', { headers: authHeaders() })
      const data = await readJsonSafe(response)
      if (response.ok && data.success) setSavedConversations(data.conversations || [])
    } catch { /* القائمة اختيارية — لا تعطل المحادثة */ }
  }

  useEffect(() => { loadConversations() }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const persistTurn = async (userText, botText, source = 'text') => {
    if (!saveEnabled || !isLoggedIn || !userText?.trim() || !botText?.trim()) return
    const pair = [
      { role: 'user', content: userText, source },
      { role: 'assistant', content: botText, source },
    ]
    try {
      if (conversationId) {
        await fetch(`/api/ai/conversations/${conversationId}/messages`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', ...authHeaders() },
          body: JSON.stringify({ messages: pair }),
        })
      } else {
        const response = await fetch('/api/ai/conversations', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', ...authHeaders() },
          body: JSON.stringify({ messages: pair, kind: 'chat', save_consent: true }),
        })
        const data = await readJsonSafe(response)
        if (data.conversation?.id) setConversationId(data.conversation.id)
      }
      loadConversations()
    } catch { setSaveNotice(t('تعذر حفظ هذه الرسالة في سجل المحادثات.')) }
  }

  const toggleSave = async () => {
    setSaveNotice('')
    if (saveEnabled) {
      setSaveEnabled(false)
      setSaveNotice(t('أُوقف حفظ المحادثة — ما حُفظ من قبل يبقى في سجلك ويمكنك حذفه.'))
      return
    }
    if (!isLoggedIn) {
      setSaveNotice(t('سجّل دخولك أولاً لحفظ المحادثة — محادثات الضيوف لا تُحفظ.'))
      return
    }
    setSaveEnabled(true)
    if (conversationId) return
    const existing = buildConversationHistory(messagesRef.current)
    if (!existing.length) {
      setSaveNotice(t('سيُحفظ ما تكتبه من الآن في سجل محادثاتك.'))
      return
    }
    try {
      const response = await fetch('/api/ai/conversations', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders() },
        body: JSON.stringify({ messages: existing, kind: 'chat', save_consent: true }),
      })
      const data = await readJsonSafe(response)
      if (!response.ok || !data.success) throw new Error(data.error || 'تعذر حفظ المحادثة')
      setConversationId(data.conversation.id)
      setSaveNotice(t('حُفظت المحادثة الحالية، وسيُحفظ ما يليها حتى توقف الحفظ.'))
      loadConversations()
    } catch (err) {
      setSaveEnabled(false)
      setSaveNotice(err.message)
    }
  }

  const openConversation = async (id) => {
    try {
      const response = await fetch(`/api/ai/conversations/${id}`, { headers: authHeaders() })
      const data = await readJsonSafe(response)
      if (!response.ok || !data.success) throw new Error(data.error || 'تعذر فتح المحادثة')
      replaceMessages((data.messages || []).map(m => ({
        id: m.id,
        type: m.role === 'user' ? 'user' : 'bot',
        content: m.content,
        timestamp: m.created_at || new Date().toISOString(),
      })))
      setConversationId(id)
      setSaveEnabled(true)
      setSaveNotice(t('فتحت محادثة محفوظة — ما تضيفه إليها سيُحفظ أيضاً.'))
      setActiveTab('chat')
    } catch (err) { setSaveNotice(err.message) }
  }

  const deleteConversation = async (id) => {
    try {
      const response = await fetch(`/api/ai/conversations/${id}`, {
        method: 'DELETE', headers: authHeaders(),
      })
      if (!response.ok) throw new Error('تعذر حذف المحادثة')
      if (conversationId === id) { setConversationId(null); setSaveEnabled(false) }
      loadConversations()
    } catch (err) { setSaveNotice(err.message) }
  }

  // ── معلومات دواء من FDA DailyMed/openFDA ──
  const handleDrugInfo = async () => {
    const name = drugInfoName.trim()
    if (!name) return
    setIsLoadingDrugInfo(true); setDrugInfo(null)
    try {
      const response = await fetch(`/api/ai/drug-info?name=${encodeURIComponent(name)}`, {
        headers: authHeaders(),
      })
      const data = await readJsonSafe(response)
      if (!response.ok || !data.success) {
        setDrugInfo({ success: false, error: serverErrorText(t, response, data, 'تعذر جلب معلومات الدواء حالياً.') })
      } else {
        setDrugInfo(data)
      }
    } catch {
      setDrugInfo({ success: false, error: t('حدث خطأ في الاتصال — تأكد من الإنترنت وحاول مرة أخرى.') })
    } finally { setIsLoadingDrugInfo(false) }
  }

  // ── مصادر المعرفة الموثقة ──
  const loadKnowledge = async () => {
    if (knowledge || isLoadingKnowledge) return
    setIsLoadingKnowledge(true)
    try {
      const response = await fetch('/api/ai/knowledge-sources', { headers: authHeaders() })
      const data = await readJsonSafe(response)
      if (response.ok && data.success) setKnowledge(data)
    } catch { /* تبقى الرسالة الصريحة عند غياب البيانات */ }
    finally { setIsLoadingKnowledge(false) }
  }

  // ── فحص تفاعلات الأدوية: يستدعي endpoint المراجعة الأولية فعلياً ──
  const handleDrugCheck = async () => {
    const medications = drugInputs.map(d => d.trim()).filter(Boolean)
    if (medications.length === 0) return
    setIsCheckingDrugs(true)
    setDrugResult(null)
    try {
      const response = await fetch('/api/ai/drug-interaction', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders() },
        body: JSON.stringify({ medications })
      })
      const data = await readJsonSafe(response)
      if (response.ok && data.success && data.analysis) {
        setDrugResult({ success: true, analysis: data.analysis, disclaimer: data.disclaimer, complete: data.complete !== false })
      } else {
        setDrugResult({ success: false, error: serverErrorText(t, response, data, 'تعذر فحص تفاعلات الأدوية حالياً. حاول مرة أخرى.') })
      }
    } catch {
      setDrugResult({ success: false, error: t('حدث خطأ في الاتصال أثناء الفحص — تأكد من الإنترنت وحاول مرة أخرى.') })
    } finally {
      setIsCheckingDrugs(false)
    }
  }

  // ── التقرير الصحي الشامل من endpoint health-report ──
  const handleHealthReport = async () => {
    setIsLoadingReport(true)
    setReportResult(null)
    try {
      const response = await fetch('/api/ai/health-report', { headers: authHeaders() })
      const data = await readJsonSafe(response)
      if (response.ok && data.success && data.report) {
        setReportResult({ success: true, report: data.report })
      } else if (response.status === 401) {
        setReportResult({ success: false, error: t('سجّل دخولك أولاً لإنشاء تقريرك الصحي من ملفك الطبي.') })
      } else {
        setReportResult({ success: false, error: serverErrorText(t, response, data, 'تعذر إنشاء التقرير حالياً. حاول مرة أخرى.') })
      }
    } catch {
      setReportResult({ success: false, error: t('حدث خطأ في الاتصال أثناء إنشاء التقرير — تأكد من الإنترنت وحاول مرة أخرى.') })
    } finally {
      setIsLoadingReport(false)
    }
  }

  const getUrgencyColor = (urgency) => {
    switch (urgency) {
      case 'عاجل': return 'text-red-600 bg-red-100'
      case 'متوسط': return 'text-yellow-600 bg-yellow-100'
      default: return 'text-green-600 bg-green-100'
    }
  }

  return (
    <div className="min-h-screen bg-gray-50 py-8">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        {/* الرأس */}
        <div className="text-center mb-12">
          <div className="flex justify-center mb-4">
            <div className="bg-blue-100 p-4 rounded-full">
              <Bot className="h-12 w-12 text-blue-600" />
            </div>
          </div>
          <h1 className="text-4xl font-bold text-gray-900 mb-4">
            {t('المساعد الطبي الذكي')}
          </h1>
          <p className="text-xl text-gray-600 max-w-3xl mx-auto">
            {t('مساعد ذكي متطور لتقديم الاستشارات الطبية الأولية وتحليل الصور الطبية')}
          </p>
        </div>

        <PersonalAssistantPanel onAsk={askFromPanel} />

        {/* التبويبات */}
        <div className="bg-white rounded-xl shadow-sm border border-gray-100 mb-8">
          <div className="border-b border-gray-200">
            <nav className="flex space-x-8 rtl:space-x-reverse px-6">
              <button
                onClick={() => setActiveTab('chat')}
                className={`py-4 px-2 border-b-2 font-medium text-sm ${
                  activeTab === 'chat'
                    ? 'border-blue-500 text-blue-600'
                    : 'border-transparent text-gray-500 hover:text-gray-700'
                }`}
              >
                <Bot className="h-4 w-4 inline ml-2" />
                {t('المحادثة الذكية')}
              </button>
              <button
                onClick={() => setActiveTab('image')}
                className={`py-4 px-2 border-b-2 font-medium text-sm ${
                  activeTab === 'image'
                    ? 'border-blue-500 text-blue-600'
                    : 'border-transparent text-gray-500 hover:text-gray-700'
                }`}
              >
                <ImageIcon className="h-4 w-4 inline ml-2" />
                {t('تحليل الصور')}
              </button>
              <button
                onClick={() => setActiveTab('symptoms')}
                className={`py-4 px-2 border-b-2 font-medium text-sm ${
                  activeTab === 'symptoms'
                    ? 'border-blue-500 text-blue-600'
                    : 'border-transparent text-gray-500 hover:text-gray-700'
                }`}
              >
                <Stethoscope className="h-4 w-4 inline ml-2" />
                {t('فحص الأعراض')}
              </button>
              <button
                onClick={() => setActiveTab('drugs')}
                className={`py-4 px-2 border-b-2 font-medium text-sm ${
                  activeTab === 'drugs'
                    ? 'border-blue-500 text-blue-600'
                    : 'border-transparent text-gray-500 hover:text-gray-700'
                }`}
              >
                <Pill className="h-4 w-4 inline ml-2" />
                {t('فحص الأدوية')}
              </button>
              <button
                onClick={() => { setActiveTab('sources'); loadKnowledge() }}
                className={`py-4 px-2 border-b-2 font-medium text-sm ${
                  activeTab === 'sources'
                    ? 'border-blue-500 text-blue-600'
                    : 'border-transparent text-gray-500 hover:text-gray-700'
                }`}
              >
                <BookOpen className="h-4 w-4 inline ml-2" />
                {t('مصادر المعرفة')}
              </button>
            </nav>
          </div>

          <div className="p-6">
            {/* تبويب المحادثة */}
            {activeTab === 'chat' && (
              <div ref={chatSectionRef} className="space-y-6 scroll-mb-28">
                {/* منطقة الرسائل */}
                <p className="bg-amber-50 text-amber-800 text-xs px-3 py-2 rounded-lg mb-2" role="note">{t('مساعد معلوماتي، مش بديل عن استشارة دكتور. في الطوارئ اتصل بـ 123.')}</p>
                <div className="flex flex-wrap items-center gap-3 rounded-lg border border-gray-200 bg-white px-3 py-2">
                  <button
                    type="button"
                    onClick={toggleSave}
                    aria-pressed={saveEnabled}
                    className={`inline-flex min-h-11 items-center gap-2 rounded-lg px-3 py-2 text-sm font-semibold ${saveEnabled ? 'bg-emerald-600 text-white' : 'bg-gray-100 text-gray-700 hover:bg-gray-200'}`}
                  >
                    <Save className="h-4 w-4" />
                    {saveEnabled ? t('الحفظ مفعّل — اضغط للإيقاف') : t('حفظ المحادثة')}
                  </button>
                  <button
                    type="button"
                    onClick={startNewConversation}
                    disabled={isLoading}
                    className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-gray-100 px-3 py-2 text-sm font-semibold text-gray-700 hover:bg-gray-200 disabled:opacity-40"
                  >
                    <RotateCcw className="h-4 w-4" />
                    {t('محادثة جديدة')}
                  </button>
                  <span className="text-xs text-gray-500">{t('افتراضياً لا تُحفظ المحادثة. الحفظ باختيارك ولمسجل فقط، نصاً بلا تسجيل صوتي خام، ويمكنك حذف سجلك من إعدادات الحساب ← الخصوصية وإدارة البيانات.')}</span>
                  {saveNotice && <span className="w-full text-xs font-medium text-blue-700" role="status">{t(saveNotice)}</span>}
                </div>
                <VoiceConversation onSend={sendVoiceText} accent="blue" />
                {isLoggedIn && savedConversations.length > 0 && (
                  <div className="rounded-lg border border-gray-200 bg-white p-3">
                    <h3 className="mb-2 text-sm font-bold text-gray-800">{t('محادثاتي المحفوظة')}</h3>
                    <ul className="divide-y divide-gray-100">
                      {savedConversations.map(conversation => (
                        <li key={conversation.id} className="flex items-center gap-2 py-2">
                          <button type="button" onClick={() => openConversation(conversation.id)} className="min-h-11 flex-1 text-right">
                            <span className="block truncate text-sm font-medium text-gray-800">{conversation.title || t('محادثة محفوظة')}</span>
                            <span className="text-xs text-gray-400">{conversation.message_count} {t('رسالة')}</span>
                          </button>
                          <button type="button" onClick={() => deleteConversation(conversation.id)} aria-label={t('حذف المحادثة')} className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg text-rose-600 hover:bg-rose-50">
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              <div
                ref={messagesBoxRef}
                onScroll={(e) => {
                  const el = e.currentTarget
                  nearBottomRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80
                }}
                className="bg-gray-50 rounded-lg p-4 h-96 overflow-y-auto">
                  <div className="space-y-4">
                    {messages.map((message) => (
                      <div
                        key={message.id}
                        className={`flex ${message.type === 'user' ? 'justify-end' : 'justify-start'}`}
                      >
                        <div
                          className={`max-w-xs lg:max-w-md px-4 py-2 rounded-lg ${
                            message.type === 'user'
                              ? 'bg-blue-600 text-white'
                              : 'bg-white text-gray-800 border border-gray-200'
                          }`}
                        >
                          <div className="whitespace-pre-wrap">{message.type === 'bot' ? t(message.content) : (message.audioUrl ? '' : message.content)}</div>
                          {message.type === 'bot' && message.content && (
                            <div><SpeakReplyButton text={message.content} /></div>
                          )}
                          {message.audioUrl && (
                            <div>
                              <p className="text-xs opacity-80">{t('🎙️ رسالة صوتية')} · <span dir="ltr">{formatDuration(message.audioDuration)}</span></p>
                              <VoicePlayer src={message.audioUrl} durationSec={message.audioDuration} className="mt-1 w-full max-w-[260px]" />
                              {message.transcribedText && <p className="mt-1 whitespace-pre-wrap">{message.transcribedText}</p>}
                              {message.voiceStatus === 'queued' && <p className="mt-1 text-xs opacity-80">{t('في الانتظار — سيُرسل بعد الرد الحالي')}</p>}
                              {message.voiceStatus === 'sending' && <p className="mt-1 text-xs opacity-80">{t('جاري إرسال الصوت وتفريغه...')}</p>}
                              {message.voiceStatus === 'failed' && (
                                <div className="mt-1">
                                  <p className="text-xs text-red-100">{message.voiceError}</p>
                                  <button
                                    onClick={() => uploadVoice(message.id, message.voiceBlob, message.voiceMime)}
                                    className="mt-1.5 inline-flex items-center gap-1 rounded-lg bg-white/20 px-2.5 py-1 text-xs font-semibold text-white hover:bg-white/30 disabled:opacity-40"
                                  >
                                    <RotateCcw className="h-3.5 w-3.5" /> {t('إعادة المحاولة')}
                                  </button>
                                </div>
                              )}
                            </div>
                          )}
                          {message.urgency && (
                            <div className={`mt-2 px-2 py-1 text-xs rounded-full inline-block ${getUrgencyColor(message.urgency)}`}>
                              {t(message.urgency)}
                            </div>
                          )}
                          {message.booking && (
                            <AssistantBooking booking={message.booking}
                              onUpdate={patch => updateMessage(message.id, patch)} />
                          )}
                          <RecordBadge state={message.recordState} sections={message.recordSections} />
                          {(message.actions || []).map(action => (
                            <Link key={action.key} to={action.path} className="mt-2 me-2 inline-block rounded-lg bg-blue-600 px-3 py-1.5 text-sm font-semibold text-white">
                              {t(action.label)}
                            </Link>
                          ))}
                          <div className="text-xs opacity-70 mt-1">
                            {new Date(message.timestamp).toLocaleTimeString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn')}
                            {message.queueStatus === 'queued' && <span className="ms-2 font-semibold">{t('في الانتظار')}</span>}
                          </div>
                        </div>
                      </div>
                    ))}
                    {isLoading && (
                      <div className="flex justify-start">
                        <div className="bg-white text-gray-800 border border-gray-200 px-4 py-2 rounded-lg">
                          <div className="flex items-center space-x-2 rtl:space-x-reverse">
                            <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-blue-600"></div>
                            <span>{t('المساعد بيكتب...')}</span>
                            <button type="button" onClick={() => queue.cancelCurrent()} className="inline-flex items-center gap-1 rounded-lg border border-red-200 px-2 py-1 text-xs font-semibold text-red-600 hover:bg-red-50">
                              <Square className="h-3 w-3" /> {t('إيقاف الرد')}
                            </button>
                          </div>
                        </div>
                      </div>
                    )}
                    <div ref={messagesEndRef} />
                  </div>
                </div>

                {/* منطقة الإدخال */}
                {showRecorder && (
                  <VoiceRecorder
                    autoStart
                    onSend={handleSendVoice}
                    onCancel={() => setShowRecorder(false)}
                  />
                )}
                {!showRecorder && (
                <div className="flex space-x-2 rtl:space-x-reverse">
                  <div className="flex-1">
                    <Input
                      value={inputMessage}
                      onChange={(e) => setInputMessage(e.target.value)}
                      onKeyPress={handleKeyPress}
                      placeholder={t('اكتب سؤالك الطبي هنا...')}
                      />
                  </div>
                  <Button
                    onClick={() => setShowRecorder(v => !v)}
                    variant="outline"
                    className={showRecorder ? 'bg-red-100 text-red-600' : ''}
                    title={t('تسجيل رسالة صوتية')}
                  >
                    <Mic className="h-4 w-4" />
                  </Button>
                  <Button
                    onClick={handleSendMessage}
                    disabled={!inputMessage.trim()}
                    className="bg-blue-600 hover:bg-blue-700"
                  >
                    <Send className="h-4 w-4" />
                  </Button>
                </div>
                )}

                {/* نصائح سريعة */}
                <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
                  {[
                    'ما هي أعراض الإنفلونزا؟',
                    'نصائح للنوم الصحي',
                    'كيف أتعامل مع الصداع؟',
                    'أطعمة مفيدة للقلب'
                  ].map((tip, index) => (
                    <button
                      key={index}
                      onClick={() => setInputMessage(tip)}
                      className="text-sm bg-gray-100 hover:bg-gray-200 text-gray-700 px-3 py-2 rounded-lg transition-colors"
                    >
                      {t(tip)}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* تبويب تحليل الصور */}
            {activeTab === 'image' && (
              <div className="space-y-6">
                <div className="text-center">
                  <h3 className="text-lg font-semibold text-gray-900 mb-4">
                    {t('تحليل الصور الطبية بالذكاء الاصطناعي')}
                  </h3>
                  <p className="text-gray-600 mb-6">
                    {t('ارفع صورة طبية أو ملف PDF (أشعة، تحاليل، إلخ) للحصول على تحليل أولي')}
                  </p>
                </div>

                {/* منطقة رفع الصورة */}
                {preparingImage && (
                  <div className="rounded-lg border border-gray-200 bg-gray-50 px-4 py-3 text-sm text-gray-600">
                    {t('جاري تجهيز الملف وضغط الصورة إن لزم...')}
                  </div>
                )}
                {imageError && (
                  <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700" role="alert">
                    <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                    <span className="flex-1">{imageError}</span>
                    <button onClick={() => setImageError(null)} className="shrink-0 text-red-400 hover:text-red-600" aria-label={t('إغلاق')}>
                      <X className="h-4 w-4" />
                    </button>
                  </div>
                )}
                <div className="border-2 border-dashed border-gray-300 rounded-lg p-8 text-center">
                  {selectedImage ? (
                    <div className="space-y-4">
                      {imagePreview ? (
                        <img
                          src={imagePreview}
                          alt={t('معاينة الصورة')}
                          className="max-w-full max-h-64 mx-auto rounded-lg"
                        />
                      ) : (
                        <div className="flex flex-col items-center gap-2">
                          <FileText className="h-16 w-16 text-red-500" />
                          <p className="max-w-full truncate text-sm font-medium text-gray-800">{selectedFileInfo?.name}</p>
                        </div>
                      )}
                      {selectedFileInfo && (
                        <p className="text-xs text-gray-500">
{formatFileSize(selectedFileInfo.finalSize)}
                        </p>
                      )}
                      <div className="flex justify-center items-center gap-2">
                        <label className="text-sm text-gray-600">{t('نوع المستند:')}</label>
                        <select
                          value={docType}
                          onChange={(e) => setDocType(e.target.value)}
                          className="border border-gray-300 rounded-lg px-3 py-1.5 text-sm bg-white"
                        >
                          <option value="general">{t('مستند عام')}</option>
                          <option value="lab">{t('نتيجة تحاليل')}</option>
                          <option value="radiology">{t('تقرير أشعة')}</option>
                          <option value="prescription">{t('وصفة / روشتة')}</option>
                        </select>
                      </div>
                      <div className="flex justify-center space-x-2 rtl:space-x-reverse">
                        <Button
                          onClick={handleImageAnalysis}
                                className="bg-blue-600 hover:bg-blue-700"
                        >
                          {queue.queuedIds.some(id => String(id).startsWith('image-')) ? t('في الانتظار') : isLoading ? t('جاري التحليل...') : (selectedFileInfo?.isPdf ? t('تحليل الملف') : t('تحليل الصورة'))}
                        </Button>
                        <Button
                          onClick={clearSelectedFile}
                          variant="outline"
                        >
                          <X className="h-4 w-4 ml-1" />
                          {t('إزالة')}
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <div className="space-y-4">
                      <Camera className="h-16 w-16 text-gray-400 mx-auto" />
                      <div>
                        <Button
                          onClick={() => fileInputRef.current?.click()}
                          className="bg-blue-600 hover:bg-blue-700"
                        >
                          <Upload className="h-4 w-4 ml-2" />
                          {t('اختر صورة أو ملف PDF')}
                        </Button>
                        <input
                          ref={fileInputRef}
                          type="file"
                          accept="image/*,.pdf,.heic,.heif"
                          onChange={handleImageUpload}
                          className="hidden"
                        />
                      </div>
                      <p className="text-sm text-gray-500">
                        {t('صور JPG/PNG أو PDF — الصور الكبيرة تُضغط تلقائياً قبل الرفع، وPDF حتى 4 ميجابايت')}
                      </p>
                    </div>
                  )}
                </div>

                {/* نتائج التحليل */}
                {analysisResult && (
                  <div className="bg-blue-50 border border-blue-200 rounded-lg p-6">
                    <h4 className="font-semibold text-blue-800 mb-4 flex items-center">
                      <Brain className="h-5 w-5 ml-2" />
                      {t('نتائج التحليل')}
                    </h4>
                    <div className="space-y-4">
                      {analysisResult.success ? (
                        <>
                          <div className="bg-white p-4 rounded-lg">
                            <h5 className="font-medium mb-2">{t('التحليل:')}</h5>
                            <p className="text-gray-700 whitespace-pre-wrap">
                              {analysisResult.analysis}
                            </p>
                          </div>
                          {analysisResult.urgency_level && (
                            <div className={`px-3 py-2 rounded-lg ${getUrgencyColor(analysisResult.urgency_level)}`}>
                              {t('مستوى الإلحاح: {level}', { level: t(analysisResult.urgency_level) })}
                            </div>
                          )}
                          {analysisResult.recommendations && (
                            <div className="bg-white p-4 rounded-lg">
                              <h5 className="font-medium mb-2">{t('التوصيات:')}</h5>
                              <ul className="list-disc list-inside space-y-1">
                                {analysisResult.recommendations.map((rec, index) => (
                                  <li key={index} className="text-gray-700">{rec}</li>
                                ))}
                              </ul>
                            </div>
                          )}
                        </>
                      ) : (
                        <div className="text-red-600">
                          <p>{t('خطأ في التحليل:')} {t(analysisResult.error || analysisResult.message || 'حدث خطأ غير معروف')}</p>
                          {selectedImage && (
                            <Button
                              onClick={handleImageAnalysis}
                                        variant="outline"
                              className="mt-3"
                            >
                              <RotateCcw className="h-4 w-4 ml-1" />
                              {t('إعادة المحاولة')}
                            </Button>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {/* استخراج بيانات للملف الطبي */}
                {isExtracting && (
                  <div className="bg-white border border-gray-200 rounded-lg p-4 flex items-center">
                    <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-blue-600 ml-2"></div>
                    <span className="text-gray-700">{t('جاري استخراج البيانات من المستند...')}</span>
                  </div>
                )}

                {extractionError && (
                  <div className="bg-red-50 border border-red-200 rounded-lg p-4 text-red-700">
                    {t('تعذر استخراج البيانات:')} {t(extractionError)}
                  </div>
                )}

                {extraction && extractionEntries.length === 0 && (
                  <div className="bg-gray-50 border border-gray-200 rounded-lg p-4 text-gray-700">
                    {t('لم أجد بيانات قابلة للحفظ في هذا المستند.')}
                  </div>
                )}

                {extraction && extractionEntries.length > 0 && (
                  <div className="bg-emerald-50 border border-emerald-200 rounded-lg p-6">
                    <h4 className="font-semibold text-emerald-800 mb-2 flex items-center">
                      <FileCheck className="h-5 w-5 ml-2" />
                      {t('بيانات مستخرجة من المستند — للمراجعة قبل الحفظ')}
                    </h4>
                    <p className="font-bold text-gray-900 mb-1">{t('تحب تضيف البيانات دي لملفك الطبي؟')}</p>
                    <p className="text-sm text-gray-600 mb-4">
                      {t('لن يُحفظ أي شيء إلا بعد تأكيدك — راجع البيانات أولاً.')}
                    </p>

                    {nameMatch === true && (
                      <div className="bg-green-100 border border-green-200 rounded-lg px-3 py-2 text-sm text-green-800 mb-4">
                        {t('✓ الاسم على التقرير يطابق اسمك في الملف{name}', { name: accountName ? ` (${accountName})` : '' })}
                      </div>
                    )}
                    {nameMatch === false && (
                      <div className="bg-red-50 border border-red-300 rounded-lg p-4 mb-4">
                        <p className="font-bold text-red-800 flex items-center">
                          <ShieldAlert className="h-5 w-5 ml-2" />
                          {t('تنبيه: الاسم على التقرير مختلف عن اسمك في الملف')}
                        </p>
                        <p className="text-sm text-red-700 mt-1">
                          {t('الاسم على التقرير: {docName} — اسمك في الملف: {accountName}', { docName: docPatientName, accountName })}
                        </p>
                        <label className="flex items-center gap-2 mt-3 text-sm font-medium text-gray-800 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={nameAck}
                            onChange={(e) => setNameAck(e.target.checked)}
                          />
                          {t('التقرير ده بتاعي رغم اختلاف الاسم')}
                        </label>
                      </div>
                    )}
                    {nameMatch === null && (
                      <div className="bg-yellow-50 border border-yellow-300 rounded-lg p-4 mb-4">
                        <p className="font-bold text-yellow-800">
                          {t('مفيش اسم على التقرير — تأكد إنه بتاعك قبل الحفظ')}
                        </p>
                        <label className="flex items-center gap-2 mt-3 text-sm font-medium text-gray-800 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={nameAck}
                            onChange={(e) => setNameAck(e.target.checked)}
                          />
                          {t('أأكد إن التقرير ده بتاعي')}
                        </label>
                      </div>
                    )}

                    <div className="space-y-4 mb-4">
                      {RECORD_SECTIONS.map((section) => {
                        const items = extraction[section.key] || []
                        if (items.length === 0) return null
                        return (
                          <div key={section.key} className="bg-white p-4 rounded-lg">
                            <h5 className="font-medium mb-2">{t(section.title)} ({items.length})</h5>
                            <ul className="list-disc list-inside space-y-1">
                              {items.map((entry, index) => {
                                const complete = section.required.every((f) => entry[f])
                                return (
                                  <li key={index} className={complete ? 'text-gray-700' : 'text-gray-400'}>
                                    {extractionEntryText(section.key, entry)}
                                    {!complete && (
                                      <span className="text-red-600 text-xs">{t(' — بيانات ناقصة، لن تُحفظ')}</span>
                                    )}
                                  </li>
                                )
                              })}
                            </ul>
                          </div>
                        )
                      })}
                    </div>

                    <Button
                      onClick={handleConfirmSaveRecord}
                      disabled={!canSaveRecord}
                      className="bg-emerald-600 hover:bg-emerald-700 w-full"
                    >
                      <Save className="h-4 w-4 ml-2" />
                      {isSavingRecord ? t('جاري الحفظ...') : t('تأكيد وحفظ في ملفي الطبي')}
                    </Button>
                    {nameCheckNeedsAck && !nameAck && (
                      <p className="text-xs text-red-600 mt-2">
                        {t('أكّد أولاً أن التقرير بتاعك عشان زر الحفظ يشتغل.')}
                      </p>
                    )}
                  </div>
                )}

                {saveResult && (
                  <div className="bg-green-50 border border-green-200 rounded-lg p-6">
                    <h4 className="font-semibold text-green-800 mb-2 flex items-center">
                      <CheckCircle className="h-5 w-5 ml-2" />
                      {t('تم حفظ {saved} عنصر في ملفك الطبي', { saved: saveResult.saved })}
                    </h4>
                    {saveResult.skipped > 0 && (
                      <p className="text-sm text-gray-600">{t('— {count} عنصر ناقص البيانات لم يُحفظ.', { count: saveResult.skipped })}</p>
                    )}
                    {saveResult.failed > 0 && (
                      <p className="text-sm text-red-600">{t('— {count} عنصر فشل حفظه، حاول مرة أخرى.', { count: saveResult.failed })}</p>
                    )}
                    <a
                      href="/medical-record"
                      className="inline-block mt-3 bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded-lg text-sm"
                    >
                      {t('عرض ملفي الطبي')}
                    </a>
                  </div>
                )}

                {/* معلومات دواء موثقة من FDA DailyMed/openFDA */}
                <div className="rounded-xl border border-teal-200 bg-teal-50/60 p-4">
                  <h4 className="mb-2 flex items-center font-semibold text-teal-900">
                    <BookOpen className="h-5 w-5 ml-2" />
                    {t('معلومات دواء من نشرة FDA')}
                  </h4>
                  <p className="mb-3 text-sm text-teal-800">{t('اكتب اسم الدواء بالإنجليزية (العلمي أو التجاري) لعرض تحذيراته وموانعه من نشرة FDA DailyMed/openFDA — بلا جرعات موصوفة.')}</p>
                  <div className="flex flex-wrap gap-2">
                    <Input
                      value={drugInfoName}
                      onChange={(e) => setDrugInfoName(e.target.value)}
                      onKeyDown={(e) => e.key === 'Enter' && handleDrugInfo()}
                      placeholder="metformin"
                      dir="ltr"
                      className="min-w-52 flex-1 bg-white"
                      aria-label={t('اسم الدواء بالإنجليزية')}
                    />
                    <Button onClick={handleDrugInfo} disabled={isLoadingDrugInfo || !drugInfoName.trim()} className="bg-teal-700 hover:bg-teal-800">
                      {isLoadingDrugInfo ? t('جاري البحث...') : t('بحث في نشرة FDA')}
                    </Button>
                  </div>
                  {drugInfo && (
                    drugInfo.success === false ? (
                      <p className="mt-3 text-sm font-medium text-red-700" role="alert">{t(drugInfo.error)}</p>
                    ) : drugInfo.found === false ? (
                      <div className="mt-3 rounded-lg bg-white p-4 text-sm text-gray-700">
                        <p>{t(drugInfo.message)}</p>
                        <p className="mt-2 text-xs text-gray-500">{t('المصدر')}: {drugInfo.source?.name} — <a className="font-semibold text-teal-700 underline" href={drugInfo.source?.url} target="_blank" rel="noreferrer">{t('فتح المصدر')} <ExternalLink className="inline h-3 w-3" /></a></p>
                      </div>
                    ) : (
                      <div className="mt-3 space-y-3 rounded-lg bg-white p-4 text-sm" dir="auto">
                        <p className="font-bold text-gray-900" dir="ltr">
                          {drugInfo.brand_name || drugInfo.generic_name}
                          {drugInfo.generic_name && drugInfo.brand_name ? ` (${drugInfo.generic_name})` : ''}
                        </p>
                        {drugInfo.manufacturer && <p className="text-xs text-gray-500" dir="ltr">{drugInfo.manufacturer}</p>}
                        {[
                          ['boxed_warning', 'تحذير مؤطر'],
                          ['contraindications', 'موانع الاستعمال'],
                          ['warnings', 'التحذيرات والاحتياطات'],
                          ['drug_interactions', 'التفاعلات الدوائية'],
                          ['adverse_reactions', 'الآثار الجانبية'],
                          ['pregnancy', 'الحمل'],
                          ['indications', 'دواعي الاستعمال'],
                        ].filter(([key]) => drugInfo.sections?.[key]).map(([key, label]) => (
                          <div key={key}>
                            <h5 className="font-semibold text-gray-800">{t(label)}</h5>
                            <p className="mt-1 whitespace-pre-wrap leading-6 text-gray-600" dir="ltr">{drugInfo.sections[key].text}</p>
                            {drugInfo.sections[key].truncated && <p className="text-xs text-gray-400">{t('نص مختصر — النص الكامل في رابط المصدر.')}</p>}
                          </div>
                        ))}
                        <p className="text-xs font-medium text-amber-700">{t(drugInfo.disclaimer)}</p>
                        <p className="text-xs text-gray-500">{t('المصدر')}: {drugInfo.source?.name} — <a className="font-semibold text-teal-700 underline" href={drugInfo.source?.url} target="_blank" rel="noreferrer">{t('نشرة الدواء الكاملة')} <ExternalLink className="inline h-3 w-3" /></a></p>
                      </div>
                    )
                  )}
                </div>
                <Alert className="border-yellow-200 bg-yellow-50">
                  <AlertCircle className="h-4 w-4" />
                  <AlertDescription className="text-yellow-700">
                    {t('هذا التحليل للمساعدة فقط ولا يغني عن استشارة طبيب مختص.')}
                  </AlertDescription>
                </Alert>
              </div>
            )}

            {/* تبويب فحص الأعراض */}
            {activeTab === 'symptoms' && (
              <div className="space-y-6">
                <div className="text-center">
                  <h3 className="text-lg font-semibold text-gray-900 mb-4">
                    {t('فحص الأعراض الذكي')}
                  </h3>
                  <p className="text-gray-600 mb-6">
                    {t('أدخل الأعراض التي تشعر بها للحصول على تقييم أولي')}
                  </p>
                </div>

                {/* إدخال الأعراض */}
                <div className="space-y-4">
                  <Label>{t('الأعراض:')}</Label>
                  {symptoms.map((symptom, index) => (
                    <div key={index} className="flex space-x-2 rtl:space-x-reverse">
                      <Input
                        value={symptom}
                        onChange={(e) => handleSymptomChange(index, e.target.value)}
                        placeholder={t('العرض {n}', { n: index + 1 })}
                        className="flex-1"
                      />
                      {symptoms.length > 1 && (
                        <Button
                          onClick={() => removeSymptom(index)}
                          variant="outline"
                          size="sm"
                        >
                          <X className="h-4 w-4" />
                        </Button>
                      )}
                    </div>
                  ))}
                  
                  <div className="flex space-x-2 rtl:space-x-reverse">
                    <Button onClick={addSymptom} variant="outline">
                      {t('إضافة عرض')}
                    </Button>
                    <Button
                      onClick={handleSymptomCheck}
                      disabled={symptoms.every(s => !s.trim())}
                      className="bg-blue-600 hover:bg-blue-700"
                    >
                      {queue.queuedIds.some(id => String(id).startsWith('symptoms-')) ? t('في الانتظار') : isLoading ? t('جاري الفحص...') : t('فحص الأعراض')}
                    </Button>
                  </div>
                </div>

                {/* نتائج فحص الأعراض */}
                {analysisResult && (
                  <div className="bg-green-50 border border-green-200 rounded-lg p-6">
                    <h4 className="font-semibold text-green-800 mb-4 flex items-center">
                      <Activity className="h-5 w-5 ml-2" />
                      {t('نتائج فحص الأعراض')}
                    </h4>
                    <div className="space-y-4">
                      {analysisResult.success ? (
                        <>
                          <div className="bg-white p-4 rounded-lg">
                            <h5 className="font-medium mb-2">{t('التحليل:')}</h5>
                            <p className="text-gray-700 whitespace-pre-wrap">
                              {analysisResult.analysis}
                            </p>
                          </div>
                          {analysisResult.urgency_assessment && (
                            <div className={`px-3 py-2 rounded-lg ${getUrgencyColor(analysisResult.urgency_assessment)}`}>
                              {t('تقييم الإلحاح: {level}', { level: t(analysisResult.urgency_assessment) })}
                            </div>
                          )}
                        </>
                      ) : (
                        <div className="text-red-600">
                          {t('خطأ في الفحص:')} {t(analysisResult.error || analysisResult.message || 'حدث خطأ غير معروف')}
                        </div>
                      )}
                    </div>
                  </div>
                )}

                <Alert className="border-blue-200 bg-blue-50">
                  <AlertCircle className="h-4 w-4" />
                  <AlertDescription className="text-blue-700">
                    {t('هذا الفحص للتوجيه الأولي فقط. في حالة الأعراض الشديدة، يرجى مراجعة الطبيب فوراً.')}
                  </AlertDescription>
                </Alert>
              </div>
            )}

            {/* تبويب فحص تفاعلات الأدوية */}
            {activeTab === 'drugs' && (
              <div className="space-y-6">
                <div className="text-center">
                  <h3 className="text-lg font-semibold text-gray-900 mb-4">
                    {t('فحص تفاعلات الأدوية')}
                  </h3>
                  <p className="text-gray-600 mb-6">
                    {t('اكتب أسماء الأدوية لمراجعة أولية لتفاعلاتها المحتملة — ولو مسجل دخولك، تُراجع أيضاً ضد حساسيتك وأدويتك الحالية في ملفك.')}
                  </p>
                </div>
                <div className="space-y-4">
                  <Label>{t('الأدوية:')}</Label>
                  {drugInputs.map((drug, index) => (
                    <div key={index} className="flex space-x-2 rtl:space-x-reverse">
                      <Input
                        value={drug}
                        onChange={(e) => setDrugInputs(prev => prev.map((d, i) => i === index ? e.target.value : d))}
                        placeholder={t('اسم الدواء {n}', { n: index + 1 })}
                        className="flex-1"
                      />
                      {drugInputs.length > 1 && (
                        <Button
                          onClick={() => setDrugInputs(prev => prev.filter((_, i) => i !== index))}
                          variant="outline"
                          size="sm"
                        >
                          <X className="h-4 w-4" />
                        </Button>
                      )}
                    </div>
                  ))}
                  <div className="flex space-x-2 rtl:space-x-reverse">
                    <Button onClick={() => setDrugInputs(prev => [...prev, ''])} variant="outline">
                      {t('إضافة دواء')}
                    </Button>
                    <Button
                      onClick={handleDrugCheck}
                      disabled={isCheckingDrugs || drugInputs.every(d => !d.trim())}
                      className="bg-blue-600 hover:bg-blue-700"
                    >
                      {isCheckingDrugs ? t('جاري الفحص...') : t('فحص الأدوية')}
                    </Button>
                  </div>
                </div>
                {drugResult && (
                  <div className="bg-purple-50 border border-purple-200 rounded-lg p-6">
                    <h4 className="font-semibold text-purple-800 mb-4 flex items-center">
                      <Pill className="h-5 w-5 ml-2" />
                      {t('نتيجة الفحص المصدري للمكونات')}
                    </h4>
                    {drugResult.success ? (
                      <>
                        {!drugResult.complete && (
                          <p className="mb-3 rounded-lg bg-amber-100 px-3 py-2 text-sm font-semibold text-amber-800">
                            {t('فحص غير مكتمل — تعذر حل بعض الأسماء إلى مكونات موثقة، فلا حكم على سلامة الجمع.')}
                          </p>
                        )}
                        <div className="bg-white p-4 rounded-lg">
                          <p className="text-gray-700 whitespace-pre-wrap">{drugResult.analysis}</p>
                        </div>
                        {drugResult.disclaimer && (
                          <p className="mt-3 text-sm font-medium text-amber-700">{t(drugResult.disclaimer)}</p>
                        )}
                      </>
                    ) : (
                      <div className="text-red-600">{t(drugResult.error)}</div>
                    )}
                  </div>
                )}
                <Alert className="border-yellow-200 bg-yellow-50">
                  <AlertCircle className="h-4 w-4" />
                  <AlertDescription className="text-yellow-700">
                    {t('فحص مصدري حتمي لمكونات الأدوية وتكرار المادة وتعارض الحساسية، وليس قاعدة تفاعلات شاملة — لا توقف أو تغيّر أي دواء بناءً عليه، وراجع الصيدلي أو الطبيب المعالج.')}
                  </AlertDescription>
                </Alert>
              </div>
            )}
            {/* تبويب مصادر المعرفة */}
            {activeTab === 'sources' && (
              <div className="space-y-6">
                <div className="text-center">
                  <h3 className="text-lg font-semibold text-gray-900 mb-4">{t('مصادر المعرفة الطبية الموثقة')}</h3>
                  <p className="text-gray-600">{t('روابط لمصادر رسمية وتراخيصها — من غير نسخ محتواها هنا.')}</p>
                </div>
                {isLoadingKnowledge && <p className="text-center text-sm text-gray-500">{t('جاري تحميل المصادر...')}</p>}
                {knowledge?.sources?.length > 0 ? (
                  <div className="grid gap-4 md:grid-cols-3">
                    {knowledge.sources.map(source => (
                      <article key={source.url} className="flex flex-col rounded-xl border border-gray-200 bg-white p-5">
                        <h4 className="font-bold text-gray-900">{t(source.name)}</h4>
                        {source.description && <p className="mt-2 text-sm text-gray-600">{t(source.description)}</p>}
                        <p className="mt-3 text-xs leading-5 text-gray-500"><strong>{t('الترخيص')}:</strong> {t(source.license)}</p>
                        {source.reviewed_at && <p className="mt-2 text-xs text-gray-400">{t('آخر مراجعة للرابط')}: {source.reviewed_at}</p>}
                        <a href={source.url} target="_blank" rel="noreferrer" className="mt-4 inline-flex min-h-11 items-center gap-2 font-semibold text-blue-700 underline">
                          {t('فتح المصدر')} <ExternalLink className="h-4 w-4" />
                        </a>
                      </article>
                    ))}
                  </div>
                ) : !isLoadingKnowledge && (
                  <p className="rounded-xl bg-gray-50 p-6 text-center text-sm text-gray-500">{t('تعذر تحميل المصادر حالياً — حاول مرة أخرى.')}</p>
                )}
                <Alert className="border-amber-200 bg-amber-50">
                  <AlertCircle className="h-4 w-4" />
                  <AlertDescription className="text-amber-800">
                    {t(knowledge?.rag?.note || 'قاعدة المعرفة الحالية روابط مصادر موثقة فقط. الاسترجاع الكامل (RAG بـ embeddings وفهرس vector) غير منفذ بعد — متطلب متبقي لبنية مجانية موثوقة، والمساعد لا يدّعي حالياً أنه يسترجع إجاباته من هذه المصادر.')}
                  </AlertDescription>
                </Alert>
              </div>
            )}
          </div>
        </div>

        {/* ميزات إضافية */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          <div className="bg-white p-6 rounded-xl shadow-sm border border-gray-100">
            <div className="flex items-center mb-4">
              <Heart className="h-8 w-8 text-red-500 ml-3" />
              <h3 className="text-lg font-semibold">{t('نصائح صحية')}</h3>
            </div>
            <p className="text-gray-600 mb-4">
              {t('احصل على نصائح صحية مخصصة بناءً على حالتك الصحية')}
            </p>
            <Button
              variant="outline"
              className="w-full"
              onClick={() => askFromPanel(t('اديني نصائح صحية مخصصة لحالتي'))}
            >
              {t('احصل على نصائح')}
            </Button>
          </div>

          <div className="bg-white p-6 rounded-xl shadow-sm border border-gray-100">
            <div className="flex items-center mb-4">
              <Pill className="h-8 w-8 text-blue-500 ml-3" />
              <h3 className="text-lg font-semibold">{t('فحص الأدوية')}</h3>
            </div>
            <p className="text-gray-600 mb-4">
              {t('تحقق من التفاعلات بين الأدوية والآثار الجانبية')}
            </p>
            <Button
              variant="outline"
              className="w-full"
              onClick={() => setActiveTab('drugs')}
            >
              {t('فحص الأدوية')}
            </Button>
          </div>

          <div className="bg-white p-6 rounded-xl shadow-sm border border-gray-100">
            <div className="flex items-center mb-4">
              <FileText className="h-8 w-8 text-green-500 ml-3" />
              <h3 className="text-lg font-semibold">{t('تقارير طبية')}</h3>
            </div>
            <p className="text-gray-600 mb-4">
              {t('إنتاج تقارير طبية شاملة بناءً على الفحوصات')}
            </p>
            <Button
              variant="outline"
              className="w-full"
              onClick={handleHealthReport}
              disabled={isLoadingReport}
            >
              {isLoadingReport ? t('جاري إنشاء التقرير...') : t('إنشاء تقرير')}
            </Button>
          </div>
        </div>

        {reportResult && (
          <div className="bg-green-50 border border-green-200 rounded-lg p-6 mt-6">
            <h4 className="font-semibold text-green-800 mb-4 flex items-center">
              <FileText className="h-5 w-5 ml-2" />
              {t('تقريرك الصحي')}
            </h4>
            {reportResult.success ? (
              <div className="bg-white p-4 rounded-lg">
                <p className="text-gray-700 whitespace-pre-wrap">{reportResult.report}</p>
              </div>
            ) : (
              <div className="text-red-600">{t(reportResult.error)}</div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}


