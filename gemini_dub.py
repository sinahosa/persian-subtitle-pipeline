#!/usr/bin/env python3
"""Persian dubbing with Gemini TTS (natural voice, free tier).

Reads the Persian segments produced by subtitle.py, synthesizes them with
Gemini TTS (Iranian Persian, voice "Kore" by default), stretches each chunk
with ffmpeg atempo so it lines up with the video timing, lowers the original
audio to ~12% and keeps the burned-in subtitles.

API keys come from the GEMINI_API_KEYS environment variable (comma-separated).
Free keys are issued at https://aistudio.google.com/apikey . If one key hits
its daily free-tier cap (HTTP 429), the next key is tried automatically, so
several keys from different accounts keep a long dub going. Never commit a
key to git.

Usage:
    GEMINI_API_KEYS=key1,key2,key3 python3 gemini_dub.py --workdir jobs/XXXX
    GEMINI_API_KEYS=key1 python3 gemini_dub.py --workdir jobs/XXXX \
        --subbed jobs/XXXX/XXXX-fa-sub.mp4 --out dubbed.mp4 --voice Kore
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
import wave
from pathlib import Path

MODEL = "gemini-3.8-flash-lite-tts"
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
STYLE = ("Read the following Persian text aloud naturally, "
         "with clear pauses between sentences:")
SEGMENTS_PER_CHUNK = 30  # ~2-3 minutes of speech per request


def load_segments(workdir):
    """Return (timings, persian_texts) aligned by segment number."""
    timings = json.loads((workdir / "segments.json").read_text(encoding="utf-8"))
    fa = {}
    for line in (workdir / "segments.fa.txt").read_text(encoding="utf-8").splitlines():
        m = re.match(r"(\d+)\.\s*(.*)", line.strip())
        if m:
            fa[int(m.group(1))] = m.group(2)
    texts = [fa[i + 1] for i in range(len(timings))]
    return timings, texts


def tts(text, keys, voice, out_wav):
    """Synthesize one chunk, rotating keys on HTTP 429. Returns seconds."""
    body = {
        "contents": [{"parts": [{"text": f"{STYLE}\n\n{text}"}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {
                "prebuiltVoiceConfig": {"voiceName": voice}}},
        },
    }
    last_err = None
    for key in keys:
        req = urllib.request.Request(
            API.format(model=MODEL),
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "x-goog-api-key": key},
            method="POST")
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                data = json.load(r)
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code == 429:
                print("key hit its daily cap, trying the next one...")
                continue
            raise
        part = data["candidates"][0]["content"]["parts"][0]["inlineData"]
        pcm = base64.b64decode(part["data"])
        rate = 24000
        for kv in part.get("mimeType", "").split(";"):
            if "rate=" in kv:
                rate = int(kv.split("=")[1])
        with wave.open(str(out_wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(pcm)
        return len(pcm) / 2 / rate
    raise RuntimeError(f"all keys exhausted (last error: {last_err})")


def probe_duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workdir", required=True, help="jobs/XXXX from subtitle.py")
    ap.add_argument("--subbed", help="burned-in subtitle video "
                    "(default: <workdir>/<id>-fa-sub.mp4)")
    ap.add_argument("--out", help="output mp4 (default: <workdir>/<id>-fa-dub-gemini.mp4)")
    ap.add_argument("--voice", default="Kore")
    ap.add_argument("--orig-volume", type=float, default=0.12)
    args = ap.parse_args()

    keys = [k.strip() for k in os.environ.get("GEMINI_API_KEYS", "").split(",")
            if k.strip()]
    if not keys:
        sys.exit("Set GEMINI_API_KEYS (comma-separated). Free keys: "
                 "https://aistudio.google.com/apikey")

    workdir = Path(args.workdir)
    vid_id = workdir.name
    subbed = Path(args.subbed) if args.subbed else workdir / f"{vid_id}-fa-sub.mp4"
    out = Path(args.out) if args.out else workdir / f"{vid_id}-fa-dub-gemini.mp4"
    if not subbed.exists():
        sys.exit(f"{subbed} not found; run subtitle.py burn first")

    timings, texts = load_segments(workdir)
    video_dur = probe_duration(subbed)
    tmp = workdir / "gemini-dub"
    tmp.mkdir(exist_ok=True)

    # Chunk the segments; each chunk must fill its own time span in the video.
    chunks = []
    for i in range(0, len(texts), SEGMENTS_PER_CHUNK):
        part = texts[i:i + SEGMENTS_PER_CHUNK]
        start = 0.0 if i == 0 else timings[i - 1]["end"]
        end = (timings[i + len(part) - 1]["end"]
               if i + len(part) < len(texts) else video_dur)
        chunks.append((" ".join(part), end - start))

    filters, inputs = [], []
    for n, (text, span) in enumerate(chunks):
        wav = tmp / f"voice{n}.wav"
        secs = tts(text, keys, args.voice, wav)
        # Gemini speaks slower/faster than the video; atempo lines it up.
        tempo = max(0.5, min(2.0, secs / span))
        print(f"chunk {n + 1}/{len(chunks)}: {secs:.0f}s voice -> "
              f"{span:.0f}s span (atempo {tempo:.3f})")
        inputs += ["-i", str(wav)]
        filters.append(f"[{n}:a]atempo={tempo:.4f}[a{n}]")
    filters.append("".join(f"[a{n}]" for n in range(len(chunks)))
                   + f"concat=n={len(chunks)}:v=0:a=1[voice]")
    voice_full = tmp / "voice-full.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", *inputs,
                    "-filter_complex", ";".join(filters),
                    "-map", "[voice]", str(voice_full)], check=True)

    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(subbed), "-i", str(voice_full),
         "-filter_complex",
         f"[0:a]volume={args.orig_volume}[orig];[1:a]apad[voice];"
         "[orig][voice]amix=inputs=2:duration=first:normalize=0[a]",
         "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac",
         "-b:a", "96k", "-movflags", "+faststart", "-shortest", str(out)],
        check=True)
    print(f"Done: {out} ({probe_duration(out):.0f}s, "
          f"{out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
