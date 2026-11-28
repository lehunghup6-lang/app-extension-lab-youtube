"""Modular Pipeline Orchestrator: chains independent Stages 01 -> 02 -> 03 -> 04 -> 05 -> 06.

Every stage is completely standalone and shares `state/` + `jobs/<job_id>/`:
  Stage 01: `python -m pipeline.01_scrape_ideas`
  Stage 02: `python -m pipeline.02_plan_and_script --slot 1`
  Stage 03: `python -m pipeline.03_produce_assets --job-dir jobs/<job_id>`
  Stage 04: `python -m pipeline.04_render_video --job-dir jobs/<job_id>`
  Stage 05: `python -m pipeline.05_qc_and_mkt_audit --job-dir jobs/<job_id>`
  Stage 06: `python -m pipeline.06_publish_and_notify --job-dir jobs/<job_id> --backend api`

Orchestrator examples:
  python -m pipeline.run_pipeline --count 2 --backend dry-run
  python -m pipeline.run_pipeline --count 2 --backend api --mode scheduled
  python -m pipeline.run_pipeline --pillars extensions,apps,pc_tips --backend dry-run --no-notify
"""
from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from .common import get_active_daily_plan

s1 = importlib.import_module("pipeline.01_scrape_ideas")
s2 = importlib.import_module("pipeline.02_plan_and_script")
s3 = importlib.import_module("pipeline.03_produce_assets")
s4 = importlib.import_module("pipeline.04_render_video")
s5 = importlib.import_module("pipeline.05_qc_and_mkt_audit")
s6 = importlib.import_module("pipeline.06_publish_and_notify")


def run_single_long_job(
    backend: str = "dry-run",
    mode: str = "scheduled",
    notify: bool = True,
) -> dict[str, Any]:
    r2 = s2.plan_and_write_long()
    job_dir = Path(r2["job_dir"])
    print(f"\n=== [LONG {r2['job_id']}] {r2['item_title']} ({r2['pillar']}) ===")

    r3 = s3.run_stage_3(job_dir)
    print(f"  Stage 3 Assets: {r3['shots']} widescreen visuals, audio={r3['duration_s']}s")

    r4 = s4.run_stage_4(job_dir)
    print(f"  Stage 4 Render: {r4['mp4_path']} ({r4['size_mb']} MB) | Thumb={r4.get('thumb_path', '')}")

    r5 = s5.run_stage_5(job_dir)
    mkt = r5["marketing_audit"]
    print(
        f"  Stage 5 Audit : Tech={'PASS' if r5['tech_qc']['passed'] else 'FAIL'} | "
        f"MKT={mkt['total_score']}/100 ({mkt['grade']}) | Warnings={len(mkt['warnings'])}"
    )

    if r5["overall_passed"]:
        r6 = s6.run_stage_6(job_dir, backend=backend, mode=mode, notify=notify)
    else:
        r6 = {"stage": "06_publish_and_notify", "skipped": "failed_qc_gate"}

    return {
        "format": "long",
        "job_id": r2["job_id"],
        "job_dir": str(job_dir),
        "pillar": r2["pillar"],
        "title": r2["video_title"],
        "duration_s": r3["duration_s"],
        "size_mb": r4["size_mb"],
        "tech_qc_passed": r5["tech_qc"]["passed"],
        "mkt_score": mkt["total_score"],
        "mkt_grade": mkt["grade"],
        "mkt_warnings": mkt["warnings"],
        "qc_sheet": r5["qc_sheet_path"],
        "publish": r6,
    }


def run_single_short_job(
    slot: int,
    pillar: str = "",
    backend: str = "dry-run",
    mode: str = "scheduled",
    notify: bool = True,
    exclude_ids: set[int] | None = None,
) -> dict[str, Any]:
    r2 = s2.plan_and_write_short(slot=slot, pillar_override=pillar, exclude_ids=exclude_ids)
    job_dir = Path(r2["job_dir"])
    print(f"\n=== [{r2['job_id']}] {r2['item_title']} ({r2['pillar']} | Hook={r2['hook_id']}) ===")

    r3 = s3.run_stage_3(job_dir)
    print(f"  Stage 3 Assets: {r3['shots']} visuals ({r3['domain']}), audio={r3['duration_s']}s")

    r4 = s4.run_stage_4(job_dir)
    print(f"  Stage 4 Render: {r4['mp4_path']} ({r4['size_mb']} MB)")

    r5 = s5.run_stage_5(job_dir)
    mkt = r5["marketing_audit"]
    print(
        f"  Stage 5 Audit : Tech={'PASS' if r5['tech_qc']['passed'] else 'FAIL'} | "
        f"MKT={mkt['total_score']}/100 ({mkt['grade']}) | Warnings={len(mkt['warnings'])}"
    )

    if r5["overall_passed"]:
        r6 = s6.run_stage_6(job_dir, backend=backend, mode=mode, notify=notify)
    else:
        r6 = {"stage": "06_publish_and_notify", "skipped": "failed_qc_gate"}

    return {
        "job_id": r2["job_id"],
        "job_dir": str(job_dir),
        "pillar": r2["pillar"],
        "hook_id": r2["hook_id"],
        "title": r2["video_title"],
        "duration_s": r3["duration_s"],
        "size_mb": r4["size_mb"],
        "tech_qc_passed": r5["tech_qc"]["passed"],
        "mkt_score": mkt["total_score"],
        "mkt_grade": mkt["grade"],
        "mkt_warnings": mkt["warnings"],
        "qc_sheet": r5["qc_sheet_path"],
        "publish": r6,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="App & Extension Lab Cloud Modular Pipeline")
    parser.add_argument("--count", type=str, default="auto", help="Shorts count ('auto' = 3/day first 30d then 2/day, or integer 0..5)")
    parser.add_argument("--long-count", type=str, default="auto", help="Long 16:9 count ('auto' = 1/day first 30d then Wed+Sun, or integer 0..2)")
    parser.add_argument("--pillars", type=str, default="", help="Optional comma-separated pillars (e.g. extensions,apps,pc_tips)")
    parser.add_argument("--skip-scrape", action="store_true")
    parser.add_argument("--backend", choices=["api", "studio", "dry-run"], default="dry-run")
    parser.add_argument("--mode", choices=["scheduled", "public", "unlisted", "private"], default="scheduled")
    parser.add_argument("--no-notify", action="store_true")
    args = parser.parse_args()

    plan = get_active_daily_plan()
    if not args.skip_scrape:
        r1 = s1.run_stage_1()
        print("Stage 1 Scrape:", json.dumps(r1["added"], ensure_ascii=False), "| Store:", json.dumps(r1["store_stats"], ensure_ascii=False))

    pillar_list = [p.strip() for p in args.pillars.split(",") if p.strip()] if args.pillars else []
    if pillar_list:
        n_shorts = len(pillar_list)
    elif args.count.strip().lower() == "auto":
        n_shorts = int(plan["shorts_count"])
    else:
        n_shorts = max(0, int(args.count))

    if args.long_count.strip().lower() == "auto":
        n_long = int(plan["long_count"])
    else:
        n_long = max(0, int(args.long_count))

    print(
        f"Active Growth Phase: {plan['phase']} (day {plan['days_elapsed'] + 1}, "
        f"launch remaining={plan['days_remaining']}d) -> Shorts={n_shorts}, Long16x9={n_long}"
    )

    summary = []
    n_slot_cfg = len(plan["short_slots"])
    for idx in range(n_shorts):
        pil = pillar_list[idx] if idx < len(pillar_list) else ""
        res = run_single_short_job(
            slot=(idx % max(1, n_slot_cfg)) + 1,
            pillar=pil,
            backend=args.backend,
            mode=args.mode,
            notify=not args.no_notify,
        )
        summary.append(res)

    for _ in range(n_long):
        res_l = run_single_long_job(
            backend=args.backend,
            mode=args.mode,
            notify=not args.no_notify,
        )
        summary.append(res_l)

    print("\n=== PIPELINE EXECUTION SUMMARY ===")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
