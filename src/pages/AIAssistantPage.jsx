import { useState, useEffect, useRef } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { 
  Bot, 
  Send, 
  Mic, 
  MicOff, 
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
  FileCheck
} from 'lucide-react'
import PersonalAssistantPanel from '../components/PersonalAssistantPanel'
import { useLanguage } from '../contexts/LanguageContext'

export default function AIAssistantPage() {
  const { t } = useLanguage()
  const [activeTab, setActiveTab] = useState('chat')
  const [messages, setMessages] = useState([])
  const [inputMessage, setInputMessage] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [isListening, setIsListening] = useState(false)
  const [selectedImage, setSelectedImage] = useState(null)
  const [imagePreview, setImagePreview] = useState(null)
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
  const messagesEndRef = useRef(null)
  const fileInputRef = useRef(null)

  // رسائل ترحيبية
  const welcomeMessages = [
    {
      id: 1,
      type: 'bot',
      content: t('مرحباً بك في المساعد الطبي الذكي! أنا هنا لمساعدتك في الاستشارات الطبية الأولية.'),
      timestamp: new Date().toISOString()
    },
    {
      id: 2,
      type: 'bot',
      content: t('يمكنني مساعدتك في:\n• الإجابة على الأسئلة الطبية\n• تحليل الأعراض\n• فحص الصور الطبية\n• تقديم نصائح صحية\n• فحص تفاعل الأدوية\n• قراءة تقاريرك الطبية وحفظها في ملفك بعد تأكيدك'),
      timestamp: new Date().toISOString()
    }
  ]

  useEffect(() => {
    setMessages(welcomeMessages)
  // welcomeMessages is an immutable initial value for this component.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    scrollToBottom()
  }, [messages])

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }

  const handleSendMessage = async (preset) => {
    const text = typeof preset === 'string' ? preset : inputMessage
    if (!text.trim()) return

    const userMessage = {
      id: Date.now(),
      type: 'user',
      content: text,
      timestamp: new Date().toISOString()
    }

    setMessages(prev => [...prev, userMessage])
    setInputMessage('')
    setIsLoading(true)

    try {
      // إرسال سياق المحادثة الكاملة للحصول على ردود أكثر دقة
      const conversationHistory = messages
        .filter(m => m.type === 'user' || m.type === 'bot')
        .slice(-10)  // آخر 10 رسائل
        .map(m => ({
          role: m.type === 'user' ? 'user' : 'assistant',
          content: m.content,
        }))

      const response = await fetch('/api/ai/voice-assistant', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${localStorage.getItem('token')}`
        },
        body: JSON.stringify({
          message: text,
          history: conversationHistory,
        })
      })

      const data = await response.json()

      const botMessage = {
        id: Date.now() + 1,
        type: 'bot',
        content: data.code === 'ai_daily_limit' ? data.error : (data.response || t('عذراً، لم أتمكن من فهم سؤالك. يرجى المحاولة مرة أخرى.')),
        urgency: data.urgency_level,
        specialty: data.recommended_specialty,
        recordGrounded: data.record_grounded === true,
        recordProposal: data.record_proposal || null,
        proposalState: data.record_proposal ? 'pending' : null,
        timestamp: new Date().toISOString()
      }

      setMessages(prev => [...prev, botMessage])
    } catch (error) {
      console.error('خطأ في إرسال الرسالة:', error)
      const errorMessage = {
        id: Date.now() + 1,
        type: 'bot',
        content: t('عذراً، حدث خطأ في النظام. يرجى المحاولة مرة أخرى.'),
        timestamp: new Date().toISOString()
      }
      setMessages(prev => [...prev, errorMessage])
    } finally {
      setIsLoading(false)
    }
  }


  // بطاقة تأكيد الحفظ من المحادثة — الكتابة الفعلية بعد تأكيد صريح فقط
  const proposalItemText = (item) => {
    if (item.kind === 'allergy') return `${t('حساسية')}: ${item.allergen}`
    if (item.kind === 'disease') return `${t('مرض مزمن')}: ${item.name}`
    if (item.kind === 'medication') return `${t('دواء')}: ${item.name} — ${item.dosage} — ${item.frequency}`
    if (item.kind === 'profile') {
      const f = item.fields || {}
      const parts = []
      if (f.first_name) parts.push(`${t('الاسم')}: ${f.first_name} ${f.last_name || ''}`)
      if (f._age) parts.push(`${t('السن')}: ${f._age} (${t('تاريخ الميلاد')}: ${f.date_of_birth})`)
      else if (f.date_of_birth) parts.push(`${t('تاريخ الميلاد')}: ${f.date_of_birth}`)
      if (f.phone) parts.push(`${t('رقم الهاتف')}: ${f.phone}`)
      if (f.emergency_contact_phone) parts.push(`${t('رقم جهة اتصال الطوارئ')}: ${f.emergency_contact_phone}`)
      if (f.address) parts.push(`${t('العنوان')}: ${f.address}`)
      if (f.gender) parts.push(`${t('النوع')}: ${t(f.gender === 'male' ? 'ذكر' : 'أنثى')}`)
      if (f.blood_type) parts.push(`${t('فصيلة الدم')}: ${f.blood_type}`)
      if (f.height) parts.push(`${t('الطول')}: ${f.height} ${t('سم')}`)
      if (f.weight) parts.push(`${t('الوزن')}: ${f.weight} ${t('كجم')}`)
      return parts.join(' — ')
    }
    return ''
  }

  const setProposalState = (messageId, state) =>
    setMessages(prev => prev.map(m => m.id === messageId ? { ...m, proposalState: state } : m))

  const confirmProposal = async (message) => {
    const items = message.recordProposal?.items || []
    if (!items.length) return
    setProposalState(message.id, 'saving')
    const headers = {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${localStorage.getItem('token')}`,
    }
    const saved = []
    const failed = []
    for (const item of items) {
      try {
        let res
        if (item.kind === 'allergy') {
          res = await fetch('/api/medical-record/allergies', { method: 'POST', headers, body: JSON.stringify({ allergen: item.allergen }) })
        } else if (item.kind === 'disease') {
          res = await fetch('/api/medical-record/diseases', { method: 'POST', headers, body: JSON.stringify({ name: item.name, status: 'chronic' }) })
        } else if (item.kind === 'medication') {
          res = await fetch('/api/medical-record/medications', { method: 'POST', headers, body: JSON.stringify({ name: item.name, dosage: item.dosage, frequency: item.frequency }) })
        } else if (item.kind === 'profile') {
          const { _age, ...fields } = item.fields || {}
          res = await fetch('/api/auth/profile', { method: 'PUT', headers, body: JSON.stringify(fields) })
        }
        if (res && res.ok) saved.push(proposalItemText(item))
        else {
          const data = res ? await res.json().catch(() => ({})) : {}
          failed.push(`${proposalItemText(item)} (${data.message || data.error || res?.status || ''})`)
        }
      } catch {
        failed.push(proposalItemText(item))
      }
    }
    setProposalState(message.id, failed.length ? 'failed' : 'saved')
    const lines = []
    if (saved.length) lines.push(`${t('تم الحفظ فعلياً في ملفك الطبي')}:\n• ${saved.join('\n• ')}`)
    if (failed.length) lines.push(`${t('فشل حفظ')}:\n• ${failed.join('\n• ')}\n${t('حاول مرة أخرى أو عدّل من صفحة الملف الطبي.')}`)
    setMessages(prev => [...prev, {
      id: Date.now() + 2, type: 'bot', content: lines.join('\n'),
      timestamp: new Date().toISOString(),
    }])
  }

  const cancelProposal = (message) => {
    setProposalState(message.id, 'cancelled')
    setMessages(prev => [...prev, {
      id: Date.now() + 2, type: 'bot',
      content: t('تمام، ما اتحفظش أي حاجة.'),
      timestamp: new Date().toISOString(),
    }])
  }

  const handleKeyPress = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSendMessage()
    }
  }

  const handleVoiceInput = () => {
    if (!('webkitSpeechRecognition' in window)) {
      alert(t('المتصفح لا يدعم التعرف على الصوت'))
      return
    }

    const recognition = new window.webkitSpeechRecognition()
    recognition.lang = document.documentElement.lang === 'en' ? 'en-US' : 'ar-SA'
    recognition.continuous = false
    recognition.interimResults = false

    recognition.onstart = () => {
      setIsListening(true)
    }

    recognition.onresult = (event) => {
      const transcript = event.results[0][0].transcript
      setInputMessage(transcript)
      setIsListening(false)
    }

    recognition.onerror = () => {
      setIsListening(false)
      alert(t('حدث خطأ في التعرف على الصوت'))
    }

    recognition.onend = () => {
      setIsListening(false)
    }

    recognition.start()
  }

  const handleImageUpload = (event) => {
    const file = event.target.files[0]
    if (file) {
      setSelectedImage(file)
      const reader = new FileReader()
      reader.onload = (e) => {
        setImagePreview(e.target.result)
      }
      reader.readAsDataURL(file)
    }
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
        headers: {
          'Authorization': `Bearer ${localStorage.getItem('token')}`
        },
        body: formData
      })
      const data = await response.json()
      if (data.success && data.extraction) {
        setExtraction(data.extraction)
        setNameMatch(data.name_match ?? null)
        setDocPatientName(data.patient_name_on_document ?? null)
        setAccountName(data.account_name ?? null)
      } else {
        setExtractionError(data.error || t('تعذر استخراج البيانات من المستند'))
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
            'Authorization': `Bearer ${localStorage.getItem('token')}`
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

  const handleImageAnalysis = async () => {
    if (!selectedImage) return

    setIsLoading(true)
    const formData = new FormData()
    formData.append('image', selectedImage)
    formData.append('image_type', docType)

    try {
      const response = await fetch('/api/ai/analyze-image', {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${localStorage.getItem('token')}`
        },
        body: formData
      })

      const data = await response.json()
      setAnalysisResult(data)
      if (data.success) {
        // استخراج مسودة منظمة من نفس الصورة لمراجعة المريض وحفظها في ملفه
        handleExtractRecord(selectedImage)
      }
    } catch (error) {
      console.error('خطأ في تحليل الصورة:', error)
      alert(t('حدث خطأ في تحليل الصورة'))
    } finally {
      setIsLoading(false)
    }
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

  const handleSymptomCheck = async () => {
    const validSymptoms = symptoms.filter(s => s.trim())
    if (validSymptoms.length === 0) return

    setIsLoading(true)

    try {
      const response = await fetch('/api/ai/symptom-checker', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${localStorage.getItem('token')}`
        },
        body: JSON.stringify({
          symptoms: validSymptoms
        })
      })

      const data = await response.json()
      setAnalysisResult(data)
    } catch (error) {
      console.error('خطأ في فحص الأعراض:', error)
      alert(t('حدث خطأ في فحص الأعراض'))
    } finally {
      setIsLoading(false)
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

        <PersonalAssistantPanel onAsk={(prompt) => { setActiveTab('chat'); handleSendMessage(prompt) }} />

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
            </nav>
          </div>

          <div className="p-6">
            {/* تبويب المحادثة */}
            {activeTab === 'chat' && (
              <div className="space-y-6">
                {/* منطقة الرسائل */}
                <div className="bg-gray-50 rounded-lg p-4 h-96 overflow-y-auto">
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
                          <div className="whitespace-pre-wrap">{message.type === 'bot' ? t(message.content) : message.content}</div>
                          {message.urgency && (
                            <div className={`mt-2 px-2 py-1 text-xs rounded-full inline-block ${getUrgencyColor(message.urgency)}`}>
                              {t(message.urgency)}
                            </div>
                          )}
                          {message.specialty && (
                            <div className="mt-1 text-xs text-gray-500">
                              {t('التخصص المقترح: {specialty}', { specialty: t(message.specialty) })}
                            </div>
                          )}
                          {message.recordGrounded && (
                            <div className="mt-1 text-xs text-emerald-600 font-medium">
                              {t('✓ الإجابات مبنية على ملفك الطبي')}
                            </div>
                          )}
                          {message.recordProposal && (
                            <div className="mt-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm">
                              <div className="font-bold text-amber-900">{t('اقتراح حفظ في ملفك الطبي')}</div>
                              <ul className="mt-1 list-disc ps-5 text-amber-900">
                                {message.recordProposal.items.map((item, i) => (
                                  <li key={i}>{proposalItemText(item)}</li>
                                ))}
                              </ul>
                              <p className="mt-1 text-xs text-amber-800">{t('لن يُحفظ أي شيء إلا بعد تأكيدك.')}</p>
                              {message.proposalState === 'pending' && (
                                <div className="mt-2 flex gap-2">
                                  <button type="button" onClick={() => confirmProposal(message)} className="rounded-lg bg-emerald-600 px-3 py-1.5 text-sm font-semibold text-white">{t('تأكيد الحفظ')}</button>
                                  <button type="button" onClick={() => cancelProposal(message)} className="rounded-lg border border-gray-300 bg-white px-3 py-1.5 text-sm">{t('إلغاء')}</button>
                                </div>
                              )}
                              {message.proposalState === 'saving' && <p className="mt-2 text-xs">{t('جاري الحفظ...')}</p>}
                              {message.proposalState === 'saved' && <p className="mt-2 text-xs font-semibold text-emerald-700">{t('✓ اتحفظ في ملفك الطبي')}</p>}
                              {message.proposalState === 'failed' && <p className="mt-2 text-xs font-semibold text-red-600">{t('فشل الحفظ — شوف الرسالة اللي تحت')}</p>}
                              {message.proposalState === 'cancelled' && <p className="mt-2 text-xs text-gray-500">{t('اتلغى — ما اتحفظش حاجة')}</p>}
                            </div>
                          )}
                          <div className="text-xs opacity-70 mt-1">
                            {new Date(message.timestamp).toLocaleTimeString(document.documentElement.lang === 'en' ? 'en-GB' : 'ar-SA')}
                          </div>
                        </div>
                      </div>
                    ))}
                    {isLoading && (
                      <div className="flex justify-start">
                        <div className="bg-white text-gray-800 border border-gray-200 px-4 py-2 rounded-lg">
                          <div className="flex items-center space-x-2 rtl:space-x-reverse">
                            <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-blue-600"></div>
                            <span>{t('جاري الكتابة...')}</span>
                          </div>
                        </div>
                      </div>
                    )}
                    <div ref={messagesEndRef} />
                  </div>
                </div>

                {/* منطقة الإدخال */}
                <div className="flex space-x-2 rtl:space-x-reverse">
                  <div className="flex-1">
                    <Input
                      value={inputMessage}
                      onChange={(e) => setInputMessage(e.target.value)}
                      onKeyPress={handleKeyPress}
                      placeholder={t('اكتب سؤالك الطبي هنا...')}
                      disabled={isLoading}
                    />
                  </div>
                  <Button
                    onClick={handleVoiceInput}
                    variant="outline"
                    disabled={isLoading}
                    className={isListening ? 'bg-red-100 text-red-600' : ''}
                  >
                    {isListening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
                  </Button>
                  <Button
                    onClick={handleSendMessage}
                    disabled={isLoading || !inputMessage.trim()}
                    className="bg-blue-600 hover:bg-blue-700"
                  >
                    <Send className="h-4 w-4" />
                  </Button>
                </div>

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
                    {t('ارفع صورة طبية (أشعة، تحاليل، إلخ) للحصول على تحليل أولي')}
                  </p>
                </div>

                {/* منطقة رفع الصورة */}
                <div className="border-2 border-dashed border-gray-300 rounded-lg p-8 text-center">
                  {imagePreview ? (
                    <div className="space-y-4">
                      <img
                        src={imagePreview}
                        alt={t('معاينة الصورة')}
                        className="max-w-full max-h-64 mx-auto rounded-lg"
                      />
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
                          disabled={isLoading}
                          className="bg-blue-600 hover:bg-blue-700"
                        >
                          {isLoading ? t('جاري التحليل...') : t('تحليل الصورة')}
                        </Button>
                        <Button
                          onClick={() => {
                            setSelectedImage(null)
                            setImagePreview(null)
                            setAnalysisResult(null)
                            setExtraction(null)
                            setExtractionError(null)
                            setNameMatch(null)
                            setSaveResult(null)
                            setNameAck(false)
                          }}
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
                          {t('اختر صورة')}
                        </Button>
                        <input
                          ref={fileInputRef}
                          type="file"
                          accept="image/*"
                          onChange={handleImageUpload}
                          className="hidden"
                        />
                      </div>
                      <p className="text-sm text-gray-500">
                        {t('PNG, JPG, GIF حتى 16MB')}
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
                          {t('خطأ في التحليل:')} {t(analysisResult.error)}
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
                      disabled={isLoading || symptoms.every(s => !s.trim())}
                      className="bg-blue-600 hover:bg-blue-700"
                    >
                      {isLoading ? t('جاري الفحص...') : t('فحص الأعراض')}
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
                          {t('خطأ في الفحص:')} {t(analysisResult.error)}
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
            <Button variant="outline" className="w-full">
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
            <Button variant="outline" className="w-full">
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
            <Button variant="outline" className="w-full">
              {t('إنشاء تقرير')}
            </Button>
          </div>
        </div>
      </div>
    </div>
  )
}


