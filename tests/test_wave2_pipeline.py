"""
Verification tests for the Launch Wave 2 Deadstock Tapes pipeline
(scripts/build_launch_wave2_videos.py and catalog/launch_wave2_manifest.json).
"""

import copy
import json
import pathlib
import re
import subprocess
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_launch_wave2_videos as wave2  # noqa: E402


def test_wave2_script_py_compile():
    script = REPO_ROOT / "scripts" / "build_launch_wave2_videos.py"
    res = subprocess.run([sys.executable, "-m", "py_compile", str(script)], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr


def test_wave2_lineup_count_and_franchise_quotas():
    assert 6 <= len(wave2.VIDEOS) <= 8
    counts = wave2.validate_wave2_lineup(wave2.VIDEOS, print_summary=False)
    assert counts["B-Roll & Breds"] >= 1
    assert counts["The Tunnel Tape"] >= 2
    assert counts["The Raw Feed"] >= 3


def test_wave2_required_assets_and_deinterlacing_rules():
    by_id = {v["id"]: v for v in wave2.VIDEOS}

    # 02A -> B-Roll & Breds, pre_deinterlaced_crop without bwdif
    v_02a = next(v for v in wave2.VIDEOS if any(s["raw_name"].startswith("02A_") for s in v["segments"]))
    assert v_02a["franchise"] == "B-Roll & Breds"
    for seg in v_02a["segments"]:
        vf = wave2.build_segment_vf(seg)
        assert seg.get("pre_deinterlaced_crop")
        assert "bwdif" not in vf

    # 03A -> The Tunnel Tape, pre_deinterlaced_crop without bwdif
    v_03a = next(v for v in wave2.VIDEOS if any(s["raw_name"].startswith("03A_") for s in v["segments"]))
    assert v_03a["franchise"] == "The Tunnel Tape"
    for seg in v_03a["segments"]:
        vf = wave2.build_segment_vf(seg)
        assert seg.get("pre_deinterlaced_crop")
        assert "bwdif" not in vf

    # 04A -> The Raw Feed, pre_deinterlaced_crop without bwdif
    v_04a = next(v for v in wave2.VIDEOS if any(s["raw_name"].startswith("04A_") for s in v["segments"]))
    assert v_04a["franchise"] == "The Raw Feed"
    for seg in v_04a["segments"]:
        vf = wave2.build_segment_vf(seg)
        assert seg.get("pre_deinterlaced_crop")
        assert "bwdif" not in vf

    # Sprewell vs Richmond clip inside BLOOPER1.mov (18:28-21:06 = 1108s-1266s) for The Raw Feed
    sprewell_vids = [
        v for v in wave2.VIDEOS
        if v["franchise"] == "The Raw Feed"
        and any(
            s["drive_id"] == "1oZA_GrAS169hvffUYnuQa5ccHLl3frwQ" and 1108.0 <= s["ss"] <= 1266.0
            for s in v["segments"]
        )
    ]
    assert len(sprewell_vids) >= 1

    # At least two tight 15-45s anchor outtake cuts from BLOOPER1-BLOOPER3
    blooper_outtake_vids = [
        v for v in wave2.VIDEOS
        if v["franchise"] == "The Raw Feed"
        and v not in sprewell_vids
        and all("BLOOPER" in s["raw_name"].upper() for s in v["segments"])
    ]
    assert len(blooper_outtake_vids) >= 2

    # Every BLOOPER1-3 segment must be 15-45s and apply bwdif=mode=1
    for v in wave2.VIDEOS:
        for seg in v["segments"]:
            if "BLOOPER" in seg["raw_name"].upper():
                assert 15.0 <= seg["t"] <= 45.0
                vf = wave2.build_segment_vf(seg)
                assert "bwdif=mode=1" in vf
                assert not seg.get("pre_deinterlaced_crop")

    # FOX40-0027 (Untitled 04.mov) for The Tunnel Tape with bwdif=mode=1
    v_0027 = next(
        v for v in wave2.VIDEOS
        if any(s["drive_id"] == "1rLgfQk9VuVzN6qYHrAzs9tWhkKy9qW-p" for s in v["segments"])
    )
    assert v_0027["franchise"] == "The Tunnel Tape"
    for seg in v_0027["segments"]:
        assert "bwdif=mode=1" in wave2.build_segment_vf(seg)

    # FOX40-0042 (ANNIVERSARY6) for The Tunnel Tape with bwdif=mode=1
    v_0042 = next(
        v for v in wave2.VIDEOS
        if any(s["drive_id"] == "1fL53Zo6jiyz0UQhkCvIioE7HSEz0j0gE" for s in v["segments"])
    )
    assert v_0042["franchise"] == "The Tunnel Tape"
    for seg in v_0042["segments"]:
        assert "bwdif=mode=1" in wave2.build_segment_vf(seg)

    assert len(by_id) == len(wave2.VIDEOS)


def test_validation_rejects_franchise_quota_deficit():
    # Drop all The Raw Feed videos except 2 -> violates The Raw Feed >= 3
    raw_seen = 0
    bad_lineup = []
    for v in copy.deepcopy(wave2.VIDEOS):
        if v["franchise"] == "The Raw Feed":
            raw_seen += 1
            if raw_seen > 2:
                continue
        bad_lineup.append(v)

    with pytest.raises(ValueError, match="Franchise quota failed for 'The Raw Feed'"):
        wave2.validate_wave2_lineup(bad_lineup, print_summary=False)


def test_validation_rejects_long_title_and_bad_suffix():
    bad_lineup = copy.deepcopy(wave2.VIDEOS)
    bad_lineup[0]["title"] = "A" * 40 + " | B-Roll & Breds"
    with pytest.raises(ValueError, match="violates <52-char rule"):
        wave2.validate_wave2_lineup(bad_lineup, print_summary=False)

    bad_suffix = copy.deepcopy(wave2.VIDEOS)
    bad_suffix[0]["title"] = "2004 Kings vs Pistons | Wrong Show"
    with pytest.raises(ValueError, match="must end with '\\| B-Roll & Breds'"):
        wave2.validate_wave2_lineup(bad_suffix, print_summary=False)


def test_validation_rejects_re_deinterlacing_pre_rendered_master():
    bad_lineup = copy.deepcopy(wave2.VIDEOS)
    bad_lineup[0]["segments"][0].pop("pre_deinterlaced_crop")
    with pytest.raises(ValueError, match="must set pre_deinterlaced_crop"):
        wave2.validate_wave2_lineup(bad_lineup, print_summary=False)


def test_validation_rejects_blooper_out_of_range_duration():
    bad_lineup = copy.deepcopy(wave2.VIDEOS)
    blooper_vid = next(v for v in bad_lineup if any("BLOOPER" in s["raw_name"].upper() for s in v["segments"]))
    blooper_vid["segments"][0]["t"] = 60.0
    with pytest.raises(ValueError, match="must be within 15-45s"):
        wave2.validate_wave2_lineup(bad_lineup, print_summary=False)


def test_validation_rejects_zanardi_and_tier3():
    bad_zanardi = copy.deepcopy(wave2.VIDEOS)
    bad_zanardi[3]["segments"][0]["drive_id"] = "1UnzmfwKXHscDIRyM880bIfd4z4KnediJ"
    bad_zanardi[3]["segments"][0]["raw_name"] = "FOR_KATIE__Zanardi_Crash_8092929.mov"
    with pytest.raises(ValueError, match="forbidden asset excluded from Wave 2"):
        wave2.validate_wave2_lineup(bad_zanardi, print_summary=False)

    # Tier 3 DODGERS.mov (FOX40-0634) must be rejected
    bad_tier3 = copy.deepcopy(wave2.VIDEOS)
    bad_tier3[-1]["segments"][0]["drive_id"] = "1qqMRQaaT-Wu-rB0JDS_6-FBYHK8AxNIy"
    bad_tier3[-1]["segments"][0]["raw_name"] = "FOR_KATIE__DODGERS_7400152.mov"
    with pytest.raises(ValueError, match="unvetted non-Tier 1/2 asset"):
        wave2.validate_wave2_lineup(bad_tier3, print_summary=False)


def test_dry_run_cli_output():
    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "build_launch_wave2_videos.py"), "--dry-run"],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    out = res.stdout
    assert "B-Roll & Breds: 1 (target >= 1) [OK]" in out
    assert "The Tunnel Tape: 3 (target >= 2) [OK]" in out
    assert "The Raw Feed: 4 (target >= 3) [OK]" in out
    assert "pre_deinterlaced_crop (NO bwdif)" in out
    assert "bwdif=mode=1:parity=-1:deint=0" in out


def test_wave2_manifest_schema_and_compliance():
    w1_path = REPO_ROOT / "catalog" / "launch_wave1_manifest.json"
    w2_path = REPO_ROOT / "catalog" / "launch_wave2_manifest.json"
    assert w2_path.exists()

    w1_data = json.loads(w1_path.read_text(encoding="utf-8"))
    w2_data = json.loads(w2_path.read_text(encoding="utf-8"))

    expected_keys = set(w1_data[0].keys())
    assert len(w2_data) == len(wave2.VIDEOS)

    allowed_tags = ("| B-Roll & Breds", "| The Tunnel Tape", "| The Raw Feed")
    for entry in w2_data:
        assert set(entry.keys()) == expected_keys
        assert len(entry["title"]) < 52
        assert any(entry["title"].endswith(tag) for tag in allowed_tags)
        assert entry["mp4"].endswith("_5994fps.mp4")
        assert entry["yt_thumb"].endswith("_YT_Thumb_1280x720.jpg")
        assert entry["vert_cover"].endswith("_Vertical_Cover_1080x1920.jpg")


def test_wave2_code_hygiene_rules():
    script_text = (REPO_ROOT / "scripts" / "build_launch_wave2_videos.py").read_text(encoding="utf-8")
    assert "ImageEnhance" not in script_text
    assert re.search(r"draw\.ellipse\(|draw\.arc\(", script_text) is None
    assert re.search(r"\bDEAD\s+STOCK\b|\bDead\s+Stock\b", script_text) is None
    assert "@MasterTapeVault" not in script_text
    assert "boxblur=10:2" in script_text
    assert "amix=inputs=2:duration=first:dropout_transition=2:normalize=0" in script_text
    assert "60000/1001" in script_text
