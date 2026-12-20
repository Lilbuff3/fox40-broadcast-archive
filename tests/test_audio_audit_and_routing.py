"""Unit and real FFmpeg/FFprobe integration tests for per-stream audio auditing and dynamic render routing."""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import audio_utils
from scripts import audit_all_74_vault_reels as vault_audit
from scripts import build_distribution_pack as dist_pack
from scripts import build_launch_wave1_videos as wave1
from scripts import inspect_bloopers_and_fire as bloopers_inspect


FFMPEG = audio_utils.get_ffmpeg_bin()
FFPROBE = audio_utils.get_ffprobe_bin()


def _run_ffmpeg(args: list[str]) -> None:
    res = subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", *args], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {' '.join(args)}\nSTDERR:\n{res.stderr}")


def _measure_lr_difference_db(media_path: pathlib.Path) -> float | None:
    """Measure mean volume of (L - R) to prove left and right channels carry distinct signals."""
    cmd = [
        FFMPEG,
        "-y",
        "-hide_banner",
        "-i",
        str(media_path),
        "-vn",
        "-af",
        "pan=mono|c0=c0-c1,volumedetect",
        "-f",
        "null",
        os.devnull,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    mean_db, _ = audio_utils._parse_volumedetect_stderr(res.stderr)
    return mean_db


class TestAudioAuditAndDynamicRouting(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory(prefix="fox40_audio_tests_")
        cls.tmp = pathlib.Path(cls._tmpdir.name)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def test_compute_sample_windows(self) -> None:
        self.assertEqual(audio_utils.compute_sample_windows(0.0), [])
        # Short reel (<=30s): single window covering full duration
        self.assertEqual(audio_utils.compute_sample_windows(12.5), [(0.0, 12.5)])
        # Medium reel (30s < d <= 90s): single 30s window
        w_med = audio_utils.compute_sample_windows(60.0)
        self.assertEqual(len(w_med), 1)
        self.assertEqual(w_med[0], (5.0, 30.0))
        # Long reel (>90s): 3 evenly spaced 30s windows (start, middle, end)
        w_long = audio_utils.compute_sample_windows(120.0)
        self.assertEqual(w_long, [(0.0, 30.0), (45.0, 30.0), (90.0, 30.0)])

    def test_xdcam_reaudit_regex_matches_exact_16_reels(self) -> None:
        catalog = json.loads((REPO_ROOT / "catalog" / "vault_75_audit_results.json").read_text(encoding="utf-8"))
        matched = [
            rec["drive_name"]
            for rec in catalog.values()
            if vault_audit.XDCAM_REAUDIT_NAME_RE.match(rec["drive_name"])
        ]
        self.assertEqual(len(matched), 16)
        self.assertIn("FOX40_LIBRARIES__130_5951_01_9266876.mov", matched)
        self.assertNotIn("FOX40_LIBRARIES__Pete_ALL_AUDIO_9266934.mov", matched)

    def test_multitrack_xdcam_audit_and_dual_mono_merge(self) -> None:
        """4 mono pcm_s16be tracks: a:0 silent, a:1 active (440Hz), a:2 active (880Hz), a:3 silent."""
        xdcam_mov = self.tmp / "xdcam_4trk.mov"
        _run_ffmpeg(
            [
                "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30000/1001:duration=3",
                "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=3",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=3",
                "-f", "lavfi", "-i", "sine=frequency=880:sample_rate=48000:duration=3",
                "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=3",
                "-filter_complex", "[2:a]volume=1.0[a1];[3:a]volume=0.7[a2]",
                "-map", "0:v:0",
                "-map", "1:a:0",
                "-map", "[a1]",
                "-map", "[a2]",
                "-map", "4:a:0",
                "-c:v", "mpeg2video", "-b:v", "2M",
                "-c:a", "pcm_s16be",
                str(xdcam_mov),
            ]
        )

        # 1. Verify audit_all_74_vault_reels.audit_local_media
        contact_path = self.tmp / "contact_xdcam.jpg"
        work_dir = self.tmp / "work_xdcam"
        work_dir.mkdir(parents=True, exist_ok=True)
        asset = {
            "drive_id": "test_xdcam_id",
            "drive_name": xdcam_mov.name,
            "parent_folder": "06_Videos_Bloopers_and_Specials",
            "size_display": "1.00 MB",
            "size_bytes": xdcam_mov.stat().st_size,
        }
        rec = vault_audit.audit_local_media(xdcam_mov, asset, 1, 1, contact_path, work_dir)
        self.assertEqual(rec["audio_stream_count"], 4)
        self.assertEqual(len(rec["audio_streams"]), 4)
        self.assertEqual(rec["active_audio_stream_indices"], [1, 2])
        self.assertEqual(rec["audio_codec"], "pcm_s16be")
        self.assertEqual(rec["audio_channels"], 1)
        self.assertIsNotNone(rec["mean_volume"])
        self.assertGreater(audio_utils.parse_volume_db(rec["mean_volume"]), -30.0)
        self.assertTrue(contact_path.exists())
        for s in rec["audio_streams"]:
            for key in ("stream_index", "audio_index", "codec", "channels", "sample_rate", "mean_volume", "max_volume"):
                self.assertIn(key, s)

        # 2. Verify inspect_bloopers_and_fire.inspect_local_media
        sub_dir = self.tmp / "inspect_xdcam"
        audit_res = bloopers_inspect.inspect_local_media("xdcam_4trk", xdcam_mov, sub_dir, contact_out_root=self.tmp)
        self.assertEqual(audit_res["audio_stream_count"], 4)
        self.assertEqual(audit_res["active_audio_stream_indices"], [1, 2])
        self.assertTrue((sub_dir / "audio_audit.json").exists())

        # 3. Verify dynamic routing merges 0:a:1 and 0:a:2 via amerge=inputs=2
        route = audio_utils.resolve_audio_routing(xdcam_mov, normalize_loudness=True)
        self.assertEqual(route.mode, "merged_dual_mono")
        self.assertTrue(route.uses_filter_complex)
        self.assertIn("[0:a:1][0:a:2]amerge=inputs=2", route.audio_filter)

        # 4. Render via extract_normalized_segment and convert_clip
        seg_out = self.tmp / "xdcam_seg.mp4"
        wave1.extract_normalized_segment(xdcam_mov, {"ss": 0, "t": 2.0}, seg_out)
        seg_audit = audio_utils.probe_audio_streams(seg_out)
        self.assertEqual(seg_audit["audio_stream_count"], 1)
        self.assertEqual(seg_audit["audio_streams"][0]["channels"], 2)
        self.assertEqual(seg_audit["audio_streams"][0]["sample_rate"], 48000)
        self.assertEqual(seg_audit["audio_streams"][0]["channel_mode"], "stereo")
        diff_db = _measure_lr_difference_db(seg_out)
        self.assertIsNotNone(diff_db)
        self.assertGreater(diff_db, -40.0)

        dist_out = dist_pack.convert_clip(
            xdcam_mov,
            {"name": "xdcam_dist.mp4", "ss": "0", "t": "2", "mode": "16x9_master"},
            out_dir=self.tmp,
        )
        self.assertIsNotNone(dist_out)
        dist_audit = audio_utils.probe_audio_streams(dist_out)
        self.assertEqual(dist_audit["audio_streams"][0]["channel_mode"], "stereo")
        self.assertGreater(_measure_lr_difference_db(dist_out), -40.0)

    def test_multitrack_xdcam_single_active_mono_stream(self) -> None:
        """3 mono pcm_s16be tracks where only 0:a:2 is active -> pans 0:a:2 to stereo."""
        xdcam_1act = self.tmp / "xdcam_1active.mov"
        _run_ffmpeg(
            [
                "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30000/1001:duration=2",
                "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=2",
                "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=2",
                "-f", "lavfi", "-i", "sine=frequency=520:sample_rate=48000:duration=2",
                "-filter_complex", "[3:a]volume=0.2[a2]",
                "-map", "0:v:0", "-map", "1:a:0", "-map", "2:a:0", "-map", "[a2]",
                "-c:v", "mpeg2video", "-b:v", "2M",
                "-c:a", "pcm_s16be",
                str(xdcam_1act),
            ]
        )

        route = audio_utils.resolve_audio_routing(xdcam_1act)
        self.assertEqual(route.mode, "single_mono_stream")
        self.assertEqual(route.audio_map, "0:a:2")
        self.assertIn("pan=stereo|c0=c0|c1=c0", route.audio_filter)

        seg_out = self.tmp / "xdcam_1active_seg.mp4"
        wave1.extract_normalized_segment(xdcam_1act, {"ss": 0, "t": 1.5}, seg_out)
        seg_audit = audio_utils.probe_audio_streams(seg_out)
        self.assertEqual(seg_audit["audio_streams"][0]["channel_mode"], "stereo")

    def test_long_reel_three_window_mid_dialogue_and_end_clipping(self) -> None:
        """105s reel: silent 0-40s, active tone 45-65s, clipping peak 95-100s."""
        long_mov = self.tmp / "long_105s.mov"
        _run_ffmpeg(
            [
                "-f", "lavfi", "-i", "color=c=black:s=160x120:r=10:d=105",
                "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=45",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=20",
                "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=30",
                "-f", "lavfi", "-i", "sine=frequency=1000:sample_rate=48000:duration=10",
                "-filter_complex", "[2:a]volume=1.0[mid];[4:a]volume=8.0[end];[1:a][mid][3:a][end]concat=n=4:v=0:a=1[aout]",
                "-map", "0:v:0", "-map", "[aout]",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "35",
                "-c:a", "aac", "-b:a", "96k",
                str(long_mov),
            ]
        )

        audit_res = audio_utils.probe_audio_streams(long_mov)
        self.assertEqual(audit_res["audio_stream_count"], 1)
        s0 = audit_res["audio_streams"][0]
        self.assertEqual(len(s0["windows"]), 3)
        self.assertTrue(s0["is_active"])
        # Window 0 (0-30s) is silent; Window 1 (middle) has active tone; Window 2 (end) hits ~0 dB peak
        self.assertLess(s0["windows"][0]["mean_volume_db"], -70.0)
        self.assertGreater(s0["windows"][1]["mean_volume_db"], -35.0)
        self.assertGreater(s0["max_volume_db"], -2.0)

    def test_true_stereo_preserves_distinct_left_and_right_channels(self) -> None:
        """2ch stereo master (L=440Hz, R=880Hz) omits pan=stereo|c0=c0|c1=c0 and preserves L/R separation."""
        stereo_mov = self.tmp / "true_stereo.mov"
        _run_ffmpeg(
            [
                "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30000/1001:duration=3",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=3",
                "-f", "lavfi", "-i", "sine=frequency=880:sample_rate=48000:duration=3",
                "-filter_complex", "[1:a]volume=1.0[l];[2:a]volume=1.0[r];[l][r]amerge=inputs=2[aout]",
                "-map", "0:v:0", "-map", "[aout]",
                "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "pcm_s24le",
                str(stereo_mov),
            ]
        )

        audit_res = audio_utils.probe_audio_streams(stereo_mov)
        s0 = audit_res["audio_streams"][0]
        self.assertEqual(s0["channel_mode"], "stereo")
        self.assertEqual(len(s0["channel_volumes"]), 2)
        self.assertTrue(s0["channel_volumes"][0]["is_active"])
        self.assertTrue(s0["channel_volumes"][1]["is_active"])

        route = audio_utils.resolve_audio_routing(stereo_mov)
        self.assertEqual(route.mode, "native_stereo")
        self.assertEqual(route.audio_filter, "aresample=48000")
        self.assertNotIn("pan=", route.audio_filter)

        # Render through build_launch_wave1_videos
        seg_out = self.tmp / "true_stereo_seg.mp4"
        wave1.extract_normalized_segment(stereo_mov, {"ss": 0, "t": 2.0}, seg_out)
        self.assertGreater(_measure_lr_difference_db(seg_out), -30.0)

        # Render through build_distribution_pack
        dist_out = dist_pack.convert_clip(
            stereo_mov,
            {"name": "true_stereo_dist.mp4", "ss": "0", "t": "2", "mode": "16x9_master"},
            out_dir=self.tmp,
        )
        self.assertIsNotNone(dist_out)
        self.assertGreater(_measure_lr_difference_db(dist_out), -30.0)

    def test_single_channel_betacam_left_only_and_right_only_centered(self) -> None:
        """2ch Betacam SP with one silent channel centers the active channel across stereo outputs."""
        left_only = self.tmp / "betacam_left_only.mov"
        _run_ffmpeg(
            [
                "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30000/1001:duration=2",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=2",
                "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=2",
                "-filter_complex", "[1:a]volume=0.2[l];[l][2:a]amerge=inputs=2[aout]",
                "-map", "0:v:0", "-map", "[aout]",
                "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "pcm_s24le",
                str(left_only),
            ]
        )

        route_l = audio_utils.resolve_audio_routing(left_only)
        self.assertEqual(route_l.mode, "single_channel_left")
        self.assertIn("pan=stereo|c0=c0|c1=c0", route_l.audio_filter)

        seg_l = self.tmp / "betacam_left_seg.mp4"
        wave1.extract_normalized_segment(left_only, {"ss": 0, "t": 1.5}, seg_l)
        audit_l = audio_utils.probe_audio_streams(seg_l)
        self.assertEqual(audit_l["audio_streams"][0]["channel_mode"], "stereo")
        self.assertTrue(audit_l["audio_streams"][0]["channel_volumes"][0]["is_active"])
        self.assertTrue(audit_l["audio_streams"][0]["channel_volumes"][1]["is_active"])

        right_only = self.tmp / "betacam_right_only.mov"
        _run_ffmpeg(
            [
                "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30000/1001:duration=2",
                "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=2",
                "-f", "lavfi", "-i", "sine=frequency=660:sample_rate=48000:duration=2",
                "-filter_complex", "[2:a]volume=0.2[r];[1:a][r]amerge=inputs=2[aout]",
                "-map", "0:v:0", "-map", "[aout]",
                "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "pcm_s24le",
                str(right_only),
            ]
        )

        route_r = audio_utils.resolve_audio_routing(right_only)
        self.assertEqual(route_r.mode, "single_channel_right")
        self.assertIn("pan=stereo|c0=c1|c1=c1", route_r.audio_filter)

        dist_r = dist_pack.convert_clip(
            right_only,
            {"name": "betacam_right_dist.mp4", "ss": "0", "t": "1.5", "mode": "9x16_vertical"},
            out_dir=self.tmp,
        )
        self.assertIsNotNone(dist_r)
        audit_r = audio_utils.probe_audio_streams(dist_r)
        self.assertEqual(audit_r["audio_streams"][0]["channel_mode"], "stereo")

    def test_zero_audio_dji_drone_renders_automatically_without_silent_source(self) -> None:
        """Zero-audio video renders cleanly via anullsrc=r=48000:cl=stereo even when silent_source is omitted."""
        dji_mp4 = self.tmp / "DJI_0013_test.mp4"
        _run_ffmpeg(
            [
                "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30000/1001:duration=2",
                "-an",
                "-c:v", "libx264", "-preset", "ultrafast",
                str(dji_mp4),
            ]
        )

        route = audio_utils.resolve_audio_routing(dji_mp4, duration_sec=1.5)
        self.assertEqual(route.mode, "silent_anullsrc")
        self.assertIn("anullsrc=r=48000:cl=stereo", route.extra_inputs)

        # Render via extract_normalized_segment WITHOUT silent_source
        seg_out = self.tmp / "dji_seg.mp4"
        wave1.extract_normalized_segment(dji_mp4, {"ss": 0, "t": 1.5}, seg_out)
        seg_audit = audio_utils.probe_audio_streams(seg_out)
        self.assertEqual(seg_audit["audio_stream_count"], 1)
        self.assertEqual(seg_audit["audio_streams"][0]["channels"], 2)
        self.assertEqual(seg_audit["audio_streams"][0]["sample_rate"], 48000)

        # Render via convert_clip with t=None (verifies -shortest prevents anullsrc hang!)
        dist_out = dist_pack.convert_clip(
            dji_mp4,
            {"name": "dji_dist_full.mp4", "ss": None, "t": None, "mode": "16x9_master"},
            out_dir=self.tmp,
        )
        self.assertIsNotNone(dist_out)
        dist_audit = audio_utils.probe_audio_streams(dist_out)
        self.assertEqual(dist_audit["audio_stream_count"], 1)
        self.assertEqual(dist_audit["audio_streams"][0]["channels"], 2)
        self.assertEqual(dist_audit["audio_streams"][0]["sample_rate"], 48000)

        # Explicit ambient audio bed overrides anullsrc
        bed_mp4 = self.tmp / "ambient_bed.mp4"
        _run_ffmpeg(
            [
                "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=30:duration=2",
                "-f", "lavfi", "-i", "sine=frequency=300:sample_rate=48000:duration=2",
                "-filter_complex", "[1:a]volume=0.2,pan=stereo|c0=c0|c1=c0[a]",
                "-map", "0:v:0", "-map", "[a]",
                "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "aac", "-ar", "48000", "-ac", "2",
                str(bed_mp4),
            ]
        )
        seg_with_bed = self.tmp / "dji_with_bed.mp4"
        bed_route = wave1.extract_normalized_segment(dji_mp4, {"ss": 0, "t": 1.5}, seg_with_bed, audio_bed_path=bed_mp4)
        self.assertEqual(bed_route.mode, "audio_bed")
        bed_audit = audio_utils.probe_audio_streams(seg_with_bed)
        self.assertTrue(bed_audit["audio_streams"][0]["is_active"])

    def test_loudness_normalization_for_quiet_and_clipping_reels_and_final_mix(self) -> None:
        """Low-audio (-55 dB) and clipping (0 dB) reels normalize cleanly; final mix has loudnorm & zero apad."""
        quiet_mov = self.tmp / "quiet_prores.mov"
        _run_ffmpeg(
            [
                "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30000/1001:duration=3",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=3",
                "-filter_complex", "[1:a]volume=-34dB,pan=stereo|c0=c0|c1=c0[a]",
                "-map", "0:v:0", "-map", "[a]",
                "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "pcm_s24le",
                str(quiet_mov),
            ]
        )
        quiet_in_audit = audio_utils.probe_audio_streams(quiet_mov)
        self.assertLess(quiet_in_audit["audio_streams"][0]["mean_volume_db"], -50.0)
        self.assertGreater(quiet_in_audit["audio_streams"][0]["mean_volume_db"], -65.0)

        quiet_seg = self.tmp / "quiet_norm_seg.mp4"
        wave1.extract_normalized_segment(quiet_mov, {"ss": 0, "t": 2.5}, quiet_seg)
        quiet_audit = audio_utils.probe_audio_streams(quiet_seg)
        # Boosted out of -55 dB range into audible broadcast bed range
        self.assertGreater(quiet_audit["audio_streams"][0]["mean_volume_db"], -35.0)
        self.assertLessEqual(quiet_audit["audio_streams"][0]["max_volume_db"], -0.5)

        clip_mov = self.tmp / "clipping_prores.mov"
        _run_ffmpeg(
            [
                "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30000/1001:duration=3",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=3",
                "-filter_complex", "[1:a]volume=8.0,pan=stereo|c0=c0|c1=c0[a]",
                "-map", "0:v:0", "-map", "[a]",
                "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "pcm_s24le",
                str(clip_mov),
            ]
        )
        clip_seg = self.tmp / "clip_norm_seg.mp4"
        wave1.extract_normalized_segment(clip_mov, {"ss": 0, "t": 2.5}, clip_seg)
        clip_audit = audio_utils.probe_audio_streams(clip_seg)
        self.assertLessEqual(clip_audit["audio_streams"][0]["max_volume_db"], -0.5)

        # Verify final short audio filter contract
        af = wave1.build_final_short_audio_filter()
        self.assertIn("loudnorm=I=-16:TP=-1.5:LRA=11", af)
        self.assertLess(af.index("loudnorm=I=-16:TP=-1.5:LRA=11"), af.index("volume='if(lt(t,0.7),0.85,0.26)':eval=frame"))
        self.assertIn("amix=inputs=2:duration=first:dropout_transition=2:normalize=0", af)
        self.assertIn("alimiter=limit=0.95", af)
        self.assertNotIn("apad", af)

        # Execute final short audio filtergraph directly in FFmpeg (both quiet bed + VO and silent bed + VO)
        vo_mp3 = self.tmp / "test_vo.mp3"
        _run_ffmpeg(
            [
                "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=24000:duration=1.5",
                "-filter:a", "volume=0.3",
                "-c:a", "libmp3lame",
                str(vo_mp3),
            ]
        )
        mixed_out = self.tmp / "mixed_audio.m4a"
        _run_ffmpeg(
            [
                "-i", str(quiet_seg),
                "-i", str(vo_mp3),
                "-filter_complex", af,
                "-map", "[aout]",
                "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
                str(mixed_out),
            ]
        )
        mix_audit = audio_utils.probe_audio_streams(mixed_out)
        self.assertEqual(mix_audit["audio_streams"][0]["channels"], 2)
        self.assertEqual(mix_audit["audio_streams"][0]["sample_rate"], 48000)
        self.assertLessEqual(mix_audit["audio_streams"][0]["max_volume_db"], 0.0)

    def test_cached_catalog_routing_and_legacy_fallback(self) -> None:
        cached_multistream = {
            "audio_stream_count": 2,
            "audio_streams": [
                {"audio_index": 0, "channels": 1, "mean_volume_db": -87.3, "is_active": False, "channel_mode": "silent"},
                {"audio_index": 1, "channels": 1, "mean_volume_db": -22.5, "is_active": True, "channel_mode": "mono"},
            ],
        }
        with mock.patch.object(audio_utils, "probe_audio_streams") as mock_probe:
            route = audio_utils.resolve_audio_routing(None, catalog_entry=cached_multistream)
            mock_probe.assert_not_called()
        self.assertEqual(route.source, "catalog_cache")
        self.assertEqual(route.mode, "single_mono_stream")
        self.assertEqual(route.audio_map, "0:a:1")

        # Legacy catalog entry (no audio_stream_count / audio_streams) must fall back to live_probe
        legacy_entry = {
            "audio_codec": "pcm_s24le",
            "audio_channels": 2,
            "mean_volume": "-27.0 dB",
            "max_volume": "-12.3 dB",
        }
        self.assertFalse(audio_utils._catalog_has_usable_multistream_metadata(legacy_entry))


if __name__ == "__main__":
    unittest.main()
