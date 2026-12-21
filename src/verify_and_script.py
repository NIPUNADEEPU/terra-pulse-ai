import json
import re
import time
from typing import List, Dict, Any, Type
from pydantic import BaseModel, Field
from google import genai
from google.genai import types
from google.genai.errors import APIError
from .config import GEMINI_API_KEY, LANGUAGE_CONFIG

FALLBACK_MODELS = ["gemini-3.5-flash-lite", "gemini-3.5-flash"]


class ClaimEvidence(BaseModel):
    claim: str = Field(description="Specific factual statement used in the script")
    source_name: str = Field(description="Exact outlet name from the provided sources")
    source_url: str = Field(description="Exact URL of the supporting source")
    supporting_quote: str = Field(description="Short verbatim phrase from the source supporting this claim")


class VerifiedStoryPackage(BaseModel):
    domain: str = Field(description="One of: Seismic AI, Autonomous Drilling, Geothermal AI, Grid Storage")
    headline: str = Field(description="Punchy 6-8 word headline")
    key_metric: str = Field(description="Single standout metric e.g. '40% Faster' or '250 MWh'")
    evidence_ledger: List[ClaimEvidence] = Field(description="Traceable claim-to-source evidence entries")
    corroboration_status: str = Field(description="Verified Multi-Source or Single Primary Source")
    master_script_en: str = Field(description="Engaging ~130-150 word (60s) narration script in English")
    invariants: List[str] = Field(description="Exact numbers, units, company names, and technical acronyms")
    broll_queries: List[str] = Field(description="3 concise visual search phrases for Pexels B-roll")


class LocalizedScript(BaseModel):
    language_code: str
    script_text: str
    preserved_invariants: List[str]


def _client() -> genai.Client:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not set in .env or GitHub Secrets.")
    return genai.Client(api_key=GEMINI_API_KEY)


def _generate_with_fallback(client: genai.Client, prompt: str, schema: Type[BaseModel]) -> str:
    errors: List[str] = []
    for model_name in FALLBACK_MODELS:
        for attempt in range(3):
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=schema,
                        temperature=0.2,
                    ),
                )
                return resp.text or ""
            except APIError as exc:
                msg = f"{model_name} (attempt {attempt + 1}): {exc}"
                errors.append(msg)
                print(f"[warn] {msg}", flush=True)
                if exc.code in (429, 503) and attempt < 2:
                    time.sleep(5 * (attempt + 1))
                    continue
                break
    raise RuntimeError("All Gemini fallback models failed:\n" + "\n".join(errors))


def build_verified_package(cluster: List[Dict[str, Any]]) -> VerifiedStoryPackage:
    client = _client()
    unique_sources = len({s["source"] for s in cluster})
    corroboration_label = "Verified Multi-Source" if unique_sources >= 2 else "Single Primary Source"

    sources_text = "\n\n".join(
        f"Source: {s['source']}\nTitle: {s['title']}\nURL: {s['url']}\nSummary: {s['summary']}"
        for s in cluster[:4]
    )
    prompt = f"""You are an Energy Exploration AI Journalist.
Analyze the following source articles and produce a strictly fact-checked ~60-second Reel script package.

Rules:
1. Every factual claim in `master_script_en` MUST appear in `evidence_ledger` with its exact `source_name`, `source_url`, and a short verbatim `supporting_quote`. Never invent numbers or claims.
2. Set `corroboration_status` to "{corroboration_label}".
3. Extract ALL numbers, units (MW, MWh, GW, km, %), company names, and technical acronyms into `invariants`.
4. Keep `master_script_en` conversational, sharp, and ~130-150 words (hook -> breakthrough -> how AI works -> industry impact -> source sign-off).

SOURCES:
{sources_text}
"""
    raw_json = _generate_with_fallback(client, prompt, VerifiedStoryPackage)
    return VerifiedStoryPackage.model_validate_json(raw_json)


def _check_invariants(invariants: List[str], localized_text: str) -> List[str]:
    missing = []
    text_lower = localized_text.lower()
    for inv in invariants:
        nums = re.findall(r"\d+(?:\.\d+)?", inv)
        if nums:
            if any(n not in localized_text for n in nums):
                missing.append(inv)
        elif inv.isascii():
            # Lock real contiguous uppercase acronyms/units (e.g., AI, GW, MWh, EGS, NVIDIA)
            acronyms = re.findall(r"\b[A-Z]{2,}[a-z]?\b", inv)
            if any(a.lower() not in text_lower for a in acronyms):
                missing.append(inv)
    return missing


def localize_with_invariant_lock(pkg: VerifiedStoryPackage, lang_code: str) -> LocalizedScript:
    if lang_code not in LANGUAGE_CONFIG:
        raise ValueError(f"Unsupported language code '{lang_code}'. Supported: {list(LANGUAGE_CONFIG.keys())}")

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
You MUST preserve every number, unit, company name, and technical acronym in this list accurately (keep acronyms/proper nouns in Latin script if standard in {lang_name} engineering):
{json.dumps(pkg.invariants)}

MASTER SCRIPT (EN):
{pkg.master_script_en}
"""
    missing: List[str] = []
    for _ in range(2):
        raw_json = _generate_with_fallback(client, base_prompt, LocalizedScript)
        loc = LocalizedScript.model_validate_json(raw_json)
        missing = _check_invariants(pkg.invariants, loc.script_text)
        if not missing:
            return loc
        base_prompt += f"\nCORRECTION REQUIRED: Previous output dropped/altered these invariants: {missing}. Preserve them verbatim."

    raise ValueError(f"Technical Invariant Lock failed for {lang_code}: dropped {missing}")