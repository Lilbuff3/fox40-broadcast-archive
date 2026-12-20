"""
Unit and empirical FFmpeg tests for scripts/video_filtergraph.py.

Verifies all five audited codec profiles from catalog/vault_75_audit_results.json,
unknown field_order idet fallback + warning, SAR normalization, contain/cover
framing, MTV_01 pre_deinterlaced_crop preservation, static guard against
unconditional bwdif, and real FFmpeg/FFprobe rendering contracts.
"""

from __future__ import annotations

import json
import logging
import pathlib
import re
import shutil
import subprocess
import sys
from unittest import mock

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.video_filtergraph import (  # noqa: E402
    VideoStreamMetadata,
    build_contact_sheet_filter,
    build_deinterlace_filter,
    build_distribution_filter,
    build_framing_filters,
    build_sar_normalization_filters,
    build_segment_filter,
    effective_dar,
    effective_sar,
    parse_idet_output,
    probe_video_stream,
    resolve_field_order,
)

FFMPEG_BIN = shutil.which("ffmpeg")
FFPROBE_BIN = shutil.which("ffprobe")
HAS_FFMPEG = bool(FFMPEG_BIN and FFPROBE_BIN)


# Five audited codec profiles from catalog/vault_75_audit_results.json
PROFILE_SD_APCN = VideoStreamMetadata(
    width=720,
    height=486,
    field_order="bt",
    sample_aspect_ratio="10:11",
    display_aspect_ratio="40:33",
    r_frame_rate="30000/1001",
    codec_name="prores",
    codec_tag_string="apcn",
)

PROFILE_SD_APCN_MISSING_SAR = VideoStreamMetadata(
    width=720,
    height=486,
    field_order="bt",
    sample_aspect_ratio="0:1",
    display_aspect_ratio="0:1",
    r_frame_rate="30000/1001",
    codec_name="prores",
    codec_tag_string="apcn",
)

PROFILE_SD_2VUY = VideoStreamMetadata(
    width=720,
    height=486,
    field_order="bt",
    sample_aspect_ratio="10:11",
    display_aspect_ratio="40:33",
    r_frame_rate="30000/1001",
    codec_name="rawvideo",
    codec_tag_string="2vuy",
)

PROFILE_1080I_TT_MPEG2 = VideoStreamMetadata(
    width=1920,
    height=1080,
    field_order="tt",
    sample_aspect_ratio="1:1",
    display_aspect_ratio="16:9",
    r_frame_rate="30000/1001",
    codec_name="mpeg2video",
    codec_tag_string="[0][0][0][0]",
)

PROFILE_720P60_XDV9 = VideoStreamMetadata(
    width=1280,
    height=720,
    field_order="progressive",
    sample_aspect_ratio="1:1",
    display_aspect_ratio="16:9",
    r_frame_rate="60000/1001",
    codec_name="mpeg2video",
    codec_tag_string="xdv9",
)

PROFILE_27K_DJI_AVC1 = VideoStreamMetadata(
    width=2720,
    height=1530,
    field_order="progressive",
    sample_aspect_ratio="1:1",
    display_aspect_ratio="16:9",
    r_frame_rate="30000/1001",
    codec_name="h264",
    codec_tag_string="avc1",
)


# ---------------------------------------------------------------------------
# 1. Field-order gating and deinterlace filter tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "field_order,mode,expected",
    [
        ("bt", 1, "bwdif=mode=1:parity=bff:deint=0"),
        ("bb", 1, "bwdif=mode=1:parity=bff:deint=0"),
        ("tt", 1, "bwdif=mode=1:parity=tff:deint=0"),
        ("tb", 1, "bwdif=mode=1:parity=tff:deint=0"),
        ("progressive", 1, None),
        ("bt", 0, "bwdif=mode=0:parity=bff:deint=0"),
        ("bb", 0, "bwdif=mode=0:parity=bff:deint=0"),
        ("tt", 0, "bwdif=mode=0:parity=tff:deint=0"),
        ("tb", 0, "bwdif=mode=0:parity=tff:deint=0"),
        ("progressive", 0, None),
    ],
)
def test_build_deinterlace_filter_all_field_orders(field_order, mode, expected):
    assert build_deinterlace_filter(field_order, mode=mode) == expected


# ---------------------------------------------------------------------------
# 2. All five audited codec profiles: segment, distribution, and contact-sheet
# ---------------------------------------------------------------------------


def test_five_audited_codec_profiles_segment_filters():
    # 1. 720x486 bt ProRes apcn (explicit 10:11 SAR)
    vf_apcn = build_segment_filter(meta=PROFILE_SD_APCN)
    assert vf_apcn == (
        "bwdif=mode=1:parity=bff:deint=0,"
        "scale=iw*sar:ih:flags=lanczos,setsar=1,"
        "scale=1080:810:force_original_aspect_ratio=decrease:flags=lanczos,"
        "pad=1080:810:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,"
        "fps=60000/1001,format=yuv420p"
    )

    # 1b. 720x486 bt ProRes apcn (missing SAR -> default 10:11)
    vf_apcn_missing = build_segment_filter(meta=PROFILE_SD_APCN_MISSING_SAR)
    assert vf_apcn_missing.startswith(
        "bwdif=mode=1:parity=bff:deint=0,setsar=10/11,scale=iw*sar:ih:flags=lanczos,setsar=1,"
    )

    # 2. 720x486 bt uncompressed 2vuy
    vf_2vuy = build_segment_filter(meta=PROFILE_SD_2VUY)
    assert "bwdif=mode=1:parity=bff:deint=0" in vf_2vuy
    assert "scale=iw*sar:ih:flags=lanczos,setsar=1" in vf_2vuy
    assert "force_original_aspect_ratio=decrease" in vf_2vuy

    # 3. 1080i tt MPEG-2
    vf_1080i = build_segment_filter(meta=PROFILE_1080I_TT_MPEG2)
    assert vf_1080i == (
        "bwdif=mode=1:parity=tff:deint=0,"
        "scale=1080:810:force_original_aspect_ratio=decrease:flags=lanczos,"
        "pad=1080:810:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,"
        "fps=60000/1001,format=yuv420p"
    )

    # 4. 720p60 progressive xdv9
    vf_720p = build_segment_filter(meta=PROFILE_720P60_XDV9)
    assert "bwdif" not in vf_720p
    assert "scale=iw*sar:ih" not in vf_720p
    assert vf_720p.startswith(
        "scale=1080:810:force_original_aspect_ratio=decrease:flags=lanczos,"
        "pad=1080:810:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,"
    )

    # 5. 2.7K progressive DJI avc1 (UCF_05 segment 3)
    vf_dji = build_segment_filter(meta=PROFILE_27K_DJI_AVC1)
    assert "bwdif" not in vf_dji
    assert "crop=1080:810" not in vf_dji
    assert "scale=1080:810:force_original_aspect_ratio=decrease:flags=lanczos" in vf_dji
    assert "pad=1080:810:(ow-iw)/2:(oh-ih)/2:color=black" in vf_dji
    assert vf_dji.endswith("fps=60000/1001,format=yuv420p")


def test_five_audited_codec_profiles_distribution_filters():
    # SD 4:3 in 16x9_master uses bff + SAR normalization + blurred pillarbox
    vf_sd_16x9 = build_distribution_filter("16x9_master", meta=PROFILE_SD_APCN)
    assert vf_sd_16x9.startswith("bwdif=mode=1:parity=bff:deint=0,scale=iw*sar:ih:flags=lanczos,setsar=1,split=2[bg][fg];")
    assert "scale=1920:1080:force_original_aspect_ratio=decrease:flags=lanczos,setsar=1[fgscale]" in vf_sd_16x9
    assert vf_sd_16x9.endswith("fps=60000/1001,format=yuv420p")

    # 1080i tt in 16x9_screener uses tff, full 16:9 frame (no 1440x1080 squish), and watermark
    vf_1080i_scr = build_distribution_filter("16x9_screener", meta=PROFILE_1080I_TT_MPEG2, label="TEST:SCREENER")
    assert vf_1080i_scr.startswith("bwdif=mode=1:parity=tff:deint=0,scale=1920:1080:force_original_aspect_ratio=decrease")
    assert "1440:1080" not in vf_1080i_scr
    assert "TEST\\:SCREENER" in vf_1080i_scr
    assert vf_1080i_scr.endswith("fps=60000/1001,format=yuv420p")

    # 720p60 progressive xdv9 in 16x9_master skips bwdif and outputs 1920x1080
    vf_720p_16x9 = build_distribution_filter("16x9_master", meta=PROFILE_720P60_XDV9)
    assert "bwdif" not in vf_720p_16x9
    assert "scale=1920:1080:force_original_aspect_ratio=decrease" in vf_720p_16x9

    # 2.7K progressive DJI avc1 in 9x16_vertical skips bwdif, preserves fast 270x480 blur, contain framing
    vf_dji_9x16 = build_distribution_filter("9x16_vertical", meta=PROFILE_27K_DJI_AVC1)
    assert "bwdif" not in vf_dji_9x16
    assert "[bg]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=10:2,scale=1080:1920" in vf_dji_9x16
    assert "[fg]scale=1080:810:force_original_aspect_ratio=decrease:flags=lanczos,setsar=1[fgscale]" in vf_dji_9x16

    # 2vuy SD in 9x16_vertical uses bff + SAR normalization + fast 270x480 blur
    vf_2vuy_9x16 = build_distribution_filter("9x16_vertical", meta=PROFILE_SD_2VUY)
    assert vf_2vuy_9x16.startswith("bwdif=mode=1:parity=bff:deint=0,scale=iw*sar:ih:flags=lanczos,setsar=1,split=2[bg][fg];")
    assert "scale=270:480" in vf_2vuy_9x16


def test_five_audited_codec_profiles_contact_sheet_filters():
    # SD apcn / 2vuy -> mode=0 bff + SAR norm
    for sd_meta in (PROFILE_SD_APCN, PROFILE_SD_2VUY):
        vf = build_contact_sheet_filter(meta=sd_meta, target_w=480, target_h=270)
        assert vf.startswith("bwdif=mode=0:parity=bff:deint=0,scale=iw*sar:ih:flags=lanczos,setsar=1,")
        assert "scale=480:270:force_original_aspect_ratio=decrease:flags=lanczos" in vf

    # 1080i tt -> mode=0 tff
    vf_1080i = build_contact_sheet_filter(meta=PROFILE_1080I_TT_MPEG2, target_w=640, target_h=360)
    assert vf_1080i.startswith("bwdif=mode=0:parity=tff:deint=0,scale=640:360:force_original_aspect_ratio=decrease")

    # 720p60 and 2.7K progressive -> no bwdif at all
    for prog_meta in (PROFILE_720P60_XDV9, PROFILE_27K_DJI_AVC1):
        vf = build_contact_sheet_filter(meta=prog_meta, target_w=480, target_h=270)
        assert "bwdif" not in vf
        assert vf.startswith("scale=480:270:force_original_aspect_ratio=decrease:flags=lanczos,pad=480:270")


# ---------------------------------------------------------------------------
# 3. Framing modes, SAR defaults, and MTV_01 pre_deinterlaced_crop preservation
# ---------------------------------------------------------------------------


def test_framing_contain_vs_opt_in_cover():
    vf_contain = build_segment_filter(meta=PROFILE_27K_DJI_AVC1, framing="contain")
    assert "force_original_aspect_ratio=decrease" in vf_contain
    assert "crop=1080:810" not in vf_contain

    vf_cover = build_segment_filter(meta=PROFILE_27K_DJI_AVC1, framing="cover")
    assert "scale=1080:810:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:810,setsar=1" in vf_cover

    with pytest.raises(ValueError):
        build_framing_filters(1080, 810, framing="stretch")


def test_sar_defaults_and_dar():
    assert effective_sar(PROFILE_SD_APCN) == ((10, 11), False)
    assert effective_sar(PROFILE_SD_APCN_MISSING_SAR) == ((10, 11), True)
    assert effective_sar(PROFILE_720P60_XDV9) == ((1, 1), False)

    assert abs(effective_dar(PROFILE_SD_APCN) - (720 * 10 / 11 / 486)) < 1e-6
    assert abs(effective_dar(PROFILE_27K_DJI_AVC1) - (16.0 / 9.0)) < 1e-6

    assert build_sar_normalization_filters(PROFILE_SD_APCN_MISSING_SAR) == [
        "setsar=10/11",
        "scale=iw*sar:ih:flags=lanczos",
        "setsar=1",
    ]
    assert build_sar_normalization_filters(PROFILE_SD_APCN) == [
        "scale=iw*sar:ih:flags=lanczos",
        "setsar=1",
    ]
    assert build_sar_normalization_filters(PROFILE_27K_DJI_AVC1) == []


def test_mtv01_pre_deinterlaced_crop_preserved():
    vf = build_segment_filter(
        video_path="/nonexistent/mtv01.mp4",
        pre_deinterlaced_crop="crop=1440:1080:240:0",
    )
    assert vf == "crop=1440:1080:240:0,scale=1080:810:flags=lanczos,setsar=1,fps=60000/1001,format=yuv420p"


# ---------------------------------------------------------------------------
# 4. Unknown / missing field_order -> idet check + warning + fallback
# ---------------------------------------------------------------------------


def test_parse_idet_output():
    stderr_tff = (
        "[Parsed_idet_0 @ 0x1] Single frame detection: TFF:   10 BFF:    0 Progressive:   90 Undetermined:    0\n"
        "[Parsed_idet_0 @ 0x1] Multi frame detection: TFF:   95 BFF:    2 Progressive:    3 Undetermined:    0\n"
    )
    assert parse_idet_output(stderr_tff) == "tt"

    stderr_bff = (
        "[Parsed_idet_0 @ 0x1] Single frame detection: TFF:    0 BFF:   80 Progressive:    5 Undetermined:    0\n"
        "[Parsed_idet_0 @ 0x1] Multi frame detection: TFF:    0 BFF:   85 Progressive:    0 Undetermined:    0\n"
    )
    assert parse_idet_output(stderr_bff) == "bt"

    stderr_prog = (
        "[Parsed_idet_0 @ 0x1] Multi frame detection: TFF:    0 BFF:    0 Progressive:  120 Undetermined:    0\n"
    )
    assert parse_idet_output(stderr_prog) == "progressive"

    stderr_undet = (
        "[Parsed_idet_0 @ 0x1] Single frame detection: TFF:    0 BFF:    0 Progressive:    0 Undetermined:  120\n"
        "[Parsed_idet_0 @ 0x1] Multi frame detection: TFF:    0 BFF:    0 Progressive:    0 Undetermined:  120\n"
    )
    assert parse_idet_output(stderr_undet) is None


def test_resolve_field_order_unknown_triggers_idet_and_warning(caplog):
    meta_unknown_sd = VideoStreamMetadata(width=720, height=486, field_order="unknown")

    with mock.patch("scripts.video_filtergraph.detect_field_order_idet", return_value="bt") as m_idet:
        with caplog.at_level(logging.WARNING):
            resolved = resolve_field_order(meta_unknown_sd, video_path="/tmp/mystery.mov")
        assert resolved == "bt"
        m_idet.assert_called_once()
        assert any("idet detected 'bt'" in rec.message for rec in caplog.records)

    caplog.clear()
    with mock.patch("scripts.video_filtergraph.detect_field_order_idet", return_value=None):
        with caplog.at_level(logging.WARNING):
            resolved_sd = resolve_field_order(meta_unknown_sd, video_path="/tmp/mystery.mov")
        assert resolved_sd == "bt"
        assert any("falling back to 'bt'" in rec.message for rec in caplog.records)

    caplog.clear()
    meta_unknown_hd = VideoStreamMetadata(width=1920, height=1080, field_order=None)
    with mock.patch("scripts.video_filtergraph.detect_field_order_idet", return_value=None):
        with caplog.at_level(logging.WARNING):
            resolved_hd = resolve_field_order(meta_unknown_hd, video_path="/tmp/mystery_hd.mp4")
        assert resolved_hd == "progressive"
        assert any("falling back to 'progressive'" in rec.message for rec in caplog.records)


# ---------------------------------------------------------------------------
# 5. Static hygiene guard: zero unconditional bwdif in active scripts
# ---------------------------------------------------------------------------


def test_no_active_script_contains_unconditional_bwdif():
    scripts_dir = REPO_ROOT / "scripts"
    forbidden = (
        "bwdif=mode=1:parity=-1:deint=0",
        "bwdif=mode=0:parity=-1:deint=0",
    )
    for py_file in sorted(scripts_dir.glob("*.py")):
        content = py_file.read_text(encoding="utf-8")
        for pat in forbidden:
            assert pat not in content, f"Forbidden unconditional bwdif ({pat}) found in {py_file.name}"


def test_wave1_script_preserves_thumbnail_hygiene_rules():
    build_script = (REPO_ROOT / "scripts" / "build_launch_wave1_videos.py").read_text(encoding="utf-8")
    assert "ImageEnhance.Contrast" not in build_script
    assert "ImageEnhance.Sharpness" not in build_script
    assert "ImageEnhance.Color" not in build_script
    assert re.search(r"draw\.ellipse\(|draw\.arc\(", build_script) is None


# ---------------------------------------------------------------------------
# 6. Empirical FFmpeg / FFprobe integration tests (synthetic fixtures)
# ---------------------------------------------------------------------------


def _run_ffprobe_full(path: pathlib.Path) -> dict:
    cmd = [
        FFPROBE_BIN,
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(res.stdout)


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe not installed")
def test_empirical_sd_720x486_bt_and_1080i_tt_render_square_pixel_5994(tmp_path):
    # 1. Synthesize a 720x486 BFF interlaced SD clip with 10:11 SAR
    sd_in = tmp_path / "sd_720x486_bt.mov"
    subprocess.run(
        [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=s=720x486:r=30000/1001:d=0.6",
            "-vf", "setsar=10/11,setfield=bff",
            "-c:v", "prores_ks", "-profile:v", "2",
            "-field_order", "bt",
            str(sd_in),
        ],
        check=True,
    )
    sd_meta = probe_video_stream(sd_in, ffprobe_bin=FFPROBE_BIN)
    assert sd_meta.width == 720 and sd_meta.height == 486
    assert sd_meta.field_order in ("bt", "bb")

    sd_vf = build_segment_filter(video_path=sd_in, ffprobe_bin=FFPROBE_BIN, ffmpeg_bin=FFMPEG_BIN)
    assert "bwdif=mode=1:parity=bff:deint=0" in sd_vf
    assert "scale=iw*sar:ih:flags=lanczos,setsar=1" in sd_vf

    sd_out = tmp_path / "sd_out.mp4"
    subprocess.run(
        [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(sd_in),
            "-vf", sd_vf,
            "-r", "60000/1001",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
            str(sd_out),
        ],
        check=True,
    )
    sd_out_meta = probe_video_stream(sd_out, ffprobe_bin=FFPROBE_BIN)
    assert (sd_out_meta.width, sd_out_meta.height) == (1080, 810)
    assert sd_out_meta.sample_aspect_ratio == "1:1"
    assert sd_out_meta.display_aspect_ratio == "4:3"
    assert sd_out_meta.field_order == "progressive"
    assert sd_out_meta.r_frame_rate == "60000/1001"

    # 2. Synthesize a 1920x1080 TFF interlaced MPEG-2 clip
    hd_in = tmp_path / "hd_1080i_tt.mpg"
    subprocess.run(
        [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30000/1001:d=0.6",
            "-vf", "setsar=1,setfield=tff",
            "-flags", "+ilme+ildct", "-top", "1",
            "-c:v", "mpeg2video", "-b:v", "8M",
            str(hd_in),
        ],
        check=True,
    )
    hd_meta = probe_video_stream(hd_in, ffprobe_bin=FFPROBE_BIN)
    assert (hd_meta.width, hd_meta.height) == (1920, 1080)
    assert hd_meta.field_order in ("tt", "tb")

    hd_vf = build_distribution_filter("16x9_master", video_path=hd_in, ffprobe_bin=FFPROBE_BIN, ffmpeg_bin=FFMPEG_BIN)
    assert "bwdif=mode=1:parity=tff:deint=0" in hd_vf

    hd_out = tmp_path / "hd_out.mp4"
    subprocess.run(
        [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(hd_in),
            "-vf", hd_vf,
            "-r", "60000/1001",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
            str(hd_out),
        ],
        check=True,
    )
    hd_out_meta = probe_video_stream(hd_out, ffprobe_bin=FFPROBE_BIN)
    assert (hd_out_meta.width, hd_out_meta.height) == (1920, 1080)
    assert hd_out_meta.sample_aspect_ratio == "1:1"
    assert hd_out_meta.display_aspect_ratio == "16:9"
    assert hd_out_meta.field_order == "progressive"
    assert hd_out_meta.r_frame_rate == "60000/1001"


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe not installed")
def test_empirical_ucf05_mixed_vertical_short_contract(tmp_path):
    """
    Simulates Wave 1 UCF_05: combines an interlaced 720x486 bt news clip with a
    progressive 2720x1530 silent drone clip (segment 3), verifies segment 3 skips
    bwdif and preserves full 16:9 width, then composites onto the 1080x1920 fast
    270x480 blurred vertical canvas and checks the empirical output contract.
    """
    seg0_raw = tmp_path / "carr_fire_sd_bt.mov"
    subprocess.run(
        [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=s=720x486:r=30000/1001:d=1.0",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1.0",
            "-vf", "setsar=10/11,setfield=bff",
            "-c:v", "prores_ks", "-profile:v", "2", "-field_order", "bt",
            "-c:a", "pcm_s16le",
            str(seg0_raw),
        ],
        check=True,
    )

    seg3_raw = tmp_path / "DJI_0013_9223096.MOV"
    subprocess.run(
        [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=s=2720x1530:r=30000/1001:d=1.0",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            str(seg3_raw),
        ],
        check=True,
    )

    # Verify adaptive filtergraphs for both segments
    vf0 = build_segment_filter(video_path=seg0_raw, ffprobe_bin=FFPROBE_BIN, ffmpeg_bin=FFMPEG_BIN)
    vf3 = build_segment_filter(video_path=seg3_raw, ffprobe_bin=FFPROBE_BIN, ffmpeg_bin=FFMPEG_BIN)
    assert "bwdif=mode=1:parity=bff:deint=0" in vf0
    assert "bwdif" not in vf3
    assert "force_original_aspect_ratio=decrease" in vf3
    assert "crop=1080:810" not in vf3

    seg0_norm = tmp_path / "seg_00.mp4"
    seg3_norm = tmp_path / "seg_03.mp4"
    subprocess.run(
        [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(seg0_raw), "-vf", vf0,
            "-af", "aresample=48000,pan=stereo|c0=c0|c1=c0",
            "-map", "0:v:0", "-map", "0:a:0",
            "-r", "60000/1001", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20",
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
            str(seg0_norm),
        ],
        check=True,
    )
    subprocess.run(
        [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(seg3_raw), "-i", str(seg0_norm),
            "-vf", vf3,
            "-af", "aresample=48000,pan=stereo|c0=c0|c1=c0",
            "-map", "0:v:0", "-map", "1:a:0",
            "-r", "60000/1001", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20",
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
            str(seg3_norm),
        ],
        check=True,
    )

    concat_txt = tmp_path / "concat.txt"
    concat_txt.write_text(f"file '{seg0_norm}'\nfile '{seg3_norm}'\n", encoding="utf-8")
    concat_mp4 = tmp_path / "concat.mp4"
    subprocess.run(
        [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_txt),
            "-c", "copy", str(concat_mp4),
        ],
        check=True,
    )

    # Composite onto 1080x1920 vertical canvas using fast 270x480 blur path
    final_mp4 = tmp_path / "UCF_05_test.mp4"
    vf_final = (
        "[0:v]split=2[bg][fg];"
        "[bg]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
        "boxblur=10:2,scale=1080:1920,eq=brightness=-0.28:saturation=0.75[bgblur];"
        "[bgblur][fg]overlay=0:420,format=yuv420p[vout]"
    )
    subprocess.run(
        [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(concat_mp4),
            "-filter_complex", vf_final,
            "-map", "[vout]", "-map", "0:a:0",
            "-r", "60000/1001",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20",
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
            str(final_mp4),
        ],
        check=True,
    )

    probe = _run_ffprobe_full(final_mp4)
    v_s = next(s for s in probe["streams"] if s["codec_type"] == "video")
    a_s = next(s for s in probe["streams"] if s["codec_type"] == "audio")

    assert int(v_s["width"]) == 1080
    assert int(v_s["height"]) == 1920
    assert v_s["pix_fmt"] == "yuv420p"
    assert v_s["r_frame_rate"] == "60000/1001"
    assert v_s["field_order"] == "progressive"
    assert int(a_s["channels"]) == 2
    assert int(a_s["sample_rate"]) == 48000
    sync_delta_ms = abs(float(v_s["duration"]) - float(a_s["duration"])) * 1000.0
    assert sync_delta_ms <= 35.0


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe not installed")
def test_empirical_idet_detection_and_missing_sar_720x486(tmp_path, caplog):
    # 1. Progressive video probed with overridden field_order="unknown" -> real idet detects progressive
    prog_in = tmp_path / "prog_unknown_fo.mp4"
    subprocess.run(
        [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "mandelbrot=s=1280x720:r=60000/1001", "-t", "0.5",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            str(prog_in),
        ],
        check=True,
    )
    meta_unknown = VideoStreamMetadata(width=1280, height=720, field_order="unknown", sample_aspect_ratio="1:1")
    with caplog.at_level(logging.WARNING):
        resolved = resolve_field_order(meta_unknown, video_path=prog_in, ffmpeg_bin=FFMPEG_BIN)
    assert resolved == "progressive"
    assert any("unknown" in rec.message.lower() for rec in caplog.records)

    # 2. 720x486 SD clip with missing SAR (0:1) -> defaults to 10:11 and renders 1:1 SAR contact sheet
    sd_no_sar = tmp_path / "sd_no_sar.mov"
    subprocess.run(
        [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=s=720x486:r=30000/1001:d=0.4",
            "-vf", "setfield=bff",
            "-c:v", "prores_ks", "-profile:v", "2", "-field_order", "bt",
            str(sd_no_sar),
        ],
        check=True,
    )
    no_sar_meta = VideoStreamMetadata(
        width=720, height=486, field_order="bt", sample_aspect_ratio="0:1", r_frame_rate="30000/1001"
    )
    vf_contact = build_contact_sheet_filter(video_path=sd_no_sar, meta=no_sar_meta, target_w=480, target_h=270)
    assert vf_contact.startswith("bwdif=mode=0:parity=bff:deint=0,setsar=10/11,scale=iw*sar:ih:flags=lanczos,setsar=1,")

    out_jpg = tmp_path / "contact_tile.jpg"
    subprocess.run(
        [
            FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(sd_no_sar), "-vf", vf_contact, "-frames:v", "1", str(out_jpg),
        ],
        check=True,
    )
    assert out_jpg.exists() and out_jpg.stat().st_size > 1000
    tile_meta = probe_video_stream(out_jpg, ffprobe_bin=FFPROBE_BIN)
    assert (tile_meta.width, tile_meta.height) == (480, 270)

