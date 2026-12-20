"""
Empirical Integration & Unit Test Suite for the Pre-Render Mezzanine Audio
Normalization and Lossless Video Remux Ingest Pipeline.

Exercises REAL ffmpeg and ffprobe against synthetic broadcast media covering:
1. Lossless video stream-copy (-c:v copy) into QuickTime .mov for all 4 archive
   codecs: rawvideo (2vuy), prores, mpeg2video (xdv9), and h264.
2. Multi-stream XDCAM auditing (silent 0:a:0 + active 0:a:1/0:a:2 recovery,
   single active secondary track, and all-silent confirmed_silent quarantine).
3. Native stereo preservation vs. verified single-channel Betacam SP remapping.
4. Two-pass EBU R128 loudness normalization (-16 LUFS +/- 1.0 LU, <= -1.5 dBTP)
   for extreme low-audio ProRes (-60 dB, -48 dB) and clipping (0.0 dB) reels.
5. Zero-audio DJI drone silent stereo track synthesis matched to video duration.
6. Atomic catalog/vault_75_audit_results.json updates and mezzanine resolution.
7. Downstream renderers (build_launch_wave1_videos.py & build_distribution_pack.py)
   preserving L/R stereo separation, handling zero-audio raw fallbacks without
   crashing, and preserving the zero-apad rule in amix.
"""

from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import build_distribution_pack
import build_launch_wave1_videos
import ingest_mezzanine_audio as ingest
import mezzanine_utils

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")

pytestmark = pytest.mark.skipif(
    not (FFMPEG and FFPROBE), reason="ffmpeg and ffprobe are required for empirical media tests"
)


def _run_ffmpeg(args: list[str]) -> None:
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", *args]
    res = subprocess.run(cmd, capture_output=True, text=True)
    assert res.returncode == 0, f"ffmpeg failed: {' '.join(cmd)}\nSTDERR:\n{res.stderr}"


def _probe_json(path: pathlib.Path) -> dict:
    cmd = [FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(res.stdout)


def _channel_volumes(path: pathlib.Path) -> tuple[float | None, float | None]:
    """Returns (left_mean_db, right_mean_db) for stream 0:a:0."""
    ch0_mean, _ = ingest._run_volumedetect_filter(path, "0:a:0", "pan=mono|c0=c0,volumedetect", [(0.0, None)], ffmpeg_bin=FFMPEG)
    ch1_mean, _ = ingest._run_volumedetect_filter(path, "0:a:0", "pan=mono|c0=c1,volumedetect", [(0.0, None)], ffmpeg_bin=FFMPEG)
    return ch0_mean, ch1_mean


def _channel_diff_db(path: pathlib.Path) -> float | None:
    """Measures L-R difference signal mean volume (if L==R, difference is silent / None or < -80 dB)."""
    diff_mean, _ = ingest._run_volumedetect_filter(
        path, "0:a:0", "pan=mono|c0=c0-c1,volumedetect", [(0.0, None)], ffmpeg_bin=FFMPEG
    )
    return diff_mean


@pytest.mark.parametrize(
    "codec_label,v_args,expected_codec",
    [
        ("2vuy", ["-s", "720x486", "-r", "30000/1001", "-c:v", "rawvideo", "-pix_fmt", "uyvy422", "-vtag", "2vuy"], "rawvideo"),
        ("prores", ["-s", "720x486", "-r", "30000/1001", "-c:v", "prores", "-profile:v", "2", "-pix_fmt", "yuv422p10le"], "prores"),
        ("xdv9", ["-s", "1280x720", "-r", "60000/1001", "-c:v", "mpeg2video", "-b:v", "12M", "-vtag", "xdv9"], "mpeg2video"),
        ("h264", ["-s", "1280x720", "-r", "30000/1001", "-c:v", "libx264", "-pix_fmt", "yuv420p"], "h264"),
    ],
)
def test_lossless_mov_container_compatibility_all_codecs(tmp_path, codec_label, v_args, expected_codec):
    src = tmp_path / f"src_{codec_label}.mov"
    out = tmp_path / f"out_{codec_label}__MEZZ_48k_24b_ST.mov"

    _run_ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=duration=3:size=720x486:rate=30000/1001",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=3",
        "-f", "lavfi", "-i", "sine=frequency=880:sample_rate=48000:duration=3",
        "-filter_complex", "[1:a][2:a]amerge=inputs=2,volume=-20dB[a]",
        "-map", "0:v:0", "-map", "[a]",
        *v_args,
        "-c:a", "pcm_s24le", "-ar", "48000", "-ac", "2",
        str(src),
    ])

    result = ingest.ingest_local_file(src, out, ffprobe_bin=FFPROBE, ffmpeg_bin=FFMPEG)
    ver = result["verification"]
    assert ver["verified"], f"Verification failed for {codec_label}: {ver['errors']}"
    assert ver["video_codec"] == expected_codec
    assert ver["audio_codec"] == "pcm_s24le"
    assert ver["audio_sample_rate"] == 48000
    assert ver["audio_channels"] == 2
    assert result["routing"]["mode"] == "preserve_native_stereo"


def test_xdcam_multistream_recovery_merge_two_secondary_tracks(tmp_path):
    """Silent 0:a:0 (-87 dB) + active 0:a:1 and 0:a:2 mono tracks -> merged stereo & recovered."""
    src = tmp_path / "FOX40_LIBRARIES__130_5951_01_9266876.mov"
    out = tmp_path / "FOX40_LIBRARIES__130_5951_01_9266876__MEZZ_48k_24b_ST.mov"

    _run_ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=duration=4:size=1280x720:rate=60000/1001",
        "-f", "lavfi", "-i", "anoisesrc=d=4:c=white:r=48000:a=0.00005",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=4",
        "-f", "lavfi", "-i", "sine=frequency=660:sample_rate=48000:duration=4",
        "-filter_complex", "[2:a]volume=-22dB[a1];[3:a]volume=-22dB[a2]",
        "-map", "0:v:0", "-map", "1:a:0", "-map", "[a1]", "-map", "[a2]",
        "-c:v", "mpeg2video", "-b:v", "12M", "-vtag", "xdv9",
        "-c:a", "pcm_s16be", "-ar", "48000", "-ac", "1",
        str(src),
    ])

    result = ingest.ingest_local_file(src, out, drive_name=src.name, ffprobe_bin=FFPROBE, ffmpeg_bin=FFMPEG)
    assert result["audit"]["audio_stream_count"] == 3
    assert result["audit"]["audio_streams_audit"][0]["is_active"] is False
    assert result["audit"]["audio_streams_audit"][1]["is_active"] is True
    assert result["audit"]["audio_streams_audit"][2]["is_active"] is True
    assert result["routing"]["mode"] == "merge_mono_streams"
    assert result["routing"]["source_streams"] == [1, 2]
    assert result["routing"]["secondary_track_recovered"] is True
    assert result["quarantine_reevaluation"] == "recovered_secondary_audio"
    assert result["verification"]["verified"] is True
    # Confirm L/R channels carry distinct signals (440 Hz vs 660 Hz)
    diff_db = _channel_diff_db(out)
    assert diff_db is not None and diff_db > -30.0


def test_xdcam_multistream_single_active_secondary_track(tmp_path):
    """Silent 0:a:0 + single active 0:a:1 -> centered to stereo & recovered."""
    src = tmp_path / "FOX40_LIBRARIES__748_9725_01_9345668.mov"
    out = tmp_path / "FOX40_LIBRARIES__748_9725_01_9345668__MEZZ_48k_24b_ST.mov"

    _run_ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=duration=4:size=1280x720:rate=60000/1001",
        "-f", "lavfi", "-i", "anoisesrc=d=4:c=white:r=48000:a=0.00005",
        "-f", "lavfi", "-i", "sine=frequency=500:sample_rate=48000:duration=4",
        "-filter_complex", "[2:a]volume=-20dB[a1]",
        "-map", "0:v:0", "-map", "1:a:0", "-map", "[a1]",
        "-c:v", "mpeg2video", "-b:v", "12M", "-vtag", "xdv9",
        "-c:a", "pcm_s16be", "-ar", "48000", "-ac", "1",
        str(src),
    ])

    result = ingest.ingest_local_file(src, out, drive_name=src.name, ffprobe_bin=FFPROBE, ffmpeg_bin=FFMPEG)
    assert result["routing"]["mode"] == "center_single_mono"
    assert result["routing"]["source_streams"] == [1]
    assert result["quarantine_reevaluation"] == "recovered_secondary_audio"
    assert result["verification"]["verified"] is True
    l_db, r_db = _channel_volumes(out)
    assert l_db is not None and r_db is not None and abs(l_db - r_db) < 0.5


def test_xdcam_all_silent_confirmed_silent(tmp_path):
    """All XDCAM streams below -70 dB -> verified_silence & confirmed_silent."""
    src = tmp_path / "FOX40_LIBRARIES__748_9730_01_9345707.mov"
    out = tmp_path / "FOX40_LIBRARIES__748_9730_01_9345707__MEZZ_48k_24b_ST.mov"

    _run_ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=duration=3:size=1280x720:rate=60000/1001",
        "-f", "lavfi", "-i", "anoisesrc=d=3:c=white:r=48000:a=0.00004",
        "-f", "lavfi", "-i", "anoisesrc=d=3:c=white:r=48000:a=0.00004",
        "-map", "0:v:0", "-map", "1:a:0", "-map", "2:a:0",
        "-c:v", "mpeg2video", "-b:v", "12M", "-vtag", "xdv9",
        "-c:a", "pcm_s16be", "-ar", "48000", "-ac", "1",
        str(src),
    ])

    result = ingest.ingest_local_file(src, out, drive_name=src.name, ffprobe_bin=FFPROBE, ffmpeg_bin=FFMPEG)
    assert result["routing"]["mode"] == "verified_silence"
    assert result["quarantine_reevaluation"] == "confirmed_silent"
    assert result["verification"]["verified"] is True
    assert result["verification"]["audio_codec"] == "pcm_s24le"
    assert result["verification"]["audio_channels"] == 2
    assert result["verification"]["audio_sample_rate"] == 48000


def test_betacam_single_channel_duplication_vs_native_stereo(tmp_path):
    """Single-channel Betacam SP duplicates active Ch0; native stereo preserves L/R separation."""
    beta_src = tmp_path / "betacam_single_ch.mov"
    beta_out = tmp_path / "betacam_single_ch__MEZZ_48k_24b_ST.mov"
    _run_ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=duration=4:size=720x486:rate=30000/1001",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=4",
        "-f", "lavfi", "-i", "anoisesrc=d=4:c=white:r=48000:a=0.00003",
        "-filter_complex", "[1:a]volume=-18dB[ch0];[ch0][2:a]amerge=inputs=2[a]",
        "-map", "0:v:0", "-map", "[a]",
        "-c:v", "prores", "-profile:v", "2",
        "-c:a", "pcm_s24le", "-ar", "48000", "-ac", "2",
        str(beta_src),
    ])

    beta_res = ingest.ingest_local_file(beta_src, beta_out, ffprobe_bin=FFPROBE, ffmpeg_bin=FFMPEG)
    assert beta_res["routing"]["mode"] == "duplicate_left_to_stereo"
    assert beta_res["verification"]["verified"] is True
    l_db, r_db = _channel_volumes(beta_out)
    assert l_db is not None and r_db is not None and abs(l_db - r_db) < 0.5

    stereo_src = tmp_path / "native_stereo.mov"
    stereo_out = tmp_path / "native_stereo__MEZZ_48k_24b_ST.mov"
    _run_ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=duration=4:size=720x486:rate=30000/1001",
        "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000:duration=4",
        "-f", "lavfi", "-i", "sine=frequency=990:sample_rate=48000:duration=4",
        "-filter_complex", "[1:a][2:a]amerge=inputs=2,volume=-20dB[a]",
        "-map", "0:v:0", "-map", "[a]",
        "-c:v", "prores", "-profile:v", "2",
        "-c:a", "pcm_s24le", "-ar", "48000", "-ac", "2",
        str(stereo_src),
    ])

    stereo_res = ingest.ingest_local_file(stereo_src, stereo_out, ffprobe_bin=FFPROBE, ffmpeg_bin=FFMPEG)
    assert stereo_res["routing"]["mode"] == "preserve_native_stereo"
    assert stereo_res["verification"]["verified"] is True
    diff_db = _channel_diff_db(stereo_out)
    assert diff_db is not None and diff_db > -25.0


@pytest.mark.parametrize(
    "case_name,vol_filter",
    [
        ("low_audio_prores_60db", "volume=-39dB"),
        ("low_audio_prores_48db", "volume=-27dB"),
        ("clipping_reel_0db", "volume=+22dB,alimiter=limit=1.0"),
    ],
)
def test_loudness_normalization_extremes(tmp_path, case_name, vol_filter):
    """Low-audio ProRes (-60 dB, -48 dB) and clipping reels (0.0 dB) hit -16 LUFS +/-1 LU and <= -1.5 dBTP."""
    src = tmp_path / f"{case_name}.mov"
    out = tmp_path / f"{case_name}__MEZZ_48k_24b_ST.mov"

    _run_ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=duration=5:size=720x486:rate=30000/1001",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=5",
        "-f", "lavfi", "-i", "sine=frequency=660:sample_rate=48000:duration=5",
        "-filter_complex", f"[1:a][2:a]amerge=inputs=2,{vol_filter}[a]",
        "-map", "0:v:0", "-map", "[a]",
        "-c:v", "prores", "-profile:v", "2",
        "-c:a", "pcm_s24le", "-ar", "48000", "-ac", "2",
        str(src),
    ])

    result = ingest.ingest_local_file(src, out, ffprobe_bin=FFPROBE, ffmpeg_bin=FFMPEG)
    ver = result["verification"]
    assert ver["verified"], f"{case_name} failed verification: {ver['errors']}"
    lufs = ver["loudness"]["integrated_lufs"]
    tp = ver["loudness"]["true_peak_dbtp"]
    assert lufs is not None and abs(lufs - (-16.0)) <= 1.0, f"{case_name} LUFS={lufs}"
    assert tp is not None and tp <= -1.45, f"{case_name} TP={tp}"


def test_zero_audio_dji_drone_synthesizes_duration_matched_stereo_silence(tmp_path):
    """Zero-audio DJI H.264 reel gets 48 kHz 24-bit stereo pcm_s24le matching video duration."""
    src = tmp_path / "Old_desktop_stuff__DJI_0013_9223096.MOV"
    out = tmp_path / "Old_desktop_stuff__DJI_0013_9223096__MEZZ_48k_24b_ST.mov"

    _run_ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=duration=4:size=1280x720:rate=30000/1001",
        "-an",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        str(src),
    ])

    result = ingest.ingest_local_file(src, out, drive_name=src.name, ffprobe_bin=FFPROBE, ffmpeg_bin=FFMPEG)
    assert result["audit"]["audio_stream_count"] == 0
    assert result["routing"]["mode"] == "synthesize_silence"
    ver = result["verification"]
    assert ver["verified"] is True
    assert ver["audio_codec"] == "pcm_s24le"
    assert ver["audio_sample_rate"] == 48000
    assert ver["audio_channels"] == 2
    assert ver["sync_delta_ms"] <= 50.0


def test_catalog_update_and_mezzanine_resolution_with_raw_fallback(tmp_path):
    """Verifies atomic catalog updates and mezzanine-first resolution with raw fallback."""
    cat_path = tmp_path / "vault_75_audit_results.json"
    raw_id = "RAW_DRIVE_ID_12345"
    mezz_id = "MEZZ_DRIVE_ID_67890"
    cat_path.write_text(
        json.dumps({raw_id: {"drive_id": raw_id, "drive_name": "FOR_KATIE__TEST_REEL.mov"}}),
        encoding="utf-8",
    )

    # Before ingest -> falls back to raw
    resolved_id, resolved_name, is_mezz = mezzanine_utils.resolve_source_asset(
        raw_id, "FOR_KATIE__TEST_REEL.mov", catalog_path=cat_path
    )
    assert (resolved_id, resolved_name, is_mezz) == (raw_id, "FOR_KATIE__TEST_REEL.mov", False)

    # Simulate verified ingest result
    fake_result = {
        "mezzanine_filename": "FOR_KATIE__TEST_REEL__MEZZ_48k_24b_ST.mov",
        "audit": {"audio_stream_count": 1, "audio_streams_audit": [{"audio_stream_ordinal": 0, "is_active": True}]},
        "routing": {"mode": "preserve_native_stereo"},
        "verification": {
            "verified": True,
            "audio_codec": "pcm_s24le",
            "audio_sample_rate": 48000,
            "audio_channels": 2,
            "loudness": {"integrated_lufs": -16.0, "true_peak_dbtp": -1.6, "verified": True},
        },
        "quarantine_reevaluation": None,
    }
    ingest.update_catalog_entry(
        cat_path, raw_id, fake_result, mezzanine_drive_id=mezz_id, mezzanine_folder_id="MEZZ_FOLDER_ID"
    )

    # After ingest -> resolves to verified mezzanine by default
    resolved_id, resolved_name, is_mezz = mezzanine_utils.resolve_source_asset(
        raw_id, "FOR_KATIE__TEST_REEL.mov", catalog_path=cat_path
    )
    assert (resolved_id, resolved_name, is_mezz) == (mezz_id, "FOR_KATIE__TEST_REEL__MEZZ_48k_24b_ST.mov", True)

    # With prefer_mezzanine=False -> falls back to raw
    resolved_id, resolved_name, is_mezz = mezzanine_utils.resolve_source_asset(
        raw_id, "FOR_KATIE__TEST_REEL.mov", catalog_path=cat_path, prefer_mezzanine=False
    )
    assert (resolved_id, resolved_name, is_mezz) == (raw_id, "FOR_KATIE__TEST_REEL.mov", False)


def test_downstream_renderers_preserve_stereo_and_survive_zero_audio(tmp_path, monkeypatch):
    """
    Verifies build_launch_wave1_videos.extract_normalized_segment and
    build_distribution_pack.convert_clip preserve L/R stereo separation on
    mezzanine inputs AND do not crash on un-ingested zero-audio raw files.
    """
    stereo_mezz = tmp_path / "stereo_mezz__MEZZ_48k_24b_ST.mov"
    _run_ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=duration=3:size=720x486:rate=30000/1001",
        "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000:duration=3",
        "-f", "lavfi", "-i", "sine=frequency=990:sample_rate=48000:duration=3",
        "-filter_complex", "[1:a][2:a]amerge=inputs=2,volume=+5dB[a]",
        "-map", "0:v:0", "-map", "[a]",
        "-c:v", "prores", "-profile:v", "2",
        "-c:a", "pcm_s24le", "-ar", "48000", "-ac", "2",
        str(stereo_mezz),
    ])

    zero_audio_raw = tmp_path / "raw_zero_audio_drone.mov"
    _run_ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=duration=3:size=1280x720:rate=30000/1001",
        "-an",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        str(zero_audio_raw),
    ])

    # 1. build_launch_wave1_videos.extract_normalized_segment
    seg_stereo_out = tmp_path / "wave1_seg_stereo.mp4"
    build_launch_wave1_videos.extract_normalized_segment(
        stereo_mezz, {"ss": 0.0, "t": 2.0}, seg_stereo_out
    )
    assert seg_stereo_out.exists()
    diff_db = _channel_diff_db(seg_stereo_out)
    assert diff_db is not None and diff_db > -25.0, "Wave 1 segment collapsed stereo Channel 2!"

    seg_zero_out = tmp_path / "wave1_seg_zero.mp4"
    build_launch_wave1_videos.extract_normalized_segment(
        zero_audio_raw, {"ss": 0.0, "t": 2.0}, seg_zero_out
    )
    assert seg_zero_out.exists()
    z_info = mezzanine_utils.probe_audio_summary(seg_zero_out, ffprobe_bin=FFPROBE)
    assert z_info["audio_stream_count"] == 1 and z_info["channels"] == 2 and z_info["sample_rate"] == 48000

    # 2. build_distribution_pack.convert_clip
    monkeypatch.setattr(build_distribution_pack, "OUT_DIR", tmp_path)
    dist_stereo = build_distribution_pack.convert_clip(
        stereo_mezz, {"name": "dist_stereo.mp4", "ss": "0", "t": "2", "mode": "9x16_vertical"}
    )
    assert dist_stereo is not None and dist_stereo.exists()
    dist_diff_db = _channel_diff_db(dist_stereo)
    assert dist_diff_db is not None and dist_diff_db > -25.0, "Distribution pack collapsed stereo Channel 2!"

    dist_zero = build_distribution_pack.convert_clip(
        zero_audio_raw, {"name": "dist_zero.mp4", "ss": "0", "t": "2", "mode": "9x16_vertical"}
    )
    assert dist_zero is not None and dist_zero.exists()
    dz_info = mezzanine_utils.probe_audio_summary(dist_zero, ffprobe_bin=FFPROBE)
    assert dz_info["audio_stream_count"] == 1 and dz_info["channels"] == 2 and dz_info["sample_rate"] == 48000


def test_zero_apad_rule_preserved_in_wave1_renderer():
    """Guardrail: build_launch_wave1_videos.py must never use apad with amix."""
    src_text = (SCRIPTS_DIR / "build_launch_wave1_videos.py").read_text(encoding="utf-8")
    assert "apad" not in src_text
    assert "amix=inputs=2:duration=first:dropout_transition=2:normalize=0" in src_text
