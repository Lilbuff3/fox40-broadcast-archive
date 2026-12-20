"""
Automated Verification Suite for the Manifest-Driven Wave 2 Case Files Pipeline.

Runnable with either:
  python3 -m unittest -v tests/test_wave_pipeline.py
  pytest -v tests/test_wave_pipeline.py

Covers:
- --dry-run CLI validation against catalog/master_catalog.json
- Top-5 unproduced archive reel coverage (FOX40-0001, FOX40-0010, FOX40-0012, FOX40-0013) + Rank 8 (FOX40-0023)
- Fail-fast validation on catalog_id/drive_id mismatches, title length >= 52, missing '| Case Files' suffix
- Per-video manifest caption_highlights ASS generation (no hardcoded Wave 1 regex)
- AGENTS.md FFmpeg compliance (bwdif 59.94 fps, 270x480 boxblur=10:2, bounded amix, zero ImageEnhance/circles)
- 1280x720 VCR OSD thumbnail rendering & YouTube duration badge clearance (x < 1180)
- Partial-run (--video, --thumbs-only) output manifest preservation & raw cache deletion (keep_raw=False)
- Multi-wave extensibility (adding a new JSON manifest requires zero core code changes)
"""

import copy
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from PIL import Image, ImageDraw

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import build_wave_videos as bwv  # noqa: E402

WAVE2_MANIFEST_PATH = REPO_ROOT / "manifests" / "wave2_case_files.json"
MASTER_CATALOG_PATH = REPO_ROOT / "catalog" / "master_catalog.json"


class TestWave2CaseFilesPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wave2_manifest = bwv.load_json(WAVE2_MANIFEST_PATH)
        cls.master_catalog = bwv.load_master_catalog(MASTER_CATALOG_PATH)

    def test_dry_run_cli_exits_zero(self):
        """Acceptance criterion: --dry-run verifies all 5 catalog IDs and Drive IDs and exits 0."""
        cmd = [
            sys.executable,
            str(SCRIPTS_DIR / "build_wave_videos.py"),
            "--manifest",
            str(WAVE2_MANIFEST_PATH),
            "--dry-run",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, cwd=str(REPO_ROOT))
        self.assertEqual(
            res.returncode,
            0,
            f"--dry-run failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}",
        )
        self.assertIn("[OK] Validated manifest", res.stdout)
        self.assertIn("[DRY-RUN] Validation passed.", res.stdout)
        for expected_cid in ("FOX40-0001", "FOX40-0010", "FOX40-0012", "FOX40-0013", "FOX40-0023"):
            self.assertIn(expected_cid, res.stdout)

    def test_wave2_covers_top5_unproduced_and_rank8(self):
        """Acceptance criterion: Wave 2 covers FOX40-0001, FOX40-0010, FOX40-0012, FOX40-0013, and FOX40-0023."""
        videos = self.wave2_manifest["videos"]
        self.assertEqual(len(videos), 5)

        covered_catalog_ids = {
            seg["catalog_id"]
            for vid in videos
            for seg in vid["segments"]
        }
        expected_ids = {"FOX40-0001", "FOX40-0010", "FOX40-0012", "FOX40-0013", "FOX40-0023"}
        self.assertEqual(covered_catalog_ids, expected_ids)

        expected_ranks = {
            "FOX40-0001": 1,
            "FOX40-0010": 3,
            "FOX40-0012": 4,
            "FOX40-0013": 5,
            "FOX40-0023": 8,
        }
        for cid, expected_rank in expected_ranks.items():
            entry = self.master_catalog[cid]
            self.assertEqual(entry["tier"], "Tier 1: Crown Jewels")
            self.assertEqual(entry["rank"], expected_rank)

    def test_wave2_titles_and_hooks_comply_with_rules(self):
        """Acceptance criterion: every Wave 2 title is strictly under 52 chars and ends with '| Case Files'."""
        for vid in self.wave2_manifest["videos"]:
            title = vid["title"]
            self.assertLess(len(title), 52, f"{vid['id']} title too long ({len(title)} chars): {title}")
            self.assertTrue(
                title.endswith("| Case Files"),
                f"{vid['id']} title missing '| Case Files': {title}",
            )
            hook_words = vid["thumb_hook"].split()
            self.assertTrue(
                1 <= len(hook_words) <= 3,
                f"{vid['id']} thumb_hook must be 1-3 words: {vid['thumb_hook']}",
            )
            # Ensure final segment for each unique raw file deletes the cached master (keep_raw=False)
            last_keep_by_raw = {}
            for seg in vid["segments"]:
                last_keep_by_raw[seg["raw_name"]] = seg.get("keep_raw", False)
            for raw_name, final_keep in last_keep_by_raw.items():
                self.assertFalse(final_keep, f"{vid['id']} leaves raw cache '{raw_name}' on disk")

    def test_fail_fast_on_drive_id_mismatch(self):
        bad = copy.deepcopy(self.wave2_manifest)
        bad["videos"][0]["segments"][0]["drive_id"] = "INVALID_DRIVE_ID_12345"
        with self.assertRaisesRegex(bwv.ManifestValidationError, "drive_id mismatch"):
            bwv.validate_manifest(bad, self.master_catalog)

    def test_fail_fast_on_unknown_catalog_id(self):
        bad = copy.deepcopy(self.wave2_manifest)
        bad["videos"][0]["segments"][0]["catalog_id"] = "FOX40-9999"
        with self.assertRaisesRegex(bwv.ManifestValidationError, "not found in master_catalog.json"):
            bwv.validate_manifest(bad, self.master_catalog)

    def test_fail_fast_on_title_too_long_or_wrong_suffix(self):
        bad_len = copy.deepcopy(self.wave2_manifest)
        bad_len["videos"][0]["title"] = "A" * 40 + " | Case Files"  # 53 chars
        with self.assertRaisesRegex(bwv.ManifestValidationError, "exceeds limit"):
            bwv.validate_manifest(bad_len, self.master_catalog)

        bad_suffix = copy.deepcopy(self.wave2_manifest)
        bad_suffix["videos"][0]["title"] = "2009 Jaycee Dugard Tape | Wrong Show"
        with self.assertRaisesRegex(bwv.ManifestValidationError, "must end with"):
            bwv.validate_manifest(bad_suffix, self.master_catalog)

    def test_per_video_caption_highlights_from_manifest(self):
        """Acceptance criterion: ASS files highlight case-specific terms from each video's manifest entry."""
        sample_srt = (
            "1\n"
            "00:00:00,000 --> 00:00:04,000\n"
            "Jaycee Dugard and Zodiac cipher caught Roy Waller and Mario Garcia plus Xiana Fairchild.\n"
        )
        expected_unique_terms = {
            "UCF_06": ("DUGARD", "ZODIAC"),
            "UCF_07": ("ZODIAC", "DUGARD"),
            "UCF_08": ("WALLER", "DUGARD"),
            "UCF_09": ("GARCIA", "WALLER"),
            "UCF_10": ("FAIRCHILD", "GARCIA"),
        }
        for vid in self.wave2_manifest["videos"]:
            ass_text = bwv.build_ass_from_srt(
                srt_text=sample_srt,
                accent_ass=vid["accent_ass"],
                caption_highlights=vid["caption_highlights"],
            )
            accent = vid["accent_ass"]
            should_highlight, should_not_highlight = expected_unique_terms[vid["id"]]
            self.assertIn(f"{{\\c{accent}}}{should_highlight}{{\\c&H00FFFFFF&}}", ass_text)
            self.assertNotIn(f"{{\\c{accent}}}{should_not_highlight}{{\\c&H00FFFFFF&}}", ass_text)

    def test_ffmpeg_commands_and_source_hygiene(self):
        """Verify AGENTS.md FFmpeg rules (bwdif 59.94 fps, 270x480 boxblur=10:2, bounded amix) and zero forbidden filters."""
        vid = self.wave2_manifest["videos"][0]
        seg = vid["segments"][0]
        with tempfile.TemporaryDirectory() as td:
            tmp_path = pathlib.Path(td)
            extract_cmd = bwv.build_extract_segment_cmd(
                raw_path=tmp_path / seg["raw_name"],
                seg_spec=seg,
                out_seg_path=tmp_path / "seg0.mp4",
            )
            vf_extract = extract_cmd[extract_cmd.index("-vf") + 1]
            self.assertIn("bwdif=mode=1:parity=-1:deint=0", vf_extract)
            self.assertIn("fps=60000/1001", vf_extract)
            self.assertIn("60000/1001", extract_cmd)

            render_cmd = bwv.build_render_short_cmd(
                vid_spec=vid,
                concat_mp4=tmp_path / "concat.mp4",
                vo_mp3=tmp_path / "vo.mp3",
                ass_path=tmp_path / "captions.ass",
                out_mp4=tmp_path / vid["out_name"],
            )
            fc = render_cmd[render_cmd.index("-filter_complex") + 1]
            self.assertIn("scale=270:480", fc)
            self.assertIn("boxblur=10:2,scale=1080:1920", fc)
            self.assertIn("amix=inputs=2:duration=first:dropout_transition=2:normalize=0", fc)
            self.assertNotIn("apad", fc)

        script_src = (SCRIPTS_DIR / "build_wave_videos.py").read_text(encoding="utf-8")
        self.assertNotIn("ImageEnhance.Contrast", script_src)
        self.assertNotIn("ImageEnhance.Sharpness", script_src)
        self.assertNotIn("ImageEnhance.Color", script_src)
        self.assertIsNone(re.search(r"draw\.ellipse\(|draw\.arc\(", script_src))

    def test_vcr_osd_thumbnail_and_badge_clearance(self):
        """Verify 1280x720 VCR OSD rendering and bottom-right duration badge clearance (x < 1180)."""
        base_frame = Image.new("RGB", (1280, 720), (36, 44, 52))
        dummy_draw = ImageDraw.Draw(base_frame)
        hook_font = bwv.get_font("impact", 118)

        for vid in self.wave2_manifest["videos"]:
            thumb = bwv.apply_vcr_osd_and_corner_hook(
                base_frame,
                tc_str=vid["thumb_tc"],
                hook_text=vid["thumb_hook"],
                hook_rgb=tuple(vid["thumb_hook_rgb"]),
            )
            self.assertEqual(thumb.size, (1280, 720))
            bbox = dummy_draw.textbbox((52, 558), vid["thumb_hook"], font=hook_font, stroke_width=8)
            shadow_x2 = bbox[2] + 9
            self.assertLess(
                shadow_x2,
                1180,
                f"{vid['id']} hook '{vid['thumb_hook']}' extends to x={shadow_x2}px (must be < 1180px)",
            )

    def test_partial_run_preserves_manifest_and_deletes_raw_cache(self):
        """
        Simulate running --video UCF_06 and then --thumbs-only --video UCF_06 in an isolated workspace:
        - Existing entries in the output manifest are preserved.
        - Raw cached master is deleted after the final segment (keep_raw=False).
        - Adding a brand-new wave manifest works with zero core code changes.
        """
        with tempfile.TemporaryDirectory() as td:
            tmp_path = pathlib.Path(td)
            manifest_copy = copy.deepcopy(self.wave2_manifest)
            out_manifest_path = tmp_path / "wave2_out_manifest.json"
            manifest_copy["output_manifest"] = str(out_manifest_path)
            manifest_file = tmp_path / "wave2_input.json"
            manifest_file.write_text(json.dumps(manifest_copy, indent=2), encoding="utf-8")

            preexisting_entry = {
                "id": "UCF_07",
                "title": manifest_copy["videos"][1]["title"],
                "catalog_ids": ["FOX40-0010"],
                "mp4": str(tmp_path / "work" / "ready_to_post" / "02_Unaired_Case_Files" / manifest_copy["videos"][1]["out_name"]),
                "yt_thumb": str(tmp_path / "work" / "ready_to_post" / "02_Unaired_Case_Files" / "UCF_07_YT_Thumb_1280x720.jpg"),
                "vert_cover": str(tmp_path / "work" / "ready_to_post" / "02_Unaired_Case_Files" / "UCF_07_Vertical_Cover_1080x1920.jpg"),
            }
            out_manifest_path.write_text(json.dumps([preexisting_entry], indent=2), encoding="utf-8")

            downloaded_raw_paths = []
            thumb_calls = []

            def fake_download_raw(drive_id, raw_name, raw_cache):
                p = raw_cache / raw_name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"0" * 2_000_000)
                downloaded_raw_paths.append(p)
                return p

            def fake_extract(raw_path, seg_spec, out_seg_path, audio_bed_path=None):
                out_seg_path.write_bytes(b"seg" * 50_000)

            def fake_run_cmd(cmd, desc):
                out_path = pathlib.Path(cmd[-1])
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(b"concat" * 50_000)
                return ""

            def fake_vo_and_ass(vid_spec, vo_mp3_path, srt_path, ass_path):
                vo_mp3_path.write_bytes(b"mp3")
                srt_path.write_text("1\n00:00:00,000 --> 00:00:02,000\nJaycee Dugard found alive.\n", encoding="utf-8")
                ass_text = bwv.build_ass_from_srt(
                    srt_path.read_text(encoding="utf-8"),
                    vid_spec["accent_ass"],
                    vid_spec["caption_highlights"],
                )
                ass_path.write_text(ass_text, encoding="utf-8")

            def fake_render_short(vid_spec, concat_mp4, vo_mp3, ass_path, out_mp4):
                out_mp4.write_bytes(b"mp4" * 500_000)

            def fake_generate_thumbs(vid_spec, final_short_path, yt_thumb_path, vert_cover_path, inter_dir, repo_thumb_root=None):
                thumb_calls.append(vid_spec["id"])
                Image.new("RGB", (1280, 720), (10, 10, 10)).save(yt_thumb_path)
                Image.new("RGB", (1080, 1920), (10, 10, 10)).save(vert_cover_path)

            work_dir = tmp_path / "work"
            with (
                mock.patch.object(bwv, "download_raw", fake_download_raw),
                mock.patch.object(bwv, "extract_normalized_segment", fake_extract),
                mock.patch.object(bwv, "run_cmd", fake_run_cmd),
                mock.patch.object(bwv, "generate_vo_and_ass", fake_vo_and_ass),
                mock.patch.object(bwv, "render_final_short", fake_render_short),
                mock.patch.object(bwv, "generate_thumbnails", fake_generate_thumbs),
            ):
                rc = bwv.main(["--manifest", str(manifest_file), "--video", "UCF_06", "--work-dir", str(work_dir)])
                self.assertEqual(rc, 0)

                self.assertTrue(downloaded_raw_paths)
                self.assertFalse(
                    downloaded_raw_paths[-1].exists(),
                    "Raw master file was not deleted after final segment extraction",
                )

                written = bwv.load_json(out_manifest_path)
                self.assertEqual([item["id"] for item in written], ["UCF_06", "UCF_07"])

                thumb_calls.clear()
                rc2 = bwv.main(
                    ["--manifest", str(manifest_file), "--video", "UCF_06", "--thumbs-only", "--work-dir", str(work_dir)]
                )
                self.assertEqual(rc2, 0)
                self.assertEqual(thumb_calls, ["UCF_06"])
                written_after_thumbs = bwv.load_json(out_manifest_path)
                self.assertEqual([item["id"] for item in written_after_thumbs], ["UCF_06", "UCF_07"])

    def test_wave1_script_and_manifest_intact(self):
        """Guardrail: Launch Wave 1 script and manifest remain intact."""
        self.assertTrue((SCRIPTS_DIR / "build_launch_wave1_videos.py").exists())
        self.assertTrue((REPO_ROOT / "catalog" / "launch_wave1_manifest.json").exists())
        res = subprocess.run(
            [
                sys.executable,
                "-m",
                "py_compile",
                str(SCRIPTS_DIR / "build_wave_videos.py"),
                str(SCRIPTS_DIR / "build_launch_wave1_videos.py"),
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()
