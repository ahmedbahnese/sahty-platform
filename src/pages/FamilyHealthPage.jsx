import { useState, useEffect } from 'react'
import { loadTranslator, useLanguage } from '../contexts/LanguageContext'
import AgeDobField from '../components/AgeDobField'
import { VitalSignsTable, VITAL_FIELDS, groupVitalSigns } from '../components/VitalSignsSection'
import { formatReadingValue, formatTime12h, groupByDate } from '../lib/vitalSigns'
import BloodGasTable, { ABG_FIELDS } from '../components/BloodGasTable'
import { printMedicalDocument } from '../lib/printDocument'
import { visitLine } from '../components/VisitLogSection'
import { MedicalRecordTabs, ReportLanguageDialog, useMedicalRecordApi } from './MedicalRecordPage'
import { useSearchParams } from 'react-router-dom'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card'
import { calcAge, formatDob } from '../lib/age'
import { bmiInfo } from '../lib/bmi'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Alert, AlertDescription } from '@/components/ui/alert'
import {
  Users, Plus, Heart, User, Calendar, Activity, Brain,
  ChevronDown, ChevronUp, X, Check, Target, FileText, Pencil, Trash2, Printer,
  AlertTriangle, Pill, Syringe, FlaskConical, Zap, RadioTower, History,
  Stethoscope, Droplets, Ruler, Weight, Phone, CalendarDays,
  QrCode, RefreshCw, Unlink, ShieldCheck, Link2
} from 'lucide-react'

const API = (path) => `/api/family${path}`
const authHeader = () => ({ 'Content-Type': 'application/json', Authorization: `Bearer ${localStorage.getItem('token')}` })

const REPORT_FIELD_LABELS = {
  name: 'الاسم', status: 'الحالة', severity: 'الشدة', diagnosis_date: 'تاريخ التشخيص',
  treating_doctor: 'الطبيب المعالج', hospital: 'المستشفى / العيادة',
  treatment_summary: 'ملخص العلاج', notes: 'ملاحظات', surgery_type: 'نوع العملية',
  surgery_date: 'تاريخ العملية', surgeon: 'الجراح', anesthesia_type: 'نوع التخدير',
  outcome: 'النتيجة', complications: 'مضاعفات', allergen: 'المسبب للحساسية',
  reaction: 'رد الفعل', dosage: 'الجرعة', frequency: 'التكرار', form: 'الشكل',
  duration: 'المدة', instructions: 'تعليمات', vaccine_name: 'اسم التطعيم',
  date_given: 'تاريخ التطعيم', provider: 'الجهة المقدِّمة', test_name: 'اسم التحليل',
  test_date: 'تاريخ التحليل', lab_name: 'اسم المعمل', result_value: 'قيمة النتيجة',
  unit: 'الوحدة', reference_range: 'المجال الطبيعي', interpretation: 'التفسير',
  scan_type: 'نوع الأشعة', body_part: 'الجزء المصوَّر', scan_date: 'تاريخ الأشعة',
  facility: 'المركز / المستشفى', findings: 'النتائج', impression: 'التفسير النهائي',
  recommendation: 'التوصيات', reading_date: 'تاريخ القراءة', reading_time: 'الوقت',
  mode: 'وضع التنفس', ecg_date: 'تاريخ رسم القلب', ordering_doctor: 'الطبيب الطالب',
  radiologist: 'طبيب الأشعة', reason: 'سبب الطلب', start_date: 'تاريخ البدء',
  end_date: 'تاريخ الانتهاء', next_due_date: 'موعد المتابعة',
}

// قراءات غازات دم فرد الأسرة من سجلاته لجدول موحد كالعلامات.
const memberBloodGas = (report) => (report?.records || [])
  .filter(r => r.record_type === 'blood_gas')
  .map(r => ({
    id: r.id,
    reading_date: r.details?.reading_date || r.date,
    reading_time: r.details?.reading_time,
    mode: r.details?.mode,
    notes: r.details?.notes || r.description,
    ...Object.fromEntries(ABG_FIELDS.map(f => [f.key, r.details?.[f.key]])),
  }))

function MemberMedicalFile({ memberId }) {
  const api = useMedicalRecordApi(localStorage.getItem('token'),
    `/api/family/members/${memberId}/record`)
  return (
    <MedicalRecordTabs api={api}
      vitalSignsEndpoint={`/api/family/members/${memberId}/vital-signs`}
      visitLogEndpoint={`/api/family/members/${memberId}/visit-log`} />
  )
}

export default function FamilyHealthPage() {
  const { t } = useLanguage()
  const [groups, setGroups] = useState([])
  const [activeGroup, setActiveGroup] = useState(null)
  const [members, setMembers] = useState([])
  const [goals, setGoals] = useState([])
  const [activeMember, setActiveMember] = useState(null)
  const [aiAnalysis, setAiAnalysis] = useState(null)
  const [aiLoading, setAiLoading] = useState(false)
  const [loading, setLoading] = useState(true)
  const [msg, setMsg] = useState(null)
  const [view, setView] = useState('groups')  // groups | members | member-detail | goals

  // Forms
  const [showGroupForm, setShowGroupForm] = useState(false)
  const [showMemberForm, setShowMemberForm] = useState(false)
  const [showGoalForm, setShowGoalForm] = useState(false)
  const [editingMemberId, setEditingMemberId] = useState(null)
  const [editingGroupId, setEditingGroupId] = useState(null)
  const [memberReport, setMemberReport] = useState(null)
  // لغة تقرير الفرد وحدها: اختيار عربي/English قبل عرض التقرير.
  const [reportLangOpen, setReportLangOpen] = useState(false)
  const [reportLang, setReportLang] = useState('ar')
  const [rt, setRt] = useState(() => (text) => text)
  const [fixedGroup, setFixedGroup] = useState(null)  // أسرة محددة عند الإضافة من داخلها
  const [linkRequests, setLinkRequests] = useState([])
  const [incomingSync, setIncomingSync] = useState([])
  const [linkedSync, setLinkedSync] = useState([])
  const [memberSync, setMemberSync] = useState(null)
  const [syncForm, setSyncForm] = useState({ national_id: '', direction: 'both' })
  const [syncQr, setSyncQr] = useState(null)
  const [qrSyncRequest, setQrSyncRequest] = useState(null)
  const [searchParams] = useSearchParams()

  const [groupForm, setGroupForm] = useState({ name: '', description: '' })
  const [saving, setSaving] = useState(false)
  const [memberError, setMemberError] = useState('')
  const [memberForm, setMemberForm] = useState({
    group_id: '', first_name: '', last_name: '', relationship: '', date_of_birth: '',
    gender: '', blood_type: '', phone: '', height: '', weight: '', chronic_diseases: [], allergies: [], current_medications: [], notes: ''
  })
  const [goalForm, setGoalForm] = useState({ title: '', description: '', target_date: '', member_id: '' })

  useEffect(() => { fetchGroups(); fetchLinkRequests(); fetchSyncRequests() }, [])

  // مسح QR المزامنة: يظهر الطلب لصاحب الحساب وحده ليقبل على جهازه
  useEffect(() => {
    const token = searchParams.get('sync')
    if (!token) return
    fetch(API('/sync-requests/by-token'), {
      method: 'POST', headers: authHeader(),
      body: JSON.stringify({ token, action: 'view' }),
    }).then(r => r.json()).then(data => {
      if (data.success) setQrSyncRequest({ ...data.request, token })
      else setMsg({ type: 'error', text: data.error })
    }).catch(() => {})
  }, [searchParams])

  // طلبات ربط برقم هاتفي: لا ربط إلا بقبولي الصريح.
  const fetchLinkRequests = async () => {
    try {
      const res = await fetch(API('/link-requests'), { headers: authHeader() })
      const data = await res.json()
      if (data.success) setLinkRequests(data.requests || [])
    } catch (e) { console.error(e) }
  }
  const decideLink = async (id, action) => {
    try {
      const res = await fetch(API(`/link-requests/${id}/${action}`),
        { method: 'POST', headers: authHeader() })
      const data = await res.json().catch(() => ({}))
      if (data.success) {
        setMemberError('')
        setLinkRequests(list => list.filter(r => r.id !== id))
        setMsg({ type: 'success', text: data.message })
      }
    } catch (e) { console.error(e) }
  }

  const fetchSyncRequests = async () => {
    try {
      const res = await fetch(API('/sync-requests'), { headers: authHeader() })
      const data = await res.json()
      if (data.success) { setIncomingSync(data.incoming || []); setLinkedSync(data.linked || []) }
    } catch (e) { console.error(e) }
  }
  const syncAction = async (id, action) => {
    try {
      const res = await fetch(API(`/sync-requests/${id}/${action}`),
        { method: 'POST', headers: authHeader() })
      const data = await res.json()
      setMsg({ type: data.success ? 'success' : 'error', text: data.message || data.error })
      fetchSyncRequests()
      if (activeMember) fetchMemberSync(activeMember.id)
      return data
    } catch { setMsg({ type: 'error', text: t('خطأ في الاتصال') }) }
  }
  const decideQrSync = async (action) => {
    try {
      const res = await fetch(API('/sync-requests/by-token'), {
        method: 'POST', headers: authHeader(),
        body: JSON.stringify({ token: qrSyncRequest.token, action }),
      })
      const data = await res.json()
      setMsg({ type: data.success ? 'success' : 'error', text: data.message || data.error })
      if (data.success) { setQrSyncRequest(null); fetchSyncRequests() }
    } catch { setMsg({ type: 'error', text: t('خطأ في الاتصال') }) }
  }
  const fetchMemberSync = async (memberId) => {
    try {
      const res = await fetch(API(`/members/${memberId}/sync-status`), { headers: authHeader() })
      const data = await res.json()
      if (data.success) setMemberSync(data.request)
    } catch (e) { console.error(e) }
  }
  const requestSync = async (e) => {
    e.preventDefault()
    try {
      const res = await fetch(API(`/members/${activeMember.id}/sync-request`), {
        method: 'POST', headers: authHeader(), body: JSON.stringify(syncForm),
      })
      const data = await res.json()
      setMsg({ type: data.success ? 'success' : 'error', text: data.message || data.error })
      if (data.success) { setSyncForm({ national_id: '', direction: 'both' }); fetchMemberSync(activeMember.id) }
    } catch { setMsg({ type: 'error', text: t('خطأ في الاتصال') }) }
  }
  const showSyncQr = async (id) => {
    try {
      const res = await fetch(API(`/sync-requests/${id}/qr`),
        { method: 'POST', headers: authHeader() })
      const data = await res.json()
      if (data.success) setSyncQr(data)
      else setMsg({ type: 'error', text: data.error })
    } catch { setMsg({ type: 'error', text: t('خطأ في الاتصال') }) }
  }
  const directionLabel = (d) => t({ both: 'في الاتجاهين', to_patient: 'من ملف الفرد إلى ملف صاحب الحساب', to_family: 'من ملف صاحب الحساب إلى ملف الفرد' }[d] || d)

  const fetchGroups = async () => {
    setLoading(true)
    try {
      const res = await fetch(API('/groups'), { headers: authHeader() })
      const data = await res.json()
      if (data.success) setGroups(data.groups)
    } catch (e) { console.error(e) }
    setLoading(false)
  }

  const loadGroup = async (group) => {
    setActiveGroup(group)
    try {
      const res = await fetch(API(`/groups/${group.id}`), { headers: authHeader() })
      const data = await res.json()
      if (data.success) {
        setMembers(data.members)
        setGoals(data.goals)
      }
    } catch (e) { console.error(e) }
    setView('members')
  }

  const loadMember = async (member) => {
    setActiveMember(member)
    try {
      const res = await fetch(API(`/members/${member.id}`), { headers: authHeader() })
      const data = await res.json()
      if (data.success && data.member) setActiveMember(data.member)
    } catch (e) { console.error(e) }
    fetchMemberSync(member.id)
    setSyncQr(null)
    setView('member-detail')
  }

  const createGroup = async (e) => {
    e.preventDefault()
    try {
      const isEdit = editingGroupId !== null
      const res = await fetch(API(isEdit ? `/groups/${editingGroupId}` : '/groups'), {
        method: isEdit ? 'PUT' : 'POST', headers: authHeader(), body: JSON.stringify(groupForm)
      })
      const data = await res.json()
      if (data.success) {
        setMsg({ type: 'success', text: isEdit ? t('تم تعديل بيانات الأسرة') : t('تم إنشاء مجموعة الأسرة') })
        setShowGroupForm(false)
        setEditingGroupId(null)
        setGroupForm({ name: '', description: '' })
        fetchGroups()
      } else {
        setMsg({ type: 'error', text: data.error || t('خطأ في الحفظ') })
      }
    } catch { setMsg({ type: 'error', text: t('خطأ في الإنشاء') }) }
  }

  const editGroup = (group) => {
    setEditingGroupId(group.id)
    setGroupForm({ name: group.name || '', description: group.description || '' })
    setShowGroupForm(true)
  }

  const deleteGroup = async (group) => {
    if (!window.confirm(t('حذف مجموعة "{name}"؟ سيتم حذف جميع الأفراد والسجلات والأهداف المرتبطة بها نهائياً.', { name: group.name }))) return
    try {
      const res = await fetch(API(`/groups/${group.id}`), { method: 'DELETE', headers: authHeader() })
      const data = await res.json()
      if (data.success) { setMsg({ type: 'success', text: t('تم حذف المجموعة') }); fetchGroups() }
      else setMsg({ type: 'error', text: data.error || t('تعذر حذف المجموعة') })
    } catch { setMsg({ type: 'error', text: t('تعذر حذف المجموعة') }) }
  }

  const openMemberForm = (group) => {
    setEditingMemberId(null)
    setFixedGroup(group || null)
    setMemberForm({
      group_id: group?.id || activeGroup?.id || groups[0]?.id || '',
      first_name: '', last_name: '', relationship: '', date_of_birth: '',
      gender: '', blood_type: '', phone: '', height: '', weight: '', chronic_diseases: [], allergies: [], current_medications: [], notes: ''
    })
    setShowMemberForm(true)
  }

  const addMember = async (e) => {
    e.preventDefault()
    if (saving) return
    setMemberError('')
    const fail = (text) => { setMemberError(text); setMsg({ type: 'error', text }) }
    if (!memberForm.first_name.trim()) return fail(t('الاسم الأول مطلوب'))
    if (!memberForm.last_name.trim()) return fail(t('الاسم الأخير مطلوب'))
    if (!memberForm.relationship) return fail(t('اختر صلة القرابة من القائمة'))
    if (memberForm.date_of_birth && memberForm.date_of_birth > new Date().toISOString().slice(0, 10)) {
      return fail(t('تاريخ الميلاد لا يمكن أن يكون في المستقبل'))
    }
    if (memberForm.height !== '' && !(Number(memberForm.height) >= 30 && Number(memberForm.height) <= 250)) {
      return fail(t('الطول يجب أن يكون بين 30 و250 سم'))
    }
    if (memberForm.weight !== '' && !(Number(memberForm.weight) >= 0.5 && Number(memberForm.weight) <= 500)) {
      return fail(t('الوزن يجب أن يكون بين 0.5 و500 كجم'))
    }
    const phoneDigits = String(memberForm.phone || '').replace(/\D/g, '')
    if (memberForm.phone && !(phoneDigits.length >= 8 && phoneDigits.length <= 15)) {
      return fail(t('رقم الهاتف غير صالح — اكتبه أرقامًا (8 إلى 15 رقمًا) أو اتركه فارغًا'))
    }
    const targetGroupId = memberForm.group_id || activeGroup?.id
    if (!editingMemberId && !targetGroupId) {
      fail(t('أنشئ أسرة أولًا ثم أضف الفرد إليها'))
      return
    }
    setSaving(true)
    try {
      const res = await fetch(API(editingMemberId ? `/members/${editingMemberId}` : `/groups/${targetGroupId}/members`), {
        method: editingMemberId ? 'PUT' : 'POST', headers: authHeader(), body: JSON.stringify(memberForm)
      })
      const data = await res.json()
      if (data.success) {
        setMsg(data.duplicate
          ? { type: 'error', text: t('الفرد موجود بالفعل في هذه الأسرة، فلم تتم إضافته مرة ثانية') }
          : { type: 'success', text: editingMemberId ? t('تم تعديل بيانات الفرد') : t('تم إضافة الفرد') })
        setShowMemberForm(false)
        setEditingMemberId(null)
        if (editingMemberId && activeMember?.id === editingMemberId && data.member) {
          // تعديل من داخل ملف الفرد: يبقى في ملفه وتتحدث بطاقته وBMI فورًا
          setActiveMember(data.member)
          setMembers(list => list.map(m => m.id === data.member.id ? data.member : m))
        } else {
          const targetGroup = groups.find(g => g.id === Number(targetGroupId)) || activeGroup
          if (targetGroup) loadGroup(targetGroup)
        }
        fetchGroups()
        // إضافة تلقائية لجهات الطوارئ مربوطة بالفرد نفسه، بلا تكرار
        if (!editingMemberId && data.member?.id && memberForm.phone) {
          try {
            await fetch('/api/emergency/family-contacts', {
              method: 'POST',
              headers: authHeader(),
              body: JSON.stringify({ family_member_id: data.member.id, is_primary: false }),
            })
          } catch { /* ignore — emergency contact is bonus, not critical */ }
        }
      } else {
        // الخطأ داخل النموذج نفسه ومدخلاتك باقية كما كتبتها
        const text = data.error || t('تعذر حفظ الفرد — راجع البيانات وحاول مرة أخرى')
        setMemberError(text); setMsg({ type: 'error', text })
      }
    } catch {
      const text = t('تعذر الاتصال — مدخلاتك باقية، حاول مرة أخرى')
      setMemberError(text); setMsg({ type: 'error', text })
    }
    setSaving(false)
  }

  const editMember = (member) => {
    setFixedGroup(null)
    setEditingMemberId(member.id)
    setMemberForm({
      group_id: member.group_id || activeGroup?.id || '',
      first_name: member.first_name || '', last_name: member.last_name || '',
      relationship: member.relationship || '', date_of_birth: member.date_of_birth || '',
      gender: member.gender || '', blood_type: member.blood_type || '', phone: member.phone || '',
      height: member.height || '', weight: member.weight || '',
      chronic_diseases: member.chronic_diseases || [], allergies: member.allergies || [],
      current_medications: member.current_medications || [], notes: member.notes || ''
    })
    setShowMemberForm(true)
  }

  const deleteMember = async (member) => {
    if (!window.confirm(t('حذف {name} من الأسرة؟', { name: member.full_name }))) return
    const res = await fetch(API(`/members/${member.id}`), { method: 'DELETE', headers: authHeader() })
    const data = await res.json()
    if (data.success) { setMsg({ type: 'success', text: t('تم حذف الفرد') }); loadGroup(activeGroup); fetchGroups() }
    else setMsg({ type: 'error', text: data.error || t('تعذر حذف الفرد') })
  }


  // طباعة تقرير الفرد بنفس مستند طباعة ملف المريض بالضبط: ترويسة وتذييل
  // بالشعار وكل الأقسام وصفحات حسب الحجم، لا طباعة صفحة الموقع كلها.
  const printMemberReport = () => {
    if (!memberReport) return
    const m = memberReport.member || {}
    const fmt = (iso) => iso
      ? new Date(iso).toLocaleDateString(reportLang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn')
      : '—'
    const byType = (types) => (memberReport.records || []).filter(r => types.includes(r.record_type))
    const item = (r) => ({
      title: r.title || '—',
      meta: fmt(r.date),
      body: [r.description, r.doctor_name,
        ...Object.entries(r.details || {})
          .filter(([k, v]) => v && typeof v !== 'object' && !k.includes('attachment') && k !== '_sync_key')
          .map(([k, v]) => `${rt(REPORT_FIELD_LABELS[k] || k)}: ${String(v)}`),
        r.next_due_date ? `${rt('المتابعة: {date}', { date: r.next_due_date })}` : '']
        .filter(Boolean).join(' · '),
    })
    const history = byType(['history'])[0]?.details || {}
    const known = ['disease', 'surgery', 'allergy', 'medication', 'vaccination',
      'test', 'lab', 'radiology', 'blood_gas', 'ecg', 'history', 'visit', 'checkup']
    const sections = [
      { title: rt('التاريخ المرضي'), emptyText: rt('لا توجد أمراض مسجلة'), items: byType(['disease']).map(item) },
      { title: rt('العمليات الجراحية'), emptyText: rt('لا توجد عمليات جراحية مسجلة'), items: byType(['surgery']).map(item) },
      { title: rt('⚠ الحساسية'), emptyText: rt('لا توجد حساسية مسجلة'), items: byType(['allergy']).map(item) },
      { title: rt('الأدوية الحالية'), emptyText: rt('لا توجد أدوية حالية مسجلة'), items: byType(['medication']).map(item) },
      // التطعيمات في التقرير الشامل للأطفال فقط؛ للبالغين لا تظهر.
      ...((calcAge(m.date_of_birth) !== null && calcAge(m.date_of_birth) < 18)
        ? [{ title: rt('التطعيمات'), emptyText: rt('لا توجد تطعيمات مسجلة'), items: byType(['vaccination']).map(item) }]
        : []),
      { title: rt('التحاليل المخبرية'), emptyText: rt('لا توجد تحاليل مكتملة مسجلة'), items: byType(['test', 'lab']).map(item) },
      { title: rt('الأشعة والتصوير الطبي'), emptyText: rt('لا توجد أشعة مكتملة مسجلة'), items: byType(['radiology']).map(item) },
      { title: rt('العلامات الحيوية'), emptyText: rt('لا توجد قراءات علامات حيوية مسجلة'),
        table: { nowrap: true, align: ['start', 'start', ...VITAL_FIELDS.map(() => 'center'), 'start'],
          headers: [rt('التاريخ'), rt('الوقت'), ...VITAL_FIELDS.map(f => f.shortLabel), rt('ملاحظات')],
          rows: groupVitalSigns(memberReport.vital_signs || []).flatMap(g =>
            g.readings.map((r, i) => [
              ...(i === 0 ? [{ text: fmt(g.date), rowSpan: g.readings.length }] : []),
              formatTime12h(r.reading_time),
              ...VITAL_FIELDS.map(f => formatReadingValue(f, r[f.key])), r.notes || '—',
            ])) } },
      { title: rt('غازات الدم'), emptyText: rt('لا توجد قراءات غازات دم مسجلة'),
        table: { nowrap: true, align: ['start', 'start', 'start', ...ABG_FIELDS.map(() => 'center'), 'start'],
          headers: [rt('التاريخ'), rt('الوقت'), 'Mode', ...ABG_FIELDS.map(f => f.label), rt('ملاحظات')],
          rows: groupByDate(memberBloodGas(memberReport)).flatMap(g =>
            g.readings.map((r, i) => [
              ...(i === 0 ? [{ text: fmt(g.date), rowSpan: g.readings.length }] : []),
              formatTime12h(r.reading_time), r.mode || '—',
              ...ABG_FIELDS.map(f => r[f.key] || '—'), r.notes || '—',
            ])) } },
      { title: rt('رسم القلب'), emptyText: rt('لا توجد رسومات قلب مسجلة'), items: byType(['ecg']).map(item) },
      { title: rt('سجل الزيارات'), emptyText: rt('لا توجد زيارات مسجلة بعد'),
        items: (memberReport.visit_log || []).map(r => ({
          title: visitLine(r, rt), meta: [fmt(r.visit_date), r.visit_time ? formatTime12h(r.visit_time) : ''].filter(Boolean).join(' · '), body: '',
        })) },
      { title: rt('العادات الصحية والحالات المزمنة والوراثية'), emptyText: rt('لم يتم إدخال التاريخ المرضي بعد'),
        rows: [
          [rt('التدخين'), history.smoking_status || '—'],
          [rt('الكحول'), history.alcohol_use || '—'],
          [rt('النشاط البدني'), history.physical_activity || '—'],
          [rt('أمراض مزمنة'), history.chronic_conditions || '—'],
          [rt('أمراض وراثية'), history.genetic_conditions || '—'],
          [rt('ملاحظات'), history.general_notes || '—'],
          [rt('التاريخ العائلي'), (history.family_history || []).map(f => [f.disease, f.relation, f.notes].filter(Boolean).join(' · ')).join('؛ ') || '—'],
        ] },
      ...((memberReport.records || []).some(r => !known.includes(r.record_type))
        ? [{ title: rt('سجلات أخرى'), items: (memberReport.records || []).filter(r => !known.includes(r.record_type)).map(item) }]
        : []),
    ]
    printMedicalDocument({
      t: rt, lang: reportLang, title: rt('التقرير الطبي الشامل'),
      subtitle: `${m.full_name || ''}${m.relationship ? ` — ${rt(m.relationship)}` : ''}`,
      patientRows: [
        [rt('الاسم'), m.full_name || '—'],
        [rt('تاريخ الميلاد'), m.date_of_birth
          ? `${formatDob(m.date_of_birth)}${calcAge(m.date_of_birth) !== null ? ` (${rt('{count} سنة', { count: calcAge(m.date_of_birth) })})` : ''}`
          : '—'],
        [rt('فصيلة الدم'), m.blood_type || '—'],
        [rt('الهاتف'), m.phone || '—'],
        [rt('الطول / الوزن'), rt('{height} سم / {weight} كجم', { height: m.height || '—', weight: m.weight || '—' })],
        [rt('مؤشر الكتلة BMI'), m.bmi ? String(m.bmi) : '—'],
      ],
      sections,
    })
  }

  const loadMemberReport = async () => {
    const res = await fetch(API(`/members/${activeMember.id}/report`), { headers: authHeader() })
    const data = await res.json()
    if (data.success) setMemberReport(data)
    else setMsg({ type: 'error', text: data.error || t('تعذر إنشاء التقرير') })
  }

  const addGoal = async (e) => {
    e.preventDefault()
    try {
      const res = await fetch(API(`/groups/${activeGroup.id}/goals`), {
        method: 'POST', headers: authHeader(), body: JSON.stringify(goalForm)
      })
      const data = await res.json()
      if (data.success) {
        setMsg({ type: 'success', text: t('تم إضافة الهدف الصحي') })
        setShowGoalForm(false)
        loadGroup(activeGroup)
      }
    } catch { setMsg({ type: 'error', text: t('خطأ في الإضافة') }) }
  }

  const updateGoalProgress = async (goalId, progress, status) => {
    try {
      const res = await fetch(API(`/goals/${goalId}/progress`), {
        method: 'PUT', headers: authHeader(), body: JSON.stringify({ progress, status })
      })
      const data = await res.json()
      if (data.success) loadGroup(activeGroup)
    } catch (e) { console.error(e) }
  }

  const runAIAnalysis = async () => {
    setAiLoading(true)
    setAiAnalysis(null)
    try {
      const res = await fetch(API(`/groups/${activeGroup.id}/ai-analysis`), { headers: authHeader() })
      const data = await res.json()
      if (data.success) setAiAnalysis(data.analysis)
      else setMsg({ type: 'error', text: data.error || t('خطأ في التحليل') })
    } catch { setMsg({ type: 'error', text: t('خطأ في التحليل') }) }
    setAiLoading(false)
  }

  const relationships = ['أب', 'أم', 'أخ', 'أخت', 'ابن', 'بنت', 'زوج', 'زوجة', 'جد', 'جدة', 'عم', 'خال', 'آخر']
  const memberFormBlock = showMemberForm ? (
            <div className="bg-white rounded-xl shadow-sm border p-5 mb-6">
              <h3 className="font-bold text-gray-800 mb-4">{editingMemberId ? t('تعديل بيانات الفرد') : t('إضافة فرد جديد')}</h3>
              <form onSubmit={addMember} className="space-y-3">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {fixedGroup ? (
                    <div>
                      <Label>{t('الأسرة')}</Label>
                      <p className="rounded-md border px-3 py-2 text-sm font-bold" style={{ background: 'var(--surface-2)', borderColor: 'var(--border)' }}>{fixedGroup.name}</p>
                    </div>
                    ) : (
                    <div>
                      <Label>{t('الأسرة *')}</Label>
                      <select value={memberForm.group_id} onChange={e => setMemberForm(p => ({ ...p, group_id: e.target.value }))}
                        className="w-full border rounded-md px-3 py-2 text-sm" required>
                        <option value="">{t('اختر الأسرة')}</option>
                        {groups.map(g => <option key={g.id} value={g.id}>{g.name}</option>)}
                      </select>
                    </div>
                    )}

                  <div>
                    <Label>{t('الاسم الأول *')}</Label>
                    <Input value={memberForm.first_name} onChange={e => setMemberForm(p => ({ ...p, first_name: e.target.value }))} required />
                  </div>
                  <div>
                    <Label>{t('الاسم الأخير *')}</Label>
                    <Input value={memberForm.last_name} onChange={e => setMemberForm(p => ({ ...p, last_name: e.target.value }))} required />
                  </div>
                  <div>
                    <Label>{t('صلة القرابة *')}</Label>
                    <select value={memberForm.relationship} onChange={e => setMemberForm(p => ({ ...p, relationship: e.target.value }))}
                      className="w-full border rounded-md px-3 py-2 text-sm" required>
                      <option value="">{t('اختر الصلة')}</option>
                      {relationships.map(r => <option key={r} value={r}>{t(r)}</option>)}
                    </select>
                  </div>
                  <div>
                    <Label>{t('السن / تاريخ الميلاد')}</Label>
                    <AgeDobField id="member_date_of_birth" value={memberForm.date_of_birth}
                      onChange={v => setMemberForm(p => ({ ...p, date_of_birth: v }))} />
                  </div>
                  <div>
                    <Label>{t('الجنس')}</Label>
                    <select value={memberForm.gender} onChange={e => setMemberForm(p => ({ ...p, gender: e.target.value }))}
                      className="w-full border rounded-md px-3 py-2 text-sm">
                      <option value="">{t('اختر')}</option>
                      <option value="male">{t('ذكر')}</option>
                      <option value="female">{t('أنثى')}</option>
                    </select>
                  </div>
                  <div>
                    <Label>{t('فصيلة الدم')}</Label>
                    <select value={memberForm.blood_type} onChange={e => setMemberForm(p => ({ ...p, blood_type: e.target.value }))}
                      className="w-full border rounded-md px-3 py-2 text-sm">
                      <option value="">{t('غير محدد')}</option>
                      {['A+','A-','B+','B-','AB+','AB-','O+','O-'].map(bt => <option key={bt} value={bt}>{bt}</option>)}
                    </select>
                  </div>
                  <div>
                    <Label>{t('رقم الهاتف')}</Label>
                    <Input value={memberForm.phone} onChange={e => setMemberForm(p => ({ ...p, phone: e.target.value }))} />
                  </div>
                  <div>
                    <Label>{t('الطول (سم)')}</Label>
                    <Input type="number" min="30" max="250" step="0.1" placeholder="170" value={memberForm.height}
                      onChange={e => setMemberForm(p => ({ ...p, height: e.target.value }))} />
                  </div>
                  <div>
                    <Label>{t('الوزن (كجم)')}</Label>
                    <Input type="number" min="0.5" max="500" step="0.1" placeholder="70" value={memberForm.weight}
                      onChange={e => setMemberForm(p => ({ ...p, weight: e.target.value }))} />
                  </div>
                </div>
                {(() => { const b = bmiInfo(memberForm.height, memberForm.weight, calcAge(memberForm.date_of_birth)); return b.bmi !== null ? (
                  <p className="rounded-lg px-3 py-2 text-sm font-semibold" style={{ background: 'var(--surface-2)', color: 'var(--text)' }}>
                    {t('BMI {bmi} — {category}', { bmi: b.bmi, category: t(b.category) })}
                    <span className="block text-xs font-normal" style={{ color: 'var(--text-muted)' }}>{t(b.note)}</span>
                  </p>
                ) : null })()}
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                  {[['chronic_diseases', 'الأمراض المزمنة'], ['allergies', 'الحساسية'], ['current_medications', 'الأدوية الحالية']].map(([key, label]) => (
                    <div key={key}>
                      <Label>{t(label)}</Label>
                      <Input value={(memberForm[key] || []).join('، ')}
                        onChange={e => setMemberForm(p => ({ ...p, [key]: e.target.value.split(/[،,]/).map(v => v.trim()).filter(Boolean) }))}
                        placeholder={t('افصل بينها بفاصلة')} />
                    </div>
                  ))}
                </div>
                <div>
                  <Label>{t('ملاحظات صحية')}</Label>
                  <Input value={memberForm.notes} onChange={e => setMemberForm(p => ({ ...p, notes: e.target.value }))}
                    placeholder={t('أمراض مزمنة، حساسية، ملاحظات...')} />
                </div>
                {memberError && (
                  <p role="alert" className="rounded-lg border border-red-300 bg-red-50 px-3 py-2 text-sm font-semibold text-red-800">
                    {t(memberError)}<span className="block text-xs font-normal">{t('بياناتك كما كتبتها لم تُمسح — صحّح وحاول مرة أخرى.')}</span>
                  </p>
                )}
                <div className="flex gap-2">
                  <Button type="submit" disabled={saving} className="bg-green-600 hover:bg-green-700">{saving ? t('جارٍ الحفظ…') : editingMemberId ? t('حفظ التعديل') : t('إضافة')}</Button>
                  <Button type="button" variant="outline" onClick={() => { setShowMemberForm(false); setEditingMemberId(null) }}>{t('إلغاء')}</Button>
                </div>
              </form>
            </div>
          
  ) : null

  if (loading) return (
    <div className="min-h-screen flex items-center justify-center">
      <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600" />
    </div>
  )

  return (
    <div className="min-h-screen bg-gray-50 py-8">
      <div className="max-w-5xl mx-auto px-4">

        {linkRequests.length > 0 && (
          <div className="mb-6 space-y-3">
            {linkRequests.map(req => (
              <div key={req.id} className="rounded-2xl border p-4 shadow-sm"
                style={{ background: 'var(--surface)', borderColor: 'var(--brand)', color: 'var(--text)' }}>
                <p className="font-black">{t('طلب ربط عائلة برقم هاتفك')}</p>
                <p className="mt-1 text-sm" style={{ color: 'var(--text-muted)' }}>
                  {t('{name} أضاف رقم هاتفك كفرد في عائلته على صحتي. بقبولك يصلك إشعاره عند الطوارئ داخل البرنامج وبإشعار على جهازك — ولن تُشارك أي بيانات طبية.', { name: req.owner_name || t('أحد مستخدمي صحتي') })}
                </p>
                <div className="mt-3 flex gap-2">
                  <button type="button" onClick={() => decideLink(req.id, 'accept')}
                    className="rounded-xl px-5 py-2.5 text-sm font-bold transition active:scale-95"
                    style={{ background: 'var(--brand)', color: 'var(--brand-contrast)' }}>
                    {t('قبول الربط')}
                  </button>
                  <button type="button" onClick={() => decideLink(req.id, 'reject')}
                    className="rounded-xl border px-5 py-2.5 text-sm font-bold transition active:scale-95"
                    style={{ borderColor: 'var(--border)', color: 'var(--text-muted)' }}>
                    {t('رفض')}
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {qrSyncRequest && (
          <div className="mb-6 rounded-2xl border p-4 shadow-sm"
            style={{ background: 'var(--surface)', borderColor: 'var(--brand)', color: 'var(--text)' }}>
            <p className="flex items-center gap-2 font-black">
              <QrCode className="h-5 w-5" style={{ color: 'var(--brand)' }} />
              {t('موافقة على مزامنة ملفك الطبي')}
            </p>
            <p className="mt-1 text-sm" style={{ color: 'var(--text-muted)' }}>
              {t('{name} طلب مزامنة ملفك الطبي مع ملف فرد من عائلته ({relationship}) {direction}. المزامنة تضيف السجلات الناقصة فقط بلا حذف، ويمكنك فك الربط في أي وقت.', { name: qrSyncRequest.owner_name || t('أحد مستخدمي صحتي'), relationship: t(qrSyncRequest.relationship || ''), direction: directionLabel(qrSyncRequest.direction) })}
            </p>
            <div className="mt-3 flex gap-2">
              <button type="button" onClick={() => decideQrSync('accept')}
                className="rounded-xl px-5 py-2.5 text-sm font-bold transition active:scale-95"
                style={{ background: 'var(--brand)', color: 'var(--brand-contrast)' }}>
                {t('موافقة ومزامنة')}
              </button>
              <button type="button" onClick={() => decideQrSync('reject')}
                className="rounded-xl border px-5 py-2.5 text-sm font-bold transition active:scale-95"
                style={{ borderColor: 'var(--border)', color: 'var(--text-muted)' }}>
                {t('رفض')}
              </button>
            </div>
          </div>
        )}

        {incomingSync.length > 0 && (
          <div className="mb-6 space-y-3">
            {incomingSync.map(req => (
              <div key={req.id} className="rounded-2xl border p-4 shadow-sm"
                style={{ background: 'var(--surface)', borderColor: 'var(--brand)', color: 'var(--text)' }}>
                <p className="flex items-center gap-2 font-black">
                  <Link2 className="h-5 w-5" style={{ color: 'var(--brand)' }} />
                  {t('طلب مزامنة ملفك الطبي')}
                </p>
                <p className="mt-1 text-sm" style={{ color: 'var(--text-muted)' }}>
                  {t('{name} طلب مزامنة ملفك الطبي مع ملف فرد من عائلته ({relationship}) {direction}. لن تتم المزامنة إلا بموافقتك هنا على جهازك، وهي تضيف الناقص فقط بلا حذف، ويمكنك فك الربط في أي وقت.', { name: req.owner_name || t('أحد مستخدمي صحتي'), relationship: t(req.relationship || ''), direction: directionLabel(req.direction) })}
                </p>
                <div className="mt-3 flex gap-2">
                  <button type="button" onClick={() => syncAction(req.id, 'accept')}
                    className="rounded-xl px-5 py-2.5 text-sm font-bold transition active:scale-95"
                    style={{ background: 'var(--brand)', color: 'var(--brand-contrast)' }}>
                    {t('موافقة ومزامنة')}
                  </button>
                  <button type="button" onClick={() => syncAction(req.id, 'reject')}
                    className="rounded-xl border px-5 py-2.5 text-sm font-bold transition active:scale-95"
                    style={{ borderColor: 'var(--border)', color: 'var(--text-muted)' }}>
                    {t('رفض')}
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {linkedSync.filter(r => !r.is_owner).length > 0 && (
          <div className="mb-6 space-y-3">
            {linkedSync.filter(r => !r.is_owner).map(req => (
              <div key={req.id} className="rounded-2xl border p-4 shadow-sm"
                style={{ background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text)' }}>
                <p className="flex items-center gap-2 font-black">
                  <ShieldCheck className="h-5 w-5 text-green-600" />
                  {t('ملفك متزامن مع عائلة {name}', { name: req.owner_name })}
                </p>
                <p className="mt-1 text-sm" style={{ color: 'var(--text-muted)' }}>
                  {t('المزامنة {direction} وتضيف الناقص فقط بلا حذف.', { direction: directionLabel(req.direction) })}
                </p>
                <div className="mt-3 flex flex-wrap gap-2">
                  <button type="button" onClick={() => syncAction(req.id, 'sync-now')}
                    className="flex items-center gap-1.5 rounded-xl px-4 py-2.5 text-sm font-bold transition active:scale-95"
                    style={{ background: 'var(--brand)', color: 'var(--brand-contrast)' }}>
                    <RefreshCw className="h-4 w-4" /> {t('مزامنة الآن')}
                  </button>
                  <button type="button" onClick={() => { if (window.confirm(t('فك الربط يوقف المزامنة، وما نُسخ قبلًا يبقى في كل ملف. متأكد؟'))) syncAction(req.id, 'unlink') }}
                    className="flex items-center gap-1.5 rounded-xl border px-4 py-2.5 text-sm font-bold transition active:scale-95"
                    style={{ borderColor: 'var(--border)', color: 'var(--danger, #dc2626)' }}>
                    <Unlink className="h-4 w-4" /> {t('فك الربط')}
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Header */}
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            {view !== 'groups' && (
              <button onClick={() => {
                if (view === 'member-detail') setView('members')
                else setView('groups')
              }} className="text-gray-400 hover:text-gray-600 text-2xl">←</button>
            )}
            <div>
              <h1 className="text-3xl font-bold text-gray-900 flex items-center gap-2">
                <Users className="text-green-600" size={32} />
                {view === 'groups' && t('إدارة صحة الأسرة')}
                {view === 'members' && activeGroup?.name}
                {view === 'member-detail' && activeMember ? `${activeMember.first_name} ${activeMember.last_name}` : ''}
                {view === 'goals' && t('الأهداف الصحية')}
              </h1>
              <p className="text-gray-500 text-sm mt-1">{t('تتبع وإدارة الصحة لجميع أفراد الأسرة')}</p>
            </div>
          </div>
          {view === 'groups' && (
            <div className="flex gap-2">
              {groups.length > 0 && (
                <Button onClick={() => openMemberForm()} variant="outline" className="text-green-700 border-green-300">
                  <Plus size={18} className="ml-1" /> {t('إضافة فرد')}
                </Button>
              )}
              <Button onClick={() => { setEditingGroupId(null); setGroupForm({ name: '', description: '' }); setShowGroupForm(!showGroupForm) }} className="bg-green-600 hover:bg-green-700">
                <Plus size={18} className="ml-1" /> {t('أسرة جديدة')}
              </Button>
            </div>
          )}
          {view === 'members' && (
            <div className="flex gap-2">
              <Button onClick={() => setView('goals')} variant="outline" className="text-purple-600 border-purple-300">
                <Target size={16} className="ml-1" /> {t('الأهداف')}
              </Button>
              <Button onClick={runAIAnalysis} disabled={aiLoading} variant="outline" className="text-blue-600 border-blue-300">
                {aiLoading ? '⏳' : '🤖'} {t('تحليل ذكي')}
              </Button>
              <Button onClick={() => openMemberForm(activeGroup)} className="bg-green-600 hover:bg-green-700">
                <Plus size={18} className="ml-1" /> {t('إضافة فرد')}
              </Button>
            </div>
          )}
          {view === 'member-detail' && (
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => setReportLangOpen(true)} variant="outline" className="text-blue-600 border-blue-300">
                <FileText size={16} className="ml-1" /> {t('التقرير الشامل')}
              </Button>
              <Button onClick={() => document.getElementById('member-medical-file')?.scrollIntoView({ behavior: 'smooth', block: 'start' })} className="bg-blue-600 hover:bg-blue-700">
                <Plus size={18} className="ml-1" /> {t('إضافة سجل')}
              </Button>
            </div>
          )}
          {view === 'goals' && (
            <Button onClick={() => setShowGoalForm(!showGoalForm)} className="bg-purple-600 hover:bg-purple-700">
              <Plus size={18} className="ml-1" /> {t('هدف جديد')}
            </Button>
          )}
        </div>

        {msg && (
          <Alert className={`mb-4 ${msg.type === 'success' ? 'border-green-500 bg-green-50' : 'border-red-500 bg-red-50'}`}>
            <AlertDescription>{t(msg.text)}</AlertDescription>
          </Alert>
        )}

        {/* AI Analysis */}
        {aiAnalysis && view === 'members' && (
          <div className="bg-blue-50 border border-blue-200 rounded-xl p-5 mb-6">
            <div className="flex items-center justify-between mb-3">
              <h3 className="font-bold text-blue-800 flex items-center gap-2">
                <Brain size={20} /> {t('تحليل الذكاء الاصطناعي لصحة الأسرة')}
              </h3>
              <button onClick={() => setAiAnalysis(null)} className="text-gray-400 hover:text-gray-600"><X size={16} /></button>
            </div>
            <div className="text-sm text-gray-700 whitespace-pre-wrap leading-relaxed">{aiAnalysis}</div>
          </div>
        )}

        {/* ── Groups View ── */}
        {view === 'groups' && (
          <>
            {memberFormBlock}
            {showGroupForm && (
              <div className="bg-white rounded-xl shadow-sm border p-5 mb-6">
                <h3 className="font-bold text-gray-800 mb-4">{editingGroupId ? t('تعديل بيانات الأسرة') : t('إنشاء مجموعة أسرة جديدة')}</h3>
                <form onSubmit={createGroup} className="space-y-3">
                  <div>
                    <Label>{t('اسم الأسرة *')}</Label>
                    <Input value={groupForm.name} onChange={e => setGroupForm(p => ({ ...p, name: e.target.value }))}
                      placeholder={t('مثال: عائلة محمد')} required />
                  </div>
                  <div>
                    <Label>{t('وصف')}</Label>
                    <Input value={groupForm.description} onChange={e => setGroupForm(p => ({ ...p, description: e.target.value }))}
                      placeholder={t('وصف اختياري')} />
                  </div>
                  <div className="flex gap-2">
                    <Button type="submit" className="bg-green-600 hover:bg-green-700">{editingGroupId ? t('حفظ التعديل') : t('إنشاء')}</Button>
                    <Button type="button" variant="outline" onClick={() => { setShowGroupForm(false); setEditingGroupId(null) }}>{t('إلغاء')}</Button>
                  </div>
                </form>
              </div>
            )}
            {groups.length === 0 ? (
              <div className="bg-white rounded-xl p-12 text-center text-gray-400">
                <Users size={56} className="mx-auto mb-4 opacity-25" />
                <p className="text-lg font-medium">{t('لا توجد مجموعات أسرة بعد')}</p>
                <p className="text-sm mt-2">{t('أنشئ مجموعتك الأسرية لتتبع صحة جميع أفراد الأسرة')}</p>
                <Button onClick={() => setShowGroupForm(true)} className="mt-4 bg-green-600 hover:bg-green-700">
                  {t('إنشاء أول مجموعة')}
                </Button>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {groups.map(g => (
                  <div key={g.id} onClick={() => loadGroup(g)}
                    className="bg-white rounded-xl shadow-sm border border-gray-100 p-5 cursor-pointer hover:border-green-300 hover:shadow-md transition-all">
                    <div className="flex items-center gap-3 mb-3">
                      <div className="w-12 h-12 bg-green-100 rounded-xl flex items-center justify-center">
                        <Users size={24} className="text-green-600" />
                      </div>
                      <div className="flex-1 min-w-0">
                        <h3 className="font-bold text-gray-800">{g.name}</h3>
                        {g.description && <p className="text-sm text-gray-500">{g.description}</p>}
                      </div>
                      <div className="flex gap-1 shrink-0">
                        <button onClick={(e) => { e.stopPropagation(); openMemberForm(g) }}
                          title={t('إضافة فرد لهذه الأسرة')}
                          className="flex items-center gap-1 rounded-lg px-2 py-1.5 text-xs font-bold text-green-700 hover:bg-green-50 transition-colors">
                          <Plus size={14} /> {t('إضافة فرد')}
                        </button>
                        <button onClick={(e) => { e.stopPropagation(); editGroup(g) }}
                          title={t('تعديل الاسم والبيانات')}
                          className="p-2 text-gray-400 hover:text-blue-600 hover:bg-blue-50 rounded-lg transition-colors">
                          <Pencil size={16} />
                        </button>
                        <button onClick={(e) => { e.stopPropagation(); deleteGroup(g) }}
                          title={t('حذف المجموعة')}
                          className="p-2 text-gray-400 hover:text-red-600 hover:bg-red-50 rounded-lg transition-colors">
                          <Trash2 size={16} />
                        </button>
                      </div>
                    </div>
                    <div className="flex items-center justify-between text-sm text-gray-400">
                      <span><User size={14} className="inline ml-1" />{t('{count} فرد', { count: g.members_count })}</span>
                      <span className="text-green-500">{t('اضغط للعرض ←')}</span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </>
        )}

        {/* ── Members View ── */}
        {view === 'members' && (
          <>
            {(() => {
              const seen = {}
              members.forEach(m => {
                const key = `${(m.full_name || '').trim().toLowerCase()}|${(m.phone || '').replace(/\D/g, '')}`
                seen[key] = (seen[key] || 0) + 1
              })
              const dupes = members.filter(m => seen[`${(m.full_name || '').trim().toLowerCase()}|${(m.phone || '').replace(/\D/g, '')}`] > 1)
              const names = [...new Set(dupes.map(m => m.full_name))]
              return names.length > 0 ? (
                <Alert className="mb-4 border-amber-500 bg-amber-50">
                  <AlertDescription>
                    {t('يبدو أن هؤلاء الأفراد مكررون في هذه الأسرة: {names}. راجعهم واحذف النسخة الزائدة يدويًا من زر الحذف — لن نحذف شيئًا تلقائيًا.', { names: names.join(t('، ')) })}
                  </AlertDescription>
                </Alert>
              ) : null
            })()}
            {memberFormBlock}
            {members.length === 0 ? (
              <div className="bg-white rounded-xl p-10 text-center text-gray-400">
                <User size={48} className="mx-auto mb-3 opacity-25" />
                <p>{t('لا يوجد أفراد في هذه المجموعة')}</p>
                <Button onClick={() => openMemberForm(activeGroup)} className="mt-3 bg-green-600 hover:bg-green-700">
                  {t('إضافة أول فرد')}
                </Button>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {members.map(m => (
                    <div key={m.id} onClick={() => loadMember(m)}
                    className="bg-white rounded-xl shadow-sm border border-gray-100 p-5 cursor-pointer hover:border-blue-300 hover:shadow-md transition-all">
                    <div className="flex items-start justify-between gap-3 mb-3">
                      <div className="flex items-center gap-3">
                        <div className={`w-12 h-12 rounded-xl flex items-center justify-center ${m.gender === 'female' ? 'bg-pink-100' : 'bg-blue-100'}`}>
                          <User size={24} className={m.gender === 'female' ? 'text-pink-600' : 'text-blue-600'} />
                        </div>
                        <div>
                          <h3 className="font-bold text-gray-800">{m.full_name}</h3>
                          <p className="text-sm text-gray-500">{t(m.relationship)}{m.age ? t(' — {age} سنة', { age: m.age }) : ''}</p>
                        </div>
                      </div>
                      <div className="flex gap-1">
                        <button onClick={e => { e.stopPropagation(); loadMember(m).then(() => setTimeout(() => document.getElementById('member-medical-file')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 80)) }} className="flex items-center gap-1 rounded-lg px-2 py-1.5 text-xs font-bold text-blue-700 hover:bg-blue-50" title={t('الملف الطبي للفرد')}><FileText size={14} /> {t('ملفه الطبي')}</button>
                        <button onClick={e => { e.stopPropagation(); editMember(m) }} className="rounded-lg p-2 text-gray-400 hover:bg-blue-50 hover:text-blue-600" title={t('تعديل')}><Pencil size={16} /></button>
                        <button onClick={e => { e.stopPropagation(); deleteMember(m) }} className="rounded-lg p-2 text-gray-400 hover:bg-red-50 hover:text-red-600" title={t('حذف')}><Trash2 size={16} /></button>
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-2 text-xs">
                      {m.blood_type && <span className="bg-red-100 text-red-600 px-2 py-1 rounded-full">{m.blood_type}</span>}
                      {m.chronic_diseases?.length > 0 && (
                        <span className="bg-orange-100 text-orange-600 px-2 py-1 rounded-full">
                          {t('{count} أمراض مزمنة', { count: m.chronic_diseases.length })}
                        </span>
                      )}
                      {m.current_medications?.length > 0 && (
                        <span className="bg-purple-100 text-purple-600 px-2 py-1 rounded-full">
                          {t('{count} دواء', { count: m.current_medications.length })}
                        </span>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </>
        )}

        {/* ── Member Detail View: نفس شكل ملف المريض في الصورة ── */}
        {view === 'member-detail' && activeMember && (() => {
          const bmi = bmiInfo(activeMember.height, activeMember.weight, activeMember.age)
          const chip = "flex items-center gap-1.5 rounded-lg border px-3 py-2 shadow-sm"
          const chipStyle = { background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text)' }
          return (
          <>
            <Card className="mb-6 border-blue-100 bg-gradient-to-l from-blue-50 to-white shadow-sm">
              <CardContent className="p-4">
                <div className="flex items-start justify-between gap-4">
                  <div className="flex flex-1 flex-wrap items-center gap-3">
                    <div className={chip} style={chipStyle}>
                      <User className="h-4 w-4 text-blue-500" />
                      <span className="text-sm font-semibold">{activeMember.full_name}</span>
                      {activeMember.age != null && <span className="text-xs" style={{ color: 'var(--text-muted)' }}>({t('{age} سنة', { age: activeMember.age })})</span>}
                    </div>
                    {activeMember.blood_type && (
                      <div className={chip} style={chipStyle}>
                        <Droplets className="h-4 w-4 text-red-500" />
                        <span className="text-sm font-bold">{activeMember.blood_type}</span>
                      </div>
                    )}
                    {activeMember.height && (
                      <div className={chip} style={chipStyle}>
                        <Ruler className="h-4 w-4 text-teal-500" />
                        <span className="text-sm">{t('{height} سم', { height: activeMember.height })}</span>
                      </div>
                    )}
                    {activeMember.weight && (
                      <div className={chip} style={chipStyle}>
                        <Weight className="h-4 w-4 text-orange-500" />
                        <span className="text-sm">{t('{weight} كجم', { weight: activeMember.weight })}</span>
                      </div>
                    )}
                    {bmi.bmi !== null && (
                      <div className={chip} style={chipStyle} title={t(bmi.note)}>
                        <Activity className="h-4 w-4 text-indigo-500" />
                        <span className="text-sm">{t('BMI {bmi} — {category}', { bmi: bmi.bmi, category: t(bmi.category) })}</span>
                      </div>
                    )}
                    {activeMember.date_of_birth && (
                      <div className={chip} style={chipStyle}>
                        <CalendarDays className="h-4 w-4 text-violet-500" />
                        <span className="text-sm">{formatDob(activeMember.date_of_birth)}</span>
                      </div>
                    )}
                    {activeMember.phone && (
                      <div className={chip} style={chipStyle}>
                        <Phone className="h-4 w-4 text-emerald-500" />
                        <span className="text-sm" dir="ltr">{activeMember.phone}</span>
                      </div>
                    )}
                    {(activeMember.allergies || []).length > 0 && (
                      <div className="flex items-center gap-1.5 rounded-lg border border-red-200 bg-red-50 px-3 py-2 shadow-sm">
                        <AlertTriangle className="h-4 w-4 text-red-500" />
                        <span className="text-sm font-medium text-red-700">{t('حساسية: {list}', { list: activeMember.allergies.join('، ') })}</span>
                      </div>
                    )}
                  </div>
                  <Button size="sm" variant="outline" onClick={() => editMember(activeMember)} className="shrink-0">
                    <Pencil className="ml-1 h-3.5 w-3.5" /> {t('تعديل')}
                  </Button>
                </div>
                {bmi.bmi !== null && <p className="mt-2 text-xs text-gray-500">{t(bmi.note)}</p>}
                {activeMember.notes && <p className="mt-3 rounded-lg bg-gray-50 p-3 text-sm text-gray-600">📋 {activeMember.notes}</p>}
              </CardContent>
            </Card>

            {memberFormBlock}

            {/* مزامنة ملف الفرد مع حسابه بالرقم القومي بموافقته */}
            <div className="mb-6 rounded-2xl border p-4 shadow-sm"
              style={{ background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text)' }}>
              <p className="flex items-center gap-2 font-black">
                <Link2 className="h-5 w-5" style={{ color: 'var(--brand)' }} />
                {t('مزامنة الملف الطبي مع حساب الفرد')}
              </p>
              {memberSync?.status === 'accepted' ? (
                <>
                  <p className="mt-1 flex items-center gap-1.5 text-sm" style={{ color: 'var(--text-muted)' }}>
                    <ShieldCheck className="h-4 w-4 text-green-600" />
                    {t('مرتبط ومتزامن {direction}. المزامنة تضيف الناقص فقط بلا حذف، وتتم تلقائيًا عند فتح الملف.', { direction: directionLabel(memberSync.direction) })}
                  </p>
                  {memberSync.last_synced_at && (
                    <p className="mt-1 text-xs" style={{ color: 'var(--text-muted)' }}>
                      {t('آخر مزامنة: {time}', { time: new Date(memberSync.last_synced_at + 'Z').toLocaleString('ar-EG-u-ca-gregory-nu-latn') })}
                      {memberSync.last_result?.conflicts_kept > 0 && ` — ${t('سجلات متعارضة بقيت في الطرفين: {count}', { count: memberSync.last_result.conflicts_kept })}`}
                    </p>
                  )}
                  <div className="mt-3 flex flex-wrap gap-2">
                    <button type="button" onClick={() => syncAction(memberSync.id, 'sync-now').then(() => loadMember(activeMember))}
                      className="flex items-center gap-1.5 rounded-xl px-4 py-2.5 text-sm font-bold transition active:scale-95"
                      style={{ background: 'var(--brand)', color: 'var(--brand-contrast)' }}>
                      <RefreshCw className="h-4 w-4" /> {t('مزامنة الآن')}
                    </button>
                    <button type="button" onClick={() => { if (window.confirm(t('فك الربط يوقف المزامنة، وما نُسخ قبلًا يبقى في كل ملف. متأكد؟'))) syncAction(memberSync.id, 'unlink') }}
                      className="flex items-center gap-1.5 rounded-xl border px-4 py-2.5 text-sm font-bold transition active:scale-95"
                      style={{ borderColor: 'var(--border)', color: 'var(--danger, #dc2626)' }}>
                      <Unlink className="h-4 w-4" /> {t('فك الربط')}
                    </button>
                  </div>
                </>
              ) : memberSync?.status === 'pending' ? (
                <>
                  <p className="mt-1 text-sm" style={{ color: 'var(--text-muted)' }}>
                    {t('طلب المزامنة {direction} بانتظار موافقة صاحب الحساب على جهازه، أو اعرض له رمز QR ليمسحه بهاتفه وهو مسجل دخوله.', { direction: directionLabel(memberSync.direction) })}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <button type="button" onClick={() => showSyncQr(memberSync.id)}
                      className="flex items-center gap-1.5 rounded-xl px-4 py-2.5 text-sm font-bold transition active:scale-95"
                      style={{ background: 'var(--brand)', color: 'var(--brand-contrast)' }}>
                      <QrCode className="h-4 w-4" /> {t('عرض رمز QR للموافقة')}
                    </button>
                    <button type="button" onClick={() => syncAction(memberSync.id, 'cancel')}
                      className="rounded-xl border px-4 py-2.5 text-sm font-bold transition active:scale-95"
                      style={{ borderColor: 'var(--border)', color: 'var(--text-muted)' }}>
                      {t('إلغاء الطلب')}
                    </button>
                  </div>
                  {syncQr && (
                    <div className="mt-4 flex flex-col items-center gap-2">
                      <img src={`data:image/png;base64,${syncQr.qr_base64}`} alt={t('رمز QR لموافقة المزامنة')}
                        className="h-56 w-56 rounded-2xl border bg-white p-2" style={{ borderColor: 'var(--border)' }} />
                      <p className="text-center text-xs" style={{ color: 'var(--text-muted)' }}>
                        {t('يمسحه صاحب الحساب بهاتفه وهو مسجل دخوله، ثم يختار الموافقة على جهازه. الرمز صالح {minutes} دقائق ولمرة واحدة.', { minutes: syncQr.ttl_minutes })}
                      </p>
                    </div>
                  )}
                </>
              ) : (
                <>
                  <p className="mt-1 text-sm" style={{ color: 'var(--text-muted)' }}>
                    {t('إن كان للفرد حساب في صحتي برقمه القومي، اطلب مزامنة ملفه هنا مع ملفه. لن تتم المزامنة إلا بموافقته الصريحة على جهازه أو بمسح رمز QR تعرضه له، والرقم القومي وحده لا يكشف أي بيانات.')}
                  </p>
                  <form onSubmit={requestSync} className="mt-3 flex flex-wrap items-end gap-2">
                    <div className="min-w-56 flex-1">
                      <Label>{t('الرقم القومي للفرد')}</Label>
                      <Input inputMode="numeric" dir="ltr" maxLength={14} required
                        placeholder="14 رقمًا" value={syncForm.national_id}
                        onChange={e => setSyncForm(p => ({ ...p, national_id: e.target.value.replace(/[^\d٠-٩]/g, '') }))} />
                    </div>
                    <div>
                      <Label>{t('اتجاه المزامنة')}</Label>
                      <select value={syncForm.direction}
                        onChange={e => setSyncForm(p => ({ ...p, direction: e.target.value }))}
                        className="w-full rounded-md border px-3 py-2 text-sm" style={{ background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text)' }}>
                        <option value="both">{t('في الاتجاهين')}</option>
                        <option value="to_patient">{t('من ملف الفرد إلى ملف صاحب الحساب')}</option>
                        <option value="to_family">{t('من ملف صاحب الحساب إلى ملف الفرد')}</option>
                      </select>
                    </div>
                    <Button type="submit" className="bg-blue-600 hover:bg-blue-700">{t('طلب المزامنة')}</Button>
                  </form>
                </>
              )}
            </div>

            {/* تبويبات الفرد هي تبويبات ملف المريض نفسها: نفس الفتح والعرض والإدخال */}
            <div id="member-medical-file">
              <MemberMedicalFile memberId={activeMember.id} />
            </div>
          </>
          )
        })()}

        {/* ── Goals View ── */}
        {view === 'goals' && (
          <>
            {showGoalForm && (
              <div className="bg-white rounded-xl shadow-sm border p-5 mb-6">
                <h3 className="font-bold text-gray-800 mb-4">{t('إضافة هدف صحي')}</h3>
                <form onSubmit={addGoal} className="space-y-3">
                  <div>
                    <Label>{t('عنوان الهدف *')}</Label>
                    <Input value={goalForm.title} onChange={e => setGoalForm(p => ({ ...p, title: e.target.value }))}
                      placeholder={t('مثال: المشي 30 دقيقة يومياً')} required />
                  </div>
                  <div>
                    <Label>{t('الوصف')}</Label>
                    <Input value={goalForm.description} onChange={e => setGoalForm(p => ({ ...p, description: e.target.value }))} />
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <Label>{t('تاريخ الهدف')}</Label>
                      <Input type="date" value={goalForm.target_date} onChange={e => setGoalForm(p => ({ ...p, target_date: e.target.value }))} />
                    </div>
                    <div>
                      <Label>{t('لفرد محدد (اختياري)')}</Label>
                      <select value={goalForm.member_id} onChange={e => setGoalForm(p => ({ ...p, member_id: e.target.value }))}
                        className="w-full border rounded-md px-3 py-2 text-sm">
                        <option value="">{t('للأسرة كلها')}</option>
                        {members.map(m => <option key={m.id} value={m.id}>{m.full_name}</option>)}
                      </select>
                    </div>
                  </div>
                  <div className="flex gap-2">
                    <Button type="submit" className="bg-purple-600 hover:bg-purple-700">{t('إضافة هدف')}</Button>
                    <Button type="button" variant="outline" onClick={() => setShowGoalForm(false)}>{t('إلغاء')}</Button>
                  </div>
                </form>
              </div>
            )}
            {goals.length === 0 ? (
              <div className="bg-white rounded-xl p-10 text-center text-gray-400">
                <Target size={48} className="mx-auto mb-3 opacity-25" />
                <p>{t('لا توجد أهداف صحية بعد')}</p>
              </div>
            ) : (
              <div className="space-y-3">
                {goals.map(g => (
                  <div key={g.id} className="bg-white rounded-xl shadow-sm border border-gray-100 p-5">
                    <div className="flex items-center justify-between mb-3">
                      <div>
                        <h4 className="font-semibold text-gray-800">{g.title}</h4>
                        {g.description && <p className="text-sm text-gray-500">{g.description}</p>}
                      </div>
                      <span className={`text-xs px-2 py-1 rounded-full ${g.status === 'completed' ? 'bg-green-100 text-green-600' : 'bg-blue-100 text-blue-600'}`}>
                        {g.status === 'completed' ? t('✓ مكتمل') : t('نشط')}
                      </span>
                    </div>
                    <div className="space-y-2">
                      <div className="flex items-center justify-between text-sm text-gray-500">
                        <span>{t('التقدم')}</span><span>{g.progress}%</span>
                      </div>
                      <div className="w-full bg-gray-100 rounded-full h-2">
                        <div className={`h-2 rounded-full ${g.progress >= 100 ? 'bg-green-500' : 'bg-blue-500'}`}
                          style={{ width: `${g.progress}%` }} />
                      </div>
                      {g.status !== 'completed' && (
                        <div className="flex gap-2 mt-2">
                          {[25, 50, 75, 100].map(p => (
                            <button key={p} onClick={() => updateGoalProgress(g.id, p, p === 100 ? 'completed' : 'active')}
                              className={`text-xs px-2 py-1 rounded border ${g.progress >= p ? 'bg-blue-500 text-white border-blue-500' : 'text-gray-400 border-gray-200'}`}>
                              {p}%
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                    {g.target_date && <p className="text-xs text-gray-400 mt-2">{t('📅 الهدف بتاريخ: {date}', { date: g.target_date })}</p>}
                  </div>
                ))}
              </div>
            )}
          </>
        )}

      </div>
      <ReportLanguageDialog open={reportLangOpen}
        onClose={() => setReportLangOpen(false)}
        onChoose={async (next) => {
          const translator = await loadTranslator(next)
          setRt(() => translator)
          setReportLang(next)
          setReportLangOpen(false)
          if (!memberReport) loadMemberReport()
        }} />
      {memberReport && (
        <div className="fixed inset-0 z-[60] overflow-y-auto bg-black/50 p-4">
          <div dir={reportLang === 'en' ? 'ltr' : 'rtl'} lang={reportLang}
            className="mx-auto my-8 max-w-2xl rounded-2xl bg-white p-6 shadow-2xl">
            <div className="mb-5 flex items-start justify-between gap-4">
              <div>
                <h2 className="text-xl font-bold">{rt('التقرير الطبي الشامل')}</h2>
                <p className="text-sm text-gray-500">{memberReport.member.full_name} — {rt(memberReport.member.relationship)}</p>
              </div>
              <div className="flex gap-2">
                <button onClick={() => setReportLangOpen(true)} className="rounded-lg border px-3 py-2 text-sm">{rt('تغيير لغة التقرير')}</button>
                <button onClick={printMemberReport} className="rounded-lg border px-3 py-2 text-sm"><Printer size={15} className="ml-1 inline" /> {rt('طباعة')}</button>
                <button onClick={() => setMemberReport(null)}><X /></button>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3 rounded-xl bg-gray-50 p-4 text-sm md:grid-cols-4">
              <span>{rt('تاريخ الميلاد')}: {memberReport.member.date_of_birth ? `${formatDob(memberReport.member.date_of_birth)}${calcAge(memberReport.member.date_of_birth) !== null ? ` (${rt('{count} سنة', { count: calcAge(memberReport.member.date_of_birth) })})` : ''}` : '—'}</span>
              <span>{rt('الهاتف: {phone}', { phone: memberReport.member.phone || '—' })}</span>
              <span>{rt('الفصيلة: {bloodType}', { bloodType: memberReport.member.blood_type || '—' })}</span>
              <span>{rt('الجنس: {gender}', { gender: memberReport.member.gender || '—' })}</span>
              <span>{rt('الطول')}: {memberReport.member.height ? rt('{height} سم', { height: memberReport.member.height }) : '—'}</span>
              <span>{rt('الوزن')}: {memberReport.member.weight ? rt('{weight} كجم', { weight: memberReport.member.weight }) : '—'}</span>
              <span>BMI: {memberReport.member.bmi ? String(memberReport.member.bmi) : '—'}</span>
            </div>
            {memberReport.visit_log?.length > 0 && (
              <div className="mt-5">
                <h3 className="mb-2 font-bold">{rt('سجل الزيارات')}</h3>
                <div className="space-y-2">
                  {memberReport.visit_log.map(r => (
                    <div key={r.id} className="rounded-xl border p-3 text-sm">
                      <b>{r.visit_date || '—'}{r.visit_time ? ` · ${formatTime12h(r.visit_time)}` : ''}</b>
                      <span> — {visitLine(r, t)}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
            {memberReport.vital_signs?.length > 0 && (
              <div className="mt-5">
                <h3 className="mb-2 font-bold">{rt('العلامات الحيوية')}</h3>
                <VitalSignsTable items={memberReport.vital_signs} t={t} />
              </div>
            )}
            {memberBloodGas(memberReport).length > 0 && (
              <div className="mt-5">
                <h3 className="mb-2 font-bold">{rt('غازات الدم')}</h3>
                <BloodGasTable items={memberBloodGas(memberReport)} t={t} />
              </div>
            )}
            <div className="mt-5 space-y-3">
              {memberReport.records.filter(record => record.record_type !== 'blood_gas' && (record.record_type !== 'vaccination' || (calcAge(memberReport.member.date_of_birth) !== null && calcAge(memberReport.member.date_of_birth) < 18))).length ? memberReport.records.filter(record => record.record_type !== 'blood_gas' && (record.record_type !== 'vaccination' || (calcAge(memberReport.member.date_of_birth) !== null && calcAge(memberReport.member.date_of_birth) < 18))).map(record => (
                <div key={record.id} className="rounded-xl border p-3 text-sm">
                  <div className="flex justify-between gap-3"><b>{record.title}</b><span className="text-gray-400">{record.date}</span></div>
                  {record.description && <p className="mt-1 text-gray-600">{record.description}</p>}
                  {record.details && Object.entries(record.details)
                    .filter(([k, v]) => v && typeof v !== 'object' && !k.includes('attachment') && k !== '_sync_key')
                    .map(([k, v]) => (
                    <p key={k} className="mt-1 text-gray-600"><b>{rt(REPORT_FIELD_LABELS[k] || k)}:</b> {String(v)}</p>
                  ))}
                  {record.next_due_date && <p className="mt-1 text-xs text-orange-600">{rt('المتابعة: {date}', { date: record.next_due_date })}</p>}
                </div>
              )) : <p className="text-center text-gray-400">{rt('لا توجد سجلات صحية')}</p>}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
