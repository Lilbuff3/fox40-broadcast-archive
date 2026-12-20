import argparse
import concurrent.futures
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

try:
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover - optional when only probing/syncing
    Image = None
    ImageDraw = None

GDRIVE_BIN = shutil.which("gdrive") or "gdrive"
FFPROBE_BIN = shutil.which("ffprobe") or "ffprobe"
FFMPEG_BIN = shutil.which("ffmpeg") or "ffmpeg"

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG_PATH = REPO_ROOT / "catalog" / "master_catalog.json"
RESULTS_JSON = REPO_ROOT / "catalog" / "vault_75_audit_results.json"
DOCS_DIR = REPO_ROOT / "docs"
DEFAULT_WORK_ROOT = pathlib.Path(tempfile.gettempdir()) / "fox40_vault_audit"
CONTACTS_DIR = DEFAULT_WORK_ROOT / "contacts"
TEMP_DL_DIR = DEFAULT_WORK_ROOT / "temp_dl"

VIDEO_EXTENSIONS = (".mov", ".mp4", ".mxf", ".mpg", ".avi")
STUB_SIZE_THRESHOLD_BYTES = 10_240

TIER_1 = "Tier 1: Crown Jewels"
TIER_2 = "Tier 2: High Significance"
TIER_3 = "Tier 3: Daily / Stock"
ALL_TIERS = (TIER_1, TIER_2, TIER_3)
DEFAULT_TIERS = (TIER_1, TIER_2)

TIER_ALIASES = {
    "1": TIER_1,
    "tier1": TIER_1,
    "tier 1": TIER_1,
    "tier 1: crown jewels": TIER_1,
    "crown jewels": TIER_1,
    "2": TIER_2,
    "tier2": TIER_2,
    "tier 2": TIER_2,
    "tier 2: high significance": TIER_2,
    "high significance": TIER_2,
    "3": TIER_3,
    "tier3": TIER_3,
    "tier 3": TIER_3,
    "tier 3: daily / stock": TIER_3,
    "daily / stock": TIER_3,
}

REQUIRED_TELEMETRY_FIELDS = (
    "video_codec",
    "codec_tag",
    "width",
    "height",
    "fps",
    "field_order",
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
    "audio_streams",
)

PRO_RES_TAGS = {"apcn", "apch", "apcs", "apco", "ap4h", "ap4x"}
INTERLACED_FIELD_ORDERS = {"tt", "bb", "tb", "bt"}

lock = threading.Lock()


def parse_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    s = str(value).strip()
    if not s or s.upper() == "N/A":
        return None
    try:
        return int(s)
    except ValueError:
        try:
            return int(float(s))
        except ValueError:
            return None


def clean_slug(name: str) -> str:
    base = pathlib.Path(name).stem
    base = re.sub(r"[^A-Za-z0-9_-]+", "_", base)
    return base[:65]


def is_video_asset(asset: Dict[str, Any]) -> bool:
    name = (asset.get("drive_name") or asset.get("filename") or "").lower()
    return name.endswith(VIDEO_EXTENSIONS)


def is_video_stub(asset: Dict[str, Any], threshold: int = STUB_SIZE_THRESHOLD_BYTES) -> bool:
    if not is_video_asset(asset):
        return False
    size_bytes = parse_int(asset.get("size_bytes"))
    return size_bytes is not None and size_bytes < threshold


def normalize_tiers(tiers: Optional[Sequence[str]]) -> Tuple[str, ...]:
    if not tiers:
        return DEFAULT_TIERS
    resolved: List[str] = []
    for raw in tiers:
        for part in str(raw).split(","):
            key = part.strip().lower()
            if not key:
                continue
            if key == "all":
                return ALL_TIERS
            if key not in TIER_ALIASES:
                raise ValueError(
                    f"Unknown tier '{part}'. Use 1, 2, 3, all, or full tier name."
                )
            canonical = TIER_ALIASES[key]
            if canonical not in resolved:
                resolved.append(canonical)
    return tuple(resolved) if resolved else DEFAULT_TIERS


def select_target_assets(
    catalog: Sequence[Dict[str, Any]],
    tiers: Optional[Sequence[str]] = None,
    drive_ids: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """Select video assets from catalog by tier (default Tier 1 + Tier 2) or Drive ID."""
    videos = [a for a in catalog if is_video_asset(a)]
    drive_id_set = {d.strip() for d in (drive_ids or []) if d and d.strip()}

    if drive_id_set and not tiers:
        pool = [a for a in videos if a.get("drive_id") in drive_id_set]
    else:
        allowed_tiers = set(normalize_tiers(tiers))
        pool = [a for a in videos if a.get("tier") in allowed_tiers]
        if drive_id_set:
            pool = [a for a in pool if a.get("drive_id") in drive_id_set]

    seen = set()
    selected: List[Dict[str, Any]] = []
    for asset in pool:
        did = asset.get("drive_id")
        if not did or did in seen:
            continue
        seen.add(did)
        selected.append(asset)

    selected.sort(key=lambda x: parse_int(x.get("size_bytes")) or 0)
    return selected


def is_record_complete(record: Optional[Dict[str, Any]]) -> bool:
    """Return True if a cached telemetry record is quarantined or has all required fields."""
    if not isinstance(record, dict):
        return False
    if record.get("status") == "quarantined" or record.get("quarantined") is True:
        return True
    return all(field in record for field in REQUIRED_TELEMETRY_FIELDS)


def build_quarantine_record(
    idx: int,
    asset: Dict[str, Any],
    threshold: int = STUB_SIZE_THRESHOLD_BYTES,
) -> Dict[str, Any]:
    size_bytes = parse_int(asset.get("size_bytes")) or 0
    return {
        "index": idx,
        "drive_id": asset["drive_id"],
        "drive_name": asset["drive_name"],
        "parent_folder": asset.get("parent_folder"),
        "size_display": asset.get("size_display"),
        "size_bytes": size_bytes,
        "status": "quarantined",
        "quarantined": True,
        "quarantine_reason": f"Video stub under {threshold} bytes ({size_bytes} bytes)",
    }


def extract_audio_streams_metadata(streams: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    audio_meta: List[Dict[str, Any]] = []
    for s in streams:
        if s.get("codec_type") != "audio":
            continue
        audio_meta.append(
            {
                "index": s.get("index"),
                "codec_name": s.get("codec_name"),
                "codec_tag": s.get("codec_tag_string"),
                "channels": parse_int(s.get("channels")),
                "channel_layout": s.get("channel_layout"),
                "sample_rate": parse_int(s.get("sample_rate")),
                "bit_rate": parse_int(s.get("bit_rate")),
                "bits_per_sample": parse_int(
                    s.get("bits_per_sample") or s.get("bits_per_raw_sample")
                ),
            }
        )
    return audio_meta


def parse_ffprobe_metadata(
    meta: Dict[str, Any],
    asset: Dict[str, Any],
    idx: int,
    contact_path: pathlib.Path,
    mean_db: Optional[str] = None,
    max_db: Optional[str] = None,
    elapsed_sec: float = 0.0,
) -> Dict[str, Any]:
    fmt = meta.get("format", {}) or {}
    dur = float(fmt.get("duration", 0.0) or 0.0)
    tags = fmt.get("tags", {}) or {}
    streams = meta.get("streams", []) or []

    v_s = next((s for s in streams if s.get("codec_type") == "video"), {}) or {}
    audio_streams = extract_audio_streams_metadata(streams)
    primary_audio = audio_streams[0] if audio_streams else None

    bit_rate = parse_int(v_s.get("bit_rate"))
    if bit_rate is None:
        bit_rate = parse_int(fmt.get("bit_rate"))

    return {
        "index": idx,
        "drive_id": asset["drive_id"],
        "drive_name": asset["drive_name"],
        "parent_folder": asset.get("parent_folder"),
        "size_display": asset.get("size_display"),
        "size_bytes": asset.get("size_bytes"),
        "duration_sec": round(dur, 2),
        "duration_min": round(dur / 60.0, 2),
        "video_codec": v_s.get("codec_name"),
        "codec_tag": v_s.get("codec_tag_string"),
        "width": parse_int(v_s.get("width")),
        "height": parse_int(v_s.get("height")),
        "fps": v_s.get("r_frame_rate"),
        "avg_frame_rate": v_s.get("avg_frame_rate"),
        "field_order": v_s.get("field_order"),
        "pix_fmt": v_s.get("pix_fmt"),
        "color_space": v_s.get("color_space"),
        "color_primaries": v_s.get("color_primaries"),
        "color_transfer": v_s.get("color_transfer"),
        "sample_aspect_ratio": v_s.get("sample_aspect_ratio"),
        "display_aspect_ratio": v_s.get("display_aspect_ratio"),
        "bit_rate": bit_rate,
        "nb_frames": parse_int(v_s.get("nb_frames")),
        "audio_codec": primary_audio["codec_name"] if primary_audio else None,
        "audio_channels": (primary_audio["channels"] or 0) if primary_audio else 0,
        "audio_sample_rate": primary_audio["sample_rate"] if primary_audio else None,
        "audio_stream_count": len(audio_streams),
        "audio_streams": audio_streams,
        "mean_volume": mean_db,
        "max_volume": max_db,
        "creation_time": tags.get("creation_time"),
        "location": tags.get("location"),
        "contact_sheet": str(contact_path),
        "elapsed_sec": round(elapsed_sec, 1),
        "status": "ok",
    }


def load_results(results_path: pathlib.Path) -> Dict[str, Dict[str, Any]]:
    if not results_path.exists():
        return {}
    try:
        data = json.loads(results_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_results(results_path: pathlib.Path, results: Dict[str, Dict[str, Any]]) -> None:
    results_path.parent.mkdir(parents=True, exist_ok=True)
    results_path.write_text(json.dumps(results, indent=2), encoding="utf-8")


def inspect_one(
    idx: int,
    total: int,
    asset: Dict[str, Any],
    results: Dict[str, Dict[str, Any]],
    results_path: pathlib.Path = RESULTS_JSON,
    contacts_dir: pathlib.Path = CONTACTS_DIR,
    temp_dl_dir: pathlib.Path = TEMP_DL_DIR,
    dry_run: bool = False,
) -> Optional[Dict[str, Any]]:
    did = asset["drive_id"]
    dname = asset["drive_name"]
    slug = f"{idx:02d}_{clean_slug(dname)}"
    contact_path = contacts_dir / f"contact_{slug}.jpg"

    if is_video_stub(asset):
        size_bytes = parse_int(asset.get("size_bytes")) or 0
        print(
            f"[{idx:02d}/{total}] QUARANTINE (stub <{STUB_SIZE_THRESHOLD_BYTES} bytes, "
            f"{size_bytes} bytes): {dname}",
            flush=True,
        )
        rec = build_quarantine_record(idx, asset)
        if not dry_run:
            with lock:
                results[did] = rec
                save_results(results_path, results)
        return rec

    existing = results.get(did)
    if existing and is_record_complete(existing) and contact_path.exists():
        print(f"[{idx:02d}/{total}] SKIP (cached & complete): {dname}", flush=True)
        return existing

    if dry_run:
        reason = "re-probe (incomplete schema)" if existing else "new probe"
        print(f"[{idx:02d}/{total}] DRY-RUN ({reason}): {dname}", flush=True)
        return existing

    contacts_dir.mkdir(parents=True, exist_ok=True)
    work_dir = temp_dl_dir / slug
    work_dir.mkdir(parents=True, exist_ok=True)
    video_path = work_dir / dname

    t0 = time.time()
    try:
        dl_cmd = [GDRIVE_BIN, "readonly", "download", did, "--out", str(video_path)]
        subprocess.run(dl_cmd, check=True, capture_output=True, text=True)

        probe_cmd = [
            FFPROBE_BIN,
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-print_format",
            "json",
            str(video_path),
        ]
        pres = subprocess.run(probe_cmd, capture_output=True, text=True, check=True)
        meta = json.loads(pres.stdout)
        fmt = meta.get("format", {}) or {}
        dur = float(fmt.get("duration", 0.0) or 0.0)
        tags = fmt.get("tags", {}) or {}
        streams = meta.get("streams", []) or []
        v_s = next((s for s in streams if s.get("codec_type") == "video"), {}) or {}
        a_s = next((s for s in streams if s.get("codec_type") == "audio"), None)

        mean_db = None
        max_db = None
        if a_s and dur > 1.0:
            ss_a = min(5.0, max(0.0, dur * 0.1))
            vol_cmd = [
                FFMPEG_BIN,
                "-y",
                "-ss",
                f"{ss_a:.1f}",
                "-t",
                "30",
                "-i",
                str(video_path),
                "-af",
                "volumedetect",
                "-f",
                "null",
                os.devnull,
            ]
            vres = subprocess.run(vol_cmd, capture_output=True, text=True)
            for line in vres.stderr.splitlines():
                if "mean_volume:" in line:
                    mean_db = line.split("mean_volume:")[-1].strip()
                elif "max_volume:" in line:
                    max_db = line.split("max_volume:")[-1].strip()

        # Extract 12 frames (4x3 grid of 480x270 tiles = 1920x810 + 50px header = 1920x860)
        num_frames = 12
        extracted = []
        for i in range(num_frames):
            ts = (
                max(0.5, min(max(0.5, dur - 0.5), (dur * (i + 0.5)) / num_frames))
                if dur > 1.0
                else 0.0
            )
            f_jpg = work_dir / f"f_{i:02d}.jpg"
            ff_cmd = [
                FFMPEG_BIN,
                "-y",
                "-ss",
                f"{ts:.2f}",
                "-i",
                str(video_path),
                "-vf",
                "bwdif=mode=0:parity=-1:deint=0,scale=480:270:force_original_aspect_ratio=decrease,pad=480:270:(ow-iw)/2:(oh-ih)/2",
                "-frames:v",
                "1",
                "-q:v",
                "3",
                str(f_jpg),
            ]
            subprocess.run(ff_cmd, capture_output=True)
            if f_jpg.exists():
                extracted.append((ts, f_jpg))

        if extracted and Image is not None and ImageDraw is not None:
            grid = Image.new("RGB", (480 * 4, 270 * 3 + 50), (18, 18, 22))
            draw = ImageDraw.Draw(grid)
            v_info = (
                f"{v_s.get('codec_name', '?')} {v_s.get('width', '?')}x{v_s.get('height', '?')} "
                f"@ {v_s.get('r_frame_rate', '?')} ({v_s.get('field_order', 'prog')})"
            )
            a_info = (
                f"{a_s.get('codec_name')} {a_s.get('channels')}ch (mean {mean_db}, max {max_db})"
                if a_s
                else "SILENT (No Audio)"
            )
            c_time = str(tags.get("creation_time", "unknown-date"))[:19]
            loc = tags.get("location", "")
            header_txt = (
                f"[{idx:02d}/{total}] {dname} | {dur / 60:.1f}m ({dur:.0f}s) | "
                f"{asset.get('size_display', '')} | {v_info} | Audio: {a_info} | "
                f"TagDate: {c_time} {loc}"
            )
            draw.text((12, 16), header_txt, fill=(255, 235, 100))

            for f_i, (ts, jpg_p) in enumerate(extracted[:12]):
                r = f_i // 4
                c = f_i % 4
                x0 = c * 480
                y0 = 50 + r * 270
                with Image.open(jpg_p) as im:
                    grid.paste(im, (x0, y0))
                m_s = f"{int(ts // 60):02d}:{int(ts % 60):02d}"
                draw.rectangle([x0 + 6, y0 + 6, x0 + 96, y0 + 28], fill=(0, 0, 0))
                draw.text((x0 + 10, y0 + 9), f"#{f_i + 1} {m_s}", fill=(255, 230, 0))
            grid.save(contact_path, quality=86)

        rec = parse_ffprobe_metadata(
            meta=meta,
            asset=asset,
            idx=idx,
            contact_path=contact_path,
            mean_db=mean_db,
            max_db=max_db,
            elapsed_sec=time.time() - t0,
        )
        with lock:
            results[did] = rec
            save_results(results_path, results)

        print(
            f"[{idx:02d}/{total}] OK ({rec['elapsed_sec']}s): {dname} -> "
            f"{dur / 60:.1f}m, {rec['width']}x{rec['height']}, audio={mean_db}/{max_db}",
            flush=True,
        )
        return rec
    except Exception as e:
        print(f"[{idx:02d}/{total}] ERROR on {dname}: {e}", flush=True)
        return None
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def derive_canonical_format(
    probe_record: Dict[str, Any],
    asset: Optional[Dict[str, Any]] = None,
) -> Optional[Tuple[str, str]]:
    """Derive canonical (format, quality_badge) labels from verified FFprobe telemetry."""
    if not probe_record:
        return None
    if probe_record.get("status") == "quarantined" or probe_record.get("quarantined") is True:
        return None

    v_codec = str(probe_record.get("video_codec") or "").lower()
    c_tag = str(probe_record.get("codec_tag") or "").lower()
    width = parse_int(probe_record.get("width")) or 0
    height = parse_int(probe_record.get("height")) or 0
    field_order = str(probe_record.get("field_order") or "").lower()
    fps = str(probe_record.get("fps") or "")
    a_codec = str(probe_record.get("audio_codec") or "").lower()

    drive_name = str(
        probe_record.get("drive_name") or (asset or {}).get("drive_name") or ""
    ).lower()
    existing_fmt = str((asset or {}).get("format") or "").lower()
    is_drone = "dji" in drive_name or "drone" in existing_fmt
    is_interlaced = field_order in INTERLACED_FIELD_ORDERS

    if not v_codec:
        if a_codec:
            return ("Audio 48kHz", "Audio 48kHz")
        return None

    if v_codec == "rawvideo" or c_tag == "2vuy":
        return ("Uncompressed 8-bit YUV", "Uncompressed 8-bit YUV")

    if v_codec == "prores" or c_tag in PRO_RES_TAGS:
        return ("Apple ProRes 422", "Apple ProRes 422")

    if is_drone:
        if width >= 3840 or height >= 2160:
            return ("4K Drone", "4K Drone")
        if width >= 2560 or height >= 1440:
            return ("2.7K Drone", "2.7K Drone")
        if width >= 1920 or height >= 1080:
            return ("1080p Drone", "1080p Drone")
        if height > 0:
            label = f"{height}p Drone"
            return (label, label)

    if width >= 3840 or height >= 2160:
        return ("4K Broadcast", "4K Broadcast")

    if width >= 1920 or height >= 1080:
        label = "1080i Broadcast" if is_interlaced else "1080p Broadcast"
        return (label, label)

    if width >= 1280 or height >= 720:
        if is_interlaced:
            return ("720i Broadcast", "720i Broadcast")
        if fps in {"60000/1001", "60/1", "60", "59.94"}:
            return ("720p60 Broadcast", "720p60 Broadcast")
        return ("720p Broadcast", "720p Broadcast")

    if height > 0:
        label = "480i Broadcast" if is_interlaced else "480p Broadcast"
        return (label, label)

    return None


def check_doc_drive_ids(
    catalog: Sequence[Dict[str, Any]],
    docs_dir: Optional[pathlib.Path] = DOCS_DIR,
) -> Dict[str, Any]:
    """Check source reel Drive IDs cited in archive audit docs against master_catalog.json."""
    by_did = {c.get("drive_id"): c for c in catalog if c.get("drive_id")}
    doc_files = [
        "00_archive_state_and_catalog_audit.md",
        "02_complete_103_vault_visual_audit.md",
    ]
    missing_refs: List[Dict[str, str]] = []
    checked_count = 0

    # Match source vault filenames (.mov/.MOV) paired with a backtick-quoted Drive ID on the same line
    reel_id_pattern = re.compile(
        r"`([^`]*\.(?:mov|MOV))`[^\n]*?`([A-Za-z0-9_-]{25,})`"
    )

    if docs_dir and docs_dir.exists():
        for fname in doc_files:
            fpath = docs_dir / fname
            if not fpath.exists():
                continue
            for lineno, line in enumerate(
                fpath.read_text(encoding="utf-8", errors="ignore").splitlines(), 1
            ):
                for m in reel_id_pattern.finditer(line):
                    reel_name, did = m.group(1), m.group(2)
                    checked_count += 1
                    if did not in by_did:
                        missing_refs.append(
                            {
                                "doc": fname,
                                "line": str(lineno),
                                "reel_name": reel_name,
                                "drive_id": did,
                            }
                        )

    blooper1 = next(
        (
            c
            for c in catalog
            if "BLOOPER1" in str(c.get("drive_name") or "").upper()
        ),
        None,
    )
    return {
        "checked_doc_reel_refs": checked_count,
        "missing_drive_ids": missing_refs,
        "blooper1_canonical": (
            {
                "id": blooper1["id"],
                "drive_name": blooper1["drive_name"],
                "drive_id": blooper1["drive_id"],
            }
            if blooper1
            else None
        ),
    }


def build_reconciliation_summary(
    catalog: Sequence[Dict[str, Any]],
    results: Dict[str, Dict[str, Any]],
    format_changes: Sequence[Dict[str, Any]],
    quarantined_stubs: Sequence[Dict[str, Any]],
    docs_dir: Optional[pathlib.Path] = DOCS_DIR,
) -> Dict[str, Any]:
    """Build structured reconciliation summary for archive docs alignment."""
    vuy_catalog = [
        c for c in catalog if c.get("format") == "Uncompressed 8-bit YUV"
    ]
    vuy_verified = [
        r
        for r in results.values()
        if str(r.get("video_codec") or "").lower() == "rawvideo"
        or str(r.get("codec_tag") or "").lower() == "2vuy"
    ]

    dji_catalog = [
        c
        for c in catalog
        if "dji" in str(c.get("drive_name") or "").lower()
        or "drone" in str(c.get("format") or "").lower()
    ]
    dji_resolutions: Dict[str, int] = {}
    dji_audited = 0
    for c in dji_catalog:
        rec = results.get(c.get("drive_id", ""))
        if rec and rec.get("width") and rec.get("height"):
            dji_audited += 1
            res = f"{rec['width']}x{rec['height']}"
            dji_resolutions[res] = dji_resolutions.get(res, 0) + 1

    tier_coverage: Dict[str, Dict[str, int]] = {}
    for tier in DEFAULT_TIERS:
        tier_vids = [
            c for c in catalog if is_video_asset(c) and c.get("tier") == tier
        ]
        stubs = [c for c in tier_vids if is_video_stub(c)]
        usable = [c for c in tier_vids if not is_video_stub(c)]
        audited = [c for c in usable if c.get("drive_id") in results]
        complete = [
            c for c in audited if is_record_complete(results.get(c["drive_id"]))
        ]
        tier_coverage[tier] = {
            "total_videos": len(tier_vids),
            "usable_videos": len(usable),
            "stubs": len(stubs),
            "audited": len(audited),
            "complete_schema": len(complete),
        }

    stubs_by_tier: Dict[str, int] = {}
    for s in quarantined_stubs:
        t = s.get("tier") or "Unknown"
        stubs_by_tier[t] = stubs_by_tier.get(t, 0) + 1

    drive_id_checks = check_doc_drive_ids(catalog, docs_dir=docs_dir)

    return {
        "audited_records_count": len(results),
        "format_mismatches_count": len(format_changes),
        "format_changes": list(format_changes),
        "quarantined_stubs_count": len(quarantined_stubs),
        "quarantined_stubs_by_tier": stubs_by_tier,
        "vuy_masters": {
            "catalog_count": len(vuy_catalog),
            "ffprobe_verified_count": len(vuy_verified),
            "catalog_ids": [c["id"] for c in vuy_catalog],
        },
        "dji_drones": {
            "catalog_count": len(dji_catalog),
            "audited_count": dji_audited,
            "unaudited_count": len(dji_catalog) - dji_audited,
            "verified_resolutions": dji_resolutions,
        },
        "tier_coverage": tier_coverage,
        "drive_id_checks": drive_id_checks,
    }


def print_reconciliation_summary(summary: Dict[str, Any], dry_run: bool = False) -> None:
    mode = "DRY-RUN" if dry_run else "APPLIED"
    print("\n" + "=" * 78)
    print(f"CATALOG SYNC & RECONCILIATION SUMMARY ({mode})")
    print("=" * 78)
    print(f"Audited FFprobe records inspected : {summary['audited_records_count']}")
    print(f"Format label mismatches detected  : {summary['format_mismatches_count']}")
    for ch in summary["format_changes"]:
        print(
            f"  - {ch['id']} ({ch['drive_name']}): "
            f"'{ch['old_format']}' -> '{ch['new_format']}' "
            f"[{ch['video_codec']}/{ch['codec_tag']} {ch['width']}x{ch['height']} {ch['field_order']}]"
        )

    print(
        f"\nQuarantined <10 KB video stubs    : {summary['quarantined_stubs_count']} "
        f"({summary['quarantined_stubs_by_tier']})"
    )

    vuy = summary["vuy_masters"]
    print(
        f"\nUncompressed 2vuy masters         : {vuy['catalog_count']} in catalog, "
        f"{vuy['ffprobe_verified_count']} FFprobe-verified ({', '.join(vuy['catalog_ids'])})"
    )

    dji = summary["dji_drones"]
    print(
        f"DJI drone reels                   : {dji['catalog_count']} in catalog, "
        f"{dji['audited_count']} audited, {dji['unaudited_count']} pending | "
        f"verified resolutions: {dji['verified_resolutions']}"
    )

    print("\nTier 1 & Tier 2 Audit Coverage:")
    for tier, cov in summary["tier_coverage"].items():
        print(
            f"  - {tier}: {cov['total_videos']} total videos "
            f"({cov['usable_videos']} usable, {cov['stubs']} stubs) | "
            f"{cov['audited']} audited, {cov['complete_schema']} full-schema"
        )

    checks = summary["drive_id_checks"]
    print(
        f"\nDoc Drive ID Verification         : checked {checks['checked_doc_reel_refs']} "
        f"source reel references, {len(checks['missing_drive_ids'])} missing"
    )
    for miss in checks["missing_drive_ids"]:
        print(
            f"  - MISSING in {miss['doc']}:{miss['line']}: "
            f"{miss['reel_name']} -> {miss['drive_id']}"
        )
    if checks["blooper1_canonical"]:
        b1 = checks["blooper1_canonical"]
        print(
            f"  - Canonical BLOOPER1            : {b1['id']} "
            f"{b1['drive_name']} ({b1['drive_id']})"
        )
    print("=" * 78)


def sync_catalog(
    catalog_path: pathlib.Path = CATALOG_PATH,
    results_path: pathlib.Path = RESULTS_JSON,
    dry_run: bool = False,
    docs_dir: Optional[pathlib.Path] = DOCS_DIR,
) -> Dict[str, Any]:
    """Sync verified FFprobe format labels and stub quarantine flags into master_catalog.json."""
    catalog: List[Dict[str, Any]] = json.loads(catalog_path.read_text(encoding="utf-8"))
    results = load_results(results_path)

    format_changes: List[Dict[str, Any]] = []
    quarantined_stubs: List[Dict[str, Any]] = []
    mutated = False

    for asset in catalog:
        did = asset.get("drive_id")
        if is_video_stub(asset):
            size_bytes = parse_int(asset.get("size_bytes")) or 0
            reason = f"Video stub under {STUB_SIZE_THRESHOLD_BYTES} bytes ({size_bytes} bytes)"
            quarantined_stubs.append(
                {
                    "id": asset.get("id"),
                    "tier": asset.get("tier"),
                    "drive_id": did,
                    "drive_name": asset.get("drive_name"),
                    "size_bytes": size_bytes,
                }
            )
            if asset.get("quarantined") is not True or asset.get("quarantine_reason") != reason:
                mutated = True
                if not dry_run:
                    asset["quarantined"] = True
                    asset["quarantine_reason"] = reason
            continue

        rec = results.get(did) if did else None
        if not rec:
            continue

        derived = derive_canonical_format(rec, asset=asset)
        if not derived:
            continue

        new_fmt, new_badge = derived
        old_fmt = asset.get("format")
        old_badge = asset.get("quality_badge")
        if old_fmt != new_fmt or old_badge != new_badge:
            format_changes.append(
                {
                    "id": asset.get("id"),
                    "drive_id": did,
                    "drive_name": asset.get("drive_name"),
                    "old_format": old_fmt,
                    "new_format": new_fmt,
                    "old_quality_badge": old_badge,
                    "new_quality_badge": new_badge,
                    "video_codec": rec.get("video_codec"),
                    "codec_tag": rec.get("codec_tag"),
                    "width": rec.get("width"),
                    "height": rec.get("height"),
                    "field_order": rec.get("field_order"),
                }
            )
            mutated = True
            if not dry_run:
                asset["format"] = new_fmt
                asset["quality_badge"] = new_badge

    if not dry_run and mutated:
        catalog_path.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")

    summary = build_reconciliation_summary(
        catalog=catalog,
        results=results,
        format_changes=format_changes,
        quarantined_stubs=quarantined_stubs,
        docs_dir=docs_dir,
    )
    print_reconciliation_summary(summary, dry_run=dry_run)
    return summary


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Audit FOX40 Broadcast Archive video masters with FFprobe and optionally "
            "sync verified format labels and stub quarantines into catalog/master_catalog.json."
        )
    )
    parser.add_argument(
        "--tier",
        action="append",
        dest="tiers",
        help=(
            "Filter by catalog tier (1, 2, 3, all, or full tier name). "
            "Repeatable or comma-separated. Defaults to Tier 1 and Tier 2."
        ),
    )
    parser.add_argument(
        "--drive-id",
        action="append",
        dest="drive_ids",
        help="Filter to specific Google Drive ID(s). Repeatable.",
    )
    parser.add_argument(
        "--catalog",
        type=pathlib.Path,
        default=CATALOG_PATH,
        help=f"Path to master_catalog.json (default: {CATALOG_PATH})",
    )
    parser.add_argument(
        "--results",
        type=pathlib.Path,
        default=RESULTS_JSON,
        help=f"Path to vault_75_audit_results.json (default: {RESULTS_JSON})",
    )
    parser.add_argument(
        "--work-dir",
        type=pathlib.Path,
        default=DEFAULT_WORK_ROOT,
        help=f"Working directory for temp downloads and contact sheets (default: {DEFAULT_WORK_ROOT})",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Number of concurrent download/probe workers (default: 4).",
    )
    parser.add_argument(
        "--sync-catalog",
        action="store_true",
        help=(
            "Sync verified FFprobe format labels and <10 KB stub quarantines into "
            "catalog/master_catalog.json and emit a reconciliation summary."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview audit actions or catalog sync changes without writing to disk.",
    )
    return parser


def run_audit(
    catalog_path: pathlib.Path = CATALOG_PATH,
    results_path: pathlib.Path = RESULTS_JSON,
    work_dir: pathlib.Path = DEFAULT_WORK_ROOT,
    tiers: Optional[Sequence[str]] = None,
    drive_ids: Optional[Sequence[str]] = None,
    workers: int = 4,
    dry_run: bool = False,
) -> Dict[str, Any]:
    assets = json.loads(catalog_path.read_text(encoding="utf-8"))
    todo = select_target_assets(assets, tiers=tiers, drive_ids=drive_ids)
    results = load_results(results_path)

    contacts_dir = work_dir / "contacts"
    temp_dl_dir = work_dir / "temp_dl"

    total = len(todo)
    stub_count = sum(1 for a in todo if is_video_stub(a))
    usable_bytes = sum(
        (parse_int(a.get("size_bytes")) or 0) for a in todo if not is_video_stub(a)
    )
    print(
        f"Selected {total} video reels ({total - stub_count} usable, {stub_count} <10 KB stubs, "
        f"{usable_bytes / 1e9:.2f} GB)...",
        flush=True,
    )

    completed = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = [
            ex.submit(
                inspect_one,
                i + 1,
                total,
                asset,
                results,
                results_path,
                contacts_dir,
                temp_dl_dir,
                dry_run,
            )
            for i, asset in enumerate(todo)
        ]
        for fut in concurrent.futures.as_completed(futs):
            if fut.result() is not None:
                completed += 1

    print(
        f"\nALL DONE! Processed {completed} / {total} selected reels "
        f"({len(results)} total records in {results_path}).",
        flush=True,
    )
    return {
        "selected": total,
        "stubs": stub_count,
        "completed": completed,
        "total_results": len(results),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.sync_catalog:
        sync_catalog(
            catalog_path=args.catalog,
            results_path=args.results,
            dry_run=args.dry_run,
            docs_dir=DOCS_DIR,
        )
        return 0

    run_audit(
        catalog_path=args.catalog,
        results_path=args.results,
        work_dir=args.work_dir,
        tiers=args.tiers,
        drive_ids=args.drive_ids,
        workers=args.workers,
        dry_run=args.dry_run,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
