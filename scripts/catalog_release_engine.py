#!/usr/bin/env python3
"""
FOX40 Broadcast Archive — Deadstock Tapes Dual-Format Catalog Release Engine CLI.

Commands:
  init-ledger     Reconcile master_catalog.json + launch_wave1_manifest.json into
                  catalog/production_status_ledger.json and initialize catalog/segment_index.json.
  plan-wave       Generate and validate a balanced dual-format wave plan (Shorts + 2:30-5:00 horizontal).
  complete-wave   Mark a wave's deliverables PRODUCED in the ledger and preview the next wave queue.
  validate        Run full dry-run validation (titles, suffixes, thumbnails, FFmpeg filter graphs, policy).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Allow running directly as `python3 scripts/catalog_release_engine.py`
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from release_engine.constants import (
    LEDGER_PATH,
    SEGMENT_INDEX_PATH,
    WAVE2_PLAN_PATH,
)
from release_engine.ledger import (
    complete_wave_in_ledger,
    load_ledger,
    reconcile_ledger,
    save_ledger,
)
from release_engine.scheduler import (
    generate_wave_plan,
    queue_wave_in_ledger,
)
from release_engine.segments import (
    build_default_segment_index,
    load_segment_index,
    save_segment_index,
)
from release_engine.validators import validate_wave_plan


def cmd_init_ledger(args: argparse.Namespace) -> int:
    ledger = reconcile_ledger()
    ledger_path = Path(args.ledger)
    save_ledger(ledger, ledger_path)

    seg_path = Path(args.segments)
    seg_index = build_default_segment_index()
    save_segment_index(seg_index, seg_path)

    rec = ledger["reconciliation"]
    print(f"[+] Saved production ledger: {ledger_path}")
    print(f"[+] Saved segment index ({seg_index['segment_count']} segments): {seg_path}")
    print(
        f"    Wave 1 manifest reconciled: {rec['wave1_manifest_count']} items, "
        f"{len(rec['wave1_unmatched_ids'])} unmatched"
    )
    print(
        f"    Vault_02+05 Tier 1: {rec['vault_02_05_tier1_total']} total "
        f"({rec['vault_02_05_tier1_produced']} produced, {rec['vault_02_05_tier1_unproduced']} unproduced)"
    )
    print(
        f"    Vault_02+05 Tier 2: {rec['vault_02_05_tier2_total']} total "
        f"({rec['vault_02_05_tier2_produced']} produced, {rec['vault_02_05_tier2_unproduced']} unproduced, "
        f"{rec['vault_02_05_tier2_restricted']} restricted)"
    )
    return 0 if not rec["wave1_unmatched_ids"] else 1


def cmd_plan_wave(args: argparse.Namespace) -> int:
    ledger_path = Path(args.ledger)
    seg_path = Path(args.segments)
    ledger = load_ledger(ledger_path)
    seg_index = load_segment_index(seg_path)

    plan = generate_wave_plan(
        wave_number=args.wave,
        ledger=ledger,
        segment_index=seg_index,
        shorts_per_franchise=args.shorts_per_franchise,
    )
    report = validate_wave_plan(plan, ledger=ledger)

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
        print(f"[+] Wrote Wave {args.wave} plan ({len(plan['deliverables'])} deliverables): {out_path}")

    if args.queue and not args.dry_run:
        queue_wave_in_ledger(ledger, plan)
        save_ledger(ledger, ledger_path)
        print(f"[+] Marked Wave {args.wave} reels QUEUED in {ledger_path}")

    status_str = "PASS" if report["valid"] else "FAIL"
    print(f"[{status_str}] Wave {args.wave} dry-run validation: {report['error_count']} errors")
    for franchise, counts in report["franchise_format_counts"].items():
        print(
            f"    {franchise:18s}: {counts['vertical_short']} Shorts (<60s), "
            f"{counts['horizontal_compilation']} Horizontal (2:30-5:00)"
        )
    if not report["valid"]:
        for err in report["errors"]:
            print(f"  [!] {err}")
        return 1
    return 0


def cmd_complete_wave(args: argparse.Namespace) -> int:
    ledger_path = Path(args.ledger)
    seg_path = Path(args.segments)
    plan_path = Path(args.plan)

    ledger = load_ledger(ledger_path)
    seg_index = load_segment_index(seg_path)
    plan = json.loads(plan_path.read_text(encoding="utf-8"))

    complete_wave_in_ledger(ledger, plan)
    next_wave = int(plan["wave"]) + 1
    next_plan = generate_wave_plan(next_wave, ledger, seg_index)
    if next_plan["deliverables"]:
        queue_wave_in_ledger(ledger, next_plan)

    save_ledger(ledger, ledger_path)
    print(f"[+] Completed Wave {plan['wave']} in {ledger_path}")
    print(
        f"[+] Auto-queued Wave {next_wave} with {len(next_plan['deliverables'])} deliverables "
        f"from remaining unproduced Tier 1/2 backlog."
    )
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    ledger = load_ledger(Path(args.ledger))
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    report = validate_wave_plan(plan, ledger=ledger)
    print(json.dumps(report, indent=2))
    return 0 if report["valid"] else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Deadstock Tapes Dual-Format Shorts & Long-Form Catalog Release Engine"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init-ledger", help="Initialize & reconcile production ledger and segment index")
    p_init.add_argument("--ledger", default=str(LEDGER_PATH))
    p_init.add_argument("--segments", default=str(SEGMENT_INDEX_PATH))
    p_init.set_defaults(func=cmd_init_ledger)

    p_plan = sub.add_parser("plan-wave", help="Generate and validate a dual-format wave plan")
    p_plan.add_argument("--wave", type=int, required=True, help="Wave number (e.g. 2, 3, 4)")
    p_plan.add_argument("--ledger", default=str(LEDGER_PATH))
    p_plan.add_argument("--segments", default=str(SEGMENT_INDEX_PATH))
    p_plan.add_argument("--shorts-per-franchise", type=int, default=2)
    p_plan.add_argument("--out", default=None, help="Output JSON path for wave plan")
    p_plan.add_argument("--queue", action="store_true", help="Mark planned reels QUEUED in ledger")
    p_plan.add_argument("--dry-run", action="store_true", help="Validate without mutating ledger")
    p_plan.set_defaults(func=cmd_plan_wave)

    p_comp = sub.add_parser("complete-wave", help="Mark a wave PRODUCED and auto-queue next wave")
    p_comp.add_argument("--plan", default=str(WAVE2_PLAN_PATH))
    p_comp.add_argument("--ledger", default=str(LEDGER_PATH))
    p_comp.add_argument("--segments", default=str(SEGMENT_INDEX_PATH))
    p_comp.set_defaults(func=cmd_complete_wave)

    p_val = sub.add_parser("validate", help="Validate an existing wave plan JSON")
    p_val.add_argument("--plan", default=str(WAVE2_PLAN_PATH))
    p_val.add_argument("--ledger", default=str(LEDGER_PATH))
    p_val.set_defaults(func=cmd_validate)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
