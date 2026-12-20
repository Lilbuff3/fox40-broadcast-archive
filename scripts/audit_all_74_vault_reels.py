import argparse
import concurrent.futures
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from PIL import Image, ImageDraw

try:
    from scripts import audio_utils
except ImportError:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import audio_utils

GDRIVE_BIN = shutil.which("gdrive") or "gdrive"
FFMPEG_BIN = audio_utils.get_ffmpeg_bin()
FFPROBE_BIN = audio_utils.get_ffprobe_bin()
REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG_PATH = REPO_ROOT / "catalog" / "master_catalog.json"
REPO_RESULTS_JSON = REPO_ROOT / "catalog" / "vault_75_audit_results.json"
DEFAULT_OUT_ROOT = (
    pathlib.Path(r"C:\Users\adam\AppData\Local\Temp\fox40_blooper_fire_audit")
    if os.name == "nt"
    else pathlib.Path(tempfile.gettempdir()) / "fox40_blooper_fire_audit"
)
OUT_ROOT = DEFAULT_OUT_ROOT
CONTACTS_DIR = OUT_ROOT / "contacts_75"
TEMP_DL_DIR = OUT_ROOT / "temp_dl"
RESULTS_JSON = OUT_ROOT / "vault_75_audit_results.json"

XDCAM_REAUDIT_NAME_RE = re.compile(
    r"^(FOX40_LIBRARIES__748_97(?:2[5-9]|3[0-9])_|FOX40_LIBRARIES__130_5951_01_9266876\.mov)"
)

ALREADY_DONE = {
    "1oZA_GrAS169hvffUYnuQa5ccHLl3frwQ", # BLOOPER1
    "1_lCA24WFToBkaM8OHIC9y_N8_Z1_bRrh", # BLOOPER2
    "1g_nzRBU5rPKW4fxXAq5enn7AcJEcUHud", # BLOOPER3
    "1goIqLQTDKdYu6q1JvvpMj4Zeb_rsiS_M", # Fire_File_Video
    "1NlFJDslffHq8szGOYF-rJKP0awNeGd97", # DJI_0007
    "14ao2wAJtb4NX55FqmNvF8OynO3CDdHET", # DJI_0011
    "11mptqIMSj8KcZdp_3SFtY-2ZtOkaEb8i", # PUENTE1
    "1Uzg5Olv1n36v3GBn5z5-fDuDg5XMTGbv", # CURTIS_DEAN_ANDERSON
    "1-cuJvcvm5Jq5gPFk-thFAHeAD-068cRX", # MARIO_GARCIA
    "1sj9MxQoXPOoAbxK7QTtIg8rPVlCmXrjS", # NOR_CAL_RAPIST
}

lock = threading.Lock()
results = {}


def _load_results(results_path):
    if results_path.exists():
        try:
            return json.loads(results_path.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def clean_slug(name):
    base = pathlib.Path(name).stem
    base = re.sub(r"[^A-Za-z0-9_-]+", "_", base)
    return base[:65]


def audit_local_media(video_path, asset, idx, total, contact_path, work_dir, t0=None):
    """Run full video + multi-stream audio audit and contact-sheet generation on a local file."""
    if t0 is None:
        t0 = time.time()
    did = asset["drive_id"]
    dname = asset["drive_name"]

    meta = audio_utils.probe_media_metadata(video_path, ffprobe_bin=FFPROBE_BIN)
    fmt = meta.get("format", {})
    dur = float(fmt.get("duration", 0.0) or 0.0)
    tags = fmt.get("tags", {})
    streams = meta.get("streams", [])
    v_s = next((s for s in streams if s.get("codec_type") == "video"), {})

    audio_audit = audio_utils.probe_audio_streams(
        video_path,
        probe_meta=meta,
        ffprobe_bin=FFPROBE_BIN,
        ffmpeg_bin=FFMPEG_BIN,
    )
    legacy_audio = audio_utils.summarize_primary_audio(audio_audit)

    # Extract 12 frames (4x3 grid of 480x270 tiles = 1920x810 + 50px header = 1920x860)
    num_frames = 12
    extracted = []
    for i in range(num_frames):
        ts = max(0.5, min(max(0.5, dur - 0.5), (dur * (i + 0.5)) / num_frames)) if dur > 1.0 else 0.0
        f_jpg = work_dir / f"f_{i:02d}.jpg"
        ff_cmd = [
            FFMPEG_BIN, "-y", "-ss", f"{ts:.2f}",
            "-i", str(video_path),
            "-vf", "bwdif=mode=0:parity=-1:deint=0,scale=480:270:force_original_aspect_ratio=decrease,pad=480:270:(ow-iw)/2:(oh-ih)/2",
            "-frames:v", "1", "-q:v", "3",
            str(f_jpg)
        ]
        subprocess.run(ff_cmd, capture_output=True)
        if f_jpg.exists():
            extracted.append((ts, f_jpg))

    if extracted:
        grid = Image.new("RGB", (480 * 4, 270 * 3 + 50), (18, 18, 22))
        draw = ImageDraw.Draw(grid)
        v_info = f"{v_s.get('codec_name','?')} {v_s.get('width','?')}x{v_s.get('height','?')} @ {v_s.get('r_frame_rate','?')} ({v_s.get('field_order','prog')})"
        a_info = audio_utils.format_audio_contact_summary(audio_audit)
        c_time = tags.get("creation_time", "unknown-date")[:19]
        loc = tags.get("location", "")
        header_txt = f"[{idx:02d}/{total}] {dname} | {dur/60:.1f}m ({dur:.0f}s) | {asset['size_display']} | {v_info} | Audio: {a_info} | TagDate: {c_time} {loc}"
        draw.text((12, 16), header_txt, fill=(255, 235, 100))

        for f_i, (ts, jpg_p) in enumerate(extracted[:12]):
            r = f_i // 4
            c = f_i % 4
            x0 = c * 480
            y0 = 50 + r * 270
            with Image.open(jpg_p) as im:
                grid.paste(im, (x0, y0))
            m_s = f"{int(ts//60):02d}:{int(ts%60):02d}"
            draw.rectangle([x0 + 6, y0 + 6, x0 + 96, y0 + 28], fill=(0, 0, 0))
            draw.text((x0 + 10, y0 + 9), f"#{f_i+1} {m_s}", fill=(255, 230, 0))
        contact_path.parent.mkdir(parents=True, exist_ok=True)
        grid.save(contact_path, quality=86)

    rec = {
        "index": idx,
        "drive_id": did,
        "drive_name": dname,
        "parent_folder": asset["parent_folder"],
        "size_display": asset["size_display"],
        "size_bytes": asset["size_bytes"],
        "duration_sec": round(dur, 2),
        "duration_min": round(dur / 60.0, 2),
        "video_codec": v_s.get("codec_name"),
        "codec_tag": v_s.get("codec_tag_string"),
        "width": v_s.get("width"),
        "height": v_s.get("height"),
        "fps": v_s.get("r_frame_rate"),
        "field_order": v_s.get("field_order"),
        # Legacy top-level audio fields preserved for backward compatibility
        "audio_codec": legacy_audio["audio_codec"],
        "audio_channels": legacy_audio["audio_channels"],
        "mean_volume": legacy_audio["mean_volume"],
        "max_volume": legacy_audio["max_volume"],
        # Multi-stream & per-channel audio audit metadata
        "audio_stream_count": audio_audit["audio_stream_count"],
        "audio_streams": audio_audit["audio_streams"],
        "active_audio_stream_indices": audio_audit["active_audio_stream_indices"],
        "creation_time": tags.get("creation_time"),
        "location": tags.get("location"),
        "contact_sheet": str(contact_path),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    return rec


def inspect_one(idx, total, asset, force=False, results_json=None, contacts_dir=None, temp_dl_dir=None):
    did = asset["drive_id"]
    dname = asset["drive_name"]
    slug = f"{idx:02d}_{clean_slug(dname)}"
    c_dir = contacts_dir or CONTACTS_DIR
    dl_dir = temp_dl_dir or TEMP_DL_DIR
    res_json = results_json or RESULTS_JSON
    contact_path = c_dir / f"contact_{slug}.jpg"

    existing = results.get(did)
    has_multistream = isinstance(existing, dict) and "audio_stream_count" in existing and "audio_streams" in existing
    if not force and existing and has_multistream and contact_path.exists():
        print(f"[{idx}/{total}] SKIP (cached): {dname}", flush=True)
        return existing

    work_dir = dl_dir / slug
    work_dir.mkdir(parents=True, exist_ok=True)
    video_path = work_dir / dname

    t0 = time.time()
    try:
        dl_cmd = [GDRIVE_BIN, "readonly", "download", did, "--out", str(video_path)]
        subprocess.run(dl_cmd, check=True, capture_output=True, text=True)

        rec = audit_local_media(video_path, asset, idx, total, contact_path, work_dir, t0=t0)
        with lock:
            results[did] = rec
            res_json.parent.mkdir(parents=True, exist_ok=True)
            res_json.write_text(json.dumps(results, indent=2), encoding="utf-8")

        print(
            f"[{idx:02d}/{total}] OK ({rec['elapsed_sec']}s): {dname} -> {rec['duration_min']:.1f}m, "
            f"{rec['width']}x{rec['height']}, streams={rec['audio_stream_count']}, "
            f"active={rec['active_audio_stream_indices']}, audio={rec['mean_volume']}/{rec['max_volume']}",
            flush=True,
        )
        return rec
    except Exception as e:
        print(f"[{idx:02d}/{total}] ERROR on {dname}: {e}", flush=True)
        return None
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def main():
    global OUT_ROOT, CONTACTS_DIR, TEMP_DL_DIR, RESULTS_JSON, results

    parser = argparse.ArgumentParser(description="FOX40 Broadcast Archive - Multi-Stream Vault Audio & Visual Audit")
    parser.add_argument(
        "--reaudit-xdcam",
        action="store_true",
        help="Re-audit only the 15 quarantined FOX40_LIBRARIES__748_9725..9739 clips and 130_5951_01_9266876.mov",
    )
    parser.add_argument(
        "--drive-ids",
        type=str,
        default=None,
        help="Comma-separated Drive IDs to audit specifically",
    )
    parser.add_argument("--force", action="store_true", help="Force re-inspection even if cached")
    parser.add_argument(
        "--results-json",
        type=pathlib.Path,
        default=None,
        help="Path to audit results JSON to load and update (defaults to OUT_ROOT/vault_75_audit_results.json, or catalog/vault_75_audit_results.json with --reaudit-xdcam)",
    )
    parser.add_argument("--out-root", type=pathlib.Path, default=None, help="Override temp/contact-sheet output directory")
    args = parser.parse_args()

    if args.out_root:
        OUT_ROOT = args.out_root
        CONTACTS_DIR = OUT_ROOT / "contacts_75"
        TEMP_DL_DIR = OUT_ROOT / "temp_dl"
    RESULTS_JSON = args.results_json or (REPO_RESULTS_JSON if args.reaudit_xdcam else OUT_ROOT / "vault_75_audit_results.json")

    CONTACTS_DIR.mkdir(parents=True, exist_ok=True)
    TEMP_DL_DIR.mkdir(parents=True, exist_ok=True)
    results = _load_results(RESULTS_JSON)

    assets = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    videos = [a for a in assets if a["drive_name"].lower().endswith((".mov", ".mp4", ".mxf", ".mpg", ".avi"))]

    drive_id_filter = None
    if args.drive_ids:
        drive_id_filter = {x.strip() for x in args.drive_ids.split(",") if x.strip()}

    if drive_id_filter:
        target_pool = [a for a in videos if a["drive_id"] in drive_id_filter]
    elif args.reaudit_xdcam:
        target_pool = [a for a in videos if XDCAM_REAUDIT_NAME_RE.match(a["drive_name"])]
    else:
        target_pool = [
            a for a in videos
            if a["drive_name"].startswith(("FOR_AMY", "FOR_KATIE", "Old_desktop_stuff__DJI"))
            or a["parent_folder"] == "06_Videos_Bloopers_and_Specials"
        ]

    seen = set()
    todo = []
    for a in target_pool:
        did = a["drive_id"]
        dn = a["drive_name"]
        if did in seen:
            continue
        if not (args.reaudit_xdcam or drive_id_filter):
            if did in ALREADY_DONE or "Untitled_" in dn:
                continue
        seen.add(did)
        todo.append(a)

    # Sort by size ascending so fast/medium files finish rapidly first, followed by 2-4GB files
    todo.sort(key=lambda x: x["size_bytes"])
    total = len(todo)
    force_flag = args.force or args.reaudit_xdcam
    print(f"Starting parallel visual & multi-stream audio audit of {total} reels ({sum(x['size_bytes'] for x in todo)/1e9:.2f} GB)...", flush=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = [
            ex.submit(
                inspect_one,
                i + 1,
                total,
                a,
                force=force_flag,
                results_json=RESULTS_JSON,
                contacts_dir=CONTACTS_DIR,
                temp_dl_dir=TEMP_DL_DIR,
            )
            for i, a in enumerate(todo)
        ]
        concurrent.futures.wait(futs)

    print(f"\nALL DONE! Completed {len(results)} tracked reels ({total} targeted). Results saved to {RESULTS_JSON}", flush=True)


if __name__ == "__main__":
    main()
