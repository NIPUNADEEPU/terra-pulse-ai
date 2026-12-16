import json
import shutil
import time
from pathlib import Path
from typing import Dict, Any
import cloudinary
import cloudinary.uploader
import requests
from tenacity import retry, stop_after_attempt, wait_exponential
from .config import CLOUDINARY_URL, IG_USER_ID, IG_ACCESS_TOKEN, DLQ_DIR


def _upload_to_cloudinary(video_path: Path) -> str:
    cloudinary.config(cloudinary_url=CLOUDINARY_URL)
    res = cloudinary.uploader.upload(str(video_path), resource_type="video")
    return res["secure_url"]


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=2, min=4, max=30), reraise=True)
def _publish_ig_reel(video_url: str, caption: str) -> Dict[str, Any]:
    base = f"https://graph.facebook.com/v21.0/{IG_USER_ID}"
    create_resp = requests.post(
        f"{base}/media",
        data={
            "media_type": "REELS",
            "video_url": video_url,
            "caption": caption,
            "access_token": IG_ACCESS_TOKEN,
        },
        timeout=30,
    )
    create_resp.raise_for_status()
    creation_id = create_resp.json()["id"]

    for _ in range(18):
        status_resp = requests.get(
            f"https://graph.facebook.com/v21.0/{creation_id}",
            params={"fields": "status_code", "access_token": IG_ACCESS_TOKEN},
            timeout=20,
        ).json()
        code = status_resp.get("status_code")
        if code == "FINISHED":
            break
        if code == "ERROR":
            raise RuntimeError(f"Instagram container processing error: {status_resp}")
        time.sleep(10)
    else:
        raise TimeoutError(f"Instagram container {creation_id} did not finish processing in time.")
    pub_resp = requests.post(
        f"{base}/media_publish",
        data={"creation_id": creation_id, "access_token": IG_ACCESS_TOKEN},
        timeout=30,
    )
    pub_resp.raise_for_status()
    return pub_resp.json()


def publish_with_dlq(video_path: Path, caption: str, run_id: str, lang: str) -> Dict[str, Any]:
    try:
        public_url = _upload_to_cloudinary(video_path)
        result = _publish_ig_reel(public_url, caption)
        return {"status": "published", "ig_response": result, "public_url": public_url}
    except Exception as exc:
        dlq_video = DLQ_DIR / video_path.name
        shutil.copy2(video_path, dlq_video)
        err_file = DLQ_DIR / f"{run_id}_{lang}_error.json"
        err_file.write_text(
            json.dumps({"run_id": run_id, "lang": lang, "error": str(exc), "caption": caption}, indent=2),
            encoding="utf-8",
        )
        return {"status": "quarantined_dlq", "error": str(exc), "dlq_path": str(dlq_video)}
