import asyncio
import json
import os
import subprocess
import time
from pathlib import Path
from typing import List, Optional, Dict, Any
import edge_tts
import requests
from PIL import Image, ImageDraw, ImageFont
from tenacity import retry, stop_after_attempt, wait_exponential
from .config import (
    PEXELS_API_KEY,
    PIXABAY_API_KEY,
    LANGUAGE_CONFIG,
    ASSETS_DIR,
    LIPSYNC_PROVIDER,
    LIPSYNC_API_KEY,
)


async def _tts_with_timings_async(text: str, voice: str, out_mp3: Path, timings_json: Path) -> None:
    communicate = edge_tts.Communicate(text, voice)
    timings: List[Dict[str, Any]] = []
    with open(out_mp3, "wb") as audio_file:
        async for chunk in communicate.stream():
            ctype = chunk.get("type")
            if ctype == "audio" and "data" in chunk:
                audio_file.write(chunk["data"])
            elif ctype in ("WordBoundary", "SentenceBoundary"):
                offset = chunk.get("offset", 0) / 10_000_000
                duration = chunk.get("duration", 0) / 10_000_000
                word = chunk.get("text", "").strip()
                if word:
                    timings.append({"start": offset, "end": offset + duration, "word": word})

    timings_json.write_text(json.dumps({"text": text, "timings": timings}, ensure_ascii=False), encoding="utf-8")


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10), reraise=True)
def generate_tts(text: str, lang_code: str, out_path: Path) -> Path:
    voice = LANGUAGE_CONFIG[lang_code]["voice"]
    timings_path = out_path.with_suffix(".timings.json")
    asyncio.run(_tts_with_timings_async(text, voice, out_path, timings_path))
    return out_path


def _get_audio_duration(audio_path: Path) -> float:
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)],
        capture_output=True, text=True, check=True,
    )
    return float(res.stdout.strip() or 15.0)


def generate_ass_subtitles(audio_path: Path, out_ass: Path) -> Path:
    timings_path = audio_path.with_suffix(".timings.json")
    data = json.loads(timings_path.read_text(encoding="utf-8")) if timings_path.exists() else {"text": "", "timings": []}
    raw_timings = data.get("timings", [])

    timings: List[Dict[str, Any]] = []
    for item in raw_timings:
        sub_words = item["word"].split()
        if len(sub_words) <= 1:
            timings.append(item)
        else:
            dur = max(item["end"] - item["start"], 0.4) / len(sub_words)
            for i, sw in enumerate(sub_words):
                timings.append({
                    "start": item["start"] + i * dur,
                    "end": item["start"] + (i + 1) * dur,
                    "word": sw,
                })

    if not timings:
        words = data.get("text", "").split()
        total_dur = _get_audio_duration(audio_path)
        step = total_dur / max(len(words), 1)
        timings = [{"start": i * step, "end": (i + 1) * step, "word": w} for i, w in enumerate(words)]

    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Kinetic,Noto Sans,64,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4,2,2,80,80,430,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    def _fmt(t: float) -> str:
        h = int(t // 3600)
        m = int((t % 3600) // 60)
        s = t % 60
        return f"{h}:{m:02d}:{s:05.2f}"

    events = []
    chunk: List[Dict[str, Any]] = []
    for idx, w in enumerate(timings):
        chunk.append(w)
        if len(chunk) == 4 or idx == len(timings) - 1:
            start = _fmt(chunk[0]["start"])
            end = _fmt(max(chunk[-1]["end"], chunk[0]["start"] + 0.35))
            text = " ".join(x["word"] for x in chunk).upper()
            events.append(f"Dialogue: 0,{start},{end},Kinetic,,0,0,0,,{text}")
            chunk = []

    out_ass.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return out_ass


def render_spec_card(domain: str, headline: str, metric: str, source_name: str, out_png: Path) -> Path:
    img = Image.new("RGBA", (960, 270), (15, 23, 42, 230))
    draw = ImageDraw.Draw(img)
    font_sm = ImageFont.load_default(size=24)
    font_lg = ImageFont.load_default(size=34)

    draw.rectangle([(0, 0), (14, 270)], fill=(16, 185, 129, 255))
    draw.text((38, 28), f"{domain.upper()}  |  {metric}", fill=(52, 211, 153, 255), font=font_sm)
    draw.text((38, 86), headline[:48], fill=(248, 250, 252, 255), font=font_lg)
    draw.text((38, 200), f"Verified Source: {source_name}", fill=(148, 163, 184, 255), font=font_sm)
    img.save(out_png)
    return out_png


def fetch_broll_video(queries: List[str], out_mp4: Path) -> Path:
    if PIXABAY_API_KEY:
        for q in queries:
            try:
                r = requests.get(
                    "https://pixabay.com/api/videos/",
                    params={"key": PIXABAY_API_KEY, "q": q, "per_page": 5, "safesearch": "true"},
                    timeout=20,
                )
                r.raise_for_status()
                for hit in r.json().get("hits", []):
                    chosen = hit.get("videos", {}).get("medium") or hit.get("videos", {}).get("small")
                    if chosen and chosen.get("url"):
                        out_mp4.write_bytes(requests.get(chosen["url"], timeout=60).content)
                        return out_mp4
            except Exception:
                continue

    # Zero-key fallback: Wikimedia Commons real energy imagery + FFmpeg Ken Burns zoom
    headers = {"User-Agent": "TerraPulseAI/1.0 (https://github.com/NIPUNADEEPU/terra-pulse-ai)"}
    for q in queries + ["geothermal power plant", "solar battery grid"]:
        try:
            r = requests.get(
                "https://commons.wikimedia.org/w/api.php",
                headers=headers,
                params={
                    "action": "query",
                    "generator": "search",
                    "gsrsearch": q,
                    "gsrnamespace": 6,
                    "gsrlimit": 5,
                    "prop": "imageinfo",
                    "iiprop": "url|mime",
                    "iiurlwidth": 1280,
                    "format": "json",
                },
                timeout=20,
            )
            r.raise_for_status()
            pages = r.json().get("query", {}).get("pages", {}).values()
            for page in pages:
                info = (page.get("imageinfo") or [{}])[0]
                if info.get("mime") in ("image/jpeg", "image/png"):
                    img_url = info.get("thumburl") or info.get("url")
                    if img_url:
                        tmp_img = out_mp4.with_suffix(".jpg")
                        tmp_img.write_bytes(requests.get(img_url, headers=headers, timeout=30).content)
                        subprocess.run(
                            [
                                "ffmpeg", "-y", "-loop", "1", "-i", str(tmp_img),
                                "-vf", "scale=1280:2276:force_original_aspect_ratio=increase,crop=1080:1920,zoompan=z='min(zoom+0.0008,1.12)':d=375:s=1080x1920:fps=25",
                                "-t", "15", "-pix_fmt", "yuv420p", "-c:v", "libx264", str(out_mp4),
                            ],
                            check=True,
                        )
                        return out_mp4
        except Exception:
            continue

    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=#0f172a:s=1080x1920:d=15", str(out_mp4)],
        check=True,
    )
    return out_mp4


def generate_lipsync_presenter(audio_mp3: Path, out_mp4: Path) -> Optional[Path]:
    """Generates a lip-synced presenter clip via D-ID if configured; returns None for static fallback."""
    if LIPSYNC_PROVIDER.lower() != "did" or not LIPSYNC_API_KEY:
        return None

    presenter_url = os.getenv("PRESENTER_IMAGE_URL", "")
    if not presenter_url:
        return None

    headers = {"Authorization": f"Basic {LIPSYNC_API_KEY}"}
    audio_up = requests.post(
        "https://api.d-id.com/audios",
        headers=headers,
        files={"audio": (audio_mp3.name, audio_mp3.read_bytes(), "audio/mpeg")},
        timeout=60,
    )
    audio_up.raise_for_status()
    audio_url = audio_up.json()["url"]

    talk_resp = requests.post(
        "https://api.d-id.com/talks",
        headers={**headers, "Content-Type": "application/json"},
        json={"source_url": presenter_url, "script": {"type": "audio", "audio_url": audio_url}},
        timeout=30,
    )
    talk_resp.raise_for_status()
    talk_id = talk_resp.json()["id"]

    for _ in range(30):
        poll = requests.get(f"https://api.d-id.com/talks/{talk_id}", headers=headers, timeout=20).json()
        if poll.get("status") == "done" and poll.get("result_url"):
            out_mp4.write_bytes(requests.get(poll["result_url"], timeout=60).content)
            return out_mp4
        if poll.get("status") == "error":
            raise RuntimeError(f"D-ID lip-sync error: {poll}")
        time.sleep(5)
    raise TimeoutError("D-ID lip-sync timed out.")


def compose_vertical_reel(
    broll_mp4: Path,
    audio_mp3: Path,
    ass_subtitles: Path,
    spec_card_png: Path,
    out_mp4: Path,
    presenter_mp4: Optional[Path] = None,
) -> Path:
    presenter_img = ASSETS_DIR / "presenter.png"
    if not presenter_img.exists():
        img = Image.new("RGBA", (360, 360), (30, 41, 59, 255))
        ImageDraw.Draw(img).ellipse([(10, 10), (350, 350)], outline=(16, 185, 129, 255), width=8)
        img.save(presenter_img)

    presenter_input = presenter_mp4 if presenter_mp4 and presenter_mp4.exists() else presenter_img
    ass_rel = os.path.relpath(ass_subtitles, Path.cwd()).replace("\\", "/")

    filter_complex = (
        "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1[bg];"
        "[2:v]scale=340:340:force_original_aspect_ratio=increase,crop=340:340[pip];"
        "[bg][3:v]overlay=60:110[with_card];"
        "[with_card][pip]overlay=W-w-50:H-h-140[with_pip];"
        f"[with_pip]ass='{ass_rel}'[vout]"
    )
    cmd = [
        "ffmpeg", "-y",
        "-stream_loop", "-1", "-i", str(broll_mp4),
        "-i", str(audio_mp3),
        "-i", str(presenter_input),
        "-i", str(spec_card_png),
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "1:a",
        "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True)
    return out_mp4