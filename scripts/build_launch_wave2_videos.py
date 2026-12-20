import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
from collections import Counter

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover - only required when generating thumbnails
    Image = ImageDraw = ImageFont = None

GDRIVE_BIN = shutil.which("gdrive") or "gdrive"
FFMPEG_BIN = shutil.which("ffmpeg") or r"C:\ProgramData\chocolatey\bin\ffmpeg.exe"
FFPROBE_BIN = shutil.which("ffprobe") or r"C:\ProgramData\chocolatey\bin\ffprobe.exe"
REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
WORK_ROOT_STR = r"C:\Users\adam\AppData\Local\Temp\fox40_launch_wave2_build"
WORK_ROOT = pathlib.Path(WORK_ROOT_STR)
RAW_CACHE = WORK_ROOT / "raw_cache"
INTER_DIR = WORK_ROOT / "intermediate"
OUT_ROOT = WORK_ROOT / "ready_to_post"
BRANDING_SRC_DIR = REPO_ROOT / "assets" / "branding"
DOCS_DIR = REPO_ROOT / "docs"
THUMB_DT_DIR = REPO_ROOT / "assets" / "thumbnails" / "deadstock_tapes"
MANIFEST_REPO_PATH = REPO_ROOT / "catalog" / "launch_wave2_manifest.json"
MASTER_CATALOG_PATH = REPO_ROOT / "catalog" / "master_catalog.json"

BRAND_FOLDER = "01_Deadstock_Tapes_Wave2"

ALLOWED_FRANCHISES = (
    "B-Roll & Breds",
    "The Tunnel Tape",
    "The Raw Feed",
)

FRANCHISE_QUOTAS = {
    "B-Roll & Breds": 1,
    "The Tunnel Tape": 2,
    "The Raw Feed": 3,
}

MAX_TITLE_LEN = 52  # Titles must be strictly < 52 characters

# Pre-rendered 60fps progressive 16:9 Drive masters from scripts/build_distribution_pack.py
PRE_RENDERED_60FPS_MASTERS = {
    "16GOdNLSbiB90Xm6qhBobqG7H8nWDbIn7": "02A_2004_Kings_Bibby_vs_Pistons_16x9_Master_60fps.mp4",
    "1J09rulWONxIc817tHDlWzuwcNa9p7TJ-": "03A_2000s_Kings_vs_76ers_Iverson_16x9_Master_60fps.mp4",
    "173vUmZCtQb2q_hf2arrR5eEXxDC96jUm": "04A_49ers_Steve_Mariucci_Press_Conf_16x9_Master_60fps.mp4",
}

# Explicitly excluded assets (graphic injury / ESPN copyright: FOX40-0098 Zanardi Crash.mov)
FORBIDDEN_DRIVE_IDS = {
    "1UnzmfwKXHscDIRyM880bIfd4z4KnediJ",
}
FORBIDDEN_NAME_TOKENS = ("ZANARDI", "FOX40-0098")

BLOOPER_MIN_SEC = 15.0
BLOOPER_MAX_SEC = 45.0

VIDEOS = [
    # ==================== DEADSTOCK TAPES — LAUNCH WAVE 2 (8 VIDEOS) ====================
    {
        "id": "MTV_06",
        "brand": "Deadstock Tapes",
        "franchise": "B-Roll & Breds",
        "title": "2004 Kings vs Pistons Throwbacks | B-Roll & Breds",
        "source_tier": "Pre-rendered 60fps Master (02A)",
        "voice": "en-US-GuyNeural",
        "accent_hex": "E2B455",       # Mustard Gold
        "accent_rgb": (226, 180, 85),
        "accent_ass": "&H0055B4E2",   # BGR for ASS (&H00BBGGRR)
        "sub_hex": "7AA89F",          # Vintage Mint-Teal
        "badge_text": "DEADSTOCK TAPES  |  B-ROLL & BREDS",
        "header_title": "2004 KINGS vs. PISTONS THROWBACKS",
        "header_sub": "POWDER BLUE ROYALS  •  ARCO ARENA  •  60FPS MASTER",
        "thumb_ts": 5.5,
        "thumb_focus_y": 0.35,
        "thumb_tc": "TC 03:01:05:02",
        "thumb_hook": "POWDER BLUES",
        "thumb_hook_rgb": (255, 228, 0),
        "out_name": "MTV_06_2004_Kings_Bibby_Powder_Blue_vs_Pistons_5994fps.mp4",
        "narration": (
            "Mid-2000s NBA aesthetics at their peak. Preserved on a sixty-frames-per-second "
            "broadcast master, watch the Sacramento Kings rock their powder-blue Rochester Royals "
            "throwback uniforms against the reigning champion Detroit Pistons. From crisp mid-range "
            "pull-ups to Rasheed Wallace and Ben Wallace patrolling the paint, this uncut court feed "
            "captures an iconic era of NBA jerseys and sneakers. Follow Deadstock Tapes for uncut sports history."
        ),
        "segments": [
            {
                "drive_id": "16GOdNLSbiB90Xm6qhBobqG7H8nWDbIn7",
                "raw_name": "02A_2004_Kings_Bibby_vs_Pistons_16x9_Master_60fps.mp4",
                "ss": 0.0,
                "t": 13.5,
                "pre_deinterlaced_crop": "crop=1440:1080:240:0",
                "keep_raw": False,
            },
        ],
    },
    {
        "id": "MTV_07",
        "brand": "Deadstock Tapes",
        "franchise": "The Tunnel Tape",
        "title": "Allen Iverson 76ers Courtside | The Tunnel Tape",
        "source_tier": "Pre-rendered 60fps Master (03A / FOX40-0011)",
        "voice": "en-US-GuyNeural",
        "accent_hex": "E2B455",
        "accent_rgb": (226, 180, 85),
        "accent_ass": "&H0055B4E2",
        "sub_hex": "7AA89F",
        "badge_text": "DEADSTOCK TAPES  |  THE TUNNEL TAPE",
        "header_title": "ALLEN IVERSON 76ERS vs. KINGS",
        "header_sub": "2000s NBA  •  ARM SLEEVE & HEADBAND  •  60FPS MASTER",
        "thumb_ts": 10.0,
        "thumb_focus_y": 0.32,
        "thumb_tc": "TC 03:01:05:03",
        "thumb_hook": "IVERSON RAW",
        "thumb_hook_rgb": (255, 228, 0),
        "out_name": "MTV_07_2000s_Allen_Iverson_76ers_vs_Kings_Courtside_5994fps.mp4",
        "narration": (
            "Raw 2000s broadcast master tape of Allen Iverson and the Philadelphia 76ers battling "
            "the Sacramento Kings down to the wire. Wearing his signature headband and shooting sleeve, "
            "The Answer slices through defenders in a 101-to-99 thriller alongside Corliss Williamson "
            "on the baseline. Restored at true sixty frames per second straight from the FOX40 sports vault. "
            "Follow Deadstock Tapes for uncut sports history."
        ),
        "segments": [
            {
                "drive_id": "1J09rulWONxIc817tHDlWzuwcNa9p7TJ-",
                "raw_name": "03A_2000s_Kings_vs_76ers_Iverson_16x9_Master_60fps.mp4",
                "ss": 0.0,
                "t": 27.0,
                "pre_deinterlaced_crop": "crop=1440:1080:240:0",
                "keep_raw": False,
            },
        ],
    },
    {
        "id": "MTV_08",
        "brand": "Deadstock Tapes",
        "franchise": "The Raw Feed",
        "title": "1990s Steve Mariucci 49ers Uncut | The Raw Feed",
        "source_tier": "Pre-rendered 60fps Master (04A)",
        "voice": "en-US-GuyNeural",
        "accent_hex": "E2B455",
        "accent_rgb": (226, 180, 85),
        "accent_ass": "&H0055B4E2",
        "sub_hex": "7AA89F",
        "badge_text": "DEADSTOCK TAPES  |  THE RAW FEED",
        "header_title": "STEVE MARIUCCI 49ERS RAW FEED",
        "header_sub": "LATE 1990s  •  PRESS CONFERENCE & BANTER  •  60FPS MASTER",
        "thumb_ts": 12.0,
        "thumb_focus_y": 0.30,
        "thumb_tc": "TC 10:18:98:04",
        "thumb_hook": "MOOCH UNCUT",
        "thumb_hook_rgb": (255, 228, 0),
        "out_name": "MTV_08_1990s_49ers_Steve_Mariucci_Press_Conf_Raw_Feed_5994fps.mp4",
        "narration": (
            "Unfiltered late-1990s NFL locker-room and podium access with San Francisco 49ers head coach "
            "Steve Mariucci. Before social media teams polished every press conference, local broadcast "
            "cameras kept rolling for candid off-camera banter with beat reporters and raw film breakdowns. "
            "Preserved from the pre-rendered sixty-frames-per-second archive master. "
            "Follow Deadstock Tapes for uncut sports history."
        ),
        "segments": [
            {
                "drive_id": "173vUmZCtQb2q_hf2arrR5eEXxDC96jUm",
                "raw_name": "04A_49ers_Steve_Mariucci_Press_Conf_16x9_Master_60fps.mp4",
                "ss": 0.0,
                "t": 30.5,
                "pre_deinterlaced_crop": "crop=1440:1080:240:0",
                "keep_raw": False,
            },
        ],
    },
    {
        "id": "MTV_09",
        "brand": "Deadstock Tapes",
        "franchise": "The Raw Feed",
        "title": "1990s Sprewell vs Richmond Uncut | The Raw Feed",
        "source_tier": "Tier 1: Crown Jewels (FOX40-0026)",
        "voice": "en-US-GuyNeural",
        "accent_hex": "E2B455",
        "accent_rgb": (226, 180, 85),
        "accent_ass": "&H0055B4E2",
        "sub_hex": "7AA89F",
        "badge_text": "DEADSTOCK TAPES  |  THE RAW FEED",
        "header_title": "90s SPREWELL vs. RICHMOND HIDDEN TAPE",
        "header_sub": "WARRIORS AT KINGS  •  ARCO ARENA  •  FOUND ON BLOOPER1",
        "thumb_ts": 14.0,
        "thumb_focus_y": 0.36,
        "thumb_tc": "TC 18:28:95:15",
        "thumb_hook": "HIDDEN 90s NBA",
        "thumb_hook_rgb": (255, 228, 0),
        "out_name": "MTV_09_1990s_Sprewell_vs_Richmond_Hidden_Blooper1_Tape_5994fps.mp4",
        "narration": (
            "Buried at the eighteen-minute mark of an unlabeled station blooper reel, our visual audit "
            "uncovered nearly three minutes of raw 1990s NBA baseline footage. Watch Golden State Warriors "
            "guard Latrell Sprewell pushing the break in number fifteen while Sacramento Kings legend "
            "Mitch Richmond answers with silky pull-up jumpers inside original ARCO Arena. "
            "Optical field-bob restored to sixty frames per second. Follow Deadstock Tapes for uncut sports history."
        ),
        "segments": [
            {
                # Spliced inside BLOOPER1.mov at 18:28-21:06 (1108.0s - 1266.0s); kept strictly 15-45s
                "drive_id": "1oZA_GrAS169hvffUYnuQa5ccHLl3frwQ",
                "raw_name": "FOR_KATIE__BLOOPER1_7290786.mov",
                "ss": 1108.0,
                "t": 25.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1oZA_GrAS169hvffUYnuQa5ccHLl3frwQ",
                "raw_name": "FOR_KATIE__BLOOPER1_7290786.mov",
                "ss": 1165.0,
                "t": 20.0,
                "keep_raw": True,
            },
        ],
    },
    {
        "id": "MTV_10",
        "brand": "Deadstock Tapes",
        "franchise": "The Raw Feed",
        "title": "1980s Newsroom Studio Bloopers | The Raw Feed",
        "source_tier": "Tier 1: Crown Jewels (FOX40-0026 / FOX40-0024)",
        "voice": "en-US-GuyNeural",
        "accent_hex": "E2B455",
        "accent_rgb": (226, 180, 85),
        "accent_ass": "&H0055B4E2",
        "sub_hex": "7AA89F",
        "badge_text": "DEADSTOCK TAPES  |  THE RAW FEED",
        "header_title": "UNAIRED NEWSROOM BLOOPERS VOL. 1",
        "header_sub": "HOT MICS  •  STUDIO COLLAPSES  •  PRO-RES MASTER",
        "thumb_ts": 10.0,
        "thumb_focus_y": 0.34,
        "thumb_tc": "TC 00:45:89:10",
        "thumb_hook": "HOT MIC FAILS",
        "thumb_hook_rgb": (255, 228, 0),
        "out_name": "MTV_10_1980s_FOX40_Newsroom_Studio_Bloopers_Vol1_5994fps.mp4",
        "narration": (
            "Pulled straight from FOX40's internal three-reel station blooper vault, these tight "
            "off-air newsroom outtakes were never meant for public broadcast. From sudden studio light "
            "collapses to uncontrollable anchor giggling fits and teleprompter meltdowns, this is raw "
            "local television history restored in crisp sixty frames per second. "
            "Follow Deadstock Tapes for uncut off-air broadcast reels."
        ),
        "segments": [
            {
                # Tight 15-45s on-set anchor blooper cut from BLOOPER1 (avoiding staff slideshows)
                "drive_id": "1oZA_GrAS169hvffUYnuQa5ccHLl3frwQ",
                "raw_name": "FOR_KATIE__BLOOPER1_7290786.mov",
                "ss": 45.0,
                "t": 20.0,
                "keep_raw": False,
            },
            {
                # Tight 15-45s studio mishap cut from BLOOPER2
                "drive_id": "1_lCA24WFToBkaM8OHIC9y_N8_Z1_bRrh",
                "raw_name": "FOR_KATIE__BLOOPER2_7290791.mov",
                "ss": 60.0,
                "t": 22.0,
                "keep_raw": True,
            },
        ],
    },
    {
        "id": "MTV_11",
        "brand": "Deadstock Tapes",
        "franchise": "The Raw Feed",
        "title": "1990s Live TV Anchor Outtakes | The Raw Feed",
        "source_tier": "Tier 1: Crown Jewels (FOX40-0024 / FOX40-0025)",
        "voice": "en-US-GuyNeural",
        "accent_hex": "E2B455",
        "accent_rgb": (226, 180, 85),
        "accent_ass": "&H0055B4E2",
        "sub_hex": "7AA89F",
        "badge_text": "DEADSTOCK TAPES  |  THE RAW FEED",
        "header_title": "UNAIRED LIVE ANCHOR OUTTAKES VOL. 2",
        "header_sub": "CROSS-TALK CHAOS  •  WEATHER GREEN SCREEN  •  59.94FPS",
        "thumb_ts": 11.0,
        "thumb_focus_y": 0.34,
        "thumb_tc": "TC 03:00:94:11",
        "thumb_hook": "LIVE TV CHAOS",
        "thumb_hook_rgb": (255, 228, 0),
        "out_name": "MTV_11_1990s_FOX40_Live_TV_Anchor_Outtakes_Vol2_5994fps.mp4",
        "narration": (
            "When the satellite microwave link freezes mid-broadcast and the weather green screen goes "
            "off the rails, the news desk unravels in real time. Culled from thirty years of uncut "
            "FOX40 control-room reels, these tight anchor outtakes capture classic 1990s live TV chaos "
            "at true sixty frames per second. Follow Deadstock Tapes for uncut off-air broadcast reels."
        ),
        "segments": [
            {
                # Tight 15-45s cut from BLOOPER2
                "drive_id": "1_lCA24WFToBkaM8OHIC9y_N8_Z1_bRrh",
                "raw_name": "FOR_KATIE__BLOOPER2_7290791.mov",
                "ss": 180.0,
                "t": 20.0,
                "keep_raw": False,
            },
            {
                # Tight 15-45s cut from BLOOPER3
                "drive_id": "1g_nzRBU5rPKW4fxXAq5enn7AcJEcUHud",
                "raw_name": "FOR_KATIE__BLOOPER3_7290801.mov",
                "ss": 90.0,
                "t": 22.0,
                "keep_raw": False,
            },
        ],
    },
    {
        "id": "MTV_12",
        "brand": "Deadstock Tapes",
        "franchise": "The Tunnel Tape",
        "title": "1989 Kings Legends Motta & Peja | The Tunnel Tape",
        "source_tier": "Tier 1: Crown Jewels (FOX40-0027)",
        "voice": "en-US-GuyNeural",
        "accent_hex": "E2B455",
        "accent_rgb": (226, 180, 85),
        "accent_ass": "&H0055B4E2",
        "sub_hex": "7AA89F",
        "badge_text": "DEADSTOCK TAPES  |  THE TUNNEL TAPE",
        "header_title": "KINGS COACHING LEGENDS 2VUY MASTER",
        "header_sub": "DICK MOTTA  •  WAYMAN TISDALE  •  PEJA STOJAKOVIC",
        "thumb_ts": 12.0,
        "thumb_focus_y": 0.35,
        "thumb_tc": "TC 01:14:90:04",
        "thumb_hook": "2VUY MASTER",
        "thumb_hook_rgb": (255, 228, 0),
        "out_name": "MTV_12_1989_2002_Kings_Coaching_Legends_Motta_Tisdale_Peja_5994fps.mp4",
        "narration": (
            "Captured on a pristine 168-megabit uncompressed studio master tape, this reel spans over "
            "a decade of Sacramento Kings sideline history. Watch Hall of Fame coach Dick Motta pacing "
            "the original ARCO Arena floor, Jerry Reynolds breaking down practice, Wayman Tisdale working "
            "the post, and Rick Adelman running shooting drills with a young Peja Stojakovic. "
            "Follow Deadstock Tapes for uncut sports history."
        ),
        "segments": [
            {
                "drive_id": "1rLgfQk9VuVzN6qYHrAzs9tWhkKy9qW-p",
                "raw_name": "FOR_AMY_2__Untitled_04_6039352.mov",
                "ss": 8.0,
                "t": 16.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1rLgfQk9VuVzN6qYHrAzs9tWhkKy9qW-p",
                "raw_name": "FOR_AMY_2__Untitled_04_6039352.mov",
                "ss": 42.0,
                "t": 15.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1rLgfQk9VuVzN6qYHrAzs9tWhkKy9qW-p",
                "raw_name": "FOR_AMY_2__Untitled_04_6039352.mov",
                "ss": 82.0,
                "t": 16.0,
                "keep_raw": False,
            },
        ],
    },
    {
        "id": "MTV_13",
        "brand": "Deadstock Tapes",
        "franchise": "The Tunnel Tape",
        "title": "1980s Joe Montana 49ers Tape | The Tunnel Tape",
        "source_tier": "Tier 2: High Significance (FOX40-0042)",
        "voice": "en-US-GuyNeural",
        "accent_hex": "E2B455",
        "accent_rgb": (226, 180, 85),
        "accent_ass": "&H0055B4E2",
        "sub_hex": "7AA89F",
        "badge_text": "DEADSTOCK TAPES  |  THE TUNNEL TAPE",
        "header_title": "1980s SAN FRANCISCO 49ERS VAULT",
        "header_sub": "JOE MONTANA  •  KEENA TURNER  •  CANDLESTICK PARK",
        "thumb_ts": 15.0,
        "thumb_focus_y": 0.34,
        "thumb_tc": "TC 11:08:87:16",
        "thumb_hook": "80s 49ERS",
        "thumb_hook_rgb": (255, 228, 0),
        "out_name": "MTV_13_1980s_SF_49ers_Joe_Montana_Keena_Turner_Locker_Room_5994fps.mp4",
        "narration": (
            "Step back inside the 1980s San Francisco 49ers dynasty locker room at Candlestick Park. "
            "Preserved on an archival FOX40 anniversary ProRes master, watch raw post-game scrums with "
            "linebacker Keena Turner and vintage coverage of Joe Montana navigating a rare mid-season "
            "slump during the Bill Walsh era. Restored to sixty frames per second straight from the vault. "
            "Follow Deadstock Tapes for uncut sports history."
        ),
        "segments": [
            {
                # Keena Turner 1980s interview (#2 on ANNIVERSARY6 contact sheet)
                "drive_id": "1fL53Zo6jiyz0UQhkCvIioE7HSEz0j0gE",
                "raw_name": "FOR_AMY_2__ANNIVERSARY6_6890405.mov",
                "ss": 62.0,
                "t": 22.0,
                "keep_raw": True,
            },
            {
                # Joe Montana "Montana's Slump" (#3 on ANNIVERSARY6 contact sheet)
                "drive_id": "1fL53Zo6jiyz0UQhkCvIioE7HSEz0j0gE",
                "raw_name": "FOR_AMY_2__ANNIVERSARY6_6890405.mov",
                "ss": 105.0,
                "t": 22.0,
                "keep_raw": False,
            },
        ],
    },
]


def build_segment_vf(seg_spec):
    """
    Returns the FFmpeg -vf filtergraph string for normalizing a segment to
    1080x810 @ 59.94 fps progressive yuv420p.
    Pre-rendered 60fps masters use pre_deinterlaced_crop without bwdif;
    interlaced source reels apply bwdif=mode=1:parity=-1:deint=0.
    """
    crop_pre = seg_spec.get("pre_deinterlaced_crop")
    if crop_pre:
        return f"{crop_pre},scale=1080:810:flags=lanczos,setsar=1,fps=60000/1001,format=yuv420p"
    return (
        "bwdif=mode=1:parity=-1:deint=0,"
        "scale=1080:810:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=1080:810,setsar=1,fps=60000/1001,format=yuv420p"
    )


def _load_catalog_tiers(catalog_path=MASTER_CATALOG_PATH):
    tiers = {}
    if catalog_path and pathlib.Path(catalog_path).exists():
        data = json.loads(pathlib.Path(catalog_path).read_text(encoding="utf-8"))
        for item in data:
            did = item.get("drive_id")
            if did:
                tiers[did] = (item.get("tier", ""), item.get("id", ""), item.get("filename", ""))
    return tiers


def validate_wave2_lineup(videos=None, catalog_path=MASTER_CATALOG_PATH, print_summary=True):
    """
    Startup assertion gate for Wave 2 Deadstock Tapes lineup.
    Verifies:
      - Franchise quotas (B-Roll & Breds >= 1, The Tunnel Tape >= 2, The Raw Feed >= 3)
      - Title length strictly < 52 chars with valid Deadstock Tapes franchise suffix
      - Pre-rendered 60fps masters (02A, 03A, 04A) use pre_deinterlaced_crop without bwdif
      - Interlaced reels (BLOOPER1-3, FOX40-0027, ANNIVERSARY6) apply bwdif=mode=1
      - Every BLOOPER1-3 segment duration is within 15-45 seconds
      - FOX40-0098 (Zanardi Crash) is excluded
      - Every source asset belongs to Tier 1, Tier 2, or pre-rendered 60fps Wave 2 masters
    Raises ValueError with a clear summary if any rule fails.
    """
    if videos is None:
        videos = VIDEOS

    errors = []
    franchise_counts = Counter()
    catalog_tiers = _load_catalog_tiers(catalog_path)

    for vid in videos:
        vid_id = vid.get("id", "<unknown>")
        title = vid.get("title", "")
        franchise = vid.get("franchise", "")
        badge_text = vid.get("badge_text", "")

        # 1. Franchise and title suffix validation
        if franchise not in ALLOWED_FRANCHISES:
            errors.append(f"{vid_id}: invalid franchise '{franchise}' (allowed: {', '.join(ALLOWED_FRANCHISES)})")
        else:
            franchise_counts[franchise] += 1

        expected_suffix = f"| {franchise}"
        if not title.endswith(expected_suffix):
            errors.append(f"{vid_id}: title '{title}' must end with '{expected_suffix}'")
        if len(title) >= MAX_TITLE_LEN:
            errors.append(f"{vid_id}: title length {len(title)} violates <{MAX_TITLE_LEN}-char rule: '{title}'")
        if badge_text and not badge_text.upper().endswith(franchise.upper()):
            errors.append(f"{vid_id}: badge_text '{badge_text}' does not match franchise '{franchise}'")

        # 2. Segment validation
        segments = vid.get("segments", [])
        if not segments:
            errors.append(f"{vid_id}: has no segments defined")
            continue

        total_dur = 0.0
        for s_idx, seg in enumerate(segments):
            drive_id = seg.get("drive_id", "")
            raw_name = seg.get("raw_name", "")
            raw_upper = raw_name.upper()
            dur = float(seg.get("t", 0.0))
            total_dur += dur

            # Forbidden asset check (FOX40-0098 / Zanardi Crash)
            if drive_id in FORBIDDEN_DRIVE_IDS or any(tok in raw_upper for tok in FORBIDDEN_NAME_TOKENS):
                errors.append(f"{vid_id} seg[{s_idx}]: forbidden asset excluded from Wave 2 ({raw_name} / {drive_id})")

            vf = build_segment_vf(seg)
            is_pre_rendered = drive_id in PRE_RENDERED_60FPS_MASTERS or raw_name.startswith(("02A_", "03A_", "04A_"))

            if is_pre_rendered:
                if not seg.get("pre_deinterlaced_crop"):
                    errors.append(f"{vid_id} seg[{s_idx}]: pre-rendered 60fps master '{raw_name}' must set pre_deinterlaced_crop")
                if "bwdif" in vf:
                    errors.append(f"{vid_id} seg[{s_idx}]: pre-rendered 60fps master '{raw_name}' must not apply bwdif")
            else:
                if seg.get("pre_deinterlaced_crop"):
                    errors.append(f"{vid_id} seg[{s_idx}]: interlaced source '{raw_name}' must not set pre_deinterlaced_crop")
                if "bwdif=mode=1" not in vf:
                    errors.append(f"{vid_id} seg[{s_idx}]: interlaced source '{raw_name}' must apply bwdif=mode=1")

            # BLOOPER1-3 duration guardrail (15-45 seconds per segment)
            if "BLOOPER" in raw_upper:
                if not (BLOOPER_MIN_SEC <= dur <= BLOOPER_MAX_SEC):
                    errors.append(
                        f"{vid_id} seg[{s_idx}]: BLOOPER segment '{raw_name}' duration {dur}s "
                        f"must be within {BLOOPER_MIN_SEC:.0f}-{BLOOPER_MAX_SEC:.0f}s"
                    )

            # Tier check: must be pre-rendered 60fps master OR Tier 1 / Tier 2 in master_catalog.json
            if drive_id not in PRE_RENDERED_60FPS_MASTERS:
                if catalog_tiers:
                    tier_info = catalog_tiers.get(drive_id)
                    if not tier_info:
                        errors.append(f"{vid_id} seg[{s_idx}]: drive_id '{drive_id}' ({raw_name}) not found in master_catalog.json")
                    else:
                        tier_str, cat_id, _ = tier_info
                        if not (tier_str.startswith("Tier 1") or tier_str.startswith("Tier 2")):
                            errors.append(
                                f"{vid_id} seg[{s_idx}]: unvetted non-Tier 1/2 asset '{cat_id}' ({raw_name}) "
                                f"has tier '{tier_str}'"
                            )

        thumb_ts = float(vid.get("thumb_ts", 0.0))
        if thumb_ts >= total_dur:
            errors.append(f"{vid_id}: thumb_ts ({thumb_ts}s) must be less than total duration ({total_dur:.1f}s)")

    # 3. Franchise quota check
    for franchise, min_count in FRANCHISE_QUOTAS.items():
        actual = franchise_counts.get(franchise, 0)
        if actual < min_count:
            errors.append(
                f"Franchise quota failed for '{franchise}': got {actual}, required >= {min_count}"
            )

    if print_summary:
        print("Wave 2 Deadstock Tapes Franchise Breakdown:", flush=True)
        for franchise in ALLOWED_FRANCHISES:
            actual = franchise_counts.get(franchise, 0)
            req = FRANCHISE_QUOTAS[franchise]
            mark = "OK" if actual >= req else "FAIL"
            print(f"  - {franchise}: {actual} (target >= {req}) [{mark}]", flush=True)
        print(f"  Total Wave 2 deliverables: {len(videos)}", flush=True)

    if errors:
        msg = "Wave 2 startup validation FAILED:\n  - " + "\n  - ".join(errors)
        raise ValueError(msg)

    return dict(franchise_counts)


def format_manifest_entry(vid):
    """Builds a Wave 1-compatible manifest entry using canonical Windows output paths."""
    vid_id = vid["id"]
    base = pathlib.PureWindowsPath(WORK_ROOT_STR) / "ready_to_post" / BRAND_FOLDER
    return {
        "id": vid_id,
        "title": vid["title"],
        "mp4": str(base / vid["out_name"]),
        "yt_thumb": str(base / f"{vid_id}_YT_Thumb_1280x720.jpg"),
        "vert_cover": str(base / f"{vid_id}_Vertical_Cover_1080x1920.jpg"),
    }


def write_wave2_manifest(manifest_entries, write_out_root=True):
    manifest_json = json.dumps(manifest_entries, indent=2) + "\n"
    MANIFEST_REPO_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_REPO_PATH.write_text(manifest_json, encoding="utf-8")
    if write_out_root and os.name == "nt":
        OUT_ROOT.mkdir(parents=True, exist_ok=True)
        (OUT_ROOT / "launch_wave2_manifest.json").write_text(manifest_json, encoding="utf-8")


def run_cmd(cmd, desc):
    print(f"  [*] {desc}...", flush=True)
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"  [!] FAILED {desc}:\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}", flush=True)
        raise RuntimeError(f"Command failed: {desc}")
    return res.stdout


def download_raw(drive_id, raw_name):
    dest = RAW_CACHE / raw_name
    if dest.exists() and dest.stat().st_size > 1_000_000:
        print(f"  [+] Using cached {raw_name} ({dest.stat().st_size / 1e6:.1f} MB)", flush=True)
        return dest
    cmd = [GDRIVE_BIN, "readonly", "download", drive_id, "--out", str(dest)]
    run_cmd(cmd, f"Downloading {raw_name} ({drive_id})")
    return dest


def extract_normalized_segment(raw_path, seg_spec, out_seg_path, audio_bed_path=None):
    """
    Normalizes any archival source (4:3 SD interlaced, 16:9 HD, or pre-rendered 60fps master)
    into a uniform 1080x810 @ 59.94 fps progressive MP4 with 48kHz stereo audio.
    """
    ss = seg_spec["ss"]
    t = seg_spec["t"]
    silent = seg_spec.get("silent_source", False)
    vf = build_segment_vf(seg_spec)

    cmd = [FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error", "-ss", str(ss), "-t", str(t), "-i", str(raw_path)]
    if silent and audio_bed_path and pathlib.Path(audio_bed_path).exists():
        cmd.extend(["-t", str(t), "-i", str(audio_bed_path)])
        cmd.extend([
            "-vf", vf,
            "-af", "aresample=48000,pan=stereo|c0=c0|c1=c0",
            "-map", "0:v:0", "-map", "1:a:0",
        ])
    elif silent:
        cmd.extend(["-f", "lavfi", "-t", str(t), "-i", "anoisesrc=d=" + str(t) + ":c=brown:r=48000:a=0.015"])
        cmd.extend([
            "-vf", vf,
            "-af", "pan=stereo|c0=c0|c1=c0",
            "-map", "0:v:0", "-map", "1:a:0",
        ])
    else:
        cmd.extend([
            "-vf", vf,
            "-af", "aresample=48000,pan=stereo|c0=c0|c1=c0",
            "-map", "0:v:0", "-map", "0:a:0",
        ])

    cmd.extend([
        "-r", "60000/1001",
        "-c:v", "libx264", "-preset", "Ultrafast", "-crf", "15",
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
        str(out_seg_path),
    ])
    run_cmd(cmd, f"Extracting normalized segment {out_seg_path.name} (ss={ss}, t={t})")


def generate_vo_and_ass(vid_spec, vo_mp3_path, srt_path, ass_path):
    cmd = [
        sys.executable, "-m", "edge_tts",
        "-v", vid_spec["voice"],
        "--rate", "+6%",
        "-t", vid_spec["narration"],
        "--write-media", str(vo_mp3_path),
        "--write-subtitles", str(srt_path),
    ]
    run_cmd(cmd, f"Generating neural voiceover ({vid_spec['voice']}) for {vid_spec['id']}")

    srt_text = srt_path.read_text(encoding="utf-8")
    blocks = re.split(r"\n\s*\n", srt_text.strip())

    def parse_srt_ts(ts_str):
        ts_str = ts_str.strip().replace(",", ".")
        parts = ts_str.split(":")
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])

    def fmt_ass_ts(sec):
        sec = max(0.0, sec)
        h = int(sec // 3600)
        m = int((sec % 3600) // 60)
        s = sec % 60
        return f"{h}:{m:02d}:{s:05.2f}"

    accent_ass = vid_spec["accent_ass"]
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
        r"\b(1980s|1989|1990s|2000s|2004|Iverson|Mariucci|Sprewell|Richmond|Motta|Tisdale|Peja|Montana|49ers|Kings|Pistons|76ers|ARCO|FOX40)\b",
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
        txt = " ".join(lines[ts_idx + 1:])
        t_start_str, t_end_str = ts_line.split("-->")
        t0 = parse_srt_ts(t_start_str) + 0.60
        t1 = parse_srt_ts(t_end_str) + 0.60
        dur = max(0.2, t1 - t0)

        words = txt.split()
        if not words:
            continue
        chunk_size = 5
        chunks = [" ".join(words[i:i + chunk_size]) for i in range(0, len(words), chunk_size)]
        total_chars = sum(len(c) for c in chunks) or 1

        cur_t = t0
        for c in chunks:
            c_dur = dur * (len(c) / total_chars)
            c_end = cur_t + c_dur
            styled_c = c.upper()
            styled_c = highlight_re.sub(lambda m: f"{{\\c{accent_ass}}}{m.group(0)}{{\\c&H00FFFFFF&}}", styled_c)
            ass_lines.append(f"Dialogue: 0,{fmt_ass_ts(cur_t)},{fmt_ass_ts(c_end)},Default,,0,0,0,,{styled_c}")
            cur_t = c_end

    ass_path.write_text("\n".join(ass_lines), encoding="utf-8")


def esc_drawtext(s):
    return s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "")


def render_final_short(vid_spec, concat_mp4, vo_mp3, ass_path, out_mp4):
    accent = vid_spec["accent_hex"]
    sub_hex = vid_spec["sub_hex"]
    badge = esc_drawtext(vid_spec["badge_text"])
    title = esc_drawtext(vid_spec["header_title"])
    sub = esc_drawtext(vid_spec["header_sub"])
    tc_str = esc_drawtext(vid_spec.get("thumb_tc", "TC 00:00:00:00"))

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

    cmd = [
        FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(concat_mp4),
        "-i", str(vo_mp3),
        "-filter_complex", vf + ";" + af,
        "-map", "[vout]", "-map", "[aout]",
        "-r", "60000/1001",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    run_cmd(cmd, f"Rendering final narrated 59.94fps Short {out_mp4.name}")


def get_font(name, size):
    paths = {
        "impact": r"C:\Windows\Fonts\impact.ttf",
        "black": r"C:\Windows\Fonts\ariblk.ttf",
        "bold": r"C:\Windows\Fonts\arialbd.ttf",
        "regular": r"C:\Windows\Fonts\arial.ttf",
        "mono": r"C:\Windows\Fonts\consolab.ttf",
        "lucida": r"C:\Windows\Fonts\lucon.ttf",
    }
    p = paths.get(name, paths["bold"])
    if not pathlib.Path(p).exists():
        p = paths["bold"]
    return ImageFont.truetype(p, size)


def extract_natural_full_frame_16x9(mp4_path, ts_sec, focus_y=0.38):
    """
    Extracts a single 100% authentic, native-gamma 4:3 broadcast still (1080x810)
    from our 59.94fps master MP4 at ts_sec, and crops cleanly to 16:9 (1280x720)
    with ZERO artificial contrast/saturation/skin-smoothing filters.
    """
    tmp_jpg = INTER_DIR / f"_tmp_nat_{mp4_path.stem}_{ts_sec:.1f}.jpg"
    cmd = [
        FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{ts_sec:.2f}", "-i", str(mp4_path),
        "-vf", "crop=1080:810:0:420",
        "-frames:v", "1", "-q:v", "2",
        str(tmp_jpg),
    ]
    subprocess.run(cmd, check=True)
    im = Image.open(tmp_jpg).convert("RGB")
    tmp_jpg.unlink(missing_ok=True)

    src_w, src_h = im.size
    target_h = 608
    y0 = int((src_h - target_h) * focus_y)
    y0 = max(0, min(src_h - target_h, y0))
    cropped = im.crop((0, y0, src_w, y0 + target_h))
    return cropped.resize((1280, 720), Image.Resampling.LANCZOS)


def apply_vcr_osd_and_corner_hook(canvas, tc_str, hook_text, hook_rgb=(255, 228, 0), sub_mode="PLAY"):
    """
    Applies the authentic 90s Betacam SP / VCR On-Screen Display (OSD) graphics:
    - Top-left: 'PLAY ▶' + 'TC ...' in Lucida Console 44pt with hard black OSD shadow.
    - Bottom-left: 2-3 word max condensed block hook in broadcast yellow with hard black stroke & drop shadow.
    - Zero split-screen lines, zero highlight circles, unobstructed subject & bottom-right corner clear.
    """
    W, H = canvas.size
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)

    # Smooth 2D corner cushion
    for y in range(220):
        ty = 1.0 - (y / 220.0)
        for x in range(560):
            tx = 1.0 - (x / 560.0)
            a = int(115 * ((tx * ty) ** 1.4))
            if a > 0:
                odraw.point((x, y), fill=(0, 0, 0, a))

    # Full-width smooth bottom gradient (bottom 210px)
    for y in range(510, H):
        ty = (y - 510) / (H - 510)
        alpha = int(150 * (ty ** 1.5))
        odraw.line([(0, y), (W, y)], fill=(4, 6, 8, alpha))

    base = Image.alpha_composite(canvas.convert("RGBA"), overlay)
    draw = ImageDraw.Draw(base)

    # 1. Top-Left VCR / Betacam OSD ('PLAY ▶' + 'TC ...')
    f_osd = get_font("lucida", 44)
    osd_x, osd_y = 52, 42

    for dx, dy in [(4, 4), (3, 3), (-2, -2), (2, -2), (-2, 2)]:
        draw.text((osd_x + dx, osd_y + dy), sub_mode, fill=(0, 0, 0, 240), font=f_osd)
    draw.text((osd_x, osd_y), sub_mode, fill=(246, 246, 246, 255), font=f_osd)

    # Geometric VCR Play Triangle ▶
    bbox_play = draw.textbbox((osd_x, osd_y), sub_mode, font=f_osd)
    tri_x = bbox_play[2] + 22
    tri_y = osd_y + 6
    tri_pts_shadow = [(tri_x + 4, tri_y + 4), (tri_x + 4, tri_y + 36), (tri_x + 32, tri_y + 20)]
    tri_pts = [(tri_x, tri_y), (tri_x, tri_y + 32), (tri_x + 28, tri_y + 16)]
    draw.polygon(tri_pts_shadow, fill=(0, 0, 0, 240))
    draw.polygon(tri_pts, fill=(246, 246, 246, 255))

    # Line 2: SMPTE timecode
    tc_y = osd_y + 56
    for dx, dy in [(4, 4), (3, 3), (-2, -2), (2, -2), (-2, 2)]:
        draw.text((osd_x + dx, tc_y + dy), tc_str, fill=(0, 0, 0, 240), font=f_osd)
    draw.text((osd_x, tc_y), tc_str, fill=(246, 246, 246, 255), font=f_osd)

    # 2. Bottom-Left 2-3 Word Condensed Block Hook
    f_hook = get_font("impact", 118)
    hx, hy = 52, 558

    draw.text(
        (hx + 9, hy + 9),
        hook_text,
        fill=(0, 0, 0, 255),
        font=f_hook,
        stroke_width=8,
        stroke_fill=(0, 0, 0, 255),
    )
    draw.text(
        (hx, hy),
        hook_text,
        fill=hook_rgb + (255,),
        font=f_hook,
        stroke_width=6,
        stroke_fill=(0, 0, 0, 255),
    )

    return base.convert("RGB")


def generate_thumbnails(vid_spec, final_short_path, yt_thumb_path, vert_cover_path):
    ts = vid_spec.get("thumb_ts", 5.0)
    fy = vid_spec.get("thumb_focus_y", 0.38)
    tc = vid_spec.get("thumb_tc", "TC 00:00:00:00")
    hook = vid_spec.get("thumb_hook", "UNAIRED")
    hook_rgb = vid_spec.get("thumb_hook_rgb", (255, 228, 0))

    frame = extract_natural_full_frame_16x9(final_short_path, ts, focus_y=fy)
    thumb = apply_vcr_osd_and_corner_hook(frame, tc, hook, hook_rgb=hook_rgb)
    thumb.save(yt_thumb_path, quality=95)

    THUMB_DT_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(yt_thumb_path, THUMB_DT_DIR / yt_thumb_path.name)

    cmd2 = [
        FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-ss", "2.0", "-i", str(final_short_path),
        "-frames:v", "1", "-q:v", "2",
        str(vert_cover_path),
    ]
    run_cmd(cmd2, f"Extracting 1080x1920 Vertical Cover for {vid_spec['id']}")
    shutil.copy2(vert_cover_path, THUMB_DT_DIR / vert_cover_path.name)


def print_dry_run_plan(target_videos):
    print("\n=== WAVE 2 DRY-RUN INSPECTION ===", flush=True)
    for vid in target_videos:
        print(f"\n[{vid['id']}] {vid['title']} ({len(vid['title'])} chars)", flush=True)
        print(f"  Franchise: {vid['franchise']} | Source Tier: {vid.get('source_tier', 'N/A')}", flush=True)
        print(f"  Output MP4: {vid['out_name']}", flush=True)
        for s_i, seg in enumerate(vid["segments"]):
            vf = build_segment_vf(seg)
            mode = "pre_deinterlaced_crop (NO bwdif)" if seg.get("pre_deinterlaced_crop") else "bwdif=mode=1 (optical 59.94fps)"
            print(
                f"  seg[{s_i}]: {seg['raw_name']} (drive_id={seg['drive_id']}, ss={seg['ss']}s, t={seg['t']}s) -> {mode}",
                flush=True,
            )
            print(f"    -vf {vf}", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description="FOX40 Broadcast Archive - Wave 2 Deadstock Tapes Video & Thumbnail Pipeline")
    parser.add_argument("--dry-run", action="store_true", help="Validate lineup and inspect FFmpeg filtergraphs without downloading or rendering")
    parser.add_argument("--write-manifest", action="store_true", help="Write catalog/launch_wave2_manifest.json (useful with --dry-run)")
    parser.add_argument("--force", action="store_true", help="Force re-rendering even if output exists")
    parser.add_argument("--thumbs-only", action="store_true", help="Regenerate only thumbnails and vertical covers")
    parser.add_argument("--video", type=str, default=None, help="Process single video ID or comma-separated list (e.g. MTV_06 or MTV_06,MTV_09)")
    parser.add_argument("--franchise", type=str, default=None, help="Filter by Deadstock Tapes franchise (e.g. 'The Raw Feed')")
    args = parser.parse_args(argv)

    # Always validate the full Wave 2 lineup at startup before doing any work
    try:
        validate_wave2_lineup(VIDEOS, print_summary=True)
    except ValueError as exc:
        print(f"\n[ERROR] {exc}", file=sys.stderr, flush=True)
        return 1

    video_filter = None
    if args.video:
        video_filter = {x.strip().upper() for x in args.video.split(",") if x.strip()}

    def matches_target(v):
        if video_filter and v["id"].upper() not in video_filter:
            return False
        if args.franchise and v["franchise"].lower() != args.franchise.strip().lower():
            return False
        return True

    target_videos = [v for v in VIDEOS if matches_target(v)]

    if args.dry_run:
        print_dry_run_plan(target_videos)
        if args.write_manifest:
            entries = [format_manifest_entry(v) for v in VIDEOS]
            write_wave2_manifest(entries, write_out_root=False)
            print(f"\n[+] Wrote {len(entries)} entries to {MANIFEST_REPO_PATH}", flush=True)
        return 0

    for d in (RAW_CACHE, INTER_DIR, OUT_ROOT, DOCS_DIR, THUMB_DT_DIR):
        d.mkdir(parents=True, exist_ok=True)

    t_start = time.time()

    # Load existing manifest so partial runs preserve entries for all Wave 2 videos
    manifest_dict = {}
    for mp in (OUT_ROOT / "launch_wave2_manifest.json", MANIFEST_REPO_PATH):
        if mp.exists():
            try:
                for item in json.loads(mp.read_text(encoding="utf-8")):
                    if item["id"] not in manifest_dict:
                        manifest_dict[item["id"]] = item
            except Exception:
                pass

    for idx, vid in enumerate(target_videos, 1):
        vid_id = vid["id"]
        print(f"\n==================================================================", flush=True)
        print(f"[{idx}/{len(target_videos)}] PROCESSING {vid_id}: {vid['out_name']}", flush=True)
        print(f"==================================================================", flush=True)

        dest_dir = OUT_ROOT / BRAND_FOLDER
        dest_dir.mkdir(parents=True, exist_ok=True)

        out_mp4 = dest_dir / vid["out_name"]
        yt_thumb = dest_dir / f"{vid_id}_YT_Thumb_1280x720.jpg"
        vert_cover = dest_dir / f"{vid_id}_Vertical_Cover_1080x1920.jpg"

        if args.thumbs_only:
            if out_mp4.exists():
                generate_thumbnails(vid, out_mp4, yt_thumb, vert_cover)
                print(f"  [+] Regenerated VCR OSD thumbnails for {vid_id}", flush=True)
            manifest_dict[vid_id] = format_manifest_entry(vid)
            continue

        if not args.force and out_mp4.exists() and out_mp4.stat().st_size > 1_000_000 and yt_thumb.exists():
            print(f"  [+] {out_mp4.name} already built ({out_mp4.stat().st_size / 1e6:.1f} MB), skipping render.", flush=True)
            manifest_dict[vid_id] = format_manifest_entry(vid)
            continue

        if args.force:
            for p in (
                INTER_DIR / f"{vid_id}_vo.mp3",
                INTER_DIR / f"{vid_id}_vo.srt",
                INTER_DIR / f"{vid_id}_captions.ass",
                INTER_DIR / f"{vid_id}_concat_raw.mp4",
                INTER_DIR / f"{vid_id}_concat.txt",
            ):
                p.unlink(missing_ok=True)

        # 1. Extract normalized segments
        seg_files = []
        for s_i, seg in enumerate(vid["segments"]):
            seg_out = INTER_DIR / f"{vid_id}_seg_{s_i:02d}.mp4"
            if not (seg_out.exists() and seg_out.stat().st_size > 100_000):
                raw_path = download_raw(seg["drive_id"], seg["raw_name"])
                audio_bed = seg_files[0] if (seg.get("silent_source") and seg_files) else None
                extract_normalized_segment(raw_path, seg, seg_out, audio_bed_path=audio_bed)
                if not seg.get("keep_raw", False):
                    try:
                        raw_path.unlink(missing_ok=True)
                        print(f"  [-] Deleted raw cache {raw_path.name} to free disk space.", flush=True)
                    except Exception:
                        pass
            seg_files.append(seg_out)

        # 2. Concatenate normalized segments
        concat_list_txt = INTER_DIR / f"{vid_id}_concat.txt"
        concat_list_txt.write_text(
            "\n".join(f"file '{str(p).replace(chr(92), '/')}'" for p in seg_files),
            encoding="utf-8",
        )
        concat_mp4 = INTER_DIR / f"{vid_id}_concat_raw.mp4"
        cmd_concat = [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_list_txt),
            "-c", "copy", str(concat_mp4),
        ]
        run_cmd(cmd_concat, f"Concatenating {len(seg_files)} segments for {vid_id}")

        # 3. Generate neural documentary voiceover + dynamic ASS captions
        vo_mp3 = INTER_DIR / f"{vid_id}_vo.mp3"
        vo_srt = INTER_DIR / f"{vid_id}_vo.srt"
        vo_ass = INTER_DIR / f"{vid_id}_captions.ass"
        generate_vo_and_ass(vid, vo_mp3, vo_srt, vo_ass)

        # 4. Render final 1080x1920 @ 59.94 fps Short
        render_final_short(vid, concat_mp4, vo_mp3, vo_ass, out_mp4)

        # 5. Generate YouTube 1280x720 Thumbnail & 1080x1920 Vertical Cover
        generate_thumbnails(vid, out_mp4, yt_thumb, vert_cover)

        print(f"  [SUCCESS] {out_mp4.name} ({out_mp4.stat().st_size / 1e6:.2f} MB) + Thumbnails ready!", flush=True)
        manifest_dict[vid_id] = format_manifest_entry(vid)

    final_manifest = [manifest_dict.get(v["id"], format_manifest_entry(v)) for v in VIDEOS]
    write_wave2_manifest(final_manifest, write_out_root=True)
    print(
        f"\nAll {len(final_manifest)} Launch Wave 2 videos & thumbnails tracked in manifest "
        f"(built in {(time.time() - t_start)/60:.1f} minutes)!",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
