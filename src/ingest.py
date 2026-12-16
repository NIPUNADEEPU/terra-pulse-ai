import hashlib
import json
from difflib import SequenceMatcher
from typing import List, Dict, Any
from urllib.parse import urlparse, urlunparse
import feedparser
from bs4 import BeautifulSoup
from .config import RSS_FEEDS, ENERGY_KEYWORDS, STATE_FILE


def _clean_html(raw: str) -> str:
    return BeautifulSoup(raw or "", "html.parser").get_text(" ", strip=True)


def _canonical_url(url: str) -> str:
    parsed = urlparse(url.strip())
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))


def _hash_url(url: str) -> str:
    return hashlib.sha256(_canonical_url(url).encode("utf-8")).hexdigest()[:16]


def load_state() -> Dict[str, Any]:
    if not STATE_FILE.exists():
        return {"seen_hashes": [], "runs": []}
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "seen_hashes" in data:
            return data
    except (json.JSONDecodeError, OSError):
        pass
    return {"seen_hashes": [], "runs": []}


def save_state(state: Dict[str, Any]) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def fetch_candidate_stories(limit_per_feed: int = 12) -> List[Dict[str, Any]]:
    state = load_state()
    seen = set(state.get("seen_hashes", []))
    candidates: List[Dict[str, Any]] = []

    for feed_info in RSS_FEEDS:
        try:
            parsed = feedparser.parse(feed_info["url"])
        except Exception:
            continue

        for entry in getattr(parsed, "entries", [])[:limit_per_feed]:
            link = entry.get("link", "")
            title = entry.get("title", "").strip()
            summary = _clean_html(entry.get("summary", entry.get("description", "")))
            if not link or not title:
                continue

            canon = _canonical_url(link)
            url_hash = _hash_url(canon)
            if url_hash in seen:
                continue

            combined = f"{title} {summary}".lower()
            score = sum(1 for kw in ENERGY_KEYWORDS if kw in combined)
            if score >= 2:
                candidates.append({
                    "hash": url_hash,
                    "source": feed_info["name"],
                    "title": title,
                    "url": canon,
                    "published": entry.get("published", ""),
                    "summary": summary[:1400],
                    "keyword_score": score,
                })

    candidates.sort(key=lambda x: x["keyword_score"], reverse=True)
    return candidates


def cluster_corroborating_sources(candidates: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    clusters: List[List[Dict[str, Any]]] = []
    for item in candidates:
        placed = False
        for cluster in clusters:
            ratio = SequenceMatcher(None, item["title"].lower(), cluster[0]["title"].lower()).ratio()
            if ratio >= 0.42:
                cluster.append(item)
                placed = True
                break
        if not placed:
            clusters.append([item])

    # Rank by number of independent sources first, then keyword relevance
    clusters.sort(
        key=lambda c: (len({x["source"] for x in c}), c[0]["keyword_score"]),
        reverse=True,
    )
    return clusters