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

## home_care مرحلة 1 (رعاية منزلية)
فئة رابعة `home_care` (nursing/home_visit/home_service) فوق
`nursing_service_requests` القائم بترجمة حالاته
(PENDING→submitted … COMPLETED→completed) دون تغيير
معمل/أشعة/صيدلية، وطلبات تمريض قديمة `dispatch_mode=NULL`
بمسارها القائم. جديد فقط: `order_offers` (عرض بسعر صريح من
المقدم وصلاحية وحالات pending/accepted/rejected/withdrawn/
expired/closed) و`data_access_log` (من/مستوى preview|full/
أسماء حقول فقط بلا قيم طبية) وأعمدة آمنة على جدول التمريض
(flow/price/appointment/address_snapshot/expires/idempotency/
dispatch_mode direct|open/area_label/service_category/
accepted_offer_id). التغطية من `provider_services` +
`provider_profiles.service_areas/city` القائمة — لا جدول تغطية
جديد هذه المرحلة. قبول ذري أول-يفوز بتحديث مشروط واحد
(nurse_id فارغ + حالة مفتوحة + صلاحية) وإغلاق باقي العروض؛
سعر تقديري موسوم «تقديري» من خدمة المقدم المعلنة فقط والنهائي
بعرض مقبول مقفل؛ خصوصية مراحل: قبل القبول منطقة/وقت
تقريبي/وصف لازم فقط، وبعده عنوان تفصيلي وتواصل ومرفقات
لازمة للمقبول فقط (ومسارات تمريض/صندوق قديمة أُغلقت عن
العنوان قبل الإسناد وقبول home_care المباشر)؛ إشعارات بنفس
فصل حدث/مهمة/محاولة ولا «تم إخطار» إلا نجاح قناة مسجل؛ خدمة
بلا مقدم معتمد يغطي المنطقة مقفولة خادميًا وواجهة. واجهة:
`/orders/new/home_care` (مباشر/مفتوح) وعروض داخل
`/orders/home_care/{id}` و`/provider/orders` للممرض.
هجرة: `supabase/migrations/20261223080000_home_care_phase1.sql`
+ إنشاء ذاتي checkfirst. FK: SET NULL تدقيقي لا يعطّل purge،
وإخفاء الهوية يفرّغ عنوان/وصف طلبات صاحب الحساب ويسحب عروضه
المعلقة.
مؤجل صراحة لمراحل لاحقة: رفع سعر مريض، سياسات إلغاء
متدرجة/محفوظة، شاشات مقارنة كاملة، هدوء إشعارات، دفعات
منطقة، جدول تغطية هندسي، تقرير زيارة موثق (ملاحظات الزيارة
القائمة باقية)، RLS غير متحقق مستقلًا داخل Supabase، واختبار
هاتف/حساب إنتاجي لم يحدثا هنا.
