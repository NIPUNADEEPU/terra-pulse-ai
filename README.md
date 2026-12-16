# TERRA-PULSE AI — Autonomous Multilingual Energy Intelligence & Reels Engine

An autonomous, daily-running AI journalism pipeline that ingests breaking developments in **AI for Energy Exploration** (AI seismic imaging, autonomous drilling, geothermal mapping, grid-scale storage), verifies claims across independent sources, enforces **deterministic technical-term & unit preservation** across languages, renders 9:16 vertical Reels with a consistent lip-synced presenter + kinetic captions, and publishes directly to Instagram with source attribution and Dead-Letter Queue (DLQ) error handling.

## Architecture

```mermaid
flowchart TD
    A[GitHub Actions Cron / CLI] --> B[Multi-Source RSS Ingest]
    B --> C{Deduplication Ledger<br/>state/seen_stories.json}
    C -->|New Story| D[Cross-Source Fact Gate<br/>Gemini Structured JSON]
    D -->|Verified >=2 Sources| E[Master 60s Script +<br/>Technical Invariant Extraction]
    D -->|Unverified| X[Quarantine / Skip]
    E --> F[Multilingual Localization<br/>EN / HI / AR / ML]
    F --> G{Technical Invariant Lock<br/>Regex Unit Parity + Back-Translation}
    G -->|Fail| F
    G -->|Pass| H[Media Engine]
    H --> H1[Edge-TTS Audio]
    H1 --> H2[Whisper Word-Level .ass Captions]
    H --> H3[Pexels 9:16 B-Roll + Pillow Spec Card]
    H --> H4[Lip-Sync Presenter PiP]
    H2 & H3 & H4 --> I[FFmpeg 9:16 Compositor]
    I --> J[Cloudinary Public HTTPS Staging]
    J --> K[Instagram Graph API<br/>Reels Publish + Source Attribution]
    K -->|API / Upload Failure| L[Dead-Letter Queue dlq/<br/>Preserve MP4 + Error JSON]
```

## Key Engineering Differentiators

1. **Cross-Source Fact Gate (`src/verify_and_script.py`)**: Stories are only cleared for production when corroborated across independent outlets/papers, producing an auditable `verification_report.json`.
2. **Deterministic Technical Invariant Lock (`src/verify_and_script.py`)**: Extracts all numbers, engineering units (`MW`, `MWh`, `GW`, `km`, `%`), and domain terms (`PINNs`, `3D Seismic`, `EGS`) before translation, then programmatically verifies parity in localized scripts.
3. **Programmatic 9:16 Compositor (`src/media_engine.py`)**: Combines vertical B-roll, a consistent PiP AI presenter, an auto-rendered Pillow **Energy Spec Card**, Whisper-aligned `.ass` kinetic captions, and burned-in source attribution.
4. **Idempotent State & Dead-Letter Queue (`src/publisher.py`)**: Uses `tenacity` exponential backoff and quarantines failed publishes into `dlq/` without duplicate posting.

## Quickstart

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env
# Fill in your API keys in .env, then test locally without posting to Instagram:
python -m src.main --dry-run --langs en hi
```

## Required Environment Variables

See `.env.example` for all required keys (Gemini, Pexels, Cloudinary, Instagram Graph API, and optional Lip-Sync API).
