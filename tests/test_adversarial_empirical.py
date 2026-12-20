"""
Adversarial Stress-Testing & Empirical Verification Test Suite
FOX40 Broadcast Archive - Milestone 5
"""

import ast
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
READY_TO_POST = pathlib.Path(r"C:\Users\adam\AppData\Local\Temp\fox40_launch_wave1_build\ready_to_post")
FFPROBE_BIN = shutil.which("ffprobe") or r"C:\ProgramData\chocolatey\bin\ffprobe.exe"
FFMPEG_BIN = shutil.which("ffmpeg") or r"C:\ProgramData\chocolatey\bin\ffmpeg.exe"

def run_ffprobe_json(file_path):
    cmd = [
        FFPROBE_BIN,
        "-v", "error",
        "-show_format",
        "-show_streams",
        "-of", "json",
        str(file_path)
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(res.stdout)

def test_video_masters():
    print("=" * 70)
    print("SUITE 1: Video Master Empirical Challenge")
    print("=" * 70)
    
    videos = [
        # Deadstock Tapes
        READY_TO_POST / "01_Master_Tape_Vault_Launch" / "MTV_01_1989_Michael_Jordan_Uncut_Practice_5994fps.mp4",
        READY_TO_POST / "01_Master_Tape_Vault_Launch" / "MTV_02_2002_Kobe_Bryant_Shaq_vs_Kings_WCF_5994fps.mp4",
        READY_TO_POST / "01_Master_Tape_Vault_Launch" / "MTV_03_1990s_FOX_NFL_Sunday_Bradshaw_Howie_Long_5994fps.mp4",
        READY_TO_POST / "01_Master_Tape_Vault_Launch" / "MTV_04_2000_Air_Jordan_XI_XVI_Foot_Locker_Mall_Riot_5994fps.mp4",
        READY_TO_POST / "01_Master_Tape_Vault_Launch" / "MTV_05_1988_World_Series_As_Dodgers_and_80s_NFL_Gastineau_5994fps.mp4",
        # Unaired Case Files
        READY_TO_POST / "02_Unaired_Case_Files_Launch" / "UCF_01_1988_Dorothea_Puente_Trial_3D_Model_Body_Bags_5994fps.mp4",
        READY_TO_POST / "02_Unaired_Case_Files_Launch" / "UCF_02_1991_Sacramento_Good_Guys_Hostage_SWAT_Raid_5994fps.mp4",
        READY_TO_POST / "02_Unaired_Case_Files_Launch" / "UCF_03_2002_Jane_Doe_Dumpster_Forensic_Clay_Bust_5994fps.mp4",
        READY_TO_POST / "02_Unaired_Case_Files_Launch" / "UCF_04_1999_Sacramento_Synagogue_Arson_Terror_Case_5994fps.mp4",
        READY_TO_POST / "02_Unaired_Case_Files_Launch" / "UCF_05_California_Megafire_Carr_Inferno_DC10_Drop_Paradise_Drone_5994fps.mp4",
    ]
    
    results = []
    all_passed = True
    
    for v_path in videos:
        vid_id = v_path.name[:6]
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
        
        # Volumedetect
        vol_cmd = [
            FFMPEG_BIN, "-hide_banner",
            "-i", str(v_path),
            "-af", "volumedetect",
            "-vn", "-sn", "-dn",
            "-f", "null", "NUL"
        ]
        vol_res = subprocess.run(vol_cmd, capture_output=True, text=True)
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
        is_clean_audio = (max_vol is not None and max_vol <= 0.0 and mean_vol is not None and mean_vol > -30.0 and mean_vol < -15.0)
        
        pass_vid = is_prog and is_5994 and is_sync and is_stereo and is_vertical and is_clean_audio and is_yuv420p
        if not pass_vid:
            all_passed = False
            
        status = "PASS" if pass_vid else "FAIL"
        print(f"[{status}] {vid_id}: {width}x{height} {pix_fmt} | {r_fps} | field_order={field_order} | Audio {a_channels}ch {a_sample_rate}Hz | Sync delta: {sync_delta_ms:.2f}ms | Vol: mean={mean_vol}dB max={max_vol}dB")
        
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
            "is_stereo_48k": is_stereo
        })
        
    print(f"\nSuite 1 Overall: {'PASS' if all_passed else 'FAIL'}")
    return all_passed, results


SMPTE_TC_RE = re.compile(r"^TC \d{2}:[0-5]\d:[0-5]\d:\d{2}$")
SMPTE_LITERAL_RE = re.compile(r"\bTC\s+(\d{2}):(\d{2}):(\d{2}):(\d{2})\b")
BANNED_IMAGE_ENHANCE_ATTRS = ("Contrast", "Sharpness", "Color")
THUMB_FUNC_KEYWORDS = ("thumb", "vcr_osd", "vertical_cover")


def load_impact_font(size=118):
    candidates = [
        r"C:\Windows\Fonts\impact.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for fp in candidates:
        if pathlib.Path(fp).exists():
            return ImageFont.truetype(fp, size)
    return ImageFont.load_default()


def _extract_path_filename(node, path_vars):
    """Resolve a target filename from an AST expression passed to .save(...)."""
    if isinstance(node, ast.Name):
        return path_vars.get(node.id)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        if isinstance(node.right, ast.Constant) and isinstance(node.right.value, str):
            return node.right.value
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return pathlib.Path(node.value).name
    return None


def scan_scripts_for_policy_violations(script_paths):
    """
    Static QA guard scanning all scripts/*.py files for:
    1. Banned ImageEnhance.{Contrast,Sharpness,Color} calls.
    2. draw.ellipse / draw.arc calls scoped to thumbnail rendering functions.
    3. Invalid SMPTE timecode literals (MM >= 60 or SS >= 60).
    4. Duplicate target output filenames written across distinct scripts.
    """
    banned_enhance = []
    thumbnail_circle_calls = []
    invalid_timecodes = []
    target_writers = {}

    for script_path in sorted(script_paths):
        rel = str(script_path.relative_to(REPO_ROOT)) if script_path.is_relative_to(REPO_ROOT) else str(script_path)
        source = script_path.read_text(encoding="utf-8")

        # 3. Invalid SMPTE timecode literals (MM >= 60 or SS >= 60)
        for lineno, line in enumerate(source.splitlines(), 1):
            for match in SMPTE_LITERAL_RE.finditer(line):
                hh, mm, ss, ff = (int(g) for g in match.groups())
                if mm >= 60 or ss >= 60:
                    invalid_timecodes.append({
                        "script": rel,
                        "line": lineno,
                        "timecode": match.group(0),
                    })

        tree = ast.parse(source, filename=rel)

        # 1. Banned ImageEnhance.{Contrast,Sharpness,Color}
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "ImageEnhance"
                and node.attr in BANNED_IMAGE_ENHANCE_ATTRS
            ):
                banned_enhance.append({
                    "script": rel,
                    "line": node.lineno,
                    "filter": f"ImageEnhance.{node.attr}",
                })

        # 2. Scoped draw.ellipse / draw.arc ban in thumbnail rendering functions
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                fname_lower = node.name.lower()
                if any(kw in fname_lower for kw in THUMB_FUNC_KEYWORDS):
                    for sub in ast.walk(node):
                        if (
                            isinstance(sub, ast.Call)
                            and isinstance(sub.func, ast.Attribute)
                            and sub.func.attr in ("ellipse", "arc")
                        ):
                            thumbnail_circle_calls.append({
                                "script": rel,
                                "line": sub.lineno,
                                "function": node.name,
                                "call": sub.func.attr,
                            })

        # 4. Duplicate target output filenames written via .save(...) across scripts
        scopes = [tree] + [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        seen_writes = set()
        for scope in scopes:
            path_vars = {}
            for sub in ast.walk(scope):
                if isinstance(sub, ast.Assign) and len(sub.targets) == 1 and isinstance(sub.targets[0], ast.Name):
                    fname = _extract_path_filename(sub.value, path_vars)
                    if fname:
                        path_vars[sub.targets[0].id] = fname
            for sub in ast.walk(scope):
                if (
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Attribute)
                    and sub.func.attr == "save"
                    and sub.args
                ):
                    fname = _extract_path_filename(sub.args[0], path_vars)
                    if fname:
                        key = (fname, rel, sub.lineno)
                        if key not in seen_writes:
                            seen_writes.add(key)
                            target_writers.setdefault(fname, []).append({
                                "script": rel,
                                "line": sub.lineno,
                            })

    duplicate_output_targets = [
        {"filename": fname, "writers": writers}
        for fname, writers in sorted(target_writers.items())
        if len({w["script"] for w in writers}) > 1
    ]

    return {
        "scanned_scripts": [
            str(p.relative_to(REPO_ROOT)) if p.is_relative_to(REPO_ROOT) else str(p)
            for p in sorted(script_paths)
        ],
        "banned_enhance": banned_enhance,
        "thumbnail_circle_calls": thumbnail_circle_calls,
        "invalid_timecodes": invalid_timecodes,
        "duplicate_output_targets": duplicate_output_targets,
    }


def test_thumbnails():
    print("\n" + "=" * 70)
    print("SUITE 2: Thumbnail & Vertical Cover Specification Challenge")
    print("=" * 70)

    dt_dir = REPO_ROOT / "assets" / "thumbnails" / "deadstock_tapes"
    ucf_dir = REPO_ROOT / "assets" / "thumbnails" / "unaired_case_files"
    manifest_path = REPO_ROOT / "catalog" / "launch_wave1_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    all_passed = True
    results = {
        "manifest_config": [],
        "thumbnails": [],
        "covers": [],
        "badge_clearance": [],
        "static_qa_guards": {},
    }

    # 0. Verify manifest canonical Wave 1 config & valid SMPTE timecodes
    print("Checking catalog/launch_wave1_manifest.json canonical timecodes, hooks, and timestamps...")
    thumb_specs = []
    cover_files = []
    required_fields = ("thumb_tc", "thumb_hook", "yt_ts", "yt_fy", "vc_ts")

    if len(manifest) != 10:
        print(f"FAIL: Expected 10 Wave 1 manifest entries, found {len(manifest)}")
        all_passed = False

    for item in manifest:
        vid = item["id"]
        target_dir = dt_dir if vid.startswith("MTV_") else ucf_dir
        missing = [f for f in required_fields if f not in item]
        tc = item.get("thumb_tc", "")
        hook = item.get("thumb_hook", "")
        tc_valid = bool(SMPTE_TC_RE.match(tc))
        entry_ok = (not missing) and tc_valid and bool(hook)
        if not entry_ok:
            all_passed = False
        status = "PASS" if entry_ok else "FAIL"
        print(f"[{status}] {vid}: tc='{tc}' (valid={tc_valid}) | hook='{hook}' | missing={missing}")
        results["manifest_config"].append({
            "id": vid,
            "thumb_tc": tc,
            "thumb_hook": hook,
            "missing_fields": missing,
            "smpte_valid": tc_valid,
            "status": status,
        })
        thumb_specs.append((vid, target_dir / f"{vid}_YT_Thumb_1280x720.jpg", hook))
        cover_files.append(target_dir / f"{vid}_Vertical_Cover_1080x1920.jpg")

    # 1. Verify dimensions
    print("\nChecking 10 YouTube Thumbnails in assets/thumbnails/ (1280x720)...")
    for vid, tf, hook in thumb_specs:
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

    print("\nChecking 10 Vertical Covers in assets/thumbnails/ (1080x1920)...")
    for cf in cover_files:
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

    # 2. Duration badge clearance (shadow_x2 < 1180 and shadow_y2 <= 720)
    print("\nCalculating Mathematical Clearance for YouTube Duration Badge Zone (x < 1180, y <= 720)...")
    font = load_impact_font(118)
    dummy_img = Image.new("RGB", (1280, 720))
    dummy_draw = ImageDraw.Draw(dummy_img)

    for vid, tf, hook in thumb_specs:
        # Stroke width 8 with drop shadow offset (+9, +9)
        bbox = dummy_draw.textbbox((52, 558), hook, font=font, stroke_width=8)
        shadow_x2 = bbox[2] + 9
        shadow_y2 = bbox[3] + 9

        clearance_px = 1180 - shadow_x2
        y_clearance_px = 720 - shadow_y2
        is_clear = (shadow_x2 < 1180 and shadow_y2 <= 720)

        if not is_clear:
            all_passed = False

        status = "PASS" if is_clear else "FAIL"
        print(
            f"[{status}] {vid}: Hook='{hook}' -> x2={shadow_x2}px (x clearance {clearance_px}px), "
            f"y2={shadow_y2}px (y clearance {y_clearance_px}px)"
        )
        results["badge_clearance"].append({
            "vid": vid,
            "hook": hook,
            "hook_x2": shadow_x2,
            "hook_y2": shadow_y2,
            "badge_start_x": 1180,
            "frame_max_y": 720,
            "clearance_pixels": clearance_px,
            "y_clearance_pixels": y_clearance_px,
            "status": status,
        })

    # 3. Repo-wide static QA guards across all scripts/*.py files
    script_paths = sorted((REPO_ROOT / "scripts").glob("*.py"))
    print(f"\nRunning repo-wide static QA guards across {len(script_paths)} scripts in scripts/*.py...")
    qa = scan_scripts_for_policy_violations(script_paths)
    results["static_qa_guards"] = qa

    if qa["banned_enhance"]:
        for v in qa["banned_enhance"]:
            print(f"FAIL: Banned {v['filter']} found at {v['script']}:{v['line']}")
        all_passed = False
    else:
        print("[PASS] Zero banned ImageEnhance.{Contrast,Sharpness,Color} calls across scripts/*.py")

    if qa["thumbnail_circle_calls"]:
        for v in qa["thumbnail_circle_calls"]:
            print(f"FAIL: Banned draw.{v['call']} found in thumbnail function {v['function']} at {v['script']}:{v['line']}")
        all_passed = False
    else:
        print("[PASS] Zero draw.ellipse / draw.arc calls in thumbnail rendering functions across scripts/*.py")

    if qa["invalid_timecodes"]:
        for v in qa["invalid_timecodes"]:
            print(f"FAIL: Invalid SMPTE timecode '{v['timecode']}' at {v['script']}:{v['line']}")
        all_passed = False
    else:
        print("[PASS] Zero invalid SMPTE timecode literals across scripts/*.py")

    if qa["duplicate_output_targets"]:
        for dup in qa["duplicate_output_targets"]:
            locs = ", ".join(f"{w['script']}:{w['line']}" for w in dup["writers"])
            print(f"FAIL: Duplicate output target '{dup['filename']}' written by multiple scripts: {locs}")
        all_passed = False
    else:
        print("[PASS] Zero duplicate target output filenames across scripts/*.py")

    print(f"\nSuite 2 Overall: {'PASS' if all_passed else 'FAIL'}")
    return all_passed, results


def test_titling_and_hygiene():
    print("\n" + "=" * 70)
    print("SUITE 3: Titling & Branding Hygiene Challenge")
    print("=" * 70)
    
    all_passed = True
    results = {"manifest_titles": [], "posting_pack_titles": []}
    
    # 1. Check catalog/launch_wave1_manifest.json
    manifest_path = REPO_ROOT / "catalog" / "launch_wave1_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    
    allowed_franchise_tags = [
        "| B-Roll & Breds",
        "| The Tunnel Tape",
        "| The Raw Feed",
        "| Case Files"
    ]
    
    print("Checking manifest titles (<=52 chars, subject front-loaded in chars 1-32, ends with franchise tag)...")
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
            "status": status
        })

    # 2. Check docs/05_launch_wave1_posting_pack.md titles
    print("\nChecking docs/05_launch_wave1_posting_pack.md titles...")
    pack_text = (REPO_ROOT / "docs" / "05_launch_wave1_posting_pack.md").read_text(encoding="utf-8")
    
    matches = re.findall(r'Optimized Title[^\n]*\n\s*`([^`]+)`', pack_text)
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
            "status": status
        })
        
    # 3. Check DEADSTOCK spelling everywhere in active markdown and code
    print("\nChecking for incorrect 'DEAD STOCK' spelling across repo...")
    bad_deadstock = []
    for root, dirs, files in os.walk(REPO_ROOT):
        # Skip git, cache, tests, agents
        if any(ignored in root for ignored in [".git", "__pycache__", ".agents", ".explainers", "tests"]):
            continue
        for f in files:
            if f.endswith((".py", ".json", ".md", ".html")):
                fpath = pathlib.Path(root) / f
                content = fpath.read_text(encoding="utf-8", errors="ignore")
                for line_idx, line in enumerate(content.splitlines(), 1):
                    # Exclude the verification checklist line that says 'Zero instances of "Dead Stock" or "DEAD STOCK"'
                    if 'Zero instances of "Dead Stock"' in line:
                        continue
                    if re.search(r'\bDEAD\s+STOCK\b|\bDead\s+Stock\b', line):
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
    for root, dirs, files in os.walk(REPO_ROOT):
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


def test_py_compile():
    print("\n" + "=" * 70)
    print("SUITE 4: Python Scripts Compilation Challenge")
    print("=" * 70)
    
    scripts = [
        REPO_ROOT / "scripts" / "audit_all_74_vault_reels.py",
        REPO_ROOT / "scripts" / "build_distribution_pack.py",
        REPO_ROOT / "scripts" / "build_launch_wave1_videos.py",
        REPO_ROOT / "scripts" / "build_modern_2026_logos.py",
        REPO_ROOT / "scripts" / "inspect_bloopers_and_fire.py",
        REPO_ROOT / "scripts" / "rebuild_best_practice_thumbs_and_pages.py",
    ]
    
    all_passed = True
    results = []
    
    for s in scripts:
        cmd = [sys.executable, "-m", "py_compile", str(s)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        is_ok = (res.returncode == 0)
        if not is_ok:
            all_passed = False
            print(f"FAIL: {s.name} py_compile error:\n{res.stderr}")
        else:
            print(f"[PASS] {s.name}: exit code 0")
        results.append({"script": s.name, "exit_code": res.returncode, "status": "PASS" if is_ok else "FAIL"})
        
    print(f"\nSuite 4 Overall: {'PASS' if all_passed else 'FAIL'}")
    return all_passed, results


def main():
    print("STARTING EMPIRICAL VERIFICATION HARNESS")
    s1_pass, s1_res = test_video_masters()
    s2_pass, s2_res = test_thumbnails()
    s3_pass, s3_res = test_titling_and_hygiene()
    s4_pass, s4_res = test_py_compile()
    
    overall = s1_pass and s2_pass and s3_pass and s4_pass
    print("\n" + "=" * 70)
    print(f"FINAL VERDICT: {'PASS' if overall else 'FAIL'}")
    print("=" * 70)
    
    report = {
        "verdict": "PASS" if overall else "FAIL",
        "suite_1_video_masters": {"passed": s1_pass, "details": s1_res},
        "suite_2_thumbnails": {"passed": s2_pass, "details": s2_res},
        "suite_3_titling_hygiene": {"passed": s3_pass, "details": s3_res},
        "suite_4_py_compile": {"passed": s4_pass, "details": s4_res},
    }
    
    out_json = REPO_ROOT / "tests" / "test_results.json"
    out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Wrote test results to {out_json}")
    
    return 0 if overall else 1

if __name__ == "__main__":
    sys.exit(main())
