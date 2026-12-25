"""قاموس أدوية مصر CC0 + أسعار/مخزون صيدليات — جداول جديدة بلا
استبدال drug_database القائم ولا أسعار محلية."""
from datetime import datetime

from src.models.user import db


class Drug(db.Model):
    __tablename__ = 'drugs'

    id = db.Column(db.Integer, primary_key=True)
    name_ar = db.Column(db.String(300), index=True)
    name_en = db.Column(db.String(300), nullable=False, index=True)
    active_ingredient = db.Column(db.String(500), index=True)
    active_ingredient_normalized = db.Column(db.String(500), index=True)
    dosage_form = db.Column(db.String(80))
    strength = db.Column(db.String(80))
    manufacturer = db.Column(db.String(300))
    drug_class = db.Column(db.Text)  # تصنيفات المصدر تتجاوز 300 حرف
    route = db.Column(db.String(80))
    # سعر مرجعي من المصدر فقط — لا تحديث تلقائي، وسعر الصيدلية معتمد
    reference_price_egp = db.Column(db.Float)
    source = db.Column(db.String(120),
                       default='karem505/egyptian-drug-database CC0')
    source_updated_at = db.Column(db.String(40), default='2026-06')
    dedupe_key = db.Column(db.String(700), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow)

    def to_dict(self, pharmacy_offers=None):
        return {
            'id': self.id,
            'name_ar': self.name_ar,
            'name_en': self.name_en,
            'active_ingredient': self.active_ingredient,
            'dosage_form': self.dosage_form,
            'strength': self.strength,
            'manufacturer': self.manufacturer,
            'drug_class': self.drug_class,
            'route': self.route,
            'reference_price_egp': self.reference_price_egp,
            'reference_price_note': 'سعر مرجعي من قاعدة CC0 — سعر الصيدلية هو المعتمد',
            'pharmacy_offers': pharmacy_offers or [],
        }


class PharmacyDrug(db.Model):
    __tablename__ = 'pharmacy_drugs'
    __table_args__ = (
        db.UniqueConstraint('pharmacy_user_id', 'drug_id',
                            name='uq_pharmacy_drug'),
    )

    id = db.Column(db.Integer, primary_key=True)
    pharmacy_user_id = db.Column(db.Integer, db.ForeignKey('users.id'),
                                 nullable=False, index=True)
    provider_registration_id = db.Column(db.Integer, index=True)
    drug_id = db.Column(db.Integer, db.ForeignKey('drugs.id'),
                        nullable=False, index=True)
    price_egp = db.Column(db.Float)
    stock_quantity = db.Column(db.Integer)
    is_available = db.Column(db.Boolean, default=True)
    duration_minutes = db.Column(db.Integer)
    preparation_note = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow)


_ready = False


def ensure_drug_tables():
    global _ready
    if _ready:
        return
    for model in (Drug, PharmacyDrug):
        model.__table__.create(db.engine, checkfirst=True)
    if db.engine.dialect.name == 'postgresql':
        from sqlalchemy import text
        # توسيع آمن قابل لإعادة التشغيل: سجل مصدر واحد بتصنيف 315
        # حرفًا كان يرفض دفعة الاستيراد كاملة في VARCHAR(300)
        try:
            with db.engine.begin() as conn:
                col_type = conn.execute(text(
                    "SELECT data_type FROM information_schema.columns "
                    "WHERE table_schema = current_schema() "
                    "AND table_name = 'drugs' "
                    "AND column_name = 'drug_class'")).scalar()
                if col_type and col_type != 'text':
                    conn.execute(text(
                        'ALTER TABLE drugs ALTER COLUMN drug_class '
                        'TYPE TEXT'))
        except Exception:
            pass
        statements = [
            'CREATE EXTENSION IF NOT EXISTS pg_trgm',
            'CREATE INDEX IF NOT EXISTS ix_drugs_name_ar_trgm '
            'ON drugs USING gin (name_ar gin_trgm_ops)',
            'CREATE INDEX IF NOT EXISTS ix_drugs_name_en_trgm '
            'ON drugs USING gin (name_en gin_trgm_ops)',
            'CREATE INDEX IF NOT EXISTS ix_drugs_ingredient_trgm '
            'ON drugs USING gin (active_ingredient gin_trgm_ops)',
            'CREATE INDEX IF NOT EXISTS ix_drugs_ingredient_norm '
            'ON drugs (active_ingredient_normalized)',
        ]
        for statement in statements:
            try:
                with db.engine.begin() as conn:
                    conn.execute(text(statement))
            except Exception:
                pass  # صلاحية امتداد قد تحتاج Supabase — البحث يرجع بديلًا
    _ready = True
