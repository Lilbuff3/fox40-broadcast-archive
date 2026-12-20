#!/usr/bin/env python3
"""
FOX40 Broadcast Archive — Wave 2 Series & B2B Screener Multi-Format Pipeline.

Produces all 16 unproduced Unaired Case Files Tier 1 Crown Jewel reels across
three tracks:
  1. true_crime    (5 standalone episodes: FOX40-0001, 0010, 0012, 0013, 0023)
  2. puente_series (4-part arc across 5 reels: FOX40-0003, 0004, 0006, 0008, 0009)
  3. camp_fire     (6 aerial drone flights: FOX40-0016..0020, 0022 + Fire_File_Video.mov bed)

Outputs per episode:
  - 9x16_short     (<60s vertical 1080x1920)
  - 16x9_longform  (16:9 horizontal 1920x1080 master/compilation)
  - 16x9_screener  (16:9 watermarked B2B documentary licensing screener)
  - 1280x720 VCR OSD YouTube thumbnail (native broadcast gamma)
  - 1080x1920 Vertical Cover
  - Unified catalog/wave2_manifest.json tracking all deliverables & catalog IDs
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
MASTER_CATALOG_PATH = REPO_ROOT / "catalog" / "master_catalog.json"
WAVE2_MANIFESTS_DIR = REPO_ROOT / "catalog" / "wave2_manifests"
UNIFIED_MANIFEST_PATH = REPO_ROOT / "catalog" / "wave2_manifest.json"
THUMB_UCF_DIR = REPO_ROOT / "assets" / "thumbnails" / "unaired_case_files"

TRACK_NAMES = ("true_crime", "puente_series", "camp_fire")
REQUIRED_OUTPUT_MODES = ("9x16_short", "16x9_longform", "16x9_screener")

# All 16 unproduced Case Files Tier 1 reels (3 already produced in Wave 1: 0005, 0007, 0021)
EXPECTED_WAVE2_TIER1_IDS = frozenset({
    "FOX40-0001",
    "FOX40-0003",
    "FOX40-0004",
    "FOX40-0006",
    "FOX40-0008",
    "FOX40-0009",
    "FOX40-0010",
    "FOX40-0012",
    "FOX40-0013",
    "FOX40-0016",
    "FOX40-0017",
    "FOX40-0018",
    "FOX40-0019",
    "FOX40-0020",
    "FOX40-0022",
    "FOX40-0023",
})
WAVE1_CASE_FILES_TIER1_IDS = frozenset({"FOX40-0005", "FOX40-0007", "FOX40-0021"})
CASE_FILES_VAULTS = frozenset({
    "Vault_01_True_Crime_Investigative",
    "Vault_03_Historic_Disasters_and_Environment",
})

AMBIENT_FIRE_BED_CATALOG_ID = "FOX40-0621"
AMBIENT_FIRE_BED_DRIVE_ID = "1goIqLQTDKdYu6q1JvvpMj4Zeb_rsiS_M"

DRIVE_UCF_FOLDER_ID = "1GgaNg0HI578MvUlrY5Tmd0JZZgD712QO"

GDRIVE_BIN = shutil.which("gdrive") or "gdrive"
FFMPEG_BIN = shutil.which("ffmpeg") or r"C:\ProgramData\chocolatey\bin\ffmpeg.exe"
FFPROBE_BIN = shutil.which("ffprobe") or r"C:\ProgramData\chocolatey\bin\ffprobe.exe"

DEFAULT_WORK_ROOT = (
    pathlib.Path(r"C:\Users\adam\AppData\Local\Temp\fox40_wave2_build")
    if os.name == "nt"
    else pathlib.Path("/tmp/fox40_wave2_build")
)


# ---------------------------------------------------------------------------
# Font & Escaping Helpers (Cross-Platform Windows + Linux)
# ---------------------------------------------------------------------------

FONT_CANDIDATES: dict[str, list[str]] = {
    "impact": [
        r"C:\Windows\Fonts\impact.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    ],
    "black": [
        r"C:\Windows\Fonts\ariblk.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ],
    "bold": [
        r"C:\Windows\Fonts\arialbd.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    ],
    "regular": [
        r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
    ],
    "mono": [
        r"C:\Windows\Fonts\consolab.ttf",
        "/usr/share/fonts/truetype/freefont/FreeMonoBold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
    ],
    "lucida": [
        r"C:\Windows\Fonts\lucon.ttf",
        "/usr/share/fonts/truetype/freefont/FreeMonoBold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/freefont/FreeMono.ttf",
    ],
}


def resolve_font_path(role: str) -> str:
    candidates = FONT_CANDIDATES.get(role, FONT_CANDIDATES["bold"])
    for cand in candidates:
        if pathlib.Path(cand).exists():
            return cand
    # Fallback: return first Windows default if none exist locally
    return candidates[0]


def get_pil_font(role: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = resolve_font_path(role)
    if pathlib.Path(path).exists():
        return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def escape_ffmpeg_fontfile(font_path: str) -> str:
    return font_path.replace("\\", "/").replace(":", r"\:")


def esc_drawtext(text: str) -> str:
    return text.replace("\\", "\\\\").replace(":", r"\:").replace("'", "")


# ---------------------------------------------------------------------------
# Manifest Loading & Pre-Flight Validation
# ---------------------------------------------------------------------------

def load_master_catalog(catalog_path: pathlib.Path = MASTER_CATALOG_PATH) -> dict[str, dict[str, Any]]:
    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    return {item["id"]: item for item in data}


def load_track_manifests(manifests_dir: pathlib.Path = WAVE2_MANIFESTS_DIR) -> dict[str, dict[str, Any]]:
    manifests: dict[str, dict[str, Any]] = {}
    for track in TRACK_NAMES:
        p = manifests_dir / f"{track}.json"
        if not p.exists():
            raise FileNotFoundError(f"Missing Wave 2 track manifest: {p}")
        manifests[track] = json.loads(p.read_text(encoding="utf-8"))
    return manifests


def validate_wave2_manifests(
    catalog_path: pathlib.Path = MASTER_CATALOG_PATH,
    manifests_dir: pathlib.Path = WAVE2_MANIFESTS_DIR,
) -> dict[str, Any]:
    """
    Validates all Wave 2 track manifests against catalog/master_catalog.json
    and AGENTS.md guardrails before any downloads or FFmpeg rendering begins.
    Raises ValueError if any validation check fails.
    """
    catalog = load_master_catalog(catalog_path)
    manifests = load_track_manifests(manifests_dir)

    errors: list[str] = []
    covered_tier1_ids: set[str] = set()
    seen_episode_ids: set[str] = set()
    episode_count = 0

    # Prepare PIL dummy image for badge clearance check (x > 1180, y > 650)
    dummy_img = Image.new("RGB", (1280, 720))
    dummy_draw = ImageDraw.Draw(dummy_img)
    hook_font = get_pil_font("impact", 118)

    for track in TRACK_NAMES:
        manifest = manifests[track]
        if manifest.get("track") != track:
            errors.append(f"Track manifest {track}.json has mismatched track field: {manifest.get('track')}")

        episodes = manifest.get("episodes", [])
        if not episodes:
            errors.append(f"Track {track} has no episodes defined.")
            continue

        if track == "camp_fire":
            bed = manifest.get("ambient_audio_bed")
            if not bed:
                errors.append("camp_fire manifest is missing ambient_audio_bed configuration.")
            else:
                bed_cat_id = bed.get("catalog_id")
                bed_drive_id = bed.get("drive_id")
                if bed_cat_id != AMBIENT_FIRE_BED_CATALOG_ID or bed_drive_id != AMBIENT_FIRE_BED_DRIVE_ID:
                    errors.append(
                        f"camp_fire ambient_audio_bed must reference {AMBIENT_FIRE_BED_CATALOG_ID} "
                        f"({AMBIENT_FIRE_BED_DRIVE_ID}), got {bed_cat_id} ({bed_drive_id})."
                    )
                cat_bed = catalog.get(bed_cat_id)
                if not cat_bed:
                    errors.append(f"ambient_audio_bed catalog_id {bed_cat_id} not found in master_catalog.json.")
                elif cat_bed.get("drive_id") != bed_drive_id:
                    errors.append(
                        f"ambient_audio_bed drive_id mismatch: manifest={bed_drive_id}, catalog={cat_bed.get('drive_id')}."
                    )

        for ep in episodes:
            episode_count += 1
            ep_id = ep.get("id", "<missing>")
            if ep_id in seen_episode_ids:
                errors.append(f"Duplicate episode ID: {ep_id}")
            seen_episode_ids.add(ep_id)

            # 1. Title rules: < 52 characters and ends with "| Case Files"
            title = ep.get("title", "")
            if len(title) >= 52:
                errors.append(f"{ep_id}: Title length {len(title)} >= 52 chars: '{title}'")
            if not title.endswith("| Case Files"):
                errors.append(f"{ep_id}: Title missing '| Case Files' suffix: '{title}'")

            # 2. Output mode completeness
            outputs = ep.get("outputs", {})
            for mode in REQUIRED_OUTPUT_MODES:
                if mode not in outputs:
                    errors.append(f"{ep_id}: Missing required output mode '{mode}'.")
                elif not outputs[mode].get("filename"):
                    errors.append(f"{ep_id}: Output mode '{mode}' missing filename.")
            screener = outputs.get("16x9_screener", {})
            if not screener.get("label"):
                errors.append(f"{ep_id}: 16x9_screener missing watermark label.")

            short_dur = outputs.get("9x16_short", {}).get("target_duration_sec", 0)
            if short_dur <= 0 or short_dur >= 60.0:
                errors.append(f"{ep_id}: 9x16_short target_duration_sec ({short_dur}) must be >0 and <60s.")

            long_dur = outputs.get("16x9_longform", {}).get("target_duration_sec", 0)
            if long_dur < 150.0 or long_dur > 300.0:
                errors.append(f"{ep_id}: 16x9_longform target_duration_sec ({long_dur}) must be within 2:30-5:00 (150-300s).")

            # 3. Thumbnail hook check (2-3 words max, clears YouTube duration badge x > 1180)
            hook = ep.get("thumb_hook", "").strip()
            hook_words = hook.split()
            if not (1 <= len(hook_words) <= 3):
                errors.append(f"{ep_id}: thumb_hook '{hook}' must be 1-3 words max.")
            bbox = dummy_draw.textbbox((52, 558), hook, font=hook_font, stroke_width=8)
            if bbox[2] + 9 >= 1180:
                errors.append(f"{ep_id}: thumb_hook '{hook}' intrudes on YouTube duration badge zone (x2={bbox[2] + 9} >= 1180).")

            # 4. Source catalog ID & Drive ID validation
            sources = ep.get("sources", [])
            if not sources:
                errors.append(f"{ep_id}: No sources defined.")
            declared_source_ids: set[str] = set()
            for src in sources:
                cid = src.get("catalog_id")
                declared_source_ids.add(cid)
                cat_entry = catalog.get(cid)
                if not cat_entry:
                    errors.append(f"{ep_id}: Source catalog_id '{cid}' not found in master_catalog.json.")
                    continue
                if cat_entry.get("drive_id") != src.get("drive_id"):
                    errors.append(
                        f"{ep_id} ({cid}): drive_id mismatch: manifest='{src.get('drive_id')}' "
                        f"vs catalog='{cat_entry.get('drive_id')}'."
                    )
                if cat_entry.get("filename") != src.get("filename"):
                    errors.append(
                        f"{ep_id} ({cid}): filename mismatch: manifest='{src.get('filename')}' "
                        f"vs catalog='{cat_entry.get('filename')}'."
                    )
                if cat_entry.get("drive_name") != src.get("drive_name"):
                    errors.append(
                        f"{ep_id} ({cid}): drive_name mismatch: manifest='{src.get('drive_name')}' "
                        f"vs catalog='{cat_entry.get('drive_name')}'."
                    )
                if cat_entry.get("tier") != "Tier 1: Crown Jewels":
                    errors.append(f"{ep_id} ({cid}): Out-of-scope tier '{cat_entry.get('tier')}' (must be Tier 1: Crown Jewels).")
                if cat_entry.get("curated_vault") not in CASE_FILES_VAULTS:
                    errors.append(f"{ep_id} ({cid}): Out-of-scope vault '{cat_entry.get('curated_vault')}'.")
                covered_tier1_ids.add(cid)

            # 5. Segment references
            for seg_key in ("short_segments", "longform_segments"):
                segs = ep.get(seg_key, [])
                if not segs:
                    errors.append(f"{ep_id}: '{seg_key}' is empty.")
                for seg in segs:
                    if seg.get("catalog_id") not in declared_source_ids:
                        errors.append(
                            f"{ep_id}: Segment in {seg_key} references undeclared catalog_id '{seg.get('catalog_id')}'."
                        )

    # 6. Verify 100% coverage of all 16 unproduced Case Files Tier 1 reels
    missing_ids = sorted(EXPECTED_WAVE2_TIER1_IDS - covered_tier1_ids)
    extra_ids = sorted(covered_tier1_ids - EXPECTED_WAVE2_TIER1_IDS)
    if missing_ids:
        errors.append(f"Missing unproduced Case Files Tier 1 reels: {missing_ids}")
    if extra_ids:
        errors.append(f"Unexpected extra reels in Wave 2 manifests: {extra_ids}")

    if errors:
        msg = "Wave 2 manifest validation failed:\n" + "\n".join(f"  - {e}" for e in errors)
        raise ValueError(msg)

    return {
        "valid": True,
        "tracks": list(TRACK_NAMES),
        "episode_count": episode_count,
        "wave2_tier1_count": len(covered_tier1_ids),
        "wave1_tier1_count": len(WAVE1_CASE_FILES_TIER1_IDS),
        "total_case_files_tier1": len(covered_tier1_ids | WAVE1_CASE_FILES_TIER1_IDS),
        "coverage_pct": 100.0,
        "covered_catalog_ids": sorted(covered_tier1_ids),
    }


# ---------------------------------------------------------------------------
# FFmpeg Filter Graph Builders
# ---------------------------------------------------------------------------

def build_segment_normalize_vf(source_type: str, target_kind: str) -> str:
    """
    Builds the video filter graph for normalizing an extracted segment.
    - interlaced_4x3: enforces 59.94 fps optical field-bob deinterlacing
      (bwdif=mode=1:parity=-1:deint=0,fps=60000/1001).
    - progressive_16x9: preserves native progressive framing without bwdif.
    """
    if source_type == "interlaced_4x3":
        deint = "bwdif=mode=1:parity=-1:deint=0,fps=60000/1001"
        if target_kind == "short":
            return (
                f"{deint},"
                "scale=1080:810:force_original_aspect_ratio=increase:flags=lanczos,"
                "crop=1080:810,setsar=1,format=yuv420p"
            )
        elif target_kind == "longform":
            return (
                f"{deint},"
                "scale=1440:1080:force_original_aspect_ratio=increase:flags=lanczos,"
                "crop=1440:1080,setsar=1,format=yuv420p"
            )
        raise ValueError(f"Unknown target_kind: {target_kind}")

    if source_type == "progressive_16x9":
        # Preserve native progressive framing (zero bwdif deinterlacing)
        if target_kind == "short":
            return (
                "scale=1080:608:force_original_aspect_ratio=decrease:flags=lanczos,"
                "pad=1080:608:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p"
            )
        elif target_kind == "longform":
            return (
                "scale=1920:1080:force_original_aspect_ratio=decrease:flags=lanczos,"
                "pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p"
            )
        raise ValueError(f"Unknown target_kind: {target_kind}")

    raise ValueError(f"Unknown source_type: {source_type}")


def build_short_filter_complex(
    episode: dict[str, Any],
    has_vo: bool = True,
    ass_path: pathlib.Path | None = None,
) -> tuple[str, str]:
    """
    Builds the (vf, af) filter_complex components for 9x16_short (1080x1920).
    Uses the fast 270x480 downscale + boxblur=10:2 vertical blur canvas and
    bounded amix=inputs=2:duration=first:dropout_transition=2:normalize=0.
    """
    accent = episode["accent_hex"]
    sub_hex = episode["sub_hex"]
    badge = esc_drawtext(episode["badge_text"])
    title = esc_drawtext(episode["header_title"])
    sub = esc_drawtext(episode["header_sub"])
    tc_str = esc_drawtext(episode.get("thumb_tc", "TC 00:00:00:00"))
    source_type = episode.get("source_type", "interlaced_4x3")

    bold_font = escape_ffmpeg_fontfile(resolve_font_path("bold"))
    mono_font = escape_ffmpeg_fontfile(resolve_font_path("mono"))
    lucida_font = escape_ffmpeg_fontfile(resolve_font_path("lucida"))

    if source_type == "progressive_16x9":
        fg_y = 521
        fg_h = 608
        spec_text = "NATIVE PROGRESSIVE 16:9  |  ORIGINAL AERIAL MASTER"
    else:
        fg_y = 420
        fg_h = 810
        spec_text = "59.94 FPS OPTICAL DEINTERLACE  |  ORIGINAL BROADCAST MASTER"

    top_bar_y = fg_y - 6
    bot_bar_y = fg_y + fg_h
    spec_y = bot_bar_y + 25
    osd_box_y = fg_y + 16

    vf_parts = [
        "[0:v]split=2[bg][fg];",
        "[bg]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
        "boxblur=10:2,scale=1080:1920,eq=brightness=-0.28:saturation=0.75[bgblur];",
        f"[bgblur][fg]overlay=0:{fg_y},",
        f"drawbox=x=0:y={top_bar_y}:w=1080:h=6:color=0x{accent}:t=fill,",
        f"drawbox=x=0:y={bot_bar_y}:w=1080:h=6:color=0x{accent}:t=fill,",
        "drawbox=x=40:y=140:w=1000:h=230:color=black@0.82:t=fill,",
        f"drawbox=x=40:y=140:w=12:h=230:color=0x{accent}:t=fill,",
        f"drawtext=fontfile='{bold_font}':text='{badge}':fontcolor=0x{accent}:fontsize=28:x=76:y=165,",
        f"drawtext=fontfile='{bold_font}':text='{title}':fontcolor=white:fontsize=44:x=76:y=212,",
        f"drawtext=fontfile='{bold_font}':text='{sub}':fontcolor=0x{sub_hex}:fontsize=24:x=76:y=282,",
        f"drawbox=x=48:y={osd_box_y}:w=300:h=90:color=black@0.45:t=fill,",
        f"drawtext=fontfile='{lucida_font}':text='PLAY':fontcolor=white:fontsize=30:x=62:y={osd_box_y + 10}:shadowcolor=black@0.9:shadowx=2:shadowy=2,",
        f"drawtext=fontfile='{lucida_font}':text='{tc_str}':fontcolor=white:fontsize=30:x=62:y={osd_box_y + 48}:shadowcolor=black@0.9:shadowx=2:shadowy=2,",
        f"drawbox=x=40:y={spec_y}:w=1000:h=52:color=black@0.70:t=fill,",
        f"drawtext=fontfile='{mono_font}':text='{esc_drawtext(spec_text)}':fontcolor=0x{accent}:fontsize=22:x=65:y={spec_y + 15}",
    ]

    if ass_path is not None:
        ass_ff = escape_ffmpeg_fontfile(str(ass_path))
        vf_parts.append(f",ass='{ass_ff}'")

    vf_parts.append(",format=yuv420p[vout]")
    vf = "".join(vf_parts)

    if has_vo:
        af = (
            "[0:a]volume='if(lt(t,0.7),0.85,0.28)':eval=frame[a_orig];"
            "[1:a]aresample=48000,adelay=600|600,pan=stereo|c0=c0|c1=c0,volume=1.35[a_vo];"
            "[a_orig][a_vo]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,"
            "alimiter=limit=0.95[aout]"
        )
    else:
        af = "[0:a]aresample=48000,alimiter=limit=0.95[aout]"

    return vf, af


def build_longform_vf(source_type: str) -> str:
    """
    Builds the 1920x1080 video filter for 16x9_longform from a normalized
    longform concat intermediate (1440x1080 for 4:3, 1920x1080 for progressive 16:9).
    """
    if source_type == "interlaced_4x3":
        return (
            "split=2[bg][fg];"
            "[bg]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,"
            "boxblur=20:5,eq=brightness=-0.15[bgblur];"
            "[fg]scale=1440:1080:flags=lanczos,setsar=1[fgscale];"
            "[bgblur][fgscale]overlay=(W-w)/2:(H-h)/2,format=yuv420p"
        )
    if source_type == "progressive_16x9":
        return (
            "scale=1920:1080:force_original_aspect_ratio=decrease:flags=lanczos,"
            "pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p"
        )
    raise ValueError(f"Unknown source_type: {source_type}")


def build_screener_vf(source_type: str, label: str) -> str:
    """
    Builds the 1920x1080 watermarked B2B documentary screener filter,
    reusing the 16x9_screener drawbox + drawtext pattern from
    scripts/build_distribution_pack.py:L242-L253.
    """
    safe_label = esc_drawtext(label or "FOX40 BROADCAST ARCHIVE | ARCHIVAL SCREENER")
    bold_font = escape_ffmpeg_fontfile(resolve_font_path("bold"))
    base_vf = build_longform_vf(source_type)
    # Insert watermark before final format=yuv420p
    if base_vf.endswith(",format=yuv420p"):
        base_prefix = base_vf[: -len(",format=yuv420p")]
    else:
        base_prefix = base_vf
    return (
        f"{base_prefix},"
        "drawbox=x=0:y=ih-85:w=iw:h=65:color=black@0.65:t=fill,"
        f"drawtext=fontfile='{bold_font}':text='{safe_label}':fontcolor=white@0.90:fontsize=26:x=(w-text_w)/2:y=h-65,"
        "format=yuv420p"
    )


# ---------------------------------------------------------------------------
# Subprocess, Download, Probe & Verification Helpers
# ---------------------------------------------------------------------------

def run_cmd(cmd: list[str], desc: str) -> str:
    print(f"  [*] {desc}...", flush=True)
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"  [!] FAILED {desc}:\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}", flush=True)
        raise RuntimeError(f"Command failed ({res.returncode}): {desc}")
    return res.stdout


def probe_media(media_path: pathlib.Path) -> dict[str, Any]:
    cmd = [
        FFPROBE_BIN, "-v", "error",
        "-show_format", "-show_streams",
        "-of", "json",
        str(media_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(res.stdout)


def detect_audio_volume(media_path: pathlib.Path) -> tuple[float | None, float | None]:
    null_sink = "NUL" if os.name == "nt" else "/dev/null"
    cmd = [
        FFMPEG_BIN, "-hide_banner",
        "-i", str(media_path),
        "-af", "volumedetect",
        "-vn", "-sn", "-dn",
        "-f", "null", null_sink,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    mean_match = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", res.stderr)
    max_match = re.search(r"max_volume:\s*([-\d.]+)\s*dB", res.stderr)
    mean_db = float(mean_match.group(1)) if mean_match else None
    max_db = float(max_match.group(1)) if max_match else None
    return mean_db, max_db


def verify_rendered_mp4(
    mp4_path: pathlib.Path,
    expected_w: int,
    expected_h: int,
    expect_5994: bool,
    require_audible: bool = True,
) -> dict[str, Any]:
    if not mp4_path.exists() or mp4_path.stat().st_size < 10_000:
        raise RuntimeError(f"Rendered MP4 missing or too small: {mp4_path}")

    info = probe_media(mp4_path)
    streams = info.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not v_stream:
        raise RuntimeError(f"{mp4_path.name}: missing video stream")
    if not a_stream:
        raise RuntimeError(f"{mp4_path.name}: missing audio stream")

    w = int(v_stream.get("width", 0))
    h = int(v_stream.get("height", 0))
    fps = v_stream.get("r_frame_rate", "")
    pix_fmt = v_stream.get("pix_fmt", "")
    channels = int(a_stream.get("channels", 0))
    sample_rate = int(a_stream.get("sample_rate", 0))
    duration = float(v_stream.get("duration") or info.get("format", {}).get("duration", 0.0))

    if (w, h) != (expected_w, expected_h):
        raise RuntimeError(f"{mp4_path.name}: dimension mismatch {w}x{h} != {expected_w}x{expected_h}")
    if pix_fmt != "yuv420p":
        raise RuntimeError(f"{mp4_path.name}: pix_fmt '{pix_fmt}' != 'yuv420p'")
    if expect_5994 and fps != "60000/1001":
        raise RuntimeError(f"{mp4_path.name}: r_frame_rate '{fps}' != '60000/1001'")
    if channels != 2 or sample_rate != 48000:
        raise RuntimeError(f"{mp4_path.name}: audio {channels}ch {sample_rate}Hz != 2ch 48000Hz")

    mean_db, max_db = detect_audio_volume(mp4_path)
    if require_audible and (mean_db is None or mean_db <= -65.0):
        raise RuntimeError(f"{mp4_path.name}: audio stream appears silent (mean_volume={mean_db} dB)")

    return {
        "width": w,
        "height": h,
        "r_frame_rate": fps,
        "pix_fmt": pix_fmt,
        "channels": channels,
        "sample_rate": sample_rate,
        "duration_sec": round(duration, 2),
        "mean_volume_db": mean_db,
        "max_volume_db": max_db,
        "size_bytes": mp4_path.stat().st_size,
    }


def is_valid_existing_mp4(mp4_path: pathlib.Path, min_bytes: int = 10_000) -> bool:
    if not mp4_path.exists() or mp4_path.stat().st_size < min_bytes:
        return False
    try:
        info = probe_media(mp4_path)
        streams = info.get("streams", [])
        has_v = any(s.get("codec_type") == "video" for s in streams)
        has_a = any(s.get("codec_type") == "audio" for s in streams)
        return has_v and has_a
    except Exception:
        return False


def acquire_raw_master(
    drive_id: str,
    drive_name: str,
    raw_cache_dir: pathlib.Path,
    raw_source_dir: pathlib.Path | None = None,
) -> pathlib.Path:
    """
    Ensures a raw master is available in raw_cache_dir.
    If raw_source_dir is provided (for local/offline staging or testing), copies
    from raw_source_dir into raw_cache_dir so cleanup logic still exercises raw_cache.
    Otherwise downloads from Google Drive via gdrive CLI.
    """
    dest = raw_cache_dir / drive_name
    if dest.exists() and dest.stat().st_size > 1_000:
        print(f"  [+] Using cached raw master {drive_name} ({dest.stat().st_size / 1e6:.2f} MB)", flush=True)
        return dest

    if raw_source_dir is not None:
        local_candidate = raw_source_dir / drive_name
        if not local_candidate.exists():
            # Also check by drive_id prefix or stem
            alt = raw_source_dir / f"{drive_id}.mov"
            if alt.exists():
                local_candidate = alt
        if not local_candidate.exists():
            raise FileNotFoundError(f"Local raw master not found in {raw_source_dir}: {drive_name}")
        shutil.copy2(local_candidate, dest)
        print(f"  [+] Staged local raw master {drive_name} into raw cache", flush=True)
        return dest

    tmp_dest = raw_cache_dir / f".tmp_{drive_name}"
    cmd = [GDRIVE_BIN, "readonly", "download", drive_id, "--out", str(tmp_dest)]
    run_cmd(cmd, f"Downloading {drive_name} ({drive_id})")
    tmp_dest.replace(dest)
    return dest


def cleanup_raw_master(raw_path: pathlib.Path, keep_raw: bool = False) -> None:
    if keep_raw:
        return
    try:
        if raw_path.exists():
            raw_path.unlink()
            print(f"  [-] Purged raw master {raw_path.name} from raw cache.", flush=True)
    except Exception as exc:
        print(f"  [!] Warning purging raw master {raw_path.name}: {exc}", flush=True)


def prepare_fire_ambient_bed(
    bed_spec: dict[str, Any],
    raw_cache_dir: pathlib.Path,
    inter_dir: pathlib.Path,
    raw_source_dir: pathlib.Path | None = None,
    keep_raw: bool = False,
) -> pathlib.Path:
    """
    Downloads Fire_File_Video.mov (FOX40-0621), extracts a lightweight 48kHz stereo
    ambient flame audio bed into inter_dir, and purges the raw video master.
    """
    bed_out = inter_dir / "fire_ambience_bed.m4a"
    if bed_out.exists() and bed_out.stat().st_size > 5_000:
        return bed_out

    raw_fire = acquire_raw_master(
        bed_spec["drive_id"],
        bed_spec["drive_name"],
        raw_cache_dir,
        raw_source_dir=raw_source_dir,
    )
    tmp_bed = inter_dir / ".tmp_fire_ambience_bed.m4a"
    cmd = [
        FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(raw_fire),
        "-vn",
        "-af", "aresample=48000,pan=stereo|c0=c0|c1=c0,alimiter=limit=0.90",
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
        str(tmp_bed),
    ]
    try:
        run_cmd(cmd, f"Extracting ambient flame audio bed from {raw_fire.name}")
        tmp_bed.replace(bed_out)
    finally:
        tmp_bed.unlink(missing_ok=True)
        cleanup_raw_master(raw_fire, keep_raw=keep_raw)
    return bed_out


# ---------------------------------------------------------------------------
# Segment Extraction, Concatenation, VO & Multi-Format Rendering
# ---------------------------------------------------------------------------

def extract_normalized_segment(
    raw_path: pathlib.Path,
    seg_spec: dict[str, Any],
    source_type: str,
    target_kind: str,
    out_seg_path: pathlib.Path,
    ambient_bed_path: pathlib.Path | None = None,
) -> None:
    """
    Extracts and normalizes a segment from a raw master into out_seg_path.
    Writes atomically via a temporary file so interrupted runs resume cleanly.
    """
    ss = float(seg_spec["ss"])
    t = float(seg_spec["t"])
    silent = bool(seg_spec.get("silent_source", False))
    vf = build_segment_normalize_vf(source_type, target_kind)

    tmp_out = out_seg_path.with_name(f".tmp_{out_seg_path.name}")
    cmd = [
        FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-ss", str(ss), "-t", str(t), "-i", str(raw_path),
    ]

    if silent:
        if ambient_bed_path is None or not ambient_bed_path.exists():
            raise RuntimeError(
                f"Silent source segment {out_seg_path.name} requires ambient audio bed "
                f"(Fire_File_Video.mov), but none was prepared."
            )
        cmd.extend(["-stream_loop", "-1", "-t", str(t), "-i", str(ambient_bed_path)])
        cmd.extend([
            "-vf", vf,
            "-af", "aresample=48000,pan=stereo|c0=c0|c1=c1,volume=0.90",
            "-map", "0:v:0", "-map", "1:a:0",
            "-shortest",
        ])
    else:
        cmd.extend([
            "-vf", vf,
            "-af", "aresample=48000,pan=stereo|c0=c0|c1=c0",
            "-map", "0:v:0", "-map", "0:a:0",
        ])

    if source_type == "interlaced_4x3":
        cmd.extend(["-r", "60000/1001"])

    cmd.extend([
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16",
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
        str(tmp_out),
    ])

    try:
        run_cmd(cmd, f"Extracting {target_kind} segment {out_seg_path.name} (ss={ss}, t={t})")
        tmp_out.replace(out_seg_path)
    finally:
        tmp_out.unlink(missing_ok=True)


def concat_segments(seg_files: list[pathlib.Path], concat_list: pathlib.Path, out_mp4: pathlib.Path) -> None:
    if len(seg_files) == 1:
        shutil.copy2(seg_files[0], out_mp4)
        return
    concat_list.write_text(
        "\n".join(f"file '{str(p).replace(chr(92), '/')}'" for p in seg_files),
        encoding="utf-8",
    )
    tmp_out = out_mp4.with_name(f".tmp_{out_mp4.name}")
    cmd = [
        FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(concat_list),
        "-c", "copy", str(tmp_out),
    ]
    try:
        run_cmd(cmd, f"Concatenating {len(seg_files)} segments into {out_mp4.name}")
        tmp_out.replace(out_mp4)
    finally:
        tmp_out.unlink(missing_ok=True)


def generate_vo_and_ass(
    episode: dict[str, Any],
    vo_mp3_path: pathlib.Path,
    srt_path: pathlib.Path,
    ass_path: pathlib.Path,
) -> bool:
    """
    Generates neural documentary voiceover (edge-tts) and dynamic ASS captions.
    Returns True on success.
    """
    if vo_mp3_path.exists() and vo_mp3_path.stat().st_size > 1_000 and ass_path.exists():
        return True

    cmd = [
        sys.executable, "-m", "edge_tts",
        "-v", episode["voice"],
        "--rate", "+6%",
        "-t", episode["narration"],
        "--write-media", str(vo_mp3_path),
        "--write-subtitles", str(srt_path),
    ]
    run_cmd(cmd, f"Generating neural voiceover ({episode['voice']}) for {episode['id']}")

    srt_text = srt_path.read_text(encoding="utf-8")
    blocks = re.split(r"\n\s*\n", srt_text.strip())

    def parse_srt_ts(ts_str: str) -> float:
        ts_str = ts_str.strip().replace(",", ".")
        parts = ts_str.split(":")
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])

    def fmt_ass_ts(sec: float) -> str:
        sec = max(0.0, sec)
        h = int(sec // 3600)
        m = int((sec % 3600) // 60)
        s = sec % 60
        return f"{h}:{m:02d}:{s:05.2f}"

    accent_ass = episode["accent_ass"]
    ass_lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 1080",
        "PlayResY: 1920",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,Arial,54,&H00FFFFFF,{accent_ass},&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,4.5,2.0,2,80,140,480,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    highlight_re = re.compile(
        r"\b(1988|1991|2000|2005|2009|2018|Dugard|Probyn|Puente|LAPD|Zodiac|Grant|Waller|NorCal|Garcia|Anderson|Paradise|Camp|Fire|DNA)\b",
        re.IGNORECASE,
    )

    for b in blocks:
        lines = [ln.strip() for ln in b.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        ts_line = next((ln for ln in lines if "-->" in ln), None)
        if not ts_line:
            continue
        ts_idx = lines.index(ts_line)
        txt = " ".join(lines[ts_idx + 1 :])
        t_start_str, t_end_str = ts_line.split("-->")
        t0 = parse_srt_ts(t_start_str) + 0.60
        t1 = parse_srt_ts(t_end_str) + 0.60
        dur = max(0.2, t1 - t0)

        words = txt.split()
        if not words:
            continue
        chunks = [" ".join(words[i : i + 5]) for i in range(0, len(words), 5)]
        total_chars = sum(len(c) for c in chunks) or 1

        cur_t = t0
        for c in chunks:
            c_dur = dur * (len(c) / total_chars)
            c_end = cur_t + c_dur
            styled_c = c.upper()
            styled_c = highlight_re.sub(
                lambda m: f"{{\\c{accent_ass}}}{m.group(0)}{{\\c&H00FFFFFF&}}",
                styled_c,
            )
            ass_lines.append(
                f"Dialogue: 0,{fmt_ass_ts(cur_t)},{fmt_ass_ts(c_end)},Default,,0,0,0,,{styled_c}"
            )
            cur_t = c_end

    ass_path.write_text("\n".join(ass_lines), encoding="utf-8")
    return True


def render_9x16_short(
    episode: dict[str, Any],
    concat_short_mp4: pathlib.Path,
    out_mp4: pathlib.Path,
    vo_mp3: pathlib.Path | None = None,
    ass_path: pathlib.Path | None = None,
) -> dict[str, Any]:
    has_vo = vo_mp3 is not None and vo_mp3.exists()
    vf, af = build_short_filter_complex(episode, has_vo=has_vo, ass_path=ass_path if has_vo else None)
    source_type = episode.get("source_type", "interlaced_4x3")
    title = episode["title"]

    tmp_out = out_mp4.with_name(f".tmp_{out_mp4.name}")
    cmd = [FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error", "-i", str(concat_short_mp4)]
    if has_vo:
        cmd.extend(["-i", str(vo_mp3)])

    cmd.extend([
        "-filter_complex", f"{vf};{af}",
        "-map", "[vout]", "-map", "[aout]",
    ])
    if source_type == "interlaced_4x3":
        cmd.extend(["-r", "60000/1001"])

    cmd.extend([
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
        "-metadata", f"title={title}",
        "-movflags", "+faststart",
        str(tmp_out),
    ])

    try:
        run_cmd(cmd, f"Rendering 9x16_short {out_mp4.name}")
        tmp_out.replace(out_mp4)
    finally:
        tmp_out.unlink(missing_ok=True)

    return verify_rendered_mp4(
        out_mp4,
        expected_w=1080,
        expected_h=1920,
        expect_5994=(source_type == "interlaced_4x3"),
        require_audible=True,
    )


def render_16x9_output(
    episode: dict[str, Any],
    mode: str,
    concat_long_mp4: pathlib.Path,
    out_mp4: pathlib.Path,
) -> dict[str, Any]:
    source_type = episode.get("source_type", "interlaced_4x3")
    title = episode["title"]

    if mode == "16x9_longform":
        vf = build_longform_vf(source_type)
    elif mode == "16x9_screener":
        label = episode["outputs"]["16x9_screener"]["label"]
        vf = build_screener_vf(source_type, label)
    else:
        raise ValueError(f"Unsupported horizontal mode: {mode}")

    tmp_out = out_mp4.with_name(f".tmp_{out_mp4.name}")
    cmd = [
        FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(concat_long_mp4),
        "-vf", vf,
        "-af", "aresample=48000,alimiter=limit=0.95",
    ]
    if source_type == "interlaced_4x3":
        cmd.extend(["-r", "60000/1001"])

    cmd.extend([
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
        "-metadata", f"title={title}",
        "-movflags", "+faststart",
        str(tmp_out),
    ])

    try:
        run_cmd(cmd, f"Rendering {mode} {out_mp4.name}")
        tmp_out.replace(out_mp4)
    finally:
        tmp_out.unlink(missing_ok=True)

    return verify_rendered_mp4(
        out_mp4,
        expected_w=1920,
        expected_h=1080,
        expect_5994=(source_type == "interlaced_4x3"),
        require_audible=True,
    )


# ---------------------------------------------------------------------------
# Compliant Thumbnail (1280x720 VCR OSD) & Vertical Cover (1080x1920)
# Strictly native broadcast gamma: ZERO artificial enhancement or face circles.
# ---------------------------------------------------------------------------

def extract_native_still(
    source_mp4: pathlib.Path,
    ts_sec: float,
    source_type: str,
    from_short: bool,
    inter_dir: pathlib.Path,
) -> Image.Image:
    info = probe_media(source_mp4)
    dur = float(info.get("format", {}).get("duration", 1.0))
    safe_ts = min(max(0.1, ts_sec), max(0.1, dur - 0.25))

    tmp_jpg = inter_dir / f"_tmp_still_{source_mp4.stem}_{safe_ts:.2f}.jpg"
    if from_short:
        crop_vf = "crop=1080:608:0:521" if source_type == "progressive_16x9" else "crop=1080:810:0:420"
    else:
        crop_vf = "scale=1280:720:flags=lanczos" if source_type == "progressive_16x9" else "crop=1440:1080:240:0"

    cmd = [
        FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{safe_ts:.2f}", "-i", str(source_mp4),
        "-vf", crop_vf,
        "-frames:v", "1", "-q:v", "2",
        str(tmp_jpg),
    ]
    subprocess.run(cmd, check=True)
    im = Image.open(tmp_jpg).convert("RGB")
    tmp_jpg.unlink(missing_ok=True)
    return im


def frame_to_16x9_1280x720(im: Image.Image, focus_y: float = 0.40) -> Image.Image:
    w, h = im.size
    if (w, h) == (1280, 720):
        return im
    target_h = int(round(w * 9 / 16))
    if target_h < h:
        y0 = int((h - target_h) * focus_y)
        y0 = max(0, min(h - target_h, y0))
        im = im.crop((0, y0, w, y0 + target_h))
    return im.resize((1280, 720), Image.Resampling.LANCZOS)


def apply_vcr_osd_and_corner_hook(
    canvas: Image.Image,
    tc_str: str,
    hook_text: str,
    hook_rgb: tuple[int, int, int] = (255, 220, 0),
    sub_mode: str = "PLAY",
) -> Image.Image:
    """
    Applies authentic Betacam SP / VCR OSD graphics per AGENTS.md Section 3:
    - Top-left: 'PLAY ▶' (geometric polygon triangle) + SMPTE 'TC ...'
    - Bottom-left: 2-3 word max condensed hook in broadcast yellow (#FFDC00)
      clearing the YouTube duration badge zone (x > 1180, y > 650).
    """
    W, H = canvas.size
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)

    # Smooth 2D top-left corner cushion for OSD readability
    for y in range(235):
        ty = 1.0 - (y / 235.0)
        for x in range(600):
            tx = 1.0 - (x / 600.0)
            a = int(158 * ((tx * ty) ** 1.35))
            if a > 0:
                odraw.point((x, y), fill=(0, 0, 0, a))

    # Full-width smooth bottom gradient (bottom 215px)
    for y in range(505, H):
        ty = (y - 505) / (H - 505)
        alpha = int(160 * (ty ** 1.45))
        odraw.line([(0, y), (W, y)], fill=(4, 6, 8, alpha))

    base = Image.alpha_composite(canvas.convert("RGBA"), overlay)
    draw = ImageDraw.Draw(base)

    # 1. Top-Left VCR OSD ('PLAY ▶' + 'TC ...')
    f_osd = get_pil_font("lucida", 44)
    osd_x, osd_y = 52, 42
    for dx, dy in [(4, 4), (3, 3), (-2, -2), (2, -2), (-2, 2), (0, 3), (3, 0)]:
        draw.text((osd_x + dx, osd_y + dy), sub_mode, fill=(0, 0, 0, 245), font=f_osd)
    draw.text((osd_x, osd_y), sub_mode, fill=(248, 248, 248, 255), font=f_osd)

    bbox_play = draw.textbbox((osd_x, osd_y), sub_mode, font=f_osd)
    tri_x = bbox_play[2] + 22
    tri_y = osd_y + 6
    draw.polygon([(tri_x + 4, tri_y + 4), (tri_x + 4, tri_y + 36), (tri_x + 32, tri_y + 20)], fill=(0, 0, 0, 245))
    draw.polygon([(tri_x, tri_y), (tri_x, tri_y + 32), (tri_x + 28, tri_y + 16)], fill=(248, 248, 248, 255))

    tc_y = osd_y + 56
    for dx, dy in [(4, 4), (3, 3), (-2, -2), (2, -2), (-2, 2), (0, 3), (3, 0)]:
        draw.text((osd_x + dx, tc_y + dy), tc_str, fill=(0, 0, 0, 245), font=f_osd)
    draw.text((osd_x, tc_y), tc_str, fill=(248, 248, 248, 255), font=f_osd)

    # 2. Bottom-Left 2-3 Word Condensed Hook
    f_hook = get_pil_font("impact", 118)
    hx, hy = 52, 558
    draw.text((hx + 9, hy + 9), hook_text, fill=(0, 0, 0, 255), font=f_hook, stroke_width=8, stroke_fill=(0, 0, 0, 255))
    draw.text((hx, hy), hook_text, fill=tuple(hook_rgb) + (255,), font=f_hook, stroke_width=6, stroke_fill=(0, 0, 0, 255))

    return base.convert("RGB")


def build_vertical_cover_1080x1920(
    native_frame: Image.Image,
    episode: dict[str, Any],
) -> Image.Image:
    W, H = 1080, 1920
    source_type = episode.get("source_type", "interlaced_4x3")
    accent_rgb = tuple(episode.get("accent_rgb", [239, 68, 68]))
    hook_rgb = tuple(episode.get("thumb_hook_rgb", [255, 220, 0]))
    sub_rgb = (245, 245, 247)

    # Fast downscale-blur-upscale background canvas
    bg_small = native_frame.resize((270, 480), Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(radius=10))
    bg_full = bg_small.resize((W, H), Image.Resampling.BICUBIC)
    dark_scrim = Image.new("RGBA", (W, H), (8, 10, 14, 210))
    canvas = Image.alpha_composite(bg_full.convert("RGBA"), dark_scrim)
    draw = ImageDraw.Draw(canvas)

    # Top Header Card
    draw.rounded_rectangle([38, 150, W - 38, 392], radius=12, fill=(10, 12, 16, 232))
    draw.rectangle([38, 150, 52, 392], fill=accent_rgb + (255,))

    f_tag = get_pil_font("bold", 29)
    f_head = get_pil_font("black", 42)
    f_meta = get_pil_font("bold", 24)
    draw.text((76, 174), episode["badge_text"], fill=accent_rgb + (255,), font=f_tag)
    draw.text((76, 228), episode["header_title"], fill=(248, 248, 248, 255), font=f_head)
    draw.text((76, 326), episode["header_sub"], fill=sub_rgb + (255,), font=f_meta)

    # Center Native Broadcast Frame
    if source_type == "progressive_16x9":
        center_im = frame_to_16x9_1280x720(native_frame, focus_y=0.5).resize((1080, 608), Image.Resampling.LANCZOS)
        vy0, vh = 521, 608
        spec_label = "NATIVE PROGRESSIVE 16:9  |  ORIGINAL AERIAL MASTER"
    else:
        center_im = native_frame.resize((1080, 810), Image.Resampling.LANCZOS)
        vy0, vh = 430, 810
        spec_label = "59.94 FPS OPTICAL DEINTERLACE  |  ORIGINAL BROADCAST MASTER"
    vy1 = vy0 + vh

    frame_rgba = center_im.convert("RGBA")
    f_overlay = Image.new("RGBA", (1080, vh), (0, 0, 0, 0))
    f_odraw = ImageDraw.Draw(f_overlay)
    for y in range(min(210, vh)):
        ty = 1.0 - (y / 210.0)
        for x in range(520):
            tx = 1.0 - (x / 520.0)
            a = int(155 * ((tx * ty) ** 1.35))
            if a > 0:
                f_odraw.point((x, y), fill=(0, 0, 0, a))
    frame_rgba = Image.alpha_composite(frame_rgba, f_overlay)
    f_draw = ImageDraw.Draw(frame_rgba)

    f_osd = get_pil_font("lucida", 38)
    ox, oy = 42, 34
    for dx, dy in [(3, 3), (-2, -2), (2, -2), (-2, 2), (0, 3)]:
        f_draw.text((ox + dx, oy + dy), "PLAY", fill=(0, 0, 0, 245), font=f_osd)
    f_draw.text((ox, oy), "PLAY", fill=(248, 248, 248, 255), font=f_osd)

    bbox_p = f_draw.textbbox((ox, oy), "PLAY", font=f_osd)
    tx_tri = bbox_p[2] + 18
    ty_tri = oy + 5
    f_draw.polygon([(tx_tri + 3, ty_tri + 3), (tx_tri + 3, ty_tri + 31), (tx_tri + 27, ty_tri + 17)], fill=(0, 0, 0, 245))
    f_draw.polygon([(tx_tri, ty_tri), (tx_tri, ty_tri + 28), (tx_tri + 24, ty_tri + 14)], fill=(248, 248, 248, 255))

    tcy = oy + 48
    tc_str = episode.get("thumb_tc", "TC 00:00:00:00")
    for dx, dy in [(3, 3), (-2, -2), (2, -2), (-2, 2), (0, 3)]:
        f_draw.text((ox + dx, tcy + dy), tc_str, fill=(0, 0, 0, 245), font=f_osd)
    f_draw.text((ox, tcy), tc_str, fill=(248, 248, 248, 255), font=f_osd)

    canvas.paste(frame_rgba, (0, vy0))
    draw.line([(0, vy0 - 2), (W, vy0 - 2)], fill=accent_rgb + (255,), width=4)
    draw.line([(0, vy1 + 2), (W, vy1 + 2)], fill=accent_rgb + (255,), width=4)

    # Technical Spec Strip
    strip_y = vy1 + 26
    draw.rounded_rectangle([38, strip_y, W - 38, strip_y + 54], radius=8, fill=(8, 10, 12, 230))
    f_spec = get_pil_font("mono", 22)
    draw.text((64, strip_y + 14), spec_label, fill=accent_rgb + (255,), font=f_spec)

    # Bottom Hook Zone above Shorts UI
    hook_text = episode["thumb_hook"]
    f_hook = get_pil_font("impact", 108)
    bbox_h = draw.textbbox((0, 0), hook_text, font=f_hook)
    hw = bbox_h[2] - bbox_h[0]
    hx = (W - hw) // 2
    hy = max(strip_y + 110, 1385)
    draw.text((hx + 8, hy + 8), hook_text, fill=(0, 0, 0, 255), font=f_hook, stroke_width=8, stroke_fill=(0, 0, 0, 255))
    draw.text((hx, hy), hook_text, fill=hook_rgb + (255,), font=f_hook, stroke_width=6, stroke_fill=(0, 0, 0, 255))

    return canvas.convert("RGB")


def generate_episode_thumbnails(
    episode: dict[str, Any],
    source_mp4: pathlib.Path,
    from_short: bool,
    yt_thumb_path: pathlib.Path,
    vert_cover_path: pathlib.Path,
    inter_dir: pathlib.Path,
    repo_thumb_dir: pathlib.Path | None = THUMB_UCF_DIR,
) -> None:
    source_type = episode.get("source_type", "interlaced_4x3")
    ts = float(episode.get("thumb_ts", 8.0))
    fy = float(episode.get("thumb_focus_y", 0.40))
    tc = episode.get("thumb_tc", "TC 00:00:00:00")
    hook = episode["thumb_hook"]
    hook_rgb = tuple(episode.get("thumb_hook_rgb", [255, 220, 0]))

    native_still = extract_native_still(source_mp4, ts, source_type, from_short, inter_dir)

    # 1. 1280x720 YouTube Thumbnail
    canvas_16x9 = frame_to_16x9_1280x720(native_still, focus_y=fy)
    yt_thumb = apply_vcr_osd_and_corner_hook(canvas_16x9, tc, hook, hook_rgb=hook_rgb)
    yt_thumb.save(yt_thumb_path, quality=95)

    # 2. 1080x1920 Vertical Cover
    vert_cover = build_vertical_cover_1080x1920(native_still, episode)
    vert_cover.save(vert_cover_path, quality=95)

    if repo_thumb_dir is not None:
        repo_thumb_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(yt_thumb_path, repo_thumb_dir / yt_thumb_path.name)
        shutil.copy2(vert_cover_path, repo_thumb_dir / vert_cover_path.name)


# ---------------------------------------------------------------------------
# Unified Wave 2 Manifest Management
# ---------------------------------------------------------------------------

def build_initial_unified_manifest(
    manifests: dict[str, dict[str, Any]],
    validation: dict[str, Any],
    out_root: pathlib.Path,
) -> dict[str, Any]:
    episodes_out: list[dict[str, Any]] = []
    for track in TRACK_NAMES:
        m = manifests[track]
        folder_id = m.get("drive_staging_folder_id", DRIVE_UCF_FOLDER_ID)
        folder_name = m.get("drive_staging_folder_name", "02_Unaired_Case_Files_Narrated_Shorts_and_Thumbs")
        track_dir = out_root / f"wave2_{track}"
        for ep in m["episodes"]:
            ep_id = ep["id"]
            outputs_entry = {}
            for mode in REQUIRED_OUTPUT_MODES:
                spec = ep["outputs"][mode]
                outputs_entry[mode] = {
                    "filename": spec["filename"],
                    "path": str(track_dir / spec["filename"]),
                    "target_duration_sec": spec.get("target_duration_sec"),
                    "status": "planned",
                }
                if "label" in spec:
                    outputs_entry[mode]["watermark_label"] = spec["label"]

            episodes_out.append({
                "id": ep_id,
                "track": track,
                "title": ep["title"],
                "source_type": ep.get("source_type", "interlaced_4x3"),
                "silent_source": bool(ep.get("silent_source", False)),
                "source_catalog_ids": [s["catalog_id"] for s in ep["sources"]],
                "sources": ep["sources"],
                "drive_staging": {
                    "folder_id": folder_id,
                    "folder_name": folder_name,
                },
                "outputs": outputs_entry,
                "yt_thumb": str(track_dir / f"{ep_id}_YT_Thumb_1280x720.jpg"),
                "vert_cover": str(track_dir / f"{ep_id}_Vertical_Cover_1080x1920.jpg"),
                "status": "planned",
            })

    return {
        "wave": "wave2",
        "channel": "Unaired Case Files",
        "channel_handle": "@UnairedCaseFiles",
        "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "coverage": {
            "wave1_tier1_count": validation["wave1_tier1_count"],
            "wave2_tier1_count": validation["wave2_tier1_count"],
            "total_case_files_tier1": validation["total_case_files_tier1"],
            "coverage_pct": validation["coverage_pct"],
            "covered_catalog_ids": validation["covered_catalog_ids"],
        },
        "ambient_audio_bed": manifests["camp_fire"]["ambient_audio_bed"],
        "episodes": episodes_out,
    }


def save_unified_manifest(manifest_data: dict[str, Any], paths: list[pathlib.Path]) -> None:
    manifest_data["updated_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    serialized = json.dumps(manifest_data, indent=2) + "\n"
    for p in paths:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".tmp_{p.name}")
        tmp.write_text(serialized, encoding="utf-8")
        tmp.replace(p)


# ---------------------------------------------------------------------------
# Episode Orchestration (One Raw Master at a Time + Resumable Execution)
# ---------------------------------------------------------------------------

def upload_file_to_drive(file_path: pathlib.Path, parent_folder_id: str) -> str:
    cmd = [GDRIVE_BIN, "mutate", "upload", str(file_path), "--parent", parent_folder_id]
    return run_cmd(cmd, f"Uploading {file_path.name} to Google Drive ({parent_folder_id})").strip()


def process_episode(
    episode: dict[str, Any],
    track_manifest: dict[str, Any],
    requested_modes: tuple[str, ...],
    work_root: pathlib.Path,
    raw_source_dir: pathlib.Path | None = None,
    ambient_bed_path: pathlib.Path | None = None,
    force: bool = False,
    thumbs_only: bool = False,
    enable_vo: bool = True,
    upload: bool = False,
    keep_raw: bool = False,
    sync_repo_thumbs: bool = True,
) -> dict[str, Any]:
    """
    Executes end-to-end processing for a single Wave 2 episode with:
      - One-raw-master-at-a-time download, extraction, and immediate raw cleanup
      - Resumable per-segment and per-mode skipping
      - Multi-format rendering (9x16_short, 16x9_longform, 16x9_screener)
      - Compliant 1280x720 VCR OSD thumbnail & 1080x1920 vertical cover
    """
    ep_id = episode["id"]
    track = episode["track"]
    source_type = episode.get("source_type", "interlaced_4x3")
    raw_cache_dir = work_root / "raw_cache"
    inter_dir = work_root / "intermediate" / ep_id
    out_dir = work_root / "ready_to_post" / f"wave2_{track}"
    for d in (raw_cache_dir, inter_dir, out_dir):
        d.mkdir(parents=True, exist_ok=True)

    output_paths = {mode: out_dir / episode["outputs"][mode]["filename"] for mode in REQUIRED_OUTPUT_MODES}
    yt_thumb_path = out_dir / f"{ep_id}_YT_Thumb_1280x720.jpg"
    vert_cover_path = out_dir / f"{ep_id}_Vertical_Cover_1080x1920.jpg"
    repo_thumb_dir = THUMB_UCF_DIR if sync_repo_thumbs else None

    result_outputs: dict[str, dict[str, Any]] = {}
    for mode in REQUIRED_OUTPUT_MODES:
        spec = episode["outputs"][mode]
        entry: dict[str, Any] = {
            "filename": spec["filename"],
            "path": str(output_paths[mode]),
            "target_duration_sec": spec.get("target_duration_sec"),
            "status": "completed" if is_valid_existing_mp4(output_paths[mode]) else "planned",
        }
        if "label" in spec:
            entry["watermark_label"] = spec["label"]
        result_outputs[mode] = entry

    if thumbs_only:
        ref_mp4 = output_paths["16x9_longform"] if output_paths["16x9_longform"].exists() else output_paths["9x16_short"]
        from_short = ref_mp4 == output_paths["9x16_short"]
        if not ref_mp4.exists():
            raise FileNotFoundError(f"{ep_id}: No rendered MP4 found for --thumbs-only.")
        generate_episode_thumbnails(episode, ref_mp4, from_short, yt_thumb_path, vert_cover_path, inter_dir, repo_thumb_dir)
        return {
            "outputs": result_outputs,
            "yt_thumb": str(yt_thumb_path),
            "vert_cover": str(vert_cover_path),
            "status": "completed" if all(v["status"] == "completed" for v in result_outputs.values()) else "partial",
        }

    # Determine which requested outputs still need rendering (resumability)
    modes_to_build = []
    for mode in requested_modes:
        if not force and is_valid_existing_mp4(output_paths[mode]):
            print(f"  [+] Resume: {output_paths[mode].name} already exists & verified, skipping.", flush=True)
            result_outputs[mode]["status"] = "completed"
        else:
            modes_to_build.append(mode)

    need_short = "9x16_short" in modes_to_build
    need_long = ("16x9_longform" in modes_to_build) or ("16x9_screener" in modes_to_build)

    # Map source catalog_id -> source spec
    sources_by_id = {s["catalog_id"]: s for s in episode["sources"]}

    # Build segment plans grouped by source catalog_id so we download & purge ONE raw master at a time!
    short_seg_files: list[pathlib.Path] = []
    long_seg_files: list[pathlib.Path] = []
    tasks_by_source: dict[str, list[tuple[str, int, dict[str, Any], pathlib.Path]]] = {}

    if need_short:
        for idx, seg in enumerate(episode["short_segments"]):
            seg_path = inter_dir / f"{ep_id}_short_seg_{idx:02d}.mp4"
            short_seg_files.append(seg_path)
            if force or not is_valid_existing_mp4(seg_path):
                tasks_by_source.setdefault(seg["catalog_id"], []).append(("short", idx, seg, seg_path))

    if need_long:
        for idx, seg in enumerate(episode["longform_segments"]):
            seg_path = inter_dir / f"{ep_id}_long_seg_{idx:02d}.mp4"
            long_seg_files.append(seg_path)
            if force or not is_valid_existing_mp4(seg_path):
                tasks_by_source.setdefault(seg["catalog_id"], []).append(("longform", idx, seg, seg_path))

    # Process ONE raw master at a time, then purge immediately
    for src in episode["sources"]:
        cid = src["catalog_id"]
        seg_tasks = tasks_by_source.get(cid, [])
        if not seg_tasks:
            continue

        raw_path = acquire_raw_master(
            src["drive_id"],
            src["drive_name"],
            raw_cache_dir,
            raw_source_dir=raw_source_dir,
        )
        try:
            for target_kind, _idx, seg_spec, seg_out_path in seg_tasks:
                # Inherit silent_source from source spec if not explicitly set on segment
                eff_seg = dict(seg_spec)
                if "silent_source" not in eff_seg:
                    eff_seg["silent_source"] = bool(src.get("silent_source", episode.get("silent_source", False)))
                eff_source_type = src.get("source_type", source_type)
                extract_normalized_segment(
                    raw_path=raw_path,
                    seg_spec=eff_seg,
                    source_type=eff_source_type,
                    target_kind=target_kind,
                    out_seg_path=seg_out_path,
                    ambient_bed_path=ambient_bed_path,
                )
        finally:
            cleanup_raw_master(raw_path, keep_raw=keep_raw)

    # Render 9x16_short
    if need_short:
        concat_short = inter_dir / f"{ep_id}_short_concat.mp4"
        concat_segments(short_seg_files, inter_dir / f"{ep_id}_short_concat.txt", concat_short)

        vo_mp3 = inter_dir / f"{ep_id}_vo.mp3"
        vo_srt = inter_dir / f"{ep_id}_vo.srt"
        vo_ass = inter_dir / f"{ep_id}_captions.ass"
        if force:
            for p in (vo_mp3, vo_srt, vo_ass):
                p.unlink(missing_ok=True)

        use_vo = False
        if enable_vo:
            try:
                use_vo = generate_vo_and_ass(episode, vo_mp3, vo_srt, vo_ass)
            except Exception as exc:
                print(f"  [!] Voiceover unavailable ({exc}); falling back to clean archival audio bed.", flush=True)
                use_vo = False

        metrics = render_9x16_short(
            episode,
            concat_short,
            output_paths["9x16_short"],
            vo_mp3=vo_mp3 if use_vo else None,
            ass_path=vo_ass if use_vo else None,
        )
        result_outputs["9x16_short"]["status"] = "completed"
        result_outputs["9x16_short"]["metrics"] = metrics

    # Render 16x9_longform and/or 16x9_screener
    if need_long:
        concat_long = inter_dir / f"{ep_id}_long_concat.mp4"
        concat_segments(long_seg_files, inter_dir / f"{ep_id}_long_concat.txt", concat_long)

        for mode in ("16x9_longform", "16x9_screener"):
            if mode in modes_to_build:
                metrics = render_16x9_output(episode, mode, concat_long, output_paths[mode])
                result_outputs[mode]["status"] = "completed"
                result_outputs[mode]["metrics"] = metrics

    # Generate thumbnails (skip if both already exist and not forced)
    if force or not (yt_thumb_path.exists() and vert_cover_path.exists()):
        if output_paths["16x9_longform"].exists():
            ref_mp4, from_short = output_paths["16x9_longform"], False
        elif output_paths["9x16_short"].exists():
            ref_mp4, from_short = output_paths["9x16_short"], True
        elif output_paths["16x9_screener"].exists():
            ref_mp4, from_short = output_paths["16x9_screener"], False
        else:
            ref_mp4, from_short = None, False

        if ref_mp4 is not None:
            generate_episode_thumbnails(
                episode, ref_mp4, from_short, yt_thumb_path, vert_cover_path, inter_dir, repo_thumb_dir
            )

    # Optional Google Drive upload
    if upload:
        folder_id = track_manifest.get("drive_staging_folder_id", DRIVE_UCF_FOLDER_ID)
        for mode in requested_modes:
            if output_paths[mode].exists():
                upload_file_to_drive(output_paths[mode], folder_id)
        for img_p in (yt_thumb_path, vert_cover_path):
            if img_p.exists():
                upload_file_to_drive(img_p, folder_id)

    all_done = all(result_outputs[m]["status"] == "completed" for m in REQUIRED_OUTPUT_MODES)
    any_done = any(result_outputs[m]["status"] == "completed" for m in REQUIRED_OUTPUT_MODES)
    status = "completed" if all_done else ("partial" if any_done else "planned")

    return {
        "outputs": result_outputs,
        "yt_thumb": str(yt_thumb_path),
        "vert_cover": str(vert_cover_path),
        "status": status,
    }


def run_pipeline(
    track: str = "all",
    episode_ids: list[str] | None = None,
    modes: tuple[str, ...] = REQUIRED_OUTPUT_MODES,
    work_root: pathlib.Path = DEFAULT_WORK_ROOT,
    raw_source_dir: pathlib.Path | None = None,
    unified_manifest_path: pathlib.Path = UNIFIED_MANIFEST_PATH,
    force: bool = False,
    thumbs_only: bool = False,
    enable_vo: bool = True,
    upload: bool = False,
    keep_raw: bool = False,
    sync_repo_thumbs: bool = True,
    validate_only: bool = False,
) -> dict[str, Any]:
    t0 = time.time()
    validation = validate_wave2_manifests()
    print(
        f"[VALIDATED] Wave 2 manifests cover {validation['wave2_tier1_count']}/16 unproduced "
        f"Case Files Tier 1 reels ({validation['total_case_files_tier1']}/19 = {validation['coverage_pct']:.1f}% total Tier 1 coverage) "
        f"across {validation['episode_count']} episodes in {len(validation['tracks'])} tracks.",
        flush=True,
    )
    if validate_only:
        return validation

    manifests = load_track_manifests()
    out_root = work_root / "ready_to_post"
    raw_cache_dir = work_root / "raw_cache"
    inter_root = work_root / "intermediate"
    for d in (out_root, raw_cache_dir, inter_root):
        d.mkdir(parents=True, exist_ok=True)

    # Load or initialize unified Wave 2 manifest
    if unified_manifest_path.exists():
        try:
            unified = json.loads(unified_manifest_path.read_text(encoding="utf-8"))
        except Exception:
            unified = build_initial_unified_manifest(manifests, validation, out_root)
    else:
        unified = build_initial_unified_manifest(manifests, validation, out_root)

    unified_by_id = {ep["id"]: ep for ep in unified.get("episodes", [])}
    # Ensure all manifest episodes exist in unified manifest
    fresh = build_initial_unified_manifest(manifests, validation, out_root)
    for ep in fresh["episodes"]:
        if ep["id"] not in unified_by_id:
            unified["episodes"].append(ep)
            unified_by_id[ep["id"]] = ep

    selected_tracks = list(TRACK_NAMES) if track == "all" else [track]
    ep_filter = {x.strip().upper() for x in episode_ids} if episode_ids else None

    target_pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for trk in selected_tracks:
        m = manifests[trk]
        for ep in m["episodes"]:
            if ep_filter and ep["id"].upper() not in ep_filter:
                continue
            target_pairs.append((m, ep))

    if not target_pairs:
        raise ValueError(f"No episodes matched track='{track}' and episodes={episode_ids}")

    # Prepare Camp Fire ambient flame audio bed if any silent episode is targeted
    ambient_bed_path: pathlib.Path | None = None
    if any(ep.get("silent_source") for _, ep in target_pairs) and not thumbs_only:
        ambient_bed_path = prepare_fire_ambient_bed(
            manifests["camp_fire"]["ambient_audio_bed"],
            raw_cache_dir=raw_cache_dir,
            inter_dir=inter_root,
            raw_source_dir=raw_source_dir,
            keep_raw=keep_raw,
        )

    manifest_targets = [unified_manifest_path, out_root / "wave2_manifest.json"]

    for idx, (track_manifest, ep) in enumerate(target_pairs, 1):
        ep_id = ep["id"]
        print(f"\n==================================================================", flush=True)
        print(f"[{idx}/{len(target_pairs)}] {ep_id} ({ep['track']}): {ep['title']}", flush=True)
        print(f"==================================================================", flush=True)

        ep_result = process_episode(
            episode=ep,
            track_manifest=track_manifest,
            requested_modes=modes,
            work_root=work_root,
            raw_source_dir=raw_source_dir,
            ambient_bed_path=ambient_bed_path,
            force=force,
            thumbs_only=thumbs_only,
            enable_vo=enable_vo,
            upload=upload,
            keep_raw=keep_raw,
            sync_repo_thumbs=sync_repo_thumbs,
        )

        # Incrementally update unified manifest after each episode
        entry = unified_by_id[ep_id]
        entry["outputs"] = ep_result["outputs"]
        entry["yt_thumb"] = ep_result["yt_thumb"]
        entry["vert_cover"] = ep_result["vert_cover"]
        entry["status"] = ep_result["status"]
        save_unified_manifest(unified, manifest_targets)

    elapsed = time.time() - t0
    print(f"\n[DONE] Wave 2 pipeline completed {len(target_pairs)} episode(s) in {elapsed:.1f}s.", flush=True)
    return unified


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="FOX40 Broadcast Archive — Wave 2 Series & B2B Screener Pipeline"
    )
    parser.add_argument(
        "--track",
        choices=("true_crime", "puente_series", "camp_fire", "all"),
        default="all",
        help="Track to process (default: all)",
    )
    parser.add_argument(
        "--episode",
        type=str,
        default=None,
        help="Comma-separated episode IDs to process (e.g. UCF_W2_TC01,UCF_W2_P02)",
    )
    parser.add_argument(
        "--modes",
        type=str,
        default=",".join(REQUIRED_OUTPUT_MODES),
        help="Comma-separated output modes (9x16_short,16x9_longform,16x9_screener)",
    )
    parser.add_argument("--validate-only", action="store_true", help="Run pre-flight catalog validation and exit")
    parser.add_argument("--thumbs-only", action="store_true", help="Regenerate only thumbnails and vertical covers")
    parser.add_argument("--force", action="store_true", help="Force re-rendering even if outputs already exist")
    parser.add_argument("--no-vo", action="store_true", help="Skip edge-tts voiceover and render with archival/ambient audio")
    parser.add_argument("--upload", action="store_true", help="Upload rendered deliverables to Google Drive")
    parser.add_argument("--keep-raw", action="store_true", help="Keep raw masters in raw_cache instead of purging after extraction")
    parser.add_argument("--work-root", type=pathlib.Path, default=DEFAULT_WORK_ROOT, help="Working staging directory")
    parser.add_argument("--raw-source-dir", type=pathlib.Path, default=None, help="Optional local directory containing pre-staged raw masters")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    ep_ids = [x.strip() for x in args.episode.split(",") if x.strip()] if args.episode else None
    modes = tuple(x.strip() for x in args.modes.split(",") if x.strip())
    invalid_modes = [m for m in modes if m not in REQUIRED_OUTPUT_MODES]
    if invalid_modes:
        raise ValueError(f"Invalid output mode(s): {invalid_modes}. Allowed: {REQUIRED_OUTPUT_MODES}")

    run_pipeline(
        track=args.track,
        episode_ids=ep_ids,
        modes=modes,
        work_root=args.work_root,
        raw_source_dir=args.raw_source_dir,
        force=args.force,
        thumbs_only=args.thumbs_only,
        enable_vo=not args.no_vo,
        upload=args.upload,
        keep_raw=args.keep_raw,
        validate_only=args.validate_only,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
