# زیرنویس و دوبله فارسی خودکار 🎬

**ویدیوی آموزشی انگلیسی رو بده، ویدیوی زیرنویس‌دار فارسی بگیر — رایگان، آفلاین، بدون API key.**

> **English summary:** A free, offline pipeline that turns English educational videos into Persian-subtitled (and optionally Persian-dubbed) videos. It downloads the video with yt-dlp, transcribes English speech locally with [Telegram TinyASR](https://github.com/dkaraush/tinyasr), emits numbered segments so an AI assistant (or a human) translates them **once** with minimal tokens, then burns large, bold, yellow Vazirmatn subtitles into a phone-friendly 480p video. Optional offline Persian dubbing uses [Piper](https://github.com/rhasspy/piper) TTS over the lowered original audio. No paid services, no API keys.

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
                     دوبله فارسی آفلاین (Piper) روی صدای اصلیِ کم‌شده
```

نکته اصلی طراحی: **هوش مصنوعی فقط یک بار ترجمه می‌کنه.** دانلود، متن‌گیری، زمان‌بندی، رندر و دوبله همه با اسکریپته و توکن نمی‌خوره. واسه همین با یه دستیار هوش مصنوعی (مثل Muse) خیلی ارزون درمیاد: ویدیوی ۱۰ دقیقه‌ای می‌شه حدود ۱۳۰ خط ترجمه، نه یه عالمه رفت‌وبرگشت.

## ویژگی‌ها

- 🆓 **کاملاً رایگان و آفلاین** — بدون API key، بدون سرویس پولی؛ صدا از کامپیوترت بیرون نمی‌ره
- 🎙️ **متن‌گیری با TinyASR تلگرام** — مدل سبک `en-fa` (حدود ۳۰ مگ)، سریع و روی CPU معمولی
- 🔤 **زیرنویس خوانا** — فونت وزیرمتن بولد، درشت، زرد با حاشیه مشکی؛ واسه گوشی و چشم ضعیف طراحی شده
- 📱 **خروجی سبک** — 480p، مناسب دانلود و دیدن روی گوشی؛ فایل `.srt` هم کنارش میاد
- 🗣️ **دوبله فارسی اختیاری** — صدای آفلاین Piper، جمله‌به‌جمله هم‌زمان با زیرنویس، صدای اصلی تا ۱۸٪ کم می‌شه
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
# ۱) دانلود + متن انگلیسی شماره‌دار
.venv/bin/python subtitle.py transcribe "https://www.youtube.com/shorts/XXXX"

# ۲) فایل jobs/XXXX/segments.en.txt رو به فارسی ترجمه کن
#    (خودت یا دستیار هوش مصنوعی‌ت) و با همون شماره‌ها، هر شماره یک خط،
#    توی jobs/XXXX/segments.fa.txt بنویس

# ۳) چسبوندن زیرنویس
.venv/bin/python subtitle.py burn --workdir jobs/XXXX
```

خروجی: `jobs/XXXX/XXXX-fa-sub.mp4` + فایل `.srt` کنارش + چند فریم کنترلی توی `jobs/XXXX/qc/`.

دوبله هم خواستی:

```bash
.venv/bin/python -m piper.download_voices --download-dir voices fa_IR-amir-medium
.venv/bin/python subtitle.py dub --workdir jobs/XXXX
```

خروجی دوبله: `jobs/XXXX/XXXX-fa-dub.mp4` — همون زیرنویس چسبیده + صدای فارسی.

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
- صدای دوبله یکم رباتیه و مردونه‌ست؛ دوبله حرفه‌ای نیست، ولی جمله‌ها فهمیده می‌شن
- صدای فارسی Piper از یه دیتاست CC0 فاین‌تیون شده ولی ریشه‌ش صدای انگلیسیه؛ واسه استفاده شخصی آزاده، واسه کار تجاری روش حساب نکن
- ترجمه رو اسکریپت انجام نمی‌ده؛ یا خودت ترجمه می‌کنی یا می‌دی به دستیار هوش مصنوعی‌ت — همین طراحی عمدیه تا توکن و هزینه کم بمونه

## نقشه راه

- [ ] صداهای فارسی بیشتر و طبیعی‌تر واسه دوبله
- [ ] پشتیبانی از زبان‌های مبدأ دیگه (مدل‌های TinyASR برای ۷۵ زبان هست)
- [ ] خروجی زیرنویس جدا واسه پخش‌کننده‌ها، بدون رندر
- [ ] رابط ساده‌تر: یه دستور، لینک بده و تمام

## مجوزها

کد این ریپو: [MIT](LICENSE)

ابزارهای استفاده‌شده، هر کدوم با مجوز خودشون:

- [Telegram TinyASR](https://github.com/dkaraush/tinyasr) — Apache-2.0
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) — Unlicense
- [Piper](https://github.com/rhasspy/piper) — MIT (صدای فارسی: دیتاست CC0)
- [Vazirmatn](https://github.com/rastikerdar/vazirmatn) — SIL OFL 1.1 (فونت بار اول خودکار دانلود می‌شه)
- [Pillow](https://github.com/python-pillow/Pillow) — HPND

---

اگه به کارت اومد یه ⭐ بده؛ اگه ایده‌ای داری یا باگی دیدی، Issue باز کن.
