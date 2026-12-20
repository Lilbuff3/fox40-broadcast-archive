"""
Safety, copyright, damaged-tape, blooper-clip, and tier-priority policy layer.

Enforces rules from:
- docs/02_complete_103_vault_visual_audit.md:L39-L46
- AGENTS.md:L55-L56
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .constants import (
    BLOOPER_CATALOG_IDS,
    BLOOPER_SHORT_MAX_SEC,
    BLOOPER_SHORT_MIN_SEC,
    FORMAT_HORIZONTAL,
    FORMAT_SHORT,
    PRE_RENDERED_BY_CATALOG_ID,
    QUARANTINED_748_RANGE,
    STATUS_PRODUCED,
    STATUS_RESTRICTED,
)

# Policy constants from 103-reel visual audit
ZANARDI_CATALOG_ID = "FOX40-0098"
ZANARDI_BLOCKED_START_SEC = 9.0   # 00:09
ZANARDI_BLOCKED_END_SEC = 32.0    # 00:32

KRISTINA_CATALOG_ID = "FOX40-0096"   # FOR_AMY_2__KRISTINA_7037725.mov (damaged >60%, no clean window)
KRISTINA2_CATALOG_ID = "FOX40-0097"  # FOR_AMY_2__KRISTINA2_7037729.mov (only 00:50-01:05 clean)
KRISTINA2_CLEAN_START_SEC = 50.0
KRISTINA2_CLEAN_END_SEC = 65.0

# Non-blooper NBA sports clip embedded inside BLOOPER1.mov (18:28-21:06)
BLOOPER1_NBA_START_SEC = 1108.0  # 18:28
BLOOPER1_NBA_END_SEC = 1266.0    # 21:06

# Raw multi-minute blooper upload threshold (seconds)
RAW_BLOOPER_MAX_SEGMENT_SEC = 180.0  # Raw 22-minute uploads (or >3m uncut blooper dumps) blocked

_LIB_748_RE = re.compile(r"748_(\d{4})")


@dataclass
class PolicyViolation:
    code: str
    catalog_id: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "catalog_id": self.catalog_id,
            "message": self.message,
        }


def is_quarantined_silent_minors_reel(drive_name: str) -> bool:
    """Returns True for FOX40_LIBRARIES__748_9725 through 748_9739."""
    if not drive_name:
        return False
    m = _LIB_748_RE.search(drive_name)
    if not m:
        return False
    return int(m.group(1)) in QUARANTINED_748_RANGE


def _ranges_overlap(a_start: float, a_end: float, b_start: float, b_end: float) -> bool:
    """Returns True if [a_start, a_end] overlaps [b_start, b_end] (inclusive at boundary if strictly intersecting or touching inside)."""
    return a_start < b_end and a_end > b_start


def is_blooper1_nba_clip(catalog_id: str, start_sec: float, end_sec: float) -> bool:
    """Returns True if the segment is strictly within the 18:28-21:06 Sprewell vs. Richmond NBA tape inside BLOOPER1."""
    return (
        catalog_id == "FOX40-0026"
        and start_sec >= BLOOPER1_NBA_START_SEC
        and end_sec <= BLOOPER1_NBA_END_SEC
    )


def validate_segment_policy(
    catalog_id: str,
    start_sec: float,
    end_sec: float,
    format_type: str = FORMAT_SHORT,
    drive_name: str = "",
    is_blooper: bool | None = None,
) -> list[PolicyViolation]:
    """
    Validates a single source segment against all safety, copyright, damaged-tape,
    and blooper-duration policies.
    """
    violations: list[PolicyViolation] = []
    duration = float(end_sec) - float(start_sec)

    if duration <= 0:
        violations.append(
            PolicyViolation(
                code="INVALID_SEGMENT_RANGE",
                catalog_id=catalog_id,
                message=f"Segment end ({end_sec}s) must be greater than start ({start_sec}s).",
            )
        )
        return violations

    # 1. Quarantined silent minors reels (FOX40_LIBRARIES__748_9725..748_9739)
    if is_quarantined_silent_minors_reel(drive_name):
        violations.append(
            PolicyViolation(
                code="QUARANTINED_SILENT_MINORS",
                catalog_id=catalog_id,
                message=f"Reel {drive_name} is quarantined (silent minors gym B-roll, 748_9725-748_9739).",
            )
        )

    # 2. FOX40-0098 Zanardi Crash copyright & graphic injury block (00:09-00:32)
    if catalog_id == ZANARDI_CATALOG_ID or "zanardi" in drive_name.lower():
        if _ranges_overlap(start_sec, end_sec, ZANARDI_BLOCKED_START_SEC, ZANARDI_BLOCKED_END_SEC) or (
            start_sec == ZANARDI_BLOCKED_START_SEC or end_sec == ZANARDI_BLOCKED_END_SEC
        ):
            violations.append(
                PolicyViolation(
                    code="ZANARDI_CRASH_BLOCKED",
                    catalog_id=catalog_id,
                    message=(
                        f"Segment {start_sec:.1f}s-{end_sec:.1f}s overlaps blocked 00:09-00:32 "
                        f"ESPN/graphic-injury window on FOX40-0098 (Zanardi Crash.mov)."
                    ),
                )
            )

    # 3. Damaged Betacam SP tape creases in KRISTINA (FOX40-0096) and KRISTINA2 (FOX40-0097)
    if catalog_id == KRISTINA_CATALOG_ID:
        violations.append(
            PolicyViolation(
                code="DAMAGED_TAPE_KRISTINA",
                catalog_id=catalog_id,
                message="FOX40-0096 (KRISTINA) is blocked due to severe Betacam SP tape crease and dead-air damage.",
            )
        )
    elif catalog_id == KRISTINA2_CATALOG_ID:
        if start_sec < KRISTINA2_CLEAN_START_SEC or end_sec > KRISTINA2_CLEAN_END_SEC:
            violations.append(
                PolicyViolation(
                    code="DAMAGED_TAPE_KRISTINA2",
                    catalog_id=catalog_id,
                    message=(
                        f"Segment {start_sec:.1f}s-{end_sec:.1f}s on FOX40-0097 (KRISTINA2) falls outside "
                        f"the only clean salvage window (00:50-01:05 / 50.0s-65.0s)."
                    ),
                )
            )

    # 4. Blooper reel rules (BLOOPER1-3)
    in_blooper_reel = catalog_id in BLOOPER_CATALOG_IDS
    nba_exception = is_blooper1_nba_clip(catalog_id, start_sec, end_sec)
    effective_is_blooper = (in_blooper_reel and not nba_exception) if is_blooper is None else bool(is_blooper)

    if in_blooper_reel and duration > RAW_BLOOPER_MAX_SEGMENT_SEC:
        violations.append(
            PolicyViolation(
                code="RAW_MULTI_MINUTE_BLOOPER_BLOCKED",
                catalog_id=catalog_id,
                message=(
                    f"Raw multi-minute blooper upload ({duration:.1f}s) from {catalog_id} is blocked; "
                    f"extract curated 15-45s clean outtakes instead."
                ),
            )
        )

    if effective_is_blooper:
        if format_type == FORMAT_SHORT:
            if duration > BLOOPER_SHORT_MAX_SEC:
                violations.append(
                    PolicyViolation(
                        code="BLOOPER_SHORT_TOO_LONG",
                        catalog_id=catalog_id,
                        message=(
                            f"Blooper Short segment ({duration:.1f}s) exceeds maximum {BLOOPER_SHORT_MAX_SEC:.0f}s "
                            f"limit for Shorts mode."
                        ),
                    )
                )
            elif duration < BLOOPER_SHORT_MIN_SEC:
                violations.append(
                    PolicyViolation(
                        code="BLOOPER_SHORT_TOO_SHORT",
                        catalog_id=catalog_id,
                        message=(
                            f"Blooper Short segment ({duration:.1f}s) is shorter than minimum "
                            f"{BLOOPER_SHORT_MIN_SEC:.0f}s clip rule."
                        ),
                    )
                )
        elif format_type == FORMAT_HORIZONTAL and duration > BLOOPER_SHORT_MAX_SEC:
            violations.append(
                PolicyViolation(
                    code="BLOOPER_COMPILATION_CLIP_TOO_LONG",
                    catalog_id=catalog_id,
                    message=(
                        f"Individual blooper clip ({duration:.1f}s) in horizontal compilation exceeds "
                        f"45s clean-cut guardrail; stitch multiple 15-45s clips instead."
                    ),
                )
            )

    return violations


def has_qualifying_tier1_or_tier2_remaining(ledger: dict[str, Any]) -> bool:
    """
    Returns True if any qualifying (non-PRODUCED, non-RESTRICTED) Tier 1 or Tier 2
    Deadstock reel remains in the ledger.
    """
    entries = ledger.get("entries", {})
    for entry in entries.values():
        tier = str(entry.get("tier", ""))
        status = entry.get("status")
        if ("Tier 1" in tier or "Tier 2" in tier) and entry.get("deadstock_eligible", False):
            if status not in (STATUS_PRODUCED, STATUS_RESTRICTED):
                return True
    return False


def validate_reel_selection(
    catalog_id: str,
    ledger: dict[str, Any],
    allow_pre_rendered_master: bool = True,
) -> list[PolicyViolation]:
    """
    Validates whether a catalog_id is eligible for selection in a release wave:
    - Rejects RESTRICTED reels (unless handled via explicit clean salvage segment).
    - Rejects Tier 3 reels when qualifying Tier 1 or Tier 2 reels remain
      (registered pre-rendered 60fps masters 02A/04A are prioritized ahead of Tier 1).
    """
    violations: list[PolicyViolation] = []
    entries = ledger.get("entries", {})
    entry = entries.get(catalog_id)

    if entry is None:
        violations.append(
            PolicyViolation(
                code="UNKNOWN_CATALOG_ID",
                catalog_id=catalog_id,
                message=f"Catalog ID {catalog_id} not found in production status ledger.",
            )
        )
        return violations

    if entry.get("status") == STATUS_RESTRICTED:
        violations.append(
            PolicyViolation(
                code="RESTRICTED_REEL_SELECTED",
                catalog_id=catalog_id,
                message=f"Reel {catalog_id} is RESTRICTED: {entry.get('restriction_reason', 'Policy quarantine')}.",
            )
        )

    is_pre_rendered = catalog_id in PRE_RENDERED_BY_CATALOG_ID and allow_pre_rendered_master
    tier = str(entry.get("tier", ""))
    if "Tier 3" in tier and not is_pre_rendered:
        if has_qualifying_tier1_or_tier2_remaining(ledger):
            violations.append(
                PolicyViolation(
                    code="TIER3_BLOCKED_WHILE_HIGHER_TIERS_REMAIN",
                    catalog_id=catalog_id,
                    message=(
                        f"Tier 3 reel {catalog_id} ({entry.get('drive_name', '')}) cannot be selected "
                        f"while qualifying Tier 1 or Tier 2 Deadstock reels remain unproduced."
                    ),
                )
            )

    return violations


def validate_plan_policies(plan: dict[str, Any], ledger: dict[str, Any]) -> list[PolicyViolation]:
    """Runs all policy checks across every deliverable and segment in a wave plan."""
    violations: list[PolicyViolation] = []
    for job in plan.get("deliverables", []):
        fmt = job.get("format", FORMAT_SHORT)
        for seg in job.get("segments", []):
            cid = seg.get("catalog_id", "")
            drive_name = seg.get("drive_name", "")
            if not drive_name and cid in ledger.get("entries", {}):
                drive_name = ledger["entries"][cid].get("drive_name", "")

            # Check segment-level safety & duration rules
            violations.extend(
                validate_segment_policy(
                    catalog_id=cid,
                    start_sec=float(seg.get("start_sec", 0.0)),
                    end_sec=float(seg.get("end_sec", 0.0)),
                    format_type=fmt,
                    drive_name=drive_name,
                    is_blooper=seg.get("is_blooper"),
                )
            )

            # Check reel-level tier & restriction rules
            # (Allow explicit clean salvage segments on partially restricted reels if segment policy passed)
            entry = ledger.get("entries", {}).get(cid)
            is_clean_salvage = (
                entry is not None
                and entry.get("status") == STATUS_RESTRICTED
                and bool(entry.get("clean_salvage_ranges"))
            )
            if not is_clean_salvage:
                violations.extend(validate_reel_selection(cid, ledger))

    return violations
