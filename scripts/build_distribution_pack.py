import os
import re
import subprocess
import sys
import json
import tempfile
from pathlib import Path

import shutil

GDRIVE_CMD = shutil.which("gdrive") or "gdrive"
FFMPEG_CMD = shutil.which("ffmpeg") or r"C:\ProgramData\chocolatey\bin\ffmpeg.exe"
FFPROBE_CMD = shutil.which("ffprobe") or r"C:\ProgramData\chocolatey\bin\ffprobe.exe"
REPO_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = REPO_ROOT / "catalog" / "launch_wave1_manifest.json"
MASTER_CATALOG_PATH = REPO_ROOT / "catalog" / "master_catalog.json"
DERIVATIVES_INDEX_PATH = REPO_ROOT / "catalog" / "derivatives_index.json"
DEFAULT_STAGING_DIR = (
    Path(r"C:\Users\adam\AppData\Local\Temp\fox40_wave1_staging")
    if os.name == "nt"
    else Path(tempfile.gettempdir()) / "fox40_wave1_staging"
)
STAGING_DIR = Path(os.environ.get("FOX40_STAGING_DIR", str(DEFAULT_STAGING_DIR)))
RAW_DIR = STAGING_DIR / "raw"
OUT_DIR = STAGING_DIR / "ready_mp4"
DRIVE_DEST_FOLDER = "1n0tFUP97IYcJkpYrFCSkQDTO-9YrHq00"  # 08_Ready_For_YouTube_and_TikTok

# Curated Wave 1 Reels covering NBA/Jordan, 2000s Kings, 49ers, 1980s/90s Retro TV, and True Crime
WAVE1_JOBS = [
    {
        "slug": "01_1989_Michael_Jordan_vs_Kings",
        "drive_id": "1bBHLUU0QnRcwxtIFvFLHEJr58zW-0HF4",
        "raw_name": "FOR_AMY_2__Untitled_03_6039347.mov",
        "outputs": [
            {
                "name": "01A_1989_Michael_Jordan_Courtside_Only_16x9_Master_60fps.mp4",
                "ss": "52.5",
                "t": "36.6",
                "mode": "16x9_master",
            },
            {
                "name": "01B_1989_Michael_Jordan_Full_Reel_Motta_and_MJ_16x9_Master_60fps.mp4",
                "ss": "0",
                "t": "89.1",
                "mode": "16x9_master",
            },
            {
                "name": "01C_1989_Michael_Jordan_Courtside_B2B_Screener_Watermarked_60fps.mp4",
                "ss": "52.5",
                "t": "36.6",
                "mode": "16x9_screener",
                "label": "REEL ID: UNTITLED_03 (NOV 14 1989 BULLS AT KINGS) | ARCHIVAL SCREENER",
            },
            {
                "name": "01D_1989_Michael_Jordan_Courtside_9x16_Shorts_Reels_60fps.mp4",
                "ss": "52.5",
                "t": "36.6",
                "mode": "9x16_vertical",
            },
            {
                "name": "01E_1989_Michael_Jordan_and_Motta_65s_TikTok_CreatorRewards_9x16_60fps.mp4",
                "ss": "24.0",
                "t": "65.0",
                "mode": "9x16_vertical",
            },
        ],
    },
    {
        "slug": "02_2004_Kings_Bibby_PowderBlue_vs_Pistons",
        "drive_id": "1rdjYjWSegAETU0IqAwxMQ18ZVC3pGxXq",
        "raw_name": "FOR_KATIE__Untitled_05_8082294.mov",
        "outputs": [
            {
                "name": "02A_2004_Kings_Bibby_vs_Pistons_16x9_Master_60fps.mp4",
                "ss": None,
                "t": None,
                "mode": "16x9_master",
            },
            {
                "name": "02B_2004_Kings_Bibby_vs_Pistons_B2B_Screener_Watermarked_60fps.mp4",
                "ss": None,
                "t": None,
                "mode": "16x9_screener",
                "label": "REEL ID: KATIE_05 (2004-05 KINGS ROYALS THROWBACKS VS PISTONS) | SCREENER",
            },
            {
                "name": "02C_2004_Kings_Bibby_vs_Pistons_9x16_Vertical_60fps.mp4",
                "ss": None,
                "t": None,
                "mode": "9x16_vertical",
            },
        ],
    },
    {
        "slug": "03_2000s_Kings_vs_76ers_Allen_Iverson",
        "drive_id": "1w_bKc1LgWf49Of5teVCRpS2SJ4BK_rMD",
        "raw_name": "FOR_KATIE__Untitled_02_8082282.mov",
        "outputs": [
            {
                "name": "03A_2000s_Kings_vs_76ers_Iverson_16x9_Master_60fps.mp4",
                "ss": None,
                "t": None,
                "mode": "16x9_master",
            },
            {
                "name": "03B_2000s_Kings_vs_76ers_Iverson_9x16_Vertical_60fps.mp4",
                "ss": None,
                "t": None,
                "mode": "9x16_vertical",
            },
        ],
    },
    {
        "slug": "04_49ers_Coach_Steve_Mariucci",
        "drive_id": "1wJBQ1XI-shRLHTajO4TjHDeyc8XgWNCy",
        "raw_name": "FOR_KATIE__Untitled_08_7759698.mov",
        "outputs": [
            {
                "name": "04A_49ers_Steve_Mariucci_Press_Conf_16x9_Master_60fps.mp4",
                "ss": None,
                "t": None,
                "mode": "16x9_master",
            },
            {
                "name": "04B_49ers_Steve_Mariucci_Press_Conf_9x16_Vertical_60fps.mp4",
                "ss": None,
                "t": None,
                "mode": "9x16_vertical",
            },
        ],
    },
    {
        "slug": "05_1980s_KTXL_10_OClock_News_Promo",
        "drive_id": "1WGIIedHkwk0hdvPvj6vInz0NEg_zNPY4",
        "raw_name": "FOR_AMY_2__Untitled_01_6771327.mov",
        "outputs": [
            {
                "name": "05A_1980s_KTXL_10_OClock_News_Promo_16x9_Master_60fps.mp4",
                "ss": None,
                "t": None,
                "mode": "16x9_master",
            },
            {
                "name": "05B_1980s_KTXL_10_OClock_News_Promo_9x16_Vertical_60fps.mp4",
                "ss": None,
                "t": None,
                "mode": "9x16_vertical",
            },
        ],
    },
    {
        "slug": "06_1990s_FOX40_Kids_Club_Promo",
        "drive_id": "1Q2KI8PaeHG_rRbSXcJvsoF-AtaRQ4Ywu",
        "raw_name": "FOR_KATIE__FOX_KIDS_CLUB_7384004.mov",
        "outputs": [
            {
                "name": "06A_1990s_FOX40_Kids_Club_Promo_16x9_Master_60fps.mp4",
                "ss": None,
                "t": "90",
                "mode": "16x9_master",
            },
            {
                "name": "06B_1990s_FOX40_Kids_Club_Promo_9x16_Vertical_60fps.mp4",
                "ss": None,
                "t": "65",
                "mode": "9x16_vertical",
            },
        ],
    },
    {
        "slug": "07_1988_Dorothea_Puente_Excavation_Reel1",
        "drive_id": "11mptqIMSj8KcZdp_3SFtY-2ZtOkaEb8i",
        "raw_name": "FOR_AMY_2__PUENTE1_7228678.mov",
        "outputs": [
            {
                "name": "07A_1988_Dorothea_Puente_Excavation_Reel1_16x9_Master_60fps.mp4",
                "ss": "0",
                "t": "120",
                "mode": "16x9_master",
            },
            {
                "name": "07B_1988_Dorothea_Puente_Excavation_Reel1_B2B_Screener_Watermarked_60fps.mp4",
                "ss": "0",
                "t": "120",
                "mode": "16x9_screener",
                "label": "REEL ID: PUENTE_1 (NOV 1988 1426 F ST EXCAVATION) | ARCHIVAL SCREENER",
            },
            {
                "name": "07C_1988_Dorothea_Puente_Excavation_65s_TikTok_9x16_Vertical_60fps.mp4",
                "ss": "10",
                "t": "65",
                "mode": "9x16_vertical",
            },
        ],
    },
]


def run_cmd(cmd, desc):
    print(f"[*] {desc}...")
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"[!] Error in {desc}:\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}")
        return False, res.stdout + "\n" + res.stderr
    return True, res.stdout


def download_from_drive(drive_id, dest_path):
    if dest_path.exists() and dest_path.stat().st_size > 1000000:
        print(f"[+] Using cached {dest_path.name} ({dest_path.stat().st_size / 1e6:.1f} MB)")
        return True
    cmd = [GDRIVE_CMD, "readonly", "download", drive_id, "--out", str(dest_path)]
    ok, _ = run_cmd(cmd, f"Downloading {dest_path.name} ({drive_id})")
    return ok


def resolve_compliant_title(job_slug, output_name):
    """
    Resolves compliant <52 character title from catalog/launch_wave1_manifest.json
    based on job slug or deliverable output name.
    """
    if MANIFEST_PATH.exists():
        try:
            items = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
            for item in items:
                item_id = item.get("id", "")
                if item_id and (item_id in job_slug or item_id in output_name):
                    return item.get("title", "")
                if "Jordan" in job_slug and item_id == "MTV_01":
                    return item.get("title", "")
                if "Puente" in job_slug and item_id == "UCF_01":
                    return item.get("title", "")
        except Exception:
            pass
    clean = job_slug.replace("_", " ").strip()
    return clean[:51]


def build_filter(mode, label=None):
    if mode == "16x9_master":
        return (
            "bwdif=mode=1:parity=-1:deint=0,"
            "split=2[bg][fg];"
            "[bg]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=20:5,eq=brightness=-0.15[bgblur];"
            "[fg]scale=1440:1080:flags=lanczos,setsar=1[fgscale];"
            "[bgblur][fgscale]overlay=(W-w)/2:(H-h)/2,format=yuv420p"
        )
    elif mode == "16x9_screener":
        safe_label = (label or "CALIFORNIA BROADCAST VAULT | ARCHIVAL SCREENER").replace(":", r"\:")
        return (
            "bwdif=mode=1:parity=-1:deint=0,"
            "split=2[bg][fg];"
            "[bg]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=20:5,eq=brightness=-0.15[bgblur];"
            "[fg]scale=1440:1080:flags=lanczos,setsar=1[fgscale];"
            "[bgblur][fgscale]overlay=(W-w)/2:(H-h)/2,"
            "drawbox=x=0:y=ih-85:w=iw:h=65:color=black@0.65:t=fill,"
            f"drawtext=fontfile='C\\:/Windows/Fonts/arialbd.ttf':text='{safe_label}':fontcolor=white@0.90:fontsize=26:x=(w-text_w)/2:y=h-65,"
            "format=yuv420p"
        )
    elif mode == "9x16_vertical":
        return (
            "bwdif=mode=1:parity=-1:deint=0,"
            "split=2[bg][fg];"
            "[bg]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
            "boxblur=10:2,scale=1080:1920,eq=brightness=-0.18[bgblur];"
            "[fg]scale=1080:810:flags=lanczos,setsar=1[fgscale];"
            "[bgblur][fgscale]overlay=(W-w)/2:(H-h)/2,format=yuv420p"
        )
    raise ValueError(f"Unknown mode: {mode}")


def convert_clip(src_path, out_spec):
    out_path = OUT_DIR / out_spec["name"]
    if out_path.exists() and out_path.stat().st_size > 100000:
        print(f"[+] Already converted: {out_path.name}")
        return out_path

    vf = build_filter(out_spec["mode"], out_spec.get("label"))
    title = resolve_compliant_title(src_path.stem, out_spec["name"])
    cmd = [FFMPEG_CMD, "-y", "-hide_banner", "-loglevel", "error"]
    if out_spec.get("ss"):
        cmd.extend(["-ss", str(out_spec["ss"])])
    cmd.extend(["-i", str(src_path)])
    if out_spec.get("t"):
        cmd.extend(["-t", str(out_spec["t"])])

    cmd.extend([
        "-vf", vf,
        "-af", "aresample=48000,pan=stereo|c0=c0|c1=c0",
        "-r", "60000/1001",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "19",
        "-c:a", "aac",
        "-b:a", "256k",
        "-ac", "2",
        "-metadata", f"title={title}",
        "-movflags", "+faststart",
        str(out_path),
    ])
    ok, _ = run_cmd(cmd, f"Encoding {out_path.name}")
    return out_path if ok else None


def parse_uploaded_drive_id(upload_stdout):
    """Extract a Google Drive file ID from `gdrive mutate upload` output."""
    if not upload_stdout:
        return None
    try:
        parsed = json.loads(upload_stdout)
        if isinstance(parsed, dict):
            for key in ("id", "file_id", "drive_id"):
                if parsed.get(key):
                    return str(parsed[key])
    except Exception:
        pass
    for pattern in (
        r"(?:id|ID|Id)\s*[:=]\s*([A-Za-z0-9_-]{20,})",
        r"/file/d/([A-Za-z0-9_-]{20,})",
        r"\b([A-Za-z0-9_-]{25,})\b",
    ):
        match = re.search(pattern, upload_stdout)
        if match:
            return match.group(1)
    return None


def lookup_parent_catalog_id(parent_drive_id, catalog_path=MASTER_CATALOG_PATH):
    """Look up the canonical catalog_id (e.g. FOX40-0014) for a raw master drive_id."""
    if not Path(catalog_path).exists():
        return None
    catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8"))
    for entry in catalog:
        if entry.get("drive_id") == parent_drive_id:
            return entry.get("id")
    return None


def record_derivative(
    derivative_drive_id,
    filename,
    parent_drive_id,
    parent_raw_name=None,
    job_slug=None,
    mode=None,
    resolution=None,
    fps=59.94,
    duration_sec=None,
    catalog_path=MASTER_CATALOG_PATH,
    index_path=DERIVATIVES_INDEX_PATH,
):
    """Upsert an uploaded pre-rendered derivative in catalog/derivatives_index.json."""
    if not derivative_drive_id:
        raise ValueError("derivative_drive_id is required to record a derivative")

    parent_catalog_id = lookup_parent_catalog_id(parent_drive_id, catalog_path=catalog_path)
    if not parent_catalog_id:
        raise ValueError(
            f"Parent drive_id '{parent_drive_id}' not found in {catalog_path}"
        )

    index_file = Path(index_path)
    entries = []
    if index_file.exists():
        entries = json.loads(index_file.read_text(encoding="utf-8"))

    record = {
        "derivative_drive_id": derivative_drive_id,
        "filename": filename,
        "parent_catalog_id": parent_catalog_id,
        "parent_drive_id": parent_drive_id,
    }
    if parent_raw_name:
        record["parent_raw_name"] = parent_raw_name
    if job_slug:
        record["job_slug"] = job_slug
    if mode:
        record["mode"] = mode
    if resolution:
        record["resolution"] = resolution
    if fps is not None:
        record["fps"] = fps
    if duration_sec is not None:
        record["duration_sec"] = round(float(duration_sec), 3)

    updated = False
    for i, existing in enumerate(entries):
        if (
            existing.get("derivative_drive_id") == derivative_drive_id
            or existing.get("filename") == filename
        ):
            entries[i] = record
            updated = True
            break
    if not updated:
        entries.append(record)

    index_file.parent.mkdir(parents=True, exist_ok=True)
    index_file.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
    return record


def verify_mp4(mp4_path):
    cmd = [
        FFPROBE_CMD, "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate,codec_name,duration",
        "-of", "json",
        str(mp4_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode == 0:
        info = json.loads(res.stdout)
        streams = info.get("streams", [{}])
        if streams:
            s = streams[0]
            print(f"    Verified {mp4_path.name}: {s.get('width')}x{s.get('height')} @ {s.get('r_frame_rate')} fps ({s.get('codec_name')}, {float(s.get('duration', 0)):.1f}s, {mp4_path.stat().st_size / 1e6:.2f} MB)")
            return True
    return False


def upload_to_drive(mp4_path):
    cmd = [GDRIVE_CMD, "mutate", "upload", str(mp4_path), "--parent", DRIVE_DEST_FOLDER]
    ok, out = run_cmd(cmd, f"Uploading {mp4_path.name} to 08_Ready_For_YouTube_and_TikTok")
    if ok:
        print(f"    {out.strip()}")
        return True, parse_uploaded_drive_id(out)
    return False, None


def main():
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # Ensure gdrive is initialized
    subprocess.run([GDRIVE_CMD, "--version"], capture_output=True)

    generated_files = []
    for job in WAVE1_JOBS:
        raw_path = RAW_DIR / job["raw_name"]
        if not download_from_drive(job["drive_id"], raw_path):
            print(f"[!] Skipping job {job['slug']} due to download failure")
            continue

        for out_spec in job["outputs"]:
            mp4_path = convert_clip(raw_path, out_spec)
            if mp4_path and verify_mp4(mp4_path):
                ok, uploaded_id = upload_to_drive(mp4_path)
                if ok and uploaded_id:
                    resolution = "1080x1920" if out_spec["mode"] == "9x16_vertical" else "1920x1080"
                    duration_sec = float(out_spec["t"]) if out_spec.get("t") else None
                    record_derivative(
                        derivative_drive_id=uploaded_id,
                        filename=out_spec["name"],
                        parent_drive_id=job["drive_id"],
                        parent_raw_name=job["raw_name"],
                        job_slug=job["slug"],
                        mode=out_spec["mode"],
                        resolution=resolution,
                        fps=59.94,
                        duration_sec=duration_sec,
                    )
                generated_files.append(mp4_path.name)

        # Remove large raw file after converting its outputs to keep disk clean
        try:
            if raw_path.exists() and raw_path.stat().st_size > 200_000_000:
                raw_path.unlink()
                print(f"[*] Cleaned up temporary raw file {raw_path.name}")
        except Exception as e:
            print(f"[!] Warning cleaning up {raw_path.name}: {e}")

    print(f"\n=== COMPLETED WAVE 1 CONVERSION & UPLOAD ({len(generated_files)} files) ===")
    for fn in generated_files:
        print(f" - {fn}")


if __name__ == "__main__":
    main()
