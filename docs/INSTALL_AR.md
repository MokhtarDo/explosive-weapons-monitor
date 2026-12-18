# دليل التركيب خطوة بخطوة

الوقت المتوقع: ١٥ دقيقة. محتاج حساب GitHub (موجود) وتليجرام على الموبايل.

---

## الخطوة ١: الريبو

**الطريقة الأولى (لو الريبو اتعمل بالفعل على حسابك):** مفيش حاجة تعملها، الكود جوّه.

**الطريقة التانية (لو لسه):**
1. افتح https://github.com/new
2. الاسم: `explosive-weapons-monitor` — الخصوصية: **Public** (GitHub Pages المجاني بيشتغل على الريبو العام).
3. متعملش علامة على "Add a README" — سيب الريبو فاضي.
4. اضغط **Create repository**.
5. في الصفحة اللي هتفتح: **uploading an existing file** → اسحب كل ملفات المشروع
   (بما فيها مجلد `.github` — لو المتصفح مش بيسمح، استخدم GitHub Desktop أو الأوامر تحت).

**الطريقة التالتة (بالأوامر، لو عندك git):**
```bash
cd explosive-weapons-monitor
git init -b main
git add -A
git commit -m "أول نسخة: مرصد الأسلحة المتفجرة اليومي"
git remote add origin https://github.com/<اسم-حسابك>/explosive-weapons-monitor.git
git push -u origin main
```

---

## الخطوة ٢: تشغيل الـActions

1. من الريبو: تبويب **Settings** → **Actions** → **General**.
2. تحت **Workflow permissions** اختار **Read and write permissions** → **Save**.
   (ده اللي بيسمح للدورة تعمل commit للبيانات والمخرجات لوحدها.)
3. تبويب **Actions** → لو ظهرت رسالة، اضغط **I understand my workflows, go ahead and enable them**.

---

## الخطوة ٣: تشغيل تجربة يدوية

1. تبويب **Actions** → من الشمال اختار **daily-monitor**.
2. زر **Run workflow** → **Run workflow**.
3. استنى ٣–٥ دقايق، وبعدين افتح الدورة اللي ظهرت:
   - **collect** لازم تبقى ✅.
   - تحت **Artifacts** هتلاقي `daily-output-...` فيه `reports/` و`data/` و`docs/`.
   - في نفس الصفحة تحت، لينك **github-pages**.

لو الدورة فشلت: افتح الخطوة اللي وقعت وابعتلي رسالة الخطأ.

---

## الخطوة ٤: تفعيل الصفحة (GitHub Pages)

1. **Settings** → **Pages**.
2. تحت **Build and deployment** → **Source**: اختار **GitHub Actions**.
3. أول دورة ناجحة هتنشر الصفحة على:
   `https://<اسم-حسابك>.github.io/explosive-weapons-monitor/`

---

## الخطوة ٥: بوت تليجرام (التسليم الأساسي)

1. افتح تليجرام → دوّر على **@BotFather** → **Start**.
2. ابعت `/newbot`.
3. الاسم اللي هيظهر: مثال `مرصد الأسلحة المتفجرة`.
4. اسم المستخدم لازم ينتهي بـ`bot`: مثال `mokhtar_ew_monitor_bot`.
5. BotFather هيرد بتوكن شكله: `123456789:AAH...` — **ده التوكن، متشاركهوش مع حد ومتحطهوش في الكود**.
6. افتح البوت الجديد وابعتله `/start` (خطوة لازمة عشان يقدر يبعتلك).
7. هات رقم المحادثة بتاعك:
   - افتح في المتصفح: `https://api.telegram.org/bot<التوكن>/getUpdates`
   - دوّر على `"chat":{"id":123456789` — الرقم ده هو `chat_id`.
   - (بديل: ابعت رسالة لـ **@userinfobot** وهيوريك الـid.)

## الخطوة ٦: حط السر في الريبو (سرّ واحد بس)

**Settings** → **Secrets and variables** → **Actions** → **New repository secret**:

| Name | Value | إجباري؟ |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | التوكن من BotFather | آه |
| `TELEGRAM_CHAT_ID` | رقم المحادثة | **لأ** — التطبيق بيجيبه لوحده |
| `RELIEFWEB_APPNAME` | appname مجاني من https://apidoc.reliefweb.int/#appname | لأ |

**إزاي بيجيبه لوحده؟** أول ما تحط `TELEGRAM_BOT_TOKEN` بس، التطبيق بينده `getUpdates`
وبياخد آخر شات بعت للبوت `/start` ويبعت عليه. الشرط الوحيد: تكون فتحت البوت وبعتله `/start` مرة واحدة.

لو عايز تحدّده انت (مثلًا جروب مش شات شخصي): ضيف `TELEGRAM_CHAT_ID` وهو اللي هيكسب.

بعد كده شغّل الدورة تاني (**Run workflow**) — لازم توصلك رسالة على تليجرام فيها عدد وقائع اليوم
وكل واقعة بسطر مع لينك مصدرها، ولينك ملف Word وExcel.

---

## الخطوة ٧: التشغيل اليومي التلقائي

مفيش حاجة تعملها. الـworkflow فيه:

```yaml
schedule:
  - cron: "45 17 * * *"   # 17:45Z = 7:45 مساءً بتوقيت القاهرة شتاءً (UTC+2)
```

لو عايز تغيّر الوقت: افتح `.github/workflows/daily.yml` وعدّل السطر ده.
مثال للساعة ٩ مساءً بتوقيت القاهرة: `0 19 * * *` (القاهرة شتاءً = UTC+2، صيفًا = UTC+3).

---

## حل المشاكل

| المشكلة | الحل |
|---|---|
| الدورة بتفشل عند `git push` | Settings → Actions → General → Workflow permissions = **Read and write** |
| مفيش رسالة تليجرام | تأكد إنك بعت `/start` للبوت، وإن `TELEGRAM_CHAT_ID` صح (أرقام بس، من غير علامات) |
| الصفحة 404 | Settings → Pages → Source = **GitHub Actions**، وبعدها شغّل الدورة تاني |
| عدد الوقائع صفر | افتح `data/runs/<run_id>.json` وشوف `sources` — كل مصدر فيه حالته. لو كله "فشل" يبقى الشبكة ساعة التشغيل كانت مقفولة |
| عايز مصدر جديد | `config/sources.yml` → زوّد سطر في `rss` بـ`enabled: true` |
| عايز تعديل الكلمات | `config/keywords.yml` |
