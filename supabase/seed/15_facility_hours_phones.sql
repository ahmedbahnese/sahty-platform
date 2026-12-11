-- 15_facility_hours_phones.sql
-- استكمال مواعيد عمل وهواتف منشآت الدليل من مصادر عامة موثقة (بحث 2026-12-11).
-- كل قيمة بمصدرها في التعليق. التحديث يملأ الحقول الفارغة فقط ولا يغيّر أي قيمة موجودة.
-- شغّله مرة واحدة في Supabase SQL Editor (مشروع صحتي) ثم تحقق من أعداد المواعيد في الدليل.

-- id 16 المركز الطبي العالمي (medium) — https://healtheg.com/en/Item/70/International-Medical-Center
UPDATE healthcare_directory_records SET phone = COALESCE(NULLIF(phone,''), '02 24775902 / 02 24775903 / 02 24775904 / 02 24775905') WHERE id = 16;
-- id 10 المركز الطبي للمقاولون العرب (high) — https://ac-medicalcenter.com/medicalcenter-EN/slide2.html
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'طوارئ 24 ساعة') WHERE id = 10;
-- id 77 المستشفى الألماني بالإسكندرية (medium) — https://maaleam.com/ar/directory/alexandria-gleem/12026-german-hospital-and-cardiac-center
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '24 ساعة') WHERE id = 77;
-- id 14 مستشفى القوات الجوية التخصصي (high) — https://www.facebook.com/airforcespecializedhospital/posts/pfbid02ZxH3tRwebghSXD4NMGG6e3XKgwbA6WPb8acgzcZBmN1LYKdakGaN7d6jh3DKpTHQl
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'طوارئ 24 ساعة') WHERE id = 14;
-- id 11 مستشفى النيل بدراوي (medium) — https://shefae.com/home-search-hospital-details/Nile-Badrawi-Hospital
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '24 ساعة') WHERE id = 11;
-- id 20 مستشفى أحمد ماهر التعليمي (high) — https://ahmedmaher.gov.eg/%d8%a7%d9%84%d8%a3%d8%b3%d8%a6%d9%84%d8%a9-%d8%a7%d9%84%d9%85%d8%aa%d9%83%d8%b1%d8%b1%d8%a9/
UPDATE healthcare_directory_records SET phone = COALESCE(NULLIF(phone,''), '01211110592') WHERE id = 20;
-- id 5 مستشفى عين شمس التخصصي (high) — https://asush.asu.edu.eg/Home/Contact
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '24 ساعة') WHERE id = 5;
-- id 4 مستشفى كليوباترا (medium) — http://daleel-kolhaga.blogspot.com/2026/11/2026_0818491664.html
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'طوارئ 24 ساعة') WHERE id = 4;
-- id 7 مستشفى معهد ناصر (medium) — https://shbabbek.com/show/185593
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'طوارئ 24 ساعة') WHERE id = 7;
-- id 80 مستشفى شرق المدينة (medium) — https://healtheg.com/ar/Item/2689/%D9%85%D8%B3%D8%AA%D8%B4%D9%81%D9%89-%D8%B4%D8%B1%D9%82-%D8%A7%D9%84%D9%85%D8%AF%D9%8A%D9%86%D8%A9
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'طوارئ 24 ساعة') WHERE id = 80;
-- id 103 مستشفى كفر الدوار العام (medium) — https://www.alwafd.news/5959057
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'طوارئ 24 ساعة') WHERE id = 103;
-- id 73 مستشفى الحضرة الجامعي (medium) — https://bwadc.com.eg/ws/ar/%d8%a7%d9%84%d8%b1%d8%b9%d8%a7%d9%8a%d9%87-%d8%a7%d9%84%d8%b5%d8%ad%d9%8a%d8%a9/
UPDATE healthcare_directory_records SET phone = COALESCE(NULLIF(phone,''), '03-4855984') WHERE id = 73;
-- id 25 صيدلية العزبي – الحجاز (medium) — https://www.almolakhs.com/11330/%D8%B9%D9%86%D8%A7%D9%88%D9%8A%D9%86-%D9%81%D8%B1%D9%88%D8%B9-%D8%B5%D9%8A%D8%AF%D9%84%D9%8A%D8%A9-%D8%A7%D9%84%D8%B9%D8%B2%D8%A8%D9%89-el-ezaby/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '24 ساعة') WHERE id = 25;
-- id 21 صيدلية العزبي – روكسي (medium) — https://www.almolakhs.com/11330/%D8%B9%D9%86%D8%A7%D9%88%D9%8A%D9%86-%D9%81%D8%B1%D9%88%D8%B9-%D8%B5%D9%8A%D8%AF%D9%84%D9%8A%D8%A9-%D8%A7%D9%84%D8%B9%D8%B2%D8%A8%D9%89-el-ezaby/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '24 ساعة') WHERE id = 21;
-- id 22 صيدلية العزبي – القصر العيني (medium) — https://www.almolakhs.com/11330/%D8%B9%D9%86%D8%A7%D9%88%D9%8A%D9%86-%D9%81%D8%B1%D9%88%D8%B9-%D8%B5%D9%8A%D8%AF%D9%84%D9%8A%D8%A9-%D8%A7%D9%84%D8%B9%D8%B2%D8%A8%D9%89-el-ezaby/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '24 ساعة') WHERE id = 22;
-- id 30 صيدلية العزبي – وسط البلد، رمسيس (medium) — https://www.almolakhs.com/11330/%D8%B9%D9%86%D8%A7%D9%88%D9%8A%D9%86-%D9%81%D8%B1%D9%88%D8%B9-%D8%B5%D9%8A%D8%AF%D9%84%D9%8A%D8%A9-%D8%A7%D9%84%D8%B9%D8%B2%D8%A8%D9%89-el-ezaby/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '24 ساعة') WHERE id = 30;
-- id 28 صيدلية العزبي – المعادي (medium) — https://www.almolakhs.com/11330/%D8%B9%D9%86%D8%A7%D9%88%D9%8A%D9%86-%D9%81%D8%B1%D9%88%D8%B9-%D8%B5%D9%8A%D8%AF%D9%84%D9%8A%D8%A9-%D8%A7%D9%84%D8%B9%D8%B2%D8%A8%D9%89-el-ezaby/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '24 ساعة') WHERE id = 28;
-- id 24 صيدلية العزبي – مدينة نصر (مصطفى النحاس) (medium) — https://www.almolakhs.com/11330/%D8%B9%D9%86%D8%A7%D9%88%D9%8A%D9%86-%D9%81%D8%B1%D9%88%D8%B9-%D8%B5%D9%8A%D8%AF%D9%84%D9%8A%D8%A9-%D8%A7%D9%84%D8%B9%D8%B2%D8%A8%D9%89-el-ezaby/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '24 ساعة') WHERE id = 24;
-- id 26 صيدلية العزبي – العباسية (medium) — https://www.almolakhs.com/11330/%D8%B9%D9%86%D8%A7%D9%88%D9%8A%D9%86-%D9%81%D8%B1%D9%88%D8%B9-%D8%B5%D9%8A%D8%AF%D9%84%D9%8A%D8%A9-%D8%A7%D9%84%D8%B9%D8%B2%D8%A8%D9%89-el-ezaby/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 12:30ص') WHERE id = 26;
-- id 23 صيدلية العزبي – كورنيش المعادي (medium) — https://www.almolakhs.com/11330/%D8%B9%D9%86%D8%A7%D9%88%D9%8A%D9%86-%D9%81%D8%B1%D9%88%D8%B9-%D8%B5%D9%8A%D8%AF%D9%84%D9%8A%D8%A9-%D8%A7%D9%84%D8%B9%D8%B2%D8%A8%D9%89-el-ezaby/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 12:30ص') WHERE id = 23;
-- id 83 صيدلية العزبي – سموحة (medium) — https://healthtag.me/ar/providers/%D8%B5%D9%8A%D8%AF%D9%84%D9%8A%D8%A7%D8%AA-%D8%A7%D9%84%D8%B9%D8%B2%D8%A8%D9%8A/%D8%A7%D9%84%D8%A5%D8%B3%D9%83%D9%86%D8%AF%D8%B1%D9%8A%D8%A9
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '24 ساعة') WHERE id = 83;
-- id 35 صيدلية سيف – المعادي (شارع 9) (medium) — https://www.dawaagate.com/pharmacy/seif-pharmacies-7066
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '24 ساعة') WHERE id = 35;
-- id 34 صيدلية سيف – القصر العيني (medium) — https://misrconnect.com/business/576
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '24 ساعة') WHERE id = 34;
-- id 51 معامل البرج – الزمالك (high) — https://shefae.com/lab-details/Al-Borg-Laboratories-Saint-Fatima-Branch
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 11م') WHERE id = 51;
-- id 53 معامل البرج – السيدة زينب (high) — https://shefae.com/lab-details/Al-Borg-Laboratories-Saint-Fatima-Branch
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 11م') WHERE id = 53;
-- id 94 معامل البرج – سموحة (high) — https://shefae.com/lab-details/Al-Borg-Laboratories-Saint-Fatima-Branch
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 11م') WHERE id = 94;
-- id 93 معامل البرج – محطة الرمل (high) — https://shefae.com/lab-details/Al-Borg-Laboratories-Saint-Fatima-Branch
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 11م') WHERE id = 93;
-- id 52 معامل البرج – مصر الجديدة (high) — https://shefae.com/lab-details/Al-Borg-Laboratories-Saint-Fatima-Branch
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 11م') WHERE id = 52;
-- id 114 معامل البرج — فرع دمنهور (high) — https://shefae.com/lab-details/Al-Borg-Laboratories-Saint-Fatima-Branch
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 11م') WHERE id = 114;
-- id 116 معامل البرج — فرع كفر الدوار (high) — https://shefae.com/lab-details/Al-Borg-Laboratories-Saint-Fatima-Branch
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 11م') WHERE id = 116;
-- id 46 معامل ألفا – الميرغني (medium) — https://live-prices.net/%d8%b3%d8%b9%d8%b1-%d8%aa%d8%ad%d9%84%d9%8a%d9%84-serum-ferritin/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'السبت - الخميس 8ص - 11م، الجمعة 9ص - 5م') WHERE id = 46;
-- id 92 معامل ألفا – رشدي (medium) — https://live-prices.net/%d8%b3%d8%b9%d8%b1-%d8%aa%d8%ad%d9%84%d9%8a%d9%84-serum-ferritin/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'السبت - الخميس 8ص - 11م، الجمعة 9ص - 5م') WHERE id = 92;
-- id 91 معامل ألفا – محطة الرمل (medium) — https://live-prices.net/%d8%b3%d8%b9%d8%b1-%d8%aa%d8%ad%d9%84%d9%8a%d9%84-serum-ferritin/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'السبت - الخميس 8ص - 11م، الجمعة 9ص - 5م') WHERE id = 91;
-- id 48 معامل ألفا – مدينة نصر (medium) — https://live-prices.net/%d8%b3%d8%b9%d8%b1-%d8%aa%d8%ad%d9%84%d9%8a%d9%84-serum-ferritin/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'السبت - الخميس 8ص - 11م، الجمعة 9ص - 5م') WHERE id = 48;
-- id 49 معامل ألفا – وسط البلد (medium) — https://live-prices.net/%d8%b3%d8%b9%d8%b1-%d8%aa%d8%ad%d9%84%d9%8a%d9%84-serum-ferritin/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'السبت - الخميس 8ص - 11م، الجمعة 9ص - 5م') WHERE id = 49;
-- id 50 معمل ألفا – السيدة زينب (medium) — https://live-prices.net/%d8%b3%d8%b9%d8%b1-%d8%aa%d8%ad%d9%84%d9%8a%d9%84-serum-ferritin/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'السبت - الخميس 8ص - 11م، الجمعة 9ص - 5م') WHERE id = 50;
-- id 47 معامل ألفا – سانت فاتيما (medium) — https://shefae.com/en/lab-details/Alfa-Lab-Saint-Fatima
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8:30ص - 11م، الجمعة 9ص - 5م') WHERE id = 47;
-- id 41 معامل المختبر – العباسية (medium) — https://m7et.com/laboratory-hotline/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 11م') WHERE id = 41;
-- id 44 معامل المختبر – المعادي (medium) — https://m7et.com/laboratory-hotline/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 11م') WHERE id = 44;
-- id 90 معامل المختبر – رشدي (medium) — https://m7et.com/laboratory-hotline/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 11م') WHERE id = 90;
-- id 43 معامل المختبر – مدينة نصر (medium) — https://m7et.com/laboratory-hotline/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 11م') WHERE id = 43;
-- id 42 معامل المختبر – مصر الجديدة (الحجاز) (medium) — https://m7et.com/laboratory-hotline/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 11م') WHERE id = 42;
-- id 45 معامل المختبر – مصر الجديدة، روكسي (medium) — https://m7et.com/laboratory-hotline/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 11م') WHERE id = 45;
-- id 113 معامل المختبر — فرع دمنهور (medium) — https://m7et.com/laboratory-hotline/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 11م') WHERE id = 113;
-- id 115 معامل المختبر — فرع كفر الدوار (medium) — https://m7et.com/laboratory-hotline/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 11م') WHERE id = 115;
-- id 89 معامل المختبر – محطة الرمل (medium) — https://shefae.com/en/lab-details/Al-Mokhtabar-Lab-El-Raml
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 9ص - 11م') WHERE id = 89;
-- id 54 معمل القاهرة – وسط البلد (high) — https://yellowpages.com.eg/en/profile/cairo-lab/175097
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'السبت - الخميس 9ص - 11م، الجمعة مغلق'), phone = COALESCE(NULLIF(phone,''), '19962') WHERE id = 54;
-- id 150 ألفا سكان – إدكو (medium) — https://branches.techx5.com/alpha-scan-branches/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'السبت - الخميس 8ص - 11م، الجمعة 9ص - 9م') WHERE id = 150;
-- id 125 ألفا سكان – سموحة (medium) — https://branches.techx5.com/alpha-scan-branches/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'السبت - الخميس 8ص - 11م، الجمعة 9ص - 9م') WHERE id = 125;
-- id 151 ألفا سكان – كوم حمادة (medium) — https://branches.techx5.com/alpha-scan-branches/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'السبت - الخميس 8ص - 11م، الجمعة 9ص - 9م') WHERE id = 151;
-- id 162 النيل سكان – التجمع الخامس (medium) — https://www.almolakhs.com/11042/%D8%B9%D9%86%D8%A7%D9%88%D9%8A%D9%86-%D9%85%D8%B1%D9%83%D8%B2-%D8%A7%D9%84%D9%86%D9%8A%D9%84-%D9%84%D9%84%D8%A3%D8%B4%D8%B9%D8%A9-%D9%88%D8%A7%D9%84%D8%AA%D8%AD%D8%A7%D9%84%D9%8A%D9%84-%D8%A7%D9%84%D8%B7%D8%A8%D9%8A%D8%A9/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '9ص - 11م عدا الجمعة') WHERE id = 162;
-- id 160 النيل سكان – مصر الجديدة (أرض الجولف) (medium) — https://www.almolakhs.com/11042/%D8%B9%D9%86%D8%A7%D9%88%D9%8A%D9%86-%D9%85%D8%B1%D9%83%D8%B2-%D8%A7%D9%84%D9%86%D9%8A%D9%84-%D9%84%D9%84%D8%A3%D8%B4%D8%B9%D8%A9-%D9%88%D8%A7%D9%84%D8%AA%D8%AD%D8%A7%D9%84%D9%8A%D9%84-%D8%A7%D9%84%D8%B7%D8%A8%D9%8A%D8%A9/
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '9ص - 11م عدا الجمعة') WHERE id = 160;
-- id 168 تكنو سكان – المعادي (medium) — https://healthtag.me/ar/providers/%D8%AA%D9%83%D9%86%D9%88-%D8%B3%D9%83%D8%A7%D9%86/%D8%A7%D9%84%D9%82%D8%A7%D9%87%D8%B1%D8%A9
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 11م') WHERE id = 168;
-- id 159 كايرو سكان – المعادي (high) — https://www.cairoscan.com.eg/En/main/branches.aspx
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'السبت - الخميس 8:30ص - 11م، الجمعة 10ص - 8م') WHERE id = 159;
-- id 156 كايرو سكان – مصر الجديدة (high) — https://www.cairoscan.com.eg/En/main/branches.aspx
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'السبت - الخميس 8:30ص - 11م، الجمعة 10ص - 8م') WHERE id = 156;
-- id 158 كايرو سكان – وسط البلد (high) — https://www.cairoscan.com.eg/En/main/branches.aspx
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'السبت - الخميس 8:30ص - 11م') WHERE id = 158;
-- id 134 مراكز دمنهور للأشعة (DDC) – الفرع الرئيسي (medium) — https://misrconnect.com/business/1065
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '24 ساعة') WHERE id = 134;
-- id 135 مراكز دمنهور للأشعة (DDC) – فرع أرض الميري (medium) — https://misrconnect.com/business/1065
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '24 ساعة') WHERE id = 135;
-- id 136 مراكز دمنهور للأشعة (DDC) – فرع برج عرابي باشا (medium) — https://misrconnect.com/business/1065
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '24 ساعة') WHERE id = 136;
-- id 127 مركز أليكس سكان للأشعة – مصطفى كامل (medium) — https://www.facebook.com/Alexscan.eg/posts/pfbid0kaLeifY6Q5Dc4vZj8rjvduP9k42kxcQSNaTAyHRobB8CzKiqUEbnWgqb5w2chCCvl
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '8ص - 11م عدا الجمعة') WHERE id = 127;
-- id 128 مركز أليكس سكان للأشعة – ميامي (medium) — https://www.facebook.com/Alexscan.eg/posts/pfbid0kaLeifY6Q5Dc4vZj8rjvduP9k42kxcQSNaTAyHRobB8CzKiqUEbnWgqb5w2chCCvl
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), '8ص - 11م عدا الجمعة') WHERE id = 128;
-- id 138 مركز المستقبل للأشعة – الفرع الرئيسي (high) — https://www.facebook.com/ElMostakbalscan/posts/pfbid0MCcUz4zM6LaAb9NQc6aAVLg6hUWvwYbbJ9SF71So86oyjPHCKf3AryTT8YJ7fTLWl
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 10م') WHERE id = 138;
-- id 139 مركز المستقبل للأشعة – فرع ميدان الساعة (high) — https://www.facebook.com/ElMostakbalscan/posts/pfbid0MCcUz4zM6LaAb9NQc6aAVLg6hUWvwYbbJ9SF71So86oyjPHCKf3AryTT8YJ7fTLWl
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 8ص - 10م') WHERE id = 139;
-- id 117 المركز الإقليمي لنقل الدم بدمنهور (high) — https://www.almasryalyoum.com/news/details/4259353
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'صرف الدم 24 ساعة، التبرع يوميًا 8ص - 8م') WHERE id = 117;
-- id 95 المركز الإقليمي لنقل الدم – الإسكندرية (high) — https://www.almasryalyoum.com/news/details/4259353
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'صرف الدم 24 ساعة، التبرع يوميًا 8ص - 8م') WHERE id = 95;
-- id 55 المركز الإقليمي لنقل الدم – العباسية (high) — https://www.almasryalyoum.com/news/details/4259353
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'صرف الدم 24 ساعة، التبرع يوميًا 8ص - 8م') WHERE id = 55;
-- id 56 المركز الإقليمي لنقل الدم – دار السلام (high) — https://www.almasryalyoum.com/news/details/4259353
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'صرف الدم 24 ساعة، التبرع يوميًا 8ص - 8م') WHERE id = 56;
-- id 96 بنك الدم المركزي للهلال الأحمر – الإسكندرية (medium) — https://www.findglocal.com/EG/Unknown/106147006084733/%D8%A7%D9%84%D9%87%D9%84%D8%A7%D9%84-%D8%A7%D9%84%D8%A7%D8%AD%D9%85%D8%B1-%D8%A7%D8%B3%D9%83%D9%86%D8%AF%D8%B1%D9%8A%D9%87
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'يوميًا 9ص - 9م') WHERE id = 96;
-- id 58 بنك الدم – مستشفى 57357 (medium) — https://www.egyptcancernetwork.ca/en/departments/blood-bank/overview
UPDATE healthcare_directory_records SET working_hours = COALESCE(NULLIF(working_hours,''), 'التبرع بالدم يوميًا 8ص - 8م') WHERE id = 58;
