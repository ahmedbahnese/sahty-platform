import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { useLanguage } from '../contexts/LanguageContext'
import { VitalSignsTable } from '../components/VitalSignsSection'
import BloodGasTable from '../components/BloodGasTable'
import { visitLine } from '../components/VisitLogSection'
import {
  Activity, AlertTriangle, FileText, Loader2, Lock, Pill, RadioTower,
  Syringe, Stethoscope, FlaskConical, Zap, Heart, Printer, X, CalendarDays,
} from 'lucide-react'

const statusLabels = { active: 'نشط', chronic: 'مزمن', resolved: 'شُفي', normal: 'طبيعي', abnormal: 'غير طبيعي', critical: 'حرج' }
const severityLabels = { mild: 'خفيف', moderate: 'متوسط', severe: 'شديد' }
const scanLabels = { xray: 'أشعة X', mri: 'رنين مغناطيسي', ct: 'أشعة مقطعية', ultrasound: 'موجات صوتية', pet: 'PET Scan', mammo: 'ماموجرام' }

function Section({ title, icon: Icon, children }) {
  const { t } = useLanguage()
  return (
    <section className="print-section rounded-2xl border p-5 shadow-sm"
      style={{ borderColor: 'var(--border)', background: 'var(--surface)', color: 'var(--text)' }}>
      <h2 className="mb-4 flex items-center gap-2 border-b pb-3 text-base font-bold"
        style={{ borderColor: 'var(--border)' }}>
        <Icon className="h-5 w-5" style={{ color: 'var(--brand)' }} /> {t(title)}
      </h2>
      {children}
    </section>
  )
}

function Attachment({ src, label, onOpen }) {
  const { t } = useLanguage()
  if (!src) return null
  return (
    <button type="button" onClick={() => onOpen(src)} className="mt-2 block text-start" title={t('فتح الصورة')}>
      <img src={src} alt={label || t('صورة مرفقة')}
        className="print-attachment max-h-56 w-auto rounded-xl border object-contain"
        style={{ borderColor: 'var(--border)' }} />
      <span className="print:hidden mt-1 block text-xs font-bold" style={{ color: 'var(--brand)' }}>
        {t('اضغط لفتح الصورة بحجمها الكامل')}
      </span>
    </button>
  )
}

function Row({ title, meta, body, attachment, attachmentLabel, onOpen }) {
  return (
    <div className="print-row rounded-xl p-3 text-sm" style={{ background: 'var(--surface-2)' }}>
      <p className="font-semibold">{title}{meta ? <span className="font-normal" style={{ color: 'var(--text-muted)' }}> — {meta}</span> : null}</p>
      {body && <p className="mt-1" style={{ color: 'var(--text-muted)' }}>{body}</p>}
      <Attachment src={attachment} label={attachmentLabel} onOpen={onOpen} />
    </div>
  )
}

export default function PublicMedicalRecordPage() {
  const { t, lang } = useLanguage()
  const { token } = useParams()
  const [record, setRecord] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [lightbox, setLightbox] = useState(null)

  useEffect(() => {
    fetch(`/api/medical-record/public/${token}`)
      .then(response => response.ok
        ? response.json()
        : response.json().then(data => { throw new Error(data.message || 'الرابط غير صالح') }))
      .then(setRecord)
      .catch(err => setError(err.message))
      .finally(() => setLoading(false))
  }, [token])

  if (loading) return <div className="flex min-h-screen items-center justify-center"><Loader2 className="h-10 w-10 animate-spin text-blue-500" /></div>
  if (error) return (
    <div className="flex min-h-screen items-center justify-center p-4" style={{ background: 'var(--bg)' }}>
      <div className="text-center">
        <Lock className="mx-auto mb-3 h-10 w-10 text-red-500" />
        <p className="font-medium" style={{ color: 'var(--text)' }}>{t(error)}</p>
        <p className="mt-2 text-sm" style={{ color: 'var(--text-muted)' }}>{t('هذا الرابط غير صالح أو منتهي الصلاحية')}</p>
      </div>
    </div>
  )

  const {
    patient, allergies = [], diseases = [], surgeries = [],
    current_medications = [], vaccinations = [], lab_tests = [],
    radiology = [], vital_signs = [], blood_gas = [], ecg_records = [], visit_log = [],
    medical_history = {},
  } = record
  const fmt = (iso) => iso
    ? new Date(`${iso}T00:00:00`).toLocaleDateString(
        lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn')
    : null
  const join = (...parts) => parts.filter(Boolean).join(' · ') || null

  return (
    <div className="min-h-screen px-4 py-6" style={{ background: 'var(--bg)' }}>
      {lightbox && (
        <div className="print:hidden fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-4"
          onClick={() => setLightbox(null)}>
          <button className="absolute end-4 top-4 rounded-full bg-white/15 p-2 text-white" aria-label={t('إغلاق')}>
            <X className="h-5 w-5" />
          </button>
          <img src={lightbox} alt={t('صورة مرفقة')} className="max-h-full max-w-full rounded-xl object-contain" />
        </div>
      )}

      <div className="print-header">
        <img src="/icons/icon.svg?v=2" alt="" />
        <div>
          <strong>{t('صحتي')}</strong>
          <span dir="ltr">sahty-platform.vercel.app</span>
        </div>
        <span className="print-header-title">{t('الملف الطبي الشامل')}</span>
      </div>

      <div className="mx-auto max-w-4xl space-y-4">
        <div className="print:hidden rounded-2xl p-6 text-white shadow-lg"
          style={{ background: 'linear-gradient(135deg, var(--brand-ink) 0%, var(--brand) 100%)' }}>
          <div className="flex items-start justify-between gap-4">
            <div>
              <div className="mb-3 flex items-center gap-2">
                <img src="/icons/icon.svg?v=2" alt={t('شعار صحتي')} className="h-9 w-9 rounded-xl bg-white" />
                <span className="text-lg font-black">{t('صحتي')}</span>
                <span className="opacity-80">— {t('صحتك في أمان')}</span>
              </div>
              <h1 className="text-2xl font-bold">{t('الملف الطبي الشامل')}</h1>
              <p className="mt-2 text-sm opacity-85">
                {t('للقراءة فقط — تمت مشاركته عبر رمز QR بطاقة الطوارئ، ويشمل الصور المحملة')}
              </p>
              {record.summary && <p className="mt-3 rounded-xl bg-white/10 p-3 text-sm leading-relaxed">{record.summary}</p>}
            </div>
            <FileText className="h-10 w-10 opacity-70" />
          </div>
          <p className="mt-5 border-t border-white/20 pt-4 text-lg font-semibold">{patient?.name || t('مريض')}</p>
          <button onClick={() => window.print()}
            className="mt-4 inline-flex items-center gap-2 rounded-xl bg-white/15 px-4 py-2 text-sm font-bold hover:bg-white/25">
            <Printer className="h-4 w-4" /> {t('طباعة / PDF')}
          </button>
        </div>

        <Section title="بيانات المريض" icon={FileText}>
          <div className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
            {[
              ['الاسم', patient?.name || '—'],
              ['العمر', patient?.age != null ? t('{age} سنة', { age: patient.age }) : '—'],
              ['تاريخ الميلاد', fmt(patient?.date_of_birth) || '—'],
              ['الجنس', patient?.gender === 'male' ? t('ذكر') : patient?.gender === 'female' ? t('أنثى') : '—'],
              ['فصيلة الدم', patient?.blood_type || '—'],
              ['الهاتف', patient?.phone || '—'],
              ['الطول / الوزن', `${patient?.height || '—'} سم / ${patient?.weight || '—'} كجم`],
              ['BMI', patient?.bmi ? `${patient.bmi} — ${t(patient.bmi_category || '')} (${t(patient.bmi_note || '')})` : '—'],
              ['جهة اتصال الطوارئ', patient?.emergency_contact_name || '—'],
              ['هاتف الطوارئ', patient?.emergency_contact_phone || '—'],
            ].map(([label, value]) => (
              <div key={label} className="rounded-xl p-3" style={{ background: 'var(--surface-2)' }}>
                <p className="text-xs" style={{ color: 'var(--text-muted)' }}>{t(label)}</p>
                <p className="mt-1 font-semibold">{value}</p>
              </div>
            ))}
          </div>
        </Section>

        {vital_signs.length > 0 && (
          <Section title="العلامات الحيوية" icon={Heart}>
            <VitalSignsTable items={vital_signs} t={t} fmtDate={fmt}
              renderActions={r => r.attachment_data ? (
                <button type="button" onClick={() => setLightbox(r.attachment_data)}
                  className="text-sm font-bold" style={{ color: 'var(--brand)' }}>
                  {t('فتح الصورة')}
                </button>
              ) : null} />
            {vital_signs.filter(r => r.attachment_data).map((r, i) => (
              <Attachment key={i} src={r.attachment_data} label={t('صورة مرفقة')} onOpen={setLightbox} />
            ))}
          </Section>
        )}

        {allergies.length > 0 && (
          <Section title="الحساسية" icon={AlertTriangle}>
            <div className="space-y-2">
              {allergies.map((a, i) => (
                <Row key={i} onOpen={setLightbox} title={a.allergen}
                  meta={t(severityLabels[a.severity] || a.severity || 'غير محدد')}
                  body={a.reaction} />
              ))}
            </div>
          </Section>
        )}

        {diseases.length > 0 && (
          <Section title="الأمراض والتشخيصات" icon={Activity}>
            <div className="space-y-2">
              {diseases.map((d, i) => (
                <Row key={i} onOpen={setLightbox} attachment={d.attachment_data}
                  title={d.name} meta={join(fmt(d.diagnosis_date), t(statusLabels[d.status] || d.status || ''))}
                  body={join(d.treating_doctor, d.hospital, d.treatment_summary, d.notes)} />
              ))}
            </div>
          </Section>
        )}

        {surgeries.length > 0 && (
          <Section title="التاريخ الجراحي" icon={Stethoscope}>
            <div className="space-y-2">
              {surgeries.map((s, i) => (
                <Row key={i} onOpen={setLightbox} title={s.name}
                  meta={fmt(s.surgery_date)}
                  body={join(s.hospital, s.surgeon, s.outcome, s.complications, s.post_op_notes, s.notes)} />
              ))}
            </div>
          </Section>
        )}

        {current_medications.length > 0 && (
          <Section title="الأدوية الحالية" icon={Pill}>
            <div className="space-y-2">
              {current_medications.map((m, i) => (
                <Row key={i} onOpen={setLightbox} attachment={m.attachment_data}
                  title={m.name} meta={join(m.dosage, m.frequency)}
                  body={join(m.instructions, m.notes)} />
              ))}
            </div>
          </Section>
        )}

        {vaccinations.length > 0 && (
          <Section title="التطعيمات" icon={Syringe}>
            <div className="space-y-2">
              {vaccinations.map((v, i) => (
                <Row key={i} onOpen={setLightbox} attachment={v.attachment_data}
                  title={v.vaccine_name || v.name} meta={fmt(v.date_given)}
                  body={join(v.disease_prevented, v.provider, v.reaction, v.notes)} />
              ))}
            </div>
          </Section>
        )}

        {lab_tests.length > 0 && (
          <Section title="التحاليل المخبرية" icon={FlaskConical}>
            <div className="space-y-2">
              {lab_tests.map((l, i) => (
                <Row key={i} onOpen={setLightbox} attachment={l.attachment_data}
                  title={l.test_name}
                  meta={join(fmt(l.test_date), [l.result_value, l.unit].filter(Boolean).join(' '),
                    t(statusLabels[l.status] || l.status || ''))}
                  body={join(l.lab_name, l.ordering_doctor, l.reference_range, l.interpretation, l.notes)} />
              ))}
            </div>
          </Section>
        )}

        {radiology.length > 0 && (
          <Section title="الأشعة والتصوير الطبي" icon={RadioTower}>
            <div className="space-y-2">
              {radiology.map((r, i) => (
                <div key={i}>
                  <Row onOpen={setLightbox} attachment={r.attachment_data}
                    title={`${t(scanLabels[r.scan_type] || r.scan_type || '')} — ${r.body_part || ''}`}
                    meta={fmt(r.scan_date)}
                    body={join(r.facility, r.radiologist, r.findings, r.impression, r.recommendation, r.notes)} />
                  <Attachment src={r.report_data} label={t('صورة تقرير الأشعة')} onOpen={setLightbox} />
                </div>
              ))}
            </div>
          </Section>
        )}

        {blood_gas.length > 0 && (
          <Section title="غازات الدم" icon={Activity}>
            <BloodGasTable items={blood_gas} t={t} fmtDate={fmt}
              renderActions={r => r.attachment_data ? (
                <button type="button" onClick={() => setLightbox(r.attachment_data)}
                  className="text-sm font-bold" style={{ color: 'var(--brand)' }}>
                  {t('فتح الصورة')}
                </button>
              ) : null} />
            {blood_gas.filter(r => r.attachment_data).map((r, i) => (
              <Attachment key={i} src={r.attachment_data} label={t('صورة مرفقة')} onOpen={setLightbox} />
            ))}
          </Section>
        )}

        {ecg_records.length > 0 && (
          <Section title="رسم القلب" icon={Zap}>
            <div className="space-y-2">
              {ecg_records.map((r, i) => (
                <Row key={i} onOpen={setLightbox} attachment={r.attachment_data}
                  title={r.findings || t('رسم قلب')} meta={fmt(r.ecg_date)}
                  body={join(r.facility, r.ordering_doctor, r.notes)} />
              ))}
            </div>
          </Section>
        )}

        {visit_log.length > 0 && (
          <Section title="سجل الزيارات" icon={CalendarDays}>
            <div className="space-y-2">
              {visit_log.map((r, i) => (
                <Row key={i} onOpen={setLightbox} attachment={r.attachment_data}
                  title={visitLine(r, t)}
                  meta={join(fmt(r.visit_date), r.visit_time)} body={null} />
              ))}
            </div>
          </Section>
        )}

        {Object.keys(medical_history).some(k => medical_history[k]?.length || medical_history[k]) && (
          <Section title="التاريخ المرضي" icon={Activity}>
            <div className="space-y-2 text-sm">
              {medical_history.chronic_conditions && <p><b>{t('الأمراض المزمنة:')}</b> {medical_history.chronic_conditions}</p>}
              {medical_history.genetic_conditions && <p><b>{t('الأمراض الوراثية:')}</b> {medical_history.genetic_conditions}</p>}
              {medical_history.family_history?.length > 0 && (
                <p><b>{t('التاريخ العائلي:')}</b>{' '}
                  {medical_history.family_history.map(x => `${x.disease} (${x.relation})`).join('، ')}</p>
              )}
              {medical_history.general_notes && <p><b>{t('ملاحظات:')}</b> {medical_history.general_notes}</p>}
            </div>
          </Section>
        )}

        <p className="pb-4 text-center text-xs" style={{ color: 'var(--text-muted)' }}>
          {t('هذا الملف للقراءة فقط ولا يسمح بتعديل السجلات الطبية.')}
        </p>
      </div>

      <div className="print-footer">
        <span>{t('صحتي')} — <span dir="ltr">sahty-platform.vercel.app</span></span>
        <span>{t('هذا التقرير سري وخاص بالمريض — لا يُستخدم إلا للأغراض الطبية')}</span>
      </div>

      <style>{`
        .print-header, .print-footer { display: none; }
        @media print {
          @page { size: A4; margin: 14mm 12mm 16mm; }
          nav, footer, .print\\:hidden { display: none !important; }
          body { background: white !important; }
          .print-header {
            display: flex !important; align-items: center; gap: 10px;
            padding-bottom: 10px; margin-bottom: 14px;
            border-bottom: 3px solid #2563eb; color: #0f2444;
          }
          .print-header img { width: 44px; height: 44px; border-radius: 10px; }
          .print-header div { display: flex; flex-direction: column; line-height: 1.2; }
          .print-header strong { font-size: 20px; }
          .print-header span { font-size: 11px; color: #475569; }
          .print-header-title { margin-inline-start: auto; font-size: 16px !important; font-weight: 800; color: #0f2444 !important; }
          .print-footer {
            display: flex !important; justify-content: space-between; gap: 12px;
            margin-top: 16px; padding-top: 8px; border-top: 2px solid #2563eb;
            font-size: 10px; color: #475569;
          }
          .print-section { break-inside: auto; box-shadow: none !important; background: white !important; }
          .print-section h2 { break-after: avoid; }
          .print-row { break-inside: avoid; background: #f8fafc !important; }
          .print-attachment { max-height: 70mm; }
          * { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
        }
      `}</style>
    </div>
  )
}
