import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
from PIL import Image, ImageDraw, ImageFont

GDRIVE_BIN = shutil.which("gdrive") or "gdrive"
FFMPEG_BIN = shutil.which("ffmpeg") or r"C:\ProgramData\chocolatey\bin\ffmpeg.exe"
FFPROBE_BIN = shutil.which("ffprobe") or r"C:\ProgramData\chocolatey\bin\ffprobe.exe"
REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_WORK_ROOT = r"C:\Users\adam\AppData\Local\Temp\fox40_wave2_case_files_build"
WORK_ROOT = pathlib.Path(os.environ.get("FOX40_WAVE2_WORK_ROOT", DEFAULT_WORK_ROOT))
RAW_CACHE = WORK_ROOT / "raw_cache"
INTER_DIR = WORK_ROOT / "intermediate"
OUT_ROOT = WORK_ROOT / "ready_to_post"
DOCS_DIR = REPO_ROOT / "docs"
THUMB_UCF_DIR = REPO_ROOT / "assets" / "thumbnails" / "unaired_case_files"
MANIFEST_FILENAME = "wave2_case_files_manifest.json"
BRAND_FOLDER = "02_Unaired_Case_Files_Wave2"

HIGHLIGHT_RE = re.compile(
    r"\b("
    r"1991|2005|2006|2009|2018|2020|"
    r"Jaycee|Dugard|Probyn|Garrido|Antioch|"
    r"Oscar|Grant|Zodiac|340-cipher|340|"
    r"NorCal|Waller|Berkeley|DNA|"
    r"Garcia|Christie|Wilson|Thunder|Placer|"
    r"eighteen|fifteen|six"
    r")\b",
    re.IGNORECASE,
)


def ensure_work_dirs():
    for d in (RAW_CACHE, INTER_DIR, OUT_ROOT, DOCS_DIR, THUMB_UCF_DIR):
        d.mkdir(parents=True, exist_ok=True)


VIDEOS = [
    # ==================== WAVE 2: UNAIRED CASE FILES (4 CROWN JEWEL VIDEOS) ====================
    {
        "id": "UCF_06",
        "catalog_id": "FOX40-0001",
        "brand": "Unaired Case Files",
        "title": "2009 Jaycee Dugard Carl Probyn Tape | Case Files",
        "voice": "en-US-ChristopherNeural",
        "accent_hex": "EF4444",       # Evidence Crimson
        "accent_rgb": (239, 68, 68),
        "accent_ass": "&H004444EF",   # BGR for ASS (&H00BBGGRR)
        "sub_hex": "EAB308",          # Crime-Scene Amber
        "badge_text": "UNAIRED CASE FILES  |  CASE FILES",
        "header_title": "2009 JAYCEE DUGARD FOUND ALIVE",
        "header_sub": "AUG 27, 2009  •  CARL PROBYN EXCLUSIVE  •  2VUY MASTER",
        "telestration": {"x": 260, "y": 510, "w": 560, "h": 480, "label": "CARL PROBYN WITH JAYCEE FAMILY PHOTO"},
        "thumb_hook_top": "MISSING 18 YEARS",
        "thumb_hook_main": "JAYCEE DUGARD FOUND",
        "thumb_seg_idx": 0,
        "thumb_offset_sec": 6.0,
        "thumb_ts": 10.0,
        "thumb_focus_y": 0.36,
        "thumb_tc": "TC 08:27:09:18",
        "thumb_hook": "FOUND ALIVE",
        "thumb_hook_rgb": (255, 220, 0),
        "out_name": "UCF_06_2009_Jaycee_Dugard_Carl_Probyn_Exclusive_5994fps.mp4",
        "narration": (
            "August twenty-seventh, 2009. Hours after Jaycee Dugard was found alive in Antioch "
            "following eighteen years in captivity, our cameras rolled on an uncompressed studio master. "
            "For nearly two decades, stepfather Carl Probyn lived under intense suspicion as the sole "
            "eyewitness who chased her kidnappers in 1991. Here, between broadcast takes with reporter "
            "Rowena Shaddox, Probyn holds up Jaycee's eleven-year-old school portrait as news breaks "
            "that Phillip and Nancy Garrido are in custody. "
            "Follow Unaired Case Files for declassified crime archives."
        ),
        "segments": [
            {
                "drive_id": "1cP1pOqrVx2fpuBKWd0y1hfJtR8tgvPR-",
                "raw_name": "FOR_AMY_2__Untitled_06_6328893.mov",
                "ss": 12.0,
                "t": 16.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1cP1pOqrVx2fpuBKWd0y1hfJtR8tgvPR-",
                "raw_name": "FOR_AMY_2__Untitled_06_6328893.mov",
                "ss": 48.0,
                "t": 15.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1cP1pOqrVx2fpuBKWd0y1hfJtR8tgvPR-",
                "raw_name": "FOR_AMY_2__Untitled_06_6328893.mov",
                "ss": 88.0,
                "t": 14.0,
                "keep_raw": False,
            },
        ],
    },
    {
        "id": "UCF_07",
        "catalog_id": "FOX40-0010",
        "brand": "Unaired Case Files",
        "title": "2009 Oscar Grant & Zodiac Cipher | Case Files",
        "voice": "en-US-ChristopherNeural",
        "accent_hex": "EF4444",
        "accent_rgb": (239, 68, 68),
        "accent_ass": "&H004444EF",
        "sub_hex": "EAB308",
        "badge_text": "UNAIRED CASE FILES  |  CASE FILES",
        "header_title": "OSCAR GRANT & ZODIAC 340-CIPHER",
        "header_sub": "JAN 8, 2009  •  CAPITOL PROTESTS  •  ZODIAC CRYPTOLOGY",
        "telestration": {"x": 240, "y": 500, "w": 600, "h": 500, "label": "ZODIAC 340-CIPHER CRT GRID"},
        "thumb_hook_top": "TWO 2009 MASTER TAPES",
        "thumb_hook_main": "GRANT & ZODIAC CIPHER",
        "thumb_seg_idx": 2,
        "thumb_offset_sec": 6.0,
        "thumb_ts": 34.0,
        "thumb_focus_y": 0.40,
        "thumb_tc": "TC 01:08:09:34",
        "thumb_hook": "ZODIAC CIPHER",
        "thumb_hook_rgb": (255, 220, 0),
        "out_name": "UCF_07_2009_Oscar_Grant_Capitol_Protests_and_Zodiac_Cipher_5994fps.mp4",
        "narration": (
            "January eighth, 2009. Preserved on a single unmarked broadcast master reel are two "
            "historic California investigations. First, raw field footage from the California State "
            "Capitol steps as demonstrators march with Justice for Oscar Grant signs days after the "
            "fatal Oakland shooting. Minutes later on the exact same tape, our camera zooms onto a "
            "glowing CRT monitor displaying the Zodiac Killer's notorious 340-cipher symbol grid, "
            "more than a decade before codebreakers finally cracked it in 2020. "
            "Follow Unaired Case Files for declassified crime archives."
        ),
        "segments": [
            {
                "drive_id": "1WNCd--jqt1A4xHBZdQp--F2OW3T3uuGU",
                "raw_name": "FOR_AMY_2__Untitled_02_7037715.mov",
                "ss": 18.0,
                "t": 16.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1WNCd--jqt1A4xHBZdQp--F2OW3T3uuGU",
                "raw_name": "FOR_AMY_2__Untitled_02_7037715.mov",
                "ss": 82.0,
                "t": 14.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1WNCd--jqt1A4xHBZdQp--F2OW3T3uuGU",
                "raw_name": "FOR_AMY_2__Untitled_02_7037715.mov",
                "ss": 185.0,
                "t": 16.0,
                "keep_raw": False,
            },
        ],
    },
    {
        "id": "UCF_08",
        "catalog_id": "FOX40-0012",
        "brand": "Unaired Case Files",
        "title": "2018 NorCal Rapist Roy Waller Arrest | Case Files",
        "voice": "en-US-ChristopherNeural",
        "accent_hex": "EF4444",
        "accent_rgb": (239, 68, 68),
        "accent_ass": "&H004444EF",
        "sub_hex": "EAB308",
        "badge_text": "UNAIRED CASE FILES  |  CASE FILES",
        "header_title": "THE NORCAL RAPIST DNA ARREST",
        "header_sub": "SEPT 21, 2018  •  ROY WALLER  •  GENETIC GENEALOGY",
        "telestration": {"x": 260, "y": 510, "w": 560, "h": 480, "label": "ROY WALLER TAKEN INTO CUSTODY"},
        "thumb_hook_top": "15-YEAR COLD CASE SOLVED",
        "thumb_hook_main": "NORCAL RAPIST ARREST",
        "thumb_seg_idx": 0,
        "thumb_offset_sec": 7.0,
        "thumb_ts": 12.0,
        "thumb_focus_y": 0.38,
        "thumb_tc": "TC 09:21:18:06",
        "thumb_hook": "DNA ARREST",
        "thumb_hook_rgb": (255, 220, 0),
        "out_name": "UCF_08_2018_NorCal_Rapist_Roy_Waller_Genetic_Genealogy_Arrest_5994fps.mp4",
        "narration": (
            "September twenty-first, 2018. For fifteen years, from 1991 to 2006, a serial predator "
            "known as the NorCal Rapist terrorized six Northern California counties before vanishing "
            "into thin air. Using forensic genetic genealogy, investigators matched crime-scene DNA "
            "directly to Roy Charles Waller, a quiet UC Berkeley safety specialist living a double life. "
            "This raw ProRes broadcast master captures the moment detectives closed the fifteen-year "
            "manhunt and brought Waller into custody. "
            "Follow Unaired Case Files for declassified cold case tapes."
        ),
        "segments": [
            {
                "drive_id": "1sj9MxQoXPOoAbxK7QTtIg8rPVlCmXrjS",
                "raw_name": "FOR_KATIE__NOR_CAL_RAPIST_7556682.mov",
                "ss": 10.0,
                "t": 16.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1sj9MxQoXPOoAbxK7QTtIg8rPVlCmXrjS",
                "raw_name": "FOR_KATIE__NOR_CAL_RAPIST_7556682.mov",
                "ss": 48.0,
                "t": 15.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1sj9MxQoXPOoAbxK7QTtIg8rPVlCmXrjS",
                "raw_name": "FOR_KATIE__NOR_CAL_RAPIST_7556682.mov",
                "ss": 92.0,
                "t": 14.0,
                "keep_raw": False,
            },
        ],
    },
    {
        "id": "UCF_09",
        "catalog_id": "FOX40-0013",
        "brand": "Unaired Case Files",
        "title": "2005 Mario Garcia No-Body Trial | Case Files",
        "voice": "en-US-ChristopherNeural",
        "accent_hex": "EF4444",
        "accent_rgb": (239, 68, 68),
        "accent_ass": "&H004444EF",
        "sub_hex": "EAB308",
        "badge_text": "UNAIRED CASE FILES  |  CASE FILES",
        "header_title": "MARIO GARCIA NO-BODY MURDER TRIAL",
        "header_sub": "OCT 2005  •  CHRISTIE WILSON  •  PLACER COUNTY",
        "telestration": {"x": 240, "y": 500, "w": 600, "h": 490, "label": "THUNDER VALLEY CASINO SURVEILLANCE"},
        "thumb_hook_top": "NO BODY. GUILTY VERDICT.",
        "thumb_hook_main": "MARIO GARCIA TRIAL TAPE",
        "thumb_seg_idx": 1,
        "thumb_offset_sec": 6.0,
        "thumb_ts": 14.0,
        "thumb_focus_y": 0.40,
        "thumb_tc": "TC 10:15:05:15",
        "thumb_hook": "NO-BODY TRIAL",
        "thumb_hook_rgb": (255, 220, 0),
        "out_name": "UCF_09_2005_Mario_Garcia_Christie_Wilson_No_Body_Conviction_5994fps.mp4",
        "narration": (
            "October 2005. Twenty-seven-year-old Christie Wilson walked out of Thunder Valley Casino "
            "beside Mario Flavio Garcia and was never seen alive again. Even without a body, Placer "
            "County prosecutors built a landmark murder case around casino surveillance footage, "
            "microscopic hair evidence in Garcia's car, and forensic searches across the foothills. "
            "This uncut archival master preserves the search operations and historic no-body trial—fifteen "
            "years before Wilson's remains were finally uncovered in 2020. "
            "Follow Unaired Case Files for declassified crime archives."
        ),
        "segments": [
            {
                "drive_id": "1-cuJvcvm5Jq5gPFk-thFAHeAD-068cRX",
                "raw_name": "FOR_KATIE__MARIO_GARCIA_7326377.mov",
                "ss": 15.0,
                "t": 16.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1-cuJvcvm5Jq5gPFk-thFAHeAD-068cRX",
                "raw_name": "FOR_KATIE__MARIO_GARCIA_7326377.mov",
                "ss": 85.0,
                "t": 15.0,
                "keep_raw": True,
            },
            {
                "drive_id": "1-cuJvcvm5Jq5gPFk-thFAHeAD-068cRX",
                "raw_name": "FOR_KATIE__MARIO_GARCIA_7326377.mov",
                "ss": 165.0,
                "t": 15.0,
                "keep_raw": False,
            },
        ],
    },
]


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


def build_normalize_vf(seg_spec):
    crop_pre = seg_spec.get("pre_deinterlaced_crop")
    if crop_pre:
        return f"{crop_pre},scale=1080:810:flags=lanczos,setsar=1,fps=60000/1001,format=yuv420p"
    return (
        "bwdif=mode=1:parity=-1:deint=0,"
        "scale=1080:810:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=1080:810,setsar=1,fps=60000/1001,format=yuv420p"
    )


def extract_normalized_segment(raw_path, seg_spec, out_seg_path, audio_bed_path=None):
    """
    Normalizes any archival source (4:3 SD interlaced, 16:9 HD, or silent footage)
    into a uniform 1080x810 @ 59.94 fps progressive (bwdif) MP4 with 48kHz stereo audio.
    """
    ss = seg_spec["ss"]
    t = seg_spec["t"]
    silent = seg_spec.get("silent_source", False)
    vf = build_normalize_vf(seg_spec)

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


def build_ass_from_srt(srt_text, accent_ass):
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
            styled_c = HIGHLIGHT_RE.sub(lambda m: f"{{\\c{accent_ass}}}{m.group(0)}{{\\c&H00FFFFFF&}}", styled_c)
            ass_lines.append(f"Dialogue: 0,{fmt_ass_ts(cur_t)},{fmt_ass_ts(c_end)},Default,,0,0,0,,{styled_c}")
            cur_t = c_end

    return "\n".join(ass_lines)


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
    ass_text = build_ass_from_srt(srt_text, vid_spec["accent_ass"])
    ass_path.write_text(ass_text, encoding="utf-8")


def esc_drawtext(s):
    return s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "")


def build_final_short_filters(vid_spec, ass_path):
    accent = vid_spec["accent_hex"]
    sub_hex = vid_spec["sub_hex"]
    badge = esc_drawtext(vid_spec["badge_text"])
    title = esc_drawtext(vid_spec["header_title"])
    sub = esc_drawtext(vid_spec["header_sub"])
    tc_str = esc_drawtext(vid_spec.get("thumb_tc", "TC 00:00:00:00"))

    # Convert Windows path for FFmpeg subtitles filter: C:/Users/... with escaped colon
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
    return vf, af


def render_final_short(vid_spec, concat_mp4, vo_mp3, ass_path, out_mp4):
    vf, af = build_final_short_filters(vid_spec, ass_path)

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
    candidates = {
        "impact": [
            r"C:\Windows\Fonts\impact.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ],
        "black": [
            r"C:\Windows\Fonts\ariblk.ttf",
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
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
        ],
        "lucida": [
            r"C:\Windows\Fonts\lucon.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
        ],
    }
    for p in candidates.get(name, candidates["bold"]) + candidates["bold"]:
        if pathlib.Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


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


def apply_vcr_osd_and_corner_hook(canvas, tc_str, hook_text, hook_rgb=(255, 220, 0), sub_mode="PLAY"):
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
    hook_rgb = vid_spec.get("thumb_hook_rgb", (255, 220, 0))

    # 1. Generate 1280x720 YouTube Thumbnail (100% natural gamma broadcast still)
    frame = extract_natural_full_frame_16x9(final_short_path, ts, focus_y=fy)
    thumb = apply_vcr_osd_and_corner_hook(frame, tc, hook, hook_rgb=hook_rgb)
    thumb.save(yt_thumb_path, quality=95)

    # Sync to repository assets/thumbnails/unaired_case_files directory
    THUMB_UCF_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(yt_thumb_path, THUMB_UCF_DIR / yt_thumb_path.name)

    # 2. Extract 1080x1920 Vertical Cover directly from rendered Short at t=2.0s
    cmd2 = [
        FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-ss", "2.0", "-i", str(final_short_path),
        "-frames:v", "1", "-q:v", "2",
        str(vert_cover_path),
    ]
    run_cmd(cmd2, f"Extracting 1080x1920 Vertical Cover for {vid_spec['id']}")
    shutil.copy2(vert_cover_path, THUMB_UCF_DIR / vert_cover_path.name)


def load_manifest_titles():
    manifest_p = REPO_ROOT / "catalog" / MANIFEST_FILENAME
    titles = {}
    if manifest_p.exists():
        try:
            data = json.loads(manifest_p.read_text(encoding="utf-8"))
            for item in data:
                titles[item["id"]] = item.get("title", "")
        except Exception:
            pass
    return titles


def parse_args(argv=None):
    import argparse

    parser = argparse.ArgumentParser(
        description="FOX40 Broadcast Archive - Wave 2 Unaired Case Files Video & Thumbnail Pipeline"
    )
    parser.add_argument("--force", action="store_true", help="Force re-rendering even if output exists")
    parser.add_argument("--thumbs-only", action="store_true", help="Regenerate only thumbnails and vertical covers")
    parser.add_argument(
        "--video",
        type=str,
        default=None,
        help="Process single video ID or comma-separated list (e.g. UCF_06 or UCF_06,UCF_07)",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    ensure_work_dirs()

    t_start = time.time()
    canonical_titles = load_manifest_titles()

    video_filter = None
    if args.video:
        video_filter = {x.strip().upper() for x in args.video.split(",") if x.strip()}

    target_videos = [
        v for v in VIDEOS if not video_filter or v["id"].upper() in video_filter
    ]

    # Load existing manifest so partial runs preserve entries for all 4 Wave 2 videos
    manifest_dict = {}
    manifest_p = OUT_ROOT / MANIFEST_FILENAME
    if manifest_p.exists():
        try:
            for item in json.loads(manifest_p.read_text(encoding="utf-8")):
                manifest_dict[item["id"]] = item
        except Exception:
            pass
    repo_manifest_p = REPO_ROOT / "catalog" / MANIFEST_FILENAME
    if repo_manifest_p.exists():
        try:
            for item in json.loads(repo_manifest_p.read_text(encoding="utf-8")):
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

        title = canonical_titles.get(vid_id) or vid["title"]

        if args.thumbs_only:
            if out_mp4.exists():
                generate_thumbnails(vid, out_mp4, yt_thumb, vert_cover)
                print(f"  [+] Regenerated VCR OSD thumbnails for {vid_id}", flush=True)
            else:
                print(f"  [!] Skipping {vid_id}: rendered MP4 not found at {out_mp4}", flush=True)
            manifest_dict[vid_id] = {
                "id": vid_id,
                "title": title,
                "mp4": str(out_mp4),
                "yt_thumb": str(yt_thumb),
                "vert_cover": str(vert_cover),
            }
            continue

        if not args.force and out_mp4.exists() and out_mp4.stat().st_size > 1_000_000 and yt_thumb.exists():
            print(f"  [+] {out_mp4.name} already built ({out_mp4.stat().st_size / 1e6:.1f} MB), skipping render.", flush=True)
            manifest_dict[vid_id] = {
                "id": vid_id,
                "title": title,
                "mp4": str(out_mp4),
                "yt_thumb": str(yt_thumb),
                "vert_cover": str(vert_cover),
            }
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
            if args.force or not (seg_out.exists() and seg_out.stat().st_size > 100_000):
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
        manifest_dict[vid_id] = {
            "id": vid_id,
            "title": title,
            "mp4": str(out_mp4),
            "yt_thumb": str(yt_thumb),
            "vert_cover": str(vert_cover),
        }

    final_manifest = [manifest_dict[v["id"]] for v in VIDEOS if v["id"] in manifest_dict]
    manifest_json = json.dumps(final_manifest, indent=2) + "\n"
    manifest_p.write_text(manifest_json, encoding="utf-8")
    repo_manifest_p.write_text(manifest_json, encoding="utf-8")
    print(
        f"\nAll {len(final_manifest)} Wave 2 Case Files videos & thumbnails tracked in manifest "
        f"(built in {(time.time() - t_start) / 60:.1f} minutes)!",
        flush=True,
    )


if __name__ == "__main__":
    main()
