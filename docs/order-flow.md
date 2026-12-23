# منظومة طلبات صحتي الموحدة (OrderFlow)

طبقة موحدة فوق الجداول القائمة — **لا جدول `orders` جديد، لا دمج،
لا حذف أو استبدال بيانات/جداول/وظائف**. إضافات آمنة قابلة للتراجع.

## فحص قبل التنفيذ (مطابقة معتمدة)
- أُعيد استخدام: `lab_requests`، `radiology_requests`،
  `pharmacy_orders`، `lab_test_catalog` (249)، `imaging_exams` (97)،
  `lab_test_prices`/`imaging_prices`، `exam_questions`/`exam_answers`،
  `request_instructions`، `kidney_function_results`، `drugs`
  (25,066)، `pharmacy_drugs`، `provider_request_events` (وُسّع)،
  `provider_registrations`/`provider_profiles`، `notifications` +
  Push، `medical_documents` + B2 خاص.
- `lab_tests` مشغول بنتائج المريض — لم يُعاد تسميته.
- ربط معمل/أشعة كان بالاسم: أُضيف `provider_registration_id` ثابت،
  والاسم باقٍ للعرض/توافق قديم (مطابقة تامة فقط للقديم).
- حالات قائمة مختلفة تُترجم (`flow_status`) لا تُستبدل فجأة.
- أسعار/تحضير/مدد فارغة بلا مصدر تبقى فارغة — لا اختراع.
- ملفات قديمة بمسارات محلية تبقى كما هي.
- RLS في الهجرات/الإنشاء الذاتي بلا سياسات عامة، وفحص خادمي لكل
  طلب — **لم يُتحقق منه مستقلًا داخل Supabase**.
- لا WhatsApp Business API؛ `wa.me` يدوي فقط.

## جديد وسببه (جداول مساندة صغيرة فقط)
- `order_drafts`: مسودة مستقلة لا تظهر مرسلة.
- `order_price_history`: سعر قديم/جديد/سبب/معدّل/موافق/وقت، بلا حذف.
- `order_notification_jobs` + `order_notification_attempts`: حدث ≠
  مهمة ≠ نجاح؛ نجاح فقط بتأكيد قناة (in-app محفوظ/Push مقبول)،
  queue وإعادة محاولة وdedupe.
- `order_idempotency_keys`: منع تكرار API/ضغط.
- `user_saved_locations`: موقع موحد بموافقة، يدوي كامل، قابل حذف،
  بلا سجل تحركات.
- أعمدة OrderFlow على الجداول الثلاثة: `flow_status`، `price_state`،
  تفصيل سعر، رسوم، `appointment_state`، موعد مقترح، لقطة عنوان،
  مراجعة يدوية، انتهاء، idempotency، وقت إرسال.
- FK حذف حساب: شخصي CASCADE، تدقيق/سعر/إشعار SET NULL بلا بيانات
  طبية شخصية؛ إخفاء الهوية يحذف مسودة/موقع/مفاتيح ويفرّغ لقطات
  العناوين. لا RESTRICT يعطّل purge.

## APIs
`GET /api/orders/availability|catalog/<kind>|questions|providers/<kind>`،
`POST /api/orders/quote`، `POST /api/orders/<kind>` (تأكيد مريض
صريح فقط)، `GET /api/orders`، `GET /api/orders/<kind>/<id>`،
`POST .../transition|price|price/approve|appointment`،
`GET .../ics` (موعد مؤكد فقط)، `GET/PUT/DELETE
/api/orders/drafts/<kind>|location`، `GET /api/provider/orders`،
`POST /api/orders/notifications/run-due` (إدارة؛ والصيانة اليومية).

قواعد: حالات موحدة
draft/submitted/under_review/needs_action/accepted/scheduled/
in_progress/ready/completed/rejected/cancelled/expired بانتقالات
مسموحة لكل نوع خادميًا؛ قبول ≠ موعد/سعر نهائي؛ سعر
estimated/provider_confirmed/patient_accepted/locked ولا تنفيذ
بسعر معدّل إلا بموافقة مريض؛ جهة لا تقدم العنصر فعلًا أو غير
معتمدة = رفض `ORDER_NO_PROVIDER` وقفل واجهة (لا طلب في الفراغ)؛
تحضير بمصدر جهة ثم كتالوج مراجع وإلا تأكيد جهة؛ لا قرار AI
بالتشخيص/صبغة/تخدير؛ كلى رفع ≠ اعتماد (قائم).

## واجهة
`/orders/new/{lab,radiology,pharmacy}` معالج 5 مراحل (بحث
debounce 300ms حتى 10+مزيد، chips، نص حر للمراجعة، جهات فعلية،
تنفيذ/عنوان/موقع بموافقة، أسئلة/تحضير، مراجعة سعر وزر تأكيد
نهائي بهذه الخطوة فقط، نجاح برقم/جهة/حالة/خطوة تالية وإشعار
صادق)، `/orders` طلباتي بفلاتر، `/orders/{kind}/{id}` تفاصيل
وتimeline ومرفقات B2، `/provider/orders` لوحة جهة للمسند فقط.
Mobile First RTL، لمس 44px، skeleton، مسودة تلقائية، منع ضغط
متكرر، aria/تباين قدر الإمكان.

## هجرة
`supabase/migrations/20261223020000_order_flow.sql` (توثيق/تطبيق
يدوي) + إنشاء ذاتي checkfirst بنفس نمط المشروع لأن الإقلاع لا
يشغّل migrations.

## مؤجل/حدود صادقة
- RLS غير متحقق مستقلًا داخل Supabase.
- المسارات القديمة لطلب مركز من الدليل بلا حساب معتمد تبقى
  للتوافق (طلبات قديمة/طبيب)؛ المنع الصارم «لا طلب في الفراغ»
  مطبق في OrderFlow واجهة وخادمًا، وعند تمرير
  `provider_registration_id` للمسارات القديمة.
- مراجعة إجابات/كلى وتعليمات نهائية من صفحات المعمل/الأشعة
  القائمة؛ تفاصيل OrderFlow تعرضها وترفق مستندات.
- Push يفشل بصدق بلا اشتراك/مفاتيح ويسجل محاولة؛ إعادة المحاولة
  بالصيانة اليومية/إدارة.
- اختبار هاتف حقيقي وحساب مريض/جهة إنتاجيين لم يحدثا هنا.
