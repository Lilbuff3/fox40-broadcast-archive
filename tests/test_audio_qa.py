"""Empirical audio QA and filtergraph regression tests for FOX40 Broadcast Archive."""

import pathlib
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tests"))

import test_adversarial_empirical as qa  # noqa: E402


def _render_synthetic_master(out_mp4: pathlib.Path, audio_filter: str) -> None:
    """Render a short 1080x1920 59.94 fps progressive MP4 with realistic mean loudness and loud transients."""
    # Archival bed: stereo pink noise; Voiceover: moderate body + loud transient bursts that engage alimiter
    vo_expr = (
        "0.09*sin(2*PI*440*t)"
        "+0.85*between(mod(t,0.7),0.0,0.08)*pow(sin(PI*mod(t,0.7)/0.08),2)*sin(2*PI*997*t)"
    )
    cmd = [
        qa.FFMPEG_BIN, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", "color=c=black:s=1080x1920:r=60000/1001:d=3.0",
        "-f", "lavfi", "-i", "anoisesrc=color=pink:amplitude=0.22:d=3.0:r=48000",
        "-f", "lavfi", "-i", f"aevalsrc='{vo_expr}':s=48000:d=2.2",
        "-filter_complex", f"[1:a]pan=stereo|c0=c0|c1=c0[bed];{audio_filter}",
        "-map", "0:v", "-map", "[aout]",
        "-r", "60000/1001",
        "-pix_fmt", "yuv420p",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True)


class TestAudioQA(unittest.TestCase):
    def test_build_script_uses_disabled_alimiter_without_apad(self):
        script_text = (REPO_ROOT / "scripts" / "build_launch_wave1_videos.py").read_text(encoding="utf-8")
        self.assertIn("alimiter=limit=0.85:level=disabled[aout]", script_text)
        self.assertNotIn("alimiter=limit=0.95", script_text)
        self.assertIn("volume='if(lt(t,0.7),0.85,0.26)':eval=frame", script_text)
        self.assertIn("adelay=600|600", script_text)
        self.assertNotIn("apad", script_text)

    def test_qa_rejects_clipped_0dbfs_master(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            clipped_mp4 = pathlib.Path(tmp_dir) / "MTV_01_clipped.mp4"
            # Legacy filtergraph with alimiter=limit=0.95 (auto-leveling enabled)
            af_clipped = (
                "[bed]volume='if(lt(t,0.7),0.85,0.26)':eval=frame[a_orig];"
                "[2:a]aresample=48000,adelay=600|600,pan=stereo|c0=c0|c1=c0,volume=1.35[a_vo];"
                "[a_orig][a_vo]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,"
                "alimiter=limit=0.95[aout]"
            )
            _render_synthetic_master(clipped_mp4, af_clipped)

            passed, result = qa.inspect_video_master(clipped_mp4)
            self.assertIsNotNone(result)
            self.assertFalse(passed)
            self.assertEqual(result["status"], "FAIL")
            self.assertFalse(result["is_clean_audio"])
            self.assertGreater(result["mean_volume_db"], -30.0)
            self.assertLess(result["mean_volume_db"], -15.0)
            self.assertIsNotNone(result["max_volume_db"])
            self.assertIsNotNone(result["true_peak_dbtp"])
            self.assertIsNotNone(result["integrated_lufs"])
            self.assertGreater(result["max_volume_db"], -0.5)
            self.assertGreater(result["true_peak_dbtp"], -1.0)

    def test_qa_passes_limited_master_with_headroom_and_sync(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            clean_mp4 = pathlib.Path(tmp_dir) / "MTV_01_clean.mp4"
            # Exact updated audio filtergraph from scripts/build_launch_wave1_videos.py
            af_clean = (
                "[bed]volume='if(lt(t,0.7),0.85,0.26)':eval=frame[a_orig];"
                "[2:a]aresample=48000,adelay=600|600,pan=stereo|c0=c0|c1=c0,volume=1.35[a_vo];"
                "[a_orig][a_vo]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,"
                "alimiter=limit=0.85:level=disabled[aout]"
            )
            _render_synthetic_master(clean_mp4, af_clean)

            passed, result = qa.inspect_video_master(clean_mp4)
            self.assertIsNotNone(result)
            self.assertTrue(passed)
            self.assertEqual(result["status"], "PASS")
            self.assertTrue(result["is_clean_audio"])
            self.assertLessEqual(result["max_volume_db"], -0.5)
            self.assertLessEqual(result["true_peak_dbtp"], -1.0)
            self.assertGreater(result["mean_volume_db"], -30.0)
            self.assertLess(result["mean_volume_db"], -15.0)
            self.assertIsNotNone(result["integrated_lufs"])
            self.assertLessEqual(result["sync_delta_ms"], 35.0)

    def test_analyze_audio_metrics_raises_on_invalid_input(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            bad_file = pathlib.Path(tmp_dir) / "corrupt.mp4"
            bad_file.write_bytes(b"not a valid media file")
            with self.assertRaises(subprocess.CalledProcessError):
                qa.analyze_audio_metrics(bad_file)

    def test_docs_and_agents_match_filtergraph_and_qa(self):
        docs_text = (REPO_ROOT / "docs" / "04_video_deliverable_production_and_packaging.md").read_text(encoding="utf-8")
        agents_text = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")

        for text in (docs_text, agents_text):
            self.assertIn("if(lt(t,0.7),0.85,0.26)", text)
            self.assertIn("adelay=600|600", text)
            self.assertIn("alimiter=limit=0.85:level=disabled", text)
            self.assertIn("ebur128=peak=true", text)
        self.assertNotIn("alimiter=limit=0.95", docs_text)

    def test_existing_hygiene_and_py_compile_suites(self):
        hygiene_ok, _ = qa.test_titling_and_hygiene()
        compile_ok, _ = qa.test_py_compile()
        self.assertTrue(hygiene_ok)
        self.assertTrue(compile_ok)


if __name__ == "__main__":
    unittest.main()
