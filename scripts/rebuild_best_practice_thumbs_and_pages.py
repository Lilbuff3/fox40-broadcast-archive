import pathlib
import shutil
from PIL import Image, ImageDraw, ImageFilter

try:
    from wave1_packaging import (
        WAVE1_PACKAGING,
        WAVE1_PACKAGING_BY_ID,
        apply_vcr_osd_and_corner_hook,
        build_ucf_logo_v1_combined,
        build_vertical_cover_1080x1920,
        extract_natural_4x3_frame,
        extract_natural_full_frame_16x9,
        get_font,
    )
except ImportError:
    from scripts.wave1_packaging import (
        WAVE1_PACKAGING,
        WAVE1_PACKAGING_BY_ID,
        apply_vcr_osd_and_corner_hook,
        build_ucf_logo_v1_combined,
        build_vertical_cover_1080x1920,
        extract_natural_4x3_frame,
        extract_natural_full_frame_16x9,
        get_font,
    )

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT_ROOT = pathlib.Path(r"C:\Users\adam\AppData\Local\Temp\fox40_launch_wave1_build\ready_to_post")
MTV_DIR = OUT_ROOT / "01_Master_Tape_Vault_Launch"
UCF_DIR = OUT_ROOT / "02_Unaired_Case_Files_Launch"
ART_DIR = REPO_ROOT / "assets" / "branding"
MOCKUP_DIR = REPO_ROOT / "assets" / "mockups"
THUMB_DT_DIR = REPO_ROOT / "assets" / "thumbnails" / "deadstock_tapes"
THUMB_UCF_DIR = REPO_ROOT / "assets" / "thumbnails" / "unaired_case_files"

for _d in (ART_DIR, MOCKUP_DIR, THUMB_DT_DIR, THUMB_UCF_DIR):
    _d.mkdir(parents=True, exist_ok=True)


def build_all_10_thumbs_and_vertical_covers():
    for it in WAVE1_PACKAGING:
        out_dir = MTV_DIR if it["channel"] == "deadstock_tapes" else UCF_DIR
        mp4_path = out_dir / it["mp4_name"]
        yt_out = out_dir / it["yt_thumb_name"]
        vc_out = out_dir / it["vert_cover_name"]

        # 1. Horizontal 1280x720 YouTube Thumbnail
        frame_16x9 = extract_natural_full_frame_16x9(
            mp4_path, it["yt_ts"], focus_y=it["yt_fy"], tmp_dir=OUT_ROOT
        )
        thumb = apply_vcr_osd_and_corner_hook(frame_16x9, it["tc"], it["hook"], hook_rgb=it["hook_rgb"])
        thumb.save(yt_out, quality=95)

        # 2. Vertical 1080x1920 Cover (Clean 4:3 frame, zero face boxes)
        vc = build_vertical_cover_1080x1920(
            mp4_path,
            it["vc_ts"],
            it["ch_tag"],
            it["headline"],
            it["sub_meta"],
            it["tc"],
            it["hook"],
            it["accent_rgb"],
            it["hook_rgb"],
            it["sub_rgb"],
            tmp_dir=OUT_ROOT,
        )
        vc.save(vc_out, quality=95)

        dest_dir = THUMB_DT_DIR if it["channel"] == "deadstock_tapes" else THUMB_UCF_DIR
        shutil.copy2(yt_out, dest_dir / yt_out.name)
        shutil.copy2(vc_out, dest_dir / vc_out.name)


def upgrade_channel_logos():
    """
    1. Upgrades Modern2026_UnairedCaseFiles_Logo_V1_Viewfinder.png to combine the iconic
       Redacted 'U' monogram (V2_RedactedU) with architectural viewfinder corner ticks,
       so it reads unmistakably at both 84px desktop and 46px Shorts sizes.
    2. Refines DeadstockTapes_Avatar_MobileZoom_1024x1024.png with a clean circular frame
       mask so the outer half-cropped letters ('DEADSTOCK'/'TAPES') are cleanly framed out.
    """
    # --- 1. Unaired Case Files Combined Viewfinder + Redacted U Logo (1024x1024) ---
    v2_path = ART_DIR / "Modern2026_UnairedCaseFiles_Logo_V2_RedactedU.png"
    v1_path = ART_DIR / "Modern2026_UnairedCaseFiles_Logo_V1_Viewfinder.png"

    if v2_path.exists():
        build_ucf_logo_v1_combined(v2_path=v2_path, out_path=v1_path)

    # --- 2. Deadstock Tapes MobileZoom Avatar clean ring mask (zero half-chopped letters) ---
    src_crest = ART_DIR / "DeadstockTapes_Crest_Source_OneWord.jpg"
    av_one = ART_DIR / "DeadstockTapes_Avatar_OneWord_1024x1024.png"
    av_zoom = ART_DIR / "DeadstockTapes_Avatar_MobileZoom_1024x1024.png"

    if src_crest.exists():
        with Image.open(src_crest).convert("RGB") as cim:
            # Native Lanczos scaling only (zero artificial sharpening filters)
            cim_native = cim.resize((1024, 1024), Image.Resampling.LANCZOS)
            cim_native.save(av_one, quality=95)

            # For MobileZoom: crop tight on character + sneaker + Betacam, then mask out the outer
            # half-cut letters with a clean dark/teal double-ring border!
            cw, ch = cim.size
            crop_box = (int(cw * 0.11), int(ch * 0.13), int(cw * 0.89), int(ch * 0.91))
            zoomed = cim.crop(crop_box).resize((1024, 1024), Image.Resampling.LANCZOS)

            # Create circular mask that hides the outer half-sliced letter ring outside r=452
            z_canvas = Image.new("RGB", (1024, 1024), (10, 13, 16))
            mask_inner = Image.new("L", (1024, 1024), 0)
            ImageDraw.Draw(mask_inner).ellipse([60, 60, 964, 964], fill=255)
            z_canvas.paste(zoomed, (0, 0), mask_inner)

            z_draw = ImageDraw.Draw(z_canvas)
            z_draw.ellipse([48, 48, 976, 976], outline=(122, 168, 159), width=16)
            z_draw.ellipse([64, 64, 960, 960], outline=(226, 180, 85), width=6)
            z_canvas.save(av_zoom, quality=95)


def build_no_redundancy_banners():
    """
    Builds both 2560x1440 YouTube Banners WITHOUT repeating the circular avatar on the left:
    - Uses a directional horizontal gradient scrim over the archival still (dark behind left text,
      brighter on the right so the 1989 Bulls/Kings arena and ATF crime scene are visibly recognizable).
    - Adds balanced right-side Betacam/U-Matic deck status readouts at both top-right and bottom-right
      inside the viewfinder brackets.
    """
    W, H = 2560, 1440
    TEAL = (122, 168, 159)
    CREAM = (234, 224, 200)
    ORANGE = (223, 108, 57)
    GOLD = (226, 180, 85)
    CRIMSON = (239, 68, 68)

    f_title = get_font("black", 96)
    f_sub = get_font("bold", 31)
    f_osd = get_font("lucida", 26)
    f_tag = get_font("mono", 24)
    f_spec = get_font("mono", 21)

    def make_directional_scrim():
        scrim = Image.new("RGBA", (W, H), (10, 12, 15, 226))
        sdraw = ImageDraw.Draw(scrim)
        for x in range(W):
            # Keep left/far-left dark (alpha ~220) behind text, open up right half (x=1250..2150) to alpha ~155
            if 1150 <= x <= 2250:
                t = 1.0 - abs(x - 1750) / 600.0
                t = max(0.0, min(1.0, t))
                alpha = int(222 - 68 * t)
            else:
                alpha = 222
            sdraw.line([(x, 0), (x, H)], fill=(10, 12, 15, alpha))
        return scrim

    dir_scrim = make_directional_scrim()

    # --- 1. DEADSTOCK TAPES BANNER ---
    court_bg = extract_natural_full_frame_16x9(
        MTV_DIR / "MTV_01_1989_Michael_Jordan_Uncut_Practice_5994fps.mp4", 22.4, focus_y=0.4
    ).resize((2560, 1440), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(radius=4))

    b1 = Image.alpha_composite(court_bg.convert("RGBA"), dir_scrim).convert("RGB")
    d1 = ImageDraw.Draw(b1)

    for y in range(0, H, 6):
        d1.line([(0, y), (W, y)], fill=(8, 10, 13), width=2)

    bx0, by0, bx1, by1 = 440, 582, 2120, 858
    blen = 36
    for cx, cy, sx, sy in [(bx0, by0, 1, 1), (bx1, by0, -1, 1), (bx0, by1, 1, -1), (bx1, by1, -1, -1)]:
        d1.line([(cx, cy), (cx + sx * blen, cy)], fill=TEAL, width=4)
        d1.line([(cx, cy), (cx, cy + sy * blen)], fill=TEAL, width=4)

    d1.rectangle([485, 602, 501, 838], fill=TEAL)
    d1.rectangle([509, 602, 519, 838], fill=ORANGE)

    # Top-right VCR OSD readout inside banner
    d1.text((1685, 596), "PLAY     SP 59.94Hz", fill=CREAM, font=f_osd)
    d1.polygon([(1765, 598), (1765, 620), (1785, 609)], fill=CREAM)
    d1.text((1685, 630), WAVE1_PACKAGING_BY_ID["MTV_01"]["tc"], fill=TEAL, font=f_osd)

    # Bottom-right deck technical readout to balance composition
    d1.rounded_rectangle([1685, 796, 2088, 836], radius=6, fill=(12, 16, 20))
    d1.text((1702, 804), "2VUY MASTER • BETACAM SP", fill=TEAL, font=f_spec)

    # Top pill badge
    d1.rounded_rectangle([550, 594, 1310, 640], radius=8, fill=ORANGE)
    d1.text((572, 603), "UNCUT 60FPS BROADCAST VAULT  •  1975–2005", fill=(12, 12, 12), font=f_tag)

    # Giant 1-word 'DEADSTOCK TAPES' headline
    d1.text((555, 648), "DEADSTOCK TAPES", fill=(35, 52, 48), font=f_title)
    d1.text((548, 642), "DEADSTOCK TAPES", fill=CREAM, font=f_title, stroke_width=2, stroke_fill=TEAL)

    # Sub-series franchises bar
    d1.text((552, 760), "B-ROLL & BREDS   •   THE TUNNEL TAPE   •   THE RAW FEED", fill=TEAL, font=f_sub)
    d1.text((552, 806), "UNSEEN NBA, NFL & SNEAKER GRAILS PRESERVED FROM ORIGINAL STUDIO REELS", fill=GOLD, font=f_tag)

    b1_path = ART_DIR / "DeadstockTapes_YouTube_Banner.png"
    b1.save(b1_path, quality=95)

    # --- 2. UNAIRED CASE FILES BANNER ---
    crime_bg = extract_natural_full_frame_16x9(
        UCF_DIR / "UCF_04_1999_Sacramento_Synagogue_Arson_Terror_Case_5994fps.mp4", 24.0, focus_y=0.4
    ).resize((2560, 1440), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(radius=4))
    b2 = Image.alpha_composite(crime_bg.convert("RGBA"), dir_scrim).convert("RGB")
    d2 = ImageDraw.Draw(b2)

    for y in range(0, H, 6):
        d2.line([(0, y), (W, y)], fill=(8, 9, 12), width=2)

    for cx, cy, sx, sy in [(bx0, by0, 1, 1), (bx1, by0, -1, 1), (bx0, by1, 1, -1), (bx1, by1, -1, -1)]:
        d2.line([(cx, cy), (cx + sx * blen, cy)], fill=CRIMSON, width=4)
        d2.line([(cx, cy), (cx, cy + sy * blen)], fill=CRIMSON, width=4)

    d2.rectangle([485, 602, 501, 838], fill=CRIMSON)
    d2.rectangle([509, 602, 519, 838], fill=(240, 240, 240))

    d2.text((1685, 596), "REC     EVIDENCE REEL", fill=CRIMSON, font=f_osd)
    d2.ellipse([1747, 600, 1765, 618], fill=CRIMSON)
    d2.text((1685, 630), WAVE1_PACKAGING_BY_ID["UCF_01"]["tc"], fill=(220, 220, 220), font=f_osd)

    d2.rounded_rectangle([1685, 796, 2088, 836], radius=6, fill=(16, 12, 14))
    d2.text((1702, 804), "U-MATIC / BETACAM ARCHIVE", fill=(220, 220, 225), font=f_spec)

    d2.rounded_rectangle([550, 594, 1320, 640], radius=8, fill=CRIMSON)
    d2.text((572, 603), "DECLASSIFIED BROADCAST EVIDENCE  •  TRUE 60FPS", fill=(255, 255, 255), font=f_tag)

    d2.text((555, 648), "UNAIRED CASE FILES", fill=(50, 15, 15), font=f_title)
    d2.text((548, 642), "UNAIRED CASE FILES", fill=(245, 245, 247), font=f_title)

    d2.text((552, 760), "TRUE CRIME TRIALS   •   SWAT STANDOFFS   •   COLD CASES   •   MEGAFIRES", fill=(210, 214, 220), font=f_sub)
    d2.text((552, 806), "ORIGINAL UNEDITED CRIME-SCENE, COURTROOM & AERIAL MASTER TAPES", fill=CRIMSON, font=f_tag)

    b2_path = ART_DIR / "Modern2026_UnairedCaseFiles_YouTube_Banner.png"
    b2.save(b2_path, quality=95)
    return b1_path, b2_path


def render_channel_page(
    banner_path,
    avatar_path,
    channel_name,
    handle,
    sub_line,
    bio_line,
    accent_rgb,
    title_rgb,
    thumbs_info,
    vertical_covers_info,
    out_path,
    zoom_avatar_path=None,
):
    PW, PH = 1920, 1380
    page = Image.new("RGB", (PW, PH), (15, 15, 15))
    pdraw = ImageDraw.Draw(page)

    with Image.open(banner_path) as bim:
        b_crop = bim.crop((400, 565, 2160, 875))
        mask_b = Image.new("L", (1760, 310), 0)
        ImageDraw.Draw(mask_b).rounded_rectangle([0, 0, 1759, 309], radius=24, fill=255)
        page.paste(b_crop, (80, 30), mask_b)

    with Image.open(avatar_path) as av_im:
        av_160 = av_im.resize((160, 160), Image.Resampling.LANCZOS)
        mask_av = Image.new("L", (160, 160), 0)
        ImageDraw.Draw(mask_av).ellipse([0, 0, 159, 159], fill=255)
        page.paste(av_160, (110, 370), mask_av)
        pdraw.ellipse([108, 368, 272, 532], outline=accent_rgb, width=3)

    f_ch = get_font("black", 42)
    f_meta = get_font("regular", 22)
    f_btn = get_font("bold", 22)
    f_tab = get_font("bold", 24)
    f_vid_t = get_font("bold", 20)
    f_vid_m = get_font("regular", 18)
    f_dur = get_font("bold", 17)

    pdraw.text((305, 375), channel_name, fill=title_rgb, font=f_ch)
    pdraw.text((305, 432), f"{handle}  •  {sub_line}", fill=accent_rgb, font=f_meta)
    pdraw.text((305, 466), bio_line, fill=(180, 180, 180), font=f_meta)

    pdraw.rounded_rectangle([305, 505, 465, 553], radius=24, fill=title_rgb)
    pdraw.text((335, 517), "Subscribe", fill=(15, 15, 15), font=f_btn)

    tabs = ["Home", "Videos", "Shorts", "Playlists"]
    tx = 110
    for i, tb in enumerate(tabs):
        col = title_rgb if i == 0 else (160, 160, 160)
        pdraw.text((tx, 585), tb, fill=col, font=f_tab)
        if i == 0:
            pdraw.rectangle([tx, 622, tx + 70, 626], fill=accent_rgb)
        tx += 140
    pdraw.line([(80, 627), (1840, 627)], fill=(45, 45, 45), width=2)

    card_w, card_h = 540, 304
    positions = [(80, 660), (650, 660), (1220, 660), (80, 1015), (650, 1015)]

    for idx, (t_path, v_title, v_views, v_dur) in enumerate(thumbs_info):
        px, py = positions[idx]
        with Image.open(t_path) as tim:
            t_resized = tim.resize((card_w, card_h), Image.Resampling.LANCZOS)
            mask_t = Image.new("L", (card_w, card_h), 0)
            ImageDraw.Draw(mask_t).rounded_rectangle([0, 0, card_w - 1, card_h - 1], radius=16, fill=255)
            page.paste(t_resized, (px, py), mask_t)
        bx0, by0 = px + card_w - 68, py + card_h - 36
        pdraw.rounded_rectangle([bx0, by0, px + card_w - 10, py + card_h - 10], radius=6, fill=(10, 10, 10))
        pdraw.text((bx0 + 10, by0 + 4), v_dur, fill=(255, 255, 255), font=f_dur)
        pdraw.text((px + 4, py + card_h + 10), v_title, fill=title_rgb, font=f_vid_t)
        pdraw.text((px + 4, py + card_h + 36), f"{v_views}  •  Uncut 60fps Master", fill=(160, 160, 160), font=f_vid_m)

    # 6th slot: Upgraded Shorts Vertical Covers + Avatar Preview Card
    cx, cy = 1220, 1015
    pdraw.rounded_rectangle([cx, cy, cx + card_w, cy + card_h], radius=16, fill=(20, 24, 28), outline=accent_rgb, width=3)
    pdraw.text((cx + 20, cy + 14), "SHORTS 9:16 COVERS + AVATAR SCALE:", fill=title_rgb, font=f_vid_t)

    # Render 3 mini 9:16 Vertical Covers on the left side of the 6th card (zero face boxes!)
    vc_w, vc_h = 108, 192
    for vi, vc_p in enumerate(vertical_covers_info[:3]):
        vx = cx + 20 + vi * 118
        vy = cy + 48
        with Image.open(vc_p) as vim:
            v_res = vim.resize((vc_w, vc_h), Image.Resampling.LANCZOS)
            m_v = Image.new("L", (vc_w, vc_h), 0)
            ImageDraw.Draw(m_v).rounded_rectangle([0, 0, vc_w - 1, vc_h - 1], radius=8, fill=255)
            page.paste(v_res, (vx, vy), m_v)
            pdraw.rounded_rectangle([vx, vy, vx + vc_w, vy + vc_h], radius=8, outline=accent_rgb, width=1)

    # Right column of 6th card: Avatar at 84px & 46px Shorts scale
    ax = cx + 378
    pdraw.text((ax, cy + 48), "Avatar @84/46px", fill=accent_rgb, font=f_vid_m)
    with Image.open(avatar_path) as av_full:
        for sz, ox, oy in [(84, ax + 4, cy + 80), (46, ax + 98, cy + 98)]:
            a_sz = av_full.resize((sz, sz), Image.Resampling.LANCZOS)
            m_sz = Image.new("L", (sz, sz), 0)
            ImageDraw.Draw(m_sz).ellipse([0, 0, sz - 1, sz - 1], fill=255)
            page.paste(a_sz, (ox, oy), m_sz)
            pdraw.ellipse([ox - 2, oy - 2, ox + sz + 2, oy + sz + 2], outline=accent_rgb, width=2)

    if zoom_avatar_path and zoom_avatar_path.exists():
        with Image.open(zoom_avatar_path) as av_zm:
            for sz, ox, oy in [(56, ax + 12, cy + 178), (42, ax + 82, cy + 185)]:
                a_sz = av_zm.resize((sz, sz), Image.Resampling.LANCZOS)
                m_sz = Image.new("L", (sz, sz), 0)
                ImageDraw.Draw(m_sz).ellipse([0, 0, sz - 1, sz - 1], fill=255)
                page.paste(a_sz, (ox, oy), m_sz)
                pdraw.ellipse([ox - 2, oy - 2, ox + sz + 2, oy + sz + 2], outline=(226, 180, 85), width=2)

    pdraw.text((cx + 20, cy + 250), "[+] 1080x1920 Shorts covers rebuilt (0% face boxes)", fill=(210, 220, 215), font=f_vid_m)
    pdraw.text((cx + 20, cy + 274), "[+] Valid SMPTE timecodes + lifted banner backdrop", fill=(210, 220, 215), font=f_vid_m)

    page.save(out_path, quality=95)


if __name__ == "__main__":
    print("1. Upgrading Channel Logos & Avatars...", flush=True)
    upgrade_channel_logos()

    print("2. Building all 10 Full-Frame 16:9 Thumbnails & 10 Clean 9:16 Vertical Covers...", flush=True)
    build_all_10_thumbs_and_vertical_covers()

    print("3. Building no-redundancy YouTube Banners with lifted right-side backdrop...", flush=True)
    b_dt, b_ucf = build_no_redundancy_banners()

    print("4. Rendering Full YouTube Channel Page Mockups...", flush=True)
    dt_thumbs = [
        (MTV_DIR / "MTV_01_YT_Thumb_1280x720.jpg", "1989 Michael Jordan Uncut Practice | B-Roll & Breds", "1989 2vuy Master", "3:18"),
        (MTV_DIR / "MTV_02_YT_Thumb_1280x720.jpg", "2002 WCF Kobe & Shaq Locker Room | The Tunnel Tape", "2002 Betacam SP", "4:12"),
        (MTV_DIR / "MTV_03_YT_Thumb_1280x720.jpg", "1990s Terry Bradshaw Studio Blooper | The Raw Feed", "1995 Studio Master", "2:54"),
        (MTV_DIR / "MTV_04_YT_Thumb_1280x720.jpg", "2000 Air Jordan 11 Mall Stampede | B-Roll & Breds", "Foot Locker Tape", "3:40"),
        (MTV_DIR / "MTV_05_YT_Thumb_1280x720.jpg", "1988 World Series Dodgers Dugout | The Tunnel Tape", "Dodger Stadium", "4:05"),
    ]
    dt_vcs = [
        MTV_DIR / "MTV_01_Vertical_Cover_1080x1920.jpg",
        MTV_DIR / "MTV_02_Vertical_Cover_1080x1920.jpg",
        MTV_DIR / "MTV_04_Vertical_Cover_1080x1920.jpg",
    ]
    render_channel_page(
        b_dt,
        ART_DIR / "DeadstockTapes_Avatar_OneWord_1024x1024.png",
        "Deadstock Tapes",
        "@DeadstockTapes",
        "B-Roll & Breds  •  The Tunnel Tape  •  The Raw Feed",
        "Uncut 1970s–2000s hoops, sneaker heat & raw broadcast master tapes in true 60fps.",
        (122, 168, 159),
        (234, 224, 200),
        dt_thumbs,
        dt_vcs,
        MOCKUP_DIR / "YouTube_Page_Mockup_DeadstockTapes.png",
        zoom_avatar_path=ART_DIR / "DeadstockTapes_Avatar_MobileZoom_1024x1024.png",
    )

    ucf_thumbs = [
        (UCF_DIR / "UCF_01_YT_Thumb_1280x720.jpg", "Dorothea Puente 1426 F St Dig | Case Files", "7-Reel Archive", "4:22"),
        (UCF_DIR / "UCF_02_YT_Thumb_1280x720.jpg", "1991 Good Guys Hostage Siege SWAT | Case Files", "Nighttime Master", "3:48"),
        (UCF_DIR / "UCF_03_YT_Thumb_1280x720.jpg", "2002 Jane Doe Border Operation | Case Files", "Uncompressed 2vuy", "3:15"),
        (UCF_DIR / "UCF_04_YT_Thumb_1280x720.jpg", "1999 Synagogue Arson Wave Standoff | Case Files", "June 1999 Master", "3:34"),
        (UCF_DIR / "UCF_05_YT_Thumb_1280x720.jpg", "2018 Camp Fire Paradise Drone Flight | Case Files", "2.7K Aerial Vault", "4:10"),
    ]
    ucf_vcs = [
        UCF_DIR / "UCF_01_Vertical_Cover_1080x1920.jpg",
        UCF_DIR / "UCF_04_Vertical_Cover_1080x1920.jpg",
        UCF_DIR / "UCF_05_Vertical_Cover_1080x1920.jpg",
    ]
    render_channel_page(
        b_ucf,
        ART_DIR / "Modern2026_UnairedCaseFiles_Logo_V1_Viewfinder.png",
        "Unaired Case Files",
        "@UnairedCaseFiles",
        "Declassified Crime-Scene, Courtroom, SWAT & Disaster Tapes",
        "Original unedited crime-scene, courtroom, SWAT & disaster master tapes in true 60fps.",
        (239, 68, 68),
        (241, 241, 241),
        ucf_thumbs,
        ucf_vcs,
        MOCKUP_DIR / "YouTube_Page_Mockup_UnairedCaseFiles.png",
    )
    print("All 10 VCR OSD thumbnails, 10 vertical covers, logos, banners, and channel pages rendered!", flush=True)
