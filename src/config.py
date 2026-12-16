import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

ROOT_DIR = Path(__file__).resolve().parent.parent
STATE_FILE = ROOT_DIR / "state" / "seen_stories.json"
OUTPUT_DIR = ROOT_DIR / "output"
DLQ_DIR = ROOT_DIR / "dlq"
LOGS_DIR = ROOT_DIR / "logs"
ASSETS_DIR = ROOT_DIR / "assets"

for d in (OUTPUT_DIR, DLQ_DIR, LOGS_DIR, ASSETS_DIR, STATE_FILE.parent):
    d.mkdir(parents=True, exist_ok=True)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "")
PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY", "")
CLOUDINARY_URL = os.getenv("CLOUDINARY_URL", "")
IG_USER_ID = os.getenv("IG_USER_ID", "")
IG_ACCESS_TOKEN = os.getenv("IG_ACCESS_TOKEN", "")
LIPSYNC_PROVIDER = os.getenv("LIPSYNC_PROVIDER", "static")
LIPSYNC_API_KEY = os.getenv("LIPSYNC_API_KEY", "")

RSS_FEEDS = [
    {"name": "Canary Media", "url": "https://www.canarymedia.com/rss.xml"},
    {"name": "Rigzone", "url": "https://www.rigzone.com/news/rss/rigzone_latest.aspx"},
    {"name": "CleanTechnica", "url": "https://cleantechnica.com/feed/"},
    {"name": "arXiv Geo-Ph", "url": "https://rss.arxiv.org/rss/physics.geo-ph"},
    {"name": "MIT Tech Review", "url": "https://www.technologyreview.com/feed/"},
]

ENERGY_KEYWORDS = [
    "ai", "machine learning", "neural", "seismic", "subsurface",
    "drilling", "autonomous", "geothermal", "grid", "battery",
    "storage", "megawatt", "gigawatt", "reservoir", "exploration",
]

LANGUAGE_CONFIG = {
    "en": {"name": "English", "voice": "en-US-AriaNeural"},
    "hi": {"name": "Hindi", "voice": "hi-IN-SwaraNeural"},
    "ar": {"name": "Arabic", "voice": "ar-AE-FatimaNeural"},
    "ml": {"name": "Malayalam", "voice": "ml-IN-SobhanaNeural"},
}