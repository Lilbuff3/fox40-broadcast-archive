"""
Comprehensive unit and end-to-end empirical test suite for the
FOX40 Broadcast Archive Wave 2 Series & B2B Screener Pipeline.
"""

from __future__ import annotations

import copy
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

from PIL import Image

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_wave2_series_pipeline as w2  # noqa: E402


def _make_synthetic_interlaced_master(dest: pathlib.Path, duration_sec: float = 5.0, tone_hz: int = 440) -> None:
    """Creates a synthetic 720x480 29.97fps interlaced 4:3 MOV with 48kHz stereo audio."""
    cmd = [
        w2.FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"testsrc2=size=720x480:rate=30000/1001:duration={duration_sec}",
        "-f", "lavfi", "-i", f"sine=frequency={tone_hz}:sample_rate=48000:duration={duration_sec}",
        "-vf", "interlace",
        "-af", "pan=stereo|c0=c0|c1=c0,volume=0.35",
        "-c:v", "libx264", "-preset", "ultrafast", "-flags", "+ilme+ildct", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        str(dest),
    ]
    subprocess.run(cmd, check=True)


def _make_synthetic_silent_drone_master(dest: pathlib.Path, duration_sec: float = 5.0) -> None:
    """Creates a synthetic video-only (SILENT) progressive 16:9 30fps MOV simulating DJI drone footage."""
    cmd = [
        w2.FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate=30:duration={duration_sec}",
        "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        str(dest),
    ]
    subprocess.run(cmd, check=True)


def _make_synthetic_fire_file_video(dest: pathlib.Path, duration_sec: float = 4.0) -> None:
    """Creates a synthetic Fire_File_Video.mov with audible wildfire-like brown noise audio."""
    cmd = [
        w2.FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"color=c=0x441100:size=640x360:rate=30:duration={duration_sec}",
        "-f", "lavfi", "-i", f"anoisesrc=color=brown:sample_rate=48000:amplitude=0.25:duration={duration_sec}",
        "-af", "pan=stereo|c0=c0|c1=c0",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        str(dest),
    ]
    subprocess.run(cmd, check=True)


class TestWave2ManifestAndCatalogValidation(unittest.TestCase):
    def test_preflight_validation_passes_all_16_tier1_reels(self) -> None:
        report = w2.validate_wave2_manifests()
        self.assertTrue(report["valid"])
        self.assertEqual(report["wave2_tier1_count"], 16)
        self.assertEqual(report["wave1_tier1_count"], 3)
        self.assertEqual(report["total_case_files_tier1"], 19)
        self.assertEqual(report["coverage_pct"], 100.0)
        self.assertEqual(set(report["covered_catalog_ids"]), set(w2.EXPECTED_WAVE2_TIER1_IDS))
        self.assertEqual(report["episode_count"], 15)

    def test_track_episode_counts_and_puente_arc_structure(self) -> None:
        manifests = w2.load_track_manifests()
        self.assertEqual(len(manifests["true_crime"]["episodes"]), 5)
        self.assertEqual(len(manifests["puente_series"]["episodes"]), 4)
        self.assertEqual(len(manifests["camp_fire"]["episodes"]), 6)

        puente_ids = {
            src["catalog_id"]
            for ep in manifests["puente_series"]["episodes"]
            for src in ep["sources"]
        }
        self.assertEqual(
            puente_ids,
            {"FOX40-0003", "FOX40-0004", "FOX40-0006", "FOX40-0008", "FOX40-0009"},
        )

        camp_fire_ids = {
            src["catalog_id"]
            for ep in manifests["camp_fire"]["episodes"]
            for src in ep["sources"]
        }
        self.assertEqual(
            camp_fire_ids,
            {"FOX40-0016", "FOX40-0017", "FOX40-0018", "FOX40-0019", "FOX40-0020", "FOX40-0022"},
        )

    def test_unified_manifest_covers_all_15_episodes_and_16_reels(self) -> None:
        unified = json.loads(w2.UNIFIED_MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(len(unified["episodes"]), 15)
        self.assertEqual(unified["coverage"]["wave2_tier1_count"], 16)
        self.assertEqual(unified["coverage"]["coverage_pct"], 100.0)
        self.assertEqual(unified["ambient_audio_bed"]["drive_id"], w2.AMBIENT_FIRE_BED_DRIVE_ID)

        covered = {
            cid
            for ep in unified["episodes"]
            for cid in ep["source_catalog_ids"]
        }
        self.assertEqual(covered, set(w2.EXPECTED_WAVE2_TIER1_IDS))
        for ep in unified["episodes"]:
            self.assertLess(len(ep["title"]), 52)
            self.assertTrue(ep["title"].endswith("| Case Files"))
            for mode in w2.REQUIRED_OUTPUT_MODES:
                self.assertIn(mode, ep["outputs"])

    def test_validation_rejects_drive_id_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = pathlib.Path(tmp)
            shutil.copytree(w2.WAVE2_MANIFESTS_DIR, tmp_dir / "wave2_manifests")
            tc_path = tmp_dir / "wave2_manifests" / "true_crime.json"
            data = json.loads(tc_path.read_text(encoding="utf-8"))
            data["episodes"][0]["sources"][0]["drive_id"] = "INVALID_DRIVE_ID"
            tc_path.write_text(json.dumps(data), encoding="utf-8")

            with self.assertRaises(ValueError) as ctx:
                w2.validate_wave2_manifests(manifests_dir=tmp_dir / "wave2_manifests")
            self.assertIn("drive_id mismatch", str(ctx.exception))

    def test_code_hygiene_no_artificial_thumbnail_filters_or_circles(self) -> None:
        script_text = (REPO_ROOT / "scripts" / "build_wave2_series_pipeline.py").read_text(encoding="utf-8")
        self.assertNotIn("ImageEnhance.Contrast", script_text)
        self.assertNotIn("ImageEnhance.Sharpness", script_text)
        self.assertNotIn("ImageEnhance.Color", script_text)
        self.assertIsNone(re.search(r"draw\.ellipse\(|draw\.arc\(", script_text))


class TestFFmpegFilterStandards(unittest.TestCase):
    def test_interlaced_masters_enforce_5994_bwdif(self) -> None:
        vf_short = w2.build_segment_normalize_vf("interlaced_4x3", "short")
        vf_long = w2.build_segment_normalize_vf("interlaced_4x3", "longform")
        self.assertIn("bwdif=mode=1:parity=-1:deint=0,fps=60000/1001", vf_short)
        self.assertIn("bwdif=mode=1:parity=-1:deint=0,fps=60000/1001", vf_long)

    def test_progressive_drone_reels_never_use_bwdif(self) -> None:
        vf_short = w2.build_segment_normalize_vf("progressive_16x9", "short")
        vf_long = w2.build_segment_normalize_vf("progressive_16x9", "longform")
        self.assertNotIn("bwdif", vf_short)
        self.assertNotIn("bwdif", vf_long)

    def test_short_uses_fast_vertical_blur_and_bounded_amix(self) -> None:
        manifests = w2.load_track_manifests()
        ep = manifests["true_crime"]["episodes"][0]
        vf, af = w2.build_short_filter_complex(ep, has_vo=True)
        self.assertIn("scale=270:480", vf)
        self.assertIn("boxblur=10:2", vf)
        self.assertIn("scale=1080:1920", vf)
        self.assertIn("amix=inputs=2:duration=first:dropout_transition=2:normalize=0", af)
        self.assertNotIn("apad", af)

    def test_screener_reuses_b2b_watermark_pattern(self) -> None:
        vf = w2.build_screener_vf("interlaced_4x3", "REEL ID: FOX40-0001 | ARCHIVAL SCREENER")
        self.assertIn("drawbox=x=0:y=ih-85:w=iw:h=65:color=black@0.65:t=fill", vf)
        self.assertIn("drawtext=", vf)
        self.assertIn("ARCHIVAL SCREENER", vf)


class TestEndToEndPipelineEmpirical(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            raise unittest.SkipTest("ffmpeg/ffprobe not installed")
        cls.tmp_root = pathlib.Path(tempfile.mkdtemp(prefix="fox40_w2_test_"))
        cls.raw_src_dir = cls.tmp_root / "raw_sources"
        cls.raw_src_dir.mkdir(parents=True, exist_ok=True)

        # Create realistic synthetic masters matching manifest drive_names
        _make_synthetic_interlaced_master(
            cls.raw_src_dir / "FOR_AMY_2__Untitled_06_6328893.mov", duration_sec=4.0, tone_hz=440
        )
        _make_synthetic_interlaced_master(
            cls.raw_src_dir / "FOR_AMY_2__PUENTE2_7228680.mov", duration_sec=4.0, tone_hz=330
        )
        _make_synthetic_interlaced_master(
            cls.raw_src_dir / "FOR_AMY_2__PUENTE4_7228687.mov", duration_sec=4.0, tone_hz=520
        )
        _make_synthetic_silent_drone_master(
            cls.raw_src_dir / "Old_desktop_stuff__DJI_0007_9223095.MOV", duration_sec=4.0
        )
        _make_synthetic_fire_file_video(
            cls.raw_src_dir / "FOR_KATIE__Fire_File_Video_7094994.mov", duration_sec=3.0
        )

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp_root, ignore_errors=True)

    def _trimmed_episode(self, track: str, ep_id: str) -> tuple[dict, dict]:
        manifests = w2.load_track_manifests()
        m = manifests[track]
        ep = copy.deepcopy(next(e for e in m["episodes"] if e["id"] == ep_id))
        # Trim segment durations to 1.5s-2.0s so empirical FFmpeg tests run in seconds
        for seg in ep["short_segments"]:
            seg["ss"] = 0.2
            seg["t"] = 1.2
        for seg in ep["longform_segments"]:
            seg["ss"] = 0.2
            seg["t"] = 1.8
        ep["thumb_ts"] = 0.8
        return m, ep

    def test_true_crime_all_three_modes_thumbs_and_resume(self) -> None:
        work_root = self.tmp_root / "work_tc01"
        m, ep = self._trimmed_episode("true_crime", "UCF_W2_TC01")

        res = w2.process_episode(
            episode=ep,
            track_manifest=m,
            requested_modes=w2.REQUIRED_OUTPUT_MODES,
            work_root=work_root,
            raw_source_dir=self.raw_src_dir,
            enable_vo=False,
            sync_repo_thumbs=False,
        )
        self.assertEqual(res["status"], "completed")

        # Verify all 3 output MP4s
        for mode, (ew, eh) in [
            ("9x16_short", (1080, 1920)),
            ("16x9_longform", (1920, 1080)),
            ("16x9_screener", (1920, 1080)),
        ]:
            mp4 = pathlib.Path(res["outputs"][mode]["path"])
            self.assertTrue(mp4.exists())
            metrics = w2.verify_rendered_mp4(mp4, ew, eh, expect_5994=True, require_audible=True)
            self.assertEqual(metrics["r_frame_rate"], "60000/1001")
            self.assertEqual(metrics["channels"], 2)
            self.assertEqual(metrics["sample_rate"], 48000)

        # Verify thumbnails
        with Image.open(res["yt_thumb"]) as im:
            self.assertEqual(im.size, (1280, 720))
        with Image.open(res["vert_cover"]) as im:
            self.assertEqual(im.size, (1080, 1920))

        # Verify raw cache purged
        self.assertEqual(list((work_root / "raw_cache").iterdir()), [])

        # Test resumability: delete only 16x9_screener and re-run
        short_p = pathlib.Path(res["outputs"]["9x16_short"]["path"])
        long_p = pathlib.Path(res["outputs"]["16x9_longform"]["path"])
        screener_p = pathlib.Path(res["outputs"]["16x9_screener"]["path"])

        short_mtime = short_p.stat().st_mtime_ns
        long_mtime = long_p.stat().st_mtime_ns
        screener_p.unlink()
        time.sleep(0.05)

        res2 = w2.process_episode(
            episode=ep,
            track_manifest=m,
            requested_modes=w2.REQUIRED_OUTPUT_MODES,
            work_root=work_root,
            raw_source_dir=self.raw_src_dir,
            enable_vo=False,
            sync_repo_thumbs=False,
        )
        self.assertEqual(res2["status"], "completed")
        self.assertEqual(short_p.stat().st_mtime_ns, short_mtime, "9x16_short should not be re-rendered on resume")
        self.assertEqual(long_p.stat().st_mtime_ns, long_mtime, "16x9_longform should not be re-rendered on resume")
        self.assertTrue(screener_p.exists(), "Missing 16x9_screener should be rebuilt on resume")

    def test_puente_multi_reel_bounded_raw_cache_cleanup(self) -> None:
        work_root = self.tmp_root / "work_p02"
        m, ep = self._trimmed_episode("puente_series", "UCF_W2_P02")

        max_raw_files_seen = 0
        orig_extract = w2.extract_normalized_segment

        def spy_extract(*args, **kwargs):
            nonlocal max_raw_files_seen
            raw_files = list((work_root / "raw_cache").iterdir())
            max_raw_files_seen = max(max_raw_files_seen, len(raw_files))
            return orig_extract(*args, **kwargs)

        w2.extract_normalized_segment = spy_extract
        try:
            res = w2.process_episode(
                episode=ep,
                track_manifest=m,
                requested_modes=w2.REQUIRED_OUTPUT_MODES,
                work_root=work_root,
                raw_source_dir=self.raw_src_dir,
                enable_vo=False,
                sync_repo_thumbs=False,
            )
        finally:
            w2.extract_normalized_segment = orig_extract

        self.assertEqual(res["status"], "completed")
        self.assertEqual(max_raw_files_seen, 1, "Peak raw cache must stay bounded to 1 source master at a time")
        self.assertEqual(list((work_root / "raw_cache").iterdir()), [])

    def test_camp_fire_silent_drone_gets_audible_ambient_audio_bed(self) -> None:
        work_root = self.tmp_root / "work_cf01"
        raw_cache = work_root / "raw_cache"
        inter_root = work_root / "intermediate"
        raw_cache.mkdir(parents=True, exist_ok=True)
        inter_root.mkdir(parents=True, exist_ok=True)

        m, ep = self._trimmed_episode("camp_fire", "UCF_W2_CF01")

        # Verify synthetic drone input really has NO audio stream
        drone_info = w2.probe_media(self.raw_src_dir / "Old_desktop_stuff__DJI_0007_9223095.MOV")
        self.assertFalse(any(s.get("codec_type") == "audio" for s in drone_info["streams"]))

        bed_path = w2.prepare_fire_ambient_bed(
            m["ambient_audio_bed"],
            raw_cache_dir=raw_cache,
            inter_dir=inter_root,
            raw_source_dir=self.raw_src_dir,
        )
        self.assertTrue(bed_path.exists())
        self.assertEqual(list(raw_cache.iterdir()), [], "Fire_File_Video.mov raw master must be purged after bed extraction")

        res = w2.process_episode(
            episode=ep,
            track_manifest=m,
            requested_modes=w2.REQUIRED_OUTPUT_MODES,
            work_root=work_root,
            raw_source_dir=self.raw_src_dir,
            ambient_bed_path=bed_path,
            enable_vo=False,
            sync_repo_thumbs=False,
        )
        self.assertEqual(res["status"], "completed")

        for mode, (ew, eh) in [
            ("9x16_short", (1080, 1920)),
            ("16x9_longform", (1920, 1080)),
            ("16x9_screener", (1920, 1080)),
        ]:
            mp4 = pathlib.Path(res["outputs"][mode]["path"])
            metrics = w2.verify_rendered_mp4(mp4, ew, eh, expect_5994=False, require_audible=True)
            # Native progressive 30fps preserved (not bwdif forced to 59.94)
            self.assertEqual(metrics["r_frame_rate"], "30/1")
            self.assertIsNotNone(metrics["mean_volume_db"])
            self.assertGreater(metrics["mean_volume_db"], -60.0)

        self.assertEqual(list(raw_cache.iterdir()), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
