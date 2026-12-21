import { useState, useEffect } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import AgeDobField from '../components/AgeDobField'
import VitalSignsSection, { VitalSignsTable } from '../components/VitalSignsSection'
import VisitLogSection, { visitLine } from '../components/VisitLogSection'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../components/ui/tabs'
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
  Stethoscope, Droplets, Ruler, Weight, Phone, CalendarDays
} from 'lucide-react'

const API = (path) => `/api/family${path}`
const authHeader = () => ({ 'Content-Type': 'application/json', Authorization: `Bearer ${localStorage.getItem('token')}` })

export default function FamilyHealthPage() {
  const { t } = useLanguage()
  const [groups, setGroups] = useState([])
  const [activeGroup, setActiveGroup] = useState(null)
  const [members, setMembers] = useState([])
  const [goals, setGoals] = useState([])
  const [activeMember, setActiveMember] = useState(null)
  const [memberRecords, setMemberRecords] = useState([])
  const [aiAnalysis, setAiAnalysis] = useState(null)
  const [aiLoading, setAiLoading] = useState(false)
  const [loading, setLoading] = useState(true)
  const [msg, setMsg] = useState(null)
  const [view, setView] = useState('groups')  // groups | members | member-detail | goals

  // Forms
  const [showGroupForm, setShowGroupForm] = useState(false)
  const [showMemberForm, setShowMemberForm] = useState(false)
  const [showRecordForm, setShowRecordForm] = useState(false)
  const [showGoalForm, setShowGoalForm] = useState(false)
  const [editingMemberId, setEditingMemberId] = useState(null)
  const [editingGroupId, setEditingGroupId] = useState(null)
  const [editingRecordId, setEditingRecordId] = useState(null)
  const [memberReport, setMemberReport] = useState(null)
  const [fixedGroup, setFixedGroup] = useState(null)  // أسرة محددة عند الإضافة من داخلها
  const [linkRequests, setLinkRequests] = useState([])
  const [activeMemberTab, setActiveMemberTab] = useState('diseases')

  const [groupForm, setGroupForm] = useState({ name: '', description: '' })
  const [saving, setSaving] = useState(false)
  const [memberForm, setMemberForm] = useState({
    group_id: '', first_name: '', last_name: '', relationship: '', date_of_birth: '',
    gender: '', blood_type: '', phone: '', height: '', weight: '', chronic_diseases: [], allergies: [], current_medications: [], notes: ''
  })
  const [recordForm, setRecordForm] = useState({
    record_type: 'checkup', title: '', description: '', date: '', next_due_date: '', doctor_name: '', hospital_name: '', details: {}
  })
  const [goalForm, setGoalForm] = useState({ title: '', description: '', target_date: '', member_id: '' })

  useEffect(() => { fetchGroups(); fetchLinkRequests() }, [])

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
      const data = await res.json()
      if (data.success) {
        setLinkRequests(list => list.filter(r => r.id !== id))
        setMsg({ type: 'success', text: data.message })
      }
    } catch (e) { console.error(e) }
  }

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
      if (data.success) { setMemberRecords(data.records); if (data.member) setActiveMember(data.member) }
    } catch (e) { console.error(e) }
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
    const targetGroupId = memberForm.group_id || activeGroup?.id
    if (!editingMemberId && !targetGroupId) {
      setMsg({ type: 'error', text: t('أنشئ أسرة أولًا ثم أضف الفرد إليها') })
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
        setMsg({ type: 'error', text: data.error || t('خطأ في الإضافة') })
      }
    } catch { setMsg({ type: 'error', text: t('خطأ في الإضافة') }) }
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

  const addRecord = async (e) => {
    e.preventDefault()
    try {
      const path = editingRecordId ? `/members/${activeMember.id}/records/${editingRecordId}` : `/members/${activeMember.id}/records`
      const res = await fetch(API(path), {
        method: editingRecordId ? 'PUT' : 'POST', headers: authHeader(),
        body: JSON.stringify({ ...recordForm,
          title: recordForm.title || Object.values(recordForm.details || {}).find(v => v) || '' })
      })
      const data = await res.json()
      if (data.success) {
        setMsg({ type: 'success', text: editingRecordId ? t('تم تعديل السجل الصحي') : t('تم إضافة السجل الصحي') })
        setShowRecordForm(false)
        setEditingRecordId(null)
        loadMember(activeMember)
      }
    } catch { setMsg({ type: 'error', text: t('خطأ في الإضافة') }) }
  }

  const editRecord = (record) => {
    setEditingRecordId(record.id)
    setRecordForm({
      record_type: record.record_type || 'checkup', title: record.title || '',
      description: record.description || '', date: record.date || '',
      next_due_date: record.next_due_date || '', doctor_name: record.doctor_name || '',
      hospital_name: record.hospital_name || '', details: record.details || {}
    })
    setShowRecordForm(true)
  }

  const deleteRecord = async (record) => {
    if (!window.confirm(t('حذف هذا السجل الصحي؟'))) return
    const res = await fetch(API(`/members/${activeMember.id}/records/${record.id}`), { method: 'DELETE', headers: authHeader() })
    const data = await res.json()
    if (data.success) { setMsg({ type: 'success', text: t('تم حذف السجل') }); loadMember(activeMember) }
    else setMsg({ type: 'error', text: data.error || t('تعذر حذف السجل') })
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
  const recordTypes = [
    { value: 'checkup', label: 'فحص دوري' },
    { value: 'disease', label: 'مرض / تشخيص' },
    { value: 'surgery', label: 'عملية جراحية' },
    { value: 'vaccination', label: 'تطعيم' },
    { value: 'test', label: 'تحليل / فحص' },
    { value: 'radiology', label: 'أشعة' },
    { value: 'medication', label: 'دواء' },
    { value: 'ecg', label: 'رسم قلب' },
    { value: 'blood_gas', label: 'غازات دم' },
    { value: 'vital_signs', label: 'علامات حيوية' },
    { value: 'allergy', label: 'حساسية' },
    { value: 'visit', label: 'زيارة طبية' },
    { value: 'note', label: 'ملاحظة' },
  ]


  // حقول كل تبويب بنفس نموذج ملف المريض بالضبط (نفس الحقول والتسميات)
  const memberRecordFields = {
    disease: ['اسم المرض *', 'رمز ICD', 'الحالة', 'الشدة', 'الطبيب المعالج', 'المستشفى / العيادة', 'ملخص العلاج', 'ملاحظات'],
    surgery: ['اسم العملية *', 'نوع العملية', 'الجراح', 'المستشفى', 'نوع التخدير', 'النتيجة', 'مضاعفات (إن وجدت)', 'ملاحظات ما بعد العملية'],
    allergy: ['المسبب للحساسية *', 'الشدة', 'رد الفعل', 'ملاحظات'],
    medication: ['اسم الدواء *', 'الجرعة *', 'التكرار *', 'الشكل', 'المدة', 'تعليمات خاصة'],
    vaccination: ['اسم التطعيم *', 'المرض الذي يقي منه', 'رقم الجرعة', 'إجمالي الجرعات', 'الجهة المقدِّمة (مستشفى / مركز صحي)', 'موضع الحقن', 'رقم دفعة اللقاح', 'تفاعل ما بعد التطعيم (إن وجد)', 'ملاحظات'],
    test: ['اسم التحليل *', 'التصنيف', 'اسم المعمل', 'الطبيب الطالب', 'قيمة النتيجة', 'الوحدة', 'المجال الطبيعي', 'الحالة', 'التفسير'],
    radiology: ['نوع الأشعة *', 'الجزء المصوَّر *', 'المركز / المستشفى', 'طبيب الأشعة', 'الطبيب الطالب', 'سبب الطلب', 'النتائج', 'التفسير النهائي', 'التوصيات'],
    ecg: ['المركز / المستشفى', 'الطبيب المعالج', 'النتائج / الملاحظات'],
    blood_gas: ['وضع التنفس (Mode)', 'pH', 'pCO2', 'HCO3', 'O2', 'SpO2', 'K', 'Lactate', 'ملاحظات'],
    visit: ['طبيب / تخصص أو فحص *', 'المكان', 'السبب', 'النتيجة / ملاحظات'],
  }

  // ملف فرد الأسرة بنفس تبويبات ملف المريض في الصورة تمامًا
  const memberTabs = [
    { id: 'diseases', label: 'الأمراض', icon: <Activity className="w-4 h-4" />, types: ['disease'], addType: 'disease', listKey: 'chronic_diseases', listLabel: 'الأمراض المزمنة' },
    { id: 'surgeries', label: 'العمليات', icon: <Stethoscope className="w-4 h-4" />, types: ['surgery'], addType: 'surgery' },
    { id: 'allergies', label: 'الحساسية', icon: <AlertTriangle className="w-4 h-4" />, types: ['allergy'], addType: 'allergy', listKey: 'allergies', listLabel: 'الحساسية' },
    { id: 'medications', label: 'الأدوية', icon: <Pill className="w-4 h-4" />, types: ['medication'], addType: 'medication', listKey: 'current_medications', listLabel: 'الأدوية الحالية' },
    { id: 'vaccinations', label: 'التطعيمات', icon: <Syringe className="w-4 h-4" />, types: ['vaccination'], addType: 'vaccination' },
    { id: 'lab_tests', label: 'التحاليل', icon: <FlaskConical className="w-4 h-4" />, types: ['test'], addType: 'test' },
    { id: 'vital_signs', label: 'العلامات الحيوية', icon: <Heart className="w-4 h-4" />, types: ['vital_signs'], addType: null },
    { id: 'blood_gas', label: 'غازات الدم', icon: <Activity className="w-4 h-4" />, types: ['blood_gas'], addType: 'blood_gas' },
    { id: 'ecg', label: 'رسم القلب', icon: <Zap className="w-4 h-4" />, types: ['ecg'], addType: 'ecg' },
    { id: 'radiology', label: 'الأشعة', icon: <RadioTower className="w-4 h-4" />, types: ['radiology'], addType: 'radiology' },
    { id: 'history', label: 'التاريخ المرضي', icon: <History className="w-4 h-4" />, types: null, addType: 'visit' },
    { id: 'visit_log', label: 'سجل الزيارات', icon: <CalendarDays className="w-4 h-4" />, types: ['visit_log'], addType: null },
  ]

  const openRecordForm = (type) => {
    setEditingRecordId(null)
    setRecordForm(p => ({ ...p, record_type: type }))
    setShowRecordForm(true)
    setTimeout(() => document.getElementById('member-record-form')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 60)
  }

  const renderMemberRecord = (r) => (
    <div key={r.id} className="rounded-xl border p-4 shadow-sm" style={{ background: 'var(--surface)', borderColor: 'var(--border)' }}>
      <div className="flex items-center justify-between gap-2">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <span className="shrink-0 rounded-full px-2 py-0.5 text-xs font-semibold" style={{ background: 'var(--surface-2)', color: 'var(--brand)' }}>
            {t(recordTypes.find(rt => rt.value === r.record_type)?.label || r.record_type)}
          </span>
          <span className="font-medium">{r.title}</span>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <span className="text-sm" style={{ color: 'var(--text-muted)' }}>{r.date}</span>
          <button onClick={() => editRecord(r)} className="rounded p-1 hover:opacity-70" title={t('تعديل')}><Pencil size={14} /></button>
          <button onClick={() => deleteRecord(r)} className="rounded p-1 text-red-500 hover:opacity-70" title={t('حذف')}><Trash2 size={14} /></button>
        </div>
      </div>
      {r.description && <p className="mt-2 text-sm" style={{ color: 'var(--text-muted)' }}>{r.description}</p>}
      {r.details && Object.entries(r.details).filter(([, v]) => v).length > 0 && (
        <div className="mt-2 grid grid-cols-1 gap-1 text-sm sm:grid-cols-2" style={{ color: 'var(--text-muted)' }}>
          {Object.entries(r.details).filter(([, v]) => v).map(([k, v]) => (
            <span key={k}><b style={{ color: 'var(--text)' }}>{t(k)}:</b> {v}</span>
          ))}
        </div>
      )}
      <div className="mt-2 flex flex-wrap gap-4 text-xs" style={{ color: 'var(--text-muted)' }}>
        {r.doctor_name && <span>👨‍⚕️ {r.doctor_name}</span>}
        {r.hospital_name && <span>🏥 {r.hospital_name}</span>}
        {r.next_due_date && <span className="text-orange-500">{t('📅 متابعة: {date}', { date: r.next_due_date })}</span>}
      </div>
    </div>
  )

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
                    <Input type="number" min="50" max="250" step="0.1" placeholder="170" value={memberForm.height}
                      onChange={e => setMemberForm(p => ({ ...p, height: e.target.value }))} />
                  </div>
                  <div>
                    <Label>{t('الوزن (كجم)')}</Label>
                    <Input type="number" min="2" max="500" step="0.1" placeholder="70" value={memberForm.weight}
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
              <Button onClick={loadMemberReport} variant="outline" className="text-blue-600 border-blue-300">
                <FileText size={16} className="ml-1" /> {t('التقرير الشامل')}
              </Button>
              <Button onClick={() => { setEditingRecordId(null); setShowRecordForm(!showRecordForm) }} className="bg-blue-600 hover:bg-blue-700">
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

            <div id="member-medical-file">
              <Tabs value={activeMemberTab} onValueChange={setActiveMemberTab}>
                <TabsList className="mb-6 flex h-auto flex-wrap gap-1 rounded-xl border bg-white p-2 shadow-sm">
                  {memberTabs.map(tab => (
                    <TabsTrigger key={tab.id} value={tab.id}
                      className="flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm data-[state=active]:bg-blue-600 data-[state=active]:text-white">
                      {tab.icon} {t(tab.label)}
                    </TabsTrigger>
                  ))}
                </TabsList>
                {memberTabs.map(tab => {
                  const records = tab.types === null
                    ? memberRecords
                    : memberRecords.filter(r => tab.types.includes(r.record_type))
                  const listValues = tab.listKey ? (activeMember[tab.listKey] || []) : []
                  return (
                    <TabsContent key={tab.id} value={tab.id}>
                      <Card className="shadow-sm">
                        <CardHeader className="border-b pb-4">
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-2">
                              <span className="text-blue-600">{tab.icon}</span>
                              <CardTitle className="text-lg">{t(tab.label)}</CardTitle>
                            </div>
                            {tab.addType && (
                              <Button type="button" onClick={() => openRecordForm(tab.addType)} className="gap-2 bg-blue-600 hover:bg-blue-700">
                                <Plus className="h-4 w-4" /> {t('إضافة سجل')}
                              </Button>
                            )}
                          </div>
                        </CardHeader>
                        <CardContent className="space-y-3 pt-6">
                          {tab.id === 'vital_signs' ? (
                            <VitalSignsSection endpoint={`/api/family/members/${activeMember.id}/vital-signs`} />
                          ) : tab.id === 'visit_log' ? (
                            <VisitLogSection endpoint={`/api/family/members/${activeMember.id}/visit-log`} />
                          ) : (
                            <>
                              {listValues.length > 0 && (
                                <div>
                                  <p className="mb-2 text-sm font-bold">{t(tab.listLabel)}</p>
                                  <div className="flex flex-wrap gap-1.5">
                                    {listValues.map((v, i) => (
                                      <span key={i} className="rounded-full px-2.5 py-1 text-xs font-semibold" style={{ background: 'var(--surface-2)', color: 'var(--text)' }}>{v}</span>
                                    ))}
                                  </div>
                                </div>
                              )}
                              {records.length === 0 && listValues.length === 0 ? (
                                <div className="py-10 text-center" style={{ color: 'var(--text-muted)' }}>
                                  <FileText className="mx-auto mb-3 h-10 w-10 opacity-30" />
                                  <p>{t('لا توجد سجلات بعد')}</p>
                                </div>
                              ) : records.map(renderMemberRecord)}
                            </>
                          )}
                        </CardContent>
                      </Card>
                    </TabsContent>
                  )
                })}
              </Tabs>
            </div>

            {showRecordForm && (
              <div id="member-record-form" className="mb-6 rounded-xl border bg-white p-5 shadow-sm">
                <h3 className="mb-4 font-bold text-gray-800">{editingRecordId ? t('تعديل السجل الصحي') : t('إضافة سجل صحي')}</h3>
                <form onSubmit={addRecord} className="space-y-3">
                  <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                    <div>
                      <Label>{t('نوع السجل *')}</Label>
                      <select value={recordForm.record_type}
                        onChange={e => setRecordForm(p => ({ ...p, record_type: e.target.value, details: {} }))}
                        className="w-full rounded-md border px-3 py-2 text-sm">
                        {recordTypes.map(r => <option key={r.value} value={r.value}>{t(r.label)}</option>)}
                      </select>
                    </div>
                    <div>
                      <Label>{t('التاريخ *')}</Label>
                      <Input type="date" value={recordForm.date} onChange={e => setRecordForm(p => ({ ...p, date: e.target.value }))} required />
                    </div>
                    {(memberRecordFields[recordForm.record_type] || ['العنوان *', 'الوصف / النتيجة']).map(label => (
                      <div key={label}>
                        <Label>{t(label)}</Label>
                        <Input value={(recordForm.details || {})[label] || ''}
                          required={label.endsWith('*')}
                          onChange={e => setRecordForm(p => ({
                            ...p, details: { ...(p.details || {}), [label]: e.target.value },
                          }))} />
                      </div>
                    ))}
                    <div>
                      <Label>{t('موعد المتابعة')}</Label>
                      <Input type="date" value={recordForm.next_due_date} onChange={e => setRecordForm(p => ({ ...p, next_due_date: e.target.value }))} />
                    </div>
                  </div>
                  <div className="flex gap-2">
                    <Button type="submit" className="bg-blue-600 hover:bg-blue-700">{t('حفظ')}</Button>
                    <Button type="button" variant="outline" onClick={() => { setShowRecordForm(false); setEditingRecordId(null) }}>{t('إلغاء')}</Button>
                  </div>
                </form>
              </div>
            )}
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
      {memberReport && (
        <div className="fixed inset-0 z-[60] overflow-y-auto bg-black/50 p-4">
          <div className="mx-auto my-8 max-w-2xl rounded-2xl bg-white p-6 shadow-2xl">
            <div className="mb-5 flex items-start justify-between gap-4">
              <div>
                <h2 className="text-xl font-bold">{t('التقرير الطبي الشامل')}</h2>
                <p className="text-sm text-gray-500">{memberReport.member.full_name} — {t(memberReport.member.relationship)}</p>
              </div>
              <div className="flex gap-2">
                <button onClick={() => window.print()} className="rounded-lg border px-3 py-2 text-sm"><Printer size={15} className="ml-1 inline" /> {t('طباعة')}</button>
                <button onClick={() => setMemberReport(null)}><X /></button>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3 rounded-xl bg-gray-50 p-4 text-sm md:grid-cols-4">
              <span>{t('العمر: {age}', { age: memberReport.member.age || '—' })}</span>
              <span>{t('الهاتف: {phone}', { phone: memberReport.member.phone || '—' })}</span>
              <span>{t('الفصيلة: {bloodType}', { bloodType: memberReport.member.blood_type || '—' })}</span>
              <span>{t('الجنس: {gender}', { gender: memberReport.member.gender || '—' })}</span>
              <span>{t('الطول')}: {memberReport.member.height ? t('{height} سم', { height: memberReport.member.height }) : '—'}</span>
              <span>{t('الوزن')}: {memberReport.member.weight ? t('{weight} كجم', { weight: memberReport.member.weight }) : '—'}</span>
              <span>BMI: {memberReport.member.bmi ? `${memberReport.member.bmi} — ${t(memberReport.member.bmi_category || '')}` : '—'}</span>
            </div>
            {memberReport.member.bmi && <p className="mt-2 text-xs text-gray-500">{t(memberReport.member.bmi_note || '')}</p>}
            {memberReport.visit_log?.length > 0 && (
              <div className="mt-5">
                <h3 className="mb-2 font-bold">{t('سجل الزيارات')}</h3>
                <div className="space-y-2">
                  {memberReport.visit_log.map(r => (
                    <div key={r.id} className="rounded-xl border p-3 text-sm">
                      <b>{r.visit_date || '—'}{r.visit_time ? ` · ${r.visit_time}` : ''}</b>
                      <span> — {visitLine(r, t)}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
            {memberReport.vital_signs?.length > 0 && (
              <div className="mt-5">
                <h3 className="mb-2 font-bold">{t('العلامات الحيوية')}</h3>
                <VitalSignsTable items={memberReport.vital_signs} t={t} />
              </div>
            )}
            <div className="mt-5 space-y-3">
              {memberReport.records.length ? memberReport.records.map(record => (
                <div key={record.id} className="rounded-xl border p-3 text-sm">
                  <div className="flex justify-between gap-3"><b>{record.title}</b><span className="text-gray-400">{record.date}</span></div>
                  {record.description && <p className="mt-1 text-gray-600">{record.description}</p>}
                  {record.details && Object.entries(record.details).filter(([, v]) => v).map(([k, v]) => (
                    <p key={k} className="mt-1 text-gray-600"><b>{t(k)}:</b> {v}</p>
                  ))}
                  {record.next_due_date && <p className="mt-1 text-xs text-orange-600">{t('المتابعة: {date}', { date: record.next_due_date })}</p>}
                </div>
              )) : <p className="text-center text-gray-400">{t('لا توجد سجلات صحية')}</p>}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
