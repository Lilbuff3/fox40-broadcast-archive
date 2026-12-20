#!/usr/bin/env python3
"""Offline catalog reconciliation and pre-Wave-2 quality gate CLI.

Reads catalog/master_catalog.json, catalog/vault_75_audit_results.json, and
archive markdown docs in docs/ using only the Python standard library (zero
gdrive/ffmpeg calls).

Modes:
  --gate    Strict CI / pre-Wave-2 quality gate (read-only, non-zero on failure).
  --report  Generate JSON and Markdown drift reports + quarantine manifest
            without modifying catalog/master_catalog.json.
  --apply   Reconcile mismatched format/quality_badge labels and quarantine
            flags in catalog/master_catalog.json and write
            catalog/quarantined_assets.json.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import re
import sys
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_CATALOG_PATH = REPO_ROOT / "catalog" / "master_catalog.json"
DEFAULT_AUDIT_PATH = REPO_ROOT / "catalog" / "vault_75_audit_results.json"
DEFAULT_QUARANTINE_PATH = REPO_ROOT / "catalog" / "quarantined_assets.json"
DEFAULT_DOCS_DIR = REPO_ROOT / "docs"
DEFAULT_AGENTS_PATH = REPO_ROOT / "AGENTS.md"

VIDEO_EXTENSIONS = (".mov", ".mp4", ".mxf", ".mpg", ".avi")
STUB_SIZE_THRESHOLD_BYTES = 10_240  # 10 KB

TIER_1 = "Tier 1: Crown Jewels"
TIER_2 = "Tier 2: High Significance"
GATED_TIERS = (TIER_1, TIER_2)

REQUIRED_FFPROBE_FIELDS = (
    "pix_fmt",
    "color_space",
    "color_primaries",
    "color_transfer",
    "sample_aspect_ratio",
    "display_aspect_ratio",
    "avg_frame_rate",
    "bit_rate",
    "nb_frames",
    "audio_sample_rate",
    "audio_stream_count",
)

# Fields that must be non-null whenever a video stream exists.
NON_NULL_FFPROBE_FIELDS = (
    "pix_fmt",
    "avg_frame_rate",
    "audio_stream_count",
)

DRIVE_ID_BACKTICK_RE = re.compile(r"`([A-Za-z0-9_-]{25,45})`")


def is_video_asset(asset: dict[str, Any]) -> bool:
    """Return True if the catalog entry has a broadcast video file extension."""
    name = (asset.get("drive_name") or asset.get("filename") or "").lower()
    return name.endswith(VIDEO_EXTENSIONS)


def derive_expected_format(audit_rec: dict[str, Any]) -> tuple[str, str] | None:
    """Derive canonical (format, quality_badge) from probed FFprobe telemetry."""
    codec = (audit_rec.get("video_codec") or "").lower()
    tag = (audit_rec.get("codec_tag") or "").lower()
    width = audit_rec.get("width")
    height = audit_rec.get("height")
    field_order = (audit_rec.get("field_order") or "").lower()

    if codec == "rawvideo" and tag == "2vuy":
        return ("Uncompressed 8-bit YUV", "Uncompressed 8-bit YUV")

    if codec == "prores":
        return ("Apple ProRes 422", "Apple ProRes 422")

    if codec == "h264" and isinstance(width, int) and isinstance(height, int):
        if width >= 3840 and height >= 2160:
            return ("4K Drone", "4K Drone")
        if 2700 <= width < 3840 and 1500 <= height < 2160:
            return ("2.7K Drone", "2.7K Drone")

    if codec == "mpeg2video" and isinstance(width, int) and isinstance(height, int):
        if width == 1280 and height == 720 and field_order == "progressive":
            return ("720p60 Broadcast", "720p60 Broadcast")
        if width == 1920 and height == 1080:
            return ("1080i Broadcast", "1080i Broadcast")

    return None


def check_coverage_and_schema(
    catalog: list[dict[str, Any]],
    audit_results: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Validate Tier 1 & Tier 2 telemetry coverage and extended FFprobe fields."""
    tier1_missing: list[dict[str, Any]] = []
    tier2_missing: list[dict[str, Any]] = []
    tier1_total = 0
    tier2_total = 0
    tier1_quarantined_skipped = 0
    tier2_quarantined_skipped = 0

    for asset in catalog:
        if not is_video_asset(asset):
            continue
        tier = asset.get("tier")
        if tier not in GATED_TIERS:
            continue

        if tier == TIER_1:
            tier1_total += 1
        else:
            tier2_total += 1

        # Explicitly quarantined corrupt stubs (e.g. 111-byte FOX40-0066 after --apply)
        # cannot be probed with ffprobe and are excluded from coverage failures.
        if asset.get("quarantined") is True and (asset.get("size_bytes") or 0) < STUB_SIZE_THRESHOLD_BYTES:
            if tier == TIER_1:
                tier1_quarantined_skipped += 1
            else:
                tier2_quarantined_skipped += 1
            continue

        did = asset.get("drive_id")
        if did not in audit_results:
            entry = {
                "id": asset.get("id"),
                "drive_id": did,
                "drive_name": asset.get("drive_name"),
                "parent_folder": asset.get("parent_folder"),
                "size_bytes": asset.get("size_bytes"),
                "tier": tier,
            }
            if tier == TIER_1:
                tier1_missing.append(entry)
            else:
                tier2_missing.append(entry)

    # Check required FFprobe schema fields across all audited records.
    by_drive_id = {a.get("drive_id"): a for a in catalog if a.get("drive_id")}
    schema_errors: list[dict[str, Any]] = []
    for did, rec in audit_results.items():
        missing_fields = [f for f in REQUIRED_FFPROBE_FIELDS if f not in rec]
        null_required = [
            f for f in NON_NULL_FFPROBE_FIELDS
            if f in rec and rec.get(f) is None
        ]
        # If audio streams exist, audio_sample_rate must be populated.
        if (
            "audio_stream_count" in rec
            and isinstance(rec.get("audio_stream_count"), int)
            and rec["audio_stream_count"] > 0
            and rec.get("audio_sample_rate") is None
            and "audio_sample_rate" not in missing_fields
        ):
            null_required.append("audio_sample_rate")

        if missing_fields or null_required:
            asset = by_drive_id.get(did, {})
            schema_errors.append({
                "id": asset.get("id"),
                "drive_id": did,
                "drive_name": rec.get("drive_name") or asset.get("drive_name"),
                "missing_fields": missing_fields,
                "null_required_fields": null_required,
            })

    schema_errors.sort(key=lambda x: (x["id"] or "ZZZZ", x["drive_id"] or ""))
    tier1_missing.sort(key=lambda x: x["id"] or "")
    tier2_missing.sort(key=lambda x: x["id"] or "")

    return {
        "tier1_total": tier1_total,
        "tier1_audited": tier1_total - len(tier1_missing) - tier1_quarantined_skipped,
        "tier1_quarantined_skipped": tier1_quarantined_skipped,
        "tier1_missing": tier1_missing,
        "tier2_total": tier2_total,
        "tier2_audited": tier2_total - len(tier2_missing) - tier2_quarantined_skipped,
        "tier2_quarantined_skipped": tier2_quarantined_skipped,
        "tier2_missing": tier2_missing,
        "audited_total": len(audit_results),
        "schema_errors": schema_errors,
    }


def check_format_mismatches(
    catalog: list[dict[str, Any]],
    audit_results: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Cross-check catalog format/quality_badge labels against FFprobe telemetry."""
    mismatches: list[dict[str, Any]] = []
    for asset in catalog:
        did = asset.get("drive_id")
        if not did or did not in audit_results:
            continue
        rec = audit_results[did]
        expected = derive_expected_format(rec)
        if expected is None:
            continue
        exp_format, exp_badge = expected
        cur_format = asset.get("format")
        cur_badge = asset.get("quality_badge")
        if cur_format != exp_format or cur_badge != exp_badge:
            mismatches.append({
                "id": asset.get("id"),
                "drive_id": did,
                "drive_name": asset.get("drive_name"),
                "tier": asset.get("tier"),
                "current_format": cur_format,
                "expected_format": exp_format,
                "current_quality_badge": cur_badge,
                "expected_quality_badge": exp_badge,
                "probed_codec": rec.get("video_codec"),
                "probed_codec_tag": rec.get("codec_tag"),
                "probed_resolution": f"{rec.get('width')}x{rec.get('height')}",
                "probed_fps": rec.get("fps"),
                "probed_field_order": rec.get("field_order"),
            })
    mismatches.sort(key=lambda x: x["id"] or "")
    return mismatches


def detect_video_stubs(catalog: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Detect all video entries under 10,240 bytes with structured reason codes."""
    stubs: list[dict[str, Any]] = []
    for asset in catalog:
        if not is_video_asset(asset):
            continue
        size_bytes = asset.get("size_bytes")
        if not isinstance(size_bytes, int) or size_bytes >= STUB_SIZE_THRESHOLD_BYTES:
            continue
        reason_codes = ["STUB_UNDER_10KB"]
        if (asset.get("drive_name") or "").lower().endswith(".mov") and size_bytes < 1024:
            reason_codes.append("QT_REFERENCE_STUB")
        if asset.get("tier") in GATED_TIERS:
            reason_codes.append("HIGH_PRIORITY_TIER_STUB")
        stubs.append({
            "id": asset.get("id"),
            "drive_id": asset.get("drive_id"),
            "drive_name": asset.get("drive_name"),
            "filename": asset.get("filename"),
            "parent_folder": asset.get("parent_folder"),
            "tier": asset.get("tier"),
            "format": asset.get("format"),
            "size_bytes": size_bytes,
            "size_display": asset.get("size_display"),
            "quarantined_in_catalog": bool(asset.get("quarantined")),
            "reason_codes": reason_codes,
        })
    stubs.sort(key=lambda x: x["id"] or "")
    return stubs


def _looks_like_drive_id(token: str) -> bool:
    """Heuristic matching Google Drive file/folder IDs (e.g. 28-44 chars, starts with 1)."""
    if not token.startswith("1") or "__" in token:
        return False
    has_upper = any(c.isupper() for c in token)
    has_lower = any(c.islower() for c in token)
    return has_upper and has_lower


def _extract_known_non_catalog_ids(agents_path: pathlib.Path | None) -> set[str]:
    """Collect known folder, deliverable, and branding Drive IDs from AGENTS.md."""
    if not agents_path or not agents_path.exists():
        return set()
    text = agents_path.read_text(encoding="utf-8", errors="ignore")
    return {m.group(1) for m in DRIVE_ID_BACKTICK_RE.finditer(text) if _looks_like_drive_id(m.group(1))}


def _parse_2vuy_counts(doc00_text: str | None, doc02_text: str | None) -> dict[str, Any]:
    """Extract claimed 2vuy uncompressed master counts from archive audit docs."""
    counts: dict[str, int] = {}

    if doc00_text:
        # Match table row: | **Uncompressed 8-Bit YUV SDI** | 6 | ...
        m_table = re.search(
            r"\|\s*\*\*Uncompressed 8-Bit YUV SDI\*\*\s*\|\s*(\d+)\s*\|",
            doc00_text,
            re.IGNORECASE,
        )
        # Match heading: ### 4.2 Forensic Highlights of the 6 Uncompressed 8-Bit YUV (`2vuy`) Masters
        m_head = re.search(
            r"Highlights of the\s+(\d+)\s+Uncompressed 8-Bit YUV",
            doc00_text,
            re.IGNORECASE,
        )
        if m_table:
            counts["00_archive_state_and_catalog_audit.md"] = int(m_table.group(1))
        elif m_head:
            counts["00_archive_state_and_catalog_audit.md"] = int(m_head.group(1))

    if doc02_text:
        # Match: "In addition to the 4 `Untitled` uncompressed `2vuy` tapes ... **4 named reels ...**"
        m_add = re.search(
            r"In addition to the\s+(\d+)\s+`?Untitled`?\s+uncompressed\s+`?2vuy`?.*?\*\*(\d+)\s+named reels",
            doc02_text,
            re.IGNORECASE | re.DOTALL,
        )
        m_total = re.search(
            r"\b(\d+)\s+uncompressed\s+`?2vuy`?\s+masters",
            doc02_text,
            re.IGNORECASE,
        )
        if m_add:
            counts["02_complete_103_vault_visual_audit.md"] = int(m_add.group(1)) + int(m_add.group(2))
        elif m_total:
            counts["02_complete_103_vault_visual_audit.md"] = int(m_total.group(1))

    return counts


def check_doc_drift(
    catalog: list[dict[str, Any]],
    audit_results: dict[str, dict[str, Any]],
    docs_dir: pathlib.Path,
    agents_path: pathlib.Path | None = DEFAULT_AGENTS_PATH,
) -> dict[str, Any]:
    """Check archive markdown docs for invalid Drive IDs and telemetry contradictions."""
    catalog_ids = {a.get("drive_id") for a in catalog if a.get("drive_id")}
    known_non_catalog_ids = _extract_known_non_catalog_ids(agents_path)
    by_id = {a.get("id"): a for a in catalog if a.get("id")}

    invalid_drive_ids: list[dict[str, Any]] = []
    dji_resolution_drift: list[dict[str, Any]] = []
    audio_only_drift: list[dict[str, Any]] = []
    two_vuy_contradictions: list[dict[str, Any]] = []

    doc00_path = docs_dir / "00_archive_state_and_catalog_audit.md"
    doc02_path = docs_dir / "02_complete_103_vault_visual_audit.md"
    doc00_text = doc00_path.read_text(encoding="utf-8") if doc00_path.exists() else None
    doc02_text = doc02_path.read_text(encoding="utf-8") if doc02_path.exists() else None

    # 1. Invalid Drive ID checks in docs/00 and docs/02
    for doc_path, text in ((doc00_path, doc00_text), (doc02_path, doc02_text)):
        if not text:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            lower_line = line.lower()
            # Skip lines explicitly citing replaced legacy placeholders, branding assets,
            # or pre-rendered 60fps Wave 2 deliverables not stored in master_catalog.json.
            if any(
                marker in lower_line
                for marker in (
                    "legacy placeholder",
                    "404 error",
                    "pre-rendered 60fps master",
                    "modern2026_unairedcasefiles_logo",
                )
            ):
                continue
            for m in DRIVE_ID_BACKTICK_RE.finditer(line):
                token = m.group(1)
                if not _looks_like_drive_id(token):
                    continue
                if token in catalog_ids or token in known_non_catalog_ids:
                    continue
                invalid_drive_ids.append({
                    "file": str(doc_path.name),
                    "line": lineno,
                    "drive_id": token,
                    "context": line.strip()[:140],
                })

    # 2. Contradictory 2vuy master counts across docs and catalog
    catalog_2vuy_count = sum(
        1 for a in catalog if a.get("format") == "Uncompressed 8-bit YUV"
    )
    doc_2vuy_counts = _parse_2vuy_counts(doc00_text, doc02_text)
    unique_doc_counts = set(doc_2vuy_counts.values())
    if len(unique_doc_counts) > 1 or any(c != catalog_2vuy_count for c in unique_doc_counts):
        two_vuy_contradictions.append({
            "catalog_2vuy_count": catalog_2vuy_count,
            "doc_counts": doc_2vuy_counts,
            "message": (
                f"Contradictory 2vuy master counts: docs report {doc_2vuy_counts}, "
                f"catalog has {catalog_2vuy_count}"
            ),
        })

    # 3. Wrong DJI 4K (3840x2160) resolution claims vs audited 2720x1530 DJI reels
    audited_dji_resolutions = {
        f"{rec.get('width')}x{rec.get('height')}"
        for rec in audit_results.values()
        if "DJI_" in (rec.get("drive_name") or "") and rec.get("width") and rec.get("height")
    }
    if doc00_text and audited_dji_resolutions and "3840x2160" not in audited_dji_resolutions:
        for lineno, line in enumerate(doc00_text.splitlines(), 1):
            if "3840x2160" in line and ("dji" in line.lower() or "drone" in line.lower()):
                dji_resolution_drift.append({
                    "file": doc00_path.name,
                    "line": lineno,
                    "claimed_resolution": "3840x2160",
                    "audited_resolutions": sorted(audited_dji_resolutions),
                    "context": line.strip()[:140],
                })

    # 4. Wrong audio-only claim for FOX40-0034 when audited telemetry shows video stream
    fox34 = by_id.get("FOX40-0034")
    fox34_audit = audit_results.get(fox34["drive_id"]) if fox34 else None
    if (
        doc00_text
        and fox34_audit
        and fox34_audit.get("video_codec")
        and fox34_audit.get("width")
    ):
        for lineno, line in enumerate(doc00_text.splitlines(), 1):
            if "FOX40-0034" in line and "isolated 48khz" in line.lower():
                audio_only_drift.append({
                    "file": doc00_path.name,
                    "line": lineno,
                    "asset_id": "FOX40-0034",
                    "probed_stream": (
                        f"{fox34_audit.get('video_codec')} ({fox34_audit.get('codec_tag')}) "
                        f"{fox34_audit.get('width')}x{fox34_audit.get('height')}"
                    ),
                    "context": line.strip()[:140],
                })

    return {
        "invalid_drive_ids": invalid_drive_ids,
        "two_vuy_contradictions": two_vuy_contradictions,
        "dji_resolution_drift": dji_resolution_drift,
        "audio_only_drift": audio_only_drift,
    }


def run_reconciliation(
    catalog_path: pathlib.Path = DEFAULT_CATALOG_PATH,
    audit_path: pathlib.Path = DEFAULT_AUDIT_PATH,
    docs_dir: pathlib.Path = DEFAULT_DOCS_DIR,
    quarantine_path: pathlib.Path = DEFAULT_QUARANTINE_PATH,
    agents_path: pathlib.Path | None = DEFAULT_AGENTS_PATH,
) -> dict[str, Any]:
    """Run all offline reconciliation checks and return a structured report."""
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    audit_results = json.loads(audit_path.read_text(encoding="utf-8"))

    coverage = check_coverage_and_schema(catalog, audit_results)
    format_mismatches = check_format_mismatches(catalog, audit_results)
    stubs = detect_video_stubs(catalog)
    doc_drift = check_doc_drift(catalog, audit_results, docs_dir, agents_path=agents_path)

    unquarantined_stubs = [s for s in stubs if not s["quarantined_in_catalog"]]
    quarantine_manifest_present = quarantine_path.exists()

    gate_failures: list[str] = []
    if coverage["tier1_missing"]:
        gate_failures.append(f"{len(coverage['tier1_missing'])} missing Tier 1 reels")
    if coverage["tier2_missing"]:
        gate_failures.append(f"{len(coverage['tier2_missing'])} missing Tier 2 reels")
    if coverage["schema_errors"]:
        gate_failures.append(f"{len(coverage['schema_errors'])} audited records missing required FFprobe fields")
    if format_mismatches:
        gate_failures.append(f"{len(format_mismatches)} format/quality_badge mismatches")
    if unquarantined_stubs:
        gate_failures.append(f"{len(unquarantined_stubs)} unquarantined <10 KB video stubs")
    elif stubs and not quarantine_manifest_present:
        gate_failures.append(f"quarantine manifest missing at {quarantine_path}")
    if doc_drift["invalid_drive_ids"]:
        gate_failures.append(f"{len(doc_drift['invalid_drive_ids'])} invalid Drive IDs in docs")
    if doc_drift["two_vuy_contradictions"]:
        gate_failures.append("contradictory 2vuy master counts in docs")
    if doc_drift["dji_resolution_drift"]:
        gate_failures.append("wrong DJI 3840x2160 resolution claim in docs")
    if doc_drift["audio_only_drift"]:
        gate_failures.append("wrong audio-only claim for FOX40-0034 in docs")

    return {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "catalog_path": str(catalog_path),
        "audit_path": str(audit_path),
        "docs_dir": str(docs_dir),
        "passed": len(gate_failures) == 0,
        "gate_failures": gate_failures,
        "summary": {
            "total_catalog_entries": len(catalog),
            "total_video_entries": sum(1 for a in catalog if is_video_asset(a)),
            "tier1_total": coverage["tier1_total"],
            "tier1_missing_count": len(coverage["tier1_missing"]),
            "tier2_total": coverage["tier2_total"],
            "tier2_missing_count": len(coverage["tier2_missing"]),
            "ffprobe_schema_error_count": len(coverage["schema_errors"]),
            "format_mismatch_count": len(format_mismatches),
            "video_stub_count": len(stubs),
            "unquarantined_stub_count": len(unquarantined_stubs),
            "doc_invalid_drive_id_count": len(doc_drift["invalid_drive_ids"]),
            "doc_2vuy_contradiction_count": len(doc_drift["two_vuy_contradictions"]),
            "doc_dji_resolution_drift_count": len(doc_drift["dji_resolution_drift"]),
            "doc_audio_only_drift_count": len(doc_drift["audio_only_drift"]),
        },
        "coverage": coverage,
        "format_mismatches": format_mismatches,
        "video_stubs": stubs,
        "doc_drift": doc_drift,
    }


def write_quarantine_manifest(
    stubs: list[dict[str, Any]],
    quarantine_path: pathlib.Path,
) -> None:
    """Write the structured quarantine manifest for all <10 KB video stubs."""
    payload = {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "threshold_bytes": STUB_SIZE_THRESHOLD_BYTES,
        "total_quarantined": len(stubs),
        "assets": [
            {
                "id": s["id"],
                "drive_id": s["drive_id"],
                "drive_name": s["drive_name"],
                "filename": s["filename"],
                "parent_folder": s["parent_folder"],
                "tier": s["tier"],
                "size_bytes": s["size_bytes"],
                "size_display": s["size_display"],
                "reason_codes": s["reason_codes"],
            }
            for s in stubs
        ],
    }
    quarantine_path.parent.mkdir(parents=True, exist_ok=True)
    quarantine_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def apply_reconciliation(
    catalog_path: pathlib.Path,
    report: dict[str, Any],
    quarantine_path: pathlib.Path,
) -> dict[str, Any]:
    """Apply format label fixes and stub quarantine flags to master_catalog.json."""
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    mismatch_by_id = {m["id"]: m for m in report["format_mismatches"]}
    stub_by_id = {s["id"]: s for s in report["video_stubs"]}

    format_diffs: list[dict[str, Any]] = []
    quarantined_ids: list[str] = []

    for asset in catalog:
        aid = asset.get("id")
        if aid in mismatch_by_id:
            m = mismatch_by_id[aid]
            before_fmt = asset.get("format")
            before_qb = asset.get("quality_badge")
            asset["format"] = m["expected_format"]
            asset["quality_badge"] = m["expected_quality_badge"]
            format_diffs.append({
                "id": aid,
                "drive_name": asset.get("drive_name"),
                "before_format": before_fmt,
                "after_format": asset["format"],
                "before_quality_badge": before_qb,
                "after_quality_badge": asset["quality_badge"],
            })

        if aid in stub_by_id:
            s = stub_by_id[aid]
            asset["quarantined"] = True
            asset["quarantine_reason"] = ",".join(s["reason_codes"])
            quarantined_ids.append(aid)

    catalog_path.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
    write_quarantine_manifest(report["video_stubs"], quarantine_path)

    return {
        "updated_formats_count": len(format_diffs),
        "format_diffs": format_diffs,
        "quarantined_count": len(quarantined_ids),
        "quarantined_ids": quarantined_ids,
        "quarantine_manifest": str(quarantine_path),
    }


def render_markdown_report(report: dict[str, Any]) -> str:
    """Render a human-readable Markdown drift and reconciliation report."""
    s = report["summary"]
    lines = [
        "# FOX40 Catalog Reconciliation & Pre-Wave-2 Gate Report",
        "",
        f"- **Status:** {'PASS' if report['passed'] else 'FAIL'}",
        f"- **Generated (UTC):** `{report['generated_at_utc']}`",
        f"- **Catalog Entries:** {s['total_catalog_entries']} ({s['total_video_entries']} video assets)",
        f"- **Tier 1 Missing Telemetry:** {s['tier1_missing_count']} / {s['tier1_total']}",
        f"- **Tier 2 Missing Telemetry:** {s['tier2_missing_count']} / {s['tier2_total']}",
        f"- **Audited Records Missing Extended FFprobe Fields:** {s['ffprobe_schema_error_count']}",
        f"- **Format / Quality Badge Mismatches:** {s['format_mismatch_count']}",
        f"- **Video Stubs (<10 KB):** {s['video_stub_count']} ({s['unquarantined_stub_count']} unquarantined)",
        f"- **Doc Invalid Drive IDs:** {s['doc_invalid_drive_id_count']}",
        "",
    ]

    if report["format_mismatches"]:
        lines.extend([
            "## Format & Quality Badge Diffs",
            "",
            "| Catalog ID | Drive Name | Before Format | After Format | Probed Stream |",
            "| :--- | :--- | :--- | :--- | :--- |",
        ])
        for m in report["format_mismatches"]:
            probed = f"{m['probed_codec']} ({m['probed_codec_tag']}) {m['probed_resolution']} @ {m['probed_fps']} {m['probed_field_order']}"
            lines.append(
                f"| `{m['id']}` | `{m['drive_name']}` | `{m['current_format']}` | `{m['expected_format']}` | `{probed}` |"
            )
        lines.append("")

    if report["video_stubs"]:
        lines.extend([
            "## Quarantined Video Stubs (<10 KB)",
            "",
            "| Catalog ID | Tier | Size (bytes) | Drive Name | Reason Codes |",
            "| :--- | :--- | ---: | :--- | :--- |",
        ])
        for st in report["video_stubs"]:
            lines.append(
                f"| `{st['id']}` | {st['tier']} | {st['size_bytes']} | `{st['drive_name']}` | `{', '.join(st['reason_codes'])}` |"
            )
        lines.append("")

    doc_drift = report["doc_drift"]
    if any(doc_drift.values()):
        lines.extend(["## Documentation Drift Findings", ""])
        for item in doc_drift["invalid_drive_ids"]:
            lines.append(
                f"- **Invalid Drive ID** in `{item['file']}:L{item['line']}`: `{item['drive_id']}`"
            )
        for item in doc_drift["two_vuy_contradictions"]:
            lines.append(f"- **2vuy Count Contradiction:** {item['message']}")
        for item in doc_drift["dji_resolution_drift"]:
            lines.append(
                f"- **DJI Resolution Drift** in `{item['file']}:L{item['line']}`: claimed `{item['claimed_resolution']}`, audited `{item['audited_resolutions']}`"
            )
        for item in doc_drift["audio_only_drift"]:
            lines.append(
                f"- **Audio-Only Claim Drift** in `{item['file']}:L{item['line']}`: `{item['asset_id']}` probed as `{item['probed_stream']}`"
            )
        lines.append("")

    return "\n".join(lines)


def print_summary(report: dict[str, Any]) -> None:
    """Print a concise pass/fail summary with exact catalog IDs."""
    s = report["summary"]
    verdict = "PASS" if report["passed"] else "FAIL"
    print(f"=== FOX40 Pre-Wave-2 Catalog Gate: {verdict} ===")
    print(
        f"Coverage: Tier 1 missing={s['tier1_missing_count']}/{s['tier1_total']} | "
        f"Tier 2 missing={s['tier2_missing_count']}/{s['tier2_total']} | "
        f"FFprobe schema errors={s['ffprobe_schema_error_count']}"
    )
    print(
        f"Quality:  Format mismatches={s['format_mismatch_count']} | "
        f"Video stubs (<10 KB)={s['video_stub_count']} "
        f"(unquarantined={s['unquarantined_stub_count']})"
    )
    print(
        f"Docs:     Invalid Drive IDs={s['doc_invalid_drive_id_count']} | "
        f"2vuy contradictions={s['doc_2vuy_contradiction_count']} | "
        f"DJI res drift={s['doc_dji_resolution_drift_count']} | "
        f"FOX40-0034 drift={s['doc_audio_only_drift_count']}"
    )

    if report["coverage"]["tier1_missing"]:
        ids = ", ".join(x["id"] for x in report["coverage"]["tier1_missing"])
        print(f"  Missing Tier 1 IDs ({s['tier1_missing_count']}): {ids}")
    if report["coverage"]["tier2_missing"]:
        ids = ", ".join(x["id"] for x in report["coverage"]["tier2_missing"])
        print(f"  Missing Tier 2 IDs ({s['tier2_missing_count']}): {ids}")
    if report["format_mismatches"]:
        print(f"  Format mismatches ({s['format_mismatch_count']}):")
        for m in report["format_mismatches"]:
            print(
                f"    - {m['id']}: {m['current_format']!r} -> {m['expected_format']!r} "
                f"({m['probed_codec']}/{m['probed_codec_tag']} {m['probed_resolution']} {m['probed_field_order']})"
            )
    if report["video_stubs"]:
        ids = ", ".join(x["id"] for x in report["video_stubs"])
        print(f"  Video stubs <10 KB ({s['video_stub_count']}): {ids}")
    for item in report["doc_drift"]["invalid_drive_ids"]:
        print(
            f"  Doc invalid Drive ID: {item['file']}:L{item['line']} -> {item['drive_id']}"
        )
    for item in report["doc_drift"]["two_vuy_contradictions"]:
        print(f"  Doc 2vuy contradiction: {item['message']}")
    for item in report["doc_drift"]["dji_resolution_drift"]:
        print(
            f"  Doc DJI resolution drift: {item['file']}:L{item['line']} claims "
            f"{item['claimed_resolution']} (audited: {', '.join(item['audited_resolutions'])})"
        )
    for item in report["doc_drift"]["audio_only_drift"]:
        print(
            f"  Doc audio-only drift: {item['file']}:L{item['line']} {item['asset_id']} "
            f"probed as {item['probed_stream']}"
        )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Offline FOX40 catalog reconciliation and pre-Wave-2 quality gate CLI."
    )
    parser.add_argument(
        "--gate",
        action="store_true",
        help="Strict CI / pre-Wave-2 gate (read-only; exits non-zero on any check failure).",
    )
    parser.add_argument(
        "--report",
        action="store_true",
        help="Write JSON and Markdown drift reports and quarantine manifest without editing master_catalog.json.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply reconciled format labels and quarantine flags to master_catalog.json and write quarantined_assets.json.",
    )
    parser.add_argument(
        "--catalog",
        type=pathlib.Path,
        default=DEFAULT_CATALOG_PATH,
        help="Path to master_catalog.json.",
    )
    parser.add_argument(
        "--audit",
        type=pathlib.Path,
        default=DEFAULT_AUDIT_PATH,
        help="Path to vault_75_audit_results.json.",
    )
    parser.add_argument(
        "--docs-dir",
        type=pathlib.Path,
        default=DEFAULT_DOCS_DIR,
        help="Path to docs/ directory.",
    )
    parser.add_argument(
        "--agents-md",
        type=pathlib.Path,
        default=DEFAULT_AGENTS_PATH,
        help="Path to AGENTS.md for known folder/deliverable Drive IDs.",
    )
    parser.add_argument(
        "--quarantine-out",
        type=pathlib.Path,
        default=DEFAULT_QUARANTINE_PATH,
        help="Output path for quarantined_assets.json.",
    )
    parser.add_argument(
        "--report-dir",
        type=pathlib.Path,
        default=REPO_ROOT / "catalog",
        help="Directory where --report writes catalog_reconcile_report.{json,md}.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    report = run_reconciliation(
        catalog_path=args.catalog,
        audit_path=args.audit,
        docs_dir=args.docs_dir,
        quarantine_path=args.quarantine_out,
        agents_path=args.agents_md,
    )

    if args.apply:
        applied = apply_reconciliation(
            catalog_path=args.catalog,
            report=report,
            quarantine_path=args.quarantine_out,
        )
        print(
            f"Applied reconciliation to {args.catalog}: "
            f"updated {applied['updated_formats_count']} format labels, "
            f"quarantined {applied['quarantined_count']} video stubs -> {applied['quarantine_manifest']}"
        )
        for diff in applied["format_diffs"]:
            print(
                f"  [FORMAT] {diff['id']}: {diff['before_format']!r} -> {diff['after_format']!r} "
                f"({diff['drive_name']})"
            )
        # Recompute report after apply if --gate or --report was also requested.
        if args.gate or args.report:
            report = run_reconciliation(
                catalog_path=args.catalog,
                audit_path=args.audit,
                docs_dir=args.docs_dir,
                quarantine_path=args.quarantine_out,
                agents_path=args.agents_md,
            )

    if args.report:
        args.report_dir.mkdir(parents=True, exist_ok=True)
        json_out = args.report_dir / "catalog_reconcile_report.json"
        md_out = args.report_dir / "catalog_reconcile_report.md"
        json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        md_out.write_text(render_markdown_report(report), encoding="utf-8")
        write_quarantine_manifest(report["video_stubs"], args.quarantine_out)
        print(f"Wrote JSON report: {json_out}")
        print(f"Wrote Markdown report: {md_out}")
        print(f"Wrote quarantine manifest: {args.quarantine_out}")

    if args.gate or (not args.apply and not args.report):
        print_summary(report)

    if args.gate:
        return 0 if report["passed"] else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
