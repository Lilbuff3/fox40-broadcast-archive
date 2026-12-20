"""
FOX40 Broadcast Archive — Manifest-Driven Wave Video & Thumbnail Pipeline.

Reads video definitions from an external JSON manifest (e.g., manifests/wave2_case_files.json),
validates every segment's catalog_id and drive_id against catalog/master_catalog.json before
downloading media, and renders 1080x1920 59.94 fps Shorts, 1280x720 VCR OSD thumbnails, and
1080x1920 vertical covers while writing a wave output manifest under catalog/.

Adding a new production wave requires only a new JSON manifest file and zero changes to this
pipeline.
"""

import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
from PIL import Image, ImageDraw, ImageFont

GDRIVE_BIN = shutil.which("gdrive") or "gdrive"
FFMPEG_BIN = shutil.which("ffmpeg") or r"C:\ProgramData\chocolatey\bin\ffmpeg.exe"
FFPROBE_BIN = shutil.which("ffprobe") or r"C:\ProgramData\chocolatey\bin\ffprobe.exe"

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_CATALOG_PATH = REPO_ROOT / "catalog" / "master_catalog.json"
THUMB_DT_DIR = REPO_ROOT / "assets" / "thumbnails" / "deadstock_tapes"
THUMB_UCF_DIR = REPO_ROOT / "assets" / "thumbnails" / "unaired_case_files"

REQUIRED_VIDEO_FIELDS = (
    "id",
    "brand",
    "title",
    "voice",
    "accent_hex",
    "accent_ass",
    "sub_hex",
    "badge_text",
    "header_title",
    "header_sub",
    "thumb_tc",
    "thumb_hook",
    "out_name",
    "narration",
    "caption_highlights",
    "segments",
)

BRAND_TITLE_SUFFIXES = {
    "Unaired Case Files": ("| Case Files",),
    "Deadstock Tapes": ("| B-Roll & Breds", "| The Tunnel Tape", "| The Raw Feed"),
}

MAX_TITLE_LENGTH = 51  # Strictly under 52 characters per AGENTS.md & acceptance criteria


class ManifestValidationError(ValueError):
    """Raised when a wave manifest fails schema, catalog, or branding validation."""


def load_json(path: pathlib.Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_master_catalog(catalog_path: pathlib.Path) -> dict:
    if not catalog_path.exists():
        raise ManifestValidationError(f"Master catalog not found: {catalog_path}")
    entries = load_json(catalog_path)
    if not isinstance(entries, list):
        raise ManifestValidationError(f"Master catalog must be a JSON array: {catalog_path}")
    by_id = {}
    for item in entries:
        cid = item.get("id")
        if cid:
            by_id[cid] = item
    return by_id


def validate_manifest(manifest_data: dict, catalog_by_id: dict) -> list[str]:
    """
    Validates the manifest schema, branding/title rules, and every segment's
    catalog_id and drive_id against catalog/master_catalog.json.

    Raises ManifestValidationError if any errors are found.
    Returns a list of validation summary lines on success.
    """
    errors: list[str] = []
    summaries: list[str] = []

    if not isinstance(manifest_data, dict):
        raise ManifestValidationError("Manifest root must be a JSON object.")

    videos = manifest_data.get("videos")
    if not isinstance(videos, list) or not videos:
        raise ManifestValidationError("Manifest must contain a non-empty 'videos' list.")

    seen_ids: set[str] = set()
    for v_idx, vid in enumerate(videos):
        if not isinstance(vid, dict):
            errors.append(f"videos[{v_idx}]: entry must be a JSON object.")
            continue

        vid_id = str(vid.get("id", f"<index {v_idx}>"))
        if vid_id in seen_ids:
            errors.append(f"{vid_id}: duplicate video id in manifest.")
        seen_ids.add(vid_id)

        for field in REQUIRED_VIDEO_FIELDS:
            if field not in vid or vid[field] in (None, ""):
                errors.append(f"{vid_id}: missing required field '{field}'.")

        title = vid.get("title", "")
        if isinstance(title, str) and title:
            if len(title) > MAX_TITLE_LENGTH:
                errors.append(
                    f"{vid_id}: title length {len(title)} exceeds limit (must be under 52 chars): '{title}'"
                )
            brand = vid.get("brand", "")
            allowed_suffixes = BRAND_TITLE_SUFFIXES.get(brand)
            if allowed_suffixes and not any(title.endswith(s) for s in allowed_suffixes):
                errors.append(
                    f"{vid_id}: title '{title}' for brand '{brand}' must end with one of {allowed_suffixes}."
                )

        hook = vid.get("thumb_hook", "")
        if isinstance(hook, str) and hook:
            words = hook.split()
            if len(words) > 3:
                errors.append(
                    f"{vid_id}: thumb_hook '{hook}' has {len(words)} words (max 3 words per AGENTS.md)."
                )

        highlights = vid.get("caption_highlights")
        if not isinstance(highlights, list) or not all(
            isinstance(term, str) and term.strip() for term in highlights
        ):
            errors.append(f"{vid_id}: 'caption_highlights' must be a list of non-empty strings.")

        segments = vid.get("segments")
        if not isinstance(segments, list) or not segments:
            errors.append(f"{vid_id}: 'segments' must be a non-empty list.")
            continue

        seg_catalog_ids = []
        for s_idx, seg in enumerate(segments):
            if not isinstance(seg, dict):
                errors.append(f"{vid_id}.segments[{s_idx}]: segment must be an object.")
                continue

            cat_id = seg.get("catalog_id")
            drive_id = seg.get("drive_id")
            raw_name = seg.get("raw_name")
            ss = seg.get("ss")
            dur = seg.get("t")

            if not cat_id:
                errors.append(f"{vid_id}.segments[{s_idx}]: missing 'catalog_id'.")
                continue
            if not drive_id:
                errors.append(f"{vid_id}.segments[{s_idx}]: missing 'drive_id'.")
                continue
            if not raw_name:
                errors.append(f"{vid_id}.segments[{s_idx}]: missing 'raw_name'.")

            cat_entry = catalog_by_id.get(cat_id)
            if not cat_entry:
                errors.append(
                    f"{vid_id}.segments[{s_idx}]: catalog_id '{cat_id}' not found in master_catalog.json."
                )
                continue

            expected_drive_id = cat_entry.get("drive_id")
            if drive_id != expected_drive_id:
                errors.append(
                    f"{vid_id}.segments[{s_idx}]: drive_id mismatch for {cat_id}: "
                    f"manifest has '{drive_id}', master_catalog.json has '{expected_drive_id}'."
                )

            expected_raw_name = cat_entry.get("drive_name")
            if expected_raw_name and raw_name and raw_name != expected_raw_name:
                errors.append(
                    f"{vid_id}.segments[{s_idx}]: raw_name mismatch for {cat_id}: "
                    f"manifest has '{raw_name}', master_catalog.json has '{expected_raw_name}'."
                )

            if not isinstance(ss, (int, float)) or ss < 0:
                errors.append(f"{vid_id}.segments[{s_idx}]: 'ss' must be a number >= 0 (got {ss!r}).")
            if not isinstance(dur, (int, float)) or dur <= 0:
                errors.append(f"{vid_id}.segments[{s_idx}]: 't' must be a number > 0 (got {dur!r}).")

            seg_catalog_ids.append(cat_id)

        unique_cids = sorted(set(seg_catalog_ids))
        summaries.append(
            f"{vid_id}: '{title}' ({len(title)} chars) | catalog_ids={unique_cids} | "
            f"{len(segments)} segments | {len(highlights) if isinstance(highlights, list) else 0} caption highlights"
        )

    if errors:
        bullet_list = "\n  - ".join(errors)
        raise ManifestValidationError(f"Manifest validation failed with {len(errors)} error(s):\n  - {bullet_list}")

    return summaries


def run_cmd(cmd: list[str], desc: str) -> str:
    print(f"  [*] {desc}...", flush=True)
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"  [!] FAILED {desc}:\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}", flush=True)
        raise RuntimeError(f"Command failed: {desc}")
    return res.stdout


def download_raw(drive_id: str, raw_name: str, raw_cache: pathlib.Path) -> pathlib.Path:
    dest = raw_cache / raw_name
    if dest.exists() and dest.stat().st_size > 1_000_000:
        print(f"  [+] Using cached {raw_name} ({dest.stat().st_size / 1e6:.1f} MB)", flush=True)
        return dest
    cmd = [GDRIVE_BIN, "readonly", "download", drive_id, "--out", str(dest)]
    run_cmd(cmd, f"Downloading {raw_name} ({drive_id})")
    return dest


def build_extract_segment_cmd(
    raw_path: pathlib.Path,
    seg_spec: dict,
    out_seg_path: pathlib.Path,
    audio_bed_path: pathlib.Path | None = None,
) -> list[str]:
    """
    Builds the FFmpeg command to normalize any archival source (4:3 SD interlaced 2vuy/ProRes,
    16:9 HD, or silent drone) into 1080x810 @ 59.94 fps progressive (bwdif) MP4 with 48kHz stereo.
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

    cmd = [
        FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-ss", str(ss), "-t", str(t), "-i", str(raw_path),
    ]
    if silent and audio_bed_path and pathlib.Path(audio_bed_path).exists():
        cmd.extend(["-t", str(t), "-i", str(audio_bed_path)])
        cmd.extend([
            "-vf", vf,
            "-af", "aresample=48000,pan=stereo|c0=c0|c1=c0",
            "-map", "0:v:0", "-map", "1:a:0",
        ])
    elif silent:
        cmd.extend(["-f", "lavfi", "-t", str(t), "-i", f"anoisesrc=d={t}:c=brown:r=48000:a=0.015"])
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
    return cmd


def extract_normalized_segment(
    raw_path: pathlib.Path,
    seg_spec: dict,
    out_seg_path: pathlib.Path,
    audio_bed_path: pathlib.Path | None = None,
) -> None:
    cmd = build_extract_segment_cmd(raw_path, seg_spec, out_seg_path, audio_bed_path=audio_bed_path)
    run_cmd(cmd, f"Extracting normalized segment {out_seg_path.name} (ss={seg_spec['ss']}, t={seg_spec['t']})")


def compile_highlight_regex(caption_highlights: list[str]) -> re.Pattern | None:
    """
    Compiles a case-insensitive boundary-aware regex from a per-video manifest keyword list.
    Returns None if no valid highlight terms are provided.
    """
    cleaned = [term.strip() for term in (caption_highlights or []) if isinstance(term, str) and term.strip()]
    if not cleaned:
        return None
    # Sort longest first so multi-word or compound phrases match before shorter substrings
    cleaned.sort(key=len, reverse=True)
    pattern = r"(?<!\w)(" + "|".join(re.escape(term) for term in cleaned) + r")(?!\w)"
    return re.compile(pattern, re.IGNORECASE)


def build_ass_from_srt(srt_text: str, accent_ass: str, caption_highlights: list[str]) -> str:
    """
    Converts edge-tts SRT subtitles into dynamic 5-word ASS caption chunks with per-video
    manifest keyword highlighting.
    """
    blocks = re.split(r"\n\s*\n", srt_text.strip()) if srt_text.strip() else []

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

    highlight_re = compile_highlight_regex(caption_highlights)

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
            if highlight_re is not None:
                styled_c = highlight_re.sub(
                    lambda m: f"{{\\c{accent_ass}}}{m.group(0)}{{\\c&H00FFFFFF&}}",
                    styled_c,
                )
            ass_lines.append(f"Dialogue: 0,{fmt_ass_ts(cur_t)},{fmt_ass_ts(c_end)},Default,,0,0,0,,{styled_c}")
            cur_t = c_end

    return "\n".join(ass_lines)


def generate_vo_and_ass(
    vid_spec: dict,
    vo_mp3_path: pathlib.Path,
    srt_path: pathlib.Path,
    ass_path: pathlib.Path,
) -> None:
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
    ass_text = build_ass_from_srt(
        srt_text=srt_text,
        accent_ass=vid_spec["accent_ass"],
        caption_highlights=vid_spec.get("caption_highlights", []),
    )
    ass_path.write_text(ass_text, encoding="utf-8")


def esc_drawtext(s: str) -> str:
    return s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "")


def resolve_font_path(name: str) -> str:
    """
    Resolves canonical Windows broadcast fonts (Impact, Lucida Console, Arial Bold, Consolas)
    when running on Windows, with clean Linux TrueType fallbacks for cross-platform validation.
    """
    candidates = {
        "impact": [
            r"C:\Windows\Fonts\impact.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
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
            "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        ],
        "lucida": [
            r"C:\Windows\Fonts\lucon.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
        ],
    }
    for p in candidates.get(name, candidates["bold"]):
        if pathlib.Path(p).exists():
            return p
    return candidates.get(name, candidates["bold"])[0]


def format_ffmpeg_path(path_str: str) -> str:
    return str(path_str).replace("\\", "/").replace(":", "\\:")


def build_render_short_cmd(
    vid_spec: dict,
    concat_mp4: pathlib.Path,
    vo_mp3: pathlib.Path,
    ass_path: pathlib.Path,
    out_mp4: pathlib.Path,
) -> list[str]:
    """
    Builds the FFmpeg command to render the final 1080x1920 @ 59.94 fps narrated Short
    using the fast two-pass vertical blur canvas (270x480 -> boxblur=10:2 -> 1080x1920)
    and bounded amix audio rule per AGENTS.md.
    """
    accent = vid_spec["accent_hex"]
    sub_hex = vid_spec["sub_hex"]
    badge = esc_drawtext(vid_spec["badge_text"])
    title = esc_drawtext(vid_spec["header_title"])
    sub = esc_drawtext(vid_spec["header_sub"])
    tc_str = esc_drawtext(vid_spec.get("thumb_tc", "TC 00:00:00:00"))

    ass_ff_path = format_ffmpeg_path(str(ass_path))
    bold_font = format_ffmpeg_path(resolve_font_path("bold"))
    lucida_font = format_ffmpeg_path(resolve_font_path("lucida"))
    mono_font = format_ffmpeg_path(resolve_font_path("mono"))

    vf = (
        "[0:v]split=2[bg][fg];"
        "[bg]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
        "boxblur=10:2,scale=1080:1920,eq=brightness=-0.28:saturation=0.75[bgblur];"
        "[bgblur][fg]overlay=0:420,"
        f"drawbox=x=0:y=414:w=1080:h=6:color=0x{accent}:t=fill,"
        f"drawbox=x=0:y=1230:w=1080:h=6:color=0x{accent}:t=fill,"
        "drawbox=x=40:y=140:w=1000:h=230:color=black@0.82:t=fill,"
        f"drawbox=x=40:y=140:w=12:h=230:color=0x{accent}:t=fill,"
        f"drawtext=fontfile='{bold_font}':text='{badge}':fontcolor=0x{accent}:fontsize=28:x=76:y=165,"
        f"drawtext=fontfile='{bold_font}':text='{title}':fontcolor=white:fontsize=46:x=76:y=212,"
        f"drawtext=fontfile='{bold_font}':text='{sub}':fontcolor=0x{sub_hex}:fontsize=25:x=76:y=282,"
        "drawbox=x=48:y=436:w=280:h=90:color=black@0.45:t=fill,"
        f"drawtext=fontfile='{lucida_font}':text='PLAY':fontcolor=white:fontsize=32:x=62:y=446:shadowcolor=black@0.9:shadowx=2:shadowy=2,"
        f"drawtext=fontfile='{lucida_font}':text='{tc_str}':fontcolor=white:fontsize=32:x=62:y=486:shadowcolor=black@0.9:shadowx=2:shadowy=2,"
        "drawbox=x=40:y=1255:w=1000:h=52:color=black@0.70:t=fill,"
        f"drawtext=fontfile='{mono_font}':text='59.94 FPS OPTICAL DEINTERLACE  |  ORIGINAL BROADCAST MASTER':fontcolor=0x{accent}:fontsize=24:x=65:y=1270,"
        f"ass='{ass_ff_path}',format=yuv420p[vout]"
    )

    af = (
        "[0:a]volume='if(lt(t,0.7),0.85,0.26)':eval=frame[a_orig];"
        "[1:a]aresample=48000,adelay=600|600,pan=stereo|c0=c0|c1=c0,volume=1.35[a_vo];"
        "[a_orig][a_vo]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,"
        "alimiter=limit=0.95[aout]"
    )

    return [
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


def render_final_short(
    vid_spec: dict,
    concat_mp4: pathlib.Path,
    vo_mp3: pathlib.Path,
    ass_path: pathlib.Path,
    out_mp4: pathlib.Path,
) -> None:
    cmd = build_render_short_cmd(vid_spec, concat_mp4, vo_mp3, ass_path, out_mp4)
    run_cmd(cmd, f"Rendering final narrated 59.94fps Short {out_mp4.name}")


def get_font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(resolve_font_path(name), size)


def extract_natural_full_frame_16x9(
    mp4_path: pathlib.Path,
    ts_sec: float,
    inter_dir: pathlib.Path,
    focus_y: float = 0.38,
) -> Image.Image:
    """
    Extracts a single 100% authentic, native-gamma 4:3 broadcast still (1080x810)
    from the 59.94fps master MP4 at ts_sec, and crops cleanly to 16:9 (1280x720)
    with ZERO artificial contrast/saturation/sharpening filters (Contrast=1.0).
    """
    tmp_jpg = inter_dir / f"_tmp_nat_{mp4_path.stem}_{ts_sec:.1f}.jpg"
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


def apply_vcr_osd_and_corner_hook(
    canvas: Image.Image,
    tc_str: str,
    hook_text: str,
    hook_rgb: tuple[int, int, int] = (255, 220, 0),
    sub_mode: str = "PLAY",
) -> Image.Image:
    """
    Applies authentic 90s Betacam SP / VCR On-Screen Display (OSD) graphics:
    - Top-left: 'PLAY ▶' + 'TC ...' in Lucida Console 44pt with hard black OSD shadow.
    - Bottom-left: 2-3 word max condensed block hook in broadcast yellow with hard black stroke & drop shadow.
    - Bottom-right (x > 1180, y > 650) kept 100% clear for YouTube's duration badge.
    """
    W, H = canvas.size
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)

    # Smooth 2D top-left corner cushion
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

    # Geometric VCR Play Triangle ▶ (never rely on Unicode glyph fallback)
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
    rgb = tuple(hook_rgb)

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
        fill=rgb + (255,),
        font=f_hook,
        stroke_width=6,
        stroke_fill=(0, 0, 0, 255),
    )

    return base.convert("RGB")


def generate_thumbnails(
    vid_spec: dict,
    final_short_path: pathlib.Path,
    yt_thumb_path: pathlib.Path,
    vert_cover_path: pathlib.Path,
    inter_dir: pathlib.Path,
    repo_thumb_root: pathlib.Path | None = None,
) -> None:
    ts = vid_spec.get("thumb_ts", vid_spec.get("thumb_offset_sec", 5.0))
    fy = vid_spec.get("thumb_focus_y", 0.38)
    tc = vid_spec.get("thumb_tc", "TC 00:00:00:00")
    hook = vid_spec.get("thumb_hook", "UNAIRED")
    default_rgb = (255, 228, 0) if vid_spec["brand"] == "Deadstock Tapes" else (255, 220, 0)
    hook_rgb = tuple(vid_spec.get("thumb_hook_rgb", default_rgb))

    # 1. Generate 1280x720 YouTube Thumbnail (native gamma broadcast still)
    frame = extract_natural_full_frame_16x9(final_short_path, ts, inter_dir=inter_dir, focus_y=fy)
    thumb = apply_vcr_osd_and_corner_hook(frame, tc, hook, hook_rgb=hook_rgb)
    thumb.save(yt_thumb_path, quality=95)

    # Sync to repository assets/thumbnails directory
    if repo_thumb_root is not None:
        repo_thumb_dir = repo_thumb_root
    else:
        repo_thumb_dir = THUMB_DT_DIR if vid_spec["brand"] == "Deadstock Tapes" else THUMB_UCF_DIR
    repo_thumb_dir.mkdir(parents=True, exist_ok=True)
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


def resolve_output_manifest_path(manifest_data: dict, manifest_path: pathlib.Path) -> pathlib.Path:
    rel_or_abs = manifest_data.get("output_manifest")
    if rel_or_abs:
        p = pathlib.Path(rel_or_abs)
        return p if p.is_absolute() else (REPO_ROOT / p)
    wave_name = manifest_data.get("wave_name", manifest_path.stem)
    return REPO_ROOT / "catalog" / f"{wave_name}_manifest.json"


def resolve_work_root(manifest_data: dict, work_dir_arg: str | None) -> pathlib.Path:
    if work_dir_arg:
        return pathlib.Path(work_dir_arg)
    subdir = manifest_data.get("default_work_subdir", f"fox40_{manifest_data.get('wave_name', 'wave')}_build")
    return pathlib.Path(tempfile.gettempdir()) / subdir


def filter_videos(videos: list[dict], video_arg: str | None, channel_arg: str | None) -> list[dict]:
    video_filter = None
    if video_arg:
        video_filter = {x.strip().upper() for x in video_arg.split(",") if x.strip()}
        known_ids = {v["id"].upper() for v in videos}
        unknown = sorted(video_filter - known_ids)
        if unknown:
            raise ManifestValidationError(
                f"Unknown video ID(s) requested via --video: {', '.join(unknown)}. "
                f"Available IDs: {', '.join(sorted(known_ids))}"
            )

    def matches_target(v: dict) -> bool:
        if video_filter and v["id"].upper() not in video_filter:
            return False
        if channel_arg:
            c = str(channel_arg).lower()
            if c in ("1", "deadstock", "deadstock_tapes"):
                if v["brand"] != "Deadstock Tapes":
                    return False
            elif c in ("2", "casefiles", "unaired_case_files"):
                if v["brand"] != "Unaired Case Files":
                    return False
        return True

    return [v for v in videos if matches_target(v)]


def run_pipeline(args: argparse.Namespace) -> int:
    manifest_path = pathlib.Path(args.manifest)
    if not manifest_path.is_absolute():
        manifest_path = (REPO_ROOT / manifest_path) if not manifest_path.exists() else manifest_path.resolve()
    if not manifest_path.exists():
        print(f"[ERROR] Manifest file not found: {args.manifest}", file=sys.stderr)
        return 1

    catalog_path = pathlib.Path(args.catalog) if args.catalog else DEFAULT_CATALOG_PATH
    if not catalog_path.is_absolute():
        catalog_path = (REPO_ROOT / catalog_path) if not catalog_path.exists() else catalog_path.resolve()

    try:
        manifest_data = load_json(manifest_path)
        catalog_by_id = load_master_catalog(catalog_path)
        summaries = validate_manifest(manifest_data, catalog_by_id)
        videos = manifest_data["videos"]
        target_videos = filter_videos(videos, args.video, args.channel)
    except (ManifestValidationError, json.JSONDecodeError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    repo_output_manifest = resolve_output_manifest_path(manifest_data, manifest_path)
    work_root = resolve_work_root(manifest_data, args.work_dir)

    print(f"[OK] Validated manifest '{manifest_path.name}' ({len(videos)} videos) against {catalog_path.name}")
    for line in summaries:
        print(f"  - {line}")

    if args.dry_run:
        print(f"\n[DRY-RUN] Selected {len(target_videos)} of {len(videos)} video(s) for execution:")
        for vid in target_videos:
            seg_desc = ", ".join(
                f"{s['catalog_id']}({s['drive_id']}@{s['ss']}s+{s['t']}s,keep_raw={s.get('keep_raw', False)})"
                for s in vid["segments"]
            )
            print(f"  * {vid['id']}: {vid['out_name']} -> [{seg_desc}]")
        print(f"[DRY-RUN] Output manifest target: {repo_output_manifest}")
        print("[DRY-RUN] Validation passed. No media downloaded or rendered.")
        return 0

    raw_cache = work_root / "raw_cache"
    inter_dir = work_root / "intermediate"
    out_root = work_root / "ready_to_post"
    for d in (raw_cache, inter_dir, out_root, THUMB_DT_DIR, THUMB_UCF_DIR, repo_output_manifest.parent):
        d.mkdir(parents=True, exist_ok=True)

    t_start = time.time()

    # Load existing output manifest so partial runs (--video / --thumbs-only) preserve all other entries
    manifest_dict: dict[str, dict] = {}
    out_manifest_copy = out_root / repo_output_manifest.name
    for candidate_path in (out_manifest_copy, repo_output_manifest):
        if candidate_path.exists():
            try:
                for item in load_json(candidate_path):
                    if item["id"] not in manifest_dict:
                        manifest_dict[item["id"]] = item
            except Exception:
                pass

    for idx, vid in enumerate(target_videos, 1):
        vid_id = vid["id"]
        title = vid["title"]
        print("\n==================================================================", flush=True)
        print(f"[{idx}/{len(target_videos)}] PROCESSING {vid_id}: {vid['out_name']}", flush=True)
        print("==================================================================", flush=True)

        brand_folder = (
            "01_Deadstock_Tapes"
            if vid["brand"] == "Deadstock Tapes"
            else "02_Unaired_Case_Files"
        )
        dest_dir = out_root / brand_folder
        dest_dir.mkdir(parents=True, exist_ok=True)

        out_mp4 = dest_dir / vid["out_name"]
        yt_thumb = dest_dir / f"{vid_id}_YT_Thumb_1280x720.jpg"
        vert_cover = dest_dir / f"{vid_id}_Vertical_Cover_1080x1920.jpg"

        entry = {
            "id": vid_id,
            "title": title,
            "catalog_ids": sorted({s["catalog_id"] for s in vid["segments"]}),
            "mp4": str(out_mp4),
            "yt_thumb": str(yt_thumb),
            "vert_cover": str(vert_cover),
        }

        if args.thumbs_only:
            if out_mp4.exists():
                generate_thumbnails(vid, out_mp4, yt_thumb, vert_cover, inter_dir=inter_dir)
                print(f"  [+] Regenerated VCR OSD thumbnails for {vid_id}", flush=True)
            else:
                print(f"  [!] Skipping thumbnails for {vid_id}: rendered MP4 not found at {out_mp4}", flush=True)
            manifest_dict[vid_id] = entry
            continue

        if not args.force and out_mp4.exists() and out_mp4.stat().st_size > 1_000_000 and yt_thumb.exists():
            print(f"  [+] {out_mp4.name} already built ({out_mp4.stat().st_size / 1e6:.1f} MB), skipping render.", flush=True)
            manifest_dict[vid_id] = entry
            continue

        if args.force:
            for p in (
                inter_dir / f"{vid_id}_vo.mp3",
                inter_dir / f"{vid_id}_vo.srt",
                inter_dir / f"{vid_id}_captions.ass",
                inter_dir / f"{vid_id}_concat_raw.mp4",
                inter_dir / f"{vid_id}_concat.txt",
            ):
                p.unlink(missing_ok=True)

        # 1. Extract normalized segments & clean up raw master cache unless keep_raw is True
        seg_files: list[pathlib.Path] = []
        for s_i, seg in enumerate(vid["segments"]):
            seg_out = inter_dir / f"{vid_id}_seg_{s_i:02d}.mp4"
            if args.force or not (seg_out.exists() and seg_out.stat().st_size > 100_000):
                raw_path = download_raw(seg["drive_id"], seg["raw_name"], raw_cache=raw_cache)
                audio_bed = seg_files[0] if (seg.get("silent_source") and seg_files) else None
                extract_normalized_segment(raw_path, seg, seg_out, audio_bed_path=audio_bed)
                if not seg.get("keep_raw", False):
                    try:
                        raw_path.unlink(missing_ok=True)
                        print(f"  [-] Deleted raw cache {raw_path.name} to free disk space.", flush=True)
                    except OSError:
                        pass
            seg_files.append(seg_out)

        # 2. Concatenate normalized segments
        concat_list_txt = inter_dir / f"{vid_id}_concat.txt"
        concat_list_txt.write_text(
            "\n".join(f"file '{str(p).replace(chr(92), '/')}'" for p in seg_files),
            encoding="utf-8",
        )
        concat_mp4 = inter_dir / f"{vid_id}_concat_raw.mp4"
        cmd_concat = [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_list_txt),
            "-c", "copy", str(concat_mp4),
        ]
        run_cmd(cmd_concat, f"Concatenating {len(seg_files)} segments for {vid_id}")

        # 3. Generate neural documentary voiceover + dynamic per-video ASS captions
        vo_mp3 = inter_dir / f"{vid_id}_vo.mp3"
        vo_srt = inter_dir / f"{vid_id}_vo.srt"
        vo_ass = inter_dir / f"{vid_id}_captions.ass"
        generate_vo_and_ass(vid, vo_mp3, vo_srt, vo_ass)

        # 4. Render final 1080x1920 @ 59.94 fps Short
        render_final_short(vid, concat_mp4, vo_mp3, vo_ass, out_mp4)

        # 5. Generate YouTube 1280x720 Thumbnail & 1080x1920 Vertical Cover
        generate_thumbnails(vid, out_mp4, yt_thumb, vert_cover, inter_dir=inter_dir)

        print(f"  [SUCCESS] {out_mp4.name} ({out_mp4.stat().st_size / 1e6:.2f} MB) + Thumbnails ready!", flush=True)
        manifest_dict[vid_id] = entry

    # Preserve manifest ordering and any previously built entries
    final_manifest = [manifest_dict[v["id"]] for v in videos if v["id"] in manifest_dict]
    manifest_json = json.dumps(final_manifest, indent=2) + "\n"
    out_manifest_copy.write_text(manifest_json, encoding="utf-8")
    repo_output_manifest.write_text(manifest_json, encoding="utf-8")
    print(
        f"\nAll {len(final_manifest)} wave deliverables tracked in {repo_output_manifest} "
        f"(elapsed {(time.time() - t_start) / 60:.1f} minutes).",
        flush=True,
    )
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="FOX40 Broadcast Archive — Manifest-Driven Wave Video & Thumbnail Pipeline"
    )
    parser.add_argument(
        "--manifest",
        type=str,
        required=True,
        help="Path to external wave JSON manifest (e.g. manifests/wave2_case_files.json)",
    )
    parser.add_argument(
        "--video",
        type=str,
        default=None,
        help="Process single video ID or comma-separated list (e.g. UCF_06 or UCF_06,UCF_08)",
    )
    parser.add_argument(
        "--channel",
        type=str,
        default=None,
        help="Filter by channel: 1, 2, 'deadstock', or 'casefiles'",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force re-rendering even if output already exists",
    )
    parser.add_argument(
        "--thumbs-only",
        action="store_true",
        help="Regenerate only 1280x720 VCR OSD thumbnails and 1080x1920 vertical covers",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate manifest against catalog/master_catalog.json without downloading or rendering",
    )
    parser.add_argument(
        "--catalog",
        type=str,
        default=None,
        help="Optional override path to master_catalog.json (defaults to catalog/master_catalog.json)",
    )
    parser.add_argument(
        "--work-dir",
        type=str,
        default=None,
        help="Optional override staging directory for raw cache, intermediates, and rendered outputs",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    return run_pipeline(parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
