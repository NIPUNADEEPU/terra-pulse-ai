import asyncio
import subprocess
from pathlib import Path
from typing import List
import edge_tts
import requests
import whisper
from PIL import Image, ImageDraw, ImageFont
from .config import PEXELS_API_KEY, LANGUAGE_CONFIG, OUTPUT_DIR, ASSETS_DIR


async def _tts_async(text: str, voice: str, out_path: Path) -> None:
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(str(out_path))


def generate_tts(text: str, lang_code: str, out_path: Path) -> Path:
    voice = LANGUAGE_CONFIG[lang_code]["voice"]
    asyncio.run(_tts_async(text, voice, out_path))
    return out_path


def generate_ass_subtitles(audio_path: Path, out_ass: Path) -> Path:
    model = whisper.load_model("base")
    result = model.transcribe(str(audio_path), word_timestamps=True)

    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Kinetic,Arial,68,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4,2,2,80,80,420,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    def _fmt(t: float) -> str:
        h = int(t // 3600)
        m = int((t % 3600) // 60)
        s = t % 60
        return f"{h}:{m:02d}:{s:05.2f}"

    events = []
    for seg in result.get("segments", []):
        words = seg.get("words", [])
        chunk = []
        for w in words:
            chunk.append(w)
            if len(chunk) == 4 or w == words[-1]:
                start = _fmt(chunk[0]["start"])
                end = _fmt(chunk[-1]["end"])
                text = " ".join(x["word"].strip() for x in chunk).upper()
                events.append(f"Dialogue: 0,{start},{end},Kinetic,,0,0,0,,{text}")
                chunk = []

    out_ass.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return out_ass


def render_spec_card(domain: str, headline: str, metric: str, source_name: str, out_png: Path) -> Path:
    img = Image.new("RGBA", (960, 260), (15, 23, 42, 225))
    draw = ImageDraw.Draw(img)
    font_lg = ImageFont.load_default()
    draw.rectangle([(0, 0), (12, 260)], fill=(16, 185, 129, 255))
    draw.text((36, 28), f"{domain.upper()}  |  {metric}", fill=(52, 211, 153, 255), font=font_lg)
    draw.text((36, 90), headline[:58], fill=(248, 250, 252, 255), font=font_lg)
    draw.text((36, 195), f"Verified Source: {source_name}", fill=(148, 163, 184, 255), font=font_lg)
    img.save(out_png)
    return out_png


def fetch_broll_video(queries: List[str], out_mp4: Path) -> Path:
    if not PEXELS_API_KEY:
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=#0f172a:s=1080x1920:d=15", str(out_mp4)],
            check=True,
        )
        return out_mp4

    headers = {"Authorization": PEXELS_API_KEY}
    for q in queries:
        r = requests.get(
            "https://api.pexels.com/videos/search",
            headers=headers,
            params={"query": q, "orientation": "portrait", "per_page": 3},
            timeout=20,
        )
        videos = r.json().get("videos", [])
        if videos:
            best_url = videos[0]["video_files"][0]["link"]
            data = requests.get(best_url, timeout=60).content
            out_mp4.write_bytes(data)
            return out_mp4

    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=#0f172a:s=1080x1920:d=15", str(out_mp4)],
        check=True,
    )
    return out_mp4


def compose_vertical_reel(
    broll_mp4: Path,
    audio_mp3: Path,
    ass_subtitles: Path,
    spec_card_png: Path,
    out_mp4: Path,
) -> Path:
    presenter_img = ASSETS_DIR / "presenter.png"
    if not presenter_img.exists():
        img = Image.new("RGBA", (360, 360), (30, 41, 59, 255))
        ImageDraw.Draw(img).ellipse([(10, 10), (350, 350)], outline=(16, 185, 129, 255), width=8)
        img.save(presenter_img)

    ass_escaped = str(ass_subtitles).replace("\\", "/").replace(":", "\\:")
    filter_complex = (
        "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1[bg];"
        "[2:v]scale=340:340[pip];"
        "[bg][3:v]overlay=60:110[with_card];"
        "[with_card][pip]overlay=W-w-50:H-h-140[with_pip];"
        f"[with_pip]ass='{ass_escaped}'[vout]"
    )
    cmd = [
        "ffmpeg", "-y",
        "-stream_loop", "-1", "-i", str(broll_mp4),
        "-i", str(audio_mp3),
        "-i", str(presenter_img),
        "-i", str(spec_card_png),
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "1:a",
        "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True)
    return out_mp4
