# سيستم الوينر برودكت - مصر

1. ارفع المجلد ده على GitHub (repo جديد).
2. Settings → Secrets → Actions → أضف `APIFY_TOKEN` (حساب apify.com، فيه رصيد مجاني شهري).
3. Settings → Pages → Deploy from branch → main / root. الصفحة هتبقى على رابط ثابت.
4. Actions → daily-update → Run workflow (أول تشغيل يدوي). بعدها بيشتغل لوحده كل 24 ساعة (6 الصبح بتوقيت القاهرة).
5. عدّل `config.json` (الكلمات المفتاحية، الحد الأدنى لأيام الإعلان).

تجربة محلية: `python collect.py --demo` ثم افتح index.html.
