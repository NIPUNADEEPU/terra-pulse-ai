import argparse
import json
from datetime import datetime, timezone
from .config import OUTPUT_DIR, LOGS_DIR
from .ingest import fetch_candidate_stories, cluster_corroborating_sources, load_state, save_state
from .verify_and_script import build_verified_package, localize_with_invariant_lock
from .media_engine import (
    generate_lipsync_presenter,
    generate_tts,
    generate_ass_subtitles,
    render_spec_card,
    fetch_broll_video,
    compose_vertical_reel,
)
from .publisher import publish_with_dlq


def log_event(log_path, event: dict) -> None:
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(event) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="TERRA-PULSE AI Daily Pipeline")
    parser.add_argument("--dry-run", action="store_true", help="Render videos without publishing to Instagram")
    parser.add_argument("--langs", nargs="+", default=["en", "hi"], help="Target language codes")
    args = parser.parse_args()

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    log_path = LOGS_DIR / f"pipeline_{run_id}.jsonl"
    log_event(log_path, {"ts": run_id, "step": "start", "dry_run": args.dry_run, "langs": args.langs})

    candidates = fetch_candidate_stories()
    if not candidates:
        log_event(log_path, {"step": "ingest", "status": "no_new_stories"})
        return

    clusters = cluster_corroborating_sources(candidates)
    if not clusters:
        log_event(log_path, {"step": "cluster", "status": "no_matching_clusters"})
        return

    top_cluster = clusters[0]
    pkg = build_verified_package(top_cluster)

    verif_path = OUTPUT_DIR / "verification_report.json"
    verif_path.write_text(pkg.model_dump_json(indent=2), encoding="utf-8")
    log_event(log_path, {"step": "verify", "headline": pkg.headline, "status": pkg.corroboration_status})

    broll_mp4 = fetch_broll_video(pkg.broll_queries, OUTPUT_DIR / f"{run_id}_broll.mp4")
    spec_png = render_spec_card(
        pkg.domain, pkg.headline, pkg.key_metric, top_cluster[0]["source"], OUTPUT_DIR / f"{run_id}_spec.png"
    )

    for lang in args.langs:
        loc = localize_with_invariant_lock(pkg, lang)
        audio_mp3 = generate_tts(loc.script_text, lang, OUTPUT_DIR / f"{run_id}_{lang}.mp3")
        ass_sub = generate_ass_subtitles(audio_mp3, OUTPUT_DIR / f"{run_id}_{lang}.ass")
        presenter_mp4 = generate_lipsync_presenter(audio_mp3, OUTPUT_DIR / f"{run_id}_{lang}_presenter.mp4")
        final_mp4 = compose_vertical_reel(
            broll_mp4, audio_mp3, ass_sub, spec_png, OUTPUT_DIR / f"{run_id}_{lang}_reel.mp4", presenter_mp4
        )
        log_event(log_path, {"step": "render", "lang": lang, "file": str(final_mp4)})

        if not args.dry_run:
            sources_str = " | ".join(f"{s['source']}: {s['url']}" for s in top_cluster[:2])
            caption = f"{pkg.headline} [{pkg.domain}]\n\nSources: {sources_str}\n#EnergyAI #CleanTech #Geothermal #SeismicAI"
            pub_res = publish_with_dlq(final_mp4, caption, run_id, lang)
            log_event(log_path, {"step": "publish", "lang": lang, "result": pub_res})

    state = load_state()
    state["seen_hashes"].extend(s["hash"] for s in top_cluster)
    state["runs"].append({"run_id": run_id, "headline": pkg.headline, "langs": args.langs})
    save_state(state)
    log_event(log_path, {"step": "complete", "run_id": run_id})


if __name__ == "__main__":
    main()