import asyncio
from fractions import Fraction
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

try:
    import edge_tts
except ImportError:
    edge_tts = None

GDRIVE_BIN = shutil.which("gdrive") or "gdrive"
FFMPEG_BIN = shutil.which("ffmpeg") or r"C:\ProgramData\chocolatey\bin\ffmpeg.exe"
FFPROBE_BIN = shutil.which("ffprobe") or r"C:\ProgramData\chocolatey\bin\ffprobe.exe"
X264_PRESET = os.environ.get("FOX40_X264_PRESET", "veryfast")
REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
MASTER_CATALOG_PATH = REPO_ROOT / "catalog" / "master_catalog.json"
DERIVATIVES_INDEX_PATH = REPO_ROOT / "catalog" / "derivatives_index.json"
REPO_MANIFEST_PATH = REPO_ROOT / "catalog" / "launch_wave1_manifest.json"
DEFAULT_WORK_ROOT = (
    pathlib.Path(r"C:\Users\adam\AppData\Local\Temp\fox40_launch_wave1_build")
    if os.name == "nt"
    else pathlib.Path(tempfile.gettempdir()) / "fox40_launch_wave1_build"
)
WORK_ROOT = pathlib.Path(os.environ.get("FOX40_WORK_ROOT", str(DEFAULT_WORK_ROOT)))
RAW_CACHE = WORK_ROOT / "raw_cache"
INTER_DIR = WORK_ROOT / "intermediate"
OUT_ROOT = WORK_ROOT / "ready_to_post"
BRANDING_SRC_DIR = REPO_ROOT / "assets" / "branding"
DOCS_DIR = REPO_ROOT / "docs"
THUMB_DT_DIR = REPO_ROOT / "assets" / "thumbnails" / "deadstock_tapes"
THUMB_UCF_DIR = REPO_ROOT / "assets" / "thumbnails" / "unaired_case_files"

MAX_TITLE_LENGTH = 52
APPROVED_FRANCHISES = (
    "B-Roll & Breds",
    "The Tunnel Tape",
    "The Raw Feed",
    "Case Files",
)

# Verified Launch Wave 1 Deliverable Drive IDs from AGENTS.md (08_Ready_For_YouTube_and_TikTok)
WAVE1_DELIVERABLE_DRIVE_IDS = {
    "MTV_01": {
        "short_9x16": "1y8IJNn8PJj7er0UUbA6RCUXAboGoG704",
        "longform_16x9": None,
        "yt_thumb": "1oZQJvyE_aFWUoUQKtt9ieHfBO3a6_xL1",
        "vert_cover": "1Jkw4RbtujajidS9pfDv2lcgVEI2X_6eh",
    },
    "MTV_02": {
        "short_9x16": "1tGDWgSp-4ZeZUpFoJ8IDmIEiKSsXF-Hk",
        "longform_16x9": None,
        "yt_thumb": "1ZS69YXZdDKwhR55qutoE9RtjZBh7FwoH",
        "vert_cover": "1tlqDr7qeyYH9KBmmyMphFxcdeC9yLxBr",
    },
    "MTV_03": {
        "short_9x16": "1yJQk_wz_f4sDHrzDaIrh7tAG6Ot590ak",
        "longform_16x9": None,
        "yt_thumb": "1AImCkDe1rx6y6hN6K4UNg5m71yMAUIj7",
        "vert_cover": "1_-0yVLbsjFe2qdZ43FMezins6lsEY_G-",
    },
    "MTV_04": {
        "short_9x16": "1DUzPUhkK88qAAUNAqR1NG9CpK9mrkGzz",
        "longform_16x9": None,
        "yt_thumb": "13uihhkz4WHG_rHm_jmQKoiYGBDGIZwwo",
        "vert_cover": "139KJ_mAX1XVxtwUiix5LVCHnFMvAANns",
    },
    "MTV_05": {
        "short_9x16": "1hfHvqgKbWHT2CaQoyIL_6rquFYmQylbg",
        "longform_16x9": None,
        "yt_thumb": "1a2-AeC1q9esD_05J0wHaME7FzyIEKcAU",
        "vert_cover": "1jrZClc5pHV0X_EMmYj5gCj-ypuS63Mao",
    },
    "UCF_01": {
        "short_9x16": "1TUxrZowf7kDhuucUjgYLqAInE-By0Rle",
        "longform_16x9": None,
        "yt_thumb": "1DA-3yML-fyIxE9otb8MHvJNxt7L7Ws-u",
        "vert_cover": "1g15FNzF95gulcbn0pObipl0pzT9FYTTB",
    },
    "UCF_02": {
        "short_9x16": "11KCIn8yTK9Yrf8kTqPyMnlRxzG8B_hnM",
        "longform_16x9": None,
        "yt_thumb": "1RNwIKkY5xMUmUhNERpzK_rtHsyEWOrcK",
        "vert_cover": "1aVYIwOl1QYJfwLiAID-bKD0jR_TRFPlI",
    },
    "UCF_03": {
        "short_9x16": "1Fm7tPOr2fS4m3yT_DPhCTEsUy9c1h7oz",
        "longform_16x9": None,
        "yt_thumb": "1qEKk0rrpxcz3it9Y-qm1viKLnlUCkIsp",
        "vert_cover": "1GUGAbVnO6GnWDh8qXzXG9q1pAzHouz_O",
    },
    "UCF_04": {
        "short_9x16": "1BTgYHaUc6-DTkvh8VAquQ8xN0SMVMcjA",
        "longform_16x9": None,
        "yt_thumb": "1hQeGhBf236uhAOH5OpfoVPOupSOo_uEx",
        "vert_cover": "1aRL8xDBlIZya5IYyfBQIATv78i7uOcfn",
    },
    "UCF_05": {
        "short_9x16": "11cHTLZrqLQESAFAvnS_ZW70MORq-99IY",
        "longform_16x9": None,
        "yt_thumb": "1dyHFnloYnIpPI91ePU3c_qpG0vS3MhJW",
        "vert_cover": "1cH_Yk3ock8lLzYTUID-Gb-7lqWoKFyZV",
    },
}


def configure_work_root(work_root=None):
    global WORK_ROOT, RAW_CACHE, INTER_DIR, OUT_ROOT
    if work_root is not None:
        WORK_ROOT = pathlib.Path(work_root)
    RAW_CACHE = WORK_ROOT / "raw_cache"
    INTER_DIR = WORK_ROOT / "intermediate"
    OUT_ROOT = WORK_ROOT / "ready_to_post"
    for d in (RAW_CACHE, INTER_DIR, OUT_ROOT, DOCS_DIR, THUMB_DT_DIR, THUMB_UCF_DIR):
        d.mkdir(parents=True, exist_ok=True)


VIDEOS = [
    # ==================== BRAND 1: DEADSTOCK TAPES (5 VIDEOS) ====================
    {
        "id": "MTV_01",
        "brand": "Deadstock Tapes",
        "channel": "Deadstock Tapes",
        "franchise": "B-Roll & Breds",
        "title": "Michael Jordan Uncut 1989 Practice | B-Roll & Breds",
        "voice": "en-US-GuyNeural",
        "accent_hex": "E2B455",       # Mustard Gold
        "accent_rgb": (226, 180, 85),
        "accent_ass": "&H0055B4E2",   # BGR for ASS (&H00BBGGRR)
        "sub_hex": "7AA89F",          # Vintage Mint-Teal
        "badge_text": "DEADSTOCK TAPES  |  B-ROLL & BREDS",
        "header_title": "1989 MICHAEL JORDAN UNCUT",
        "header_sub": "FEB 1989  •  ARCO ARENA  •  UNCOMPRESSED 2VUY MASTER",
        "telestration": {"x": 360, "y": 540, "w": 360, "h": 480, "label": "MICHAEL JORDAN #23 (AGE 26)"},
        "thumb_hook_top": "UNSEEN 1989 MASTER TAPE",
        "thumb_hook_main": "26-YR-OLD JORDAN",
        "thumb_circle": (640, 340, 175),
        "thumb_seg_idx": 0,
        "thumb_offset_sec": 6.0,
        "thumb_ts": 20.8,
        "thumb_focus_y": 0.35,
        "thumb_tc": "TC 02:14:89:23",
        "thumb_hook": "UNAIRED 1989",
        "thumb_hook_rgb": (255, 228, 0),
        "out_name": "MTV_01_1989_Michael_Jordan_Uncut_Practice_5994fps.mp4",
        "longform_out_name": "MTV_01_1989_Michael_Jordan_Uncut_Practice_16x9_5994fps.mp4",
        "narration": (
            "Unseen 1989 master tape. Before Michael Jordan won a single NBA championship, "
            "our broadcast cameras rolled courtside at Sacramento's original ARCO Arena. "
            "Watch a twenty-six-year-old Jordan effortlessly draining jumpers during shootaround "
            "and joking with teammate Craig Hodges, while Kings head coach Dick Motta tries to "
            "game-plan for a man about to drop fifty. Preserved directly from an uncompressed "
            "studio master at sixty frames per second. Follow Deadstock Tapes for uncut sports history."
        ),
        "segments": [
            {
                "drive_id": "1r_CHsukl4CL50hEl19wlgOzMh31Ko6-_",
                "raw_name": "01B_1989_Michael_Jordan_Full_Reel_Motta_and_MJ_16x9_Master_60fps.mp4",
                "ss": 53.0,
                "t": 28.0,
                "pre_deinterlaced_crop": "crop=1440:1080:240:0",
                "keep_raw": True,
            },
            {
                "drive_id": "1r_CHsukl4CL50hEl19wlgOzMh31Ko6-_",
                "raw_name": "01B_1989_Michael_Jordan_Full_Reel_Motta_and_MJ_16x9_Master_60fps.mp4",
                "ss": 24.0,
                "t": 15.0,
                "pre_deinterlaced_crop": "crop=1440:1080:240:0",
                "keep_raw": False,
            },
        ],
        "longform_segments": [
            {
                "drive_id": "1r_CHsukl4CL50hEl19wlgOzMh31Ko6-_",
                "raw_name": "01B_1989_Michael_Jordan_Full_Reel_Motta_and_MJ_16x9_Master_60fps.mp4",
                "ss": 0.0,
                "t": 89.0,
                "pre_deinterlaced_crop": "crop=1440:1080:240:0",
                "keep_raw": True,
            },
            {
                "drive_id": "1r_CHsukl4CL50hEl19wlgOzMh31Ko6-_",
                "raw_name": "01B_1989_Michael_Jordan_Full_Reel_Motta_and_MJ_16x9_Master_60fps.mp4",
                "ss": 52.5,
                "t": 36.5,
                "pre_deinterlaced_crop": "crop=1440:1080:240:0",
                "keep_raw": True,
            },
            {
                "drive_id": "1r_CHsukl4CL50hEl19wlgOzMh31Ko6-_",
                "raw_name": "01B_1989_Michael_Jordan_Full_Reel_Motta_and_MJ_16x9_Master_60fps.mp4",
                "ss": 0.0,
                "t": 54.5,
                "pre_deinterlaced_crop": "crop=1440:1080:240:0",
                "keep_raw": False,
            },
        ],
    },
    {
        "id": "MTV_02",
        "brand": "Deadstock Tapes",
        "channel": "Deadstock Tapes",
        "franchise": "The Tunnel Tape",
        "title": "Kobe & Shaq Raw 2002 WCF Lockers | The Tunnel Tape",
        "voice": "en-US-GuyNeural",
        "accent_hex": "E2B455",
        "accent_rgb": (226, 180, 85),
        "accent_ass": "&H0055B4E2",
        "sub_hex": "7AA89F",
        "badge_text": "DEADSTOCK TAPES  |  THE TUNNEL TAPE",
        "header_title": "2002 KOBE & SHAQ vs. KINGS",
        "header_sub": "MAY 2002  •  WESTERN CONF. FINALS  •  BETACAM MASTER",
        "telestration": {"x": 380, "y": 490, "w": 420, "h": 520, "label": "KOBE BRYANT #8 (2002 WCF)"},
        "thumb_hook_top": "2002 WCF LOCKER ROOM",
        "thumb_hook_main": "23-YR-OLD KOBE & SHAQ",
        "thumb_circle": (700, 320, 175),
        "thumb_seg_idx": 0,
        "thumb_offset_sec": 7.5,
        "thumb_ts": 5.0,
        "thumb_focus_y": 0.25,
        "thumb_tc": "TC 05:28:02:08",
        "thumb_hook": "2002 LOCKERS",
        "thumb_hook_rgb": (255, 228, 0),
        "out_name": "MTV_02_2002_Kobe_Bryant_Shaq_vs_Kings_WCF_5994fps.mp4",
        "longform_out_name": "MTV_02_2002_Kobe_Bryant_Shaq_vs_Kings_WCF_16x9_5994fps.mp4",
        "narration": (
            "May 2002. Inside the locker room during the most controversial playoff series in NBA history. "
            "This raw FOX40 Betacam tape captures a twenty-three-year-old Kobe Bryant moments after "
            "battling the Sacramento Kings in the Western Conference Finals. On the floor, our courtside "
            "camera caught Shaquille O'Neal trading blows in the paint with Vlade Divac, followed by "
            "raw locker room reactions from Mike Bibby and Chris Webber. Uncut and unseen for over twenty years. "
            "Follow Deadstock Tapes for uncut sports history."
        ),
        "segments": [
            {
                "drive_id": "1q5sBG3EPAq7LPCitDoSoDPdsNkYaxNYh",
                "raw_name": "FOR_KATIE__KINGS_2002_7400145.mov",
                "ss": 114.5,
                "t": 14.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1q5sBG3EPAq7LPCitDoSoDPdsNkYaxNYh",
                "raw_name": "FOR_KATIE__KINGS_2002_7400145.mov",
                "ss": 63.0,
                "t": 16.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1q5sBG3EPAq7LPCitDoSoDPdsNkYaxNYh",
                "raw_name": "FOR_KATIE__KINGS_2002_7400145.mov",
                "ss": 34.0,
                "t": 14.5,
                "keep_raw": False,
            },
        ],
        "longform_segments": [
            {
                "drive_id": "1q5sBG3EPAq7LPCitDoSoDPdsNkYaxNYh",
                "raw_name": "FOR_KATIE__KINGS_2002_7400145.mov",
                "ss": 0.0,
                "t": 128.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1q5sBG3EPAq7LPCitDoSoDPdsNkYaxNYh",
                "raw_name": "FOR_KATIE__KINGS_2002_7400145.mov",
                "ss": 34.0,
                "t": 52.0,
                "keep_raw": False,
            },
        ],
    },
    {
        "id": "MTV_03",
        "brand": "Deadstock Tapes",
        "channel": "Deadstock Tapes",
        "franchise": "The Raw Feed",
        "title": "Howie Long & Bradshaw Off-Air | The Raw Feed",
        "voice": "en-US-GuyNeural",
        "accent_hex": "E2B455",
        "accent_rgb": (226, 180, 85),
        "accent_ass": "&H0055B4E2",
        "sub_hex": "7AA89F",
        "badge_text": "DEADSTOCK TAPES  |  THE RAW FEED",
        "header_title": "90s FOX NFL SUNDAY UNCUT",
        "header_sub": "TERRY BRADSHAW  •  HOWIE LONG  •  RONNIE LOTT",
        "telestration": {"x": 300, "y": 500, "w": 460, "h": 520, "label": "TERRY BRADSHAW OFF-AIR"},
        "thumb_hook_top": "LOST 1990s STUDIO TAPE",
        "thumb_hook_main": "FOX NFL SUNDAY UNCUT",
        "thumb_circle": (640, 340, 180),
        "thumb_seg_idx": 0,
        "thumb_offset_sec": 12.0,
        "thumb_ts": 34.0,
        "thumb_focus_y": 0.28,
        "thumb_tc": "TC 11:12:95:04",
        "thumb_hook": "OFF THE AIR",
        "thumb_hook_rgb": (255, 228, 0),
        "out_name": "MTV_03_1990s_FOX_NFL_Sunday_Bradshaw_Howie_Long_5994fps.mp4",
        "longform_out_name": "MTV_03_1990s_FOX_NFL_Sunday_Bradshaw_Howie_Long_16x9_5994fps.mp4",
        "narration": (
            "Hidden inside an unlabeled 1990s news tape, we discovered an exclusive behind-the-scenes "
            "tour of the original FOX NFL Sunday studio in Hollywood. Watch Hall of Famer Terry Bradshaw "
            "cutting up between takes when the network cameras were turned off, alongside Howie Long, "
            "James Brown, and forty-niners legend Ronnie Lott at the iconic broadcast desk. "
            "This raw local station tape hasn't been seen since the nineties. "
            "Follow Deadstock Tapes for uncut sports history."
        ),
        "segments": [
            {
                "drive_id": "1XkgAN8rxcF1fwPU14oPctQ85oRb7ke0b",
                "raw_name": "FOR_AMY_2__DONNA_7037749.mov",
                "ss": 198.0,
                "t": 18.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1XkgAN8rxcF1fwPU14oPctQ85oRb7ke0b",
                "raw_name": "FOR_AMY_2__DONNA_7037749.mov",
                "ss": 260.0,
                "t": 15.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1XkgAN8rxcF1fwPU14oPctQ85oRb7ke0b",
                "raw_name": "FOR_AMY_2__DONNA_7037749.mov",
                "ss": 315.0,
                "t": 12.0,
                "keep_raw": False,
            },
        ],
        "longform_segments": [
            {
                "drive_id": "1XkgAN8rxcF1fwPU14oPctQ85oRb7ke0b",
                "raw_name": "FOR_AMY_2__DONNA_7037749.mov",
                "ss": 120.0,
                "t": 210.0,
                "keep_raw": False,
            },
        ],
    },
    {
        "id": "MTV_04",
        "brand": "Deadstock Tapes",
        "channel": "Deadstock Tapes",
        "franchise": "B-Roll & Breds",
        "title": "Air Jordan 11 Mall Riot (2000) | B-Roll & Breds",
        "voice": "en-US-GuyNeural",
        "accent_hex": "E2B455",
        "accent_rgb": (226, 180, 85),
        "accent_ass": "&H0055B4E2",
        "sub_hex": "7AA89F",
        "badge_text": "DEADSTOCK TAPES  |  B-ROLL & BREDS",
        "header_title": "AIR JORDAN MALL RIOT (2000)",
        "header_sub": "FOOT LOCKER STAMPEDE  •  JORDAN XI & XVI RELEASE",
        "telestration": {"x": 220, "y": 520, "w": 640, "h": 500, "label": "FOOT LOCKER CROWD SURGE"},
        "thumb_hook_top": "BEFORE SNKRS APP EXISTED",
        "thumb_hook_main": "2000 JORDAN MALL RIOT",
        "thumb_circle": (600, 380, 180),
        "thumb_seg_idx": 0,
        "thumb_offset_sec": 5.0,
        "thumb_ts": 23.0,
        "thumb_focus_y": 0.45,
        "thumb_tc": "TC 12:23:00:11",
        "thumb_hook": "$160 RIOT",
        "thumb_hook_rgb": (255, 228, 0),
        "out_name": "MTV_04_2000_Air_Jordan_XI_XVI_Foot_Locker_Mall_Riot_5994fps.mp4",
        "longform_out_name": "MTV_04_2000_Air_Jordan_XI_XVI_Foot_Locker_Mall_Riot_16x9_5994fps.mp4",
        "narration": (
            "Before sneaker apps and online raffles, buying a pair of Air Jordans meant surviving "
            "a literal mall riot. This raw year-2000 and 2001 broadcast tape shows hundreds of shoppers "
            "surging against the security gates at Foot Locker while Sacramento Sheriff's deputies "
            "scramble to hold the line. All to get their hands on the retro patent-leather Air Jordan "
            "Eleven and the brand-new Jordan Sixteen for a hundred and sixty bucks. "
            "Follow Deadstock Tapes for uncut sports history."
        ),
        "segments": [
            {
                "drive_id": "1lob1KkNCXPYUimcM2MKU30_gYMZI-sAY",
                "raw_name": "FOR_AMY_2__NIKE_MALL_RIOT_7984457.mov",
                "ss": 38.0,
                "t": 18.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1lob1KkNCXPYUimcM2MKU30_gYMZI-sAY",
                "raw_name": "FOR_AMY_2__NIKE_MALL_RIOT_7984457.mov",
                "ss": 18.0,
                "t": 12.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1lob1KkNCXPYUimcM2MKU30_gYMZI-sAY",
                "raw_name": "FOR_AMY_2__NIKE_MALL_RIOT_7984457.mov",
                "ss": 96.0,
                "t": 14.0,
                "keep_raw": False,
            },
        ],
        "longform_segments": [
            {
                "drive_id": "1lob1KkNCXPYUimcM2MKU30_gYMZI-sAY",
                "raw_name": "FOR_AMY_2__NIKE_MALL_RIOT_7984457.mov",
                "ss": 0.0,
                "t": 115.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1lob1KkNCXPYUimcM2MKU30_gYMZI-sAY",
                "raw_name": "FOR_AMY_2__NIKE_MALL_RIOT_7984457.mov",
                "ss": 18.0,
                "t": 65.0,
                "keep_raw": False,
            },
        ],
    },
    {
        "id": "MTV_05",
        "brand": "Deadstock Tapes",
        "channel": "Deadstock Tapes",
        "franchise": "The Tunnel Tape",
        "title": "1988 World Series Uncut Dugout | The Tunnel Tape",
        "voice": "en-US-GuyNeural",
        "accent_hex": "E2B455",
        "accent_rgb": (226, 180, 85),
        "accent_ass": "&H0055B4E2",
        "sub_hex": "7AA89F",
        "badge_text": "DEADSTOCK TAPES  |  THE TUNNEL TAPE",
        "header_title": "1988 WORLD SERIES & 80s NFL",
        "header_sub": "DODGER STADIUM FIELD TAPE  •  MARK GASTINEAU #99",
        "telestration": {"x": 300, "y": 520, "w": 480, "h": 520, "label": "1988 OAKLAND A's AT DODGER STADIUM"},
        "thumb_hook_top": "1988 WORLD SERIES VAULT",
        "thumb_hook_main": "A's vs DODGERS + 80s NFL",
        "thumb_circle": (620, 360, 175),
        "thumb_seg_idx": 0,
        "thumb_offset_sec": 14.0,
        "thumb_ts": 11.0,
        "thumb_focus_y": 0.38,
        "thumb_tc": "TC 10:15:88:01",
        "thumb_hook": "1988 TUNNEL",
        "thumb_hook_rgb": (255, 228, 0),
        "out_name": "MTV_05_1988_World_Series_As_Dodgers_and_80s_NFL_Gastineau_5994fps.mp4",
        "longform_out_name": "MTV_05_1988_World_Series_As_Dodgers_and_80s_NFL_Gastineau_16x9_5994fps.mp4",
        "narration": (
            "Two legendary 1980s sports moments preserved on a single broadcast master reel. "
            "First, step onto the grass at Dodger Stadium during the 1988 World Series between "
            "the Oakland A's and Los Angeles Dodgers, with field-level cameras right outside the "
            "dugout tunnel. And on the exact same tape, raw eighties NFL action featuring New York Jets "
            "pass rusher Mark Gastineau celebrating a sack against Kansas City with his famous sack dance. "
            "Follow Deadstock Tapes for uncut sports history."
        ),
        "segments": [
            {
                "drive_id": "1qqMRQaaT-Wu-rB0JDS_6-FBYHK8AxNIy",
                "raw_name": "FOR_KATIE__DODGERS_7400152.mov",
                "ss": 52.0,
                "t": 28.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1qqMRQaaT-Wu-rB0JDS_6-FBYHK8AxNIy",
                "raw_name": "FOR_KATIE__DODGERS_7400152.mov",
                "ss": 35.0,
                "t": 15.0,
                "keep_raw": False,
            },
        ],
        "longform_segments": [
            {
                "drive_id": "1qqMRQaaT-Wu-rB0JDS_6-FBYHK8AxNIy",
                "raw_name": "FOR_KATIE__DODGERS_7400152.mov",
                "ss": 0.0,
                "t": 84.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1qqMRQaaT-Wu-rB0JDS_6-FBYHK8AxNIy",
                "raw_name": "FOR_KATIE__DODGERS_7400152.mov",
                "ss": 0.0,
                "t": 84.0,
                "keep_raw": False,
            },
        ],
    },


    # ==================== BRAND 2: UNAIRED CASE FILES (5 VIDEOS) ====================
    {
        "id": "UCF_01",
        "brand": "Unaired Case Files",
        "channel": "Unaired Case Files",
        "franchise": "Case Files",
        "title": "Dorothea Puente 1988 Crime Scene | Case Files",
        "voice": "en-US-ChristopherNeural",
        "accent_hex": "EF4444",       # Forensic Crimson
        "accent_rgb": (239, 68, 68),
        "accent_ass": "&H004444EF",   # BGR for ASS
        "sub_hex": "EAB308",          # Crime-Scene Amber
        "badge_text": "UNAIRED CASE FILES  |  CASE FILES",
        "header_title": "DOROTHEA PUENTE MURDER TRIAL",
        "header_sub": "NOV 1988  •  1426 F STREET EXCAVATION & 3D MODEL",
        "telestration": {"x": 240, "y": 560, "w": 620, "h": 440, "label": "EVIDENCE: 1426 F ST BODY BAG RECOVERY"},
        "thumb_hook_top": "7 BODIES IN HER GARDEN",
        "thumb_hook_main": "THE PUENTE TRIAL TAPES",
        "thumb_circle": (640, 380, 190),
        "thumb_seg_idx": 0,
        "thumb_offset_sec": 6.5,
        "thumb_ts": 8.0,
        "thumb_focus_y": 0.45,
        "thumb_tc": "TC 11:11:88:07",
        "thumb_hook": "7 BODIES FOUND",
        "thumb_hook_rgb": (255, 220, 0),
        "out_name": "UCF_01_1988_Dorothea_Puente_Trial_3D_Model_Body_Bags_5994fps.mp4",
        "longform_out_name": "UCF_01_1988_Dorothea_Puente_Trial_3D_Model_Body_Bags_16x9_5994fps.mp4",
        "narration": (
            "November 1988, Sacramento, California. Behind the white picket fence of 1426 F Street, "
            "police uncovered seven bodies buried in the garden of boarding-house landlady Dorothea Puente. "
            "This raw archival tape captures coroners carrying body bags from her yard while detectives "
            "dig through the soil. Inside the courtroom, prosecutors wheeled in a three-dimensional scale "
            "model of the house as Puente sat in silence, dressed like a harmless grandmother on trial for murder. "
            "Follow Unaired Case Files for declassified crime archives."
        ),
        "segments": [
            {
                "drive_id": "10T08RUfxWMBfV18ydgcpwZTjpd4V4F9O",
                "raw_name": "FOR_AMY_2__PUENTE5_7228689.mov",
                "ss": 44.0,
                "t": 14.0,
                "keep_raw": True,
            },
            {
                "drive_id": "10T08RUfxWMBfV18ydgcpwZTjpd4V4F9O",
                "raw_name": "FOR_AMY_2__PUENTE5_7228689.mov",
                "ss": 89.0,
                "t": 11.0,
                "keep_raw": False,
            },
            {
                "drive_id": "1Gjtc4Vy0sb5tKWnSSaNzvelmAS_PEBLv",
                "raw_name": "FOR_AMY_2__PUENTE3_7228685.mov",
                "ss": 15.0,
                "t": 11.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1Gjtc4Vy0sb5tKWnSSaNzvelmAS_PEBLv",
                "raw_name": "FOR_AMY_2__PUENTE3_7228685.mov",
                "ss": 136.0,
                "t": 10.0,
                "keep_raw": False,
            },
        ],
        "longform_segments": [
            {
                "drive_id": "10T08RUfxWMBfV18ydgcpwZTjpd4V4F9O",
                "raw_name": "FOR_AMY_2__PUENTE5_7228689.mov",
                "ss": 0.0,
                "t": 120.0,
                "keep_raw": False,
            },
            {
                "drive_id": "1Gjtc4Vy0sb5tKWnSSaNzvelmAS_PEBLv",
                "raw_name": "FOR_AMY_2__PUENTE3_7228685.mov",
                "ss": 0.0,
                "t": 120.0,
                "keep_raw": False,
            },
        ],
    },
    {
        "id": "UCF_02",
        "brand": "Unaired Case Files",
        "channel": "Unaired Case Files",
        "franchise": "Case Files",
        "title": "1991 Good Guys Hostage SWAT Raid | Case Files",
        "voice": "en-US-ChristopherNeural",
        "accent_hex": "EF4444",
        "accent_rgb": (239, 68, 68),
        "accent_ass": "&H004444EF",
        "sub_hex": "EAB308",
        "badge_text": "UNAIRED CASE FILES  |  CASE FILES",
        "header_title": "1991 'GOOD GUYS!' SWAT RAID",
        "header_sub": "APRIL 4, 1991  •  41 HOSTAGES  •  SACRAMENTO, CA",
        "telestration": {"x": 260, "y": 520, "w": 560, "h": 480, "label": "HOSTAGES INSIDE GLASS DOORS"},
        "thumb_hook_top": "41 HOSTAGES HELD INSIDE",
        "thumb_hook_main": "LIVE 1991 SWAT BREACH",
        "thumb_circle": (640, 360, 185),
        "thumb_seg_idx": 1,
        "thumb_offset_sec": 8.0,
        "thumb_ts": 38.0,
        "thumb_focus_y": 0.45,
        "thumb_tc": "TC 04:04:91:21",
        "thumb_hook": "41 HOSTAGES",
        "thumb_hook_rgb": (255, 220, 0),
        "out_name": "UCF_02_1991_Sacramento_Good_Guys_Hostage_SWAT_Raid_5994fps.mp4",
        "longform_out_name": "UCF_02_1991_Sacramento_Good_Guys_Hostage_SWAT_Raid_16x9_5994fps.mp4",
        "narration": (
            "April fourth, 1991. Four heavily armed gunmen walk into a Good Guys electronics store in "
            "Sacramento and take forty-one people hostage—one of the largest hostage standoffs in American "
            "history. Found hidden inside an unlabeled reporter tape, our night cameras zoomed in on "
            "hostages tied together right behind the glass front doors, moments before Sacramento Sheriff "
            "SWAT teams detonated flashbangs and stormed the entrance in a cloud of smoke. "
            "Follow Unaired Case Files for declassified crime archives."
        ),
        "segments": [
            {
                "drive_id": "1BFP3N8xKoHMYjOP9ihmerE7nafQQQSiU",
                "raw_name": "FOR_AMY_2__TERI_7037733.mov",
                "ss": 156.0,
                "t": 15.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1BFP3N8xKoHMYjOP9ihmerE7nafQQQSiU",
                "raw_name": "FOR_AMY_2__TERI_7037733.mov",
                "ss": 220.0,
                "t": 18.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1BFP3N8xKoHMYjOP9ihmerE7nafQQQSiU",
                "raw_name": "FOR_AMY_2__TERI_7037733.mov",
                "ss": 26.0,
                "t": 12.0,
                "keep_raw": False,
            },
        ],
        "longform_segments": [
            {
                "drive_id": "1BFP3N8xKoHMYjOP9ihmerE7nafQQQSiU",
                "raw_name": "FOR_AMY_2__TERI_7037733.mov",
                "ss": 20.0,
                "t": 240.0,
                "keep_raw": False,
            },
        ],
    },
    {
        "id": "UCF_03",
        "brand": "Unaired Case Files",
        "channel": "Unaired Case Files",
        "franchise": "Case Files",
        "title": "Unsolved 2002 Jane Doe Cold Case | Case Files",
        "voice": "en-US-ChristopherNeural",
        "accent_hex": "EF4444",
        "accent_rgb": (239, 68, 68),
        "accent_ass": "&H004444EF",
        "sub_hex": "EAB308",
        "badge_text": "UNAIRED CASE FILES  |  CASE FILES",
        "header_title": "2002 JANE DOE CLAY RECONSTRUCTION",
        "header_sub": "JAN 2002  •  UNSOLVED HOMICIDE  •  2VUY MASTER",
        "telestration": {"x": 280, "y": 510, "w": 500, "h": 480, "label": "CRIME SCENE DUMPSTER RECOVERY"},
        "thumb_hook_top": "UNSOLVED 2002 COLD CASE",
        "thumb_hook_main": "FORENSIC CLAY FACE",
        "thumb_circle": (740, 360, 175),
        "thumb_seg_idx": 2,
        "thumb_offset_sec": 6.0,
        "thumb_ts": 12.0,
        "thumb_focus_y": 0.42,
        "thumb_tc": "TC 01:19:02:14",
        "thumb_hook": "JANE DOE TAPE",
        "thumb_hook_rgb": (255, 220, 0),
        "out_name": "UCF_03_2002_Jane_Doe_Dumpster_Forensic_Clay_Bust_5994fps.mp4",
        "longform_out_name": "UCF_03_2002_Jane_Doe_Dumpster_Forensic_Clay_Bust_16x9_5994fps.mp4",
        "narration": (
            "January 2002. When a woman's body was discovered inside a commercial dumpster with no "
            "identification and no matching fingerprints, homicide detectives turned to a last-resort "
            "forensic technique. Preserved on an uncompressed studio master tape, watch a forensic sculptor "
            "build a lifelike clay reconstruction directly over the victim's skull structure, before "
            "investigators morphed the sculpture into a composite photograph hoping someone watching "
            "at home would recognize her face. "
            "Follow Unaired Case Files for declassified cold case tapes."
        ),
        "segments": [
            {
                "drive_id": "15wtFghVlNPq75Gv3i-wmY9aRCELxufPT",
                "raw_name": "FOR_AMY_2__Facial_reconstruction_6448778.mov",
                "ss": 13.0,
                "t": 15.0,
                "keep_raw": True,
            },
            {
                "drive_id": "15wtFghVlNPq75Gv3i-wmY9aRCELxufPT",
                "raw_name": "FOR_AMY_2__Facial_reconstruction_6448778.mov",
                "ss": 44.0,
                "t": 18.0,
                "keep_raw": True,
            },
            {
                "drive_id": "15wtFghVlNPq75Gv3i-wmY9aRCELxufPT",
                "raw_name": "FOR_AMY_2__Facial_reconstruction_6448778.mov",
                "ss": 84.0,
                "t": 14.0,
                "keep_raw": False,
            },
        ],
        "longform_segments": [
            {
                "drive_id": "15wtFghVlNPq75Gv3i-wmY9aRCELxufPT",
                "raw_name": "FOR_AMY_2__Facial_reconstruction_6448778.mov",
                "ss": 0.0,
                "t": 128.0,
                "keep_raw": True,
            },
            {
                "drive_id": "15wtFghVlNPq75Gv3i-wmY9aRCELxufPT",
                "raw_name": "FOR_AMY_2__Facial_reconstruction_6448778.mov",
                "ss": 13.0,
                "t": 52.0,
                "keep_raw": False,
            },
        ],
    },
    {
        "id": "UCF_04",
        "brand": "Unaired Case Files",
        "channel": "Unaired Case Files",
        "franchise": "Case Files",
        "title": "1999 Sacramento Arson ATF Manhunt | Case Files",
        "voice": "en-US-ChristopherNeural",
        "accent_hex": "EF4444",
        "accent_rgb": (239, 68, 68),
        "accent_ass": "&H004444EF",
        "sub_hex": "EAB308",
        "badge_text": "UNAIRED CASE FILES  |  CASE FILES",
        "header_title": "1999 SYNAGOGUE ARSON TERROR CASE",
        "header_sub": "JUNE 18, 1999  •  DOMESTIC TERROR INVESTIGATION",
        "telestration": {"x": 240, "y": 500, "w": 600, "h": 500, "label": "ACTIVE ARSON SCENE (JUNE 18, 1999)"},
        "thumb_hook_top": "3 SYNAGOGUES FIREBOMBED",
        "thumb_hook_main": "1999 ATF TERROR MANHUNT",
        "thumb_circle": (640, 350, 185),
        "thumb_seg_idx": 1,
        "thumb_offset_sec": 5.0,
        "thumb_ts": 24.0,
        "thumb_focus_y": 0.42,
        "thumb_tc": "TC 06:18:99:03",
        "thumb_hook": "3 ARSON FIRES",
        "thumb_hook_rgb": (255, 220, 0),
        "out_name": "UCF_04_1999_Sacramento_Synagogue_Arson_Terror_Case_5994fps.mp4",
        "longform_out_name": "UCF_04_1999_Sacramento_Synagogue_Arson_Terror_Case_16x9_5994fps.mp4",
        "narration": (
            "Before dawn on June eighteenth, 1999, three Jewish synagogues across Sacramento were "
            "firebombed in a coordinated domestic terror attack. Our archival cameras captured "
            "firefighters battling the nighttime blaze and the smoke-scarred inscription on the "
            "sanctuary wall reading Love Thy Neighbor As Thyself. Weeks later, federal ATF agents "
            "raided a Northern California property and brought the extremist brothers responsible "
            "into court in handcuffs. "
            "Follow Unaired Case Files for declassified terror investigations."
        ),
        "segments": [
            {
                "drive_id": "13OxqgxMhAaZOY6bJA4HEr0x-kU8x2eMq",
                "raw_name": "FOR_KATIE__Synagogue_fire_for_Doug_7856407.mov",
                "ss": 56.0,
                "t": 13.0,
                "keep_raw": True,
            },
            {
                "drive_id": "13OxqgxMhAaZOY6bJA4HEr0x-kU8x2eMq",
                "raw_name": "FOR_KATIE__Synagogue_fire_for_Doug_7856407.mov",
                "ss": 35.0,
                "t": 12.0,
                "keep_raw": False,
            },
            {
                "drive_id": "1Iru6hozKK7epNRTVMs1Ecattn15jCrk_",
                "raw_name": "FOR_KATIE__Synagoge_fire_suspect_for_Doug_7856473.mov",
                "ss": 94.0,
                "t": 10.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1Iru6hozKK7epNRTVMs1Ecattn15jCrk_",
                "raw_name": "FOR_KATIE__Synagoge_fire_suspect_for_Doug_7856473.mov",
                "ss": 38.0,
                "t": 10.0,
                "keep_raw": False,
            },
        ],
        "longform_segments": [
            {
                "drive_id": "13OxqgxMhAaZOY6bJA4HEr0x-kU8x2eMq",
                "raw_name": "FOR_KATIE__Synagogue_fire_for_Doug_7856407.mov",
                "ss": 0.0,
                "t": 135.0,
                "keep_raw": False,
            },
            {
                "drive_id": "1Iru6hozKK7epNRTVMs1Ecattn15jCrk_",
                "raw_name": "FOR_KATIE__Synagoge_fire_suspect_for_Doug_7856473.mov",
                "ss": 0.0,
                "t": 110.0,
                "keep_raw": False,
            },
        ],
    },
    {
        "id": "UCF_05",
        "brand": "Unaired Case Files",
        "channel": "Unaired Case Files",
        "franchise": "Case Files",
        "title": "California Megafire DC-10 & Drone | Case Files",
        "voice": "en-US-ChristopherNeural",
        "accent_hex": "EF4444",
        "accent_rgb": (239, 68, 68),
        "accent_ass": "&H004444EF",
        "sub_hex": "EAB308",
        "badge_text": "UNAIRED CASE FILES  |  CASE FILES",
        "header_title": "CALIFORNIA MEGAFIRE VAULT",
        "header_sub": "CARR FIRESTORM  •  DC-10 DROP  •  2.7K PARADISE DRONE",
        "telestration": {"x": 200, "y": 480, "w": 680, "h": 540, "label": "100-FOOT CROWN FIRESTORM WALL"},
        "thumb_hook_top": "100-FT CROWN FIRESTORM",
        "thumb_hook_main": "CA MEGAFIRE VAULT",
        "thumb_circle": (640, 350, 185),
        "thumb_seg_idx": 2,
        "thumb_offset_sec": 5.5,
        "thumb_ts": 28.5,
        "thumb_focus_y": 0.48,
        "thumb_tc": "TC 07:28:18:10",
        "thumb_hook": "DC-10 DROP",
        "thumb_hook_rgb": (255, 220, 0),
        "out_name": "UCF_05_California_Megafire_Carr_Inferno_DC10_Drop_Paradise_Drone_5994fps.mp4",
        "longform_out_name": "UCF_05_California_Megafire_Carr_Inferno_DC10_Drop_Paradise_Drone_16x9_5994fps.mp4",
        "narration": (
            "Raw broadcast and aerial master reels from Northern California's deadliest megafires. "
            "Watch a hundred-foot crown firestorm devouring an entire pine forest on the Carr Fire, "
            "flames engulfing a Napa Valley estate at night, and a top-down helicopter view of a "
            "DC-10 supertanker dropping a river of red retardant across a ridge. Then, see what "
            "remained five days after the 2018 Camp Fire—captured in raw two-point-seven-K drone "
            "footage over the leveled town of Paradise. "
            "Follow Unaired Case Files for historical California disaster reels."
        ),
        "segments": [
            {
                "drive_id": "1R-sH0emn3N-iqhtQxpKNKlDbnyLofc-y",
                "raw_name": "NEWS_MEDIA__10PM_CARR_FIRE_UPDATE_VOSIDEBAR_7175744.mov",
                "ss": 12.0,
                "t": 15.0,
                "keep_raw": False,
            },
            {
                "drive_id": "1JbCHTThau814vAAto_WR-cQCCXJHUDZd",
                "raw_name": "NEWS_MEDIA__WILDFIRES_IN_NAPA_COUNTY_VO_2_.mxf_11195761.mov",
                "ss": 4.0,
                "t": 9.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1JbCHTThau814vAAto_WR-cQCCXJHUDZd",
                "raw_name": "NEWS_MEDIA__WILDFIRES_IN_NAPA_COUNTY_VO_2_.mxf_11195761.mov",
                "ss": 42.0,
                "t": 11.0,
                "keep_raw": False,
            },
            {
                "drive_id": "1M1RGpWo7wMpLCg1bFvmZPpo-otnT7vZ8",
                "raw_name": "Old_desktop_stuff__DJI_0013_9223096.MOV",
                "ss": 12.0,
                "t": 13.0,
                "silent_source": True,
                "keep_raw": False,
            },
        ],
        "longform_segments": [
            {
                "drive_id": "1R-sH0emn3N-iqhtQxpKNKlDbnyLofc-y",
                "raw_name": "NEWS_MEDIA__10PM_CARR_FIRE_UPDATE_VOSIDEBAR_7175744.mov",
                "ss": 0.0,
                "t": 45.0,
                "keep_raw": False,
            },
            {
                "drive_id": "1JbCHTThau814vAAto_WR-cQCCXJHUDZd",
                "raw_name": "NEWS_MEDIA__WILDFIRES_IN_NAPA_COUNTY_VO_2_.mxf_11195761.mov",
                "ss": 0.0,
                "t": 55.0,
                "keep_raw": False,
            },
            {
                "drive_id": "1M1RGpWo7wMpLCg1bFvmZPpo-otnT7vZ8",
                "raw_name": "Old_desktop_stuff__DJI_0013_9223096.MOV",
                "ss": 0.0,
                "t": 110.0,
                "silent_source": True,
                "keep_raw": False,
            },
        ],
    },
]


def load_lineage_indexes(
    master_catalog_path=MASTER_CATALOG_PATH,
    derivatives_index_path=DERIVATIVES_INDEX_PATH,
):
    """Load master_catalog.json and derivatives_index.json for Drive ID lineage resolution."""
    master_path = pathlib.Path(master_catalog_path)
    if not master_path.exists():
        raise FileNotFoundError(f"Master catalog not found: {master_path}")
    catalog = json.loads(master_path.read_text(encoding="utf-8"))
    master_by_drive_id = {
        item["drive_id"]: item for item in catalog if item.get("drive_id")
    }
    master_by_catalog_id = {
        item["id"]: item for item in catalog if item.get("id")
    }

    derivatives_by_drive_id = {}
    deriv_path = pathlib.Path(derivatives_index_path)
    if deriv_path.exists():
        deriv_entries = json.loads(deriv_path.read_text(encoding="utf-8"))
        for entry in deriv_entries:
            d_id = entry.get("derivative_drive_id")
            if d_id:
                derivatives_by_drive_id[d_id] = entry

    return master_by_drive_id, master_by_catalog_id, derivatives_by_drive_id


def resolve_drive_id_lineage(
    drive_id,
    master_by_drive_id,
    master_by_catalog_id,
    derivatives_by_drive_id,
    franchise=None,
):
    """
    Resolve a segment drive_id via master_catalog.json or derivatives_index.json.
    Raises ValueError if the drive_id is unindexed or its derivative parent is missing.
    """
    if drive_id in master_by_drive_id:
        entry = master_by_drive_id[drive_id]
        source = {
            "catalog_id": entry["id"],
            "source_drive_id": entry["drive_id"],
            "tier": entry["tier"],
            "curated_vault": entry["curated_vault"],
        }
        if franchise:
            source["franchise"] = franchise
        return source

    if drive_id in derivatives_by_drive_id:
        deriv = derivatives_by_drive_id[drive_id]
        parent = None
        if deriv.get("parent_drive_id") in master_by_drive_id:
            parent = master_by_drive_id[deriv["parent_drive_id"]]
        elif deriv.get("parent_catalog_id") in master_by_catalog_id:
            parent = master_by_catalog_id[deriv["parent_catalog_id"]]
        if not parent:
            raise ValueError(
                f"Derivative drive_id '{drive_id}' references unknown parent "
                f"catalog_id='{deriv.get('parent_catalog_id')}', "
                f"parent_drive_id='{deriv.get('parent_drive_id')}'"
            )
        source = {
            "catalog_id": parent["id"],
            "source_drive_id": parent["drive_id"],
            "derivative_drive_id": drive_id,
            "tier": parent["tier"],
            "curated_vault": parent["curated_vault"],
        }
        if franchise:
            source["franchise"] = franchise
        return source

    raise ValueError(
        f"Unindexed segment drive_id '{drive_id}' not found in "
        f"catalog/master_catalog.json or catalog/derivatives_index.json"
    )


def validate_video_title(vid_spec):
    """Enforce canonical title rules: <52 characters and approved franchise tag."""
    title = vid_spec.get("title", "")
    if not title:
        raise ValueError(f"{vid_spec.get('id', 'UNKNOWN')}: missing canonical title")
    if len(title) >= MAX_TITLE_LENGTH:
        raise ValueError(
            f"{vid_spec.get('id', 'UNKNOWN')}: title '{title}' is {len(title)} chars "
            f"(must be < {MAX_TITLE_LENGTH})"
        )
    approved_tags = tuple(f"| {f}" for f in APPROVED_FRANCHISES)
    if not any(title.endswith(tag) for tag in approved_tags):
        raise ValueError(
            f"{vid_spec.get('id', 'UNKNOWN')}: title '{title}' must end with one of {approved_tags}"
        )
    franchise = vid_spec.get("franchise")
    if franchise not in APPROVED_FRANCHISES:
        raise ValueError(
            f"{vid_spec.get('id', 'UNKNOWN')}: franchise '{franchise}' not in {APPROVED_FRANCHISES}"
        )
    if not title.endswith(f"| {franchise}"):
        raise ValueError(
            f"{vid_spec.get('id', 'UNKNOWN')}: title '{title}' does not match franchise '| {franchise}'"
        )
    return title


def resolve_video_sources(
    vid_spec,
    master_by_drive_id,
    master_by_catalog_id,
    derivatives_by_drive_id,
    fmt="both",
):
    """Resolve and deduplicate all source assets referenced by a video's segments."""
    segs = []
    if fmt in ("short", "both"):
        segs.extend(vid_spec.get("segments", []))
    if fmt in ("longform", "both"):
        segs.extend(vid_spec.get("longform_segments", vid_spec.get("segments", [])))

    franchise = vid_spec.get("franchise")
    seen_keys = set()
    sources = []
    for seg in segs:
        resolved = resolve_drive_id_lineage(
            seg["drive_id"],
            master_by_drive_id,
            master_by_catalog_id,
            derivatives_by_drive_id,
            franchise=franchise,
        )
        dedup_key = (
            resolved["catalog_id"],
            resolved["source_drive_id"],
            resolved.get("derivative_drive_id"),
        )
        if dedup_key not in seen_keys:
            seen_keys.add(dedup_key)
            sources.append(resolved)
    return sources


def validate_videos_before_build(
    target_videos,
    fmt,
    master_by_drive_id,
    master_by_catalog_id,
    derivatives_by_drive_id,
):
    """
    Fail fast before downloading or encoding if any canonical title is invalid
    or any segment drive_id fails to resolve in master_catalog.json / derivatives_index.json.
    """
    resolved_by_vid = {}
    for vid in target_videos:
        validate_video_title(vid)
        sources = resolve_video_sources(
            vid,
            master_by_drive_id,
            master_by_catalog_id,
            derivatives_by_drive_id,
            fmt=fmt,
        )
        if not sources:
            raise ValueError(f"{vid['id']}: resolved zero source assets")
        resolved_by_vid[vid["id"]] = sources
    return resolved_by_vid


def probe_mp4_metadata(mp4_path):
    """Run ffprobe on a rendered MP4 and return verified resolution, fps, and duration_sec."""
    cmd = [
        FFPROBE_BIN,
        "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate,duration",
        "-show_entries", "format=duration",
        "-of", "json",
        str(mp4_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    info = json.loads(res.stdout)
    streams = info.get("streams") or []
    if not streams:
        raise RuntimeError(f"ffprobe found no video stream in {mp4_path}")
    s = streams[0]
    width = int(s["width"])
    height = int(s["height"])
    r_fps_raw = s.get("r_frame_rate", "0/1")
    fps_val = round(float(Fraction(r_fps_raw)), 2) if "/" in str(r_fps_raw) else round(float(r_fps_raw), 2)
    dur_raw = s.get("duration") or (info.get("format") or {}).get("duration") or 0.0
    duration_sec = round(float(dur_raw), 3)
    return {
        "resolution": f"{width}x{height}",
        "fps": fps_val,
        "duration_sec": duration_sec,
    }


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
    Normalizes any archival source (4:3 SD interlaced, 16:9 HD, or 2.7K silent drone)
    into a uniform 1080x810 @ 59.94 fps progressive (bwdif) MP4 with 48kHz stereo audio.
    """
    ss = seg_spec["ss"]
    t = seg_spec["t"]
    crop_pre = seg_spec.get("pre_deinterlaced_crop")
    silent = seg_spec.get("silent_source", False)

    if crop_pre:
        vf = f"{crop_pre},scale=1080:810:flags=lanczos,setsar=1,fps=60000/1001,format=yuv420p"
    else:
        vf = (
            "bwdif=mode=1:parity=-1:deint=0,"
            "scale=1080:810:force_original_aspect_ratio=increase:flags=lanczos,"
            "crop=1080:810,setsar=1,fps=60000/1001,format=yuv420p"
        )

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
        str(out_seg_path)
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

    # Parse SRT and split longer sentences into punchy 4-6 word dynamic caption chunks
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
        r"\b(1988|1989|1991|1999|2000|2001|2002|2018|Jordan|Kobe|Bryant|Shaq|Shaquille|Bradshaw|Howie|Puente|SWAT|Jane|Doe|ATF|Paradise|Carr|DC-10|FIFTY|FORTY-ONE)\b",
        re.IGNORECASE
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


def extract_longform_segment(raw_path, seg_spec, out_seg_path, audio_bed_path=None):
    """
    Normalizes any archival source into a uniform 1920x1080 @ 59.94 fps progressive
    (bwdif) horizontal segment with pillarboxed blur framing for 4:3 reels and 48kHz stereo audio.
    """
    ss = seg_spec["ss"]
    t = seg_spec["t"]
    crop_pre = seg_spec.get("pre_deinterlaced_crop")
    silent = seg_spec.get("silent_source", False)

    pre = f"{crop_pre}," if crop_pre else ""
    vf = (
        f"{pre}bwdif=mode=1:parity=-1:deint=0,fps=60000/1001,"
        "split=2[bg][fg];"
        "[bg]scale=480:270:force_original_aspect_ratio=increase,crop=480:270,"
        "boxblur=10:2,scale=1920:1080,eq=brightness=-0.15[bgblur];"
        "[fg]scale=1920:1080:force_original_aspect_ratio=decrease:flags=lanczos,setsar=1[fgscale];"
        "[bgblur][fgscale]overlay=(W-w)/2:(H-h)/2,format=yuv420p"
    )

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
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16",
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
        str(out_seg_path),
    ])
    run_cmd(cmd, f"Extracting 16:9 longform segment {out_seg_path.name} (ss={ss}, t={t})")


def render_longform_16x9(vid_spec, concat_mp4, out_mp4, vo_mp3=None, pre_framed=False):
    """
    Renders a 2:30-5:00 uncut horizontal 16:9 compilation at 1920x1080 @ 59.94 fps
    using bwdif=mode=1:parity=-1:deint=0,fps=60000/1001 and pillarboxed blur framing
    for 4:3 reels.
    """
    title = validate_video_title(vid_spec)

    if pre_framed and not (vo_mp3 and pathlib.Path(vo_mp3).exists()):
        cmd = [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(concat_mp4),
            "-c", "copy",
            "-metadata", f"title={title}",
            "-movflags", "+faststart",
            str(out_mp4),
        ]
        run_cmd(cmd, f"Finalizing 16:9 longform 59.94fps master {out_mp4.name}")
        return

    vf = (
        "[0:v]bwdif=mode=1:parity=-1:deint=0,fps=60000/1001,"
        "split=2[bg][fg];"
        "[bg]scale=480:270:force_original_aspect_ratio=increase,crop=480:270,"
        "boxblur=10:2,scale=1920:1080,eq=brightness=-0.15[bgblur];"
        "[fg]scale=1920:1080:force_original_aspect_ratio=decrease:flags=lanczos,setsar=1[fgscale];"
        "[bgblur][fgscale]overlay=(W-w)/2:(H-h)/2,format=yuv420p[vout]"
    )

    if vo_mp3 and pathlib.Path(vo_mp3).exists():
        af = (
            "[0:a]aresample=48000,pan=stereo|c0=c0|c1=c0,volume=0.85[a_orig];"
            "[1:a]aresample=48000,adelay=600|600,pan=stereo|c0=c0|c1=c0,volume=1.25[a_vo];"
            "[a_orig][a_vo]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,"
            "alimiter=limit=0.95[aout]"
        )
        cmd = [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(concat_mp4),
            "-i", str(vo_mp3),
            "-filter_complex", vf + ";" + af,
            "-map", "[vout]", "-map", "[aout]",
        ]
    else:
        af = "[0:a]aresample=48000,pan=stereo|c0=c0|c1=c0,alimiter=limit=0.95[aout]"
        cmd = [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(concat_mp4),
            "-filter_complex", vf + ";" + af,
            "-map", "[vout]", "-map", "[aout]",
        ]

    cmd.extend([
        "-r", "60000/1001",
        "-c:v", "libx264", "-preset", X264_PRESET, "-crf", "18",
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
        "-metadata", f"title={title}",
        "-movflags", "+faststart",
        str(out_mp4),
    ])
    run_cmd(cmd, f"Rendering 16:9 longform 59.94fps master {out_mp4.name}")


def resolve_ffmpeg_font(win_font_path, fallback_linux_paths):
    """Return an FFmpeg-escaped fontfile path for Windows or Linux."""
    if os.name == "nt" or pathlib.Path(win_font_path).exists():
        return win_font_path.replace("\\", "/").replace(":", "\\:")
    for candidate in fallback_linux_paths:
        if pathlib.Path(candidate).exists():
            return candidate.replace("\\", "/").replace(":", "\\:")
    return win_font_path.replace("\\", "/").replace(":", "\\:")


def esc_drawtext(s):
    return s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "")


def render_final_short(vid_spec, concat_mp4, vo_mp3, ass_path, out_mp4):
    accent = vid_spec["accent_hex"]
    sub_hex = vid_spec["sub_hex"]
    badge = esc_drawtext(vid_spec["badge_text"])
    title = esc_drawtext(vid_spec["header_title"])
    sub = esc_drawtext(vid_spec["header_sub"])
    tc_str = esc_drawtext(vid_spec.get("thumb_tc", "TC 00:00:00:00"))
    canonical_title = validate_video_title(vid_spec)

    font_bold = resolve_ffmpeg_font(
        r"C:\Windows\Fonts\arialbd.ttf",
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"],
    )
    font_lucon = resolve_ffmpeg_font(
        r"C:\Windows\Fonts\lucon.ttf",
        ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf"],
    )
    font_mono = resolve_ffmpeg_font(
        r"C:\Windows\Fonts\consolab.ttf",
        ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf"],
    )

    # Convert path for FFmpeg subtitles filter: forward slashes with escaped colon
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
        f"drawtext=fontfile='{font_bold}':text='{badge}':fontcolor=0x{accent}:fontsize=28:x=76:y=165,"
        f"drawtext=fontfile='{font_bold}':text='{title}':fontcolor=white:fontsize=46:x=76:y=212,"
        f"drawtext=fontfile='{font_bold}':text='{sub}':fontcolor=0x{sub_hex}:fontsize=25:x=76:y=282,"
        "drawbox=x=48:y=436:w=280:h=90:color=black@0.45:t=fill,"
        f"drawtext=fontfile='{font_lucon}':text='PLAY':fontcolor=white:fontsize=32:x=62:y=446:shadowcolor=black@0.9:shadowx=2:shadowy=2,"
        f"drawtext=fontfile='{font_lucon}':text='{tc_str}':fontcolor=white:fontsize=32:x=62:y=486:shadowcolor=black@0.9:shadowx=2:shadowy=2,"
        "drawbox=x=40:y=1255:w=1000:h=52:color=black@0.70:t=fill,"
        f"drawtext=fontfile='{font_mono}':text='59.94 FPS OPTICAL DEINTERLACE  |  ORIGINAL BROADCAST MASTER':fontcolor=0x{accent}:fontsize=24:x=65:y=1270,"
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
        "-c:v", "libx264", "-preset", X264_PRESET, "-crf", "18",
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
        "-metadata", f"title={canonical_title}",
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
    linux_fallbacks = {
        "impact": "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "black": "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "bold": "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "regular": "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "mono": "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "lucida": "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    }
    p = paths.get(name, paths["bold"])
    if not pathlib.Path(p).exists():
        p = paths["bold"]
    if not pathlib.Path(p).exists():
        p = linux_fallbacks.get(name, linux_fallbacks["bold"])
    if not pathlib.Path(p).exists():
        return ImageFont.load_default()
    return ImageFont.truetype(p, size)


def extract_natural_full_frame_16x9(mp4_path, ts_sec, focus_y=0.38):
    """
    Extracts a single 100% authentic, native-gamma 4:3 broadcast still (1080x810)
    from our 59.94fps master MP4 at ts_sec, and crops cleanly to 16:9 (1280x720)
    with ZERO artificial contrast/saturation/skin-smoothing filters (Contrast=1.0).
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

    # Crop 1080x810 (4:3) -> 1080x608 (16:9) using vertical focus_y, then scale to 1280x720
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
    - Zero split-screen lines, zero modern pill badges, unobstructed subject & bottom-right corner clear.
    """
    W, H = canvas.size
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)

    # Smooth 2D corner cushion (zero hard vertical or horizontal edges)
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

    # Hard retro block drop shadow (+9px, +9px)
    draw.text(
        (hx + 9, hy + 9),
        hook_text,
        fill=(0, 0, 0, 255),
        font=f_hook,
        stroke_width=8,
        stroke_fill=(0, 0, 0, 255),
    )
    # Main condensed yellow block text with crisp black outline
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
    ts = vid_spec.get("thumb_ts", vid_spec.get("thumb_offset_sec", 5.0))
    fy = vid_spec.get("thumb_focus_y", 0.38)
    tc = vid_spec.get("thumb_tc", "TC 00:00:00:00")
    hook = vid_spec.get("thumb_hook", vid_spec.get("thumb_hook_main", "UNAIRED"))
    hook_rgb = vid_spec.get("thumb_hook_rgb", (255, 228, 0) if vid_spec["brand"] == "Deadstock Tapes" else (255, 220, 0))

    # 1. Generate 1280x720 YouTube Thumbnail (100% natural gamma broadcast still)
    frame = extract_natural_full_frame_16x9(final_short_path, ts, focus_y=fy)
    thumb = apply_vcr_osd_and_corner_hook(frame, tc, hook, hook_rgb=hook_rgb)
    thumb.save(yt_thumb_path, quality=95)

    # Sync to repository assets/thumbnails directory
    repo_thumb_dir = THUMB_DT_DIR if vid_spec["brand"] == "Deadstock Tapes" else THUMB_UCF_DIR
    shutil.copy2(yt_thumb_path, repo_thumb_dir / yt_thumb_path.name)

    # 2. Extract 1080x1920 Vertical Cover directly from rendered Short at t=2.0s
    cmd2 = [
        FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-ss", "2.0", "-i", str(final_short_path),
        "-frames:v", "1", "-q:v", "2",
        str(vert_cover_path),
    ]
    run_cmd(cmd2, f"Extracting 1080x1920 Vertical Cover for {vid_spec['id']}")
    shutil.copy2(vert_cover_path, repo_thumb_dir / vert_cover_path.name)


def build_manifest_entry(vid_spec, sources, short_meta=None, longform_meta=None, existing_entry=None):
    """
    Build a portable, lineage-tracked manifest entry with backward-compatible
    top-level keys (id, title, mp4, yt_thumb, vert_cover) and dual-format metadata.
    """
    vid_id = vid_spec["id"]
    is_dt = vid_spec["brand"] in ("Deadstock Tapes", "Master Tape Vault")
    brand_folder = "01_Master_Tape_Vault_Launch" if is_dt else "02_Unaired_Case_Files_Launch"
    thumb_subdir = "deadstock_tapes" if is_dt else "unaired_case_files"

    short_rel = f"ready_to_post/{brand_folder}/{vid_spec['out_name']}"
    longform_rel = f"ready_to_post/{brand_folder}/{vid_spec['longform_out_name']}"
    yt_thumb_rel = f"assets/thumbnails/{thumb_subdir}/{vid_id}_YT_Thumb_1280x720.jpg"
    vert_cover_rel = f"assets/thumbnails/{thumb_subdir}/{vid_id}_Vertical_Cover_1080x1920.jpg"

    drive_ids = WAVE1_DELIVERABLE_DRIVE_IDS.get(vid_id, {})
    existing_formats = (existing_entry or {}).get("formats") or {}
    existing_short = existing_formats.get("short_9x16") or {}
    existing_long = existing_formats.get("longform_16x9") or {}

    short_obj = {
        "relative_path": short_rel,
        "drive_id": existing_short.get("drive_id") or drive_ids.get("short_9x16"),
        "resolution": (short_meta or {}).get("resolution", existing_short.get("resolution")),
        "fps": (short_meta or {}).get("fps", existing_short.get("fps")),
        "duration_sec": (short_meta or {}).get("duration_sec", existing_short.get("duration_sec")),
    }
    longform_obj = {
        "relative_path": longform_rel,
        "drive_id": existing_long.get("drive_id") or drive_ids.get("longform_16x9"),
        "resolution": (longform_meta or {}).get("resolution", existing_long.get("resolution")),
        "fps": (longform_meta or {}).get("fps", existing_long.get("fps")),
        "duration_sec": (longform_meta or {}).get("duration_sec", existing_long.get("duration_sec")),
    }

    title = validate_video_title(vid_spec)
    return {
        "id": vid_id,
        "channel": vid_spec.get("channel", vid_spec["brand"]),
        "franchise": vid_spec["franchise"],
        "title": title,
        "mp4": short_rel,
        "yt_thumb": yt_thumb_rel,
        "yt_thumb_drive_id": (existing_entry or {}).get("yt_thumb_drive_id") or drive_ids.get("yt_thumb"),
        "vert_cover": vert_cover_rel,
        "vert_cover_drive_id": (existing_entry or {}).get("vert_cover_drive_id") or drive_ids.get("vert_cover"),
        "sources": sources,
        "formats": {
            "short_9x16": short_obj,
            "longform_16x9": longform_obj,
        },
    }


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="FOX40 Broadcast Archive - Wave 1 Video & Thumbnail Pipeline")
    parser.add_argument("--force", action="store_true", help="Force re-rendering even if output exists")
    parser.add_argument("--thumbs-only", action="store_true", help="Regenerate only thumbnails and vertical covers")
    parser.add_argument("--video", type=str, default=None, help="Process single video ID or comma-separated list (e.g. MTV_01 or MTV_01,MTV_02)")
    parser.add_argument("--channel", type=str, default=None, help="Filter by channel: 1, 2, 'deadstock', or 'casefiles'")
    parser.add_argument(
        "--format",
        dest="render_format",
        choices=["short", "longform", "both"],
        default="short",
        help="Deliverable format to render: 'short' (1080x1920 <60s), 'longform' (1920x1080 2:30-5:00), or 'both'",
    )
    parser.add_argument("--work-root", type=str, default=None, help="Override temporary working directory")
    parser.add_argument("--manifest-out", type=str, default=None, help="Override output path for launch_wave1_manifest.json")
    args = parser.parse_args(argv)

    t_start = time.time()
    configure_work_root(args.work_root)

    video_filter = None
    if args.video:
        video_filter = {x.strip().upper() for x in args.video.split(",") if x.strip()}

    def matches_target(v):
        if video_filter and v["id"].upper() not in video_filter:
            return False
        if args.channel:
            c = str(args.channel).lower()
            if c in ("1", "deadstock", "deadstock_tapes"):
                if v["brand"] not in ("Deadstock Tapes", "Master Tape Vault"):
                    return False
            elif c in ("2", "casefiles", "unaired_case_files"):
                if v["brand"] != "Unaired Case Files":
                    return False
        return True

    target_videos = [v for v in VIDEOS if matches_target(v)]

    # Fail fast before downloading or encoding if any segment drive_id or canonical title is invalid
    master_by_drive_id, master_by_catalog_id, derivatives_by_drive_id = load_lineage_indexes()
    resolved_sources_map = validate_videos_before_build(
        target_videos,
        args.render_format,
        master_by_drive_id,
        master_by_catalog_id,
        derivatives_by_drive_id,
    )

    # Load existing manifest so partial runs preserve entries for all 10 videos
    manifest_dict = {}
    repo_manifest_p = pathlib.Path(args.manifest_out) if args.manifest_out else REPO_MANIFEST_PATH
    for candidate_p in (repo_manifest_p, OUT_ROOT / "launch_wave1_manifest.json"):
        if candidate_p.exists():
            try:
                for item in json.loads(candidate_p.read_text(encoding="utf-8")):
                    if item["id"] not in manifest_dict:
                        manifest_dict[item["id"]] = item
            except Exception:
                pass

    want_short = args.render_format in ("short", "both")
    want_longform = args.render_format in ("longform", "both")

    for idx, vid in enumerate(target_videos, 1):
        vid_id = vid["id"]
        print(f"\n==================================================================", flush=True)
        print(f"[{idx}/{len(target_videos)}] PROCESSING {vid_id} (format={args.render_format}): {vid['title']}", flush=True)
        print(f"==================================================================", flush=True)

        brand_folder = "01_Master_Tape_Vault_Launch" if vid["brand"] in ("Deadstock Tapes", "Master Tape Vault") else "02_Unaired_Case_Files_Launch"
        dest_dir = OUT_ROOT / brand_folder
        dest_dir.mkdir(parents=True, exist_ok=True)

        out_mp4 = dest_dir / vid["out_name"]
        longform_mp4 = dest_dir / vid["longform_out_name"]
        yt_thumb = dest_dir / f"{vid_id}_YT_Thumb_1280x720.jpg"
        vert_cover = dest_dir / f"{vid_id}_Vertical_Cover_1080x1920.jpg"

        sources = resolved_sources_map[vid_id]
        existing_entry = manifest_dict.get(vid_id)
        short_meta = None
        longform_meta = None

        if args.thumbs_only:
            if out_mp4.exists():
                generate_thumbnails(vid, out_mp4, yt_thumb, vert_cover)
                short_meta = probe_mp4_metadata(out_mp4)
                print(f"  [+] Regenerated v3 thumbnails for {vid_id}", flush=True)
            manifest_dict[vid_id] = build_manifest_entry(
                vid, sources, short_meta=short_meta, longform_meta=longform_meta, existing_entry=existing_entry
            )
            continue

        # --- Format 1: <60s Vertical Short (1080x1920 @ 59.94 fps) ---
        if want_short:
            if not args.force and out_mp4.exists() and out_mp4.stat().st_size > 1_000_000 and yt_thumb.exists():
                print(f"  [+] {out_mp4.name} already built ({out_mp4.stat().st_size / 1e6:.1f} MB), skipping short render.", flush=True)
                short_meta = probe_mp4_metadata(out_mp4)
            else:
                if args.force:
                    for p in (
                        INTER_DIR / f"{vid_id}_vo.mp3",
                        INTER_DIR / f"{vid_id}_vo.srt",
                        INTER_DIR / f"{vid_id}_captions.ass",
                        INTER_DIR / f"{vid_id}_concat_raw.mp4",
                        INTER_DIR / f"{vid_id}_concat.txt",
                    ):
                        p.unlink(missing_ok=True)

                seg_files = []
                for s_i, seg in enumerate(vid["segments"]):
                    seg_out = INTER_DIR / f"{vid_id}_seg_{s_i:02d}.mp4"
                    if args.force or not (seg_out.exists() and seg_out.stat().st_size > 100_000):
                        raw_path = download_raw(seg["drive_id"], seg["raw_name"])
                        audio_bed = seg_files[0] if (seg.get("silent_source") and seg_files) else None
                        extract_normalized_segment(raw_path, seg, seg_out, audio_bed_path=audio_bed)
                        keep_raw = seg.get("keep_raw", False) or want_longform
                        if not keep_raw:
                            try:
                                raw_path.unlink(missing_ok=True)
                                print(f"  [-] Deleted raw cache {raw_path.name} to free disk space.", flush=True)
                            except Exception:
                                pass
                    seg_files.append(seg_out)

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
                run_cmd(cmd_concat, f"Concatenating {len(seg_files)} short segments for {vid_id}")

                vo_mp3 = INTER_DIR / f"{vid_id}_vo.mp3"
                vo_srt = INTER_DIR / f"{vid_id}_vo.srt"
                vo_ass = INTER_DIR / f"{vid_id}_captions.ass"
                generate_vo_and_ass(vid, vo_mp3, vo_srt, vo_ass)

                render_final_short(vid, concat_mp4, vo_mp3, vo_ass, out_mp4)
                generate_thumbnails(vid, out_mp4, yt_thumb, vert_cover)
                short_meta = probe_mp4_metadata(out_mp4)
                print(
                    f"  [SUCCESS] Short {out_mp4.name} ({short_meta['resolution']} @ {short_meta['fps']}fps, "
                    f"{short_meta['duration_sec']}s) ready!",
                    flush=True,
                )

        # --- Format 2: 2:30-5:00 Horizontal 16:9 Master (1920x1080 @ 59.94 fps) ---
        if want_longform:
            if not args.force and longform_mp4.exists() and longform_mp4.stat().st_size > 1_000_000:
                print(f"  [+] {longform_mp4.name} already built ({longform_mp4.stat().st_size / 1e6:.1f} MB), skipping longform render.", flush=True)
                longform_meta = probe_mp4_metadata(longform_mp4)
            else:
                lf_segments = vid.get("longform_segments") or vid["segments"]
                lf_seg_files = []
                for s_i, seg in enumerate(lf_segments):
                    seg_out = INTER_DIR / f"{vid_id}_lf_seg_{s_i:02d}.mp4"
                    if args.force or not (seg_out.exists() and seg_out.stat().st_size > 100_000):
                        raw_path = download_raw(seg["drive_id"], seg["raw_name"])
                        audio_bed = lf_seg_files[0] if (seg.get("silent_source") and lf_seg_files) else None
                        extract_longform_segment(raw_path, seg, seg_out, audio_bed_path=audio_bed)
                        if not seg.get("keep_raw", False):
                            try:
                                raw_path.unlink(missing_ok=True)
                                print(f"  [-] Deleted raw cache {raw_path.name} to free disk space.", flush=True)
                            except Exception:
                                pass
                    lf_seg_files.append(seg_out)

                lf_concat_txt = INTER_DIR / f"{vid_id}_lf_concat.txt"
                lf_concat_txt.write_text(
                    "\n".join(f"file '{str(p).replace(chr(92), '/')}'" for p in lf_seg_files),
                    encoding="utf-8",
                )
                lf_concat_mp4 = INTER_DIR / f"{vid_id}_lf_concat_raw.mp4"
                cmd_lf_concat = [
                    FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "concat", "-safe", "0", "-i", str(lf_concat_txt),
                    "-c", "copy", str(lf_concat_mp4),
                ]
                run_cmd(cmd_lf_concat, f"Concatenating {len(lf_seg_files)} longform segments for {vid_id}")

                render_longform_16x9(vid, lf_concat_mp4, longform_mp4, pre_framed=True)
                longform_meta = probe_mp4_metadata(longform_mp4)
                print(
                    f"  [SUCCESS] Longform {longform_mp4.name} ({longform_meta['resolution']} @ {longform_meta['fps']}fps, "
                    f"{longform_meta['duration_sec']}s) ready!",
                    flush=True,
                )

        manifest_dict[vid_id] = build_manifest_entry(
            vid, sources, short_meta=short_meta, longform_meta=longform_meta, existing_entry=existing_entry
        )

    final_manifest = [manifest_dict[v["id"]] for v in VIDEOS if v["id"] in manifest_dict]
    manifest_json = json.dumps(final_manifest, indent=2) + "\n"
    (OUT_ROOT / "launch_wave1_manifest.json").write_text(manifest_json, encoding="utf-8")
    repo_manifest_p.parent.mkdir(parents=True, exist_ok=True)
    repo_manifest_p.write_text(manifest_json, encoding="utf-8")
    print(f"\nAll {len(final_manifest)} Launch Wave 1 videos & thumbnails tracked in manifest (built in {(time.time() - t_start)/60:.1f} minutes)!", flush=True)


if __name__ == "__main__":
    main()

