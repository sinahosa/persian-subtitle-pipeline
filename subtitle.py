#!/usr/bin/env python3
"""Token-saving Persian subtitle pipeline.

Step A (no LLM):  subtitle.py transcribe <youtube-url|file> [--lang auto|en|de|...]
                  Language is auto-detected (sample + pack scoring, the
                  tinylid equivalent for the Python binding, which does not
                  expose tinylid); --lang forces a language/pack.
                  -> DIR/segments.en.txt  (numbered source lines)
                     DIR/segments.json    (timings)
                     DIR/sentences.src.txt (numbered COMPLETE sentences)
                     DIR/sentences.json   (sentence timings + segment map)
Step B (LLM once): translate sentences.src.txt -> sentences.fa.txt, same
                  numbers, one complete sentence per number, so context is
                  preserved. Burn/dub split each translated sentence back
                  into short cues on the original segment timings.
                  (Legacy line-by-line segments.fa.txt still works.)
Step C (no LLM):  subtitle.py burn --workdir DIR [--out FILE.mp4]
                  -> burned-in Vazirmatn yellow subtitles, 480p, .srt beside
                     output, QC frames in DIR/qc/.
                  Or burn an existing .srt directly:
                  subtitle.py burn --workdir DIR --srt existing.srt
Step D (no LLM):  subtitle.py dub --workdir DIR [--out FILE.mp4]
                  -> same burned-in subtitles + Persian dubbed voice (Piper
                     fa_IR-amir-medium, offline) over the original audio
                     lowered to ~18%. Reads segments.json + segments.fa.txt,
                     or an approved .srt with --srt. Voice model cached in
                     voices/ after first download:
                     python -m piper.download_voices --download-dir voices \
                         fa_IR-amir-medium

Transcription: Telegram TinyASR (pip package `tinyasr`; the language pack for
the detected/forced language is cached in ~/.cache/tinyasr after first
download, ~30-38 MiB per pack). Everything local/free, no API keys.
"""
import argparse, json, re, subprocess, sys, textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent
FONT = HERE / "fonts" / "Vazirmatn-Bold.ttf"
FONT_URL = ("https://github.com/rastikerdar/vazirmatn/raw/master/"
            "fonts/ttf/Vazirmatn-Bold.ttf")

def ensure_font():
    """Download Vazirmatn Bold (OFL) once if it is not bundled."""
    if FONT.exists():
        return
    import urllib.request
    FONT.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading Vazirmatn font -> {FONT}")
    urllib.request.urlretrieve(FONT_URL, FONT)
CHUNK_SEC = 600          # split audio longer than this for TinyASR
MAX_CUE_SEC = 6.0
MAX_EN_CHARS = 95
MAX_FA_LINE = 42

def run(cmd, **kw):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)

def probe(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "stream=width,height",
         "-show_entries", "format=duration", "-of", "json", str(path)])
    d = json.loads(out)
    v = next(s for s in d["streams"] if "width" in s)
    return v["width"], v["height"], float(d["format"]["duration"])

# ---------------- step A: download + transcribe ----------------

def download(url, workdir):
    import yt_dlp
    opts = {"format": "bv*[height<=854]+ba/b[height<=854]/b",
            "outtmpl": str(workdir / "orig.%(ext)s"),
            "merge_output_format": "mp4", "quiet": True, "no_warnings": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
    video = workdir / "orig.mp4"
    if not video.exists():
        video = next(workdir.glob("orig.*"))
    (workdir / "meta.json").write_text(json.dumps(
        {"url": url, "title": info.get("title"), "id": info.get("id")},
        ensure_ascii=False, indent=1), encoding="utf-8")
    return video


# ---------------- language packs + auto-detection ----------------
# TinyASR ships 38 packs covering 75 languages. The Python binding does not
# expose tinylid (the 78-language spoken LID model), so auto-detection here
# transcribes a short sample with candidate packs and scores each transcript
# by stopword hits + script match. A clear winner stops early, so the common
# English case never downloads the other packs. --lang skips detection.
LANG_PACKS = {
    "en": "en-fa", "fa": "en-fa", "es": "en-es-it-pt", "it": "en-es-it-pt",
    "pt": "en-es-it-pt", "fr": "fr-de", "de": "fr-de", "ru": "en-ru-uk",
    "uk": "en-ru-uk", "tr": "tr-az", "az": "tr-az", "ar": "ar",
    "hi": "hi-mr-ur", "mr": "hi-mr-ur", "ur": "hi-mr-ur", "zh": "zh",
    "ja": "ja", "ko": "ko", "id": "id-ms", "ms": "id-ms", "vi": "vi",
    "th": "th-lo", "lo": "th-lo", "nl": "nl-sv-no-da-is-af",
    "sv": "nl-sv-no-da-is-af", "no": "nl-sv-no-da-is-af",
    "da": "nl-sv-no-da-is-af", "pl": "pl-cs-sk", "cs": "pl-cs-sk",
    "sk": "pl-cs-sk", "el": "el", "he": "he", "ku": "ku", "tg": "tg",
    "uz": "uz", "kk": "kk-ky", "ky": "kk-ky", "mn": "mn", "ka": "ka-hy",
    "hy": "ka-hy", "bg": "bg-sr-hr-bs-sl-mk", "sr": "bg-sr-hr-bs-sl-mk",
    "hr": "bg-sr-hr-bs-sl-mk", "hu": "hu-fi-et", "fi": "hu-fi-et",
    "et": "hu-fi-et", "ro": "ro-sq", "sq": "ro-sq", "lt": "lt-lv",
    "lv": "lt-lv", "bn": "bn", "am": "am", "be": "be", "my": "my",
    "yue": "yue", "tk": "tk", "tt": "tt-ba", "ba": "tt-ba",
}
# Candidate packs for auto-detection, most likely first for this pipeline.
DETECT_PACKS = ["en-fa", "en-es-it-pt", "fr-de", "en-ru-uk", "tr-az", "ar",
                "hi-mr-ur", "zh", "ja", "ko"]
STOPWORDS = {
    "en": "the of and to in is you that it he was for on are as with his they i at be this have from or one had by word but not what all were we when your can said there use an each which she do how their if will up other about out many then them these so some her would make like him into time has look two more write go see number no way could people my than first water been call who oil its now find long down day did get come made may part".split(),
    "fa": "و در به از که این را با است برای آن یک خود تا کند شود می‌شود ها های بر نیز هم یا اگر اما چون چه هر دو سه".split(),
    "es": "el la de que y en un es se no te lo le da su por son con para al del los las una como más pero sus ya o este sí porque esta".split(),
    "it": "il di che e la per un in con del sono le i dei a da da gli da più anche ma se ne lo la".split(),
    "pt": "o a de que e do da em um para é com não uma os no se na por mais as dos como mas foi ao ele das tem à seu sua ou ser quando muito há nos já está eu também só pelo pela até isso ela entre era depois sem mesmo aos ter seus quem nas me esse eles estão você tinha foram essa num nem suas meu às minha têm numa pelos elas havia seja qual será nós tenho lhe deles essas esses pelas este fosse dele".split(),
    "fr": "le la de et à un il est je tu nous vous ils ce dans que qui sur plus pas pour au avec ne se son aux par mais ou comme tout".split(),
    "de": "der die und in den von zu mit sich des auf für ist im dem nicht ein eine als auch es an werden aus er hat dass sie nach wird bei einer um am sind noch wie einem über einen so zum haben nur oder aber vor einer bis mehr durch man sein war".split(),
    "ru": "в и не что он на я быть с он а как а то все она так его но да ты к у же вы за бы по только её мне было вот от меня ещё нет о из ему теперь когда даже ну вдруг ли если уже или ни быть был него до вас нибудь опять уж вам".split(),
    "uk": "в і не що він на я бути з а як то все вона так його але так ти до у ж ви за б по тільки її мені було ось від мене ще ні про з йому тепер коли навіть ну раптом чи якщо вже або ні бути був нього до вас знову вже вам".split(),
    "tr": "bir ve bu da de ne çok için gibi daha en hiç kadar sonra önce ben sen o biz siz onlar ama fakat veya hem ya ki mi mu mü".split(),
    "ar": "في من إلى على أن إن ما لا هذا هذه ذلك التي الذي كان يكون مع عن بعد قبل عند لدى بين غير كل أي أيضا قد لقد لم لن هو هي نحن هم".split(),
    "hi": "है हैं का की के में और से को यह वह एक पर भी नहीं तो ही था थे हो कर लिए गया जाता रहा सकता चाहिए".split(),
    "ur": "ہے ہیں کا کی کے میں اور سے کو یہ وہ ایک پر بھی نہیں تو ہی تھا تھے ہو کر لیے گیا جاتا رہا سکتا چاہیے".split(),
}
SCRIPT_RANGES = {  # (lo, hi) unicode block that must dominate the transcript
    "fa": (0x0600, 0x06FF), "ar": (0x0600, 0x06FF), "ur": (0x0600, 0x06FF),
    "ru": (0x0400, 0x04FF), "uk": (0x0400, 0x04FF), "bg": (0x0400, 0x04FF),
    "sr": (0x0400, 0x04FF), "el": (0x0370, 0x03FF), "he": (0x0590, 0x05FF),
    "hi": (0x0900, 0x097F), "zh": (0x4E00, 0x9FFF), "yue": (0x4E00, 0x9FFF),
    "ja": (0x3040, 0x30FF), "ko": (0xAC00, 0xD7AF), "th": (0x0E00, 0x0E7F),
    "ka": (0x10A0, 0x10FF), "hy": (0x0530, 0x058F), "bn": (0x0980, 0x09FF),
    "am": (0x1200, 0x137F), "my": (0x1000, 0x109F),
}

def _score_transcript(text, lang):
    """0..1 plausibility that `text` really is language `lang`."""
    words = re.findall(r"[^\W\d_]+", text.lower(), flags=re.UNICODE)
    if len(words) < 5:
        return 0.0
    stops = STOPWORDS.get(lang)
    stop_ratio = (sum(w in stops for w in words) / len(words)) if stops else 0.0
    lo_hi = SCRIPT_RANGES.get(lang)
    if lo_hi:
        letters = [c for c in text if c.isalpha()]
        script_ratio = (sum(lo_hi[0] <= ord(c) <= lo_hi[1] for c in letters)
                        / max(1, len(letters)))
        # CJK/kana/hangul have no spaces/stopwords: script alone decides.
        if lang in ("zh", "yue", "ja", "ko", "th"):
            return script_ratio
        return 0.5 * script_ratio + 2.0 * stop_ratio
    return min(1.0, stop_ratio * 4)   # ~25% stopwords = clearly this language

def detect_language(video, workdir, sample_sec=45):
    """Return (lang_code, pack). Sample-transcribe candidate packs, score."""
    import tinyasr
    sample = workdir / "lid_sample.wav"
    run(["ffmpeg", "-y", "-v", "error", "-ss", "1", "-i", str(video),
         "-t", str(sample_sec), "-vn", "-ac", "1", "-ar", "16000", str(sample)])
    best = (0.0, "en", "en-fa")
    try:
        for pack in DETECT_PACKS:
            model = tinyasr.Model(pack)
            res = model.transcribe(str(sample))     # auto within the pack
            by_lang = {}
            for piece in res.pieces:
                by_lang.setdefault(piece.language, []).append(
                    " ".join(w.text for w in piece.words))
            for lang, texts in by_lang.items():
                score = _score_transcript(" ".join(texts), lang)
                print(f"  detect: pack {pack} lang {lang} score {score:.2f}")
                if score > best[0]:
                    best = (score, lang, pack)
            if best[0] >= 0.75:                    # clear winner, stop early
                break
    finally:
        sample.unlink(missing_ok=True)
    print(f"Detected language: {best[1]} (pack {best[2]}, score {best[0]:.2f})")
    return best[1], best[2]

def transcribe_words(video, workdir, lang="auto", pack=None):
    """Return ([(text, start, end), ...], lang) using Telegram TinyASR."""
    import tinyasr
    _, _, dur = probe(video)
    if pack is None:
        if lang == "auto":
            lang, pack = detect_language(video, workdir)
        else:
            pack = LANG_PACKS.get(lang)
            if pack is None:
                sys.exit(f"unsupported --lang {lang!r}; known: "
                         + ", ".join(sorted(LANG_PACKS)))
    model = tinyasr.Model(pack)             # cached after first download
    words = []
    starts = [0] if dur <= CHUNK_SEC else list(range(0, int(dur), CHUNK_SEC))
    for i, off in enumerate(starts):
        wav = workdir / f"audio_{i}.wav"
        cmd = ["ffmpeg", "-y", "-v", "error", "-ss", str(off), "-i", str(video),
               "-t", str(CHUNK_SEC), "-vn", "-ac", "1", "-ar", "16000", str(wav)]
        run(cmd)
        res = model.transcribe(str(wav),
                               language=None if lang == "auto" else lang)
        for piece in res.pieces:
            for w in piece.words:
                words.append((w.text, w.start + off, w.end + off))
        wav.unlink(missing_ok=True)
    return words, lang

def segment(words):
    """Group timed words into subtitle-sized segments."""
    segs, cur = [], []
    def flush():
        if cur:
            text = " ".join(w[0] for w in cur).strip()
            segs.append({"start": round(max(0, cur[0][1] - 0.1), 2),
                         "end": round(cur[-1][2] + 0.25, 2), "en": text})
            cur.clear()
    for i, w in enumerate(words):
        cur.append(w)
        dur = w[2] - cur[0][1]
        chars = sum(len(x[0]) + 1 for x in cur)
        gap = (words[i + 1][1] - w[2]) if i + 1 < len(words) else 9
        sentence_end = w[0].rstrip('")').endswith((".", "?", "!"))
        if (sentence_end and dur >= 1.2) or gap > 0.8 or dur >= MAX_CUE_SEC \
                or chars >= MAX_EN_CHARS:
            flush()
    flush()
    # merge ultra-short segments into the previous one
    merged = []
    for s in segs:
        if merged and s["end"] - s["start"] < 0.7 and len(s["en"]) < 15:
            merged[-1]["end"] = s["end"]
            merged[-1]["en"] += " " + s["en"]
        else:
            merged.append(s)
    # avoid overlaps
    for a, b in zip(merged, merged[1:]):
        if a["end"] > b["start"]:
            a["end"] = round(b["start"] - 0.05, 2)
    return merged


def build_sentences(segs):
    """Group subtitle segments into complete sentences for translation.

    A sentence ends at terminal punctuation, a long pause, or a size cap
    (so one run-on never becomes an untranslatable mega-sentence). Each
    sentence keeps the segment indices it spans, so the translated sentence
    can be split back onto the original cue timings.
    """
    sentences, cur = [], []
    def flush():
        if cur:
            sentences.append({
                "start": segs[cur[0]]["start"], "end": segs[cur[-1]]["end"],
                "segments": [i + 1 for i in cur],
                "src": " ".join(segs[i]["en"] for i in cur).strip()})
            cur.clear()
    for i, s in enumerate(segs):
        cur.append(i)
        dur = s["end"] - segs[cur[0]]["start"]
        chars = sum(len(segs[j]["en"]) + 1 for j in cur)
        gap = (segs[i + 1]["start"] - s["end"]) if i + 1 < len(segs) else 9
        if s["en"].rstrip('\")').endswith((".", "?", "!", "…")) \
                or gap > 1.2 or dur >= 20 or chars >= 240:
            flush()
    flush()
    return sentences

def write_sentences(workdir, segs):
    sentences = build_sentences(segs)
    (workdir / "sentences.json").write_text(
        json.dumps(sentences, ensure_ascii=False, indent=1), encoding="utf-8")
    numbered = "\n".join(f"{i}. {s['src']}"
                         for i, s in enumerate(sentences, 1)) + "\n"
    (workdir / "sentences.src.txt").write_text(numbered, encoding="utf-8")
    (workdir / "sentences.en.txt").write_text(numbered, encoding="utf-8")
    return sentences

def cmd_sentences(args):
    """Retrofit: build sentence files from an existing job's segments."""
    workdir = Path(args.workdir)
    segs = json.loads((workdir / "segments.json").read_text(encoding="utf-8"))
    sentences = write_sentences(workdir, segs)
    print(f"{len(segs)} segments -> {len(sentences)} sentences")
    print(f"Translate {workdir}/sentences.src.txt -> sentences.fa.txt "
          f"(same numbers, one complete sentence each)")

def cmd_transcribe(args):
    src = args.source
    if re.match(r"https?://", src):
        vid = re.search(r"(?:v=|shorts/|youtu\.be/)([\w-]{6,})", src)
        name = vid.group(1) if vid else "video"
        workdir = Path(args.workdir or HERE / "jobs" / name)
        workdir.mkdir(parents=True, exist_ok=True)
        video = workdir / "orig.mp4"
        if not video.exists():
            video = download(src, workdir)
    else:
        video = Path(src).expanduser()
        workdir = Path(args.workdir or HERE / "jobs" / video.stem)
        workdir.mkdir(parents=True, exist_ok=True)
        if video.resolve() != (workdir / "orig.mp4").resolve():
            import shutil; shutil.copy(video, workdir / "orig.mp4")
            video = workdir / "orig.mp4"
    words, lang = transcribe_words(video, workdir, lang=args.lang,
                                   pack=args.model)
    segs = segment(words)
    (workdir / "segments.json").write_text(
        json.dumps(segs, ensure_ascii=False, indent=1), encoding="utf-8")
    (workdir / "segments.en.txt").write_text(
        "\n".join(f"{i}. {s['en']}" for i, s in enumerate(segs, 1)) + "\n",
        encoding="utf-8")
    sentences = write_sentences(workdir, segs)
    (workdir / "lang.json").write_text(json.dumps(
        {"lang": lang, "pack": args.model or LANG_PACKS.get(lang)},
        ensure_ascii=False), encoding="utf-8")
    print(f"\n{len(segs)} segments, {len(sentences)} sentences "
          f"(language: {lang}) -> {workdir}/sentences.src.txt")
    print("Next: translate sentences.src.txt -> sentences.fa.txt "
          "(same numbers, one complete sentence each),")
    print(f"then: subtitle.py burn --workdir {workdir}")

# ---------------- step C: build srt + burn ----------------

def srt_time(t):
    h, m, s = int(t // 3600), int(t % 3600 // 60), t % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", ",")

def wrap_fa(text):
    if " / " in text:
        return [p.strip() for p in text.split(" / ")][:2]
    lines = textwrap.wrap(text, MAX_FA_LINE)
    if len(lines) > 2:                     # rebalance into 2 balanced lines
        cuts = [i for i, c in enumerate(text) if c == " "]
        cut = min(cuts, key=lambda i: abs(len(text) - 2 * i))
        lines = [text[:cut].strip(), text[cut:].strip()]
    return lines

def read_numbered(path):
    out = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*(\d+)[.)]\s*(.+)", line)
        if m:
            out[int(m.group(1))] = m.group(2).strip()
    return out

def wrap_src(text):
    return textwrap.wrap(text, 48)[:2]

def cues_from_fa(workdir, fa_path, bilingual=False):
    segs = json.loads((workdir / "segments.json").read_text(encoding="utf-8"))
    fa = read_numbered(fa_path)
    missing = [i for i in range(1, len(segs) + 1) if i not in fa]
    if missing:
        sys.exit(f"{Path(fa_path).name} missing numbers: {missing}")
    cues = []
    for i, s in enumerate(segs, 1):
        lines = wrap_fa(fa[i])
        if bilingual:
            lines = lines + wrap_src(s["en"])
        cues.append((s["start"], s["end"], lines))
    return cues

def split_sentence_fa(text, weights):
    """Split a translated sentence into len(weights) chunks, word-aligned,
    sized in proportion to the original segment durations."""
    words = text.replace(" / ", " ").split()
    if len(weights) == 1 or not words:
        return [text]
    total_w, total_c = sum(weights), sum(len(w) + 1 for w in words)
    chunks, start = [], 0
    for k, w in enumerate(weights[:-1]):
        target = total_c * sum(weights[:k + 1]) / total_w
        end, acc = start, sum(len(x) + 1 for x in words[:start])
        while end < len(words) - (len(weights) - k - 1) and acc < target:
            acc += len(words[end]) + 1
            end += 1
        end = max(end, start + 1)
        chunks.append(" ".join(words[start:end]))
        start = end
    chunks.append(" ".join(words[start:]))
    return chunks

def sentence_units(workdir, fa_path):
    """[(start, end, fa_sentence, [segment indices]), ...] for dubbing."""
    sentences = json.loads(
        (workdir / "sentences.json").read_text(encoding="utf-8"))
    fa = read_numbered(fa_path)
    missing = [i for i in range(1, len(sentences) + 1) if i not in fa]
    if missing:
        sys.exit(f"{Path(fa_path).name} missing numbers: {missing}")
    return [(s["start"], s["end"], fa[i], s["segments"])
            for i, s in enumerate(sentences, 1)]

def cues_from_sentences(workdir, fa_path, bilingual=False):
    """Translated sentences -> short cues on the original segment timings."""
    segs = json.loads((workdir / "segments.json").read_text(encoding="utf-8"))
    cues = []
    for start, end, fa_text, seg_idx in sentence_units(workdir, fa_path):
        weights = [max(0.3, segs[i - 1]["end"] - segs[i - 1]["start"])
                   for i in seg_idx]
        for i, chunk in zip(seg_idx, split_sentence_fa(fa_text, weights)):
            seg = segs[i - 1]
            lines = wrap_fa(chunk)
            if bilingual:
                lines = lines + wrap_src(seg["en"])
            cues.append((seg["start"], seg["end"], lines))
    cues.sort(key=lambda c: c[0])
    return cues

def resolve_cues(workdir, args):
    """Sentence translation wins when present; legacy segments still work."""
    if getattr(args, "srt", None):
        return cues_from_srt(args.srt)
    bilingual = getattr(args, "bilingual", False)
    sent_fa = getattr(args, "sentences_fa", None) or workdir / "sentences.fa.txt"
    if Path(sent_fa).exists() and (workdir / "sentences.json").exists():
        return cues_from_sentences(workdir, sent_fa, bilingual)
    return cues_from_fa(workdir, args.fa or workdir / "segments.fa.txt",
                        bilingual)

def cues_from_srt(srt_path):
    cues = []
    for block in Path(srt_path).read_text(encoding="utf-8").strip().split("\n\n"):
        lines = block.splitlines()
        m = re.match(r"(\d+):(\d+):([\d,]+) --> (\d+):(\d+):([\d,]+)", lines[1])
        sec = lambda h, mi, s: int(h) * 3600 + int(mi) * 60 + float(s.replace(",", "."))
        cues.append((sec(*m.groups()[:3]), sec(*m.groups()[3:]), lines[2:]))
    return cues

def write_srt(cues, path):
    with open(path, "w", encoding="utf-8") as f:
        for i, (a, b, lines) in enumerate(cues, 1):
            f.write(f"{i}\n{srt_time(a)} --> {srt_time(b)}\n"
                    + "\n".join(lines) + "\n\n")

def render_cue_pngs(cues, workdir, W, H):
    from PIL import Image, ImageDraw, ImageFont
    ensure_font()
    cue_dir = workdir / "cues"; cue_dir.mkdir(exist_ok=True)
    base = max(24, round(W * 0.071))       # 34px at 480 wide, as approved
    stroke = max(2, round(W * 0.006))
    margin_bottom = round(H * 0.08)
    paths = []
    for i, (_, _, lines) in enumerate(cues):
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        lh = round(base * 1.35)
        y = H - margin_bottom - len(lines) * lh
        for line in lines:
            for size in range(base, 17, -1):
                font = ImageFont.truetype(str(FONT), size)
                bb = d.textbbox((0, 0), line, font=font, stroke_width=stroke,
                                direction="rtl", language="fa")
                if bb[2] - bb[0] <= W - 24:
                    break
            x = W / 2 - (bb[2] + bb[0]) / 2
            d.text((x, y), line, font=font, fill=(255, 235, 0, 255),
                   stroke_width=stroke, stroke_fill=(0, 0, 0, 255),
                   direction="rtl", language="fa")
            y += lh
        p = cue_dir / f"cue_{i:04d}.png"
        img.save(p); paths.append(p)
    return paths

def burn_video(workdir, cues, out, audio_path=None):
    """Burn cues onto workdir/orig.mp4 at 480p; audio_path replaces orig audio."""
    video = workdir / "orig.mp4"
    w, h, dur = probe(video)
    if h >= w:                              # vertical: 480 wide
        W, H = 480, round(h * 480 / w / 2) * 2
    else:                                   # horizontal: 480 tall
        H, W = 480, round(w * 480 / h / 2) * 2
    out.parent.mkdir(parents=True, exist_ok=True)
    fa_srt = out.with_name(out.stem + ".fa.srt")
    write_srt(cues, fa_srt)
    pngs = render_cue_pngs(cues, workdir, W, H)
    inputs = ["-i", str(video)]
    for p in pngs:
        inputs += ["-i", str(p)]
    if audio_path:
        inputs += ["-i", str(audio_path)]
        audio_map = f"{len(pngs) + 1}:a"
    else:
        audio_map = "0:a?"
    filt = [f"[0:v]scale={W}:{H}[v0]"]
    for i, (a, b, _) in enumerate(cues):
        filt.append(f"[v{i}][{i+1}:v]overlay=0:0:enable='between(t,{a},{b})'[v{i+1}]")
    run(["ffmpeg", "-y", "-v", "error", *inputs,
         "-filter_complex", ";".join(filt), "-map", f"[v{len(cues)}]",
         "-map", audio_map, "-c:v", "libx264", "-crf", "26", "-preset", "medium",
         "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart",
         "-shortest", str(out)])
    # automated QC frames
    qc = workdir / "qc"; qc.mkdir(exist_ok=True)
    for j, t in enumerate([dur * f for f in (0.1, 0.35, 0.6, 0.85)]):
        run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.1f}", "-i", str(out),
             "-frames:v", "1", str(qc / f"qc_{j}.jpg")])
    size_mb = out.stat().st_size / 1e6
    print(f"\nDone: {out}  ({W}x{H}, {dur:.0f}s, {size_mb:.1f} MB, {len(cues)} cues)")
    print(f"SRT beside it: {fa_srt}   QC frames: {qc}/")
    return out

def cmd_burn(args):
    workdir = Path(args.workdir)
    cues = resolve_cues(workdir, args)
    if args.srt_only:
        # Separate subtitle file beside the video, no render. Bilingual
        # gets its own file so the plain .fa.srt stays clean for players.
        name = "orig.bilingual.srt" if args.bilingual else "orig.fa.srt"
        dest = Path(args.out) if args.out else workdir / name
        write_srt(cues, dest)
        print(f"Wrote {dest} ({len(cues)} cues"
              f"{', bilingual' if args.bilingual else ''})")
        return
    out = Path(args.out) if args.out else workdir / f"{workdir.name}-fa-sub.mp4"
    burn_video(workdir, cues, out)
    if args.bilingual:
        dest = out.with_name(out.stem + ".bilingual.srt")
        write_srt(cues, dest)
        print(f"Bilingual SRT: {dest}")

# ---------------- step D: Persian dub (Piper, offline) ----------------

VOICE = HERE / "voices" / "fa_IR-amir-medium.onnx"
SR = 22050

_FA_ONES = ["صفر", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه",
            "ده", "یازده", "دوازده", "سیزده", "چهارده", "پانزده", "شانزده",
            "هفده", "هجده", "نوزده"]
_FA_TENS = ["", "", "بیست", "سی", "چهل", "پنجاه", "شصت", "هفتاد", "هشتاد", "نود"]
_FA_HUND = ["", "یک‌صد", "دویست", "سیصد", "چهارصد", "پانصد", "ششصد",
            "هفتصد", "هشتصد", "نهصد"]

def fa_number(n):
    if n < 20:
        return _FA_ONES[n]
    if n < 100:
        t, o = divmod(n, 10)
        return _FA_TENS[t] + (" و " + _FA_ONES[o] if o else "")
    if n < 1000:
        h, r = divmod(n, 100)
        return _FA_HUND[h] + (" و " + fa_number(r) if r else "")
    return str(n)

# Latin technical terms a Persian voice would otherwise garble.
_SPEECH_TERMS = [
    (r"802\.1Q", "هشت‌صد و دو ممیز یک کیو"),
    (r"\bVLANs\b", "وی‌لن‌ها"), (r"\bVLAN\b", "وی‌لن"),
    (r"\btrunk\b", "ترانک"), (r"\baccess\b", "اکسس"),
    (r"\bswitch\b", "سوییچ"), (r"\brouter\b", "روتر"),
    (r"\bfirewall\b", "فایروال"), (r"\bbroadcasts?\b", "برادکست"),
    (r"\bport\b", "پورت"), (r"\bframe\b", "فریم"),
]

def speech_text(text):
    """Subtitle line -> text the Persian TTS can actually pronounce."""
    t = text.replace(" / ", " ")
    for pat, fa in _SPEECH_TERMS:
        t = re.sub(pat, fa, t, flags=re.I)
    # Persian/Arabic digits -> Latin, then numbers -> Persian words
    t = t.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    t = re.sub(r"\d+", lambda m: fa_number(int(m.group())), t)
    return re.sub(r"\s+", " ", t).strip()

def wav_duration(path):
    import wave
    with wave.open(str(path)) as wf:
        return wf.getnframes() / wf.getframerate()

def cmd_dub(args):
    import wave
    import numpy as np
    workdir = Path(args.workdir)
    video = workdir / "orig.mp4"
    _, _, dur = probe(video)
    cues = resolve_cues(workdir, args)
    # Speech units: whole translated sentences (natural pauses, placed at
    # the sentence start) when sentence translation exists, else cues.
    sent_fa = getattr(args, "sentences_fa", None) or workdir / "sentences.fa.txt"
    if not args.srt and Path(sent_fa).exists() \
            and (workdir / "sentences.json").exists():
        units = [(a, b, speech_text(t)) for a, b, t, _ in
                 sentence_units(workdir, sent_fa)]
    else:
        units = [(a, b, speech_text(" ".join(lines))) for a, b, lines in cues]
    voice_path = Path(args.voice) if args.voice else VOICE
    if not voice_path.exists():
        sys.exit(f"voice model missing: {voice_path}\nDownload once:\n"
                 f"  .venv/bin/python -m piper.download_voices "
                 f"--download-dir {HERE}/voices fa_IR-amir-medium")
    try:
        from piper_tts import PiperVoice
    except ImportError:
        from piper import PiperVoice
    voice = PiperVoice.load(str(voice_path))
    dub_dir = workdir / "dub"; dub_dir.mkdir(exist_ok=True)
    fitted = []          # (start_sec, fitted_wav_path)
    speech_lines = []
    for i, (a, b, text) in enumerate(units):
        speech_lines.append(f"{i + 1}. [{a:.2f}-{b:.2f}] {text}")
        raw = dub_dir / f"seg_{i:04d}.wav"
        with wave.open(str(raw), "wb") as wf:
            voice.synthesize_wav(text, wf)
        clip = wav_duration(raw)
        # window: cue span, extendable into the gap before the next cue
        nxt = units[i + 1][0] if i + 1 < len(units) else dur
        window = max(b - a, min(nxt - a - 0.05, (b - a) * 1.6))
        # speed up only if too long (max 1.25x), slow a touch if far too
        # short (min 0.9x); if still too long at 1.25x, let it run into the
        # gap/next cue rather than trimming speech (mixing overlaps safely).
        speed = clip / window if clip > window else \
            max(0.9, clip / window) if clip < window * 0.7 else 1.0
        speed = min(1.25, max(0.85, speed))
        fit = dub_dir / f"seg_{i:04d}_fit.wav"
        run(["ffmpeg", "-y", "-v", "error", "-i", str(raw),
             "-af", f"atempo={speed:.3f},aresample={SR},pan=mono|c0=c0",
             "-c:a", "pcm_s16le", str(fit)])
        # still too long at max speed: start a little early into the gap
        # before this cue (max 0.4s) to reduce overlap with the next clip
        start = a
        over = clip / speed - (nxt - a)
        if over > 0 and i > 0:
            earliest = max(units[i - 1][1] + 0.05, a - 0.4)
            start = max(earliest, a - over)
        fitted.append((start, fit))
        print(f"  {i + 1}/{len(units)} clip {clip:.1f}s window {window:.1f}s "
              f"speed {speed:.2f}x -> {clip / speed:.1f}s")
    (dub_dir / "speech.txt").write_text("\n".join(speech_lines) + "\n",
                                        encoding="utf-8")
    # mix: original lowered + Persian clips placed at cue starts
    orig_wav = dub_dir / "orig.wav"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vn",
         "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", str(orig_wav)])
    def read_pcm(p):
        with wave.open(str(p)) as wf:
            return np.frombuffer(wf.readframes(wf.getnframes()),
                                 dtype=np.int16).astype(np.float32)
    mix = read_pcm(orig_wav) * args.orig_volume
    total = int(dur * SR) + SR
    if len(mix) < total:
        mix = np.pad(mix, (0, total - len(mix)))
    for a, fit in fitted:
        pcm = read_pcm(fit)
        s = int(a * SR)
        mix[s:s + len(pcm)] += pcm
    peak = np.abs(mix).max()
    if peak > 32767:
        mix *= 32767 / peak
    mix_wav = dub_dir / "dub_mix.wav"
    with wave.open(str(mix_wav), "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes(mix.astype(np.int16).tobytes())
    out = Path(args.out) if args.out else workdir / f"{workdir.name}-fa-dub.mp4"
    burn_video(workdir, cues, out, audio_path=mix_wav)
    print(f"Dub voice: {voice_path.name} (Piper, offline), "
          f"original at {args.orig_volume:.0%}, speech text: {dub_dir}/speech.txt")

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("transcribe", help="download + TinyASR -> segments.en.txt")
    t.add_argument("source", help="YouTube URL or local video file")
    t.add_argument("--workdir")
    t.add_argument("--lang", default="auto",
                   help="source language code (en, de, tr, ...) or auto "
                        "(default: auto-detect)")
    t.add_argument("--model", help="force a TinyASR pack, e.g. en-ru-uk")
    t.set_defaults(fn=cmd_transcribe)
    b = sub.add_parser("burn", help="segments.fa.txt (or --srt) -> subtitled mp4")
    b.add_argument("--workdir", required=True)
    b.add_argument("--fa", help="Persian translation file (default: workdir/segments.fa.txt)")
    b.add_argument("--srt", help="burn this existing .srt instead")
    b.add_argument("--out", help="output mp4 path (or .srt path with --srt-only)")
    b.add_argument("--sentences-fa",
                   help="sentence translation file (default: workdir/sentences.fa.txt if present)")
    b.add_argument("--bilingual", action="store_true",
                   help="Persian + original text in the subtitles")
    b.add_argument("--srt-only", action="store_true",
                   help="only write orig.fa.srt beside the video, no render")
    b.set_defaults(fn=cmd_burn)
    sn = sub.add_parser("sentences",
                        help="build sentence files from an existing job")
    sn.add_argument("--workdir", required=True)
    sn.set_defaults(fn=cmd_sentences)
    d = sub.add_parser("dub", help="Persian Piper dub + burned subtitles -> mp4")
    d.add_argument("--workdir", required=True)
    d.add_argument("--fa", help="Persian translation file (default: workdir/segments.fa.txt)")
    d.add_argument("--srt", help="dub this existing .srt instead (approved timing)")
    d.add_argument("--out", help="output mp4 path")
    d.add_argument("--voice", help="Piper voice .onnx (default: voices/fa_IR-amir-medium.onnx)")
    d.add_argument("--sentences-fa",
                   help="sentence translation file (default: workdir/sentences.fa.txt if present)")
    d.add_argument("--bilingual", action="store_true",
                   help="burn bilingual subtitles under the dub")
    d.add_argument("--orig-volume", type=float, default=0.18,
                   help="original audio level under dub (default 0.18)")
    d.set_defaults(fn=cmd_dub)
    args = ap.parse_args()
    args.fn(args)

if __name__ == "__main__":
    main()
