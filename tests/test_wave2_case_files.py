"""
Unit and contract tests for scripts/build_wave2_case_files_videos.py
and catalog/wave2_case_files_manifest.json.
"""

import importlib.util
import json
import pathlib
import py_compile
import re
import tempfile
import unittest
from unittest import mock

from PIL import Image, ImageDraw

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "scripts" / "build_wave2_case_files_videos.py"
MANIFEST_PATH = REPO_ROOT / "catalog" / "wave2_case_files_manifest.json"
MASTER_CATALOG_PATH = REPO_ROOT / "catalog" / "master_catalog.json"


def _load_wave2_module():
    spec = importlib.util.spec_from_file_location("build_wave2_case_files_videos", SCRIPT_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestWave2CaseFiles(unittest.TestCase):
    def test_python_syntax_validation(self):
        py_compile.compile(str(SCRIPT_PATH), doraise=True)

    def test_cli_flags_supported(self):
        mod = _load_wave2_module()
        args_default = mod.parse_args([])
        self.assertFalse(args_default.force)
        self.assertFalse(args_default.thumbs_only)
        self.assertIsNone(args_default.video)

        args_custom = mod.parse_args(["--force", "--thumbs-only", "--video", "UCF_06,UCF_08"])
        self.assertTrue(args_custom.force)
        self.assertTrue(args_custom.thumbs_only)
        self.assertEqual(args_custom.video, "UCF_06,UCF_08")

    def test_videos_match_master_catalog_drive_ids(self):
        mod = _load_wave2_module()
        catalog = json.loads(MASTER_CATALOG_PATH.read_text(encoding="utf-8"))
        by_id = {item["id"]: item for item in catalog}

        expected_mapping = {
            "UCF_06": "FOX40-0001",
            "UCF_07": "FOX40-0010",
            "UCF_08": "FOX40-0012",
            "UCF_09": "FOX40-0013",
        }

        self.assertEqual([v["id"] for v in mod.VIDEOS], list(expected_mapping.keys()))

        for vid in mod.VIDEOS:
            cat_id = expected_mapping[vid["id"]]
            self.assertEqual(vid["catalog_id"], cat_id)
            cat_entry = by_id[cat_id]
            self.assertEqual(vid["brand"], "Unaired Case Files")
            self.assertTrue(vid["segments"], f"{vid['id']} has no segments")
            total_dur = sum(seg["t"] for seg in vid["segments"])
            self.assertGreaterEqual(total_dur, 30.0)
            self.assertLess(total_dur, 60.0)
            for seg in vid["segments"]:
                self.assertEqual(seg["drive_id"], cat_entry["drive_id"])
                self.assertEqual(seg["raw_name"], cat_entry["drive_name"])

    def test_ass_highlight_regex_and_generation(self):
        mod = _load_wave2_module()
        required_terms = [
            "2005", "2009", "2018",
            "Dugard", "Probyn", "Grant", "Zodiac",
            "Waller", "NorCal", "Garcia", "Wilson",
        ]
        for term in required_terms:
            self.assertIsNotNone(mod.HIGHLIGHT_RE.search(term), f"HIGHLIGHT_RE failed to match {term}")
            self.assertIsNotNone(mod.HIGHLIGHT_RE.search(term.upper()), f"HIGHLIGHT_RE failed to match {term.upper()}")

        sample_srt = (
            "1\n"
            "00:00:00,000 --> 00:00:04,000\n"
            "In 2009 Jaycee Dugard and Carl Probyn made headlines after Zodiac and Grant.\n\n"
            "2\n"
            "00:00:04,500 --> 00:00:08,500\n"
            "In 2018 NorCal suspect Waller and 2005 defendant Garcia faced Wilson evidence.\n"
        )
        ass_out = mod.build_ass_from_srt(sample_srt, "&H004444EF")
        self.assertIn("[Script Info]", ass_out)
        self.assertIn("PlayResX: 1080", ass_out)
        self.assertIn("PlayResY: 1920", ass_out)
        self.assertIn("{\\c&H004444EF}DUGARD{\\c&H00FFFFFF&}", ass_out)
        self.assertIn("{\\c&H004444EF}ZODIAC{\\c&H00FFFFFF&}", ass_out)
        self.assertIn("{\\c&H004444EF}WALLER{\\c&H00FFFFFF&}", ass_out)
        self.assertIn("{\\c&H004444EF}GARCIA{\\c&H00FFFFFF&}", ass_out)

    def test_ffmpeg_pipeline_rules_compliance(self):
        mod = _load_wave2_module()
        vf_norm = mod.build_normalize_vf(mod.VIDEOS[0]["segments"][0])
        self.assertIn("bwdif=mode=1:parity=-1:deint=0", vf_norm)
        self.assertIn("fps=60000/1001", vf_norm)

        vf_final, af_final = mod.build_final_short_filters(mod.VIDEOS[0], pathlib.Path("/tmp/test.ass"))
        self.assertIn("scale=270:480", vf_final)
        self.assertIn("boxblur=10:2", vf_final)
        self.assertIn("scale=1080:1920", vf_final)
        self.assertIn("amix=inputs=2:duration=first:dropout_transition=2:normalize=0", af_final)
        self.assertNotIn("apad", af_final)

    def test_thumbnail_compliance_and_rendering(self):
        mod = _load_wave2_module()
        src = SCRIPT_PATH.read_text(encoding="utf-8")
        self.assertNotIn("ImageEnhance.Contrast", src)
        self.assertNotIn("ImageEnhance.Sharpness", src)
        self.assertNotIn("ImageEnhance.Color", src)
        self.assertIsNone(re.search(r"draw\.ellipse\(|draw\.arc\(", src))

        dummy = Image.new("RGB", (1280, 720), (42, 48, 56))
        font = mod.get_font("impact", 118)
        measure_draw = ImageDraw.Draw(dummy)
        for vid in mod.VIDEOS:
            out = mod.apply_vcr_osd_and_corner_hook(
                dummy,
                vid["thumb_tc"],
                vid["thumb_hook"],
                hook_rgb=vid["thumb_hook_rgb"],
            )
            self.assertEqual(out.size, (1280, 720))
            self.assertEqual(out.mode, "RGB")
            bbox = measure_draw.textbbox((52, 558), vid["thumb_hook"], font=font, stroke_width=8)
            self.assertLess(
                bbox[2] + 9,
                1180,
                f"{vid['id']} hook '{vid['thumb_hook']}' overlaps YouTube duration badge",
            )

    def test_manifest_schema_titles_and_wave2_staging(self):
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(len(manifest), 4)
        self.assertEqual([item["id"] for item in manifest], ["UCF_06", "UCF_07", "UCF_08", "UCF_09"])

        for item in manifest:
            self.assertEqual(set(item.keys()), {"id", "title", "mp4", "yt_thumb", "vert_cover"})
            title = item["title"]
            self.assertLess(len(title), 52, f"{item['id']} title too long ({len(title)} chars): {title}")
            self.assertTrue(title.endswith("| Case Files"), f"{item['id']} title missing '| Case Files': {title}")
            self.assertIn("fox40_wave2_case_files_build", item["mp4"])
            self.assertNotIn("fox40_launch_wave1_build", item["mp4"])
            self.assertTrue(item["yt_thumb"].endswith("_YT_Thumb_1280x720.jpg"))
            self.assertTrue(item["vert_cover"].endswith("_Vertical_Cover_1080x1920.jpg"))

    def test_thumbs_only_single_video_preserves_manifest(self):
        mod = _load_wave2_module()
        with tempfile.TemporaryDirectory() as td:
            tmp_path = pathlib.Path(td)
            work_root = tmp_path / "wave2_work"
            out_root = work_root / "ready_to_post"
            dest_dir = out_root / mod.BRAND_FOLDER
            dest_dir.mkdir(parents=True, exist_ok=True)
            fake_thumb_dir = tmp_path / "repo_thumbs"
            fake_repo_root = tmp_path / "repo"
            (fake_repo_root / "catalog").mkdir(parents=True, exist_ok=True)
            (fake_repo_root / "catalog" / mod.MANIFEST_FILENAME).write_text(
                MANIFEST_PATH.read_text(encoding="utf-8"), encoding="utf-8"
            )
            ucf06_mp4 = dest_dir / mod.VIDEOS[0]["out_name"]
            ucf06_mp4.write_bytes(b"fake-mp4")

            def fake_extract_frame(mp4_path, ts_sec, focus_y=0.38):
                return Image.new("RGB", (1280, 720), (30, 35, 45))

            def fake_run_cmd(cmd, desc):
                out_path = pathlib.Path(cmd[-1])
                Image.new("RGB", (1080, 1920), (20, 20, 25)).save(out_path, quality=90)
                return ""

            with (
                mock.patch.object(mod, "WORK_ROOT", work_root),
                mock.patch.object(mod, "RAW_CACHE", work_root / "raw_cache"),
                mock.patch.object(mod, "INTER_DIR", work_root / "intermediate"),
                mock.patch.object(mod, "OUT_ROOT", out_root),
                mock.patch.object(mod, "DOCS_DIR", fake_repo_root / "docs"),
                mock.patch.object(mod, "THUMB_UCF_DIR", fake_thumb_dir),
                mock.patch.object(mod, "REPO_ROOT", fake_repo_root),
                mock.patch.object(mod, "extract_natural_full_frame_16x9", side_effect=fake_extract_frame),
                mock.patch.object(mod, "run_cmd", side_effect=fake_run_cmd),
            ):
                mod.main(["--thumbs-only", "--video", "UCF_06"])

            yt_thumb = fake_thumb_dir / "UCF_06_YT_Thumb_1280x720.jpg"
            vert_cover = fake_thumb_dir / "UCF_06_Vertical_Cover_1080x1920.jpg"
            self.assertTrue(yt_thumb.exists())
            self.assertTrue(vert_cover.exists())
            with Image.open(yt_thumb) as im:
                self.assertEqual(im.size, (1280, 720))
            with Image.open(vert_cover) as im:
                self.assertEqual(im.size, (1080, 1920))
            self.assertFalse((fake_thumb_dir / "UCF_07_YT_Thumb_1280x720.jpg").exists())

            updated_manifest = json.loads(
                (fake_repo_root / "catalog" / mod.MANIFEST_FILENAME).read_text(encoding="utf-8")
            )
            self.assertEqual([item["id"] for item in updated_manifest], ["UCF_06", "UCF_07", "UCF_08", "UCF_09"])


if __name__ == "__main__":
    unittest.main()
