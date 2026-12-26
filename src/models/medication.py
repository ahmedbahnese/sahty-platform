from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, time
from src.models.user import db

class Medication(db.Model):
    __tablename__ = 'medications'
    
    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey('patients.id'), nullable=False)
    doctor_id = db.Column(db.Integer, db.ForeignKey('doctors.id'))
    prescription_id = db.Column(db.Integer, db.ForeignKey('prescriptions.id'))   # مصدر الوصفة
    source = db.Column(db.String(30), default='manual')  # manual / prescription / import
    
    # معلومات الدواء
    name = db.Column(db.String(200), nullable=False)
    generic_name = db.Column(db.String(200))
    dosage = db.Column(db.String(100))  # جرعة الطبيب كما كُتبت، لا تُخترع
    strength = db.Column(db.String(100))  # التركيز
    route = db.Column(db.String(50))  # طريقة التناول: بالفم/حقن/موضعي...
    prescriber_name = db.Column(db.String(200))
    form = db.Column(db.String(50))  # tablet, capsule, syrup, injection, etc.
    
    # تعليمات الاستخدام
    frequency = db.Column(db.String(100))  # مرات التناول كما وُصفت
    duration = db.Column(db.String(100))  # 7 days, 2 weeks, etc.
    instructions = db.Column(db.Text)
    
    # مواعيد التناول
    start_date = db.Column(db.Date)
    reminder_enabled = db.Column(db.Boolean, default=False)
    end_date = db.Column(db.Date)
    
    # حالة الدواء
    # يظهر في الملف الطبي؟ دواء المتابعة الجديد ينتظر جواب المستخدم
    # (نعم/لا بعد الحفظ) فيبدأ False من واجهة المتابعة فقط؛ القديم
    # وكل مسار آخر True/NULL = ظاهر كما كان بلا فقد.
    in_medical_record = db.Column(db.Boolean, default=True)
    is_active = db.Column(db.Boolean, default=True)
    is_completed = db.Column(db.Boolean, default=False)
    
    # معلومات إضافية
    side_effects = db.Column(db.Text)
    warnings = db.Column(db.Text)
    interactions = db.Column(db.Text)
    attachment_data = db.Column(db.Text)                      # base64 صورة الروشتة
    
    # إعدادات الإشعارات
    notify_family = db.Column(db.Boolean, default=False)
    notify_doctor_on_missed = db.Column(db.Boolean, default=False)
    missed_dose_threshold = db.Column(db.Integer, default=3)  # عدد الجرعات الفائتة قبل إشعار الطبيب
    
    # تواريخ
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # العلاقات
    schedules = db.relationship('MedicationSchedule', backref='medication', lazy=True, cascade='all, delete-orphan')
    logs = db.relationship('MedicationLog', backref='medication', lazy=True)
    
    @classmethod
    def in_record_filter(cls):
        """شرط ظهور الدواء في أسطح الملف الطبي: True أو NULL
        (قديم قبل العمود) ظاهر، False الصريحة وحدها تخفي."""
        return db.or_(cls.in_medical_record.is_(True),
                      cls.in_medical_record.is_(None))

    def to_dict(self):
        return {
            'id': self.id,
            'patient_id': self.patient_id,
            'doctor_id': self.doctor_id,
            'prescription_id': self.prescription_id,
            'source': self.source,
            'name': self.name,
            'generic_name': self.generic_name,
            'dosage': self.dosage,
            'strength': self.strength,
            'route': self.route,
            'prescriber_name': self.prescriber_name,
            'reminder_enabled': bool(self.reminder_enabled),
            'form': self.form,
            'frequency': self.frequency,
            'duration': self.duration,
            'instructions': self.instructions,
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'end_date': self.end_date.isoformat() if self.end_date else None,
            'in_medical_record': self.in_medical_record is not False,
            'is_active': self.is_active,
            'is_completed': self.is_completed,
            'side_effects': self.side_effects,
            'warnings': self.warnings,
            'interactions': self.interactions,
            'attachment_data': self.attachment_data,
            'notify_family': self.notify_family,
            'notify_doctor_on_missed': self.notify_doctor_on_missed,
            'missed_dose_threshold': self.missed_dose_threshold,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
            **self._reminder_fields(),
        }

    def _reminder_fields(self):
        try:
            schedules = [s for s in (self.schedules or []) if s.is_active]
        except Exception:
            schedules = []
        from src.services.record_batch2 import medication_status
        from src.services.medication_reminders import schedule_days
        days = None
        for schedule in schedules:
            days = schedule_days(schedule)
            if days is not None:
                break
        return {
            'schedule_times': sorted(
                s.time_of_day.strftime('%H:%M') for s in schedules if s.time_of_day),
            # None = كل يوم؛ قائمة = أيام محددة (0=الاثنين..6=الأحد)
            'reminder_days': days,
            'schedules': [s.to_dict() for s in schedules],
            'status': medication_status(self),
        }

class MedicationSchedule(db.Model):
    __tablename__ = 'medication_schedules'
    
    id = db.Column(db.Integer, primary_key=True)
    medication_id = db.Column(db.Integer, db.ForeignKey('medications.id'), nullable=False)
    
    # جدولة التناول
    time_of_day = db.Column(db.Time, nullable=False)
    days_of_week = db.Column(db.String(20))  # JSON string: [1,2,3,4,5] for weekdays
    
    # تذكيرات
    reminder_enabled = db.Column(db.Boolean, default=True)
    reminder_minutes_before = db.Column(db.Integer, default=15)
    
    # حالة الجدولة
    is_active = db.Column(db.Boolean, default=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def to_dict(self):
        return {
            'id': self.id,
            'medication_id': self.medication_id,
            'time_of_day': self.time_of_day.isoformat() if self.time_of_day else None,
            'days_of_week': self.days_of_week,
            'reminder_enabled': self.reminder_enabled,
            'reminder_minutes_before': self.reminder_minutes_before,
            'is_active': self.is_active,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }

class MedicationLog(db.Model):
    __tablename__ = 'medication_logs'
    
    id = db.Column(db.Integer, primary_key=True)
    medication_id = db.Column(db.Integer, db.ForeignKey('medications.id'), nullable=False)
    patient_id = db.Column(db.Integer, db.ForeignKey('patients.id'), nullable=False)
    
    # سجل التناول
    scheduled_time = db.Column(db.DateTime, nullable=False)
    actual_time = db.Column(db.DateTime)
    status = db.Column(db.String(20), nullable=False)  # taken, missed, skipped, delayed
    
    # تفاصيل إضافية
    notes = db.Column(db.Text)
    side_effects_experienced = db.Column(db.Text)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def to_dict(self):
        return {
            'id': self.id,
            'medication_id': self.medication_id,
            'patient_id': self.patient_id,
            'scheduled_time': self.scheduled_time.isoformat() if self.scheduled_time else None,
            'actual_time': self.actual_time.isoformat() if self.actual_time else None,
            'status': self.status,
            'notes': self.notes,
            'side_effects_experienced': self.side_effects_experienced,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }


class PharmacyOrder(db.Model):
    """طلبات أدوية المريض من الصيدلية."""
    __tablename__ = 'pharmacy_orders'

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey('patients.id'), nullable=False)

    # نوع الطلب: paper_prescription / manual / from_prescription
    order_type = db.Column(db.String(30), nullable=False, default='manual')

    # الوصفة الورقية (رفع صورة)
    prescription_image_path = db.Column(db.String(500))
    prescription_image_name = db.Column(db.String(200))

    # الوصفة من المنصة (from_prescription)
    source_prescription_id = db.Column(db.Integer, db.ForeignKey('prescriptions.id'))

    # الأدوية المدخلة يدوياً أو المعدّلة
    # JSON: [{"name":"...", "dosage":"...", "quantity":"...", "notes":"..."}]
    medications_json = db.Column(db.Text, default='[]')

    # الصيدلية المفضّلة
    preferred_pharmacy_name = db.Column(db.String(200))
    preferred_pharmacy_id   = db.Column(db.Integer)   # قد يُربط بجدول مزودين مستقبلاً
    fulfillment_method      = db.Column(db.String(30), default='pickup')
    delivery_address        = db.Column(db.Text)

    # ملاحظات عامة
    notes = db.Column(db.Text)

    # سير العمل: pending → confirmed → dispensed | cancelled
    # توصيل: pending → confirmed → out_for_delivery → delivered | cancelled
    status = db.Column(db.String(30), default='pending')
    dispensed_at = db.Column(db.DateTime)
    cancelled_reason = db.Column(db.Text)

    # مندوب التوصيل (لطلبات التوصيل إلى المنزل فقط)
    courier_name = db.Column(db.String(200))
    courier_phone = db.Column(db.String(50))
    courier_notes = db.Column(db.Text)
    out_for_delivery_at = db.Column(db.DateTime)
    delivered_at = db.Column(db.DateTime)

    # الاسترجاع: none → requested → approved/rejected → completed
    # (التسوية المالية مع الصيدلية مباشرة — لا دفع إلكتروني في المنصة)
    return_status = db.Column(db.String(30), default='none')
    return_reason = db.Column(db.Text)
    return_requested_at = db.Column(db.DateTime)
    return_decision_note = db.Column(db.Text)
    return_decided_at = db.Column(db.DateTime)
    return_completed_at = db.Column(db.DateTime)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # OrderFlow (إضافات آمنة فوق الجدول القائم)
    flow_status = db.Column(db.String(30))
    price_state = db.Column(db.String(30), default='estimated')
    price_breakdown_json = db.Column(db.Text)
    service_fee_egp = db.Column(db.Float)
    delivery_fee_egp = db.Column(db.Float)
    total_egp = db.Column(db.Float)
    # Phase 7: سقفا سعر (كتالوج الجهة / يرفعه المريض) وفعّال
    provider_ceiling_egp = db.Column(db.Float)
    patient_ceiling_egp = db.Column(db.Float)
    max_total_egp = db.Column(db.Float)
    appointment_state = db.Column(db.String(20), default='none')
    proposed_datetime = db.Column(db.DateTime)
    address_snapshot_json = db.Column(db.Text)
    manual_review = db.Column(db.Boolean, default=False)
    expires_at = db.Column(db.DateTime)
    idempotency_key = db.Column(db.String(120))
    submitted_at = db.Column(db.DateTime)

    @property
    def medications(self):
        import json as _json
        try:
            return _json.loads(self.medications_json or '[]')
        except Exception:
            return []

    def to_dict(self):
        return {
            'id': self.id,
            'patient_id': self.patient_id,
            'order_type': self.order_type,
            'prescription_image_path': self.prescription_image_path,
            'prescription_image_name': self.prescription_image_name,
            'source_prescription_id': self.source_prescription_id,
            'medications': self.medications,
            'preferred_pharmacy_name': self.preferred_pharmacy_name,
            'preferred_pharmacy_id': self.preferred_pharmacy_id,
            'fulfillment_method': self.fulfillment_method,
            'delivery_address': self.delivery_address,
            'notes': self.notes,
            'status': self.status,
            'dispensed_at': self.dispensed_at.isoformat() if self.dispensed_at else None,
            'cancelled_reason': self.cancelled_reason,
            'courier_name': self.courier_name,
            'courier_phone': self.courier_phone,
            'courier_notes': self.courier_notes,
            'out_for_delivery_at': self.out_for_delivery_at.isoformat() if self.out_for_delivery_at else None,
            'delivered_at': self.delivered_at.isoformat() if self.delivered_at else None,
            'return_status': self.return_status or 'none',
            'return_reason': self.return_reason,
            'return_requested_at': self.return_requested_at.isoformat() if self.return_requested_at else None,
            'return_decision_note': self.return_decision_note,
            'return_decided_at': self.return_decided_at.isoformat() if self.return_decided_at else None,
            'return_completed_at': self.return_completed_at.isoformat() if self.return_completed_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class DrugDatabase(db.Model):
    __tablename__ = 'drug_database'
    
    id = db.Column(db.Integer, primary_key=True)
    
    # معلومات الدواء
    trade_name = db.Column(db.String(200), nullable=False)
    generic_name = db.Column(db.String(200), nullable=False)
    manufacturer = db.Column(db.String(200))
    
    # التصنيف
    category = db.Column(db.String(100))
    therapeutic_class = db.Column(db.String(100))
    
    # معلومات الجرعة
    available_strengths = db.Column(db.Text)  # JSON string
    dosage_forms = db.Column(db.Text)  # JSON string
    
    # معلومات السلامة
    contraindications = db.Column(db.Text)
    side_effects = db.Column(db.Text)
    drug_interactions = db.Column(db.Text)
    warnings = db.Column(db.Text)
    
    # معلومات إضافية
    pregnancy_category = db.Column(db.String(10))
    storage_conditions = db.Column(db.Text)
    
    # السعر والتوفر
    average_price = db.Column(db.Float)
    is_available = db.Column(db.Boolean, default=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def to_dict(self):
        return {
            'id': self.id,
            'trade_name': self.trade_name,
            'generic_name': self.generic_name,
            'manufacturer': self.manufacturer,
            'category': self.category,
            'therapeutic_class': self.therapeutic_class,
            'available_strengths': self.available_strengths,
            'dosage_forms': self.dosage_forms,
            'contraindications': self.contraindications,
            'side_effects': self.side_effects,
            'drug_interactions': self.drug_interactions,
            'warnings': self.warnings,
            'pregnancy_category': self.pregnancy_category,
            'storage_conditions': self.storage_conditions,
            'average_price': self.average_price,
            'is_available': self.is_available,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }
