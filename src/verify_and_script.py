import json
import re
from typing import List, Dict, Any
from pydantic import BaseModel, Field
from google import genai
from google.genai import types
from .config import GEMINI_API_KEY, LANGUAGE_CONFIG


class VerifiedStoryPackage(BaseModel):
    domain: str = Field(description="One of: Seismic AI, Autonomous Drilling, Geothermal AI, Grid Storage")
    headline: str = Field(description="Punchy 6-8 word headline")
    key_metric: str = Field(description="Single standout metric e.g. '40% Faster' or '250 MWh'")
    verified_claims: List[str] = Field(description="List of factual claims supported by the sources")
    corroboration_status: str = Field(description="Verified Multi-Source or Single Primary Source")
    master_script_en: str = Field(description="Engaging ~130-150 word (60s) narration script in English")
    invariants: List[str] = Field(description="Exact numbers, units, and technical terms that must not mutate")
    broll_queries: List[str] = Field(description="3 concise visual search phrases for Pexels B-roll")


class LocalizedScript(BaseModel):
    language_code: str
    script_text: str
    preserved_invariants: List[str]


def _client() -> genai.Client:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not set.")
    return genai.Client(api_key=GEMINI_API_KEY)


def build_verified_package(cluster: List[Dict[str, Any]]) -> VerifiedStoryPackage:
    client = _client()
    sources_text = "\n\n".join(
        f"Source: {s['source']}\nTitle: {s['title']}\nURL: {s['url']}\nSummary: {s['summary']}"
        for s in cluster[:4]
    )
    prompt = f"""You are an Energy Exploration AI Journalist.
Analyze the following source articles and produce a strictly fact-checked ~60-second Reel script package.
Rules:
1. Only include claims directly supported by the provided text. Never invent numbers.
2. Extract ALL numbers, units (MW, MWh, GW, km, %), company names, and technical acronyms into `invariants`.
3. Keep `master_script_en` conversational, sharp, and ~130-150 words (hook -> breakthrough -> how AI works -> industry impact -> source sign-off).

SOURCES:
{sources_text}
"""
    resp = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=VerifiedStoryPackage,
            temperature=0.2,
        ),
    )
    return VerifiedStoryPackage.model_validate_json(resp.text)


def _check_numeric_invariants(invariants: List[str], localized_text: str) -> List[str]:
    missing = []
    for inv in invariants:
        nums = re.findall(r"\d+(?:\.\d+)?", inv)
        for n in nums:
            if n not in localized_text:
                missing.append(inv)
                break
    return missing


def localize_with_invariant_lock(pkg: VerifiedStoryPackage, lang_code: str) -> LocalizedScript:
    if lang_code == "en":
        return LocalizedScript(
            language_code="en",
            script_text=pkg.master_script_en,
            preserved_invariants=pkg.invariants,
        )

    client = _client()
    lang_name = LANGUAGE_CONFIG[lang_code]["name"]
    base_prompt = f"""Translate and culturally adapt this 60-second energy tech script into {lang_name}.
STRICT TECHNICAL INVARIANT LOCK:
You MUST preserve every number, unit, and technical acronym in this list accurately (keep technical acronyms in Latin script if standard in {lang_name} engineering):
{json.dumps(pkg.invariants)}

MASTER SCRIPT (EN):
{pkg.master_script_en}
"""
    for attempt in range(2):
        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=base_prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=LocalizedScript,
                temperature=0.2,
            ),
        )
        loc = LocalizedScript.model_validate_json(resp.text)
        missing = _check_numeric_invariants(pkg.invariants, loc.script_text)
        if not missing:
            return loc
        base_prompt += f"\nCORRECTION REQUIRED: Previous output dropped these invariants: {missing}. Fix them."

    raise ValueError(f"Technical Invariant Lock failed for {lang_code}: dropped {missing}")
