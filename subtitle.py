#!/usr/bin/env python3
"""Token-saving Persian subtitle pipeline.

Step A (no LLM):  subtitle.py transcribe <youtube-url|file> [--workdir DIR]
                  -> DIR/segments.en.txt  (numbered English lines)
                     DIR/segments.json    (timings)
Step B (LLM once): translate segments.en.txt -> segments.fa.txt, same numbers,
                  one line per number. Use " / " inside a line for a manual
                  line break; otherwise lines auto-wrap (max 2 lines/cue).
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

Transcription: Telegram TinyASR (pip package `tinyasr`, model en-fa, cached in
~/.cache/tinyasr after first download). Everything local/free, no API keys.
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

def transcribe_words(video, workdir):
    """Return [(text, start, end), ...] using Telegram TinyASR en-fa."""
    import tinyasr
    _, _, dur = probe(video)
    model = tinyasr.Model("en-fa")          # cached after first download
    words = []
    starts = [0] if dur <= CHUNK_SEC else list(range(0, int(dur), CHUNK_SEC))
    for i, off in enumerate(starts):
        wav = workdir / f"audio_{i}.wav"
        cmd = ["ffmpeg", "-y", "-v", "error", "-ss", str(off), "-i", str(video),
               "-t", str(CHUNK_SEC), "-vn", "-ac", "1", "-ar", "16000", str(wav)]
        run(cmd)
        res = model.transcribe(str(wav), language="en")
        for piece in res.pieces:
            for w in piece.words:
                words.append((w.text, w.start + off, w.end + off))
        wav.unlink(missing_ok=True)
    return words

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
    words = transcribe_words(video, workdir)
    segs = segment(words)
    (workdir / "segments.json").write_text(
        json.dumps(segs, ensure_ascii=False, indent=1), encoding="utf-8")
    (workdir / "segments.en.txt").write_text(
        "\n".join(f"{i}. {s['en']}" for i, s in enumerate(segs, 1)) + "\n",
        encoding="utf-8")
    print(f"\n{len(segs)} segments -> {workdir}/segments.en.txt")
    print("Next: translate it to segments.fa.txt (same numbers, one line each),")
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

def cues_from_fa(workdir, fa_path):
    segs = json.loads((workdir / "segments.json").read_text(encoding="utf-8"))
    fa = {}
    for line in Path(fa_path).read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*(\d+)[.)]\s*(.+)", line)
        if m:
            fa[int(m.group(1))] = m.group(2).strip()
    missing = [i for i in range(1, len(segs) + 1) if i not in fa]
    if missing:
        sys.exit(f"segments.fa.txt missing numbers: {missing}")
    return [(s["start"], s["end"], wrap_fa(fa[i]))
            for i, s in enumerate(segs, 1)]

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
    ensure_font()
    from PIL import Image, ImageDraw, ImageFont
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
    write_srt(cues, out.with_suffix(".srt"))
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
    print(f"SRT beside it: {out.with_suffix('.srt')}   QC frames: {qc}/")
    return out

def cmd_burn(args):
    workdir = Path(args.workdir)
    cues = cues_from_srt(args.srt) if args.srt else \
        cues_from_fa(workdir, args.fa or workdir / "segments.fa.txt")
    out = Path(args.out) if args.out else workdir / f"{workdir.name}-fa-sub.mp4"
    burn_video(workdir, cues, out)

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
    cues = cues_from_srt(args.srt) if args.srt else \
        cues_from_fa(workdir, args.fa or workdir / "segments.fa.txt")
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
    for i, (a, b, lines) in enumerate(cues):
        text = speech_text(" ".join(lines))
        speech_lines.append(f"{i + 1}. [{a:.2f}-{b:.2f}] {text}")
        raw = dub_dir / f"seg_{i:04d}.wav"
        with wave.open(str(raw), "wb") as wf:
            voice.synthesize_wav(text, wf)
        clip = wav_duration(raw)
        # window: cue span, extendable into the gap before the next cue
        nxt = cues[i + 1][0] if i + 1 < len(cues) else dur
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
            earliest = max(cues[i - 1][1] + 0.05, a - 0.4)
            start = max(earliest, a - over)
        fitted.append((start, fit))
        print(f"  {i + 1}/{len(cues)} clip {clip:.1f}s window {window:.1f}s "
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
    t.set_defaults(fn=cmd_transcribe)
    b = sub.add_parser("burn", help="segments.fa.txt (or --srt) -> subtitled mp4")
    b.add_argument("--workdir", required=True)
    b.add_argument("--fa", help="Persian translation file (default: workdir/segments.fa.txt)")
    b.add_argument("--srt", help="burn this existing .srt instead")
    b.add_argument("--out", help="output mp4 path")
    b.set_defaults(fn=cmd_burn)
    d = sub.add_parser("dub", help="Persian Piper dub + burned subtitles -> mp4")
    d.add_argument("--workdir", required=True)
    d.add_argument("--fa", help="Persian translation file (default: workdir/segments.fa.txt)")
    d.add_argument("--srt", help="dub this existing .srt instead (approved timing)")
    d.add_argument("--out", help="output mp4 path")
    d.add_argument("--voice", help="Piper voice .onnx (default: voices/fa_IR-amir-medium.onnx)")
    d.add_argument("--orig-volume", type=float, default=0.18,
                   help="original audio level under dub (default 0.18)")
    d.set_defaults(fn=cmd_dub)
    args = ap.parse_args()
    args.fn(args)

if __name__ == "__main__":
    main()
