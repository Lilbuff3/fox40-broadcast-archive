"""
Persistent production-status ledger keyed by FOX40-* catalog ID.

Reconciles 100% of the 11 Tier 1 and 27 Tier 2 reels in Vault_02 and Vault_05,
all 10 Launch Wave 1 deliverables from catalog/launch_wave1_manifest.json,
the 3 pre-rendered 60fps Drive masters (02A, 03A, 04A), and quarantined/restricted
reels from the 103-reel visual audit.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .constants import (
    CHANNEL_CASE_FILES,
    CHANNEL_DEADSTOCK,
    DEADSTOCK_VAULTS,
    FRANCHISE_BROLL_BREDS,
    FRANCHISE_RAW_FEED,
    FRANCHISE_TUNNEL_TAPE,
    LEDGER_PATH,
    MASTER_CATALOG_PATH,
    PRE_RENDERED_BY_CATALOG_ID,
    STATUS_PRODUCED,
    STATUS_QUEUED,
    STATUS_RESTRICTED,
    STATUS_UNPRODUCED,
    WAVE1_DELIVERABLE_MAP,
    WAVE1_MANIFEST_PATH,
)
from .policy import (
    KRISTINA2_CLEAN_END_SEC,
    KRISTINA2_CLEAN_START_SEC,
    KRISTINA2_CATALOG_ID,
    KRISTINA_CATALOG_ID,
    ZANARDI_BLOCKED_END_SEC,
    ZANARDI_BLOCKED_START_SEC,
    ZANARDI_CATALOG_ID,
    is_quarantined_silent_minors_reel,
)

# Canonical target franchise assignments for Deadstock Tapes Tier 1 & Tier 2 reels
DEFAULT_FRANCHISE_OVERRIDES: dict[str, str] = {
    # Vault_02 Tier 1
    "FOX40-0002": FRANCHISE_BROLL_BREDS,    # Kings powder blue throwbacks vs. Pistons Reel 2
    "FOX40-0011": FRANCHISE_TUNNEL_TAPE,    # Kings at 76ers Allen Iverson Reel 1 (03A)
    "FOX40-0014": FRANCHISE_BROLL_BREDS,    # 1989 Michael Jordan Courtside (Wave 1 MTV_01)
    "FOX40-0015": FRANCHISE_BROLL_BREDS,    # Kings at 76ers Allen Iverson First-Half Reel 2
    "FOX40-0027": FRANCHISE_TUNNEL_TAPE,    # Kings Coaching Legends (Motta, Reynolds, Tisdale, Peja)
    "FOX40-0028": FRANCHISE_BROLL_BREDS,    # Kings Pre-Game Warmups Powder Blue Shooting Shirts
    "FOX40-0029": FRANCHISE_TUNNEL_TAPE,    # 2002 WCF Kings vs. Lakers (Wave 1 MTV_02)
    "FOX40-0030": FRANCHISE_BROLL_BREDS,    # Nike Air Jordan Mall Riot (Wave 1 MTV_04)
    # Vault_05 Tier 1
    "FOX40-0024": FRANCHISE_RAW_FEED,       # BLOOPER2
    "FOX40-0025": FRANCHISE_RAW_FEED,       # BLOOPER3
    "FOX40-0026": FRANCHISE_RAW_FEED,       # BLOOPER1 (includes 18:28 Sprewell vs. Richmond)
    # Vault_05 Tier 2 Anniversary & Retro TV
    "FOX40-0039": FRANCHISE_RAW_FEED,       # ANNIVERSARY3 (1980s Newsroom Launch)
    "FOX40-0040": FRANCHISE_RAW_FEED,       # ANNIVERSARY5 (Millennium Sets & Control Room)
    "FOX40-0041": FRANCHISE_RAW_FEED,       # ANNIVERSARY2 (KTXL UHF 40 Origins)
    "FOX40-0042": FRANCHISE_TUNNEL_TAPE,    # ANNIVERSARY6 (1980s 49ers & Joe Montana)
    "FOX40-0043": FRANCHISE_RAW_FEED,       # ANNIVERSARY4 (Fox Network Affiliation Era)
    "FOX40-0044": FRANCHISE_RAW_FEED,       # ANNIVERSARY7 (50-Year Golden Jubilee)
    "FOX40-0046": FRANCHISE_RAW_FEED,       # FOX KIDS CLUB
    "FOX40-0048": FRANCHISE_RAW_FEED,       # OLD PROMOS
    # Vault_02 Tier 2 Sports
    "FOX40-0091": FRANCHISE_BROLL_BREDS,    # Kings Fan Fest 2019 Camera Master 2
    "FOX40-0092": FRANCHISE_TUNNEL_TAPE,    # Kings Fan Fest 2019 Camera Master 1
    "FOX40-0098": FRANCHISE_TUNNEL_TAPE,    # Zanardi Crash (RESTRICTED 00:09-00:32; 00:00-00:08 49ers)
    "FOX40-0099": FRANCHISE_TUNNEL_TAPE,    # Sacramento Fire vs. Police Charity Hockey
    # Pre-rendered 60fps masters (02A, 04A)
    "FOX40-0701": FRANCHISE_BROLL_BREDS,    # 02A Kings Bibby Powder Blue vs. Pistons
    "FOX40-0669": FRANCHISE_RAW_FEED,       # 04A Steve Mariucci Press Conf
    # Wave 1 Tier 2/3
    "FOX40-0095": FRANCHISE_RAW_FEED,       # DONNA (Wave 1 MTV_03)
    "FOX40-0634": FRANCHISE_TUNNEL_TAPE,    # DODGERS (Wave 1 MTV_05)
}


def _infer_target_franchise(item: dict[str, Any]) -> str:
    cid = item["id"]
    if cid in DEFAULT_FRANCHISE_OVERRIDES:
        return DEFAULT_FRANCHISE_OVERRIDES[cid]
    vault = item.get("curated_vault", "")
    title_lower = item.get("title", "").lower()
    if vault == "Vault_02_Sports_Legends_and_Nostalgia":
        if any(k in title_lower for k in ("jordan", "sneaker", "throwback", "uniform", "fan fest")):
            return FRANCHISE_BROLL_BREDS
        return FRANCHISE_TUNNEL_TAPE
    if vault == "Vault_05_Station_History_Bloopers_and_Retro_TV":
        return FRANCHISE_RAW_FEED
    return CHANNEL_CASE_FILES


def reconcile_ledger(
    master_catalog_path: Path = MASTER_CATALOG_PATH,
    wave1_manifest_path: Path = WAVE1_MANIFEST_PATH,
) -> dict[str, Any]:
    """
    Builds a fresh production-status ledger reconciled against master_catalog.json
    and launch_wave1_manifest.json with zero unmatched IDs.
    """
    catalog_items: list[dict[str, Any]] = json.loads(
        master_catalog_path.read_text(encoding="utf-8")
    )
    by_id: dict[str, dict[str, Any]] = {it["id"]: it for it in catalog_items}

    wave1_manifest: list[dict[str, Any]] = json.loads(
        wave1_manifest_path.read_text(encoding="utf-8")
    )

    # Track Wave 1 reconciliation
    wave1_catalog_map: dict[str, list[dict[str, Any]]] = {}
    unmatched_wave1_ids: list[str] = []
    for item in wave1_manifest:
        did = item.get("id", "")
        mapping = WAVE1_DELIVERABLE_MAP.get(did)
        if not mapping:
            unmatched_wave1_ids.append(did)
            continue
        for cid in mapping["catalog_ids"]:
            if cid not in by_id:
                unmatched_wave1_ids.append(f"{did}:{cid}")
                continue
            wave1_catalog_map.setdefault(cid, []).append(
                {
                    "deliverable_id": did,
                    "title": item.get("title", ""),
                    "channel": mapping["channel"],
                    "franchise": mapping["franchise"],
                    "mp4_drive_id": mapping["mp4_drive_id"],
                    "yt_thumb_drive_id": mapping["yt_thumb_drive_id"],
                    "vert_cover_drive_id": mapping["vert_cover_drive_id"],
                }
            )

    entries: dict[str, dict[str, Any]] = {}

    def _should_include(it: dict[str, Any]) -> bool:
        cid = it["id"]
        vault = it.get("curated_vault", "")
        tier = it.get("tier", "")
        if vault in DEADSTOCK_VAULTS and ("Tier 1" in tier or "Tier 2" in tier):
            return True
        if cid in PRE_RENDERED_BY_CATALOG_ID:
            return True
        if cid in wave1_catalog_map:
            return True
        if is_quarantined_silent_minors_reel(it.get("drive_name", "")):
            return True
        return False

    for it in catalog_items:
        if not _should_include(it):
            continue

        cid = it["id"]
        vault = it.get("curated_vault", "")
        tier = it.get("tier", "")
        drive_name = it.get("drive_name", "")
        pre_master = PRE_RENDERED_BY_CATALOG_ID.get(cid)
        w1_deliverables = wave1_catalog_map.get(cid, [])

        deadstock_eligible = (
            vault in DEADSTOCK_VAULTS and ("Tier 1" in tier or "Tier 2" in tier)
        ) or (pre_master is not None)

        # Determine initial status & restriction metadata
        status = STATUS_UNPRODUCED
        restriction_reason: str | None = None
        blocked_ranges: list[list[float]] = []
        clean_salvage_ranges: list[list[float]] = []
        wave_assigned: int | None = None
        produced_drive_ids: list[str] = []
        deliverable_ids: list[str] = []

        if w1_deliverables:
            status = STATUS_PRODUCED
            wave_assigned = 1
            for d in w1_deliverables:
                deliverable_ids.append(d["deliverable_id"])
                for key in ("mp4_drive_id", "yt_thumb_drive_id", "vert_cover_drive_id"):
                    if d.get(key) and d[key] not in produced_drive_ids:
                        produced_drive_ids.append(d[key])
            # If produced by Unaired Case Files (e.g. FOX40-0058 TERI -> UCF_02), reflect channel
            channel = w1_deliverables[0]["channel"]
            target_franchise = w1_deliverables[0]["franchise"]
        else:
            channel = CHANNEL_DEADSTOCK if deadstock_eligible else CHANNEL_CASE_FILES
            target_franchise = _infer_target_franchise(it)

        if cid == ZANARDI_CATALOG_ID:
            status = STATUS_RESTRICTED
            restriction_reason = (
                "00:09-00:32 is ESPN broadcast footage of Alex Zanardi's graphic 2001 CART crash "
                "(copyright + graphic injury policy block). Only 00:00-00:08 (SF 49ers) is clean."
            )
            blocked_ranges = [[ZANARDI_BLOCKED_START_SEC, ZANARDI_BLOCKED_END_SEC]]
            clean_salvage_ranges = [[0.0, 8.0]]
        elif cid == KRISTINA_CATALOG_ID:
            status = STATUS_RESTRICTED
            restriction_reason = (
                "Severe Betacam SP tape crease, horizontal grey bars, and dead-air across >60% of reel."
            )
            blocked_ranges = [[0.0, 204.7]]
        elif cid == KRISTINA2_CATALOG_ID:
            status = STATUS_RESTRICTED
            restriction_reason = (
                "Severe Betacam SP tape crease across >60% of reel; only 00:50-01:05 Raley Field standup is clean."
            )
            blocked_ranges = [[0.0, KRISTINA2_CLEAN_START_SEC], [KRISTINA2_CLEAN_END_SEC, 86.92]]
            clean_salvage_ranges = [[KRISTINA2_CLEAN_START_SEC, KRISTINA2_CLEAN_END_SEC]]
        elif is_quarantined_silent_minors_reel(drive_name):
            status = STATUS_RESTRICTED
            deadstock_eligible = False
            restriction_reason = (
                "Quarantined silent (-87.3 dB) minors gym B-roll (FOX40_LIBRARIES__748_9725 to 748_9739)."
            )

        entry: dict[str, Any] = {
            "catalog_id": cid,
            "title": it.get("title", ""),
            "drive_id": it.get("drive_id", ""),
            "drive_name": drive_name,
            "curated_vault": vault,
            "tier": tier,
            "rank": it.get("rank"),
            "composite_score": it.get("composite_score"),
            "format": it.get("format", ""),
            "size_display": it.get("size_display", ""),
            "channel": channel,
            "target_franchise": target_franchise,
            "deadstock_eligible": deadstock_eligible,
            "status": status,
            "wave_assigned": wave_assigned,
            "deliverable_ids": deliverable_ids,
            "produced_drive_ids": produced_drive_ids,
            "pre_rendered_master": pre_master,
            "restriction_reason": restriction_reason,
            "blocked_ranges": blocked_ranges,
            "clean_salvage_ranges": clean_salvage_ranges,
        }
        entries[cid] = entry

    # Compute reconciliation summary metrics
    v2_v5_t1 = [
        e for e in entries.values()
        if e["curated_vault"] in DEADSTOCK_VAULTS and "Tier 1" in e["tier"]
    ]
    v2_v5_t2 = [
        e for e in entries.values()
        if e["curated_vault"] in DEADSTOCK_VAULTS and "Tier 2" in e["tier"]
    ]

    ledger = {
        "schema_version": "1.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "reconciliation": {
            "wave1_manifest_count": len(wave1_manifest),
            "wave1_unmatched_ids": unmatched_wave1_ids,
            "vault_02_05_tier1_total": len(v2_v5_t1),
            "vault_02_05_tier1_produced": sum(1 for e in v2_v5_t1 if e["status"] == STATUS_PRODUCED),
            "vault_02_05_tier1_unproduced": sum(1 for e in v2_v5_t1 if e["status"] == STATUS_UNPRODUCED),
            "vault_02_05_tier2_total": len(v2_v5_t2),
            "vault_02_05_tier2_produced": sum(1 for e in v2_v5_t2 if e["status"] == STATUS_PRODUCED),
            "vault_02_05_tier2_unproduced": sum(1 for e in v2_v5_t2 if e["status"] == STATUS_UNPRODUCED),
            "vault_02_05_tier2_restricted": sum(1 for e in v2_v5_t2 if e["status"] == STATUS_RESTRICTED),
            "pre_rendered_60fps_masters_total": len(PRE_RENDERED_BY_CATALOG_ID),
        },
        "entries": dict(sorted(entries.items())),
    }
    return ledger


def save_ledger(ledger: dict[str, Any], path: Path = LEDGER_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")
    return path


def load_ledger(path: Path = LEDGER_PATH) -> dict[str, Any]:
    if not path.exists():
        ledger = reconcile_ledger()
        save_ledger(ledger, path)
        return ledger
    return json.loads(path.read_text(encoding="utf-8"))


def complete_wave_in_ledger(
    ledger: dict[str, Any],
    wave_plan: dict[str, Any],
    produced_drive_id_map: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    """
    Marks all catalog IDs consumed by wave_plan as PRODUCED in the ledger,
    recording deliverable IDs, wave number, and any produced Drive IDs.
    """
    wave_num = int(wave_plan["wave"])
    entries = ledger["entries"]
    produced_drive_id_map = produced_drive_id_map or {}

    for job in wave_plan.get("deliverables", []):
        did = job["deliverable_id"]
        job_drive_ids = produced_drive_id_map.get(did, [])
        for seg in job.get("segments", []):
            cid = seg["catalog_id"]
            if cid not in entries:
                continue
            entry = entries[cid]
            if entry["status"] != STATUS_RESTRICTED:
                entry["status"] = STATUS_PRODUCED
            entry["wave_assigned"] = wave_num
            if did not in entry["deliverable_ids"]:
                entry["deliverable_ids"].append(did)
            for drv_id in job_drive_ids:
                if drv_id not in entry["produced_drive_ids"]:
                    entry["produced_drive_ids"].append(drv_id)

    # Refresh summary counts
    v2_v5_t1 = [
        e for e in entries.values()
        if e["curated_vault"] in DEADSTOCK_VAULTS and "Tier 1" in e["tier"]
    ]
    v2_v5_t2 = [
        e for e in entries.values()
        if e["curated_vault"] in DEADSTOCK_VAULTS and "Tier 2" in e["tier"]
    ]
    rec = ledger.setdefault("reconciliation", {})
    rec["vault_02_05_tier1_produced"] = sum(1 for e in v2_v5_t1 if e["status"] == STATUS_PRODUCED)
    rec["vault_02_05_tier1_unproduced"] = sum(1 for e in v2_v5_t1 if e["status"] == STATUS_UNPRODUCED)
    rec["vault_02_05_tier2_produced"] = sum(1 for e in v2_v5_t2 if e["status"] == STATUS_PRODUCED)
    rec["vault_02_05_tier2_unproduced"] = sum(1 for e in v2_v5_t2 if e["status"] == STATUS_UNPRODUCED)
    rec["vault_02_05_tier2_queued"] = sum(1 for e in v2_v5_t2 if e["status"] == STATUS_QUEUED)
    ledger["updated_at"] = datetime.now(timezone.utc).isoformat()
    return ledger
