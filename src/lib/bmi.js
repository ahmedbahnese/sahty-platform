// مؤشر كتلة الجسم BMI — محسوب لحظيًا من الطول والوزن الحاليين،
// بنفس قواعد الخادم (src/services/bmi.py) حتى يتطابق العرض والتقرير.
export const BMI_NOTE = 'مؤشر عام لا تشخيص — يُفسَّر مع الطبيب حسب العمر والحالة'
export const BMI_CHILD_NOTE = 'للأطفال يُفسَّر BMI بمنحنيات العمر والجنس مع الطبيب، لا بتصنيف البالغين'

export function bmiInfo(heightCm, weightKg, age = null) {
  const height = Number(heightCm)
  const weight = Number(weightKg)
  if (!height || !weight || height < 30 || height > 250 || weight < 0.5 || weight > 500) {
    return { bmi: null, category: null, note: BMI_NOTE }
  }
  const bmi = Math.round((weight / Math.pow(height / 100, 2)) * 10) / 10
  if (age !== null && age !== undefined && age < 18) {
    return { bmi, category: 'يحتاج تقييم حسب العمر', note: BMI_CHILD_NOTE }
  }
  const category = bmi < 18.5 ? 'نقص الوزن'
    : bmi < 25 ? 'ضمن النطاق الطبيعي'
    : bmi < 30 ? 'زيادة الوزن' : 'سمنة'
  return { bmi, category, note: BMI_NOTE }
}

export function bmiLabel(heightCm, weightKg, age, t) {
  const { bmi, category } = bmiInfo(heightCm, weightKg, age)
  if (bmi === null) return '—'
  return category ? `${bmi} — ${t(category)}` : String(bmi)
}
