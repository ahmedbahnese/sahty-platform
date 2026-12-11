import { createContext, useCallback, useContext, useEffect, useState } from 'react'

// لغة الواجهة: عربي (افتراضي، RTL) أو إنجليزي (LTR).
// الاختيار يتحفظ في localStorage ويثبت بعد إعادة التحميل.
// الترجمة بقاموس مفتاحه النص العربي نفسه: t('الأطباء') ترجع النص
// الإنجليزي عند اختيار الإنجليزية، وترجع النص كما هو إن لم توجد ترجمة
// (أسماء الأطباء والمنشآت والبيانات الحقيقية لا تُترجم أبدًا).
const LanguageContext = createContext({ lang: 'ar', setLang: () => {}, t: (s) => s })

const EN = {
  // التنقل والهيكل العام
  'صحتي': 'Sahty',
  'الرئيسية': 'Home',
  'الأطباء': 'Doctors',
  'الدليل الطبي': 'Medical Directory',
  'الجهات الطبية': 'Medical Facilities',
  'الخدمات': 'Services',
  'الخدمات الطبية': 'Medical Services',
  'بنك الدم': 'Blood Bank',
  'الطوارئ': 'Emergency',
  'تسجيل الدخول': 'Sign In',
  'دخول': 'Sign In',
  'إنشاء حساب': 'Create Account',
  'إنشاء حساب جديد': 'Create New Account',
  'تسجيل الخروج': 'Sign Out',
  'لوحتي': 'My Dashboard',
  'لوحة التحكم': 'Dashboard',
  'لوحة الإدارة': 'Admin Panel',
  'المواعيد': 'Appointments',
  'مواعيد المرضى': 'Patient Appointments',
  'الملف الطبي': 'Medical Record',
  'الملخص السريري': 'Clinical Summary',
  'الوصفات': 'Prescriptions',
  'الوصفات الدوائية': 'Prescriptions',
  'الأدوية': 'Medications',
  'متابعة الأدوية': 'Medication Tracking',
  'التحاليل': 'Lab Tests',
  'طلبات التحاليل': 'Lab Requests',
  'الأشعة': 'Radiology',
  'طلبات الأشعة': 'Radiology Requests',
  'صحة الأسرة': 'Family Health',
  'المساعد الذكي': 'AI Assistant',
  'الإشعارات': 'Notifications',
  'الإعدادات': 'Settings',
  'إعدادات الحساب': 'Account Settings',
  'حسابي': 'My Account',
  'الملف الشخصي': 'Profile',
  'تغيير كلمة المرور': 'Change Password',
  'المساعدة': 'Help',
  'إدارة المرضى': 'Manage Patients',
  'إدارة المستخدمين': 'Manage Users',
  'التقارير': 'Reports',
  'الاستشارات': 'Consultations',
  'خدمات التمريض': 'Nursing Services',
  'طلبات الدم': 'Blood Requests',
  'بحث في القائمة': 'Search menu',
  'لا توجد نتائج': 'No results',
  'رعايتك تبدأ هنا': 'Your care starts here',
  'تبديل الدور': 'Switch Role',
  'تقديم كطبيب أو تمريض': 'Apply as Doctor or Nurse',
  'حساب المريض': 'Patient Account',
  'حساب الطبيب': 'Doctor Account',
  'حساب التمريض': 'Nursing Account',
  'حساب الصيدلية': 'Pharmacy Account',
  'حساب المعمل': 'Lab Account',
  'حساب مركز الأشعة': 'Radiology Center Account',
  'حساب المستشفى': 'Hospital Account',
  'لوحة مدير النظام': 'System Admin Panel',
  'المستخدم': 'User',
  'المزيد': 'More',
  // الفوتر
  'روابط سريعة': 'Quick Links',
  'خدماتنا': 'Our Services',
  'تواصل معنا': 'Contact Us',
  'حجز المواعيد الطبية': 'Medical Appointment Booking',
  'الاستشارات الطبية عن بُعد': 'Remote Medical Consultations',
  'إدارة الأدوية والتذكيرات': 'Medication Management & Reminders',
  'بنك الدم الرقمي': 'Digital Blood Bank',
  'خدمات الطوارئ': 'Emergency Services',
  'المتابعة المنزلية': 'Home Follow-up',
  'سياسة الخصوصية': 'Privacy Policy',
  'شروط الاستخدام': 'Terms of Use',
  // الدليل والمنشآت
  'المستشفيات': 'Hospitals',
  'الصيدليات': 'Pharmacies',
  'معامل التحاليل': 'Laboratories',
  'مراكز الأشعة': 'Radiology Centers',
  'بنوك الدم': 'Blood Banks',
  'مستشفى': 'Hospital',
  'صيدلية': 'Pharmacy',
  'معمل تحاليل': 'Laboratory',
  'مركز أشعة': 'Radiology Center',
  'إسعاف': 'Ambulance',
  'مفتوح الآن': 'Open Now',
  'مغلق الآن': 'Closed Now',
  'غير متاح': 'Not Available',
  'غير متاحة': 'Not Available',
  'اتصال': 'Call',
  'الاتجاهات': 'Directions',
  'التفاصيل': 'Details',
  'النوع:': 'Type:',
  'العنوان:': 'Address:',
  'الهاتف:': 'Phone:',
  'الخدمات:': 'Services:',
  'كم': 'km',
  // الأطباء والحجز
  'متاح للحجز': 'Available for Booking',
  'تواصل مع العيادة': 'Contact the Clinic',
  'احجز موعد': 'Book Appointment',
  'سعر الكشف': 'Consultation Fee',
  'جنيه': 'EGP',
  'ابحث حسب التخصص': 'Search by Specialty',
  'عرض الكل': 'View All',
  'عام': 'General',
  'قلب': 'Cardiology',
  'أطفال': 'Pediatrics',
  'عيون': 'Ophthalmology',
  'عظام': 'Orthopedics',
  'جلدية': 'Dermatology',
  'أخرى': 'Other',
  // عناوين الصفحات العامة
  'لماذا تختار صحتي؟': 'Why Choose Sahty?',
  'خدماتنا الطبية': 'Our Medical Services',
  'أفضل الأطباء': 'Top Doctors',
  'خدمة العملاء والشكاوى والاقتراحات': 'Customer Service, Complaints & Suggestions',
  'ابدأ رحلتك الصحية اليوم': 'Start Your Health Journey Today',
  'أطباؤنا المعتمدون': 'Our Verified Doctors',
  'خدمات الطوارئ الطبية': 'Medical Emergency Services',
  'الصحة النفسية': 'Mental Health',
  'احجز مع طبيب نفسي حقيقي': 'Book with a Real Psychiatrist',
  'تحدّث مع الطبيب النفسي الذكي': 'Talk to the AI Psychiatrist',
  'كيف يعمل؟': 'How It Works',
  'ابحث عن طبيب أو تخصص...': 'Search for a doctor or specialty...',
  'التخصص / الخدمة': 'Specialty / Service',
  'كل المحافظات': 'All Governorates',
  'كل المدن': 'All Cities',
  'الأقرب لي': 'Nearest to Me',
  'مفتوح الآن فقط': 'Open Now Only',
  'بحث': 'Search',
  'إعادة تعيين': 'Reset',
  'جاري التحميل...': 'Loading...',
  'تسجيل الدخول إلى صحتي': 'Sign In to Sahty',
  'إنشاء حساب في صحتي': 'Create a Sahty Account',
  'البريد الإلكتروني': 'Email',
  'كلمة المرور': 'Password',
  'نسيت كلمة المرور؟': 'Forgot your password?',
  'تذكرني': 'Remember Me',
  'الدخول بجوجل': 'Sign in with Google',
  'أو تابع عبر': 'Or continue with',
  'ليس لديك حساب؟': "Don't have an account?",
  'لديك حساب بالفعل؟': 'Already have an account?',
  'الاسم الكامل': 'Full Name',
  'رقم الهاتف': 'Phone Number',
  'اتصل بالإسعاف': 'Call Ambulance',
  'قريباً': 'Coming Soon',
  'تثبيت التطبيق': 'Install App',
  'تثبيت': 'Install',
  'مثبّت': 'Installed',
  'احجز الآن': 'Book Now',
  'عرض التفاصيل': 'View Details',
  'سنوات خبرة': 'years of experience',
  'تقييم': 'Rating',
  'لا توجد نتائج مطابقة': 'No matching results',
  'جرّب تغيير كلمة البحث أو الفلاتر': 'Try changing your search or filters',
}

export function LanguageProvider({ children }) {
  const [lang, setLangState] = useState(() => {
    try {
      return localStorage.getItem('sahty-lang') === 'en' ? 'en' : 'ar'
    } catch {
      return 'ar'
    }
  })

  useEffect(() => {
    document.documentElement.lang = lang
    document.documentElement.dir = lang === 'en' ? 'ltr' : 'rtl'
    try {
      localStorage.setItem('sahty-lang', lang)
    } catch {
      // التخزين المحلي قد يكون معطّلًا — اللغة تعمل للجلسة الحالية فقط
    }
  }, [lang])

  const setLang = useCallback((next) => {
    setLangState(next === 'en' ? 'en' : 'ar')
  }, [])

  const t = useCallback(
    (text) => (lang === 'en' ? EN[text] || text : text),
    [lang],
  )

  return (
    <LanguageContext.Provider value={{ lang, setLang, t }}>
      {children}
    </LanguageContext.Provider>
  )
}

export function useLanguage() {
  return useContext(LanguageContext)
}
