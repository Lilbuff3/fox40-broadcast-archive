"""
Canonical constants, Drive IDs, franchise rules, and pre-rendered master registry
for the Deadstock Tapes dual-format catalog release engine.
"""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CATALOG_DIR = REPO_ROOT / "catalog"
MASTER_CATALOG_PATH = CATALOG_DIR / "master_catalog.json"
WAVE1_MANIFEST_PATH = CATALOG_DIR / "launch_wave1_manifest.json"
VAULT_75_AUDIT_PATH = CATALOG_DIR / "vault_75_audit_results.json"
LEDGER_PATH = CATALOG_DIR / "production_status_ledger.json"
SEGMENT_INDEX_PATH = CATALOG_DIR / "segment_index.json"
WAVE2_PLAN_PATH = CATALOG_DIR / "wave2_release_plan.json"

# Google Drive staging destination (AGENTS.md Section 4)
DRIVE_READY_FOLDER_ID = "1n0tFUP97IYcJkpYrFCSkQDTO-9YrHq00"  # 08_Ready_For_YouTube_and_TikTok
DRIVE_DEADSTOCK_FOLDER_ID = "1-OLu5WxkQIEDov_pwGEL-NYYDzVX7N01"  # 01_Master_Tape_Vault_Narrated_Shorts_and_Thumbs

CHANNEL_DEADSTOCK = "Deadstock Tapes"
CHANNEL_CASE_FILES = "Unaired Case Files"

# Curated virtual vaults feeding Deadstock Tapes
DEADSTOCK_VAULTS = (
    "Vault_02_Sports_Legends_and_Nostalgia",
    "Vault_05_Station_History_Bloopers_and_Retro_TV",
)

# Three recurring Deadstock Tapes show franchises (AGENTS.md:L17-L20)
FRANCHISE_BROLL_BREDS = "B-Roll & Breds"
FRANCHISE_TUNNEL_TAPE = "The Tunnel Tape"
FRANCHISE_RAW_FEED = "The Raw Feed"

DEADSTOCK_FRANCHISES = (
    FRANCHISE_BROLL_BREDS,
    FRANCHISE_TUNNEL_TAPE,
    FRANCHISE_RAW_FEED,
)

FRANCHISE_SUFFIXES = {
    FRANCHISE_BROLL_BREDS: "| B-Roll & Breds",
    FRANCHISE_TUNNEL_TAPE: "| The Tunnel Tape",
    FRANCHISE_RAW_FEED: "| The Raw Feed",
}

# Production status lifecycle enum
STATUS_UNPRODUCED = "UNPRODUCED"
STATUS_QUEUED = "QUEUED"
STATUS_PRODUCED = "PRODUCED"
STATUS_RESTRICTED = "RESTRICTED"

VALID_STATUSES = (
    STATUS_UNPRODUCED,
    STATUS_QUEUED,
    STATUS_PRODUCED,
    STATUS_RESTRICTED,
)

# Format and duration guardrails (AGENTS.md:L55-L56)
FORMAT_SHORT = "vertical_short"
FORMAT_HORIZONTAL = "horizontal_compilation"

MAX_TITLE_CHARS = 51  # Strictly < 52 characters
FRONT_LOAD_WINDOW_CHARS = 32

SHORT_MIN_SEC = 15.0
SHORT_MAX_SEC = 59.9  # Strictly < 60s
BLOOPER_SHORT_MIN_SEC = 15.0
BLOOPER_SHORT_MAX_SEC = 45.0  # docs/02_complete_103_vault_visual_audit.md:L46

HORIZONTAL_MIN_SEC = 150.0  # 2:30
HORIZONTAL_MAX_SEC = 300.0  # 5:00

# VCR OSD Thumbnail Spec (AGENTS.md:L38-L50)
THUMB_WIDTH = 1280
THUMB_HEIGHT = 720
THUMB_NATIVE_CONTRAST = 1.0
THUMB_NATIVE_COLOR = 1.0
THUMB_NATIVE_SHARPNESS = 1.0
THUMB_HOOK_RGB_DEADSTOCK = (255, 228, 0)  # #FFE400
THUMB_HOOK_HEX_DEADSTOCK = "#FFE400"
THUMB_OSD_FONT = "Lucida Console"
THUMB_OSD_SIZE = 44
THUMB_HOOK_FONT = "Impact"
THUMB_HOOK_SIZE = 118
THUMB_HOOK_X = 52
THUMB_HOOK_Y = 558
THUMB_BADGE_CLEAR_X = 1180
THUMB_BADGE_CLEAR_Y = 650

# Pre-rendered 60fps Drive masters (docs/00_archive_state_and_catalog_audit.md:L275-L312 & build_distribution_pack.py)
PRE_RENDERED_60FPS_MASTERS = {
    "02A": {
        "master_code": "02A",
        "catalog_id": "FOX40-0701",
        "source_drive_id": "1rdjYjWSegAETU0IqAwxMQ18ZVC3pGxXq",
        "source_drive_name": "FOR_KATIE__Untitled_05_8082294.mov",
        "master_drive_id": "16GOdNLSbiB90Xm6qhBobqG7H8nWDbIn7",
        "master_filename": "02A_2004_Kings_Bibby_vs_Pistons_16x9_Master_60fps.mp4",
        "target_franchise": FRANCHISE_BROLL_BREDS,
        "duration_sec": 55.0,
        "fps": "60000/1001",
        "pre_deinterlaced": True,
        "resolution": "1920x1080",
        "companion_catalog_ids": ["FOX40-0002"],
        "editorial_summary": "2004 Kings Mike Bibby powder-blue Royals throwbacks vs. Detroit Pistons",
    },
    "03A": {
        "master_code": "03A",
        "catalog_id": "FOX40-0011",
        "source_drive_id": "1w_bKc1LgWf49Of5teVCRpS2SJ4BK_rMD",
        "source_drive_name": "FOR_KATIE__Untitled_02_8082282.mov",
        "master_drive_id": "1J09rulWONxIc817tHDlWzuwcNa9p7TJ-",
        "master_filename": "03A_2000s_Kings_vs_76ers_Iverson_16x9_Master_60fps.mp4",
        "target_franchise": FRANCHISE_TUNNEL_TAPE,
        "duration_sec": 78.0,
        "fps": "60000/1001",
        "pre_deinterlaced": True,
        "resolution": "1920x1080",
        "companion_catalog_ids": ["FOX40-0015"],
        "editorial_summary": "2000s Allen Iverson 76ers tunnel walk-in, crossover warmups & courtside drives",
    },
    "04A": {
        "master_code": "04A",
        "catalog_id": "FOX40-0669",
        "source_drive_id": "1wJBQ1XI-shRLHTajO4TjHDeyc8XgWNCy",
        "source_drive_name": "FOR_KATIE__Untitled_08_7759698.mov",
        "master_drive_id": "173vUmZCtQb2q_hf2arrR5eEXxDC96jUm",
        "master_filename": "04A_49ers_Steve_Mariucci_Press_Conf_16x9_Master_60fps.mp4",
        "target_franchise": FRANCHISE_RAW_FEED,
        "duration_sec": 92.0,
        "fps": "60000/1001",
        "pre_deinterlaced": True,
        "resolution": "1920x1080",
        "companion_catalog_ids": [],
        "editorial_summary": "1990s SF 49ers Coach Steve Mariucci off-camera banter & press conference raw feed",
    },
}

PRE_RENDERED_BY_CATALOG_ID = {
    info["catalog_id"]: info for info in PRE_RENDERED_60FPS_MASTERS.values()
}

# Launch Wave 1 Deliverable -> Catalog IDs + Drive IDs reconciliation map
# Verified against AGENTS.md:L95-L106 and scripts/build_launch_wave1_videos.py
WAVE1_DELIVERABLE_MAP = {
    "MTV_01": {
        "channel": CHANNEL_DEADSTOCK,
        "franchise": FRANCHISE_BROLL_BREDS,
        "catalog_ids": ["FOX40-0014"],
        "mp4_drive_id": "1y8IJNn8PJj7er0UUbA6RCUXAboGoG704",
        "yt_thumb_drive_id": "1oZQJvyE_aFWUoUQKtt9ieHfBO3a6_xL1",
        "vert_cover_drive_id": "1Jkw4RbtujajidS9pfDv2lcgVEI2X_6eh",
        "pre_rendered_source_drive_id": "1r_CHsukl4CL50hEl19wlgOzMh31Ko6-_",
    },
    "MTV_02": {
        "channel": CHANNEL_DEADSTOCK,
        "franchise": FRANCHISE_TUNNEL_TAPE,
        "catalog_ids": ["FOX40-0029"],
        "mp4_drive_id": "1tGDWgSp-4ZeZUpFoJ8IDmIEiKSsXF-Hk",
        "yt_thumb_drive_id": "1ZS69YXZdDKwhR55qutoE9RtjZBh7FwoH",
        "vert_cover_drive_id": "1tlqDr7qeyYH9KBmmyMphFxcdeC9yLxBr",
    },
    "MTV_03": {
        "channel": CHANNEL_DEADSTOCK,
        "franchise": FRANCHISE_RAW_FEED,
        "catalog_ids": ["FOX40-0095"],
        "mp4_drive_id": "1yJQk_wz_f4sDHrzDaIrh7tAG6Ot590ak",
        "yt_thumb_drive_id": "1AImCkDe1rx6y6hN6K4UNg5m71yMAUIj7",
        "vert_cover_drive_id": "1_-0yVLbsjFe2qdZ43FMezins6lsEY_G-",
    },
    "MTV_04": {
        "channel": CHANNEL_DEADSTOCK,
        "franchise": FRANCHISE_BROLL_BREDS,
        "catalog_ids": ["FOX40-0030"],
        "mp4_drive_id": "1DUzPUhkK88qAAUNAqR1NG9CpK9mrkGzz",
        "yt_thumb_drive_id": "13uihhkz4WHG_rHm_jmQKoiYGBDGIZwwo",
        "vert_cover_drive_id": "139KJ_mAX1XVxtwUiix5LVCHnFMvAANns",
    },
    "MTV_05": {
        "channel": CHANNEL_DEADSTOCK,
        "franchise": FRANCHISE_TUNNEL_TAPE,
        "catalog_ids": ["FOX40-0634"],
        "mp4_drive_id": "1hfHvqgKbWHT2CaQoyIL_6rquFYmQylbg",
        "yt_thumb_drive_id": "1a2-AeC1q9esD_05J0wHaME7FzyIEKcAU",
        "vert_cover_drive_id": "1jrZClc5pHV0X_EMmYj5gCj-ypuS63Mao",
    },
    "UCF_01": {
        "channel": CHANNEL_CASE_FILES,
        "franchise": "Case Files",
        "catalog_ids": ["FOX40-0005", "FOX40-0007"],
        "mp4_drive_id": "1TUxrZowf7kDhuucUjgYLqAInE-By0Rle",
        "yt_thumb_drive_id": "1DA-3yML-fyIxE9otb8MHvJNxt7L7Ws-u",
        "vert_cover_drive_id": "1g15FNzF95gulcbn0pObipl0pzT9FYTTB",
    },
    "UCF_02": {
        "channel": CHANNEL_CASE_FILES,
        "franchise": "Case Files",
        "catalog_ids": ["FOX40-0058"],
        "mp4_drive_id": "11KCIn8yTK9Yrf8kTqPyMnlRxzG8B_hnM",
        "yt_thumb_drive_id": "1RNwIKkY5xMUmUhNERpzK_rtHsyEWOrcK",
        "vert_cover_drive_id": "1aVYIwOl1QYJfwLiAID-bKD0jR_TRFPlI",
    },
    "UCF_03": {
        "channel": CHANNEL_CASE_FILES,
        "franchise": "Case Files",
        "catalog_ids": ["FOX40-0054"],
        "mp4_drive_id": "1Fm7tPOr2fS4m3yT_DPhCTEsUy9c1h7oz",
        "yt_thumb_drive_id": "1qEKk0rrpxcz3it9Y-qm1viKLnlUCkIsp",
        "vert_cover_drive_id": "1GUGAbVnO6GnWDh8qXzXG9q1pAzHouz_O",
    },
    "UCF_04": {
        "channel": CHANNEL_CASE_FILES,
        "franchise": "Case Files",
        "catalog_ids": ["FOX40-0678", "FOX40-0679"],
        "mp4_drive_id": "1BTgYHaUc6-DTkvh8VAquQ8xN0SMVMcjA",
        "yt_thumb_drive_id": "1hQeGhBf236uhAOH5OpfoVPOupSOo_uEx",
        "vert_cover_drive_id": "1aRL8xDBlIZya5IYyfBQIATv78i7uOcfn",
    },
    "UCF_05": {
        "channel": CHANNEL_CASE_FILES,
        "franchise": "Case Files",
        "catalog_ids": ["FOX40-0021", "FOX40-0626", "FOX40-1616"],
        "mp4_drive_id": "11cHTLZrqLQESAFAvnS_ZW70MORq-99IY",
        "yt_thumb_drive_id": "1dyHFnloYnIpPI91ePU3c_qpG0vS3MhJW",
        "vert_cover_drive_id": "1cH_Yk3ock8lLzYTUID-Gb-7lqWoKFyZV",
    },
}

# Explicit blooper reel catalog IDs
BLOOPER_CATALOG_IDS = frozenset({"FOX40-0024", "FOX40-0025", "FOX40-0026"})

# Quarantined silent minors B-roll (FOX40_LIBRARIES__748_9725 through 748_9739)
QUARANTINED_748_RANGE = range(9725, 9740)
