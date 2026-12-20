"""
Shared mezzanine probing, filtergraph construction, manifest I/O, and
square-pixel framing utilities for the FOX40 Broadcast Archive pipeline.
"""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import shutil
import subprocess
from datetime import datetime, timezone
from fractions import Fraction
from typing import Any, Dict, Optional, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
MEZZANINE_MANIFEST_PATH = REPO_ROOT / "catalog" / "mezzanine_manifest.json"
DEFAULT_MEZZANINE_DIR = pathlib.Path(
    os.environ.get(
        "FOX40_MEZZANINE_DIR",
        r"C:\Users\adam\AppData\Local\Temp\fox40_mezzanine_tier"
        if os.name == "nt"
        else "/tmp/fox40_mezzanine_tier",
    )
)

DEFAULT_PROFILE_NAME = "h264_intra_crf14"
PROFILES: Dict[str, Dict[str, Any]] = {
    "h264_intra_crf14": {
        "profile_version": "mezzanine_v1_h264_intra_crf14_5994p",
        "extension": ".mov",
        "video_codec": "libx264",
        "video_args": [
            "-c:v", "libx264",
            "-profile:v", "high422",
            "-pix_fmt", "yuv422p",
            "-crf", "14",
            "-g", "1",
            "-keyint_min", "1",
            "-preset", "veryfast",
            "-field_order", "progressive",
            "-movflags", "+faststart",
        ],
        "audio_args": ["-c:a", "pcm_s16le", "-ar", "48000"],
        "estimated_mb_per_sec": 8.0,
    },
    "prores_lt": {
        "profile_version": "mezzanine_v1_prores422lt_5994p",
        "extension": ".mov",
        "video_codec": "prores_ks",
        "video_args": [
            "-c:v", "prores_ks",
            "-profile:v", "1",
            "-vendor", "apl0",
            "-pix_fmt", "yuv422p10le",
            "-field_order", "progressive",
        ],
        "audio_args": ["-c:a", "pcm_s16le", "-ar", "48000"],
        "estimated_mb_per_sec": 13.0,
    },
}

DEFAULT_PROFILE_VERSION = PROFILES[DEFAULT_PROFILE_NAME]["profile_version"]

# Existing raw archive footprint documented in AGENTS.md:L67
ARCHIVE_FOOTPRINT_GB = 471.21
DEFAULT_MAX_LOCAL_BUDGET_GB = 100.0
DEFAULT_MAX_DRIVE_BUDGET_GB = 150.0

BFF_FIELD_ORDERS = {"bt", "bb", "bff"}
TFF_FIELD_ORDERS = {"tt", "tb", "tff"}
PROGRESSIVE_FIELD_ORDERS = {"", "progressive", "unknown"}


def get_ffprobe_bin() -> str:
    return shutil.which("ffprobe") or r"C:\ProgramData\chocolatey\bin\ffprobe.exe"


def get_ffmpeg_bin() -> str:
    return shutil.which("ffmpeg") or r"C:\ProgramData\chocolatey\bin\ffmpeg.exe"


def get_gdrive_bin() -> str:
    return shutil.which("gdrive") or "gdrive"


def resolve_drawtext_font(font_name: str = "arialbd.ttf") -> str:
    """
    Returns an FFmpeg-escaped fontfile path. Uses Windows Fonts when available,
    falling back to DejaVu Sans on Linux/POSIX environments.
    """
    win_map = {
        "arialbd.ttf": pathlib.Path(r"C:\Windows\Fonts\arialbd.ttf"),
        "lucon.ttf": pathlib.Path(r"C:\Windows\Fonts\lucon.ttf"),
        "consolab.ttf": pathlib.Path(r"C:\Windows\Fonts\consolab.ttf"),
    }
    linux_fallbacks = [
        pathlib.Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        pathlib.Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"),
        pathlib.Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    win_candidate = win_map.get(font_name, pathlib.Path(rf"C:\Windows\Fonts\{font_name}"))
    if os.name == "nt" or win_candidate.exists():
        return str(win_candidate).replace("\\", "/").replace(":", "\\:")
    for cand in linux_fallbacks:
        if cand.exists():
            return str(cand).replace("\\", "/").replace(":", "\\:")
    return str(win_candidate).replace("\\", "/").replace(":", "\\:")


def parse_ratio(ratio_str: Optional[str]) -> Optional[Fraction]:
    if not ratio_str:
        return None
    s = str(ratio_str).strip()
    if not s or s.upper() in ("N/A", "UNKNOWN"):
        return None
    sep = ":" if ":" in s else ("/" if "/" in s else None)
    if not sep:
        return None
    parts = s.split(sep)
    if len(parts) != 2:
        return None
    try:
        num = int(parts[0])
        den = int(parts[1])
    except ValueError:
        return None
    if num <= 0 or den <= 0:
        return None
    return Fraction(num, den)


def probe_video_stream(
    media_path: pathlib.Path | str,
    ffprobe_bin: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Probes a media file with ffprobe for field_order, sample_aspect_ratio,
    width, height, r_frame_rate, codec metadata, duration, and audio presence.
    """
    ffprobe = ffprobe_bin or get_ffprobe_bin()
    cmd = [
        ffprobe,
        "-v", "error",
        "-show_format",
        "-show_streams",
        "-of", "json",
        str(media_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    meta = json.loads(res.stdout)
    streams = meta.get("streams", [])
    fmt = meta.get("format", {})

    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not v_stream:
        raise RuntimeError(f"No video stream found in {media_path}")
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration = float(v_stream.get("duration") or fmt.get("duration") or 0.0)
    return {
        "width": int(v_stream.get("width", 0)),
        "height": int(v_stream.get("height", 0)),
        "field_order": (v_stream.get("field_order") or "").strip().lower(),
        "sample_aspect_ratio": (v_stream.get("sample_aspect_ratio") or "").strip(),
        "display_aspect_ratio": (v_stream.get("display_aspect_ratio") or "").strip(),
        "r_frame_rate": (v_stream.get("r_frame_rate") or "").strip(),
        "codec_name": v_stream.get("codec_name"),
        "codec_tag_string": v_stream.get("codec_tag_string"),
        "pix_fmt": v_stream.get("pix_fmt"),
        "duration_sec": round(duration, 3),
        "has_audio": a_stream is not None,
        "audio_codec": a_stream.get("codec_name") if a_stream else None,
        "audio_channels": int(a_stream.get("channels", 0)) if a_stream else 0,
    }


def resolve_deinterlace_filter(field_order: Optional[str], mode: int = 1) -> Optional[str]:
    """
    Returns parity-explicit bwdif filter for interlaced sources, or None for progressive.
    - bt / bb / bff -> bwdif=mode=<mode>:parity=bff:deint=0
    - tt / tb / tff -> bwdif=mode=<mode>:parity=tff:deint=0
    - progressive / empty / unknown -> None
    """
    fo = (field_order or "").strip().lower()
    if fo in BFF_FIELD_ORDERS:
        return f"bwdif=mode={mode}:parity=bff:deint=0"
    if fo in TFF_FIELD_ORDERS:
        return f"bwdif=mode={mode}:parity=tff:deint=0"
    if fo in PROGRESSIVE_FIELD_ORDERS:
        return None
    return None


def resolve_effective_sar(
    width: int,
    height: int,
    sar_str: Optional[str],
) -> Tuple[Fraction, bool]:
    """
    Resolves the effective Sample Aspect Ratio for a source stream.
    Applies a 10:11 NTSC fallback for 720x486 reels when SAR is missing, N/A, 0:1, or 1:1.
    Returns (sar_fraction, fallback_applied).
    """
    parsed = parse_ratio(sar_str)
    if width == 720 and height == 486:
        if parsed is None or parsed == Fraction(1, 1):
            return Fraction(10, 11), True
        return parsed, False
    if parsed is None:
        return Fraction(1, 1), False
    return parsed, False


def round_even(value: float) -> int:
    v = int(round(value))
    if v < 2:
        return 2
    return v - (v % 2)


def build_mezzanine_vf(probe_info: Dict[str, Any]) -> Dict[str, Any]:
    """
    Constructs the exact FFmpeg video filtergraph for mezzanine normalization:
    1. Parity-explicit bwdif ONLY for interlaced inputs (bt -> bff, tt -> tff).
    2. Square-pixel SAR normalization via scale=iw*sar:ih:flags=lanczos,setsar=1
       (using even-dimension truncation and 10:11 fallback for 720x486 NTSC reels).
    3. Uniform 60000/1001 fps progressive cadence.
    """
    width = int(probe_info["width"])
    height = int(probe_info["height"])
    field_order = probe_info.get("field_order", "")
    sar_str = probe_info.get("sample_aspect_ratio", "")

    deint_filter = resolve_deinterlace_filter(field_order, mode=1)
    effective_sar, sar_fallback = resolve_effective_sar(width, height, sar_str)

    parts = []
    if deint_filter:
        parts.append(deint_filter)

    if sar_fallback:
        parts.append(f"setsar={effective_sar.numerator}/{effective_sar.denominator}")

    # Normalize to square pixels (1:1 SAR) with even dimensions for 4:2:2 / 4:2:0 codecs
    parts.append("scale=trunc(iw*sar/2)*2:trunc(ih/2)*2:flags=lanczos")
    parts.append("setsar=1")
    parts.append("fps=60000/1001")

    target_w = int((width * effective_sar.numerator) // effective_sar.denominator)
    target_w = max(2, target_w - (target_w % 2))
    target_h = max(2, height - (height % 2))
    dar_frac = Fraction(target_w, target_h)

    return {
        "vf": ",".join(parts),
        "deinterlace_applied": deint_filter,
        "effective_sar": f"{effective_sar.numerator}:{effective_sar.denominator}",
        "sar_fallback_applied": sar_fallback,
        "target_width": target_w,
        "target_height": target_h,
        "display_aspect_ratio": f"{dar_frac.numerator}:{dar_frac.denominator}",
        "display_aspect_ratio_float": round(target_w / target_h, 6),
    }


def build_contact_sheet_vf(
    tile_w: int,
    tile_h: int,
    field_order: Optional[str] = None,
    width: Optional[int] = None,
    height: Optional[int] = None,
    sar: Optional[str] = None,
    is_mezzanine: bool = False,
) -> str:
    """
    Builds a contact-sheet tile filtergraph.
    - For verified square-pixel progressive mezzanines: zero bwdif, zero SAR correction.
    - For raw vault inputs: gates bwdif=mode=0:parity={bff|tff}:deint=0 on field_order
      and applies 10:11 SAR correction for 720x486 NTSC reels.
    """
    parts = []
    if not is_mezzanine:
        deint = resolve_deinterlace_filter(field_order, mode=0)
        if deint:
            parts.append(deint)
        if width and height:
            eff_sar, fallback = resolve_effective_sar(int(width), int(height), sar)
            if fallback:
                parts.append(f"setsar={eff_sar.numerator}/{eff_sar.denominator}")
            if eff_sar != Fraction(1, 1):
                parts.append("scale=trunc(iw*sar/2)*2:trunc(ih/2)*2:flags=lanczos,setsar=1")
    parts.append(f"scale={tile_w}:{tile_h}:force_original_aspect_ratio=decrease")
    parts.append(f"pad={tile_w}:{tile_h}:(ow-iw)/2:(oh-ih)/2")
    return ",".join(parts)


def compute_fitted_dimensions(dar: float, box_w: int, box_h: int) -> Tuple[int, int]:
    """
    Computes even (width, height) that fit inside (box_w, box_h) while preserving
    the recorded square-pixel display aspect ratio (dar = width / height).
    """
    if dar <= 0:
        dar = 4.0 / 3.0
    box_ar = box_w / box_h
    if dar >= box_ar:
        out_w = round_even(box_w)
        out_h = min(box_h, round_even(out_w / dar))
    else:
        out_h = round_even(box_h)
        out_w = min(box_w, round_even(out_h * dar))
    return out_w, out_h


def compute_sha256(file_path: pathlib.Path | str, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def empty_manifest(profile_name: str = DEFAULT_PROFILE_NAME) -> Dict[str, Any]:
    prof = PROFILES[profile_name]
    return {
        "schema_version": 1,
        "profile_version": prof["profile_version"],
        "codec": prof["video_codec"],
        "archive_footprint_gb": ARCHIVE_FOOTPRINT_GB,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "reels": {},
    }


def load_mezzanine_manifest(
    manifest_path: pathlib.Path | str = MEZZANINE_MANIFEST_PATH,
) -> Dict[str, Any]:
    path = pathlib.Path(manifest_path)
    if not path.exists():
        return empty_manifest()
    data = json.loads(path.read_text(encoding="utf-8"))
    if "reels" not in data or not isinstance(data["reels"], dict):
        data["reels"] = {}
    return data


def save_mezzanine_manifest(
    manifest: Dict[str, Any],
    manifest_path: pathlib.Path | str = MEZZANINE_MANIFEST_PATH,
) -> None:
    path = pathlib.Path(manifest_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest["updated_at"] = datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def get_mezzanine_entry(
    drive_id: str,
    manifest_path: pathlib.Path | str = MEZZANINE_MANIFEST_PATH,
) -> Optional[Dict[str, Any]]:
    manifest = load_mezzanine_manifest(manifest_path)
    return manifest.get("reels", {}).get(drive_id)


def resolve_mezzanine_input(
    drive_id: str,
    manifest_path: pathlib.Path | str = MEZZANINE_MANIFEST_PATH,
    cache_dir: Optional[pathlib.Path | str] = None,
    gdrive_bin: Optional[str] = None,
) -> Tuple[pathlib.Path, Dict[str, Any]]:
    """
    Resolves a verified square-pixel 59.94 fps mezzanine file for a source drive_id.
    1. Checks local mezzanine_path recorded in catalog/mezzanine_manifest.json.
    2. If absent locally but mezzanine_drive_id is recorded, downloads the mezzanine
       into cache_dir (never downloading or mutating raw archival vault sources).
    3. Raises RuntimeError if no mezzanine exists for drive_id.
    """
    entry = get_mezzanine_entry(drive_id, manifest_path=manifest_path)
    if not entry:
        raise RuntimeError(
            f"No mezzanine entry found for drive_id={drive_id} in {manifest_path}. "
            f"Run scripts/ingest_mezzanine.py first to normalize this reel."
        )

    local_path_str = entry.get("mezzanine_path")
    if local_path_str:
        local_path = pathlib.Path(local_path_str)
        if local_path.exists() and local_path.stat().st_size > 0:
            return local_path, entry

    mezz_drive_id = entry.get("mezzanine_drive_id")
    if mezz_drive_id:
        dest_dir = pathlib.Path(cache_dir) if cache_dir else DEFAULT_MEZZANINE_DIR
        dest_dir.mkdir(parents=True, exist_ok=True)
        fname = pathlib.Path(local_path_str).name if local_path_str else f"{drive_id}_mezzanine.mp4"
        dest_path = dest_dir / fname
        if dest_path.exists() and dest_path.stat().st_size > 0:
            return dest_path, entry
        gdrive = gdrive_bin or get_gdrive_bin()
        cmd = [gdrive, "readonly", "download", mezz_drive_id, "--out", str(dest_path)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(
                f"Failed to download mezzanine {mezz_drive_id} for {drive_id}: {res.stderr}"
            )
        return dest_path, entry

    raise RuntimeError(
        f"Mezzanine for drive_id={drive_id} is missing on disk ({local_path_str}) "
        f"and has no mezzanine_drive_id recorded. Re-run scripts/ingest_mezzanine.py."
    )
