-- home_care بندا 2 و3: اعتذار مقدم يرفض عرضه وحده (الطلب يبقى
-- مفتوحًا) + سعر مريض اختياري بسعر مضاد حتى 3 جولات.
-- إضافات آمنة على جداول قائمة فقط، لا حذف بيانات ولا استبدال
-- جدول، ولا لمس معمل/أشعة/صيدلية. التطبيق يضيف نفس الأعمدة
-- ذاتيًا (checkfirst) ويسقط القيد القديم على Postgres لأن
-- الإقلاع لا يشغّل migrations؛ هذه الهجرة توثيق وتطبيق يدوي
-- اختياري في Supabase الحالي نفسه. RLS قائم بلا سياسات عامة —
-- لم يُتحقق منه مستقلًا داخل Supabase.
-- FK: لا مفاتيح جديدة (counter_of_offer_id رقم بلا FK بنفس نمط
-- order_id) فلا شيء يعطّل purge حذف الحساب؛ إخفاء الهوية يفرّغ
-- patient_price_note.

-- بند 3: سعر حدده المريض (patient_price_egp القديم مرآة توافق)
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS patient_price_amount FLOAT;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS patient_price_currency
  VARCHAR(3) DEFAULT 'EGP';
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS patient_price_note TEXT;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS patient_price_set_at TIMESTAMP;

-- بندا 2/3: أساس العرض/المضاد/الجولة/سبب الرفض ومن قرر
ALTER TABLE order_offers
  ADD COLUMN IF NOT EXISTS offer_basis VARCHAR(30)
  DEFAULT 'provider_offer';
ALTER TABLE order_offers
  ADD COLUMN IF NOT EXISTS counter_of_offer_id INTEGER;
ALTER TABLE order_offers
  ADD COLUMN IF NOT EXISTS counter_round INTEGER DEFAULT 0;
ALTER TABLE order_offers
  ADD COLUMN IF NOT EXISTS rejection_reason_code VARCHAR(60);
ALTER TABLE order_offers
  ADD COLUMN IF NOT EXISTS decision_by_role VARCHAR(20);

-- تاريخ عروض متعدد الصفوف لكل مقدم (مضاد superseded/اعتذار/
-- إعادة عرض): إسقاط القيد الفريد القديم، وسعر صف الاعتذار
-- بلا قيمة، ونشط واحد فقط بفهرس فريد جزئي.
ALTER TABLE order_offers
  DROP CONSTRAINT IF EXISTS uq_order_offer_provider;
ALTER TABLE order_offers ALTER COLUMN price_egp DROP NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_order_offer_active_pending
  ON order_offers (kind, order_id, provider_user_id)
  WHERE status = 'pending' AND provider_user_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_order_offers_order_status
  ON order_offers (kind, order_id, status);

-- بند 2 حارس قاعدة بيانات: لا trigger/كود يغلق طلب home_care
-- إلى rejected بسبب اعتذار مقدم. الانتقال إلى rejected ممنوع
-- ما دام عرض نشط قائمًا أو دفعة توزيع منتظرة. (إلغاء المريض
-- cancelled وانتهاء الوقت expired وقبول العرض مسارات أخرى
-- يحرسها كود الخدمة ORDER_CLOSE_NOT_ALLOWED.)
CREATE OR REPLACE FUNCTION guard_home_care_reject_close()
RETURNS trigger AS $$
BEGIN
  IF NEW.dispatch_mode IS NOT NULL
     AND NEW.flow_status = 'rejected'
     AND COALESCE(OLD.flow_status, '') <> 'rejected' THEN
    IF NEW.dispatch_next_at IS NOT NULL OR EXISTS (
      SELECT 1 FROM order_offers
      WHERE kind = 'home_care' AND order_id = NEW.id
        AND status = 'pending'
    ) THEN
      RAISE EXCEPTION 'ORDER_CLOSE_NOT_ALLOWED: اعتذار مقدم '
        'واحد لا يغلق طلب الرعاية المنزلية';
    END IF;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_guard_home_care_reject_close
  ON nursing_service_requests;
CREATE TRIGGER trg_guard_home_care_reject_close
  BEFORE UPDATE OF flow_status ON nursing_service_requests
  FOR EACH ROW EXECUTE FUNCTION guard_home_care_reject_close();

-- ── خطة التراجع (يدوية، بترتيب عكسي، بلا حذف بيانات طلبات) ──
-- 1) DROP TRIGGER IF EXISTS trg_guard_home_care_reject_close
--      ON nursing_service_requests;
--    DROP FUNCTION IF EXISTS guard_home_care_reject_close();
-- 2) DROP INDEX IF EXISTS uq_order_offer_active_pending;
--    (لا تُعد القيد الفريد القديم إلا بعد دمج صفوف العروض
--     المتعددة لكل مقدم يدويًا — وإلا يفشل الإنشاء على بيانات
--     مضاد/اعتذار حقيقية؛ التراجع الآمن يبقي الصفوف كما هي.)
-- 3) الأعمدة الجديدة nullable/افتراضية: إبقاؤها لا يكسر كودًا
--    أقدم (يتجاهلها)، وحذفها اختياري لاحقًا بعد التأكد أن لا
--    سعر مريض/مضاد حي يعتمد عليها:
--    ALTER TABLE order_offers DROP COLUMN IF EXISTS
--      offer_basis, DROP COLUMN IF EXISTS counter_of_offer_id,
--      DROP COLUMN IF EXISTS counter_round,
--      DROP COLUMN IF EXISTS rejection_reason_code,
--      DROP COLUMN IF EXISTS decision_by_role;
--    ALTER TABLE nursing_service_requests DROP COLUMN IF EXISTS
--      patient_price_amount, DROP COLUMN IF EXISTS
--      patient_price_currency, DROP COLUMN IF EXISTS
--      patient_price_note, DROP COLUMN IF EXISTS
--      patient_price_set_at;
-- 4) price_egp يبقى nullable (صفوف اعتذار بلا سعر) — إعادة
--    NOT NULL تتطلب حذف/ملء تلك الصفوف أولًا، ولا يُنصح بها.
-- كود التطبيق قبل هذه الدفعة يتعامل مع patient_price_egp
-- القديم، فالتراجع البرمجي وحده آمن دون عكس الهجرة.
