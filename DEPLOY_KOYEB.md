# النشر التجريبي على Koyeb

المشروع مجهز بطريقتين: Dockerfile أو Buildpack + Procfile.

## الخيار الموصى به: Dockerfile

### من لوحة Koyeb
1. ارفع هذا المجلد إلى مستودع GitHub.
2. في Koyeb اختر Create Web Service ثم GitHub.
3. اختر المستودع والفرع.
4. اختر Dockerfile كطريقة البناء.
5. المنفذ: 8000 / HTTP.
6. أضف Secret باسم `SECRET_KEY` واربطه بمتغير البيئة `SECRET_KEY`.
7. استخدم `DB_PATH=/data/hr_decision.db`.

### التخزين
SQLite مناسب للتجربة فقط. إذا أردت الاحتفاظ بالبيانات بعد إعادة النشر:
- أنشئ Volume في Koyeb.
- اربطه بالخدمة على المسار `/data`.
- اجعل نسخة الخدمة Instance واحدة أثناء استخدام SQLite.

للاستخدام المؤسسي الفعلي، يوصى بالانتقال إلى PostgreSQL.

## Health Check
المسار:
`/healthz`

## النشر مباشرة من Koyeb CLI
بعد تسجيل الدخول في Koyeb CLI، ومن داخل المجلد:

`koyeb deploy . hr-problems/hr-web --archive-builder docker`

بعد النشر افحص الخدمة:
`koyeb service get hr-problems/hr-web`

وسجل البناء:
`koyeb service logs hr-problems/hr-web --type build`

## الدخول التجريبي
- username: `essa`
- password: `123456`

غيّر كلمة المرور و`SECRET_KEY` قبل أي تجربة تحتوي بيانات حقيقية.
