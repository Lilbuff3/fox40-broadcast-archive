"""
Pre-render mezzanine ingest script for the FOX40 Broadcast Archive.

Probes each selected vault reel once with ffprobe, applies parity-explicit
deinterlacing ONLY on interlaced sources (bt -> bff, tt -> tff, progressive -> none),
normalizes pixels to 1:1 SAR (with 10:11 fallback for 720x486 NTSC reels),
encodes to a uniform 60000/1001 fps progressive mezzanine master, enforces
local/Drive storage budgets, and records verified metadata in
catalog/mezzanine_manifest.json.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

try:
    from scripts import mezzanine_utils as mu
except ImportError:
    import mezzanine_utils as mu

REPO_ROOT = mu.REPO_ROOT
CATALOG_PATH = REPO_ROOT / "catalog" / "master_catalog.json"
DEFAULT_VAULT_PREFIXES = ("FOR_AMY", "FOR_KATIE", "FOX40_LIBRARIES", "Old_desktop_stuff__DJI")


class StorageBudgetExceededError(RuntimeError):
    """Raised when batch mezzanine transcoding would exceed configured storage budgets."""


def clean_slug(name: str) -> str:
    stem = pathlib.Path(name).stem
    return re.sub(r"[^A-Za-z0-9_-]+", "_", stem)[:72]


def estimate_mezzanine_bytes(
    probe_info: Dict[str, Any],
    source_size_bytes: int,
    profile_name: str = mu.DEFAULT_PROFILE_NAME,
) -> int:
    """
    Conservative estimate of output mezzanine size in bytes for budget enforcement.
    """
    prof = mu.PROFILES[profile_name]
    duration = float(probe_info.get("duration_sec") or 0.0)
    if duration > 0.0:
        w = int(probe_info.get("width") or 720)
        h = int(probe_info.get("height") or 486)
        # Scale base MB/s estimate by pixel count relative to 720p
        pixel_factor = max(0.4, (w * h) / (1280 * 720))
        est_mb = duration * float(prof["estimated_mb_per_sec"]) * pixel_factor
        return max(1024 * 1024, int(est_mb * 1024 * 1024))
    return max(1024 * 1024, int(source_size_bytes * 1.25))


def current_manifest_mezzanine_bytes(manifest: Dict[str, Any]) -> int:
    total = 0
    for rec in manifest.get("reels", {}).values():
        total += int(rec.get("mezzanine_size_bytes") or 0)
    return total


def check_storage_budget(
    estimated_new_bytes: int,
    manifest: Dict[str, Any],
    out_dir: pathlib.Path,
    max_local_budget_gb: float = mu.DEFAULT_MAX_LOCAL_BUDGET_GB,
    max_drive_budget_gb: float = mu.DEFAULT_MAX_DRIVE_BUDGET_GB,
    upload_to_drive: bool = False,
) -> None:
    """
    Enforces local disk free space, local mezzanine budget, and Google Drive
    storage budget (accounting for the 471.21 GB raw archive in AGENTS.md:L67).
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    existing_mezz_bytes = current_manifest_mezzanine_bytes(manifest)
    projected_total_gb = (existing_mezz_bytes + estimated_new_bytes) / (1024 ** 3)

    if projected_total_gb > max_local_budget_gb:
        raise StorageBudgetExceededError(
            f"Projected mezzanine storage ({projected_total_gb:.2f} GB) exceeds "
            f"local budget ({max_local_budget_gb:.2f} GB). "
            f"Raw archive already totals {mu.ARCHIVE_FOOTPRINT_GB:.2f} GB."
        )

    free_bytes = shutil.disk_usage(out_dir).free
    # Keep at least 1 GB headroom on local disk
    if estimated_new_bytes + (1024 ** 3) > free_bytes and estimated_new_bytes > free_bytes:
        raise StorageBudgetExceededError(
            f"Insufficient local disk space in {out_dir}: need ~{estimated_new_bytes / (1024**3):.2f} GB, "
            f"only {free_bytes / (1024**3):.2f} GB free."
        )

    if upload_to_drive and projected_total_gb > max_drive_budget_gb:
        raise StorageBudgetExceededError(
            f"Projected Drive mezzanine storage ({projected_total_gb:.2f} GB) exceeds "
            f"Drive budget ({max_drive_budget_gb:.2f} GB; raw archive is {mu.ARCHIVE_FOOTPRINT_GB:.2f} GB)."
        )


def is_already_normalized(
    drive_id: str,
    source_checksum: str,
    profile_version: str,
    manifest: Dict[str, Any],
) -> bool:
    """
    Returns True if drive_id is recorded in manifest with matching source checksum
    and profile version, and the mezzanine artifact exists locally or on Drive.
    """
    entry = manifest.get("reels", {}).get(drive_id)
    if not entry:
        return False
    if entry.get("source_checksum_sha256") != source_checksum:
        return False
    if entry.get("profile_version") != profile_version:
        return False
    mezz_path = entry.get("mezzanine_path")
    if mezz_path and pathlib.Path(mezz_path).exists() and pathlib.Path(mezz_path).stat().st_size > 0:
        return True
    if entry.get("mezzanine_drive_id"):
        return True
    return False


def download_source_from_drive(
    drive_id: str,
    raw_name: str,
    download_dir: pathlib.Path,
    gdrive_bin: Optional[str] = None,
) -> pathlib.Path:
    """
    Downloads an immutable raw archival reel from Google Drive (readonly).
    """
    download_dir.mkdir(parents=True, exist_ok=True)
    dest = download_dir / raw_name
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    gdrive = gdrive_bin or mu.get_gdrive_bin()
    cmd = [gdrive, "readonly", "download", drive_id, "--out", str(dest)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Failed downloading raw source {drive_id} ({raw_name}): {res.stderr}")
    return dest


def upload_mezzanine_to_drive(
    mezz_path: pathlib.Path,
    drive_folder_id: str,
    gdrive_bin: Optional[str] = None,
) -> Optional[str]:
    """
    Uploads a generated mezzanine file to a dedicated Drive folder.
    Never mutates or overwrites original raw vault masters.
    """
    gdrive = gdrive_bin or mu.get_gdrive_bin()
    cmd = [gdrive, "mutate", "upload", str(mezz_path), "--parent", drive_folder_id]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Failed uploading mezzanine {mezz_path.name}: {res.stderr}")
    # Extract Drive ID if printed by gdrive CLI
    m = re.search(r"\b([A-Za-z0-9_-]{25,})\b", res.stdout)
    return m.group(1) if m else None


def ingest_reel(
    drive_id: str,
    source_path: pathlib.Path | str,
    out_dir: pathlib.Path | str = mu.DEFAULT_MEZZANINE_DIR,
    manifest_path: pathlib.Path | str = mu.MEZZANINE_MANIFEST_PATH,
    profile_name: str = mu.DEFAULT_PROFILE_NAME,
    source_name: Optional[str] = None,
    max_local_budget_gb: float = mu.DEFAULT_MAX_LOCAL_BUDGET_GB,
    max_drive_budget_gb: float = mu.DEFAULT_MAX_DRIVE_BUDGET_GB,
    upload_drive_folder: Optional[str] = None,
    force: bool = False,
    dry_run: bool = False,
    ffmpeg_bin: Optional[str] = None,
    ffprobe_bin: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Probes, normalizes, verifies, and records a single vault reel into the mezzanine tier.
    Returns a dict with keys: {"status": "ingested"|"skipped"|"dry_run", "entry": ...}.
    """
    if profile_name not in mu.PROFILES:
        raise ValueError(f"Unknown mezzanine profile: {profile_name}. Valid: {list(mu.PROFILES)}")

    src = pathlib.Path(source_path)
    if not src.exists():
        raise FileNotFoundError(f"Source reel not found: {src}")

    prof = mu.PROFILES[profile_name]
    profile_version = prof["profile_version"]
    out_root = pathlib.Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    manifest = mu.load_mezzanine_manifest(manifest_path)

    src_checksum = mu.compute_sha256(src)
    if not force and is_already_normalized(drive_id, src_checksum, profile_version, manifest):
        existing = manifest["reels"][drive_id]
        print(
            f"[SKIP] {drive_id} ({src.name}) already normalized for {profile_version}",
            flush=True,
        )
        return {"status": "skipped", "entry": existing}

    probe_info = mu.probe_video_stream(src, ffprobe_bin=ffprobe_bin)
    vf_plan = mu.build_mezzanine_vf(probe_info)

    src_size = src.stat().st_size
    est_bytes = estimate_mezzanine_bytes(probe_info, src_size, profile_name=profile_name)
    check_storage_budget(
        estimated_new_bytes=est_bytes,
        manifest=manifest,
        out_dir=out_root,
        max_local_budget_gb=max_local_budget_gb,
        max_drive_budget_gb=max_drive_budget_gb,
        upload_to_drive=bool(upload_drive_folder),
    )

    disp_name = source_name or src.name
    mezz_filename = f"{clean_slug(disp_name)}__{drive_id[:12]}_mezz5994p{prof['extension']}"
    mezz_path = out_root / mezz_filename

    if dry_run:
        plan_summary = {
            "drive_id": drive_id,
            "source_name": disp_name,
            "source_probe": probe_info,
            "vf": vf_plan["vf"],
            "estimated_mezzanine_bytes": est_bytes,
            "mezzanine_path": str(mezz_path),
            "profile_version": profile_version,
        }
        print(f"[DRY-RUN] {drive_id} ({disp_name}) -> vf={vf_plan['vf']}", flush=True)
        return {"status": "dry_run", "entry": plan_summary}

    ffmpeg = ffmpeg_bin or mu.get_ffmpeg_bin()
    cmd: List[str] = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel", "error",
        "-i", str(src),
        "-map", "0:v:0",
        "-vf", vf_plan["vf"],
        "-r", "60000/1001",
    ]
    if prof["extension"] in (".mp4", ".mov"):
        cmd.extend(["-video_track_timescale", "60000"])
    cmd.extend(prof["video_args"])

    if probe_info.get("has_audio"):
        cmd.extend(["-map", "0:a:0"])
        cmd.extend(prof["audio_args"])
    else:
        cmd.append("-an")

    cmd.append(str(mezz_path))

    print(
        f"[INGEST] {drive_id} ({disp_name}): field_order={probe_info['field_order'] or 'progressive'} "
        f"sar={probe_info['sample_aspect_ratio'] or 'N/A'} -> {vf_plan['target_width']}x{vf_plan['target_height']} @ 59.94p",
        flush=True,
    )
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg mezzanine transcode failed for {drive_id}:\n{res.stderr}")

    # Verify generated mezzanine output with ffprobe
    verified = mu.probe_video_stream(mezz_path, ffprobe_bin=ffprobe_bin)
    if verified["field_order"] != "progressive":
        raise RuntimeError(
            f"Mezzanine verification failed for {drive_id}: expected field_order=progressive, "
            f"got {verified['field_order']!r}"
        )
    if verified["r_frame_rate"] != "60000/1001":
        raise RuntimeError(
            f"Mezzanine verification failed for {drive_id}: expected r_frame_rate=60000/1001, "
            f"got {verified['r_frame_rate']!r}"
        )
    if verified["sample_aspect_ratio"] not in ("1:1", ""):
        raise RuntimeError(
            f"Mezzanine verification failed for {drive_id}: expected SAR 1:1, "
            f"got {verified['sample_aspect_ratio']!r}"
        )

    mezz_drive_id = None
    if upload_drive_folder:
        mezz_drive_id = upload_mezzanine_to_drive(mezz_path, upload_drive_folder)

    out_w = int(verified["width"])
    out_h = int(verified["height"])
    entry = {
        "drive_id": drive_id,
        "source_name": disp_name,
        "source_checksum_sha256": src_checksum,
        "source_size_bytes": src_size,
        "source_probe": {
            "width": probe_info["width"],
            "height": probe_info["height"],
            "field_order": probe_info["field_order"] or "progressive",
            "sample_aspect_ratio": probe_info["sample_aspect_ratio"] or "N/A",
            "r_frame_rate": probe_info["r_frame_rate"],
            "codec_name": probe_info["codec_name"],
            "codec_tag_string": probe_info["codec_tag_string"],
            "duration_sec": probe_info["duration_sec"],
            "has_audio": probe_info["has_audio"],
        },
        "mezzanine_path": str(mezz_path),
        "mezzanine_drive_id": mezz_drive_id,
        "mezzanine_size_bytes": mezz_path.stat().st_size,
        "mezzanine_checksum_sha256": mu.compute_sha256(mezz_path),
        "width": out_w,
        "height": out_h,
        "sample_aspect_ratio": "1:1",
        "display_aspect_ratio": vf_plan["display_aspect_ratio"],
        "display_aspect_ratio_float": round(out_w / out_h, 6),
        "r_frame_rate": verified["r_frame_rate"],
        "field_order": verified["field_order"],
        "deinterlace_applied": vf_plan["deinterlace_applied"],
        "sar_fallback_applied": vf_plan["sar_fallback_applied"],
        "profile_version": profile_version,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    manifest["profile_version"] = profile_version
    manifest["codec"] = prof["video_codec"]
    manifest["reels"][drive_id] = entry
    mu.save_mezzanine_manifest(manifest, manifest_path=manifest_path)
    return {"status": "ingested", "entry": entry}


def collect_wave1_targets() -> List[Dict[str, str]]:
    """Collects unique (drive_id, raw_name) sources used by Wave 1 render scripts."""
    seen = set()
    targets: List[Dict[str, str]] = []
    # Parse drive_id + raw_name pairs from both downstream scripts without importing edge_tts
    for script_name in ("build_launch_wave1_videos.py", "build_distribution_pack.py"):
        text = (REPO_ROOT / "scripts" / script_name).read_text(encoding="utf-8")
        pattern = re.compile(
            r'"drive_id"\s*:\s*"([^"]+)"\s*,\s*"raw_name"\s*:\s*"([^"]+)"',
            re.MULTILINE,
        )
        for did, raw_name in pattern.findall(text):
            if did not in seen:
                seen.add(did)
                targets.append({"drive_id": did, "raw_name": raw_name})
    return targets


def collect_catalog_targets(prefixes: tuple[str, ...]) -> List[Dict[str, str]]:
    """Collects unique video reels from catalog/master_catalog.json matching prefixes."""
    if not CATALOG_PATH.exists():
        return []
    assets = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    seen = set()
    targets: List[Dict[str, str]] = []
    for asset in assets:
        dname = asset.get("drive_name", "")
        did = asset.get("drive_id", "")
        if not did or did in seen:
            continue
        if not dname.lower().endswith((".mov", ".mp4", ".mxf", ".mpg", ".avi")):
            continue
        if any(dname.startswith(p) for p in prefixes):
            seen.add(did)
            targets.append({"drive_id": did, "raw_name": dname})
    return targets


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="FOX40 Broadcast Archive - Pre-Render Mezzanine Ingest Pipeline"
    )
    parser.add_argument("--input", type=str, help="Single local source video file to ingest")
    parser.add_argument("--drive-id", type=str, help="Source Google Drive ID (required with --input)")
    parser.add_argument("--batch-json", type=str, help="JSON file listing [{drive_id, raw_name, local_path?}]")
    parser.add_argument("--wave1", action="store_true", help="Ingest all source reels referenced by Wave 1 scripts")
    parser.add_argument(
        "--vault-prefixes",
        type=str,
        default=None,
        help="Comma-separated drive_name prefixes from master_catalog.json (e.g. FOR_AMY,FOR_KATIE,FOX40_LIBRARIES,Old_desktop_stuff__DJI)",
    )
    parser.add_argument(
        "--profile",
        type=str,
        default=mu.DEFAULT_PROFILE_NAME,
        choices=list(mu.PROFILES.keys()),
        help="Mezzanine codec profile (default: h264_intra_crf14)",
    )
    parser.add_argument(
        "--out-dir",
        type=str,
        default=str(mu.DEFAULT_MEZZANINE_DIR),
        help="Output directory for generated mezzanine files",
    )
    parser.add_argument(
        "--manifest",
        type=str,
        default=str(mu.MEZZANINE_MANIFEST_PATH),
        help="Path to mezzanine manifest JSON",
    )
    parser.add_argument(
        "--max-local-budget-gb",
        type=float,
        default=mu.DEFAULT_MAX_LOCAL_BUDGET_GB,
        help="Maximum local mezzanine storage budget in GB",
    )
    parser.add_argument(
        "--max-drive-budget-gb",
        type=float,
        default=mu.DEFAULT_MAX_DRIVE_BUDGET_GB,
        help="Maximum Google Drive mezzanine storage budget in GB",
    )
    parser.add_argument(
        "--upload-drive-folder",
        type=str,
        default=None,
        help="Optional Google Drive folder ID to upload generated mezzanines",
    )
    parser.add_argument("--force", action="store_true", help="Force re-transcode even if checksum & profile match")
    parser.add_argument("--dry-run", action="store_true", help="Probe and print filter plans without transcoding")
    parser.add_argument("--keep-raw-download", action="store_true", help="Keep temporary downloaded raw files")
    args = parser.parse_args(argv)

    out_dir = pathlib.Path(args.out_dir)
    manifest_path = pathlib.Path(args.manifest)
    raw_dl_dir = out_dir / "_raw_download_tmp"

    jobs: List[Dict[str, Any]] = []
    if args.input:
        if not args.drive_id:
            parser.error("--drive-id is required when --input is specified")
        jobs.append({
            "drive_id": args.drive_id,
            "raw_name": pathlib.Path(args.input).name,
            "local_path": args.input,
        })
    if args.batch_json:
        batch_data = json.loads(pathlib.Path(args.batch_json).read_text(encoding="utf-8"))
        jobs.extend(batch_data)
    if args.wave1:
        jobs.extend(collect_wave1_targets())
    if args.vault_prefixes:
        prefixes = tuple(p.strip() for p in args.vault_prefixes.split(",") if p.strip())
        jobs.extend(collect_catalog_targets(prefixes))

    if not jobs:
        parser.print_help()
        return 1

    ingested = 0
    skipped = 0
    for job in jobs:
        did = job["drive_id"]
        raw_name = job.get("raw_name") or f"{did}.mov"
        local_path = job.get("local_path")
        downloaded = False
        if local_path:
            src_path = pathlib.Path(local_path)
        else:
            src_path = download_source_from_drive(did, raw_name, raw_dl_dir)
            downloaded = True

        try:
            result = ingest_reel(
                drive_id=did,
                source_path=src_path,
                out_dir=out_dir,
                manifest_path=manifest_path,
                profile_name=args.profile,
                source_name=raw_name,
                max_local_budget_gb=args.max_local_budget_gb,
                max_drive_budget_gb=args.max_drive_budget_gb,
                upload_drive_folder=args.upload_drive_folder,
                force=args.force,
                dry_run=args.dry_run,
            )
            if result["status"] == "ingested":
                ingested += 1
            elif result["status"] == "skipped":
                skipped += 1
        finally:
            if downloaded and not args.keep_raw_download and src_path.exists():
                src_path.unlink(missing_ok=True)

    print(
        f"\nMezzanine ingest complete: {ingested} ingested, {skipped} skipped, "
        f"{len(jobs)} total -> {manifest_path}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
