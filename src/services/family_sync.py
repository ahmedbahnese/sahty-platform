"""مزامنة ملف فرد الأسرة مع ملف حساب المريض — بموافقة صاحب الحساب.

الرقم القومي وحده لا يربط ولا يكشف بيانات: يُنشأ طلب فقط إن وُجد حساب
مسجل به، ويصل صاحب الحساب إشعار، ولا تتم المزامنة إلا بقبوله صراحة على
جهازه أو بمسح QR قصير العمر (10 دقائق، استعمال واحد) وهو مسجل دخوله
بحسابه نفسه. المزامنة تضيف الناقص فقط في الاتجاه المختار، ولا تحذف ولا
تستبدل صامتًا: المتعارض يبقى في الطرفين ويُعدّ في النتيجة. فك الربط
متاح لأي طرف ويوقف المزامنة المستقبلية، وما نُسخ قبلًا يبقى كما هو.
كل خطوة تُسجل في أحداث تدقيق خاصة بالمزامنة.
"""

import hashlib
import json
import secrets
from datetime import date, datetime, timedelta

from src.models.user import db
from src.models.patient import Patient, Allergy
from src.models.notification import Notification
from src.models.family_health import (FamilyGroup, FamilyMember,
                                      FamilyMemberHealthRecord,
                                      ensure_family_record_details_column)
from src.models.medical_record import (
    Disease, Surgery, Vaccination, LabTest, Radiology, BloodGasReading,
    ECGRecord, VitalSignsReading, VisitLog, MedicalHistory,
    ensure_vital_signs_table, ensure_visit_logs_table)
from src.models.medication import Medication

QR_TTL_MINUTES = 10
MAX_REQUESTS_PER_DAY = 5

# قسم ملف المريض ← (نموذج المريض، نوع سجل الفرد، حقل العنوان، حقل التاريخ)
SECTIONS = {
    'diseases': (Disease, 'disease', 'name', 'diagnosis_date'),
    'surgeries': (Surgery, 'surgery', 'name', 'surgery_date'),
    'allergies': (Allergy, 'allergy', 'allergen', None),
    'medications': (Medication, 'medication', 'name', 'start_date'),
    'vaccinations': (Vaccination, 'vaccination', 'vaccine_name', 'date_given'),
    'lab-tests': (LabTest, 'test', 'test_name', 'test_date'),
    'radiology': (Radiology, 'radiology', 'body_part', 'scan_date'),
    'blood-gas': (BloodGasReading, 'blood_gas', None, 'reading_date'),
    'ecg': (ECGRecord, 'ecg', None, 'ecg_date'),
}
RECORD_TYPE_TO_SECTION = {v[1]: k for k, v in SECTIONS.items()}
# أنواع قديمة في سجلات الفرد تقابل أقسامًا
RECORD_TYPE_TO_SECTION.update({'lab': 'lab-tests', 'checkup': 'visit'})

# تسميات النموذج العام القديم لفرد الأسرة ← حقول ملف المريض، حتى تفتح
# السجلات القديمة في تبويبات المريض نفسها بلا فقد.
ARABIC_FIELD_MAP = {
    'disease': {'اسم المرض *': 'name', 'رمز ICD': 'icd_code', 'الحالة': 'status',
                'الشدة': 'severity', 'الطبيب المعالج': 'treating_doctor',
                'المستشفى / العيادة': 'hospital', 'ملخص العلاج': 'treatment_summary',
                'ملاحظات': 'notes'},
    'surgery': {'اسم العملية *': 'name', 'نوع العملية': 'surgery_type',
                'الجراح': 'surgeon', 'المستشفى': 'hospital',
                'نوع التخدير': 'anesthesia_type', 'النتيجة': 'outcome',
                'مضاعفات (إن وجدت)': 'complications',
                'ملاحظات ما بعد العملية': 'post_op_notes'},
    'allergy': {'المسبب للحساسية *': 'allergen', 'الشدة': 'severity',
                'رد الفعل': 'reaction', 'ملاحظات': 'notes'},
    'medication': {'اسم الدواء *': 'name', 'الجرعة *': 'dosage',
                   'التكرار *': 'frequency', 'الشكل': 'form',
                   'المدة': 'duration', 'تعليمات خاصة': 'instructions'},
    'vaccination': {'اسم التطعيم *': 'vaccine_name',
                    'المرض الذي يقي منه': 'disease_prevented',
                    'رقم الجرعة': 'dose_number', 'إجمالي الجرعات': 'total_doses',
                    'الجهة المقدِّمة (مستشفى / مركز صحي)': 'provider',
                    'موضع الحقن': 'administration_site',
                    'رقم دفعة اللقاح': 'batch_number',
                    'تفاعل ما بعد التطعيم (إن وجد)': 'reaction',
                    'ملاحظات': 'notes'},
    'test': {'اسم التحليل *': 'test_name', 'التصنيف': 'test_category',
             'اسم المعمل': 'lab_name', 'الطبيب الطالب': 'ordering_doctor',
             'قيمة النتيجة': 'result_value', 'الوحدة': 'unit',
             'المجال الطبيعي': 'reference_range', 'الحالة': 'status',
             'التفسير': 'interpretation'},
    'radiology': {'نوع الأشعة *': 'scan_type', 'الجزء المصوَّر *': 'body_part',
                  'المركز / المستشفى': 'facility', 'طبيب الأشعة': 'radiologist',
                  'الطبيب الطالب': 'ordering_doctor', 'سبب الطلب': 'reason',
                  'النتائج': 'findings', 'التفسير النهائي': 'impression',
                  'التوصيات': 'recommendation'},
    'ecg': {'المركز / المستشفى': 'facility', 'الطبيب المعالج': 'ordering_doctor',
            'النتائج / الملاحظات': 'findings'},
    'blood_gas': {'وضع التنفس (Mode)': 'mode', 'pH': 'ph', 'pCO2': 'pco2',
                  'HCO3': 'hco3', 'O2': 'o2', 'SpO2': 'spo2', 'K': 'k',
                  'Lactate': 'lactate', 'ملاحظات': 'notes'},
}

_DROP_KEYS = {'id', 'patient_id', 'member_id', 'created_at', 'updated_at',
              'doctor_id', 'prescription_id', '_sync_key'}


class FamilySyncRequest(db.Model):
    __tablename__ = 'family_sync_requests'

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer, db.ForeignKey('family_members.id'),
                          nullable=False, index=True)
    owner_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    target_user_id = db.Column(db.Integer, db.ForeignKey('users.id'),
                               nullable=False, index=True)
    target_patient_id = db.Column(db.Integer, db.ForeignKey('patients.id'),
                                  nullable=False)
    direction = db.Column(db.String(20), default='both')  # both/to_patient/to_family
    status = db.Column(db.String(20), default='pending')
    # pending/accepted/rejected/cancelled/unlinked
    qr_token_hash = db.Column(db.String(64))
    qr_expires_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    decided_at = db.Column(db.DateTime)
    last_synced_at = db.Column(db.DateTime)
    last_result = db.Column(db.Text)  # JSON أعداد آخر مزامنة بلا بيانات طبية

    def to_dict(self, viewer_user_id=None):
        member = FamilyMember.query.get(self.member_id)
        owner = Patient.query.filter_by(user_id=self.owner_user_id).first()
        result = {}
        try:
            result = json.loads(self.last_result or '{}')
        except Exception:
            result = {}
        return {
            'id': self.id,
            'member_id': self.member_id,
            'member_name': (f'{member.first_name} {member.last_name}'.strip()
                            if member else ''),
            'relationship': member.relationship if member else '',
            'owner_name': (f'{owner.first_name} {owner.last_name}'.strip()
                           if owner else ''),
            'direction': self.direction,
            'status': self.status,
            'is_owner': viewer_user_id == self.owner_user_id,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'last_synced_at': (self.last_synced_at.isoformat()
                               if self.last_synced_at else None),
            'last_result': result,
        }


class FamilySyncEvent(db.Model):
    """تدقيق المزامنة: من فعل ماذا ومتى، بلا رقم قومي ولا بيانات طبية."""
    __tablename__ = 'family_sync_events'

    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey('family_sync_requests.id'),
                           nullable=False, index=True)
    actor_user_id = db.Column(db.Integer)
    action = db.Column(db.String(40), nullable=False)
    detail = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


_ensured = set()


def ensure_family_sync_tables():
    key = id(db.engine)
    if key in _ensured:
        return
    FamilySyncRequest.__table__.create(db.engine, checkfirst=True)
    FamilySyncEvent.__table__.create(db.engine, checkfirst=True)
    _ensured.add(key)


def _event(req, actor_user_id, action, detail=None):
    db.session.add(FamilySyncEvent(
        request_id=req.id, actor_user_id=actor_user_id, action=action,
        detail=json.dumps(detail, ensure_ascii=False) if detail else None))


def _notify(user_id, title, message, ref_id):
    db.session.add(Notification(
        user_id=user_id, title=title, message=message, type='family_sync',
        reference_id=ref_id, reference_type='family_sync'))


def normalize_national_id(value):
    """أرقام عربية/إنجليزية ← 14 رقمًا، أو None إن لم يكن رقمًا قوميًا صالح الشكل."""
    text = str(value or '')
    for ar, en in zip('٠١٢٣٤٥٦٧٨٩', '0123456789'):
        text = text.replace(ar, en)
    digits = ''.join(ch for ch in text if ch.isdigit())
    if len(digits) != 14 or digits[0] not in '23':
        return None
    # تاريخ الميلاد داخل الرقم: قرن + سنة + شهر + يوم
    try:
        year = (1900 if digits[0] == '2' else 2000) + int(digits[1:3])
        date(year, int(digits[3:5]), int(digits[5:7]))
    except ValueError:
        return None
    return digits


def create_sync_request(member, owner_user_id, national_id, direction='both'):
    """ينشئ الطلب إن وُجد حساب بالرقم، ويرجع (req, error).

    الرد الخارجي عام دائمًا فلا يكشف وجود الحساب بالرقم وحده.
    """
    ensure_family_sync_tables()
    nid = normalize_national_id(national_id)
    if not nid:
        return None, 'الرقم القومي يجب أن يكون 14 رقمًا صحيحًا'
    if direction not in ('both', 'to_patient', 'to_family'):
        direction = 'both'
    # حد يومي لكل صاحب حساب ضد تجربة أرقام كثيرة
    since = datetime.utcnow() - timedelta(days=1)
    recent = FamilySyncRequest.query.filter(
        FamilySyncRequest.owner_user_id == owner_user_id,
        FamilySyncRequest.created_at >= since).count()
    if recent >= MAX_REQUESTS_PER_DAY:
        return None, 'وصلت لحد طلبات المزامنة اليوم، حاول غدًا'
    patient = Patient.query.filter_by(national_id=nid).first()
    if not patient or patient.user_id == owner_user_id:
        return None, None  # عام: لا كشف
    existing = FamilySyncRequest.query.filter_by(
        member_id=member.id, target_user_id=patient.user_id).filter(
        FamilySyncRequest.status.in_(('pending', 'accepted'))).first()
    if existing:
        return existing, None
    req = FamilySyncRequest(
        member_id=member.id, owner_user_id=owner_user_id,
        target_user_id=patient.user_id, target_patient_id=patient.id,
        direction=direction)
    db.session.add(req)
    db.session.flush()
    _event(req, owner_user_id, 'requested', {'direction': direction})
    owner = Patient.query.filter_by(user_id=owner_user_id).first()
    owner_name = (f'{owner.first_name} {owner.last_name}'.strip()
                  if owner else 'أحد مستخدمي صحتي')
    dir_text = {'both': 'في الاتجاهين بين ملفك وملف الفرد عنده',
                'to_patient': 'من ملف الفرد عنده إلى ملفك',
                'to_family': 'من ملفك إلى ملف الفرد عنده'}[direction]
    _notify(patient.user_id, 'طلب مزامنة ملفك الطبي في صحتي',
            f'{owner_name} طلب مزامنة ملفك الطبي مع ملف فرد من عائلته '
            f'({member.relationship}) {dir_text}. لن تتم أي مزامنة إلا '
            'بموافقتك الصريحة من صفحة صحة الأسرة على جهازك، ويمكنك '
            'فك الربط في أي وقت. وإن لم تكن تعرفه، ارفض الطلب.', req.id)
    db.session.commit()
    return req, None


def make_qr(req, owner_user_id, base_url):
    """QR قصير العمر يعرضه صاحب الطلب ويمسحه صاحب الحساب على جهازه."""
    token = secrets.token_urlsafe(32)
    req.qr_token_hash = hashlib.sha256(token.encode()).hexdigest()
    req.qr_expires_at = datetime.utcnow() + timedelta(minutes=QR_TTL_MINUTES)
    _event(req, owner_user_id, 'qr_generated')
    db.session.commit()
    from src.services.qr_image import qr_png_base64
    url = f'{base_url.rstrip("/")}/family-health?sync={token}'
    return {'qr_base64': qr_png_base64(url),
            'expires_at': req.qr_expires_at.isoformat() + 'Z',
            'ttl_minutes': QR_TTL_MINUTES}


def request_by_qr_token(token):
    if not token:
        return None
    ensure_family_sync_tables()
    digest = hashlib.sha256(str(token).encode()).hexdigest()
    req = FamilySyncRequest.query.filter_by(
        qr_token_hash=digest, status='pending').first()
    if not req or not req.qr_expires_at or req.qr_expires_at < datetime.utcnow():
        return None
    return req


# ── تحويل السجلات بين الطرفين ─────────────────────────────────────

def _parse_details(record):
    try:
        parsed = json.loads(record.details or '{}')
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def family_record_to_patient_dict(record):
    """سجل فرد (جديد بحقول المريض أو قديم بتسميات عربية) ← قاموس ملف المريض."""
    details = _parse_details(record)
    mapping = ARABIC_FIELD_MAP.get(record.record_type, {})
    out = {}
    for key, value in details.items():
        out[mapping.get(key, key)] = value
    section = RECORD_TYPE_TO_SECTION.get(record.record_type)
    if section in SECTIONS:
        _, _, title_field, date_field = SECTIONS[section]
        if title_field and not out.get(title_field):
            out[title_field] = record.title
        if date_field and not out.get(date_field) and record.date:
            out[date_field] = record.date.isoformat()
    out['id'] = record.id
    return out


def _clean_details(data):
    return {k: v for k, v in (data or {}).items()
            if k not in _DROP_KEYS and v not in (None, '')}


def _norm_text(value):
    return ' '.join(str(value or '').split()).lower()


def _record_key(record_type, title, rec_date):
    return (record_type, _norm_text(title),
            rec_date.isoformat() if isinstance(rec_date, date) else str(rec_date or ''))


def _patient_title(section, row):
    _, _, title_field, _ = SECTIONS[section]
    if title_field:
        value = getattr(row, title_field, None)
        if section == 'radiology' and value:
            return f'{getattr(row, "scan_type", "")} — {value}'.strip(' —')
        if value:
            return str(value)
    return {'blood-gas': 'قراءة غازات دم', 'ecg': 'رسم قلب'}.get(section, 'سجل طبي')


def _to_date(value):
    if isinstance(value, date):
        return value
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _create_patient_row(section, patient_id, data, title, rec_date):
    model, _, title_field, date_field = SECTIONS[section]
    columns = {c.name for c in model.__table__.columns}
    values = {}
    for key, value in _clean_details(data).items():
        if key not in columns or key in ('id', 'patient_id'):
            continue
        col_type = model.__table__.columns[key].type
        if 'DATE' in str(col_type).upper() and not isinstance(value, date):
            value = _to_date(value)
            if value is None:
                continue
        if 'INTEGER' in str(col_type).upper() and isinstance(value, str):
            try:
                value = int(value)
            except ValueError:
                continue
        if 'BOOLEAN' in str(col_type).upper() and isinstance(value, str):
            value = value.lower() in ('true', '1', 'yes', 'نعم')
        values[key] = value
    if title_field and not values.get(title_field):
        values[title_field] = title
    if date_field and not values.get(date_field) and rec_date:
        values[date_field] = rec_date
    # حقول إجبارية في نماذج المريض
    if section == 'medications':
        values.setdefault('dosage', '—')
        values.setdefault('frequency', '—')
        values.setdefault('start_date', rec_date or date.today())
    if section == 'radiology':
        values.setdefault('scan_type', 'xray')
        values.setdefault('body_part', title)
    row = model(patient_id=patient_id, **values)
    db.session.add(row)
    return row


def _sync_records(member, patient, direction):
    added_family = added_patient = conflicts = 0
    ensure_family_record_details_column()
    family_records = FamilyMemberHealthRecord.query.filter_by(
        member_id=member.id).all()
    family_keys = {}
    family_title_keys = {}
    for record in family_records:
        family_keys.setdefault(
            _record_key(record.record_type, record.title, record.date), record)
        family_title_keys.setdefault(
            (record.record_type, _norm_text(record.title)), record)

    for section, (model, record_type, _, date_field) in SECTIONS.items():
        query = model.query.filter_by(patient_id=patient.id)
        if section == 'medications':
            # دواء متابعة رفض صاحبه إضافته للملف لا يُزامَن للأسرة
            query = query.filter(Medication.in_record_filter())
        rows = query.all()
        patient_keys = {}
        patient_title_keys = {}
        for row in rows:
            title = _patient_title(section, row)
            rec_date = getattr(row, date_field, None) if date_field else None
            patient_keys.setdefault(
                _record_key(record_type, title, rec_date), row)
            patient_title_keys.setdefault(
                (record_type, _norm_text(title)), row)
            if direction in ('both', 'to_family'):
                key = _record_key(record_type, title, rec_date)
                # سجل بلا تاريخ عند المريض يقابل نفس العنوان عند الفرد
                title_key = (record_type, _norm_text(title))
                if key in family_keys or (not rec_date
                                          and title_key in family_title_keys):
                    # موجود: لا استبدال صامت، والاختلاف يُعدّ تعارضًا
                    existing = family_keys.get(key) or family_title_keys[title_key]
                    if _clean_details(family_record_to_patient_dict(existing)) != \
                            _clean_details(row.to_dict()):
                        conflicts += 1
                    continue
                details = _clean_details(row.to_dict())
                record = FamilyMemberHealthRecord(
                    member_id=member.id, record_type=record_type, title=title,
                    date=rec_date or date.today(),
                    doctor_name=(details.get('treating_doctor')
                                 or details.get('ordering_doctor')
                                 or details.get('surgeon')),
                    hospital_name=(details.get('hospital')
                                   or details.get('facility')
                                   or details.get('lab_name')),
                    next_due_date=_to_date(details.get('next_due_date')
                                           or details.get('follow_up_date')),
                    details=json.dumps(details, ensure_ascii=False))
                db.session.add(record)
                family_keys[key] = record
                family_title_keys.setdefault(
                    (record_type, _norm_text(title)), record)
                added_family += 1
        if direction in ('both', 'to_patient'):
            for record in family_records:
                if RECORD_TYPE_TO_SECTION.get(record.record_type) != section:
                    continue
                key = _record_key(record_type, record.title, record.date)
                # عنوان الأشعة عند المريض مركّب، فقارن بالجزء المصور أيضًا
                alt_key = None
                data = family_record_to_patient_dict(record)
                if section == 'radiology' and data.get('body_part'):
                    alt_key = _record_key(
                        record_type,
                        f"{data.get('scan_type', '')} — {data['body_part']}".strip(' —'),
                        record.date)
                title_key = (record_type, _norm_text(record.title))
                existing_patient = patient_title_keys.get(title_key)
                same_title_no_date = existing_patient is not None and (
                    not date_field
                    or not getattr(existing_patient, date_field, None))
                if key in patient_keys or (alt_key and alt_key in patient_keys) \
                        or same_title_no_date:
                    continue
                _create_patient_row(section, patient.id, data,
                                    record.title, record.date)
                patient_keys[key] = True
                added_patient += 1
    return added_family, added_patient, conflicts


def _sync_vitals_visits(member, patient, direction):
    added = 0
    ensure_vital_signs_table()
    ensure_visit_logs_table()

    def vital_key(r):
        return (str(r.reading_date or ''), r.reading_time or '',
                r.temperature or '', r.heart_rate or '',
                r.respiratory_rate or '', r.blood_pressure or '',
                r.spo2 or '', r.blood_sugar or '')

    def visit_key(r):
        return (str(r.visit_date or ''), r.visit_time or '',
                _norm_text(r.provider), _norm_text(r.place))

    for model, key_fn, fields in (
            (VitalSignsReading, vital_key,
             ('reading_date', 'reading_time', 'temperature', 'heart_rate',
              'respiratory_rate', 'blood_pressure', 'spo2', 'blood_sugar',
              'notes', 'attachment_data')),
            (VisitLog, visit_key,
             ('visit_date', 'visit_time', 'provider', 'place', 'reason',
              'result_notes', 'follow_up_date', 'attachment_data'))):
        patient_rows = model.query.filter_by(patient_id=patient.id).all()
        family_rows = model.query.filter_by(family_member_id=member.id).all()
        patient_keys = {key_fn(r) for r in patient_rows}
        family_keys = {key_fn(r) for r in family_rows}
        if direction in ('both', 'to_family'):
            for row in patient_rows:
                if key_fn(row) in family_keys:
                    continue
                db.session.add(model(
                    family_member_id=member.id,
                    **{f: getattr(row, f, None) for f in fields}))
                family_keys.add(key_fn(row))
                added += 1
        if direction in ('both', 'to_patient'):
            for row in family_rows:
                if key_fn(row) in patient_keys:
                    continue
                db.session.add(model(
                    patient_id=patient.id,
                    **{f: getattr(row, f, None) for f in fields}))
                patient_keys.add(key_fn(row))
                added += 1
    return added


def _sync_basics(member, patient, direction):
    """بيانات أساسية: ملء الناقص فقط، والمتعارض يبقى كما هو في الطرفين."""
    filled = 0
    pairs = [('blood_type', 'blood_type'), ('height', 'height'),
             ('weight', 'weight'), ('gender', 'gender'),
             ('date_of_birth', 'date_of_birth')]
    for member_field, patient_field in pairs:
        m_val = getattr(member, member_field, None)
        p_val = getattr(patient, patient_field, None)
        if direction in ('both', 'to_family') and not m_val and p_val:
            setattr(member, member_field, p_val)
            filled += 1
        elif direction in ('both', 'to_patient') and not p_val and m_val:
            setattr(patient, patient_field, m_val)
            filled += 1
    # قوائم الفرد تتحد مع ما عند المريض بلا حذف
    if direction in ('both', 'to_family'):
        def load_list(value):
            try:
                parsed = json.loads(value or '[]')
                return parsed if isinstance(parsed, list) else [value]
            except Exception:
                return [value] if value else []

        unions = {
            'chronic_diseases': [d.name for d in Disease.query.filter_by(
                patient_id=patient.id).all()],
            'allergies': [a.allergen for a in Allergy.query.filter_by(
                patient_id=patient.id).all()],
            'current_medications': [m.name for m in Medication.query.filter_by(
                patient_id=patient.id, is_active=True).filter(Medication.in_record_filter()).all()],
        }
        for field, names in unions.items():
            current = load_list(getattr(member, field))
            merged = current + [n for n in names
                                if n and _norm_text(n) not in
                                {_norm_text(c) for c in current}]
            if merged != current:
                setattr(member, field, json.dumps(merged, ensure_ascii=False))
                filled += len(merged) - len(current)
    return filled


def run_sync(req, actor_user_id):
    member = FamilyMember.query.get(req.member_id)
    patient = Patient.query.get(req.target_patient_id)
    if not member or not patient or req.status != 'accepted':
        return None
    added_family, added_patient, conflicts = _sync_records(
        member, patient, req.direction)
    vitals_visits = _sync_vitals_visits(member, patient, req.direction)
    basics = _sync_basics(member, patient, req.direction)
    result = {'added_to_family': added_family,
              'added_to_patient': added_patient,
              'vitals_visits_added': vitals_visits,
              'basics_filled': basics, 'conflicts_kept': conflicts}
    req.last_synced_at = datetime.utcnow()
    req.last_result = json.dumps(result)
    _event(req, actor_user_id, 'synced', result)
    db.session.commit()
    return result


def decide_sync_request(req, target_user, accept, via_qr=False):
    """قبول/رفض صاحب الحساب وحده؛ القبول يربط ويزامن فورًا."""
    member = FamilyMember.query.get(req.member_id)
    req.status = 'accepted' if accept else 'rejected'
    req.decided_at = datetime.utcnow()
    req.qr_token_hash = None
    req.qr_expires_at = None
    _event(req, target_user.id, 'accepted' if accept else 'rejected',
           {'via_qr': via_qr})
    if accept and member:
        member.linked_user_id = target_user.id
        member.linked_patient_id = req.target_patient_id
        db.session.commit()
        result = run_sync(req, target_user.id)
        _notify(req.owner_user_id, 'تمت مزامنة ملف فرد عائلتك',
                'وافق صاحب الحساب على المزامنة وتمت إضافة السجلات '
                'الناقصة بلا حذف أي سجل. يمكنك فك الربط في أي وقت '
                'من ملف الفرد.', req.id)
        db.session.commit()
        return result
    db.session.commit()
    return None


def unlink_sync(req, actor_user_id):
    member = FamilyMember.query.get(req.member_id)
    req.status = 'unlinked'
    req.qr_token_hash = None
    req.qr_expires_at = None
    if member and member.linked_user_id == req.target_user_id:
        member.linked_user_id = None
        member.linked_patient_id = None
    _event(req, actor_user_id, 'unlinked')
    other = (req.target_user_id if actor_user_id == req.owner_user_id
             else req.owner_user_id)
    _notify(other, 'تم فك ربط مزامنة الملف الطبي',
            'توقفت مزامنة الملف الطبي بين الحسابين. ما نُسخ قبل فك '
            'الربط يبقى كما هو في كل ملف، ولن تتم مزامنة جديدة إلا '
            'بطلب وموافقة جديدين.', req.id)
    db.session.commit()


def auto_sync_for_member(member_id):
    """مزامنة عند فتح ملف الفرد إن كان الربط مقبولًا — إضافة الناقص فقط."""
    try:
        ensure_family_sync_tables()
        req = FamilySyncRequest.query.filter_by(
            member_id=member_id, status='accepted').first()
        if req:
            run_sync(req, req.owner_user_id)
    except Exception:
        db.session.rollback()


def auto_sync_for_patient(patient_id):
    try:
        ensure_family_sync_tables()
        for req in FamilySyncRequest.query.filter_by(
                target_patient_id=patient_id, status='accepted').all():
            run_sync(req, req.target_user_id)
    except Exception:
        db.session.rollback()
