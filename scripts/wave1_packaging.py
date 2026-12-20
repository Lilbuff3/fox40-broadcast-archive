"""
Canonical Launch Wave 1 packaging metadata and shared asset rendering helpers
for the FOX40 Broadcast Archive (Deadstock Tapes & Unaired Case Files).
"""

import pathlib
import re
import shutil
import subprocess
import tempfile
from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
ART_DIR = REPO_ROOT / "assets" / "branding"
THUMB_DT_DIR = REPO_ROOT / "assets" / "thumbnails" / "deadstock_tapes"
THUMB_UCF_DIR = REPO_ROOT / "assets" / "thumbnails" / "unaired_case_files"

SMPTE_TIMECODE_RE = re.compile(r"^TC \d{2}:[0-5]\d:[0-5]\d:\d{2}$")
SMPTE_SEARCH_RE = re.compile(r"TC\s+\d{2}:\d{2}:\d{2}:\d{2}")

VCR_YELLOW = (255, 228, 0)
EVIDENCE_YELLOW = (255, 220, 0)
DT_GOLD = (226, 180, 85)
DT_TEAL = (122, 168, 159)
UCF_CRIMSON = (239, 68, 68)

HOOK_FONT_SIZE = 118
HOOK_POS = (52, 558)
HOOK_SHADOW_OFFSET = (9, 9)
HOOK_FG_STROKE_WIDTH = 6
HOOK_SHADOW_STROKE_WIDTH = 8

WAVE1_PACKAGING = [
    # ==================== CHANNEL 1: DEADSTOCK TAPES (5 VIDEOS) ====================
    {
        "id": "MTV_01",
        "channel": "deadstock_tapes",
        "mp4_name": "MTV_01_1989_Michael_Jordan_Uncut_Practice_5994fps.mp4",
        "yt_thumb_name": "MTV_01_YT_Thumb_1280x720.jpg",
        "vert_cover_name": "MTV_01_Vertical_Cover_1080x1920.jpg",
        "yt_ts": 20.5,
        "yt_fy": 0.25,
        "vc_ts": 22.2,
        "tc": "TC 02:14:19:23",
        "hook": "UNAIRED 1989",
        "hook_rgb": VCR_YELLOW,
        "ch_tag": "DEADSTOCK TAPES  |  B-ROLL & BREDS",
        "headline": "1989 MICHAEL JORDAN UNCUT",
        "sub_meta": "FEB 1989  •  ARCO ARENA  •  UNCOMPRESSED 2VUY MASTER",
        "accent_rgb": DT_GOLD,
        "sub_rgb": DT_TEAL,
    },
    {
        "id": "MTV_02",
        "channel": "deadstock_tapes",
        "mp4_name": "MTV_02_2002_Kobe_Bryant_Shaq_vs_Kings_WCF_5994fps.mp4",
        "yt_thumb_name": "MTV_02_YT_Thumb_1280x720.jpg",
        "vert_cover_name": "MTV_02_Vertical_Cover_1080x1920.jpg",
        "yt_ts": 5.0,
        "yt_fy": 0.25,
        "vc_ts": 5.0,
        "tc": "TC 05:28:02:08",
        "hook": "2002 LOCKERS",
        "hook_rgb": VCR_YELLOW,
        "ch_tag": "DEADSTOCK TAPES  |  THE TUNNEL TAPE",
        "headline": "2002 KOBE & SHAQ vs. KINGS",
        "sub_meta": "MAY 2002  •  WESTERN CONF. FINALS  •  BETACAM MASTER",
        "accent_rgb": DT_GOLD,
        "sub_rgb": DT_TEAL,
    },
    {
        "id": "MTV_03",
        "channel": "deadstock_tapes",
        "mp4_name": "MTV_03_1990s_FOX_NFL_Sunday_Bradshaw_Howie_Long_5994fps.mp4",
        "yt_thumb_name": "MTV_03_YT_Thumb_1280x720.jpg",
        "vert_cover_name": "MTV_03_Vertical_Cover_1080x1920.jpg",
        "yt_ts": 34.0,
        "yt_fy": 0.28,
        "vc_ts": 34.0,
        "tc": "TC 11:12:19:04",
        "hook": "OFF THE AIR",
        "hook_rgb": VCR_YELLOW,
        "ch_tag": "DEADSTOCK TAPES  |  THE RAW FEED",
        "headline": "1990s FOX NFL STUDIO TAPE",
        "sub_meta": "1995 STUDIO MASTER  •  HOWIE LONG & TERRY BRADSHAW",
        "accent_rgb": DT_GOLD,
        "sub_rgb": DT_TEAL,
    },
    {
        "id": "MTV_04",
        "channel": "deadstock_tapes",
        "mp4_name": "MTV_04_2000_Air_Jordan_XI_XVI_Foot_Locker_Mall_Riot_5994fps.mp4",
        "yt_thumb_name": "MTV_04_YT_Thumb_1280x720.jpg",
        "vert_cover_name": "MTV_04_Vertical_Cover_1080x1920.jpg",
        "yt_ts": 23.0,
        "yt_fy": 0.45,
        "vc_ts": 23.0,
        "tc": "TC 12:23:00:11",
        "hook": "$160 RIOT",
        "hook_rgb": VCR_YELLOW,
        "ch_tag": "DEADSTOCK TAPES  |  B-ROLL & BREDS",
        "headline": "2000 AIR JORDAN 11 STAMPEDE",
        "sub_meta": "DEC 2000  •  FOOT LOCKER MALL RIOT  •  BETACAM SP",
        "accent_rgb": DT_GOLD,
        "sub_rgb": DT_TEAL,
    },
    {
        "id": "MTV_05",
        "channel": "deadstock_tapes",
        "mp4_name": "MTV_05_1988_World_Series_As_Dodgers_and_80s_NFL_Gastineau_5994fps.mp4",
        "yt_thumb_name": "MTV_05_YT_Thumb_1280x720.jpg",
        "vert_cover_name": "MTV_05_Vertical_Cover_1080x1920.jpg",
        "yt_ts": 11.0,
        "yt_fy": 0.38,
        "vc_ts": 11.0,
        "tc": "TC 10:15:19:28",
        "hook": "1988 TUNNEL",
        "hook_rgb": VCR_YELLOW,
        "ch_tag": "DEADSTOCK TAPES  |  THE TUNNEL TAPE",
        "headline": "1988 WORLD SERIES DUGOUT",
        "sub_meta": "OCT 1988  •  DODGER STADIUM TUNNEL  •  2VUY MASTER",
        "accent_rgb": DT_GOLD,
        "sub_rgb": DT_TEAL,
    },
    # ==================== CHANNEL 2: UNAIRED CASE FILES (5 VIDEOS) ====================
    {
        "id": "UCF_01",
        "channel": "unaired_case_files",
        "mp4_name": "UCF_01_1988_Dorothea_Puente_Trial_3D_Model_Body_Bags_5994fps.mp4",
        "yt_thumb_name": "UCF_01_YT_Thumb_1280x720.jpg",
        "vert_cover_name": "UCF_01_Vertical_Cover_1080x1920.jpg",
        "yt_ts": 8.0,
        "yt_fy": 0.45,
        "vc_ts": 8.0,
        "tc": "TC 11:11:19:07",
        "hook": "7 BODIES FOUND",
        "hook_rgb": EVIDENCE_YELLOW,
        "ch_tag": "UNAIRED CASE FILES  |  CASE FILES",
        "headline": "DOROTHEA PUENTE 1426 F ST DIG",
        "sub_meta": "NOV 1988  •  1426 F STREET EXCAVATION & 3D MODEL",
        "accent_rgb": UCF_CRIMSON,
        "sub_rgb": EVIDENCE_YELLOW,
    },
    {
        "id": "UCF_02",
        "channel": "unaired_case_files",
        "mp4_name": "UCF_02_1991_Sacramento_Good_Guys_Hostage_SWAT_Raid_5994fps.mp4",
        "yt_thumb_name": "UCF_02_YT_Thumb_1280x720.jpg",
        "vert_cover_name": "UCF_02_Vertical_Cover_1080x1920.jpg",
        "yt_ts": 38.0,
        "yt_fy": 0.45,
        "vc_ts": 38.0,
        "tc": "TC 04:04:19:21",
        "hook": "41 HOSTAGES",
        "hook_rgb": EVIDENCE_YELLOW,
        "ch_tag": "UNAIRED CASE FILES  |  CASE FILES",
        "headline": "1991 GOOD GUYS HOSTAGE SIEGE",
        "sub_meta": "APR 1991  •  SACRAMENTO SWAT STANDOFF  •  LIVE FEED",
        "accent_rgb": UCF_CRIMSON,
        "sub_rgb": EVIDENCE_YELLOW,
    },
    {
        "id": "UCF_03",
        "channel": "unaired_case_files",
        "mp4_name": "UCF_03_2002_Jane_Doe_Dumpster_Forensic_Clay_Bust_5994fps.mp4",
        "yt_thumb_name": "UCF_03_YT_Thumb_1280x720.jpg",
        "vert_cover_name": "UCF_03_Vertical_Cover_1080x1920.jpg",
        "yt_ts": 12.0,
        "yt_fy": 0.42,
        "vc_ts": 12.0,
        "tc": "TC 01:19:02:14",
        "hook": "JANE DOE TAPE",
        "hook_rgb": EVIDENCE_YELLOW,
        "ch_tag": "UNAIRED CASE FILES  |  CASE FILES",
        "headline": "2002 JANE DOE FORENSIC CASE",
        "sub_meta": "2002  •  CORONER RECOVERY & FORENSIC RECONSTRUCTION",
        "accent_rgb": UCF_CRIMSON,
        "sub_rgb": EVIDENCE_YELLOW,
    },
    {
        "id": "UCF_04",
        "channel": "unaired_case_files",
        "mp4_name": "UCF_04_1999_Sacramento_Synagogue_Arson_Terror_Case_5994fps.mp4",
        "yt_thumb_name": "UCF_04_YT_Thumb_1280x720.jpg",
        "vert_cover_name": "UCF_04_Vertical_Cover_1080x1920.jpg",
        "yt_ts": 8.5,
        "yt_fy": 0.42,
        "vc_ts": 8.5,
        "tc": "TC 06:18:19:03",
        "hook": "3 ARSON FIRES",
        "hook_rgb": EVIDENCE_YELLOW,
        "ch_tag": "UNAIRED CASE FILES  |  CASE FILES",
        "headline": "1999 SYNAGOGUE ARSON WAVE",
        "sub_meta": "JUNE 1999  •  ATF & FIRE RESPONSE  •  UNEDITED TAPE",
        "accent_rgb": UCF_CRIMSON,
        "sub_rgb": EVIDENCE_YELLOW,
    },
    {
        "id": "UCF_05",
        "channel": "unaired_case_files",
        "mp4_name": "UCF_05_California_Megafire_Carr_Inferno_DC10_Drop_Paradise_Drone_5994fps.mp4",
        "yt_thumb_name": "UCF_05_YT_Thumb_1280x720.jpg",
        "vert_cover_name": "UCF_05_Vertical_Cover_1080x1920.jpg",
        "yt_ts": 28.5,
        "yt_fy": 0.48,
        "vc_ts": 28.5,
        "tc": "TC 07:28:18:10",
        "hook": "DC-10 DROP",
        "hook_rgb": EVIDENCE_YELLOW,
        "ch_tag": "UNAIRED CASE FILES  |  CASE FILES",
        "headline": "CALIFORNIA MEGAFIRE VAULT",
        "sub_meta": "CARR FIRESTORM  •  DC-10 DROP  •  2.7K PARADISE DRONE",
        "accent_rgb": UCF_CRIMSON,
        "sub_rgb": EVIDENCE_YELLOW,
    },
]

WAVE1_PACKAGING_BY_ID = {item["id"]: item for item in WAVE1_PACKAGING}


def get_font(name, size):
    """Load canonical Windows broadcast fonts with Linux TrueType fallbacks."""
    candidates = {
        "impact": [
            r"C:\Windows\Fonts\impact.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ],
        "black": [
            r"C:\Windows\Fonts\ariblk.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ],
        "bold": [
            r"C:\Windows\Fonts\arialbd.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ],
        "regular": [
            r"C:\Windows\Fonts\arial.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ],
        "mono": [
            r"C:\Windows\Fonts\consolab.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        ],
        "lucida": [
            r"C:\Windows\Fonts\lucon.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        ],
    }
    for path_str in candidates.get(name, candidates["bold"]):
        if pathlib.Path(path_str).exists():
            return ImageFont.truetype(path_str, size)
    for path_str in candidates["bold"]:
        if pathlib.Path(path_str).exists():
            return ImageFont.truetype(path_str, size)
    return ImageFont.load_default()


def extract_natural_4x3_frame(mp4_path, ts_sec, tmp_dir=None, ffmpeg_bin=None):
    """
    Extracts the 100% authentic, native-gamma 4:3 broadcast frame (1080x810)
    from a 59.94fps master MP4 at ts_sec with ZERO artificial contrast/skin-smoothing.
    """
    mp4_path = pathlib.Path(mp4_path)
    ffmpeg_exec = ffmpeg_bin or shutil.which("ffmpeg") or r"C:\ProgramData\chocolatey\bin\ffmpeg.exe"
    scratch = pathlib.Path(tmp_dir) if tmp_dir is not None else pathlib.Path(tempfile.gettempdir())
    scratch.mkdir(parents=True, exist_ok=True)
    tmp_jpg = scratch / f"_tmp_nat43_{mp4_path.stem}_{ts_sec:.2f}.jpg"
    cmd = [
        ffmpeg_exec, "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{ts_sec:.2f}", "-i", str(mp4_path),
        "-vf", "crop=1080:810:0:420",
        "-frames:v", "1", "-q:v", "2",
        str(tmp_jpg),
    ]
    subprocess.run(cmd, check=True)
    with Image.open(tmp_jpg) as raw_im:
        im = raw_im.convert("RGB")
    tmp_jpg.unlink(missing_ok=True)
    return im


def extract_natural_full_frame_16x9(mp4_path, ts_sec, focus_y=0.38, tmp_dir=None, ffmpeg_bin=None):
    """
    Extracts a single 100% authentic, native-gamma 4:3 broadcast still (1080x810)
    from a 59.94fps master MP4 at ts_sec, and crops cleanly to 16:9 (1280x720)
    with ZERO artificial contrast/saturation/skin-smoothing filters.
    """
    im = extract_natural_4x3_frame(mp4_path, ts_sec, tmp_dir=tmp_dir, ffmpeg_bin=ffmpeg_bin)
    src_w, src_h = im.size
    target_h = 608
    y0 = int((src_h - target_h) * focus_y)
    y0 = max(0, min(src_h - target_h, y0))
    cropped = im.crop((0, y0, src_w, y0 + target_h))
    return cropped.resize((1280, 720), Image.Resampling.LANCZOS)


def apply_vcr_osd_and_corner_hook(canvas, tc_str, hook_text, hook_rgb=VCR_YELLOW, sub_mode="PLAY"):
    """
    Applies the authentic 90s Betacam SP / VCR On-Screen Display (OSD) graphics:
    - Top-left: 'PLAY ▶' + valid SMPTE 'TC ...' in crisp white VCR monospace font with hard black OSD shadow
      plus a smooth 2D top-left corner cushion for 100% contrast over bright backgrounds.
    - Bottom-left: 2-3 word max condensed block hook ('UNAIRED 1989', '$160 RIOT', 'OFF THE AIR')
      in classic broadcast yellow (#FFE400) with hard black stroke & drop shadow.
    - Zero split-screen lines, zero face boxes, and 100% unobstructed subject & bottom-right corner.
    """
    W, H = canvas.size
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)

    # Smooth 2D top-left corner cushion for OSD contrast on bright frames (UCF_01, UCF_03)
    for y in range(235):
        ty = 1.0 - (y / 235.0)
        for x in range(600):
            tx = 1.0 - (x / 600.0)
            a = int(158 * ((tx * ty) ** 1.35))
            if a > 0:
                odraw.point((x, y), fill=(0, 0, 0, a))

    # Full-width smooth bottom gradient (only bottom 215px)
    for y in range(505, H):
        ty = (y - 505) / (H - 505)
        alpha = int(160 * (ty ** 1.45))
        odraw.line([(0, y), (W, y)], fill=(4, 6, 8, alpha))

    base = Image.alpha_composite(canvas.convert("RGBA"), overlay)
    draw = ImageDraw.Draw(base)

    # 1. Top-Left VCR / Betacam OSD ('PLAY ▶' + 'TC ...')
    f_osd = get_font("lucida", 44)
    osd_x, osd_y = 52, 42

    for dx, dy in [(4, 4), (3, 3), (-2, -2), (2, -2), (-2, 2), (0, 3), (3, 0)]:
        draw.text((osd_x + dx, osd_y + dy), sub_mode, fill=(0, 0, 0, 245), font=f_osd)
    draw.text((osd_x, osd_y), sub_mode, fill=(248, 248, 248, 255), font=f_osd)

    bbox_play = draw.textbbox((osd_x, osd_y), sub_mode, font=f_osd)
    tri_x = bbox_play[2] + 22
    tri_y = osd_y + 6
    tri_pts_shadow = [(tri_x + 4, tri_y + 4), (tri_x + 4, tri_y + 36), (tri_x + 32, tri_y + 20)]
    tri_pts = [(tri_x, tri_y), (tri_x, tri_y + 32), (tri_x + 28, tri_y + 16)]
    draw.polygon(tri_pts_shadow, fill=(0, 0, 0, 245))
    draw.polygon(tri_pts, fill=(248, 248, 248, 255))

    tc_y = osd_y + 56
    for dx, dy in [(4, 4), (3, 3), (-2, -2), (2, -2), (-2, 2), (0, 3), (3, 0)]:
        draw.text((osd_x + dx, tc_y + dy), tc_str, fill=(0, 0, 0, 245), font=f_osd)
    draw.text((osd_x, tc_y), tc_str, fill=(248, 248, 248, 255), font=f_osd)

    # 2. Bottom-Left 2-3 Word Condensed Block Hook ('UNAIRED 1989', '$160 RIOT', etc.)
    f_hook = get_font("impact", HOOK_FONT_SIZE)
    hx, hy = HOOK_POS
    sx, sy = HOOK_SHADOW_OFFSET

    draw.text(
        (hx + sx, hy + sy),
        hook_text,
        fill=(0, 0, 0, 255),
        font=f_hook,
        stroke_width=HOOK_SHADOW_STROKE_WIDTH,
        stroke_fill=(0, 0, 0, 255),
    )
    draw.text(
        (hx, hy),
        hook_text,
        fill=hook_rgb + (255,),
        font=f_hook,
        stroke_width=HOOK_FG_STROKE_WIDTH,
        stroke_fill=(0, 0, 0, 255),
    )

    return base.convert("RGB")


def build_vertical_cover_1080x1920(
    mp4_path,
    ts_sec,
    channel_tag,
    headline,
    sub_meta,
    tc_str,
    hook_text,
    accent_rgb,
    hook_rgb,
    sub_rgb,
    tmp_dir=None,
    ffmpeg_bin=None,
):
    """
    Builds a clean 1080x1920 Vertical Cover for YouTube Shorts / TikTok / Reels:
    - ZERO artificial face-tracking boxes or labels over faces/bodies.
    - Fast-blurred darkened archival background canvas (1080x1920).
    - Top archival header block (y=150..392) with spine accent bar, series tag, headline, and tape metadata.
    - Full 4:3 native broadcast frame (1080x810 at y=430..1240) with crisp top-left VCR OSD ('PLAY ▶ / TC ...').
    - Bottom condensed Impact hook ('UNAIRED 1989', '7 BODIES FOUND') in #FFE400 above the Shorts UI zone.
    """
    W, H = 1080, 1920
    frame_4x3 = extract_natural_4x3_frame(mp4_path, ts_sec, tmp_dir=tmp_dir, ffmpeg_bin=ffmpeg_bin)

    # Fast downscale-blur-upscale background canvas
    bg_small = frame_4x3.resize((270, 480), Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(radius=10))
    bg_full = bg_small.resize((W, H), Image.Resampling.BICUBIC)
    dark_scrim = Image.new("RGBA", (W, H), (8, 10, 14, 210))
    canvas = Image.alpha_composite(bg_full.convert("RGBA"), dark_scrim)
    draw = ImageDraw.Draw(canvas)

    # Top Header Card (y=150..392)
    draw.rounded_rectangle([38, 150, W - 38, 392], radius=12, fill=(10, 12, 16, 232))
    draw.rectangle([38, 150, 52, 392], fill=accent_rgb + (255,))

    f_tag = get_font("bold", 29)
    f_head = get_font("black", 46)
    f_meta = get_font("bold", 25)

    draw.text((76, 174), channel_tag, fill=accent_rgb + (255,), font=f_tag)
    draw.text((76, 226), headline, fill=(248, 248, 248, 255), font=f_head)
    draw.text((76, 326), sub_meta, fill=sub_rgb + (255,), font=f_meta)

    # Center 4:3 Broadcast Master Still (1080x810 at y=430..1240) with top-left VCR OSD
    vy0 = 430
    vy1 = vy0 + 810

    # Add smooth top-left OSD cushion on the 4:3 frame
    frame_rgba = frame_4x3.convert("RGBA")
    f_overlay = Image.new("RGBA", (1080, 810), (0, 0, 0, 0))
    f_odraw = ImageDraw.Draw(f_overlay)
    for y in range(210):
        ty = 1.0 - (y / 210.0)
        for x in range(520):
            tx = 1.0 - (x / 520.0)
            a = int(155 * ((tx * ty) ** 1.35))
            if a > 0:
                f_odraw.point((x, y), fill=(0, 0, 0, a))
    frame_rgba = Image.alpha_composite(frame_rgba, f_overlay)
    f_draw = ImageDraw.Draw(frame_rgba)

    f_osd = get_font("lucida", 38)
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
    for dx, dy in [(3, 3), (-2, -2), (2, -2), (-2, 2), (0, 3)]:
        f_draw.text((ox + dx, tcy + dy), tc_str, fill=(0, 0, 0, 245), font=f_osd)
    f_draw.text((ox, tcy), tc_str, fill=(248, 248, 248, 255), font=f_osd)

    canvas.paste(frame_rgba, (0, vy0))
    draw.line([(0, vy0 - 2), (W, vy0 - 2)], fill=accent_rgb + (255,), width=4)
    draw.line([(0, vy1 + 2), (W, vy1 + 2)], fill=accent_rgb + (255,), width=4)

    # Technical Spec Strip directly below 4:3 frame (y=1266..1320)
    draw.rounded_rectangle([38, 1266, W - 38, 1320], radius=8, fill=(8, 10, 12, 230))
    f_spec = get_font("mono", 24)
    draw.text((64, 1279), "59.94 FPS OPTICAL DEINTERLACE   |   ORIGINAL BROADCAST MASTER", fill=accent_rgb + (255,), font=f_spec)

    # Bottom Hook Zone (y=1385..1545) — centered condensed Impact hook in #FFE400
    f_hook = get_font("impact", 112)
    bbox_h = draw.textbbox((0, 0), hook_text, font=f_hook)
    hw = bbox_h[2] - bbox_h[0]
    hx = (W - hw) // 2
    hy = 1385

    draw.text(
        (hx + 8, hy + 8),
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

    return canvas.convert("RGB")


def build_ucf_logo_v1_combined(v2_path=None, out_path=None):
    """
    Composes the canonical 1024x1024 combined Viewfinder + Redacted 'U' logo
    at Modern2026_UnairedCaseFiles_Logo_V1_Viewfinder.png from V2_RedactedU.png.
    """
    W, H = 1024, 1024
    src_v2 = pathlib.Path(v2_path) if v2_path is not None else (ART_DIR / "Modern2026_UnairedCaseFiles_Logo_V2_RedactedU.png")
    dest_v1 = pathlib.Path(out_path) if out_path is not None else (ART_DIR / "Modern2026_UnairedCaseFiles_Logo_V1_Viewfinder.png")

    if not src_v2.exists():
        raise FileNotFoundError(f"Missing Redacted U source logo required for combined V1 logo: {src_v2}")

    with Image.open(src_v2).convert("RGBA") as v2_im:
        bg_px = v2_im.getpixel((0, 0))
        base = Image.new("RGBA", (W, H), bg_px)
        # Scale Redacted U slightly to 820x820 centered so viewfinder corners frame it cleanly
        u_scaled = v2_im.resize((820, 820), Image.Resampling.LANCZOS)
        base.paste(u_scaled, (102, 102))

    draw = ImageDraw.Draw(base)
    bone = (244, 242, 236, 255)
    crimson = (239, 68, 68, 255)

    # Architectural Viewfinder Corner Brackets around the Redacted U
    m = 158
    arm = 112
    thick = 24
    # Top-Left
    draw.rectangle([m, m, m + arm, m + thick], fill=bone)
    draw.rectangle([m, m, m + thick, m + arm], fill=bone)
    # Top-Right
    draw.rectangle([W - m - arm, m, W - m, m + thick], fill=crimson)
    draw.rectangle([W - m - thick, m, W - m, m + arm], fill=crimson)
    # Bottom-Left
    draw.rectangle([m, H - m - thick, m + arm, H - m], fill=bone)
    draw.rectangle([m, H - m - arm, m + thick, H - m], fill=bone)
    # Bottom-Right
    draw.rectangle([W - m - arm, H - m - thick, W - m, H - m], fill=bone)
    draw.rectangle([W - m - thick, H - m - arm, W - m, H - m], fill=bone)

    dest_v1.parent.mkdir(parents=True, exist_ok=True)
    base.convert("RGB").save(dest_v1, quality=95)
    return dest_v1
