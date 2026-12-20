"""Empirical and unit tests for two-pass EBU R128 loudnorm mastering and QA gates."""

import importlib.util
import os
import pathlib
import shutil
import subprocess
import sys
import types
from unittest import mock

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
FFMPEG_BIN = shutil.which("ffmpeg")
FFPROBE_BIN = shutil.which("ffprobe")


def _optional_module_stubs():
    stubs = {"edge_tts": types.ModuleType("edge_tts")}
    try:
        import PIL  # noqa: F401
    except ImportError:
        pil_mod = types.ModuleType("PIL")
        for attr in ("Image", "ImageDraw", "ImageEnhance", "ImageFilter", "ImageFont"):
            setattr(pil_mod, attr, mock.MagicMock())
        stubs["PIL"] = pil_mod
    return stubs


def load_build_module(tmp_path):
    """Import scripts/build_launch_wave1_videos.py safely without requiring edge_tts or Windows paths."""
    mod_name = "build_launch_wave1_videos_under_test"
    spec = importlib.util.spec_from_file_location(
        mod_name, REPO_ROOT / "scripts" / "build_launch_wave1_videos.py"
    )
    module = importlib.util.module_from_spec(spec)
    orig_cwd = os.getcwd()
    try:
        os.chdir(tmp_path)
        with mock.patch.dict(sys.modules, _optional_module_stubs()):
            spec.loader.exec_module(module)
    finally:
        os.chdir(orig_cwd)
    return module


def load_empirical_module():
    mod_name = "test_adversarial_empirical_under_test"
    spec = importlib.util.spec_from_file_location(
        mod_name, REPO_ROOT / "tests" / "test_adversarial_empirical.py"
    )
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, _optional_module_stubs()):
        spec.loader.exec_module(module)
    return module


def generate_synthetic_inputs(tmp_path, duration_s=6.0):
    """Create a synthetic 59.94fps 1080x1920 concat MP4 (hot bed) and mono MP3 voiceover."""
    concat_mp4 = tmp_path / "concat.mp4"
    vo_mp3 = tmp_path / "vo.mp3"

    # Synthetic 59.94fps progressive video with loud stereo ambient bed
    subprocess.run(
        [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"testsrc2=size=1080x1920:rate=60000/1001:duration={duration_s}",
            "-f", "lavfi", "-i", f"anoisesrc=color=pink:amplitude=0.7:sample_rate=48000:duration={duration_s}",
            "-af", "pan=stereo|c0=c0|c1=c0",
            "-r", "60000/1001",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
            str(concat_mp4),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    # Synthetic mono voiceover speech-like tone burst at realistic TTS loudness (~-14 dBFS)
    vo_dur = max(1.0, duration_s - 1.0)
    subprocess.run(
        [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i",
            f"sine=frequency=220:sample_rate=48000:duration={vo_dur},"
            "volume='7.5*(0.5+0.5*sin(2*PI*3*t))':eval=frame",
            "-c:a", "libmp3lame", "-b:a", "128k", "-ac", "1", "-ar", "48000",
            str(vo_mp3),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return concat_mp4, vo_mp3


def test_parse_loudnorm_metrics_fail_fast(tmp_path):
    build_mod = load_build_module(tmp_path)

    with pytest.raises(RuntimeError, match="Failed to parse"):
        build_mod.parse_loudnorm_metrics("no json here")

    with pytest.raises(RuntimeError, match="Invalid JSON"):
        build_mod.parse_loudnorm_metrics('{"input_i": -18.5, bad}')

    with pytest.raises(RuntimeError, match="Missing required loudnorm pass 1 metric"):
        build_mod.parse_loudnorm_metrics('{"input_i": "-18.50"}')

    with pytest.raises(RuntimeError, match="Non-finite"):
        build_mod.parse_loudnorm_metrics(
            '{"input_i": "-inf", "input_tp": "-inf", "input_lra": "0.00", '
            '"input_thresh": "-inf", "target_offset": "0.00"}'
        )

    valid = build_mod.parse_loudnorm_metrics(
        '[Parsed_loudnorm_3 @ 0x1] {\n'
        '  "input_i" : "-18.50",\n'
        '  "input_tp" : "-0.20",\n'
        '  "input_lra" : "6.40",\n'
        '  "input_thresh" : "-28.80",\n'
        '  "target_offset" : "0.12"\n'
        '}\n'
    )
    assert valid == {
        "input_i": "-18.50",
        "input_tp": "-0.20",
        "input_lra": "6.40",
        "input_thresh": "-28.80",
        "target_offset": "0.12",
    }


@pytest.mark.skipif(not (FFMPEG_BIN and FFPROBE_BIN), reason="ffmpeg/ffprobe required")
def test_analyze_audio_loudness_checks_return_code():
    emp_mod = load_empirical_module()
    with pytest.raises(subprocess.CalledProcessError):
        emp_mod.analyze_audio_loudness("/nonexistent/path/to/video.mp4")


@pytest.mark.skipif(not (FFMPEG_BIN and FFPROBE_BIN), reason="ffmpeg/ffprobe required")
def test_two_pass_loudnorm_vs_clipped_baseline_qa_gate(tmp_path):
    build_mod = load_build_module(tmp_path)
    emp_mod = load_empirical_module()

    concat_mp4, vo_mp3 = generate_synthetic_inputs(tmp_path, duration_s=6.0)

    # 1. Verify pass 1 measurement parses real FFmpeg loudnorm JSON
    metrics = build_mod.measure_mixed_audio_loudness(concat_mp4, vo_mp3)
    for key in build_mod.LOUDNORM_REQUIRED_KEYS:
        assert key in metrics
        assert float(metrics[key]) == float(metrics[key])

    # 2. Render a legacy clipped master using alimiter=limit=0.95 (default auto-leveling)
    clipped_mp4 = tmp_path / "MTV_01_clipped.mp4"
    af_legacy = f"{build_mod.build_audio_mix_filtergraph()},alimiter=limit=0.95[aout]"
    subprocess.run(
        [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(concat_mp4),
            "-i", str(vo_mp3),
            "-filter_complex", af_legacy,
            "-map", "0:v", "-map", "[aout]",
            "-r", "60000/1001",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
            str(clipped_mp4),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    clipped_metrics = emp_mod.analyze_audio_loudness(clipped_mp4)
    assert clipped_metrics["max_volume_db"] > -0.5 or clipped_metrics["true_peak_dbtp"] > -1.0

    # 3. Render a two-pass linear loudnorm + aresample=48000 master
    mastered_mp4 = tmp_path / "MTV_01_mastered.mp4"
    af_pass2 = (
        f"{build_mod.build_audio_mix_filtergraph()},"
        f"loudnorm=I={build_mod.LOUDNORM_TARGET_I:g}:TP={build_mod.LOUDNORM_TARGET_TP:.1f}:"
        f"LRA={build_mod.LOUDNORM_TARGET_LRA:g}:"
        f"measured_I={metrics['input_i']}:"
        f"measured_TP={metrics['input_tp']}:"
        f"measured_LRA={metrics['input_lra']}:"
        f"measured_thresh={metrics['input_thresh']}:"
        f"offset={metrics['target_offset']}:"
        "linear=true,"
        "aresample=48000[aout]"
    )
    subprocess.run(
        [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(concat_mp4),
            "-i", str(vo_mp3),
            "-filter_complex", af_pass2,
            "-map", "0:v", "-map", "[aout]",
            "-r", "60000/1001",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart",
            str(mastered_mp4),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    # 4. Run Suite 1 QA gate on both clipped (expect FAIL) and mastered (expect PASS)
    mtv_dir = tmp_path / "01_Master_Tape_Vault_Launch"
    ucf_dir = tmp_path / "02_Unaired_Case_Files_Launch"
    mtv_dir.mkdir()
    ucf_dir.mkdir()

    expected_names = [
        (mtv_dir, "MTV_01_1989_Michael_Jordan_Uncut_Practice_5994fps.mp4"),
        (mtv_dir, "MTV_02_2002_Kobe_Bryant_Shaq_vs_Kings_WCF_5994fps.mp4"),
        (mtv_dir, "MTV_03_1990s_FOX_NFL_Sunday_Bradshaw_Howie_Long_5994fps.mp4"),
        (mtv_dir, "MTV_04_2000_Air_Jordan_XI_XVI_Foot_Locker_Mall_Riot_5994fps.mp4"),
        (mtv_dir, "MTV_05_1988_World_Series_As_Dodgers_and_80s_NFL_Gastineau_5994fps.mp4"),
        (ucf_dir, "UCF_01_1988_Dorothea_Puente_Trial_3D_Model_Body_Bags_5994fps.mp4"),
        (ucf_dir, "UCF_02_1991_Sacramento_Good_Guys_Hostage_SWAT_Raid_5994fps.mp4"),
        (ucf_dir, "UCF_03_2002_Jane_Doe_Dumpster_Forensic_Clay_Bust_5994fps.mp4"),
        (ucf_dir, "UCF_04_1999_Sacramento_Synagogue_Arson_Terror_Case_5994fps.mp4"),
        (ucf_dir, "UCF_05_California_Megafire_Carr_Inferno_DC10_Drop_Paradise_Drone_5994fps.mp4"),
    ]

    # Populate with clipped master -> Suite 1 MUST FAIL
    for d, name in expected_names:
        shutil.copyfile(clipped_mp4, d / name)
    emp_mod.READY_TO_POST = tmp_path
    clipped_passed, clipped_results = emp_mod.test_video_masters()
    assert clipped_passed is False
    assert len(clipped_results) == 10
    assert all(r["is_clean_audio"] is False for r in clipped_results)
    assert all("true_peak_dbtp" in r and "integrated_lufs" in r for r in clipped_results)

    # Populate with two-pass loudnorm master -> Suite 1 MUST PASS
    for d, name in expected_names:
        shutil.copyfile(mastered_mp4, d / name)
    mastered_passed, mastered_results = emp_mod.test_video_masters()
    assert mastered_passed is True
    assert len(mastered_results) == 10
    r0 = mastered_results[0]
    assert r0["status"] == "PASS"
    assert r0["is_clean_audio"] is True
    assert r0["max_volume_db"] <= -0.5
    assert r0["true_peak_dbtp"] <= -1.0
    assert -15.5 <= r0["integrated_lufs"] <= -12.5
    assert r0["sync_delta_ms"] <= 35.0
