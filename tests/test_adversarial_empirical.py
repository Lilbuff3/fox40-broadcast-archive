"""
Adversarial Stress-Testing & Empirical Verification Test Suite
FOX40 Broadcast Archive - Manifest-Driven Cross-Platform QA Harness
"""

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
from PIL import Image, ImageDraw

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import _pipeline_common as common

DEFAULT_MANIFEST = REPO_ROOT / "catalog" / "launch_wave1_manifest.json"
FFPROBE_BIN = common.get_ffprobe_bin()
FFMPEG_BIN = common.get_ffmpeg_bin()

WAVE1_HOOKS = {
    "MTV_01": "UNAIRED 1989",
    "MTV_02": "2002 LOCKERS",
    "MTV_03": "OFF THE AIR",
    "MTV_04": "$160 RIOT",
    "MTV_05": "1988 TUNNEL",
    "UCF_01": "7 BODIES FOUND",
    "UCF_02": "41 HOSTAGES",
    "UCF_03": "JANE DOE TAPE",
    "UCF_04": "3 ARSON FIRES",
    "UCF_05": "DC-10 DROP",
}


def load_manifest(manifest_path: pathlib.Path) -> list[dict]:
    return json.loads(pathlib.Path(manifest_path).read_text(encoding="utf-8"))


def resolve_asset_path(
    entry_path: str,
    work_dir: pathlib.Path,
    fallback_dir: pathlib.Path | None = None,
) -> pathlib.Path:
    primary = common.resolve_manifest_path(entry_path, work_dir)
    if primary.exists():
        return primary
    nested = common.resolve_manifest_path(entry_path, work_dir / "ready_to_post")
    if nested.exists():
        return nested
    if fallback_dir is not None:
        fb = fallback_dir / pathlib.PurePosixPath(entry_path.replace("\\", "/")).name
        if fb.exists():
            return fb
    return primary


def run_ffprobe_json(file_path):
    cmd = [
        FFPROBE_BIN,
        "-v", "error",
        "-show_format",
        "-show_streams",
        "-of", "json",
        str(file_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=60)
    return json.loads(res.stdout)


def test_video_masters(manifest: list[dict], work_dir: pathlib.Path):
    print("=" * 70)
    print("SUITE 1: Video Master Empirical Challenge")
    print("=" * 70)

    results = []
    all_passed = True

    for item in manifest:
        vid_id = item["id"]
        v_path = resolve_asset_path(item["mp4"], work_dir)
        if not v_path.exists():
            print(f"FAIL: {vid_id} file does not exist at {v_path}")
            all_passed = False
            continue

        data = run_ffprobe_json(v_path)

        v_stream = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
        a_stream = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)

        if not v_stream:
            print(f"FAIL: {vid_id} missing video stream")
            all_passed = False
            continue
        if not a_stream:
            print(f"FAIL: {vid_id} missing audio stream")
            all_passed = False
            continue

        width = int(v_stream.get("width", 0))
        height = int(v_stream.get("height", 0))
        r_fps = v_stream.get("r_frame_rate", "")
        pix_fmt = v_stream.get("pix_fmt", "")
        field_order = v_stream.get("field_order", "")
        v_duration = float(v_stream.get("duration", 0.0))

        a_channels = int(a_stream.get("channels", 0))
        a_sample_rate = int(a_stream.get("sample_rate", 0))
        a_duration = float(a_stream.get("duration", 0.0))

        sync_delta_ms = abs(v_duration - a_duration) * 1000.0

        # Volumedetect using cross-platform os.devnull
        vol_cmd = [
            FFMPEG_BIN, "-hide_banner",
            "-i", str(v_path),
            "-af", "volumedetect",
            "-vn", "-sn", "-dn",
            "-f", "null", os.devnull,
        ]
        vol_res = subprocess.run(vol_cmd, capture_output=True, text=True, check=True, timeout=120)
        mean_vol_match = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", vol_res.stderr)
        max_vol_match = re.search(r"max_volume:\s*([-\d.]+)\s*dB", vol_res.stderr)
        mean_vol = float(mean_vol_match.group(1)) if mean_vol_match else None
        max_vol = float(max_vol_match.group(1)) if max_vol_match else None

        # Assertions
        is_prog = (field_order == "progressive")
        is_5994 = (r_fps == "60000/1001")
        is_sync = (sync_delta_ms <= 35.0)
        is_stereo = (a_channels == 2 and a_sample_rate == 48000)
        is_vertical = (width == 1080 and height == 1920)
        is_yuv420p = (pix_fmt == "yuv420p")
        is_clean_audio = (max_vol is not None and max_vol <= 0.0 and mean_vol is not None and -30.0 < mean_vol < -15.0)

        pass_vid = is_prog and is_5994 and is_sync and is_stereo and is_vertical and is_clean_audio and is_yuv420p
        if not pass_vid:
            all_passed = False

        status = "PASS" if pass_vid else "FAIL"
        print(
            f"[{status}] {vid_id}: {width}x{height} {pix_fmt} | {r_fps} | field_order={field_order} | "
            f"Audio {a_channels}ch {a_sample_rate}Hz | Sync delta: {sync_delta_ms:.2f}ms | "
            f"Vol: mean={mean_vol}dB max={max_vol}dB"
        )

        results.append({
            "id": vid_id,
            "file": v_path.name,
            "status": status,
            "width": width,
            "height": height,
            "pix_fmt": pix_fmt,
            "fps": r_fps,
            "field_order": field_order,
            "audio_channels": a_channels,
            "audio_sample_rate": a_sample_rate,
            "video_duration_s": v_duration,
            "audio_duration_s": a_duration,
            "sync_delta_ms": sync_delta_ms,
            "mean_volume_db": mean_vol,
            "max_volume_db": max_vol,
            "is_progressive": is_prog,
            "is_5994fps": is_5994,
            "is_sync_le_35ms": is_sync,
            "is_stereo_48k": is_stereo,
        })

    print(f"\nSuite 1 Overall: {'PASS' if all_passed else 'FAIL'}")
    return all_passed, results


def test_thumbnails(manifest: list[dict], work_dir: pathlib.Path, font_dir: str | None = None):
    print("\n" + "=" * 70)
    print("SUITE 2: Thumbnail & Vertical Cover Specification Challenge")
    print("=" * 70)

    dt_dir = REPO_ROOT / "assets" / "thumbnails" / "deadstock_tapes"
    ucf_dir = REPO_ROOT / "assets" / "thumbnails" / "unaired_case_files"

    all_passed = True
    results = {"thumbnails": [], "covers": [], "badge_clearance": []}

    thumb_specs = []
    cover_specs = []
    for item in manifest:
        vid = item["id"]
        fallback_dir = dt_dir if vid.startswith("MTV_") else ucf_dir
        tf = resolve_asset_path(item["yt_thumb"], work_dir, fallback_dir=fallback_dir)
        cf = resolve_asset_path(item["vert_cover"], work_dir, fallback_dir=fallback_dir)
        hook = item.get("thumb_hook") or WAVE1_HOOKS.get(vid, "UNAIRED")
        thumb_specs.append((vid, tf, hook))
        cover_specs.append((vid, cf))

    # 1. Verify dimensions
    print(f"Checking {len(thumb_specs)} YouTube Thumbnails (1280x720)...")
    for vid, tf, _hook in thumb_specs:
        if not tf.exists():
            print(f"FAIL: Thumbnail does not exist: {tf}")
            all_passed = False
            continue
        with Image.open(tf) as im:
            w, h = im.size
            is_ok = (w == 1280 and h == 720)
            if not is_ok:
                all_passed = False
            status = "PASS" if is_ok else "FAIL"
            print(f"[{status}] {tf.name}: {w}x{h}")
            results["thumbnails"].append({"vid": vid, "file": tf.name, "size": [w, h], "status": status})

    print(f"\nChecking {len(cover_specs)} Vertical Covers (1080x1920)...")
    for _vid, cf in cover_specs:
        if not cf.exists():
            print(f"FAIL: Cover does not exist: {cf}")
            all_passed = False
            continue
        with Image.open(cf) as im:
            w, h = im.size
            is_ok = (w == 1080 and h == 1920)
            if not is_ok:
                all_passed = False
            status = "PASS" if is_ok else "FAIL"
            print(f"[{status}] {cf.name}: {w}x{h}")
            results["covers"].append({"file": cf.name, "size": [w, h], "status": status})

    # 2. Duration badge clearance (x > 1180, y > 650)
    print("\nCalculating Mathematical Clearance for YouTube Duration Badge Zone (x > 1180, y > 650)...")
    font = common.load_font("impact", 118, font_dir=font_dir)
    dummy_img = Image.new("RGB", (1280, 720))
    dummy_draw = ImageDraw.Draw(dummy_img)

    for vid, _tf, hook in thumb_specs:
        bbox = dummy_draw.textbbox((52, 558), hook, font=font, stroke_width=8)
        shadow_x2 = bbox[2] + 9
        clearance_px = 1180 - shadow_x2
        is_clear = (shadow_x2 < 1180)

        if not is_clear:
            all_passed = False

        status = "PASS" if is_clear else "FAIL"
        print(f"[{status}] {vid}: Hook='{hook}' -> x2={shadow_x2}px | Badge Zone clearance: {clearance_px}px (min safe > 0)")
        results["badge_clearance"].append({
            "vid": vid,
            "hook": hook,
            "hook_x2": shadow_x2,
            "badge_start_x": 1180,
            "clearance_pixels": clearance_px,
            "status": status,
        })

    # 3. Code inspection for artificial filters in build_launch_wave1_videos.py
    print("\nAsserting zero contrast-boost or circle drawing code in build_launch_wave1_videos.py...")
    build_script = (REPO_ROOT / "scripts" / "build_launch_wave1_videos.py").read_text(encoding="utf-8")

    has_contrast = "ImageEnhance.Contrast" in build_script
    has_sharpness = "ImageEnhance.Sharpness" in build_script
    has_color = "ImageEnhance.Color" in build_script
    has_ellipse = re.search(r"draw\.ellipse\(|draw\.arc\(", build_script) is not None

    for flag, label in (
        (has_contrast, "ImageEnhance.Contrast"),
        (has_sharpness, "ImageEnhance.Sharpness"),
        (has_color, "ImageEnhance.Color"),
        (has_ellipse, "draw.ellipse / draw.arc"),
    ):
        if flag:
            print(f"FAIL: {label} found in build_launch_wave1_videos.py")
            all_passed = False
        else:
            print(f"[PASS] Zero {label} calls in build_launch_wave1_videos.py")

    print(f"\nSuite 2 Overall: {'PASS' if all_passed else 'FAIL'}")
    return all_passed, results


def test_titling_and_hygiene(manifest: list[dict], manifest_path: pathlib.Path):
    print("\n" + "=" * 70)
    print("SUITE 3: Titling & Branding Hygiene Challenge")
    print("=" * 70)

    all_passed = True
    results = {"manifest_titles": [], "manifest_paths": [], "posting_pack_titles": []}

    allowed_franchise_tags = [
        "| B-Roll & Breds",
        "| The Tunnel Tape",
        "| The Raw Feed",
        "| Case Files",
    ]

    print(f"Checking manifest ({manifest_path}) titles (<=52 chars, franchise tag) and portable paths...")
    for item in manifest:
        title = item["title"]
        length = len(title)
        has_tag = any(title.endswith(tag) for tag in allowed_franchise_tags)
        is_le_52 = (length <= 52)
        front_chars = title[:32]

        status = "PASS" if (is_le_52 and has_tag) else "FAIL"
        if status == "FAIL":
            all_passed = False
        print(f"[{status}] {item['id']} ({length} chars): '{title}' [Chars 1-32: '{front_chars}']")
        results["manifest_titles"].append({
            "id": item["id"],
            "title": title,
            "length": length,
            "has_franchise_tag": has_tag,
            "front_loaded_32": front_chars,
            "status": status,
        })

        for key in ("mp4", "yt_thumb", "vert_cover"):
            val = str(item.get(key, ""))
            is_portable = ("C:\\Users\\" not in val and "C:/Users/" not in val and not pathlib.PureWindowsPath(val).is_absolute() and not pathlib.PurePosixPath(val).is_absolute())
            if not is_portable:
                print(f"FAIL: Non-portable manifest path for {item['id']}.{key}: {val}")
                all_passed = False
            results["manifest_paths"].append({
                "id": item["id"],
                "key": key,
                "path": val,
                "status": "PASS" if is_portable else "FAIL",
            })

    # 2. Check docs/05_launch_wave1_posting_pack.md titles
    pack_path = REPO_ROOT / "docs" / "05_launch_wave1_posting_pack.md"
    if pack_path.exists():
        print("\nChecking docs/05_launch_wave1_posting_pack.md titles...")
        pack_text = pack_path.read_text(encoding="utf-8")
        matches = re.findall(r"Optimized Title[^\n]*\n\s*`([^`]+)`", pack_text)
        for t in matches:
            length = len(t)
            has_tag = any(t.endswith(tag) for tag in allowed_franchise_tags)
            is_le_52 = (length <= 52)
            status = "PASS" if (is_le_52 and has_tag) else "FAIL"
            if status == "FAIL":
                all_passed = False
            print(f"[{status}] ({length} chars): '{t}'")
            results["posting_pack_titles"].append({
                "title": t,
                "length": length,
                "has_franchise_tag": has_tag,
                "status": status,
            })

    # 3. Check DEADSTOCK spelling everywhere in active markdown and code
    print("\nChecking for incorrect 'DEAD STOCK' spelling across repo...")
    bad_deadstock = []
    for root, _dirs, files in os.walk(REPO_ROOT):
        if any(ignored in root for ignored in [".git", "__pycache__", ".agents", ".explainers", "tests"]):
            continue
        for f in files:
            if f.endswith((".py", ".json", ".md", ".html")):
                fpath = pathlib.Path(root) / f
                content = fpath.read_text(encoding="utf-8", errors="ignore")
                for line_idx, line in enumerate(content.splitlines(), 1):
                    if 'Zero instances of "Dead Stock"' in line:
                        continue
                    if re.search(r"\bDEAD\s+STOCK\b|\bDead\s+Stock\b", line):
                        bad_deadstock.append(f"{fpath.relative_to(REPO_ROOT)}:{line_idx}: {line.strip()}")

    if bad_deadstock:
        print(f"FAIL: Found {len(bad_deadstock)} instances of 'DEAD STOCK':")
        for b in bad_deadstock:
            print(f"  {b}")
        all_passed = False
    else:
        print("[PASS] Zero instances of 'DEAD STOCK' in active repository files.")

    # 4. Check for lingering @MasterTapeVault in active documentation
    print("\nChecking for lingering @MasterTapeVault in active repo files...")
    lingering_mtv = []
    for root, _dirs, files in os.walk(REPO_ROOT):
        if any(ignored in root for ignored in [".git", "__pycache__", ".agents", ".explainers", "tests"]):
            continue
        for f in files:
            if f.endswith((".py", ".json", ".md", ".html")):
                fpath = pathlib.Path(root) / f
                content = fpath.read_text(encoding="utf-8", errors="ignore")
                for line_idx, line in enumerate(content.splitlines(), 1):
                    if "@MasterTapeVault" in line or "@mastertapevault" in line:
                        lingering_mtv.append(f"{fpath.relative_to(REPO_ROOT)}:{line_idx}: {line.strip()}")

    if lingering_mtv:
        print(f"FAIL: Found {len(lingering_mtv)} lingering @MasterTapeVault references:")
        for l in lingering_mtv:
            print(f"  {l}")
        all_passed = False
    else:
        print("[PASS] Zero lingering @MasterTapeVault references across repo.")

    print(f"\nSuite 3 Overall: {'PASS' if all_passed else 'FAIL'}")
    return all_passed, results


def discover_python_files() -> list[pathlib.Path]:
    files = sorted((REPO_ROOT / "scripts").glob("*.py")) + sorted((REPO_ROOT / "tests").glob("*.py"))
    return files


def test_py_compile():
    print("\n" + "=" * 70)
    print("SUITE 4: Python Scripts & Tests Compilation Challenge")
    print("=" * 70)

    scripts = discover_python_files()
    all_passed = True
    results = []

    for s in scripts:
        cmd = [sys.executable, "-m", "py_compile", str(s)]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        is_ok = (res.returncode == 0)
        if not is_ok:
            all_passed = False
            print(f"FAIL: {s.relative_to(REPO_ROOT)} py_compile error:\n{res.stderr}")
        else:
            print(f"[PASS] {s.relative_to(REPO_ROOT)}: exit code 0")
        results.append({
            "script": s.relative_to(REPO_ROOT).as_posix(),
            "exit_code": res.returncode,
            "status": "PASS" if is_ok else "FAIL",
        })

    print(f"\nSuite 4 Overall: {'PASS' if all_passed else 'FAIL'}")
    return all_passed, results


def main(argv=None):
    parser = argparse.ArgumentParser(description="FOX40 Broadcast Archive - Empirical Verification Harness")
    parser.add_argument("--manifest", type=str, default=str(DEFAULT_MANIFEST), help="Path to wave manifest JSON")
    parser.add_argument("--work-dir", type=str, default=None, help="Build output root for rendered media (overrides FOX40_WORK_DIR)")
    parser.add_argument("--report-out", type=str, default=None, help="Optional path to write JSON test report (does not touch tests/test_results.json unless specified)")
    parser.add_argument("--skip-media", action="store_true", help="Skip Suite 1 ffprobe/ffmpeg media checks (for CI environments without rendered MP4s)")
    parser.add_argument("--font-dir", type=str, default=None, help="Optional font directory (overrides FOX40_FONT_DIR)")
    args = parser.parse_args(argv)

    manifest_path = pathlib.Path(args.manifest).expanduser()
    manifest = load_manifest(manifest_path)

    work_root = common.resolve_work_dir("fox40_launch_wave1_build", cli_work_dir=args.work_dir)
    work_dir = work_root if (work_root / "01_Master_Tape_Vault_Launch").is_dir() else (work_root / "ready_to_post")

    print("STARTING EMPIRICAL VERIFICATION HARNESS")
    if args.skip_media:
        print("=" * 70)
        print("SUITE 1: Video Master Empirical Challenge (SKIPPED via --skip-media)")
        print("=" * 70)
        s1_pass, s1_res = True, {"skipped": True}
    else:
        s1_pass, s1_res = test_video_masters(manifest, work_dir)

    s2_pass, s2_res = test_thumbnails(manifest, work_dir, font_dir=args.font_dir)
    s3_pass, s3_res = test_titling_and_hygiene(manifest, manifest_path)
    s4_pass, s4_res = test_py_compile()

    overall = s1_pass and s2_pass and s3_pass and s4_pass
    print("\n" + "=" * 70)
    print(f"FINAL VERDICT: {'PASS' if overall else 'FAIL'}")
    print("=" * 70)

    report = {
        "verdict": "PASS" if overall else "FAIL",
        "manifest": str(manifest_path),
        "skip_media": bool(args.skip_media),
        "suite_1_video_masters": {"passed": s1_pass, "details": s1_res},
        "suite_2_thumbnails": {"passed": s2_pass, "details": s2_res},
        "suite_3_titling_hygiene": {"passed": s3_pass, "details": s3_res},
        "suite_4_py_compile": {"passed": s4_pass, "details": s4_res},
    }

    if args.report_out:
        out_json = pathlib.Path(args.report_out).expanduser()
        common.atomic_write_json(out_json, report)
        print(f"Wrote test results to {out_json}")

    return 0 if overall else 1


if __name__ == "__main__":
    sys.exit(main())
