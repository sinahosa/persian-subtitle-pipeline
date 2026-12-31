#!/usr/bin/env python3
"""Persian dubbing with Gemini TTS (natural voice, free tier).

Reads the Persian sentences produced by subtitle.py (sentences.fa.txt, or
legacy segments.fa.txt), synthesizes them sentence by sentence with Gemini
TTS (Iranian Persian, voice "Kore" by default), places each sentence with
ffmpeg adelay exactly at its subtitle start time and time-stretches it with
atempo to fit its window, lowers the original audio to ~12% and keeps the
burned-in subtitles. No style instruction is sent inside the TTS text:
Gemini sometimes reads it aloud, which pushes the whole dub behind the
subtitles.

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
# No style prompt inside the text (Gemini may read it aloud). One request
# per sentence keeps adelay placement exact; key rotation covers the cap.


def _numbered(path):
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*(\d+)[.)]\s*(.+)", line)
        if m:
            out[int(m.group(1))] = m.group(2).strip()
    return out

def load_units(workdir):
    """[(start, end, persian_sentence), ...] — sentences win over segments."""
    sent_fa = workdir / "sentences.fa.txt"
    if sent_fa.exists() and (workdir / "sentences.json").exists():
        timings = json.loads((workdir / "sentences.json").read_text(encoding="utf-8"))
        fa = _numbered(sent_fa)
        return [(t["start"], t["end"], fa[i + 1])
                for i, t in enumerate(timings)]
    timings = json.loads((workdir / "segments.json").read_text(encoding="utf-8"))
    fa = _numbered(workdir / "segments.fa.txt")
    return [(t["start"], t["end"], fa[i + 1]) for i, t in enumerate(timings)]


def tts(text, keys, voice, out_wav):
    """Synthesize one chunk, rotating keys on HTTP 429. Returns seconds."""
    body = {
        "contents": [{"parts": [{"text": text}]}],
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

    units = load_units(workdir)
    video_dur = probe_duration(subbed)
    tmp = workdir / "gemini-dub"
    tmp.mkdir(exist_ok=True)

    # One request per sentence; each placed with adelay at its subtitle
    # start and atempo-fitted into the window before the next sentence.
    filters, inputs = [], []
    for n, (start, end, text) in enumerate(units):
        wav = tmp / f"voice{n}.wav"
        secs = tts(text, keys, args.voice, wav)
        nxt = units[n + 1][0] if n + 1 < len(units) else video_dur
        window = max(0.5, min(nxt - start - 0.05, (end - start) * 1.6))
        tempo = max(0.85, min(1.5, secs / window)) if secs > window else 1.0
        delay_ms = int(start * 1000)
        print(f"sentence {n + 1}/{len(units)}: {secs:.1f}s voice -> "
              f"window {window:.1f}s at {start:.2f}s (atempo {tempo:.3f})")
        inputs += ["-i", str(wav)]
        filters.append(f"[{n}:a]atempo={tempo:.4f},"
                       f"adelay={delay_ms}|{delay_ms}[a{n}]")
    filters.append("".join(f"[a{n}]" for n in range(len(units)))
                   + f"amix=inputs={len(units)}:duration=longest:normalize=0[voice]")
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
