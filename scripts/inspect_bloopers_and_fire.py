import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from PIL import Image, ImageDraw

try:
    from scripts import audio_utils
except ImportError:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import audio_utils

GDRIVE_BIN = shutil.which("gdrive") or "gdrive"
FFMPEG_BIN = audio_utils.get_ffmpeg_bin()
FFPROBE_BIN = audio_utils.get_ffprobe_bin()
OUT_ROOT = (
    pathlib.Path(r"C:\Users\adam\AppData\Local\Temp\fox40_blooper_fire_audit")
    if os.name == "nt"
    else pathlib.Path(tempfile.gettempdir()) / "fox40_blooper_fire_audit"
)

TARGETS = [
    ("Fire_File_Video", "1goIqLQTDKdYu6q1JvvpMj4Zeb_rsiS_M", "FOR_KATIE__Fire_File_Video_7094994.mov"),
    ("Glass_Fire_Aerials", "1HplKLx0XdLMO8KE23yJ8Hk3aTP7Ga_iH", "NEWS_MEDIA__MORE_NAPA_COUNTY___GLASS_FIRE__AERIALS___NAPAVALLEYGLASSFIRE0927_11195751.mov"),
    ("DJI_0011_Drone", "14ao2wAJtb4NX55FqmNvF8OynO3CDdHET", "Old_desktop_stuff__DJI_0011_9223094.MOV"),
    ("DJI_0007_Drone", "1NlFJDslffHq8szGOYF-rJKP0awNeGd97", "Old_desktop_stuff__DJI_0007_9223095.MOV"),
    ("BLOOPER1", "1oZA_GrAS169hvffUYnuQa5ccHLl3frwQ", "FOR_KATIE__BLOOPER1_7290786.mov"),
]


def inspect_local_media(slug, video_path, sub_dir, contact_out_root=None):
    """Inspect all video and audio streams of a local media file and build its contact sheet."""
    sub_dir = pathlib.Path(sub_dir)
    sub_dir.mkdir(parents=True, exist_ok=True)
    out_root = pathlib.Path(contact_out_root) if contact_out_root else OUT_ROOT
    out_root.mkdir(parents=True, exist_ok=True)

    meta = audio_utils.probe_media_metadata(video_path, ffprobe_bin=FFPROBE_BIN)
    (sub_dir / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    fmt = meta.get("format", {})
    dur = float(fmt.get("duration", 0) or 0)
    tags = fmt.get("tags", {})
    streams = meta.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), {})

    audio_audit = audio_utils.probe_audio_streams(
        video_path,
        probe_meta=meta,
        ffprobe_bin=FFPROBE_BIN,
        ffmpeg_bin=FFMPEG_BIN,
    )
    (sub_dir / "audio_audit.json").write_text(json.dumps(audio_audit, indent=2), encoding="utf-8")

    print(f"Duration: {dur:.2f}s ({dur/60:.2f} min) | Size: {int(fmt.get('size', 0))/(1024*1024):.1f} MB", flush=True)
    print(f"Video: {v_stream.get('codec_name')} ({v_stream.get('codec_tag_string')}) {v_stream.get('width')}x{v_stream.get('height')} @ {v_stream.get('r_frame_rate')} fps | field_order={v_stream.get('field_order')}", flush=True)
    print(f"Format Tags: {tags}", flush=True)
    if audio_audit["audio_stream_count"] > 0:
        print(f"Audio Streams ({audio_audit['audio_stream_count']} total, active={audio_audit['active_audio_stream_indices']}):", flush=True)
        for a_s in audio_audit["audio_streams"]:
            status = "ACTIVE" if a_s["is_active"] else "SILENT"
            print(
                f"  [0:a:{a_s['audio_index']} / stream #{a_s['stream_index']}] {status} | "
                f"{a_s['codec']} {a_s['channels']}ch ({a_s['channel_mode']}) @ {a_s['sample_rate']}Hz | "
                f"mean={a_s['mean_volume']} max={a_s['max_volume']}",
                flush=True,
            )
            for ch in a_s.get("channel_volumes") or []:
                print(
                    f"    ch{ch['channel']}: mean={ch['mean_volume']} max={ch['max_volume']} active={ch['is_active']}",
                    flush=True,
                )
    else:
        print("Audio: NONE (Silent video)", flush=True)

    # Extract 12 evenly spaced frames
    num_frames = 12
    extracted = []
    for i in range(num_frames):
        ts = max(0.5, min(max(0.5, dur - 0.5), (dur * (i + 0.5)) / num_frames)) if dur > 1.0 else 0.0
        out_jpg = sub_dir / f"frame_{i+1:02d}_{int(ts):04d}s.jpg"
        ff_cmd = [
            FFMPEG_BIN, "-y", "-ss", f"{ts:.2f}",
            "-i", str(video_path),
            "-vf", "bwdif=mode=0:parity=-1:deint=0,scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2",
            "-frames:v", "1", "-q:v", "2",
            str(out_jpg)
        ]
        subprocess.run(ff_cmd, capture_output=True)
        if out_jpg.exists():
            extracted.append((ts, out_jpg))

    # Build 4x3 contact sheet
    if extracted:
        grid = Image.new("RGB", (640 * 4, 360 * 3), (15, 15, 15))
        draw = ImageDraw.Draw(grid)
        for idx, (ts, jpg_p) in enumerate(extracted[:12]):
            r = idx // 4
            c = idx % 4
            with Image.open(jpg_p) as im:
                grid.paste(im, (c * 640, r * 360))
            m_s = f"{int(ts//60):02d}:{int(ts%60):02d}"
            draw.rectangle([c * 640 + 8, r * 360 + 8, c * 640 + 130, r * 360 + 36], fill=(0, 0, 0))
            draw.text((c * 640 + 14, r * 360 + 12), f"#{idx+1} {m_s}", fill=(255, 230, 0))
        contact_path = out_root / f"contact_{slug}.jpg"
        grid.save(contact_path, quality=88)
        print(f"Saved contact sheet: {contact_path}", flush=True)

    return audio_audit


def inspect_target(slug, file_id, expected_name):
    print(f"\n================ {slug} ({file_id}) ================", flush=True)
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    sub_dir = OUT_ROOT / slug
    sub_dir.mkdir(parents=True, exist_ok=True)

    video_path = sub_dir / expected_name
    if not (video_path.exists() and video_path.stat().st_size > 1_000_000):
        dl_cmd = [GDRIVE_BIN, "readonly", "download", file_id, "--out", str(video_path)]
        print(f"Downloading {expected_name}...", flush=True)
        subprocess.run(dl_cmd, check=True)

    audio_audit = inspect_local_media(slug, video_path, sub_dir, contact_out_root=OUT_ROOT)

    # Delete temporary large .mov to save disk space
    try:
        video_path.unlink()
        print(f"Cleaned up temporary video: {video_path.name}", flush=True)
    except Exception as e:
        print(f"Warning cleaning {video_path}: {e}", flush=True)
    return audio_audit


if __name__ == "__main__":
    for slug, fid, name in TARGETS:
        inspect_target(slug, fid, name)
