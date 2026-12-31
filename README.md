# زیرنویس و دوبله فارسی خودکار 🎬

**ویدیوی آموزشی به هر زبان رو بده، ویدیوی زیرنویس‌دار و دوبله فارسی بگیر — رایگان، متن‌گیری آفلاین، دوبله طبیعی با Gemini TTS.**

> **English summary:** A free, offline pipeline that turns educational videos in any language into Persian-subtitled (and optionally Persian-dubbed) videos. It downloads the video with yt-dlp, auto-detects the spoken language and transcribes locally with [Telegram TinyASR](https://github.com/dkaraush/tinyasr), emits numbered complete sentences so an AI assistant (or a human) translates them **once** with sentence context and minimal tokens, splits the translation back onto the original cue timings, then burns large, bold, yellow Vazirmatn subtitles into a phone-friendly 480p video (or writes a separate/bilingual .srt). Persian dubbing comes in two flavours: a natural online voice via Gemini TTS (Iranian Persian, voice Kore, free tier, rotating API keys when one hits its daily cap, each chunk time-stretched with ffmpeg atempo to match the video, original audio lowered to 12%), or a fully offline [Piper](https://github.com/rhasspy/piper) voice. No paid services.

---

## مشکل چیه؟

کلی ویدیوی آموزشی خوب هست — شبکه، برنامه‌نویسی، امنیت، هر چی — ولی انگلیسیه و زیرنویس فارسی نداره. زیرنویس خودکار یوتیوب هم یا نیست، یا ترجمه ماشینی‌ش به درد نمی‌خوره، یا انقدر ریزه که رو گوشی خونده نمی‌شه.

## راه‌حل

یه اسکریپت کوچیک که کل کار رو خودکار می‌کنه:

```
لینک یوتیوب ──▶ دانلود (yt-dlp) ──▶ متن انگلیسی (TinyASR تلگرام، آفلاین)
                                          │
                                          ▼
                              خط‌های شماره‌دار (segments.en.txt)
                                          │
                          ترجمه فارسی، فقط یک بار ◀── هوش مصنوعی یا خودت
                                          │
                                          ▼
                     زیرنویس وزیرمتن درشت و زرد، چسبیده روی ویدیو (480p سبک)
                                          │
                                          ▼  (اختیاری)
                     دوبله فارسی طبیعی (Gemini TTS) یا آفلاین (Piper)، صدای اصلی کم‌شده
```

نکته اصلی طراحی: **هوش مصنوعی فقط یک بار ترجمه می‌کنه.** دانلود، متن‌گیری، زمان‌بندی، رندر و دوبله همه با اسکریپته و توکن نمی‌خوره. واسه همین با یه دستیار هوش مصنوعی (مثل Muse) خیلی ارزون درمیاد: ویدیوی ۱۰ دقیقه‌ای می‌شه حدود ۱۳۰ خط ترجمه، نه یه عالمه رفت‌وبرگشت.

## ویژگی‌ها

- 🆓 **رایگان** — متن‌گیری و زیرنویس کاملاً آفلاین و بدون API key؛ دوبله طبیعی با کلید رایگان Gemini، بدون سرویس پولی
- 🎙️ **متن‌گیری با TinyASR تلگرام** — پک سبک هر زبان (حدود ۳۰ تا ۳۸ مگ)، سریع و روی CPU معمولی
- 🌍 **تشخیص خودکار زبان** — زبان گفتار از نمونه اول ویدیو تشخیص داده می‌شه و پک درست TinyASR استفاده می‌شه؛ `--lang de` واسه اجبار دستی هم هست
- 🧠 **ترجمه جمله‌ای** — جمله کامل ترجمه می‌شه تا بافت حفظ بشه، بعد خودکار روی زمان‌بندی cueهای کوتاه برش می‌خوره؛ دوبله هم جمله کامل رو می‌خونه
- 📄 **زیرنویس جدا و دوزبانه** — `--srt-only` فایل `orig.fa.srt` کنار ویدیو می‌ذاره بدون رندر؛ `--bilingual` فارسی + متن اصلی رو با هم می‌ده
- 🔤 **زیرنویس خوانا** — فونت وزیرمتن بولد، درشت، زرد با حاشیه مشکی؛ واسه گوشی و چشم ضعیف طراحی شده
- 📱 **خروجی سبک** — 480p، مناسب دانلود و دیدن روی گوشی؛ فایل `.srt` هم کنارش میاد
- 🗣️ **دوبله فارسی طبیعی با Gemini TTS** — فارسی ایران، صدای Kore، مکث و لهجه طبیعی؛ متن تکه‌تکه ساخته می‌شه، هر تکه با `atempo` با زمان ویدیو جور می‌شه و صدای اصلی تا ۱۲٪ کم می‌شه
- 🔑 **چرخش کلید** — چند کلید رایگان Gemini بده؛ یکی به سقف روزانه خورد، خودکار با بعدی ادامه می‌ده تا دوبله وسطش نمونه
- 🔇 **دوبله آفلاین هم هست** — صدای Piper، جمله‌به‌جمله هم‌زمان با زیرنویس، صدای اصلی تا ۱۸٪ کم می‌شه؛ وقتی اینترنت یا کلید نداری
- 🤖 **ساخته‌شده واسه دستیار هوش مصنوعی** — خط‌های شماره‌دار، ترجمه یک‌باره، حداقل توکن
- ⏱️ **سریع** — کلیپ ۶۰ ثانیه‌ای: متن‌گیری ۱۲ ثانیه، چسبوندن زیرنویس ۱۱ ثانیه، خروجی ۲ مگ

## شروع سریع

پیش‌نیاز: Python 3.10+ و `ffmpeg`

```bash
git clone https://github.com/sinahosa/persian-subtitle-pipeline.git
cd persian-subtitle-pipeline
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

بعد هر ویدیو فقط سه قدمه:

```bash
# ۱) دانلود + تشخیص زبان + جمله‌های کامل شماره‌دار
.venv/bin/python subtitle.py transcribe "https://www.youtube.com/shorts/XXXX"
#    زبان معلومه؟ .venv/bin/python subtitle.py transcribe <لینک> --lang de

# ۲) فایل jobs/XXXX/sentences.src.txt رو جمله‌ای به فارسی ترجمه کن
#    (خودت یا دستیار هوش مصنوعی‌ت) و با همون شماره‌ها، هر شماره یک جمله کامل،
#    توی jobs/XXXX/sentences.fa.txt بنویس

# ۳) چسبوندن زیرنویس
.venv/bin/python subtitle.py burn --workdir jobs/XXXX
```

خروجی: `jobs/XXXX/XXXX-fa-sub.mp4` + فایل `.fa.srt` کنارش + چند فریم کنترلی توی `jobs/XXXX/qc/`.
زیرنویس جدا بدون رندر: `burn --workdir jobs/XXXX --srt-only` ← `orig.fa.srt` کنار ویدیو.
دوزبانه (فارسی + متن اصلی): `--bilingual` رو به `burn` اضافه کن.

دوبله طبیعی با Gemini TTS (پیشنهاد اصلی):

```bash
# کلید رایگان از https://aistudio.google.com/apikey بگیر
# چند کلید از چند حساب داری؟ با کاما جدا کن تا موقع سقف روزانه بچرخه
export GEMINI_API_KEYS="key1,key2,key3"
python3 gemini_dub.py --workdir jobs/XXXX
```

خروجی: `jobs/XXXX/XXXX-fa-dub-gemini.mp4` — زیرنویس چسبیده + صدای طبیعی فارسی (Kore) روی صدای اصلیِ ۱۲٪.
هر جمله جدا ساخته می‌شه و با `adelay` دقیق روی زمان شروع زیرنویسش می‌شینه و با `atempo` توی پنجره خودش جا می‌شه تا دوبله از زیرنویس عقب نیفته. هیچ دستور سبک انگلیسی داخل متن صدا نیست؛ Gemini گاهی همون رو می‌خوند و صدا رو عقب می‌انداخت.
کلیدها فقط از متغیر محیطی خونده می‌شن؛ هیچ‌وقت کلید رو توی کد یا گیت نذار.

دوبله آفلاین با Piper هم هست:

```bash
.venv/bin/python -m piper.download_voices --download-dir voices fa_IR-amir-medium
.venv/bin/python subtitle.py dub --workdir jobs/XXXX
```

خروجی دوبله آفلاین: `jobs/XXXX/XXXX-fa-dub.mp4` — همون زیرنویس چسبیده + صدای فارسی.

فایل محلی هم قبول می‌کنه: `transcribe video.mp4` — و اگه از قبل `.srt` داری: `burn --workdir jobs/XXXX --srt existing.srt`

## مثال واقعی

یه کلیپ ۶۰ ثانیه‌ای انگلیسی درباره VLAN:

| مرحله | زمان | خروجی |
|---|---|---|
| دانلود + متن‌گیری TinyASR | ۱۲ ثانیه | ۱۷ خط شماره‌دار |
| ترجمه | یک بار، ۱۷ خط | — |
| چسبوندن زیرنویس | ۱۱ ثانیه | ۴۸۰×۸۵۴، ۶۳ ثانیه، ۲ مگ |
| دوبله فارسی | حدود ۱۸ ثانیه | ۱۸ جمله، ۲ مگ |

نمونه زیرنویس:

```
۰۰:۰۰  یه سوییچ، سه تا شبکه جدا. چطور؟
۰۰:۱۴  VLAN یعنی شبکه محلی مجازی. یه سوییچ رو چند شبکه منطقی می‌کنه.
۰۰:۴۰  تگ 802.1Q که می‌گه این فریم مال کدوم VLAN ـه.
```

## ویدیوهای طولانی

- صدا خودکار تکه‌های ۱۰ دقیقه‌ای می‌شه و به TinyASR داده می‌شه؛ زمان‌ها درست کنار هم چیده می‌شن
- هر خط زیرنویس حداکثر حدود ۶ ثانیه‌ست؛ ویدیوی ۱۰ دقیقه‌ای ≈ ۱۲۰ تا ۱۵۰ خط ترجمه
- واسه ویدیوی بالای نیم ساعت، چند دقیقه رندر حساب کن
- دوبله: هر خط جدا ساخته می‌شه و با سرعت ۰٫۸۵ تا ۱٫۲۵ برابر توی پنجره زمانی خودش جا می‌شه؛ اصطلاح‌های لاتین و عددها خودکار فارسی خونده می‌شن (VLAN ← وی‌لن، 10 ← ده)

## محدودیت‌ها (روراست)

- دقت TinyASR از مدل‌های بزرگ (مثل Whisper) کمتره؛ اسم‌ها و اصطلاح‌ها رو موقع ترجمه خودت اصلاح کن (مثلاً «virtual land» یعنی VLAN)
- صدای Gemini طبیعیه ولی آنلاین و وابسته به سقف روزانه رایگانه؛ ویدیوی خیلی طولانی ممکنه چند کلید بخواد
- صدای دوبله آفلاین Piper یکم رباتیه و مردونه‌ست؛ دوبله حرفه‌ای نیست، ولی جمله‌ها فهمیده می‌شن
- صدای فارسی Piper از یه دیتاست CC0 فاین‌تیون شده ولی ریشه‌ش صدای انگلیسیه؛ واسه استفاده شخصی آزاده، واسه کار تجاری روش حساب نکن
- ترجمه رو اسکریپت انجام نمی‌ده؛ یا خودت ترجمه می‌کنی یا می‌دی به دستیار هوش مصنوعی‌ت — همین طراحی عمدیه تا توکن و هزینه کم بمونه

## نقشه راه

- [x] صدای فارسی طبیعی واسه دوبله (Gemini TTS، صدای Kore)
- [ ] صداهای فارسی بیشتر واسه دوبله آفلاین
- [x] پشتیبانی از زبان‌های مبدأ دیگه + تشخیص خودکار زبان (پک‌های TinyASR برای ۷۵ زبان)
- [x] ترجمه جمله‌ای با حفظ بافت، برش خودکار به cue
- [x] خروجی زیرنویس جدا و دوزبانه واسه پخش‌کننده‌ها، بدون رندر
- [ ] رابط ساده‌تر: یه دستور، لینک بده و تمام

## مجوزها

کد این ریپو: [MIT](LICENSE)

ابزارهای استفاده‌شده، هر کدوم با مجوز خودشون:

- [Telegram TinyASR](https://github.com/dkaraush/tinyasr) — Apache-2.0
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) — Unlicense
- [Piper](https://github.com/rhasspy/piper) — MIT (صدای فارسی: دیتاست CC0)
- [Gemini TTS](https://aistudio.google.com/apikey) — سرویس گوگل، با کلید رایگان خودت و طبق شرایط خودش
- [Vazirmatn](https://github.com/rastikerdar/vazirmatn) — SIL OFL 1.1 (فونت بار اول خودکار دانلود می‌شه)
- [Pillow](https://github.com/python-pillow/Pillow) — HPND

---

اگه به کارت اومد یه ⭐ بده؛ اگه ایده‌ای داری یا باگی دیدی، Issue باز کن.
