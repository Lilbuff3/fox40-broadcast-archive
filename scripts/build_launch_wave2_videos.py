"""
FOX40 Broadcast Archive — Quota-Driven Launch Wave 2 Deadstock Tapes Pipeline.

Usage examples:
  # Plan Wave 2 config from catalog, validate all gates, preview FFmpeg commands, and emit manifest:
  python3 scripts/build_launch_wave2_videos.py --plan --validate --dry-run --emit-manifest

  # Validate an existing config file:
  python3 scripts/build_launch_wave2_videos.py --config catalog/launch_wave2_config.json --validate

  # Render Wave 2 deliverables (Windows / production environment with gdrive, ffmpeg, edge-tts):
  python3 scripts/build_launch_wave2_videos.py --config catalog/launch_wave2_config.json
"""

from __future__ import annotations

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
from typing import Any

# Ensure sibling import works whether invoked as `python scripts/build_launch_wave2_videos.py`
# or `python -m scripts.build_launch_wave2_videos`.
SCRIPTS_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from deadstock_wave_pipeline import (  # noqa: E402
    DEADSTOCK_STYLE,
    DEFAULT_CATALOG_PATH,
    DEFAULT_WAVE1_MANIFEST_PATH,
    DEFAULT_WAVE2_CONFIG_PATH,
    DEFAULT_WAVE2_MANIFEST_PATH,
    REPO_ROOT,
    build_final_short_ffmpeg_cmd,
    build_segment_ffmpeg_cmd,
    emit_wave_manifest,
    load_master_catalog,
    load_prior_wave_coverage,
    plan_wave2_config,
    validate_wave_config,
)

GDRIVE_BIN = shutil.which("gdrive") or "gdrive"
FFMPEG_BIN = shutil.which("ffmpeg") or (
    r"C:\ProgramData\chocolatey\bin\ffmpeg.exe" if os.name == "nt" else "ffmpeg"
)
FFPROBE_BIN = shutil.which("ffprobe") or (
    r"C:\ProgramData\chocolatey\bin\ffprobe.exe" if os.name == "nt" else "ffprobe"
)
DRIVE_DEADSTOCK_FOLDER_ID = "1-OLu5WxkQIEDov_pwGEL-NYYDzVX7N01"
THUMB_DT_DIR = REPO_ROOT / "assets" / "thumbnails" / "deadstock_tapes"


def default_work_root() -> pathlib.Path:
    if os.name == "nt":
        return pathlib.Path(r"C:\Users\adam\AppData\Local\Temp\fox40_launch_wave2_build")
    return pathlib.Path(tempfile.gettempdir()) / "fox40_launch_wave2_build"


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


def generate_vo_and_ass(
    vid_spec: dict[str, Any],
    vo_mp3_path: pathlib.Path,
    srt_path: pathlib.Path,
    ass_path: pathlib.Path,
) -> None:
    voice = vid_spec.get("voice", DEADSTOCK_STYLE["voice"])
    cmd = [
        sys.executable,
        "-m",
        "edge_tts",
        "-v",
        voice,
        "--rate",
        "+6%",
        "-t",
        vid_spec["narration"],
        "--write-media",
        str(vo_mp3_path),
        "--write-subtitles",
        str(srt_path),
    ]
    run_cmd(cmd, f"Generating neural voiceover ({voice}) for {vid_spec['id']}")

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

    accent_ass = vid_spec.get("accent_ass", DEADSTOCK_STYLE["accent_ass"])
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
        r"\b(1980s|1989|1990s|2004|2005|Iverson|Bibby|Wallace|Motta|Tisdale|Peja|Montana|Mariucci|Sprewell|Richmond|2VUY|FOX40)\b",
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
        chunk_size = 5
        chunks = [" ".join(words[i : i + chunk_size]) for i in range(0, len(words), chunk_size)]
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
            ass_lines.append(f"Dialogue: 0,{fmt_ass_ts(cur_t)},{fmt_ass_ts(c_end)},Default,,0,0,0,,{styled_c}")
            cur_t = c_end

    ass_path.write_text("\n".join(ass_lines), encoding="utf-8")


def _get_font(name: str, size: int):
    from PIL import ImageFont

    paths = {
        "impact": r"C:\Windows\Fonts\impact.ttf",
        "bold": r"C:\Windows\Fonts\arialbd.ttf",
        "lucida": r"C:\Windows\Fonts\lucon.ttf",
    }
    p = paths.get(name, paths["bold"])
    if pathlib.Path(p).exists():
        return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def generate_thumbnails(
    vid_spec: dict[str, Any],
    final_short_path: pathlib.Path,
    yt_thumb_path: pathlib.Path,
    vert_cover_path: pathlib.Path,
    inter_dir: pathlib.Path,
) -> None:
    """
    Generate native broadcast gamma (Contrast=1.0) 1280x720 YouTube thumbnail with
    top-left VCR OSD ('PLAY' + geometric triangle + 'TC ...') and bottom-left yellow
    condensed hook (#FFE400) while keeping bottom-right clear, plus 1080x1920 vertical cover.
    """
    from PIL import Image, ImageDraw

    ts = float(vid_spec.get("thumb_ts", 8.0))
    fy = float(vid_spec.get("thumb_focus_y", 0.36))
    tc_str = vid_spec.get("thumb_tc", "TC 00:00:00:00")
    hook_text = vid_spec.get("thumb_hook", "UNAIRED")
    hook_rgb = tuple(vid_spec.get("thumb_hook_rgb", DEADSTOCK_STYLE["thumb_hook_rgb"]))

    tmp_jpg = inter_dir / f"_tmp_nat_{final_short_path.stem}_{ts:.1f}.jpg"
    cmd = [
        FFMPEG_BIN,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{ts:.2f}",
        "-i",
        str(final_short_path),
        "-vf",
        "crop=1080:810:0:420",
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(tmp_jpg),
    ]
    run_cmd(cmd, f"Extracting native broadcast still for {vid_spec['id']}")

    im = Image.open(tmp_jpg).convert("RGB")
    tmp_jpg.unlink(missing_ok=True)

    src_w, src_h = im.size
    target_h = 608
    y0 = max(0, min(src_h - target_h, int((src_h - target_h) * fy)))
    canvas = im.crop((0, y0, src_w, y0 + target_h)).resize((1280, 720), Image.Resampling.LANCZOS)

    w, h = canvas.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)

    for y in range(220):
        ty = 1.0 - (y / 220.0)
        for x in range(560):
            tx = 1.0 - (x / 560.0)
            a = int(115 * ((tx * ty) ** 1.4))
            if a > 0:
                odraw.point((x, y), fill=(0, 0, 0, a))

    for y in range(510, h):
        ty = (y - 510) / (h - 510)
        alpha = int(150 * (ty**1.5))
        odraw.line([(0, y), (w, y)], fill=(4, 6, 8, alpha))

    base = Image.alpha_composite(canvas.convert("RGBA"), overlay)
    draw = ImageDraw.Draw(base)

    # Top-left VCR OSD: PLAY + geometric triangle + TC
    f_osd = _get_font("lucida", 44)
    osd_x, osd_y = 52, 42
    for dx, dy in [(4, 4), (3, 3), (-2, -2), (2, -2), (-2, 2)]:
        draw.text((osd_x + dx, osd_y + dy), "PLAY", fill=(0, 0, 0, 240), font=f_osd)
    draw.text((osd_x, osd_y), "PLAY", fill=(246, 246, 246, 255), font=f_osd)

    bbox_play = draw.textbbox((osd_x, osd_y), "PLAY", font=f_osd)
    tri_x = bbox_play[2] + 22
    tri_y = osd_y + 6
    draw.polygon([(tri_x + 4, tri_y + 4), (tri_x + 4, tri_y + 36), (tri_x + 32, tri_y + 20)], fill=(0, 0, 0, 240))
    draw.polygon([(tri_x, tri_y), (tri_x, tri_y + 32), (tri_x + 28, tri_y + 16)], fill=(246, 246, 246, 255))

    tc_y = osd_y + 56
    for dx, dy in [(4, 4), (3, 3), (-2, -2), (2, -2), (-2, 2)]:
        draw.text((osd_x + dx, tc_y + dy), tc_str, fill=(0, 0, 0, 240), font=f_osd)
    draw.text((osd_x, tc_y), tc_str, fill=(246, 246, 246, 255), font=f_osd)

    # Bottom-left yellow condensed hook (bottom-right kept clear)
    f_hook = _get_font("impact", 118)
    hx, hy = 52, 558
    draw.text((hx + 9, hy + 9), hook_text, fill=(0, 0, 0, 255), font=f_hook, stroke_width=8, stroke_fill=(0, 0, 0, 255))
    draw.text((hx, hy), hook_text, fill=hook_rgb + (255,), font=f_hook, stroke_width=6, stroke_fill=(0, 0, 0, 255))

    base.convert("RGB").save(yt_thumb_path, quality=95)
    THUMB_DT_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(yt_thumb_path, THUMB_DT_DIR / yt_thumb_path.name)

    cmd_cover = [
        FFMPEG_BIN,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        "2.0",
        "-i",
        str(final_short_path),
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(vert_cover_path),
    ]
    run_cmd(cmd_cover, f"Extracting 1080x1920 Vertical Cover for {vid_spec['id']}")
    shutil.copy2(vert_cover_path, THUMB_DT_DIR / vert_cover_path.name)


def generate_dry_run_plan(
    config: dict[str, Any],
    work_root: pathlib.Path,
    video_filter: set[str] | None = None,
) -> list[dict[str, Any]]:
    """
    Build all FFmpeg commands (segment normalization + final vertical Short)
    for every matching deliverable without invoking external binaries.
    """
    raw_cache = work_root / "raw_cache"
    inter_dir = work_root / "intermediate"
    out_dir = work_root / "ready_to_post" / "01_Master_Tape_Vault_Launch"

    plans: list[dict[str, Any]] = []
    for vid in config["deliverables"]:
        vid_id = vid["id"]
        if video_filter and vid_id.upper() not in video_filter:
            continue

        seg_cmds: list[dict[str, Any]] = []
        for s_i, seg in enumerate(vid["segments"]):
            raw_path = raw_cache / seg.get("raw_name", f"{vid_id}_seg_{s_i:02d}.mov")
            seg_out = inter_dir / f"{vid_id}_seg_{s_i:02d}.mp4"
            cmd = build_segment_ffmpeg_cmd(raw_path, seg, seg_out, ffmpeg_bin=FFMPEG_BIN)
            seg_cmds.append(
                {
                    "segment_index": s_i,
                    "catalog_id": seg.get("catalog_id", vid["catalog_id"]),
                    "drive_id": seg["drive_id"],
                    "is_prerendered_master": bool(
                        seg.get("is_prerendered_master", vid.get("is_prerendered_master", False))
                    ),
                    "command": cmd,
                }
            )

        concat_mp4 = inter_dir / f"{vid_id}_concat_raw.mp4"
        vo_mp3 = inter_dir / f"{vid_id}_vo.mp3"
        vo_ass = inter_dir / f"{vid_id}_captions.ass"
        out_mp4 = out_dir / vid["out_name"]
        final_cmd = build_final_short_ffmpeg_cmd(
            vid, concat_mp4, vo_mp3, vo_ass, out_mp4, ffmpeg_bin=FFMPEG_BIN
        )

        plans.append(
            {
                "id": vid_id,
                "title": vid["title"],
                "franchise": vid["franchise"],
                "catalog_id": vid["catalog_id"],
                "is_prerendered_master": bool(vid.get("is_prerendered_master", False)),
                "prerendered_master_code": vid.get("prerendered_master_code"),
                "segment_commands": seg_cmds,
                "final_short_command": final_cmd,
            }
        )
    return plans


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="FOX40 Broadcast Archive — Quota-Driven Launch Wave 2 Deadstock Tapes Pipeline"
    )
    parser.add_argument(
        "--catalog",
        type=pathlib.Path,
        default=DEFAULT_CATALOG_PATH,
        help="Path to catalog/master_catalog.json",
    )
    parser.add_argument(
        "--wave1-manifest",
        type=pathlib.Path,
        default=DEFAULT_WAVE1_MANIFEST_PATH,
        help="Path to prior Wave 1 manifest JSON",
    )
    parser.add_argument(
        "--config",
        type=pathlib.Path,
        default=DEFAULT_WAVE2_CONFIG_PATH,
        help="Path to Wave 2 config JSON",
    )
    parser.add_argument(
        "--manifest-out",
        type=pathlib.Path,
        default=DEFAULT_WAVE2_MANIFEST_PATH,
        help="Path to write launch_wave2_manifest.json",
    )
    parser.add_argument(
        "--plan",
        action="store_true",
        help="Generate Wave 2 config from catalog/master_catalog.json and write to --config",
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="Run quota, Tier 1 priority, title, and safety validation only (unless combined with render)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and emit planned FFmpeg commands without downloading or rendering media",
    )
    parser.add_argument(
        "--emit-manifest",
        action="store_true",
        help="Write machine-readable launch_wave2_manifest.json even during --dry-run/--validate",
    )
    parser.add_argument(
        "--video",
        type=str,
        default=None,
        help="Comma-separated deliverable IDs to process (e.g. MTV_06,MTV_08)",
    )
    parser.add_argument("--force", action="store_true", help="Force re-rendering existing outputs")
    parser.add_argument("--thumbs-only", action="store_true", help="Regenerate only thumbnails & vertical covers")
    parser.add_argument("--work-root", type=pathlib.Path, default=None, help="Override temporary build directory")
    args = parser.parse_args(argv)

    catalog = load_master_catalog(args.catalog)
    prior_coverage = load_prior_wave_coverage([args.wave1_manifest])

    if args.plan or not args.config.exists():
        config = plan_wave2_config(args.catalog, args.wave1_manifest)
        args.config.parent.mkdir(parents=True, exist_ok=True)
        args.config.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
        print(f"[+] Wrote Wave 2 config ({len(config['deliverables'])} deliverables) -> {args.config}", flush=True)
    else:
        config = json.loads(args.config.read_text(encoding="utf-8"))

    # Mandatory pre-render validation gate
    result = validate_wave_config(config, catalog, prior_coverage=prior_coverage)
    if not result.valid:
        print(f"[!] Wave 2 validation FAILED with {len(result.errors)} error(s):", flush=True)
        for err in result.errors:
            prefix = f"[{err.deliverable_id}] " if err.deliverable_id else ""
            print(f"    - {err.code}: {prefix}{err.message}", flush=True)
        return 1

    print("[+] Wave 2 validation PASSED (0 violations)", flush=True)
    print(f"    Wave 2 franchise counts:     {result.franchise_counts}", flush=True)
    print(f"    Cumulative franchise counts: {result.cumulative_franchise_counts}", flush=True)
    print(f"    Tier 1 reels in Wave 2:      {result.tier1_produced_in_wave}", flush=True)

    work_root = args.work_root or default_work_root()
    out_root = work_root / "ready_to_post"
    video_filter = {x.strip().upper() for x in args.video.split(",") if x.strip()} if args.video else None

    if args.dry_run:
        plans = generate_dry_run_plan(config, work_root, video_filter=video_filter)
        for p in plans:
            mode = f"PRE-RENDERED ({p['prerendered_master_code']})" if p["is_prerendered_master"] else "INTERLACED (bwdif)"
            print(f"\n  [{p['id']}] {p['title']} | {mode}", flush=True)
            for sc in p["segment_commands"]:
                vf_idx = sc["command"].index("-vf") + 1
                print(f"    seg[{sc['segment_index']}] ({sc['catalog_id']}): -vf {sc['command'][vf_idx]}", flush=True)

    if args.emit_manifest or args.dry_run:
        manifest = emit_wave_manifest(config, out_root, prior_coverage=prior_coverage, status="planned")
        args.manifest_out.parent.mkdir(parents=True, exist_ok=True)
        args.manifest_out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        print(f"\n[+] Emitted Wave 2 manifest -> {args.manifest_out}", flush=True)

    if args.validate or args.dry_run or (args.plan and not args.force and not args.thumbs_only):
        return 0

    # Live render path
    raw_cache = work_root / "raw_cache"
    inter_dir = work_root / "intermediate"
    dest_dir = out_root / "01_Master_Tape_Vault_Launch"
    for d in (raw_cache, inter_dir, dest_dir):
        d.mkdir(parents=True, exist_ok=True)

    t_start = time.time()
    target_deliverables = [
        v for v in config["deliverables"] if not video_filter or v["id"].upper() in video_filter
    ]

    for idx, vid in enumerate(target_deliverables, 1):
        vid_id = vid["id"]
        print(f"\n[{idx}/{len(target_deliverables)}] RENDERING {vid_id}: {vid['out_name']}", flush=True)
        out_mp4 = dest_dir / vid["out_name"]
        yt_thumb = dest_dir / f"{vid_id}_YT_Thumb_1280x720.jpg"
        vert_cover = dest_dir / f"{vid_id}_Vertical_Cover_1080x1920.jpg"

        if args.thumbs_only:
            if out_mp4.exists():
                generate_thumbnails(vid, out_mp4, yt_thumb, vert_cover, inter_dir)
            continue

        if not args.force and out_mp4.exists() and out_mp4.stat().st_size > 1_000_000 and yt_thumb.exists():
            print(f"  [+] {out_mp4.name} already built, skipping.", flush=True)
            continue

        seg_files: list[pathlib.Path] = []
        for s_i, seg in enumerate(vid["segments"]):
            seg_out = inter_dir / f"{vid_id}_seg_{s_i:02d}.mp4"
            if args.force or not (seg_out.exists() and seg_out.stat().st_size > 100_000):
                raw_path = download_raw(seg["drive_id"], seg["raw_name"], raw_cache)
                audio_bed = seg_files[0] if (seg.get("silent_source") and seg_files) else None
                cmd = build_segment_ffmpeg_cmd(raw_path, seg, seg_out, ffmpeg_bin=FFMPEG_BIN, audio_bed_path=audio_bed)
                run_cmd(cmd, f"Extracting normalized segment {seg_out.name}")
                if not seg.get("keep_raw", False):
                    raw_path.unlink(missing_ok=True)
            seg_files.append(seg_out)

        concat_list = inter_dir / f"{vid_id}_concat.txt"
        concat_list.write_text(
            "\n".join(f"file '{str(p).replace(chr(92), '/')}'" for p in seg_files),
            encoding="utf-8",
        )
        concat_mp4 = inter_dir / f"{vid_id}_concat_raw.mp4"
        run_cmd(
            [FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(concat_mp4)],
            f"Concatenating {len(seg_files)} segments for {vid_id}",
        )

        vo_mp3 = inter_dir / f"{vid_id}_vo.mp3"
        vo_srt = inter_dir / f"{vid_id}_vo.srt"
        vo_ass = inter_dir / f"{vid_id}_captions.ass"
        generate_vo_and_ass(vid, vo_mp3, vo_srt, vo_ass)

        final_cmd = build_final_short_ffmpeg_cmd(vid, concat_mp4, vo_mp3, vo_ass, out_mp4, ffmpeg_bin=FFMPEG_BIN)
        run_cmd(final_cmd, f"Rendering final 59.94fps Short {out_mp4.name}")
        generate_thumbnails(vid, out_mp4, yt_thumb, vert_cover, inter_dir)

    manifest = emit_wave_manifest(config, out_root, prior_coverage=prior_coverage, status="rendered")
    args.manifest_out.parent.mkdir(parents=True, exist_ok=True)
    args.manifest_out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (out_root / "launch_wave2_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"\n[+] Wave 2 complete ({len(manifest['deliverables'])} deliverables, {(time.time() - t_start)/60:.1f} min).", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
