import ReadingTable from './ReadingTable'

// غازات الدم بنفس جدول العلامات الحيوية وتناسق كتابته واحد.
export const ABG_FIELDS = [
  { key: 'ph', label: 'pH', normal: '7.35-7.45' },
  { key: 'pco2', label: 'pCO₂', normal: '35-45 mmHg' },
  { key: 'hco3', label: 'HCO₃', normal: '22-26 mEq/L' },
  { key: 'o2', label: 'O₂', normal: '80-100 mmHg' },
  { key: 'spo2', label: 'SpO₂', normal: '95-100%' },
  { key: 'k', label: 'K⁺', normal: '3.5-5.0' },
  { key: 'lactate', label: 'Lactate', normal: '< 2 mmol/L' },
]

export const ABG_COLUMNS = [
  { key: 'mode', label: 'Mode', align: 'start', mono: false, small: true },
  ...ABG_FIELDS,
]

export default function BloodGasTable({ items, t, fmtDate, renderActions }) {
  return (
    <ReadingTable items={items} columns={ABG_COLUMNS} t={t}
      fmtDate={fmtDate} renderActions={renderActions}
      actionsLabel="صورة / إجراء" />
  )
}
