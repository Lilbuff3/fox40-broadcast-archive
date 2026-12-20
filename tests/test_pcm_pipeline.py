"""
Empirical & unit tests for lossless PCM MKV intermediates, voiceover duration
guard, and single-pass AAC muxing in scripts/build_launch_wave1_videos.py.
"""

from fractions import Fraction
import json
import pathlib
import subprocess
import sys
from unittest import mock

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_launch_wave1_videos as pipeline  # noqa: E402


def ffprobe_json(path: pathlib.Path) -> dict:
    cmd = [
        pipeline.FFPROBE_BIN,
        "-v", "error",
        "-show_format",
        "-show_streams",
        "-of", "json",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(res.stdout)


def make_synthetic_interlaced_mov(path: pathlib.Path, duration_s: float = 5.0, freq_hz: int = 440) -> pathlib.Path:
    """Generates a 29.97i (interlaced) 720x480 broadcast-style MOV with 48kHz audio."""
    cmd = [
        pipeline.FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"testsrc2=size=720x480:rate=30000/1001:duration={duration_s}",
        "-f", "lavfi", "-i", f"sine=frequency={freq_hz}:sample_rate=48000:duration={duration_s}",
        "-vf", "tinterlace=interleave_top,setfield=tff",
        "-c:v", "libx264", "-flags", "+ilme+ildct", "-preset", "ultrafast", "-crf", "18",
        "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2",
        str(path),
    ]
    subprocess.run(cmd, check=True)
    return path


def make_synthetic_progressive_mp4(path: pathlib.Path, duration_s: float = 5.0, freq_hz: int = 520) -> pathlib.Path:
    """Generates a 1920x1080 59.94fps progressive MP4 (like pre-deinterlaced MTV_01)."""
    cmd = [
        pipeline.FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"testsrc2=size=1920x1080:rate=60000/1001:duration={duration_s}",
        "-f", "lavfi", "-i", f"sine=frequency={freq_hz}:sample_rate=48000:duration={duration_s}",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        str(path),
    ]
    subprocess.run(cmd, check=True)
    return path


def make_synthetic_silent_mov(path: pathlib.Path, duration_s: float = 4.0) -> pathlib.Path:
    """Generates a video-only (silent) 1280x720 30fps MOV like drone footage."""
    cmd = [
        pipeline.FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate=30000/1001:duration={duration_s}",
        "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
        str(path),
    ]
    subprocess.run(cmd, check=True)
    return path


def make_synthetic_vo_mp3(path: pathlib.Path, duration_s: float) -> pathlib.Path:
    """Generates a synthetic MP3 voiceover track of the given duration."""
    cmd = [
        pipeline.FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"sine=frequency=330:sample_rate=24000:duration={duration_s}",
        "-c:a", "libmp3lame", "-b:a", "64k",
        str(path),
    ]
    subprocess.run(cmd, check=True)
    return path


def write_minimal_ass(path: pathlib.Path) -> pathlib.Path:
    path.write_text(
        "\n".join([
            "[Script Info]",
            "ScriptType: v4.00+",
            "PlayResX: 1080",
            "PlayResY: 1920",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            "Style: Default,Arial,54,&H00FFFFFF,&H0055B4E2,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,4.5,2.0,2,80,140,480,1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
            "Dialogue: 0,0:00:00.60,0:00:01.80,Default,,0,0,0,,TEST CAPTION",
        ]),
        encoding="utf-8",
    )
    return path


def test_extract_normalized_segment_writes_pcm_mkv_and_resets_pts(tmp_path):
    raw_mov = make_synthetic_interlaced_mov(tmp_path / "raw_interlaced.mov", duration_s=5.0)
    seg_mkv = tmp_path / "TEST_seg_00.mkv"

    pipeline.extract_normalized_segment(raw_mov, {"ss": 1.5, "t": 2.0}, seg_mkv)

    info = ffprobe_json(seg_mkv)
    v_stream = next(s for s in info["streams"] if s["codec_type"] == "video")
    a_stream = next(s for s in info["streams"] if s["codec_type"] == "audio")

    assert v_stream["width"] == 1080
    assert v_stream["height"] == 810
    assert v_stream["pix_fmt"] == "yuv420p"
    assert abs(float(Fraction(v_stream["r_frame_rate"])) - (60000 / 1001)) < 0.05
    assert v_stream["field_order"] == "progressive"
    assert abs(float(v_stream.get("start_time", 0.0))) < 0.05

    assert a_stream["codec_name"] == "pcm_s16le"
    assert int(a_stream["sample_rate"]) == 48000
    assert int(a_stream["channels"]) == 2
    assert abs(float(a_stream.get("start_time", 0.0))) < 0.05


def test_silent_source_reads_pcm_audio_bed_from_mkv(tmp_path):
    raw_mov = make_synthetic_interlaced_mov(tmp_path / "bed_src.mov", duration_s=4.0)
    seg0_mkv = tmp_path / "UCF_05_seg_00.mkv"
    pipeline.extract_normalized_segment(raw_mov, {"ss": 0.5, "t": 3.0}, seg0_mkv)

    silent_mov = make_synthetic_silent_mov(tmp_path / "drone.mov", duration_s=4.0)
    seg_silent_mkv = tmp_path / "UCF_05_seg_03.mkv"
    pipeline.extract_normalized_segment(
        silent_mov,
        {"ss": 0.5, "t": 2.0, "silent_source": True},
        seg_silent_mkv,
        audio_bed_path=seg0_mkv,
    )

    info = ffprobe_json(seg_silent_mkv)
    a_stream = next(s for s in info["streams"] if s["codec_type"] == "audio")
    assert a_stream["codec_name"] == "pcm_s16le"
    assert int(a_stream["sample_rate"]) == 48000
    assert int(a_stream["channels"]) == 2
    assert abs(float(info["format"]["duration"]) - 2.0) < 0.1

    # Also verify fallback anoisesrc path when audio_bed_path is None
    seg_noise_mkv = tmp_path / "UCF_05_seg_noise.mkv"
    pipeline.extract_normalized_segment(
        silent_mov,
        {"ss": 0.5, "t": 1.5, "silent_source": True},
        seg_noise_mkv,
        audio_bed_path=None,
    )
    noise_info = ffprobe_json(seg_noise_mkv)
    noise_a = next(s for s in noise_info["streams"] if s["codec_type"] == "audio")
    assert noise_a["codec_name"] == "pcm_s16le"
    assert int(noise_a["sample_rate"]) == 48000
    assert int(noise_a["channels"]) == 2


def _render_multi_segment(tmp_path: pathlib.Path, tag: str, seg_specs: list[tuple[pathlib.Path, dict]]) -> dict:
    seg_files = []
    for idx, (src_path, spec) in enumerate(seg_specs):
        seg_out = tmp_path / f"{tag}_seg_{idx:02d}.mkv"
        audio_bed = seg_files[0] if (spec.get("silent_source") and seg_files) else None
        pipeline.extract_normalized_segment(src_path, spec, seg_out, audio_bed_path=audio_bed)
        seg_info = ffprobe_json(seg_out)
        seg_a = next(s for s in seg_info["streams"] if s["codec_type"] == "audio")
        assert seg_a["codec_name"] == "pcm_s16le"
        seg_files.append(seg_out)

    concat_txt = tmp_path / f"{tag}_concat.txt"
    concat_txt.write_text(
        "\n".join(f"file '{str(p).replace(chr(92), '/')}'" for p in seg_files),
        encoding="utf-8",
    )
    concat_mkv = tmp_path / f"{tag}_concat_raw.mkv"
    subprocess.run(
        [
            pipeline.FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_txt),
            "-c", "copy", str(concat_mkv),
        ],
        check=True,
    )

    total_t = sum(spec["t"] for _, spec in seg_specs)
    vo_mp3 = make_synthetic_vo_mp3(tmp_path / f"{tag}_vo.mp3", duration_s=total_t - 1.2)
    ass_path = write_minimal_ass(tmp_path / f"{tag}_captions.ass")
    out_mp4 = tmp_path / f"{tag}_final.mp4"

    vid_spec = pipeline.VIDEOS[0]
    pipeline.render_final_short(vid_spec, concat_mkv, vo_mp3, ass_path, out_mp4)
    return ffprobe_json(out_mp4)


def test_multi_segment_sync_delta_stays_within_single_aac_frame(tmp_path):
    raw_i1 = make_synthetic_interlaced_mov(tmp_path / "reel1.mov", duration_s=6.0, freq_hz=440)
    raw_i2 = make_synthetic_interlaced_mov(tmp_path / "reel2.mov", duration_s=6.0, freq_hz=660)
    raw_p = make_synthetic_progressive_mp4(tmp_path / "reel_prog.mp4", duration_s=6.0, freq_hz=520)
    raw_silent = make_synthetic_silent_mov(tmp_path / "drone.mov", duration_s=4.0)

    # 2-segment render
    info_2 = _render_multi_segment(
        tmp_path,
        "two_seg",
        [
            (raw_i1, {"ss": 0.5, "t": 2.0}),
            (raw_i2, {"ss": 1.0, "t": 2.0}),
        ],
    )

    # 5-segment render (4+ clips, mixing interlaced, pre-deinterlaced crop, and silent drone)
    info_5 = _render_multi_segment(
        tmp_path,
        "five_seg",
        [
            (raw_i1, {"ss": 0.5, "t": 2.0}),
            (raw_i2, {"ss": 1.0, "t": 1.5}),
            (raw_p, {"ss": 0.5, "t": 1.5, "pre_deinterlaced_crop": "crop=1440:1080:240:0"}),
            (raw_i1, {"ss": 2.5, "t": 1.5}),
            (raw_silent, {"ss": 0.5, "t": 1.5, "silent_source": True}),
        ],
    )

    for label, info in (("2-segment", info_2), ("5-segment", info_5)):
        v = next(s for s in info["streams"] if s["codec_type"] == "video")
        a = next(s for s in info["streams"] if s["codec_type"] == "audio")
        sync_delta_ms = abs(float(v["duration"]) - float(a["duration"])) * 1000.0
        print(f"  [SYNC] {label}: v={float(v['duration']):.4f}s a={float(a['duration']):.4f}s delta={sync_delta_ms:.2f}ms")

        assert v["width"] == 1080 and v["height"] == 1920, label
        assert v["pix_fmt"] == "yuv420p", label
        assert v["field_order"] == "progressive", label
        assert v["r_frame_rate"] == "60000/1001", label
        assert a["codec_name"] == "aac", label
        assert int(a["channels"]) == 2 and int(a["sample_rate"]) == 48000, label
        assert sync_delta_ms <= 21.34, f"{label} sync_delta_ms={sync_delta_ms:.2f}ms exceeded 1 AAC frame"


def test_vo_duration_guard_blocks_overflow(tmp_path):
    raw_mov = make_synthetic_interlaced_mov(tmp_path / "src.mov", duration_s=5.0)
    concat_mkv = tmp_path / "GUARD_concat_raw.mkv"
    pipeline.extract_normalized_segment(raw_mov, {"ss": 0.5, "t": 3.0}, concat_mkv)

    # Overflow: 2.8s + 0.60s adelay = 3.40s > 3.0s video
    long_vo = make_synthetic_vo_mp3(tmp_path / "long_vo.mp3", duration_s=2.8)
    with pytest.raises(ValueError, match="Voiceover duration overflow"):
        pipeline.validate_vo_duration(concat_mkv, long_vo)

    # render_final_short must fail fast before invoking FFmpeg
    ass_path = write_minimal_ass(tmp_path / "captions.ass")
    with mock.patch.object(pipeline, "run_cmd") as mock_run:
        with pytest.raises(ValueError, match="Voiceover duration overflow"):
            pipeline.render_final_short(pipeline.VIDEOS[0], concat_mkv, long_vo, ass_path, tmp_path / "out.mp4")
        mock_run.assert_not_called()

    # Valid: 2.0s + 0.60s adelay = 2.60s <= 3.0s video
    short_vo = make_synthetic_vo_mp3(tmp_path / "short_vo.mp3", duration_s=2.0)
    vid_dur, vo_dur = pipeline.validate_vo_duration(concat_mkv, short_vo)
    assert vid_dur >= 2.9
    assert vo_dur + pipeline.VO_ADELAY_SEC <= vid_dur


def test_main_force_cleans_stale_mkv_concat_and_blocks_vo_overflow(tmp_path, monkeypatch):
    work_root = tmp_path / "work"
    raw_cache = work_root / "raw_cache"
    inter_dir = work_root / "intermediate"
    out_root = work_root / "ready_to_post"
    docs_dir = work_root / "docs"
    thumb_dt = work_root / "thumb_dt"
    thumb_ucf = work_root / "thumb_ucf"

    monkeypatch.setattr(pipeline, "WORK_ROOT", work_root)
    monkeypatch.setattr(pipeline, "RAW_CACHE", raw_cache)
    monkeypatch.setattr(pipeline, "INTER_DIR", inter_dir)
    monkeypatch.setattr(pipeline, "OUT_ROOT", out_root)
    monkeypatch.setattr(pipeline, "DOCS_DIR", docs_dir)
    monkeypatch.setattr(pipeline, "THUMB_DT_DIR", thumb_dt)
    monkeypatch.setattr(pipeline, "THUMB_UCF_DIR", thumb_ucf)
    monkeypatch.setattr(pipeline, "REPO_ROOT", work_root)
    (work_root / "catalog").mkdir(parents=True, exist_ok=True)

    # Build a 2-segment test video spec based on MTV_01
    test_vid = dict(pipeline.VIDEOS[0])
    test_vid["id"] = "TEST_01"
    test_vid["out_name"] = "TEST_01_5994fps.mp4"
    test_vid["segments"] = [
        {"drive_id": "fake1", "raw_name": "reel_a.mov", "ss": 0.5, "t": 2.0, "keep_raw": True},
        {"drive_id": "fake1", "raw_name": "reel_a.mov", "ss": 1.0, "t": 2.0, "keep_raw": False},
    ]
    monkeypatch.setattr(pipeline, "VIDEOS", [test_vid])

    # Pre-create raw source in raw_cache via mocked download_raw
    source_mov = make_synthetic_interlaced_mov(tmp_path / "source_reel.mov", duration_s=5.0)
    download_calls = []

    def fake_download_raw(drive_id, raw_name):
        download_calls.append(raw_name)
        dest = raw_cache / raw_name
        if not dest.exists():
            dest.write_bytes(source_mov.read_bytes())
        return dest

    vo_duration_holder = {"dur": 2.5}

    def fake_generate_vo_and_ass(vid_spec, vo_mp3_path, srt_path, ass_path):
        make_synthetic_vo_mp3(vo_mp3_path, duration_s=vo_duration_holder["dur"])
        srt_path.write_text("1\n00:00:00,000 --> 00:00:01,000\nTest\n", encoding="utf-8")
        write_minimal_ass(ass_path)

    def fake_generate_thumbnails(vid_spec, final_short_path, yt_thumb_path, vert_cover_path):
        yt_thumb_path.write_bytes(b"fake-jpg")
        vert_cover_path.write_bytes(b"fake-jpg")

    monkeypatch.setattr(pipeline, "download_raw", fake_download_raw)
    monkeypatch.setattr(pipeline, "generate_vo_and_ass", fake_generate_vo_and_ass)
    monkeypatch.setattr(pipeline, "generate_thumbnails", fake_generate_thumbnails)

    # 1. Initial run: extracts MKV PCM segments, deletes raw_cache file after keep_raw=False, muxes final MP4
    monkeypatch.setattr(sys, "argv", ["build_launch_wave1_videos.py", "--video", "TEST_01"])
    pipeline.main()

    seg0 = inter_dir / "TEST_01_seg_00.mkv"
    seg1 = inter_dir / "TEST_01_seg_01.mkv"
    concat_mkv = inter_dir / "TEST_01_concat_raw.mkv"
    assert seg0.exists() and seg1.exists() and concat_mkv.exists()
    assert not (raw_cache / "reel_a.mov").exists(), "Raw file should be deleted when keep_raw=False"
    assert len(download_calls) == 2

    # 2. Corrupt stale concat MKV and re-run with --force: stale MKV cleaned, cached segments reused
    concat_mkv.write_bytes(b"corrupt-stale-mkv")
    download_calls.clear()
    monkeypatch.setattr(sys, "argv", ["build_launch_wave1_videos.py", "--video", "TEST_01", "--force"])
    pipeline.main()

    assert len(download_calls) == 0, "Cached MKV segments should be reused on --force"
    concat_info = ffprobe_json(concat_mkv)
    assert any(s["codec_name"] == "pcm_s16le" for s in concat_info["streams"] if s["codec_type"] == "audio")

    # 3. Voiceover overflow on --force must block render_final_short
    vo_duration_holder["dur"] = 3.8  # 3.8 + 0.60 = 4.40 > 4.0s
    with mock.patch.object(pipeline, "render_final_short") as mock_render:
        monkeypatch.setattr(sys, "argv", ["build_launch_wave1_videos.py", "--video", "TEST_01", "--force"])
        with pytest.raises(ValueError, match="Voiceover duration overflow"):
            pipeline.main()
        mock_render.assert_not_called()
