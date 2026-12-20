#!/usr/bin/env python3
"""
drive_id-keyed validator for the FOX40 Broadcast Archive catalog.

Enforces five automated integrity checks:
1. Every Tier 1 rank maps only to approved drive_id entries from the verified
   significance ranking (docs/08_vault_significance_ranking.md).
2. No two rows with different orig_path folders share a Tier 1 rank unless
   explicitly listed as a multi-reel set.
3. No Tier 1 or Tier 2 row has size_bytes below 100 KB or an orig_path inside
   FINAL CUT BACKUP GRAVEYARD.
4. No row description cites a file size in GB that contradicts size_display by
   more than 20%.
5. The parsed ARCHIVE_DATA JSON in catalog/MASTER_CATALOG.html equals
   catalog/master_catalog.json (and the initial Crown Jewel count matches).
"""

from __future__ import annotations

import argparse
import json
import posixpath
import re
import sys
from pathlib import Path
from typing import Any

TIER_1 = "Tier 1: Crown Jewels"
TIER_2 = "Tier 2: High Significance"
MIN_TIER_1_2_BYTES = 100 * 1024  # 100 KB
GRAVEYARD_MARKER = "FINAL CUT BACKUP GRAVEYARD"
GB_TOLERANCE = 0.20

# Approved Tier 1 rank -> set of verified Google Drive IDs
# Grounded in docs/08_vault_significance_ranking.md (Ranks 1-12)
APPROVED_TIER1_RANK_DRIVE_IDS: dict[int, set[str]] = {
    1: {"1cP1pOqrVx2fpuBKWd0y1hfJtR8tgvPR-"},  # FOR AMY_2/Untitled 06.mov (Dugard)
    2: {  # Dorothea Puente 7-reel master vault (PUENTE1-7)
        "11mptqIMSj8KcZdp_3SFtY-2ZtOkaEb8i",
        "1tMegfFysxSaYBPOuP-OYJ6P_kfZvepq_",
        "1Gjtc4Vy0sb5tKWnSSaNzvelmAS_PEBLv",
        "1zuMlwYPVTTeeQ3y6EP40IKeZQGwWnmyD",
        "10T08RUfxWMBfV18ydgcpwZTjpd4V4F9O",
        "1zu-FORy5r8GMGjCJXIZm3XUrKM31Bwb5",
        "10q8ZAASZwM2CzFDXqoCjoo4QVPR68UEf",
    },
    3: {"1WNCd--jqt1A4xHBZdQp--F2OW3T3uuGU"},  # FOR AMY_2/Untitled 02.mov (Oscar Grant / Zodiac)
    4: {"1sj9MxQoXPOoAbxK7QTtIg8rPVlCmXrjS"},  # FOR KATIE/NOR CAL RAPIST.mov
    5: {"1-cuJvcvm5Jq5gPFk-thFAHeAD-068cRX"},  # FOR KATIE/MARIO GARCIA.mov
    6: {"1bBHLUU0QnRcwxtIFvFLHEJr58zW-0HF4"},  # FOR AMY_2/Untitled 03.mov (Michael Jordan 1989)
    7: {  # 2018 Camp Fire Paradise 7-reel drone set (DJI_0007-0013)
        "1wpjlK0c86REEG2ESohmgC-fIy7BWRUat",
        "1V79zsjrdJl2BCiLNAeoQaIYIzGqW7AO5",
        "1NlFJDslffHq8szGOYF-rJKP0awNeGd97",
        "1aFxKbEho1Q2iZkbIdMtSO4kHoWdKu8kS",
        "1TCdyECoROB2yjNUgYuNXduvo71YG2Fcl",
        "1M1RGpWo7wMpLCg1bFvmZPpo-otnT7vZ8",
        "14ao2wAJtb4NX55FqmNvF8OynO3CDdHET",
    },
    8: {"1Uzg5Olv1n36v3GBn5z5-fDuDg5XMTGbv"},  # FOR KATIE/CURTIS DEAN ANDERSON.mov
    9: {  # FOX 40 Newsroom Uncut Bloopers 3-reel vault (BLOOPER1-3)
        "1_lCA24WFToBkaM8OHIC9y_N8_Z1_bRrh",
        "1g_nzRBU5rPKW4fxXAq5enn7AcJEcUHud",
        "1oZA_GrAS169hvffUYnuQa5ccHLl3frwQ",
    },
    10: {"1rLgfQk9VuVzN6qYHrAzs9tWhkKy9qW-p"},  # FOR AMY_2/Untitled 04.mov (Kings Coaching Legends)
    11: {"1q5sBG3EPAq7LPCitDoSoDPdsNkYaxNYh"},  # FOR KATIE/KINGS 2002.mov
    12: {"1lob1KkNCXPYUimcM2MKU30_gYMZI-sAY"},  # FOR AMY_2/NIKE MALL RIOT.mov
}

# Tier 1 ranks explicitly authorized as multi-reel sets
APPROVED_MULTI_REEL_RANKS: set[int] = {2, 7, 9}

SIZE_DISPLAY_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(TB|GB|MB|KB|B)\s*$", re.IGNORECASE)
DESC_GB_RE = re.compile(r"(?<!\w)(\d+(?:\.\d+)?)\s*GB\b", re.IGNORECASE)
ARCHIVE_DATA_RE = re.compile(r"const\s+ARCHIVE_DATA\s*=\s*(\[.*?\])\s*;", re.DOTALL)
CROWN_STAT_RE = re.compile(r'id="stat-crown-jewels"[^>]*>\s*(\d+)\s*<')


def parse_size_display_gb(size_display: str) -> float | None:
    """Convert a human-readable size_display string (e.g. '227.04 MB') to GiB."""
    match = SIZE_DISPLAY_RE.match(size_display or "")
    if not match:
        return None
    value = float(match.group(1))
    unit = match.group(2).upper()
    multipliers = {
        "TB": 1024.0,
        "GB": 1.0,
        "MB": 1.0 / 1024.0,
        "KB": 1.0 / (1024.0 ** 2),
        "B": 1.0 / (1024.0 ** 3),
    }
    return value * multipliers[unit]


def check_tier1_approved_drive_ids(catalog: list[dict[str, Any]]) -> list[str]:
    """Check 1: Every Tier 1 rank maps only to approved drive_id entries."""
    errors: list[str] = []
    for row in catalog:
        if row.get("tier") != TIER_1:
            continue
        rid = row.get("id", "<missing-id>")
        rank = row.get("rank")
        drive_id = row.get("drive_id")
        if not isinstance(rank, int) or rank not in APPROVED_TIER1_RANK_DRIVE_IDS:
            errors.append(
                f"[Check 1] {rid} ({drive_id}) is in {TIER_1} with unapproved rank={rank!r}"
            )
            continue
        if drive_id not in APPROVED_TIER1_RANK_DRIVE_IDS[rank]:
            errors.append(
                f"[Check 1] {rid} has unapproved drive_id={drive_id!r} for Tier 1 rank {rank} "
                f"(orig_path={row.get('orig_path')!r})"
            )
    return errors


def check_tier1_rank_folder_collisions(catalog: list[dict[str, Any]]) -> list[str]:
    """Check 2: No two rows with different orig_path folders share a Tier 1 rank
    unless explicitly listed as a multi-reel set."""
    errors: list[str] = []
    rows_by_rank: dict[int, list[dict[str, Any]]] = {}
    for row in catalog:
        if row.get("tier") == TIER_1 and isinstance(row.get("rank"), int):
            rows_by_rank.setdefault(row["rank"], []).append(row)

    for rank, rows in sorted(rows_by_rank.items()):
        if len(rows) <= 1 or rank in APPROVED_MULTI_REEL_RANKS:
            continue
        folders = {
            posixpath.dirname((r.get("orig_path") or "").replace("\\", "/"))
            for r in rows
        }
        if len(folders) > 1:
            ids = ", ".join(r.get("id", "?") for r in rows)
            errors.append(
                f"[Check 2] Tier 1 rank {rank} is shared across different orig_path folders "
                f"{sorted(folders)} by rows [{ids}] (not an approved multi-reel set)"
            )
    return errors


def check_tier1_tier2_stubs_and_graveyard(catalog: list[dict[str, Any]]) -> list[str]:
    """Check 3: No Tier 1 or Tier 2 row has size_bytes < 100 KB or orig_path inside
    FINAL CUT BACKUP GRAVEYARD."""
    errors: list[str] = []
    for row in catalog:
        tier = row.get("tier")
        if tier not in (TIER_1, TIER_2):
            continue
        rid = row.get("id", "<missing-id>")
        size_bytes = row.get("size_bytes")
        orig_path = row.get("orig_path") or ""
        if not isinstance(size_bytes, int) or size_bytes < MIN_TIER_1_2_BYTES:
            errors.append(
                f"[Check 3] {rid} ({tier}) has size_bytes={size_bytes!r} below "
                f"{MIN_TIER_1_2_BYTES} bytes (100 KB)"
            )
        if GRAVEYARD_MARKER.lower() in orig_path.lower():
            errors.append(
                f"[Check 3] {rid} ({tier}) resides inside {GRAVEYARD_MARKER}: {orig_path!r}"
            )
    return errors


def check_description_gb_consistency(catalog: list[dict[str, Any]]) -> list[str]:
    """Check 4: No row description cites a file size in GB that contradicts
    size_display by more than 20%."""
    errors: list[str] = []
    for row in catalog:
        desc = row.get("description") or ""
        matches = DESC_GB_RE.findall(desc)
        if not matches:
            continue
        rid = row.get("id", "<missing-id>")
        size_display = row.get("size_display") or ""
        actual_gb = parse_size_display_gb(size_display)
        if actual_gb is None or actual_gb <= 0:
            errors.append(
                f"[Check 4] {rid} cites GB in description but has unparseable/zero "
                f"size_display={size_display!r}"
            )
            continue
        for raw_gb in matches:
            cited_gb = float(raw_gb)
            rel_diff = abs(cited_gb - actual_gb) / actual_gb
            if rel_diff > GB_TOLERANCE:
                errors.append(
                    f"[Check 4] {rid} description cites {cited_gb} GB which contradicts "
                    f"size_display={size_display!r} ({actual_gb:.4f} GB, {rel_diff * 100:.1f}% diff)"
                )
    return errors


def check_html_sync(catalog: list[dict[str, Any]], html_text: str) -> list[str]:
    """Check 5: Parsed ARCHIVE_DATA JSON in MASTER_CATALOG.html equals master_catalog.json."""
    errors: list[str] = []
    match = ARCHIVE_DATA_RE.search(html_text)
    if not match:
        return ["[Check 5] Could not locate 'const ARCHIVE_DATA = [...];' in MASTER_CATALOG.html"]
    try:
        html_data = json.loads(match.group(1))
    except json.JSONDecodeError as exc:
        return [f"[Check 5] Failed to parse ARCHIVE_DATA JSON in MASTER_CATALOG.html: {exc}"]

    if html_data != catalog:
        errors.append(
            f"[Check 5] ARCHIVE_DATA in MASTER_CATALOG.html does not match master_catalog.json "
            f"(html_len={len(html_data)}, json_len={len(catalog)})"
        )

    expected_crown = sum(1 for r in catalog if r.get("tier") == TIER_1)
    stat_match = CROWN_STAT_RE.search(html_text)
    if not stat_match:
        errors.append("[Check 5] Could not locate stat-crown-jewels element in MASTER_CATALOG.html")
    else:
        html_crown = int(stat_match.group(1))
        if html_crown != expected_crown:
            errors.append(
                f"[Check 5] stat-crown-jewels in MASTER_CATALOG.html is {html_crown}, "
                f"expected {expected_crown}"
            )
    return errors


def validate_all(catalog_path: Path, html_path: Path) -> list[str]:
    """Run all 5 catalog validation checks and return a list of error strings."""
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    html_text = html_path.read_text(encoding="utf-8")

    errors: list[str] = []
    errors.extend(check_tier1_approved_drive_ids(catalog))
    errors.extend(check_tier1_rank_folder_collisions(catalog))
    errors.extend(check_tier1_tier2_stubs_and_graveyard(catalog))
    errors.extend(check_description_gb_consistency(catalog))
    errors.extend(check_html_sync(catalog, html_text))
    return errors


def main(argv: list[str] | None = None) -> int:
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Validate FOX40 catalog integrity by drive_id.")
    parser.add_argument(
        "--catalog",
        type=Path,
        default=repo_root / "catalog" / "master_catalog.json",
        help="Path to master_catalog.json",
    )
    parser.add_argument(
        "--html",
        type=Path,
        default=repo_root / "catalog" / "MASTER_CATALOG.html",
        help="Path to MASTER_CATALOG.html",
    )
    args = parser.parse_args(argv)

    errors = validate_all(args.catalog, args.html)
    if errors:
        print(f"CATALOG VALIDATION FAILED ({len(errors)} error(s)):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(
        f"CATALOG VALIDATION PASSED: {args.catalog.name} and {args.html.name} "
        "passed all 5 drive_id integrity checks."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
