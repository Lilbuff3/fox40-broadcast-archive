"""
Empirical end-to-end tests for the FOX40 Broadcast Archive mezzanine transcode tier.

Synthesizes sample reels for all 5 audited formats in catalog/vault_75_audit_results.json
using real FFmpeg/FFprobe, verifies mezzanine ingest normalization, idempotency,
storage-budget enforcement, downstream renderer compliance (zero bwdif / zero setsar),
and contact-sheet extraction gating.
"""

from __future__ import annotations

import importlib
import json
import pathlib
import subprocess
import sys
import types

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import ingest_mezzanine as im
from scripts import mezzanine_utils as mu


def _run_ffmpeg(args: list[str]) -> None:
    cmd = [mu.get_ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", *args]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg command failed: {' '.join(cmd)}\n{res.stderr}")


def _make_sample_reels(tmp_path: pathlib.Path) -> dict[str, dict]:
    """
    Generates synthetic 1.5s sample reels covering all 5 formats from
    catalog/vault_75_audit_results.json.
    """
    src_dir = tmp_path / "raw_sources"
    src_dir.mkdir(parents=True, exist_ok=True)
    reels = {}

    # 1. ProRes apcn 720x486 30000/1001 bt (NTSC SD BFF, explicit 10:11 SAR)
    p_apcn = src_dir / "FOR_KATIE__SAMPLE_APCN_720x486_bt.mov"
    _run_ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=size=720x486:rate=30000/1001:duration=1.5",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1.5",
        "-vf", "setsar=10/11",
        "-c:v", "prores_ks", "-profile:v", "2", "-pix_fmt", "yuv422p10le",
        "-flags", "+ilme+ildct", "-top", "0", "-field_order", "bt",
        "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
        str(p_apcn),
    ])
    reels["apcn_sd_bt"] = {"drive_id": "DRIVE_APCN_SD_BT_001", "path": p_apcn}

    # 2. Raw 2vuy 720x486 30000/1001 bt (NTSC SD BFF, 1:1 SAR -> triggers 10:11 fallback)
    p_2vuy = src_dir / "FOR_AMY_2__SAMPLE_2VUY_720x486_bt.mov"
    _run_ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=size=720x486:rate=30000/1001:duration=1.5",
        "-f", "lavfi", "-i", "sine=frequency=520:sample_rate=48000:duration=1.5",
        "-vf", "setsar=1",
        "-c:v", "rawvideo", "-pix_fmt", "uyvy422", "-vtag", "2vuy",
        "-field_order", "bt",
        "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
        str(p_2vuy),
    ])
    reels["raw_2vuy_sd_bt"] = {"drive_id": "DRIVE_2VUY_SD_BT_002", "path": p_2vuy}

    # 3. MPEG-2 xdv9 1280x720 60000/1001 progressive (720p60)
    p_720p = src_dir / "FOX40_LIBRARIES__SAMPLE_XDV9_720p60.mov"
    _run_ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=60000/1001:duration=1.5",
        "-f", "lavfi", "-i", "sine=frequency=600:sample_rate=48000:duration=1.5",
        "-c:v", "mpeg2video", "-b:v", "12M", "-pix_fmt", "yuv420p",
        "-field_order", "progressive",
        "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "1",
        str(p_720p),
    ])
    reels["xdv9_720p60_prog"] = {"drive_id": "DRIVE_XDV9_720P_003", "path": p_720p}

    # 4. H.264 avc1 2720x1530 30000/1001 progressive (DJI 2.7K silent)
    p_dji = src_dir / "Old_desktop_stuff__DJI_SAMPLE_2720x1530.MOV"
    _run_ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=size=2720x1530:rate=30000/1001:duration=1.5",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24", "-pix_fmt", "yuv420p",
        "-field_order", "progressive", "-an",
        str(p_dji),
    ])
    reels["dji_27k_prog_silent"] = {"drive_id": "DRIVE_DJI_27K_004", "path": p_dji}

    # 5. MPEG-2 1920x1080 30000/1001 tt (1080i TFF)
    p_1080i = src_dir / "FOR_AMY_2__SAMPLE_1080i_tt.mpg"
    _run_ffmpeg([
        "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=30000/1001:duration=1.5",
        "-f", "lavfi", "-i", "sine=frequency=660:sample_rate=48000:duration=1.5",
        "-c:v", "mpeg2video", "-b:v", "15M", "-pix_fmt", "yuv420p",
        "-flags", "+ilme+ildct", "-top", "1", "-field_order", "tt",
        "-c:a", "mp2", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        str(p_1080i),
    ])
    reels["mpeg2_1080i_tt"] = {"drive_id": "DRIVE_1080I_TT_005", "path": p_1080i}

    return reels


def test_ingest_all_five_audited_formats_and_idempotency(tmp_path):
    reels = _make_sample_reels(tmp_path)
    mezz_dir = tmp_path / "mezzanines"
    manifest_path = tmp_path / "mezzanine_manifest.json"

    expected = {
        "apcn_sd_bt": (654, 486, "bwdif=mode=1:parity=bff:deint=0", False),
        "raw_2vuy_sd_bt": (654, 486, "bwdif=mode=1:parity=bff:deint=0", True),
        "xdv9_720p60_prog": (1280, 720, None, False),
        "dji_27k_prog_silent": (2720, 1530, None, False),
        "mpeg2_1080i_tt": (1920, 1080, "bwdif=mode=1:parity=tff:deint=0", False),
    }

    for key, info in reels.items():
        res = im.ingest_reel(
            drive_id=info["drive_id"],
            source_path=info["path"],
            out_dir=mezz_dir,
            manifest_path=manifest_path,
        )
        assert res["status"] == "ingested"
        entry = res["entry"]
        exp_w, exp_h, exp_deint, exp_fallback = expected[key]

        assert entry["drive_id"] == info["drive_id"]
        assert entry["width"] == exp_w
        assert entry["height"] == exp_h
        assert entry["sample_aspect_ratio"] == "1:1"
        assert entry["r_frame_rate"] == "60000/1001"
        assert entry["field_order"] == "progressive"
        assert entry["deinterlace_applied"] == exp_deint
        assert entry["sar_fallback_applied"] is exp_fallback
        assert entry["profile_version"] == mu.DEFAULT_PROFILE_VERSION

        # Independent ffprobe verification on generated mezzanine file
        probed = mu.probe_video_stream(entry["mezzanine_path"])
        assert probed["width"] == exp_w
        assert probed["height"] == exp_h
        assert probed["field_order"] == "progressive"
        assert probed["r_frame_rate"] == "60000/1001"
        assert probed["sample_aspect_ratio"] == "1:1"

    # Verify manifest links all 5 drive_ids
    manifest = mu.load_mezzanine_manifest(manifest_path)
    assert len(manifest["reels"]) == 5

    # Re-running ingest on same files must skip every reel
    for key, info in reels.items():
        res_again = im.ingest_reel(
            drive_id=info["drive_id"],
            source_path=info["path"],
            out_dir=mezz_dir,
            manifest_path=manifest_path,
        )
        assert res_again["status"] == "skipped"

    # Switching profile version triggers re-ingest
    res_prores = im.ingest_reel(
        drive_id=reels["apcn_sd_bt"]["drive_id"],
        source_path=reels["apcn_sd_bt"]["path"],
        out_dir=mezz_dir,
        manifest_path=manifest_path,
        profile_name="prores_lt",
    )
    assert res_prores["status"] == "ingested"
    assert res_prores["entry"]["profile_version"] == mu.PROFILES["prores_lt"]["profile_version"]


def test_storage_budget_guardrail(tmp_path):
    reels = _make_sample_reels(tmp_path)
    mezz_dir = tmp_path / "mezzanines_budget"
    manifest_path = tmp_path / "mezzanine_manifest_budget.json"

    with pytest.raises(im.StorageBudgetExceededError):
        im.ingest_reel(
            drive_id=reels["apcn_sd_bt"]["drive_id"],
            source_path=reels["apcn_sd_bt"]["path"],
            out_dir=mezz_dir,
            manifest_path=manifest_path,
            max_local_budget_gb=0.0001,
        )


def test_downstream_scripts_have_zero_bwdif_and_zero_setsar():
    for rel in (
        "scripts/build_launch_wave1_videos.py",
        "scripts/build_distribution_pack.py",
    ):
        source = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert "bwdif" not in source, f"Found forbidden bwdif in {rel}"
        assert "setsar" not in source, f"Found forbidden setsar in {rel}"


def test_downstream_wave1_and_distribution_pack_empirical(tmp_path, monkeypatch):
    # Ensure edge_tts and PIL stubs are available if running in an isolated pytest venv
    if "edge_tts" not in sys.modules:
        sys.modules["edge_tts"] = types.ModuleType("edge_tts")
    try:
        import PIL  # noqa: F401
    except ImportError:
        pil_mod = types.ModuleType("PIL")
        for sub in ("Image", "ImageDraw", "ImageEnhance", "ImageFilter", "ImageFont"):
            setattr(pil_mod, sub, types.ModuleType(f"PIL.{sub}"))
        sys.modules["PIL"] = pil_mod

    monkeypatch.setenv("FOX40_WAVE1_WORK_ROOT", str(tmp_path / "wave1_work"))
    monkeypatch.setenv("FOX40_DIST_STAGING_DIR", str(tmp_path / "dist_work"))

    import scripts.build_distribution_pack as bdp
    import scripts.build_launch_wave1_videos as blw

    importlib.reload(bdp)
    importlib.reload(blw)

    reels = _make_sample_reels(tmp_path)
    mezz_dir = tmp_path / "mezzanines"
    manifest_path = tmp_path / "mezzanine_manifest.json"

    # Ingest one 4:3 SD bt reel and one 2.7K silent progressive DJI reel
    sd_res = im.ingest_reel(
        drive_id=reels["raw_2vuy_sd_bt"]["drive_id"],
        source_path=reels["raw_2vuy_sd_bt"]["path"],
        out_dir=mezz_dir,
        manifest_path=manifest_path,
    )
    dji_res = im.ingest_reel(
        drive_id=reels["dji_27k_prog_silent"]["drive_id"],
        source_path=reels["dji_27k_prog_silent"]["path"],
        out_dir=mezz_dir,
        manifest_path=manifest_path,
    )

    sd_mezz = pathlib.Path(sd_res["entry"]["mezzanine_path"])
    sd_dar = sd_res["entry"]["display_aspect_ratio_float"]
    dji_mezz = pathlib.Path(dji_res["entry"]["mezzanine_path"])
    dji_dar = dji_res["entry"]["display_aspect_ratio_float"]

    # 1. Test build_launch_wave1_videos.py segment extraction + render_final_short
    seg0 = tmp_path / "seg_00.mp4"
    seg1 = tmp_path / "seg_01.mp4"
    blw.extract_normalized_segment(
        sd_mezz,
        {"ss": 0.0, "t": 1.0, "silent_source": False},
        seg0,
        display_aspect_ratio=sd_dar,
    )
    blw.extract_normalized_segment(
        dji_mezz,
        {"ss": 0.0, "t": 1.0, "silent_source": True},
        seg1,
        audio_bed_path=seg0,
        display_aspect_ratio=dji_dar,
    )

    concat_txt = tmp_path / "concat.txt"
    concat_txt.write_text(f"file '{seg0}'\nfile '{seg1}'\n", encoding="utf-8")
    concat_mp4 = tmp_path / "concat.mp4"
    _run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(concat_mp4)])

    # Generate synthetic VO mp3 + minimal ASS file
    vo_mp3 = tmp_path / "vo.mp3"
    _run_ffmpeg([
        "-f", "lavfi", "-i", "sine=frequency=300:sample_rate=48000:duration=1.2",
        "-af", "volume=-14dB",
        "-c:a", "libmp3lame", "-b:a", "128k", str(vo_mp3),
    ])
    ass_path = tmp_path / "captions.ass"
    ass_path.write_text(
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,DejaVu Sans,54,&H00FFFFFF,&H0055B4E2,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,4.5,2.0,2,80,140,480,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        "Dialogue: 0,0:00:00.20,0:00:01.80,Default,,0,0,0,,TEST MEZZANINE RENDER\n",
        encoding="utf-8",
    )

    final_short = tmp_path / "final_short.mp4"
    blw.render_final_short(blw.VIDEOS[0], concat_mp4, vo_mp3, ass_path, final_short)

    # Assert test_adversarial_empirical.py Suite 1 compliance on final Short
    probe = subprocess.run(
        [mu.get_ffprobe_bin(), "-v", "error", "-show_streams", "-of", "json", str(final_short)],
        capture_output=True, text=True, check=True,
    )
    streams = json.loads(probe.stdout)["streams"]
    v_s = next(s for s in streams if s["codec_type"] == "video")
    a_s = next(s for s in streams if s["codec_type"] == "audio")
    sync_ms = abs(float(v_s["duration"]) - float(a_s["duration"])) * 1000.0

    assert int(v_s["width"]) == 1080
    assert int(v_s["height"]) == 1920
    assert v_s["r_frame_rate"] == "60000/1001"
    assert v_s["pix_fmt"] == "yuv420p"
    assert v_s["field_order"] == "progressive"
    assert int(a_s["channels"]) == 2
    assert int(a_s["sample_rate"]) == 48000
    assert sync_ms <= 35.0, f"A/V sync delta {sync_ms:.2f}ms exceeded 35ms"

    # 2. Test build_distribution_pack.py reusing the SAME mezzanine across all 3 modes
    dist_out = tmp_path / "dist_outputs"
    mode_specs = [
        ({"name": "out_16x9_master.mp4", "ss": "0", "t": "1.0", "mode": "16x9_master"}, 1920, 1080),
        ({"name": "out_16x9_screener.mp4", "ss": "0", "t": "1.0", "mode": "16x9_screener", "label": "SCREENER TEST"}, 1920, 1080),
        ({"name": "out_9x16_vertical.mp4", "ss": "0", "t": "1.0", "mode": "9x16_vertical"}, 1080, 1920),
    ]
    for spec, exp_w, exp_h in mode_specs:
        vf_str = bdp.build_filter(spec["mode"], spec.get("label"), display_aspect_ratio=sd_dar)
        assert "bwdif" not in vf_str
        assert "setsar" not in vf_str
        out_p = bdp.convert_clip(sd_mezz, spec, display_aspect_ratio=sd_dar, out_dir=dist_out)
        assert out_p is not None and out_p.exists()
        p_out = mu.probe_video_stream(out_p)
        assert p_out["width"] == exp_w
        assert p_out["height"] == exp_h
        assert p_out["r_frame_rate"] == "60000/1001"
        assert p_out["field_order"] == "progressive"
        assert p_out["pix_fmt"] == "yuv420p"


def test_contact_sheet_filter_mezzanine_and_raw_gating():
    # Mezzanine: zero bwdif, zero setsar
    vf_mezz = mu.build_contact_sheet_vf(480, 270, is_mezzanine=True)
    assert "bwdif" not in vf_mezz
    assert "setsar" not in vf_mezz

    # Raw bt NTSC 720x486: parity=bff + 10:11 SAR correction
    vf_bt = mu.build_contact_sheet_vf(480, 270, field_order="bt", width=720, height=486, sar="1:1", is_mezzanine=False)
    assert "bwdif=mode=0:parity=bff:deint=0" in vf_bt
    assert "setsar=10/11" in vf_bt

    # Raw tt 1080i: parity=tff
    vf_tt = mu.build_contact_sheet_vf(640, 360, field_order="tt", width=1920, height=1080, sar="1:1", is_mezzanine=False)
    assert "bwdif=mode=0:parity=tff:deint=0" in vf_tt

    # Raw progressive 720p60 / 2.7K: zero bwdif
    vf_prog = mu.build_contact_sheet_vf(640, 360, field_order="progressive", width=2720, height=1530, sar="1:1", is_mezzanine=False)
    assert "bwdif" not in vf_prog
