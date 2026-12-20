"""
Quota-driven Wave 2+ Deadstock Tapes planning, validation, FFmpeg command
generation, and manifest emission for the FOX40 Broadcast Archive.
"""

from __future__ import annotations

import json
import pathlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_CATALOG_PATH = REPO_ROOT / "catalog" / "master_catalog.json"
DEFAULT_WAVE1_MANIFEST_PATH = REPO_ROOT / "catalog" / "launch_wave1_manifest.json"
DEFAULT_WAVE2_CONFIG_PATH = REPO_ROOT / "catalog" / "launch_wave2_config.json"
DEFAULT_WAVE2_MANIFEST_PATH = REPO_ROOT / "catalog" / "launch_wave2_manifest.json"

CHANNEL_NAME = "Deadstock Tapes"

FRANCHISES: tuple[str, ...] = (
    "B-Roll & Breds",
    "The Tunnel Tape",
    "The Raw Feed",
)

FRANCHISE_SUFFIXES: dict[str, str] = {
    franchise: f"| {franchise}" for franchise in FRANCHISES
}

FRANCHISE_BADGE_TEXT: dict[str, str] = {
    "B-Roll & Breds": "DEADSTOCK TAPES  |  B-ROLL & BREDS",
    "The Tunnel Tape": "DEADSTOCK TAPES  |  THE TUNNEL TAPE",
    "The Raw Feed": "DEADSTOCK TAPES  |  THE RAW FEED",
}

MAX_TITLE_LENGTH = 51  # Strictly < 52 characters per AGENTS.md:L55
MIN_DELIVERABLES_PER_FRANCHISE = 2
WAVE2_MIN_RAW_FEED_SLOTS = 3

DEADSTOCK_VAULTS: frozenset[str] = frozenset(
    {
        "Vault_02_Sports_Legends_and_Nostalgia",
        "Vault_05_Station_History_Bloopers_and_Retro_TV",
    }
)

# Canonical Wave 1 Deadstock Tapes catalog ID & franchise mapping from
# scripts/build_launch_wave1_videos.py:L31-L295 (used when reading legacy
# catalog/launch_wave1_manifest.json which predates catalog_ids fields).
WAVE1_DEADSTOCK_HISTORY: dict[str, dict[str, Any]] = {
    "MTV_01": {
        "franchise": "B-Roll & Breds",
        "catalog_ids": ["FOX40-0014"],
        "drive_source_ids": ["1r_CHsukl4CL50hEl19wlgOzMh31Ko6-_"],
    },
    "MTV_02": {
        "franchise": "The Tunnel Tape",
        "catalog_ids": ["FOX40-0029"],
        "drive_source_ids": ["1q5sBG3EPAq7LPCitDoSoDPdsNkYaxNYh"],
    },
    "MTV_03": {
        "franchise": "The Raw Feed",
        "catalog_ids": ["FOX40-0095"],
        "drive_source_ids": ["1XkgAN8rxcF1fwPU14oPctQ85oRb7ke0b"],
    },
    "MTV_04": {
        "franchise": "B-Roll & Breds",
        "catalog_ids": ["FOX40-0030"],
        "drive_source_ids": ["1lob1KkNCXPYUimcM2MKU30_gYMZI-sAY"],
    },
    "MTV_05": {
        "franchise": "The Tunnel Tape",
        "catalog_ids": ["FOX40-0634"],
        "drive_source_ids": ["1qqMRQaaT-Wu-rB0JDS_6-FBYHK8AxNIy"],
    },
}

# Franchise assignment for all 11 Tier 1 Crown Jewel reels in Vault_02 and Vault_05
# so the Tier 1 priority gate checks unproduced Tier 1 assets per franchise.
TIER1_FRANCHISE_MAP: dict[str, str] = {
    "FOX40-0002": "B-Roll & Breds",   # 2005 Powder Blue Kings vs. Pistons Reel 2
    "FOX40-0014": "B-Roll & Breds",   # 1989 Michael Jordan Courtside (Wave 1)
    "FOX40-0028": "B-Roll & Breds",   # 2005 Powder Blue Kings Warmups
    "FOX40-0030": "B-Roll & Breds",   # 2000 Air Jordan Mall Riot (Wave 1)
    "FOX40-0011": "The Tunnel Tape",  # Kings at 76ers Allen Iverson Reel 1 (03A)
    "FOX40-0015": "The Tunnel Tape",  # Kings at 76ers Allen Iverson Reel 2
    "FOX40-0027": "The Tunnel Tape",  # Kings Coaching Legends 2vuy
    "FOX40-0029": "The Tunnel Tape",  # 2002 WCF Kings vs. Lakers (Wave 1)
    "FOX40-0024": "The Raw Feed",     # BLOOPER2
    "FOX40-0025": "The Raw Feed",     # BLOOPER3
    "FOX40-0026": "The Raw Feed",     # BLOOPER1 (includes 18:28-21:06 NBA clip)
}

# Pre-rendered 60fps 16:9 Drive masters from docs/00_archive_state_and_catalog_audit.md:L275-L312
# and scripts/build_distribution_pack.py:L62-L125.
PRERENDERED_60FPS_MASTERS: dict[str, dict[str, str]] = {
    "02A": {
        "master_code": "02A",
        "catalog_id": "FOX40-0701",
        "franchise": "B-Roll & Breds",
        "drive_id": "16GOdNLSbiB90Xm6qhBobqG7H8nWDbIn7",
        "raw_name": "02A_2004_Kings_Bibby_vs_Pistons_16x9_Master_60fps.mp4",
        "pre_deinterlaced_crop": "crop=1440:1080:240:0",
    },
    "03A": {
        "master_code": "03A",
        "catalog_id": "FOX40-0011",
        "franchise": "The Tunnel Tape",
        "drive_id": "1J09rulWONxIc817tHDlWzuwcNa9p7TJ-",
        "raw_name": "03A_2000s_Kings_vs_76ers_Iverson_16x9_Master_60fps.mp4",
        "pre_deinterlaced_crop": "crop=1440:1080:240:0",
    },
    "04A": {
        "master_code": "04A",
        "catalog_id": "FOX40-0669",
        "franchise": "The Raw Feed",
        "drive_id": "173vUmZCtQb2q_hf2arrR5eEXxDC96jUm",
        "raw_name": "04A_49ers_Steve_Mariucci_Press_Conf_16x9_Master_60fps.mp4",
        "pre_deinterlaced_crop": "crop=1440:1080:240:0",
    },
}

DEFAULT_PRE_DEINTERLACED_CROP = "crop=1440:1080:240:0"

# Safety & quality guardrails from docs/02_complete_103_vault_visual_audit.md
BLOOPER_CATALOG_IDS: frozenset[str] = frozenset({"FOX40-0024", "FOX40-0025", "FOX40-0026"})
BLOOPER_DRIVE_IDS: frozenset[str] = frozenset(
    {
        "1_lCA24WFToBkaM8OHIC9y_N8_Z1_bRrh",  # BLOOPER2
        "1g_nzRBU5rPKW4fxXAq5enn7AcJEcUHud",  # BLOOPER3
        "1oZA_GrAS169hvffUYnuQa5ccHLl3frwQ",  # BLOOPER1
        "1D13W3aRGLab57dB_SS2u3nV3cN-t7G9t",  # Alternate BLOOPER1 Drive ID in visual audit
    }
)
BLOOPER_MIN_CLIP_SEC = 15.0
BLOOPER_MAX_CLIP_SEC = 45.0

ZANARDI_CATALOG_ID = "FOX40-0098"
ZANARDI_DRIVE_ID = "1UnzmfwKXHscDIRyM880bIfd4z4KnediJ"
ZANARDI_BLOCKED_START_SEC = 9.0   # 00:09
ZANARDI_BLOCKED_END_SEC = 32.0    # 00:32

QUARANTINED_MINORS_RE = re.compile(r"748_97(2[5-9]|3[0-9])", re.IGNORECASE)

# Deadstock Tapes visual styling constants (AGENTS.md:L21-L26)
DEADSTOCK_STYLE: dict[str, Any] = {
    "brand": CHANNEL_NAME,
    "voice": "en-US-GuyNeural",
    "accent_hex": "E2B455",
    "accent_rgb": [226, 180, 85],
    "accent_ass": "&H0055B4E2",
    "sub_hex": "7AA89F",
    "thumb_hook_rgb": [255, 228, 0],
    "thumb_contrast": 1.0,
    "thumb_color": 1.0,
    "thumb_sharpness": 1.0,
}


@dataclass
class ValidationError:
    code: str
    message: str
    deliverable_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "deliverable_id": self.deliverable_id,
            "message": self.message,
        }


@dataclass
class ValidationResult:
    valid: bool
    errors: list[ValidationError] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    franchise_counts: dict[str, int] = field(default_factory=dict)
    cumulative_franchise_counts: dict[str, int] = field(default_factory=dict)
    tier1_produced_in_wave: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "error_count": len(self.errors),
            "errors": [e.to_dict() for e in self.errors],
            "warnings": self.warnings,
            "franchise_counts": self.franchise_counts,
            "cumulative_franchise_counts": self.cumulative_franchise_counts,
            "tier1_produced_in_wave": self.tier1_produced_in_wave,
        }


def parse_timestamp_sec(value: str | int | float) -> float:
    """Parse seconds (float/int) or MM:SS / HH:MM:SS timestamp string into seconds."""
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if ":" not in text:
        return float(text)
    parts = [float(p) for p in text.split(":")]
    if len(parts) == 2:
        return parts[0] * 60.0 + parts[1]
    if len(parts) == 3:
        return parts[0] * 3600.0 + parts[1] * 60.0 + parts[2]
    raise ValueError(f"Unsupported timestamp format: {value!r}")


def load_master_catalog(catalog_path: pathlib.Path | str = DEFAULT_CATALOG_PATH) -> dict[str, dict[str, Any]]:
    """Load catalog/master_catalog.json indexed by catalog ID (e.g. 'FOX40-0027')."""
    path = pathlib.Path(catalog_path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        items = raw.get("assets", raw.get("items", []))
    else:
        items = raw
    return {item["id"]: item for item in items if isinstance(item, dict) and "id" in item}


def _infer_franchise_from_title(title: str) -> str | None:
    for franchise, suffix in FRANCHISE_SUFFIXES.items():
        if title.endswith(suffix):
            return franchise
    return None


def load_prior_wave_coverage(
    manifest_paths: list[pathlib.Path | str] | None = None,
) -> dict[str, Any]:
    """
    Read one or more prior wave manifest JSON files (legacy Wave 1 list format or
    structured Wave 2+ dict format) and return cumulative produced catalog IDs,
    franchise counts, and deliverable IDs.
    """
    if manifest_paths is None:
        manifest_paths = [DEFAULT_WAVE1_MANIFEST_PATH]

    produced_catalog_ids: set[str] = set()
    franchise_counts: dict[str, int] = {f: 0 for f in FRANCHISES}
    deliverable_ids: set[str] = set()

    for mp in manifest_paths:
        path = pathlib.Path(mp)
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))

        if isinstance(data, dict) and "deliverables" in data:
            deliverables = data.get("deliverables", [])
            for item in deliverables:
                did = item.get("id")
                if did:
                    deliverable_ids.add(did)
                franchise = item.get("franchise") or _infer_franchise_from_title(item.get("title", ""))
                if franchise in franchise_counts:
                    franchise_counts[franchise] += 1
                for cid in item.get("catalog_ids", []):
                    produced_catalog_ids.add(cid)
                if item.get("catalog_id"):
                    produced_catalog_ids.add(item["catalog_id"])
            for cid in data.get("produced_catalog_ids", []):
                produced_catalog_ids.add(cid)
        elif isinstance(data, list):
            for item in data:
                did = item.get("id", "")
                title = item.get("title", "")
                franchise = item.get("franchise") or _infer_franchise_from_title(title)
                if franchise not in franchise_counts:
                    # Skip non-Deadstock entries (e.g. Unaired Case Files UCF_01..05)
                    continue
                if did:
                    deliverable_ids.add(did)
                franchise_counts[franchise] += 1
                if item.get("catalog_ids"):
                    produced_catalog_ids.update(item["catalog_ids"])
                elif item.get("catalog_id"):
                    produced_catalog_ids.add(item["catalog_id"])
                elif did in WAVE1_DEADSTOCK_HISTORY:
                    produced_catalog_ids.update(WAVE1_DEADSTOCK_HISTORY[did]["catalog_ids"])

    return {
        "produced_catalog_ids": sorted(produced_catalog_ids),
        "franchise_counts": franchise_counts,
        "deliverable_ids": sorted(deliverable_ids),
    }


def get_tier_number(catalog_entry: dict[str, Any] | None) -> int | None:
    """Extract numeric tier (1, 2, or 3) from a master_catalog.json entry."""
    if not catalog_entry:
        return None
    tier_str = str(catalog_entry.get("tier", ""))
    match = re.search(r"Tier\s*(\d+)", tier_str, re.IGNORECASE)
    return int(match.group(1)) if match else None


def classify_tier1_franchise(catalog_entry: dict[str, Any]) -> str | None:
    """Return the Deadstock franchise for a Tier 1 reel in Vault_02 or Vault_05."""
    cid = catalog_entry.get("id", "")
    if cid in TIER1_FRANCHISE_MAP:
        return TIER1_FRANCHISE_MAP[cid]
    vault = catalog_entry.get("curated_vault", "")
    if vault == "Vault_05_Station_History_Bloopers_and_Retro_TV":
        return "The Raw Feed"
    if vault == "Vault_02_Sports_Legends_and_Nostalgia":
        title_l = catalog_entry.get("title", "").lower()
        if any(k in title_l for k in ("jordan", "sneaker", "powder blue", "throwback")):
            return "B-Roll & Breds"
        return "The Tunnel Tape"
    return None


def _is_blooper_segment(deliverable_catalog_id: str | None, seg: dict[str, Any]) -> bool:
    seg_cid = seg.get("catalog_id") or deliverable_catalog_id
    if seg_cid in BLOOPER_CATALOG_IDS:
        return True
    if seg.get("drive_id") in BLOOPER_DRIVE_IDS:
        return True
    raw_name = str(seg.get("raw_name", "")).lower()
    return "blooper" in raw_name


def _is_zanardi_segment(deliverable_catalog_id: str | None, seg: dict[str, Any]) -> bool:
    seg_cid = seg.get("catalog_id") or deliverable_catalog_id
    if seg_cid == ZANARDI_CATALOG_ID:
        return True
    if seg.get("drive_id") == ZANARDI_DRIVE_ID:
        return True
    raw_name = str(seg.get("raw_name", "")).lower()
    return "zanardi" in raw_name


def _collect_deliverable_catalog_ids(deliverable: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    if deliverable.get("catalog_id"):
        ids.append(deliverable["catalog_id"])
    for cid in deliverable.get("catalog_ids", []):
        if cid and cid not in ids:
            ids.append(cid)
    for seg in deliverable.get("segments", []):
        scid = seg.get("catalog_id")
        if scid and scid not in ids:
            ids.append(scid)
    return ids


def validate_wave_config(
    config: dict[str, Any],
    catalog: dict[str, dict[str, Any]],
    prior_coverage: dict[str, Any] | None = None,
) -> ValidationResult:
    """
    Validate a Deadstock Tapes wave configuration against all schema, franchise
    quota, Tier 1 priority gate, title-length/suffix, and visual-audit safety rules.
    """
    errors: list[ValidationError] = []
    warnings: list[str] = []

    if prior_coverage is None:
        prior_coverage = {
            "produced_catalog_ids": [],
            "franchise_counts": {f: 0 for f in FRANCHISES},
            "deliverable_ids": [],
        }

    wave_number = config.get("wave")
    if not isinstance(wave_number, int) or wave_number < 1:
        errors.append(ValidationError("SCHEMA_WAVE", "Config must declare integer 'wave' >= 1."))

    deliverables = config.get("deliverables")
    if not isinstance(deliverables, list) or not deliverables:
        errors.append(ValidationError("SCHEMA_DELIVERABLES", "Config must contain a non-empty 'deliverables' list."))
        return ValidationResult(valid=False, errors=errors, warnings=warnings)

    franchise_counts: dict[str, int] = {f: 0 for f in FRANCHISES}
    seen_ids: set[str] = set()
    prior_produced: set[str] = set(prior_coverage.get("produced_catalog_ids", []))
    wave_produced_catalog_ids: set[str] = set()

    # Validate deferred Tier 1 declarations
    deferred_tier1_raw = config.get("deferred_tier1", {})
    deferred_tier1: dict[str, str] = {}
    if deferred_tier1_raw is not None:
        if not isinstance(deferred_tier1_raw, dict):
            errors.append(ValidationError("SCHEMA_DEFERRED", "'deferred_tier1' must be a mapping of catalog_id -> reason."))
        else:
            for cid, reason in deferred_tier1_raw.items():
                if not isinstance(reason, str) or not reason.strip():
                    errors.append(
                        ValidationError(
                            "TIER1_DEFERRAL_REASON_REQUIRED",
                            f"Deferred Tier 1 reel '{cid}' must specify a non-empty deferral reason.",
                        )
                    )
                else:
                    deferred_tier1[cid] = reason.strip()

    # Pass 1: Schema, title, segment timestamps, and safety guardrails
    for item in deliverables:
        did = item.get("id")
        if not did or not isinstance(did, str):
            errors.append(ValidationError("SCHEMA_ID", "Deliverable is missing string 'id'."))
            did = "<missing-id>"
        elif did in seen_ids:
            errors.append(ValidationError("DUPLICATE_ID", f"Duplicate deliverable id '{did}'.", did))
        else:
            seen_ids.add(did)

        franchise = item.get("franchise")
        if franchise not in FRANCHISES:
            errors.append(
                ValidationError(
                    "INVALID_FRANCHISE",
                    f"Deliverable '{did}' has invalid franchise {franchise!r}; expected one of {FRANCHISES}.",
                    did,
                )
            )
        else:
            franchise_counts[franchise] += 1

        # Title validation (<52 chars, front-loaded, mandatory franchise suffix)
        title = item.get("title", "")
        if not isinstance(title, str) or not title.strip():
            errors.append(ValidationError("TITLE_MISSING", f"Deliverable '{did}' is missing 'title'.", did))
        else:
            if len(title) > MAX_TITLE_LENGTH:
                errors.append(
                    ValidationError(
                        "TITLE_TOO_LONG",
                        f"Title for '{did}' is {len(title)} chars (max {MAX_TITLE_LENGTH}, must be <52): {title!r}",
                        did,
                    )
                )
            if franchise in FRANCHISE_SUFFIXES:
                expected_suffix = FRANCHISE_SUFFIXES[franchise]
                if not title.endswith(expected_suffix):
                    errors.append(
                        ValidationError(
                            "TITLE_SUFFIX_MISMATCH",
                            f"Title for '{did}' must end with {expected_suffix!r}: {title!r}",
                            did,
                        )
                    )
                else:
                    prefix = title[: -len(expected_suffix)].strip()
                    if not prefix:
                        errors.append(
                            ValidationError(
                                "TITLE_NOT_FRONT_LOADED",
                                f"Title for '{did}' must include a front-loaded hook before {expected_suffix!r}.",
                                did,
                            )
                        )

        # Required source & pre-rendered metadata fields
        primary_cid = item.get("catalog_id")
        if not primary_cid or not isinstance(primary_cid, str):
            errors.append(ValidationError("SCHEMA_CATALOG_ID", f"Deliverable '{did}' missing 'catalog_id'.", did))
        elif primary_cid not in catalog:
            errors.append(
                ValidationError(
                    "UNKNOWN_CATALOG_ID",
                    f"Deliverable '{did}' references unknown catalog_id '{primary_cid}'.",
                    did,
                )
            )

        if not item.get("drive_source_id"):
            errors.append(ValidationError("SCHEMA_DRIVE_SOURCE_ID", f"Deliverable '{did}' missing 'drive_source_id'.", did))

        if "is_prerendered_master" not in item or not isinstance(item["is_prerendered_master"], bool):
            errors.append(
                ValidationError(
                    "SCHEMA_PRERENDERED_FLAG",
                    f"Deliverable '{did}' must declare boolean 'is_prerendered_master'.",
                    did,
                )
            )

        segments = item.get("segments")
        if not isinstance(segments, list) or not segments:
            errors.append(ValidationError("SCHEMA_SEGMENTS", f"Deliverable '{did}' must declare non-empty 'segments'.", did))
            continue

        blooper_total_sec = 0.0
        has_blooper_segment = False

        for seg_idx, seg in enumerate(segments):
            if not seg.get("drive_id"):
                errors.append(
                    ValidationError(
                        "SCHEMA_SEGMENT_DRIVE_ID",
                        f"Deliverable '{did}' segment {seg_idx} missing 'drive_id'.",
                        did,
                    )
                )

            seg_cid = seg.get("catalog_id") or primary_cid
            if seg_cid and seg_cid not in catalog:
                errors.append(
                    ValidationError(
                        "UNKNOWN_CATALOG_ID",
                        f"Deliverable '{did}' segment {seg_idx} references unknown catalog_id '{seg_cid}'.",
                        did,
                    )
                )

            ss_raw = seg.get("ss")
            t_raw = seg.get("t")
            is_blooper = _is_blooper_segment(primary_cid, seg)
            is_zanardi = _is_zanardi_segment(primary_cid, seg)

            if ss_raw is None or t_raw is None:
                if is_blooper:
                    errors.append(
                        ValidationError(
                            "SAFETY_RAW_BLOOPER_BLOCKED",
                            f"Deliverable '{did}' segment {seg_idx} attempts unbounded/raw blooper upload; "
                            f"must specify explicit timestamps within {int(BLOOPER_MIN_CLIP_SEC)}-{int(BLOOPER_MAX_CLIP_SEC)}s.",
                            did,
                        )
                    )
                elif is_zanardi:
                    errors.append(
                        ValidationError(
                            "SAFETY_ZANARDI_RANGE_BLOCKED",
                            f"Deliverable '{did}' segment {seg_idx} references FOX40-0098 (Zanardi Crash.mov) "
                            "without explicit safe timestamps; 00:09-00:32 is strictly blocked.",
                            did,
                        )
                    )
                else:
                    errors.append(
                        ValidationError(
                            "SCHEMA_SEGMENT_TIMESTAMPS",
                            f"Deliverable '{did}' segment {seg_idx} must specify 'ss' and 't' timestamps.",
                            did,
                        )
                    )
                continue

            try:
                ss = parse_timestamp_sec(ss_raw)
                dur = parse_timestamp_sec(t_raw)
            except ValueError as exc:
                errors.append(
                    ValidationError(
                        "SCHEMA_SEGMENT_TIMESTAMPS",
                        f"Deliverable '{did}' segment {seg_idx} invalid timestamp: {exc}",
                        did,
                    )
                )
                continue

            if ss < 0 or dur <= 0:
                errors.append(
                    ValidationError(
                        "SCHEMA_SEGMENT_TIMESTAMPS",
                        f"Deliverable '{did}' segment {seg_idx} must have ss >= 0 and t > 0 (got ss={ss}, t={dur}).",
                        did,
                    )
                )
                continue

            end_sec = ss + dur

            # Guardrail: Quarantined gym-minors files
            raw_name = str(seg.get("raw_name", ""))
            if QUARANTINED_MINORS_RE.search(raw_name):
                errors.append(
                    ValidationError(
                        "SAFETY_QUARANTINED_ASSET",
                        f"Deliverable '{did}' segment {seg_idx} references quarantined asset '{raw_name}'.",
                        did,
                    )
                )

            # Guardrail: FOX40-0098 (Zanardi Crash.mov) blocked range 00:09-00:32
            if is_zanardi:
                # Overlap test with [9.0, 32.0] (inclusive of boundary at 9.0s)
                if end_sec > ZANARDI_BLOCKED_START_SEC and ss < ZANARDI_BLOCKED_END_SEC:
                    errors.append(
                        ValidationError(
                            "SAFETY_ZANARDI_RANGE_BLOCKED",
                            f"Deliverable '{did}' segment {seg_idx} ({ss:.1f}s-{end_sec:.1f}s) overlaps blocked "
                            f"range 00:09-00:32 on FOX40-0098 (Zanardi Crash.mov) due to graphic injury & ESPN copyright.",
                            did,
                        )
                    )

            # Guardrail: BLOOPER1-3 duration tracking
            if is_blooper:
                has_blooper_segment = True
                blooper_total_sec += dur

            # Pre-rendered master consistency check
            seg_is_pre = seg.get("is_prerendered_master", item.get("is_prerendered_master", False))
            if seg_is_pre and not seg.get("pre_deinterlaced_crop"):
                errors.append(
                    ValidationError(
                        "SCHEMA_PRERENDERED_CROP",
                        f"Deliverable '{did}' segment {seg_idx} is marked pre-rendered master but missing 'pre_deinterlaced_crop'.",
                        did,
                    )
                )

        if has_blooper_segment:
            if blooper_total_sec < BLOOPER_MIN_CLIP_SEC or blooper_total_sec > BLOOPER_MAX_CLIP_SEC:
                errors.append(
                    ValidationError(
                        "SAFETY_BLOOPER_DURATION_VIOLATION",
                        f"Deliverable '{did}' uses blooper reel footage totaling {blooper_total_sec:.1f}s; "
                        f"must be strictly within {int(BLOOPER_MIN_CLIP_SEC)}-{int(BLOOPER_MAX_CLIP_SEC)}s "
                        "(raw multi-minute blooper uploads are blocked).",
                        did,
                    )
                )

        for cid in _collect_deliverable_catalog_ids(item):
            wave_produced_catalog_ids.add(cid)

    # Pass 2: Franchise quotas
    for franchise in FRANCHISES:
        count = franchise_counts[franchise]
        if count < MIN_DELIVERABLES_PER_FRANCHISE:
            errors.append(
                ValidationError(
                    "QUOTA_FRANCHISE_MINIMUM",
                    f"Franchise '{franchise}' has {count} deliverable(s); minimum required per wave is {MIN_DELIVERABLES_PER_FRANCHISE}.",
                )
            )
    if wave_number == 2 and franchise_counts["The Raw Feed"] < WAVE2_MIN_RAW_FEED_SLOTS:
        errors.append(
            ValidationError(
                "QUOTA_WAVE2_RAW_FEED",
                f"Wave 2 allocates {franchise_counts['The Raw Feed']} slot(s) to 'The Raw Feed'; "
                f"at least {WAVE2_MIN_RAW_FEED_SLOTS} slots are required.",
            )
        )

    # Pass 3: Tier 1 priority gate against catalog/master_catalog.json
    all_produced_catalog_ids = prior_produced | wave_produced_catalog_ids

    unproduced_tier1_by_franchise: dict[str, list[str]] = {f: [] for f in FRANCHISES}
    for cid, entry in catalog.items():
        if entry.get("curated_vault") not in DEADSTOCK_VAULTS:
            continue
        if get_tier_number(entry) != 1:
            continue
        t1_franchise = classify_tier1_franchise(entry)
        if t1_franchise not in unproduced_tier1_by_franchise:
            continue
        if cid not in all_produced_catalog_ids and cid not in deferred_tier1:
            unproduced_tier1_by_franchise[t1_franchise].append(cid)

    for item in deliverables:
        did = item.get("id", "<missing-id>")
        franchise = item.get("franchise")
        if franchise not in FRANCHISES:
            continue
        item_cids = _collect_deliverable_catalog_ids(item)
        tier3_cids = [
            cid for cid in item_cids if get_tier_number(catalog.get(cid)) == 3
        ]
        if tier3_cids and unproduced_tier1_by_franchise[franchise]:
            remaining = ", ".join(sorted(unproduced_tier1_by_franchise[franchise]))
            errors.append(
                ValidationError(
                    "TIER1_PRIORITY_GATE",
                    f"Deliverable '{did}' selects Tier 3 reel(s) {tier3_cids} for '{franchise}' while "
                    f"qualifying Tier 1 reel(s) remain unproduced and undeferred: {remaining}.",
                    did,
                )
            )

    cumulative_counts = {
        f: prior_coverage.get("franchise_counts", {}).get(f, 0) + franchise_counts[f]
        for f in FRANCHISES
    }

    tier1_in_wave = sorted(
        cid
        for cid in wave_produced_catalog_ids
        if cid in catalog
        and catalog[cid].get("curated_vault") in DEADSTOCK_VAULTS
        and get_tier_number(catalog[cid]) == 1
    )

    return ValidationResult(
        valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        franchise_counts=franchise_counts,
        cumulative_franchise_counts=cumulative_counts,
        tier1_produced_in_wave=tier1_in_wave,
    )


def build_segment_ffmpeg_cmd(
    raw_path: pathlib.Path | str,
    seg_spec: dict[str, Any],
    out_seg_path: pathlib.Path | str,
    ffmpeg_bin: str = "ffmpeg",
    audio_bed_path: pathlib.Path | str | None = None,
) -> list[str]:
    """
    Build the FFmpeg command to normalize a segment into 1080x810 @ 59.94 fps
    progressive H.264 (yuv420p) with 48kHz stereo audio.
    Pre-rendered 60fps masters bypass bwdif via pre_deinterlaced_crop.
    """
    ss = parse_timestamp_sec(seg_spec["ss"])
    t = parse_timestamp_sec(seg_spec["t"])
    is_prerendered = bool(seg_spec.get("is_prerendered_master", False))
    crop_pre = seg_spec.get("pre_deinterlaced_crop")
    if is_prerendered and not crop_pre:
        crop_pre = DEFAULT_PRE_DEINTERLACED_CROP
    silent = bool(seg_spec.get("silent_source", False))

    if is_prerendered or crop_pre:
        vf = f"{crop_pre},scale=1080:810:flags=lanczos,setsar=1,fps=60000/1001,format=yuv420p"
    else:
        vf = (
            "bwdif=mode=1:parity=-1:deint=0,"
            "scale=1080:810:force_original_aspect_ratio=increase:flags=lanczos,"
            "crop=1080:810,setsar=1,fps=60000/1001,format=yuv420p"
        )

    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        str(ss),
        "-t",
        str(t),
        "-i",
        str(raw_path),
    ]
    if silent and audio_bed_path and pathlib.Path(audio_bed_path).exists():
        cmd.extend(["-t", str(t), "-i", str(audio_bed_path)])
        cmd.extend(
            [
                "-vf",
                vf,
                "-af",
                "aresample=48000,pan=stereo|c0=c0|c1=c0",
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
            ]
        )
    elif silent:
        cmd.extend(["-f", "lavfi", "-t", str(t), "-i", f"anoisesrc=d={t}:c=brown:r=48000:a=0.015"])
        cmd.extend(
            [
                "-vf",
                vf,
                "-af",
                "pan=stereo|c0=c0|c1=c0",
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
            ]
        )
    else:
        cmd.extend(
            [
                "-vf",
                vf,
                "-af",
                "aresample=48000,pan=stereo|c0=c0|c1=c0",
                "-map",
                "0:v:0",
                "-map",
                "0:a:0",
            ]
        )

    cmd.extend(
        [
            "-r",
            "60000/1001",
            "-c:v",
            "libx264",
            "-preset",
            "Ultrafast",
            "-crf",
            "15",
            "-c:a",
            "aac",
            "-b:a",
            "256k",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(out_seg_path),
        ]
    )
    return cmd


def _esc_drawtext(s: str) -> str:
    return s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "")


def build_final_short_ffmpeg_cmd(
    vid_spec: dict[str, Any],
    concat_mp4: pathlib.Path | str,
    vo_mp3: pathlib.Path | str,
    ass_path: pathlib.Path | str,
    out_mp4: pathlib.Path | str,
    ffmpeg_bin: str = "ffmpeg",
) -> list[str]:
    """
    Build the FFmpeg command to render a 1080x1920 @ 59.94 fps vertical Short
    using the two-pass fast blur canvas (270x480 -> boxblur=10:2 -> 1080x1920)
    and safe amix audio mixing per AGENTS.md:L122-L124.
    """
    accent = vid_spec.get("accent_hex", DEADSTOCK_STYLE["accent_hex"])
    sub_hex = vid_spec.get("sub_hex", DEADSTOCK_STYLE["sub_hex"])
    badge = _esc_drawtext(vid_spec.get("badge_text", FRANCHISE_BADGE_TEXT[vid_spec["franchise"]]))
    title = _esc_drawtext(vid_spec["header_title"])
    sub = _esc_drawtext(vid_spec["header_sub"])
    tc_str = _esc_drawtext(vid_spec.get("thumb_tc", "TC 00:00:00:00"))
    ass_ff_path = str(ass_path).replace("\\", "/").replace(":", "\\:")

    vf = (
        "[0:v]split=2[bg][fg];"
        "[bg]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
        "boxblur=10:2,scale=1080:1920,eq=brightness=-0.28:saturation=0.75[bgblur];"
        "[bgblur][fg]overlay=0:420,"
        f"drawbox=x=0:y=414:w=1080:h=6:color=0x{accent}:t=fill,"
        f"drawbox=x=0:y=1230:w=1080:h=6:color=0x{accent}:t=fill,"
        "drawbox=x=40:y=140:w=1000:h=230:color=black@0.82:t=fill,"
        f"drawbox=x=40:y=140:w=12:h=230:color=0x{accent}:t=fill,"
        f"drawtext=fontfile='C\\:/Windows/Fonts/arialbd.ttf':text='{badge}':fontcolor=0x{accent}:fontsize=28:x=76:y=165,"
        f"drawtext=fontfile='C\\:/Windows/Fonts/arialbd.ttf':text='{title}':fontcolor=white:fontsize=46:x=76:y=212,"
        f"drawtext=fontfile='C\\:/Windows/Fonts/arialbd.ttf':text='{sub}':fontcolor=0x{sub_hex}:fontsize=25:x=76:y=282,"
        "drawbox=x=48:y=436:w=280:h=90:color=black@0.45:t=fill,"
        "drawtext=fontfile='C\\:/Windows/Fonts/lucon.ttf':text='PLAY':fontcolor=white:fontsize=32:x=62:y=446:shadowcolor=black@0.9:shadowx=2:shadowy=2,"
        f"drawtext=fontfile='C\\:/Windows/Fonts/lucon.ttf':text='{tc_str}':fontcolor=white:fontsize=32:x=62:y=486:shadowcolor=black@0.9:shadowx=2:shadowy=2,"
        "drawbox=x=40:y=1255:w=1000:h=52:color=black@0.70:t=fill,"
        f"drawtext=fontfile='C\\:/Windows/Fonts/consolab.ttf':text='59.94 FPS OPTICAL DEINTERLACE  |  ORIGINAL BROADCAST MASTER':fontcolor=0x{accent}:fontsize=24:x=65:y=1270,"
        f"ass='{ass_ff_path}',format=yuv420p[vout]"
    )

    af = (
        "[0:a]volume='if(lt(t,0.7),0.85,0.26)':eval=frame[a_orig];"
        "[1:a]aresample=48000,adelay=600|600,pan=stereo|c0=c0|c1=c0,volume=1.35[a_vo];"
        "[a_orig][a_vo]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,"
        "alimiter=limit=0.95[aout]"
    )

    return [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(concat_mp4),
        "-i",
        str(vo_mp3),
        "-filter_complex",
        vf + ";" + af,
        "-map",
        "[vout]",
        "-map",
        "[aout]",
        "-r",
        "60000/1001",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-c:a",
        "aac",
        "-b:a",
        "256k",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]


def plan_wave2_config(
    catalog_path: pathlib.Path | str = DEFAULT_CATALOG_PATH,
    wave1_manifest_path: pathlib.Path | str = DEFAULT_WAVE1_MANIFEST_PATH,
) -> dict[str, Any]:
    """
    Build the quota-compliant Launch Wave 2 Deadstock Tapes config from
    catalog/master_catalog.json and Wave 1 manifest history.
    """
    catalog = load_master_catalog(catalog_path)
    prior_coverage = load_prior_wave_coverage([wave1_manifest_path])

    def _entry(cid: str) -> dict[str, Any]:
        if cid not in catalog:
            raise KeyError(f"Required catalog asset {cid} missing from {catalog_path}")
        return catalog[cid]

    # Verify all referenced catalog IDs exist in master_catalog.json
    e_0002 = _entry("FOX40-0002")
    e_0011 = _entry("FOX40-0011")
    e_0024 = _entry("FOX40-0024")
    e_0025 = _entry("FOX40-0025")
    e_0026 = _entry("FOX40-0026")
    e_0027 = _entry("FOX40-0027")
    e_0028 = _entry("FOX40-0028")
    e_0042 = _entry("FOX40-0042")
    _entry("FOX40-0669")
    _entry("FOX40-0701")

    m_02a = PRERENDERED_60FPS_MASTERS["02A"]
    m_03a = PRERENDERED_60FPS_MASTERS["03A"]
    m_04a = PRERENDERED_60FPS_MASTERS["04A"]

    deliverables: list[dict[str, Any]] = [
        # --- B-Roll & Breds (2 slots -> 4 cumulative) ---
        {
            "id": "MTV_06",
            "channel": CHANNEL_NAME,
            "franchise": "B-Roll & Breds",
            "title": "2004 Kings Powder Blue vs Pistons | B-Roll & Breds",
            "catalog_id": m_02a["catalog_id"],
            "catalog_ids": [m_02a["catalog_id"]],
            "drive_source_id": m_02a["drive_id"],
            "is_prerendered_master": True,
            "prerendered_master_code": "02A",
            "badge_text": FRANCHISE_BADGE_TEXT["B-Roll & Breds"],
            "header_title": "2004 KINGS POWDER BLUE THROWBACKS",
            "header_sub": "MIKE BIBBY  •  BEN WALLACE  •  60FPS MASTER 02A",
            "thumb_ts": 12.0,
            "thumb_focus_y": 0.36,
            "thumb_tc": "TC 03:01:05:02",
            "thumb_hook": "POWDER BLUE",
            "out_name": "MTV_06_2004_Kings_Powder_Blue_vs_Pistons_02A_5994fps.mp4",
            "narration": (
                "March 2005 inside ARCO Arena. The Sacramento Kings took the floor in retro powder-blue "
                "Royals throwback jerseys against the defending champion Detroit Pistons. Watch Mike Bibby "
                "running the offense against Chauncey Billups and Ben Wallace in crisp sixty frames per second, "
                "preserved directly from our FOX40 broadcast master. Follow Deadstock Tapes for uncut sports history."
            ),
            "segments": [
                {
                    "catalog_id": m_02a["catalog_id"],
                    "drive_id": m_02a["drive_id"],
                    "raw_name": m_02a["raw_name"],
                    "ss": 0.0,
                    "t": 22.0,
                    "is_prerendered_master": True,
                    "pre_deinterlaced_crop": m_02a["pre_deinterlaced_crop"],
                    "keep_raw": True,
                },
                {
                    "catalog_id": m_02a["catalog_id"],
                    "drive_id": m_02a["drive_id"],
                    "raw_name": m_02a["raw_name"],
                    "ss": 22.0,
                    "t": 20.0,
                    "is_prerendered_master": True,
                    "pre_deinterlaced_crop": m_02a["pre_deinterlaced_crop"],
                    "keep_raw": False,
                },
            ],
        },
        {
            "id": "MTV_07",
            "channel": CHANNEL_NAME,
            "franchise": "B-Roll & Breds",
            "title": "2005 Powder Blue Kings Warmups | B-Roll & Breds",
            "catalog_id": e_0028["id"],
            "catalog_ids": [e_0028["id"], e_0002["id"]],
            "drive_source_id": e_0028["drive_id"],
            "is_prerendered_master": False,
            "prerendered_master_code": None,
            "badge_text": FRANCHISE_BADGE_TEXT["B-Roll & Breds"],
            "header_title": "2005 POWDER BLUE KINGS WARMUPS",
            "header_sub": "ROYALS SHOOTING SHIRTS  •  ARCO ARENA  •  PRORES 422",
            "thumb_ts": 8.0,
            "thumb_focus_y": 0.34,
            "thumb_tc": "TC 03:01:05:28",
            "thumb_hook": "2005 THROWBACKS",
            "out_name": "MTV_07_2005_Kings_Powder_Blue_Warmups_and_Pistons_Reel2_5994fps.mp4",
            "narration": (
                "Before tipoff at ARCO Arena in 2005, our courtside cameras rolled on the Sacramento Kings "
                "warming up in rare powder-blue Royals shooting shirts and matching sneakers. From pre-game "
                "layup lines straight into second-reel highlight action against Detroit, this raw ProRes master "
                "captures mid-2000s NBA jersey culture at sixty frames per second. Follow Deadstock Tapes."
            ),
            "segments": [
                {
                    "catalog_id": e_0028["id"],
                    "drive_id": e_0028["drive_id"],
                    "raw_name": e_0028["drive_name"],
                    "ss": 2.0,
                    "t": 20.0,
                    "is_prerendered_master": False,
                    "keep_raw": False,
                },
                {
                    "catalog_id": e_0002["id"],
                    "drive_id": e_0002["drive_id"],
                    "raw_name": e_0002["drive_name"],
                    "ss": 4.0,
                    "t": 22.0,
                    "is_prerendered_master": False,
                    "keep_raw": False,
                },
            ],
        },
        # --- The Tunnel Tape (3 slots -> 5 cumulative) ---
        {
            "id": "MTV_08",
            "channel": CHANNEL_NAME,
            "franchise": "The Tunnel Tape",
            "title": "Allen Iverson 76ers vs Kings | The Tunnel Tape",
            "catalog_id": e_0011["id"],
            "catalog_ids": [e_0011["id"]],
            "drive_source_id": m_03a["drive_id"],
            "is_prerendered_master": True,
            "prerendered_master_code": "03A",
            "badge_text": FRANCHISE_BADGE_TEXT["The Tunnel Tape"],
            "header_title": "ALLEN IVERSON COURTSIDE UNCUT",
            "header_sub": "2000s 76ERS AT KINGS  •  ARM SLEEVE  •  60FPS MASTER 03A",
            "thumb_ts": 10.0,
            "thumb_focus_y": 0.32,
            "thumb_tc": "TC 03:01:05:03",
            "thumb_hook": "IVERSON UNCUT",
            "out_name": "MTV_08_2000s_Allen_Iverson_76ers_vs_Kings_03A_5994fps.mp4",
            "narration": (
                "Peak Allen Iverson in Philadelphia black and white. Preserved on our pre-rendered sixty-frame "
                "broadcast master, watch The Answer emerge from the tunnel in his iconic arm sleeve and headband, "
                "slicing through the Kings defense with effortless crossovers and baseline drives. "
                "Follow Deadstock Tapes for raw courtside NBA history."
            ),
            "segments": [
                {
                    "catalog_id": e_0011["id"],
                    "drive_id": m_03a["drive_id"],
                    "raw_name": m_03a["raw_name"],
                    "ss": 0.0,
                    "t": 24.0,
                    "is_prerendered_master": True,
                    "pre_deinterlaced_crop": m_03a["pre_deinterlaced_crop"],
                    "keep_raw": True,
                },
                {
                    "catalog_id": e_0011["id"],
                    "drive_id": m_03a["drive_id"],
                    "raw_name": m_03a["raw_name"],
                    "ss": 24.0,
                    "t": 20.0,
                    "is_prerendered_master": True,
                    "pre_deinterlaced_crop": m_03a["pre_deinterlaced_crop"],
                    "keep_raw": False,
                },
            ],
        },
        {
            "id": "MTV_09",
            "channel": CHANNEL_NAME,
            "franchise": "The Tunnel Tape",
            "title": "Kings Coaching Legends 2vuy | The Tunnel Tape",
            "catalog_id": e_0027["id"],
            "catalog_ids": [e_0027["id"]],
            "drive_source_id": e_0027["drive_id"],
            "is_prerendered_master": False,
            "prerendered_master_code": None,
            "badge_text": FRANCHISE_BADGE_TEXT["The Tunnel Tape"],
            "header_title": "KINGS COACHING LEGENDS (2VUY)",
            "header_sub": "DICK MOTTA  •  TISDALE #34  •  ADELMAN & PEJA",
            "thumb_ts": 14.0,
            "thumb_focus_y": 0.35,
            "thumb_tc": "TC 11:14:89:04",
            "thumb_hook": "2VUY MASTER",
            "out_name": "MTV_09_Kings_Coaching_Legends_Motta_Tisdale_Peja_2vuy_5994fps.mp4",
            "narration": (
                "Captured directly over SDI as a zero-loss uncompressed 2vuy studio master, this rare reel spans "
                "a decade of Sacramento Kings sideline history. Watch Hall of Fame coach Dick Motta pacing ARCO Arena, "
                "Jerry Reynolds on the floor, Wayman Tisdale working the post, and Rick Adelman running shooting "
                "drills with a young Peja Stojakovic. Follow Deadstock Tapes."
            ),
            "segments": [
                {
                    "catalog_id": e_0027["id"],
                    "drive_id": e_0027["drive_id"],
                    "raw_name": e_0027["drive_name"],
                    "ss": 10.0,
                    "t": 16.0,
                    "is_prerendered_master": False,
                    "keep_raw": True,
                },
                {
                    "catalog_id": e_0027["id"],
                    "drive_id": e_0027["drive_id"],
                    "raw_name": e_0027["drive_name"],
                    "ss": 48.0,
                    "t": 16.0,
                    "is_prerendered_master": False,
                    "keep_raw": True,
                },
                {
                    "catalog_id": e_0027["id"],
                    "drive_id": e_0027["drive_id"],
                    "raw_name": e_0027["drive_name"],
                    "ss": 88.0,
                    "t": 14.0,
                    "is_prerendered_master": False,
                    "keep_raw": False,
                },
            ],
        },
        {
            "id": "MTV_10",
            "channel": CHANNEL_NAME,
            "franchise": "The Tunnel Tape",
            "title": "1980s 49ers Joe Montana Vault | The Tunnel Tape",
            "catalog_id": e_0042["id"],
            "catalog_ids": [e_0042["id"]],
            "drive_source_id": e_0042["drive_id"],
            "is_prerendered_master": False,
            "prerendered_master_code": None,
            "badge_text": FRANCHISE_BADGE_TEXT["The Tunnel Tape"],
            "header_title": "1980s 49ERS CANDLESTICK VAULT",
            "header_sub": "JOE MONTANA  •  KEENA TURNER  •  ANNIVERSARY6 REEL",
            "thumb_ts": 11.0,
            "thumb_focus_y": 0.34,
            "thumb_tc": "TC 10:18:87:06",
            "thumb_hook": "1980s 49ERS",
            "out_name": "MTV_10_1980s_49ers_Joe_Montana_Keena_Turner_Anniversary6_5994fps.mp4",
            "narration": (
                "Hidden inside our FOX40 50th Anniversary reel six sits pure 1980s San Francisco 49ers dynasty "
                "locker-room tape from Candlestick Park. Watch linebacker Keena Turner in an uncut post-game scrum "
                "and vintage broadcast coverage of Joe Montana working through a mid-season slump on his way to "
                "NFL immortality. Restored at sixty frames per second. Follow Deadstock Tapes."
            ),
            "segments": [
                {
                    "catalog_id": e_0042["id"],
                    "drive_id": e_0042["drive_id"],
                    "raw_name": e_0042["drive_name"],
                    "ss": 62.0,
                    "t": 22.0,
                    "is_prerendered_master": False,
                    "keep_raw": True,
                },
                {
                    "catalog_id": e_0042["id"],
                    "drive_id": e_0042["drive_id"],
                    "raw_name": e_0042["drive_name"],
                    "ss": 108.0,
                    "t": 20.0,
                    "is_prerendered_master": False,
                    "keep_raw": False,
                },
            ],
        },
        # --- The Raw Feed (4 slots -> 5 cumulative, closing the Wave 1 gap) ---
        {
            "id": "MTV_11",
            "channel": CHANNEL_NAME,
            "franchise": "The Raw Feed",
            "title": "1990s Steve Mariucci Uncut | The Raw Feed",
            "catalog_id": m_04a["catalog_id"],
            "catalog_ids": [m_04a["catalog_id"]],
            "drive_source_id": m_04a["drive_id"],
            "is_prerendered_master": True,
            "prerendered_master_code": "04A",
            "badge_text": FRANCHISE_BADGE_TEXT["The Raw Feed"],
            "header_title": "STEVE MARIUCCI UNCUT PRESSER",
            "header_sub": "LATE-90s SF 49ERS  •  RAW FEED  •  60FPS MASTER 04A",
            "thumb_ts": 9.0,
            "thumb_focus_y": 0.30,
            "thumb_tc": "TC 11:08:98:04",
            "thumb_hook": "RAW PRESSER",
            "out_name": "MTV_11_1990s_49ers_Steve_Mariucci_Press_Conf_04A_5994fps.mp4",
            "narration": (
                "Before polished social media clips, NFL press conferences ran completely unedited on local "
                "satellite feeds. Watch late-nineties San Francisco 49ers head coach Steve Mariucci trading "
                "off-camera banter with beat reporters in crisp sixty frames per second, pulled straight from "
                "our pre-rendered 04A broadcast master. Follow Deadstock Tapes for The Raw Feed."
            ),
            "segments": [
                {
                    "catalog_id": m_04a["catalog_id"],
                    "drive_id": m_04a["drive_id"],
                    "raw_name": m_04a["raw_name"],
                    "ss": 0.0,
                    "t": 22.0,
                    "is_prerendered_master": True,
                    "pre_deinterlaced_crop": m_04a["pre_deinterlaced_crop"],
                    "keep_raw": True,
                },
                {
                    "catalog_id": m_04a["catalog_id"],
                    "drive_id": m_04a["drive_id"],
                    "raw_name": m_04a["raw_name"],
                    "ss": 22.0,
                    "t": 20.0,
                    "is_prerendered_master": True,
                    "pre_deinterlaced_crop": m_04a["pre_deinterlaced_crop"],
                    "keep_raw": False,
                },
            ],
        },
        {
            "id": "MTV_12",
            "channel": CHANNEL_NAME,
            "franchise": "The Raw Feed",
            "title": "90s Sprewell vs Richmond Raw | The Raw Feed",
            "catalog_id": e_0026["id"],
            "catalog_ids": [e_0026["id"]],
            "drive_source_id": e_0026["drive_id"],
            "is_prerendered_master": False,
            "prerendered_master_code": None,
            "source_window": "18:28-21:06",
            "badge_text": FRANCHISE_BADGE_TEXT["The Raw Feed"],
            "header_title": "SPREWELL vs. RICHMOND (HIDDEN REEL)",
            "header_sub": "1990s WARRIORS AT KINGS  •  BLOOPER1 18:28-21:06",
            "thumb_ts": 10.0,
            "thumb_focus_y": 0.36,
            "thumb_tc": "TC 18:28:95:15",
            "thumb_hook": "HIDDEN NBA TAPE",
            "out_name": "MTV_12_1990s_Sprewell_vs_Richmond_BLOOPER1_1828_2106_5994fps.mp4",
            "narration": (
                "Buried at the eighteen-minute twenty-eight-second mark of a twenty-one-minute newsroom blooper "
                "tape, we uncovered raw 1990s baseline camera footage of Golden State Warriors guard Latrell "
                "Sprewell battling Sacramento Kings legend Mitch Richmond at ARCO Arena. Pure natural arena "
                "audio, restored to sixty frames per second. Follow Deadstock Tapes."
            ),
            "segments": [
                {
                    "catalog_id": e_0026["id"],
                    "drive_id": e_0026["drive_id"],
                    "raw_name": e_0026["drive_name"],
                    "ss": 1108.0,  # 18:28
                    "t": 22.0,
                    "source_range": "18:28-21:06",
                    "is_prerendered_master": False,
                    "keep_raw": True,
                },
                {
                    "catalog_id": e_0026["id"],
                    "drive_id": e_0026["drive_id"],
                    "raw_name": e_0026["drive_name"],
                    "ss": 1152.0,  # 19:12 (within 18:28-21:06)
                    "t": 20.0,
                    "source_range": "18:28-21:06",
                    "is_prerendered_master": False,
                    "keep_raw": True,
                },
            ],
        },
        {
            "id": "MTV_13",
            "channel": CHANNEL_NAME,
            "franchise": "The Raw Feed",
            "title": "80s FOX40 Anchor Outtakes Vol 1 | The Raw Feed",
            "catalog_id": e_0024["id"],
            "catalog_ids": [e_0026["id"], e_0024["id"]],
            "drive_source_id": e_0024["drive_id"],
            "is_prerendered_master": False,
            "prerendered_master_code": None,
            "badge_text": FRANCHISE_BADGE_TEXT["The Raw Feed"],
            "header_title": "80s & 90s NEWSROOM OUTTAKES VOL. 1",
            "header_sub": "BLOOPER1 & BLOOPER2  •  CURATED 38s CUT",
            "thumb_ts": 7.0,
            "thumb_focus_y": 0.34,
            "thumb_tc": "TC 10:02:91:18",
            "thumb_hook": "LIVE MISHAP",
            "out_name": "MTV_13_80s_90s_FOX40_Anchor_Outtakes_Blooper1_2_5994fps.mp4",
            "narration": (
                "When the red light went on in a 1990s local TV newsroom, anything could go wrong. "
                "Cut tightly from our original ProRes blooper masters, watch live desk cross-talk meltdowns "
                "and studio set collapses caught straight off the control-room feed in sixty frames per second. "
                "Follow Deadstock Tapes for The Raw Feed."
            ),
            "segments": [
                {
                    "catalog_id": e_0026["id"],
                    "drive_id": e_0026["drive_id"],
                    "raw_name": e_0026["drive_name"],
                    "ss": 45.0,
                    "t": 18.0,
                    "is_prerendered_master": False,
                    "keep_raw": False,
                },
                {
                    "catalog_id": e_0024["id"],
                    "drive_id": e_0024["drive_id"],
                    "raw_name": e_0024["drive_name"],
                    "ss": 120.0,
                    "t": 20.0,
                    "is_prerendered_master": False,
                    "keep_raw": False,
                },
            ],
        },
        {
            "id": "MTV_14",
            "channel": CHANNEL_NAME,
            "franchise": "The Raw Feed",
            "title": "90s Newsroom Set Fails Vol 2 | The Raw Feed",
            "catalog_id": e_0025["id"],
            "catalog_ids": [e_0025["id"]],
            "drive_source_id": e_0025["drive_id"],
            "is_prerendered_master": False,
            "prerendered_master_code": None,
            "badge_text": FRANCHISE_BADGE_TEXT["The Raw Feed"],
            "header_title": "30-YEAR BLOOPER VAULT VOL. 2",
            "header_sub": "BLOOPER3 MASTER  •  CURATED 30s CUT",
            "thumb_ts": 8.0,
            "thumb_focus_y": 0.35,
            "thumb_tc": "TC 10:15:94:22",
            "thumb_hook": "SET COLLAPSE",
            "out_name": "MTV_14_90s_Newsroom_Set_Fails_Blooper3_5994fps.mp4",
            "narration": (
                "Pulled from thirty years of FOX40 control-room tapes, reel three of the station blooper vault "
                "delivers live microwave link freeze-frames, broken teleprompters, and anchors completely losing "
                "it on the ten o'clock news. Tight thirty-second cut restored at sixty frames per second. "
                "Follow Deadstock Tapes."
            ),
            "segments": [
                {
                    "catalog_id": e_0025["id"],
                    "drive_id": e_0025["drive_id"],
                    "raw_name": e_0025["drive_name"],
                    "ss": 90.0,
                    "t": 30.0,
                    "is_prerendered_master": False,
                    "keep_raw": False,
                },
            ],
        },
    ]

    return {
        "schema_version": "2.0",
        "wave": 2,
        "channel": CHANNEL_NAME,
        "generated_from_catalog": "catalog/master_catalog.json",
        "prior_wave_manifests": ["catalog/launch_wave1_manifest.json"],
        "prior_franchise_counts": prior_coverage["franchise_counts"],
        "quotas": {
            "min_per_franchise": MIN_DELIVERABLES_PER_FRANCHISE,
            "min_raw_feed_wave2": WAVE2_MIN_RAW_FEED_SLOTS,
        },
        "deferred_tier1": {
            "FOX40-0015": (
                "Paired with FOX40-0011 (pre-rendered 60fps master 03A) in Wave 2; "
                "queued for Wave 3 Allen Iverson Part 2 to avoid redundant 76ers coverage."
            )
        },
        "deliverables": deliverables,
    }


def emit_wave_manifest(
    config: dict[str, Any],
    out_root: pathlib.Path | str,
    prior_coverage: dict[str, Any] | None = None,
    drive_output_ids: dict[str, dict[str, str | None]] | None = None,
    status: str = "planned",
) -> dict[str, Any]:
    """
    Build the machine-readable Wave 2 manifest dictionary recording catalog IDs,
    franchises, output paths, and Drive output IDs so Wave 3+ planning reads
    accurate cumulative coverage counts.
    """
    out_dir = pathlib.Path(out_root) / "01_Master_Tape_Vault_Launch"
    drive_output_ids = drive_output_ids or {}
    prior_coverage = prior_coverage or {
        "produced_catalog_ids": [],
        "franchise_counts": {f: 0 for f in FRANCHISES},
    }

    franchise_counts: dict[str, int] = {f: 0 for f in FRANCHISES}
    produced_catalog_ids: set[str] = set()
    entries: list[dict[str, Any]] = []

    for item in config["deliverables"]:
        vid_id = item["id"]
        franchise = item["franchise"]
        if franchise in franchise_counts:
            franchise_counts[franchise] += 1

        cids = _collect_deliverable_catalog_ids(item)
        produced_catalog_ids.update(cids)

        drive_source_ids = []
        if item.get("drive_source_id"):
            drive_source_ids.append(item["drive_source_id"])
        for seg in item.get("segments", []):
            if seg.get("drive_id") and seg["drive_id"] not in drive_source_ids:
                drive_source_ids.append(seg["drive_id"])

        out_mp4 = out_dir / item["out_name"]
        yt_thumb = out_dir / f"{vid_id}_YT_Thumb_1280x720.jpg"
        vert_cover = out_dir / f"{vid_id}_Vertical_Cover_1080x1920.jpg"

        d_out = drive_output_ids.get(
            vid_id,
            {"mp4": None, "yt_thumb": None, "vert_cover": None},
        )

        entries.append(
            {
                "id": vid_id,
                "title": item["title"],
                "channel": item.get("channel", CHANNEL_NAME),
                "franchise": franchise,
                "catalog_id": item["catalog_id"],
                "catalog_ids": cids,
                "drive_source_id": item["drive_source_id"],
                "drive_source_ids": drive_source_ids,
                "is_prerendered_master": bool(item.get("is_prerendered_master", False)),
                "prerendered_master_code": item.get("prerendered_master_code"),
                "source_window": item.get("source_window"),
                "segments": [
                    {
                        "catalog_id": seg.get("catalog_id", item["catalog_id"]),
                        "drive_id": seg["drive_id"],
                        "raw_name": seg.get("raw_name", ""),
                        "ss": parse_timestamp_sec(seg["ss"]),
                        "t": parse_timestamp_sec(seg["t"]),
                        "is_prerendered_master": bool(
                            seg.get("is_prerendered_master", item.get("is_prerendered_master", False))
                        ),
                        "pre_deinterlaced_crop": seg.get("pre_deinterlaced_crop"),
                        **({"source_range": seg["source_range"]} if seg.get("source_range") else {}),
                    }
                    for seg in item.get("segments", [])
                ],
                "mp4": str(out_mp4),
                "yt_thumb": str(yt_thumb),
                "vert_cover": str(vert_cover),
                "drive_output_ids": {
                    "mp4": d_out.get("mp4"),
                    "yt_thumb": d_out.get("yt_thumb"),
                    "vert_cover": d_out.get("vert_cover"),
                },
                "status": status,
            }
        )

    cumulative_franchise_counts = {
        f: prior_coverage.get("franchise_counts", {}).get(f, 0) + franchise_counts[f]
        for f in FRANCHISES
    }
    cumulative_catalog_ids = sorted(set(prior_coverage.get("produced_catalog_ids", [])) | produced_catalog_ids)

    return {
        "schema_version": "2.0",
        "wave": config.get("wave", 2),
        "channel": config.get("channel", CHANNEL_NAME),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "franchise_counts": franchise_counts,
        "cumulative_franchise_counts": cumulative_franchise_counts,
        "produced_catalog_ids": sorted(produced_catalog_ids),
        "cumulative_produced_catalog_ids": cumulative_catalog_ids,
        "deferred_tier1": config.get("deferred_tier1", {}),
        "deliverables": entries,
    }
