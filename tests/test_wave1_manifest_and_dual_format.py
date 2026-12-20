import copy
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import build_distribution_pack as bdp
import build_launch_wave1_videos as blw


class TestWave1ManifestAndDualFormat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest_path = REPO_ROOT / "catalog" / "launch_wave1_manifest.json"
        cls.master_catalog_path = REPO_ROOT / "catalog" / "master_catalog.json"
        cls.derivatives_index_path = REPO_ROOT / "catalog" / "derivatives_index.json"
        cls.audit_doc_path = REPO_ROOT / "docs" / "00_archive_state_and_catalog_audit.md"

        cls.manifest = json.loads(cls.manifest_path.read_text(encoding="utf-8"))
        cls.master_catalog = json.loads(cls.master_catalog_path.read_text(encoding="utf-8"))
        cls.derivatives_index = json.loads(cls.derivatives_index_path.read_text(encoding="utf-8"))
        cls.master_by_id = {item["id"]: item for item in cls.master_catalog}
        cls.master_by_drive = {item["drive_id"]: item for item in cls.master_catalog}

    def test_manifest_schema_and_all_10_sources_resolve(self):
        self.assertEqual(len(self.manifest), 10)
        approved_franchises = {"B-Roll & Breds", "The Tunnel Tape", "The Raw Feed", "Case Files"}
        unique_sources = set()

        for entry in self.manifest:
            for key in (
                "id",
                "channel",
                "franchise",
                "title",
                "mp4",
                "yt_thumb",
                "vert_cover",
                "sources",
                "formats",
            ):
                self.assertIn(key, entry, f"{entry.get('id')} missing key {key}")

            self.assertIn(entry["franchise"], approved_franchises)
            self.assertTrue(entry["sources"], f"{entry['id']} has empty sources")

            for src in entry["sources"]:
                cid = src["catalog_id"]
                sdid = src["source_drive_id"]
                self.assertIn(cid, self.master_by_id, f"Unknown catalog_id {cid}")
                self.assertIn(sdid, self.master_by_drive, f"Unknown source_drive_id {sdid}")
                master_row = self.master_by_id[cid]
                self.assertEqual(master_row["drive_id"], sdid)
                self.assertEqual(src["tier"], master_row["tier"])
                self.assertEqual(src["curated_vault"], master_row["curated_vault"])
                self.assertEqual(src["franchise"], entry["franchise"])
                unique_sources.add((cid, sdid))

            formats = entry["formats"]
            self.assertIn("short_9x16", formats)
            self.assertIn("longform_16x9", formats)
            for fmt_key in ("short_9x16", "longform_16x9"):
                fmt_obj = formats[fmt_key]
                for field in ("relative_path", "drive_id", "resolution", "fps", "duration_sec"):
                    self.assertIn(field, fmt_obj, f"{entry['id']}.formats.{fmt_key} missing {field}")

            short_obj = formats["short_9x16"]
            self.assertEqual(short_obj["resolution"], "1080x1920")
            self.assertAlmostEqual(short_obj["fps"], 59.94, places=2)
            self.assertGreater(short_obj["duration_sec"], 0.0)
            self.assertLess(short_obj["duration_sec"], 60.0)
            self.assertTrue(short_obj["drive_id"])

        self.assertEqual(len(unique_sources), 14)

    def test_mtv01_derivative_lineage_resolves_to_fox40_0014(self):
        mtv01 = next(e for e in self.manifest if e["id"] == "MTV_01")
        self.assertEqual(len(mtv01["sources"]), 1)
        src = mtv01["sources"][0]
        self.assertEqual(src["catalog_id"], "FOX40-0014")
        self.assertEqual(src["source_drive_id"], "1bBHLUU0QnRcwxtIFvFLHEJr58zW-0HF4")
        self.assertEqual(src["derivative_drive_id"], "1r_CHsukl4CL50hEl19wlgOzMh31Ko6-_")
        self.assertEqual(src["tier"], "Tier 1: Crown Jewels")
        self.assertEqual(src["curated_vault"], "Vault_02_Sports_Legends_and_Nostalgia")

        # Also verify direct lookup via load_lineage_indexes + resolve_drive_id_lineage
        m_drive, m_cat, d_drive = blw.load_lineage_indexes()
        resolved = blw.resolve_drive_id_lineage(
            "1r_CHsukl4CL50hEl19wlgOzMh31Ko6-_", m_drive, m_cat, d_drive, franchise="B-Roll & Breds"
        )
        self.assertEqual(resolved["catalog_id"], "FOX40-0014")
        self.assertEqual(resolved["source_drive_id"], "1bBHLUU0QnRcwxtIFvFLHEJr58zW-0HF4")
        self.assertEqual(resolved["derivative_drive_id"], "1r_CHsukl4CL50hEl19wlgOzMh31Ko6-_")

    def test_manifest_has_zero_windows_temp_paths(self):
        raw_text = self.manifest_path.read_text(encoding="utf-8")
        self.assertNotIn("C:\\", raw_text)
        self.assertNotIn("C:\\\\", raw_text)
        self.assertNotIn("AppData", raw_text)
        self.assertNotIn("Local\\Temp", raw_text)

        for entry in self.manifest:
            self.assertTrue((REPO_ROOT / entry["yt_thumb"]).exists(), f"Missing {entry['yt_thumb']}")
            self.assertTrue((REPO_ROOT / entry["vert_cover"]).exists(), f"Missing {entry['vert_cover']}")
            self.assertFalse(pathlib.PureWindowsPath(entry["mp4"]).is_absolute())

    def test_manifest_titles_match_audit_doc_and_constraints(self):
        audit_text = self.audit_doc_path.read_text(encoding="utf-8")
        # Extract canonical titles from sections 5.2 and 5.3 table rows
        pattern = re.compile(r"\|\s*\*\*`((?:MTV|UCF)_\d+)`\*\*\s*\|\s*`([^`]+)`\s*\|")
        audit_titles = {
            vid_id: title.replace(r"\|", "|")
            for vid_id, title in pattern.findall(audit_text)
        }
        self.assertEqual(len(audit_titles), 10)

        approved_tags = ("| B-Roll & Breds", "| The Tunnel Tape", "| The Raw Feed", "| Case Files")
        for entry in self.manifest:
            vid_id = entry["id"]
            title = entry["title"]
            self.assertEqual(title, audit_titles[vid_id], f"Title mismatch for {vid_id}")
            self.assertLess(len(title), 52, f"{vid_id} title too long: {len(title)}")
            self.assertTrue(
                any(title.endswith(tag) for tag in approved_tags),
                f"{vid_id} title missing approved tag: {title}",
            )

    def test_unindexed_drive_id_fails_before_encoding(self):
        m_drive, m_cat, d_drive = blw.load_lineage_indexes()
        bad_video = copy.deepcopy(blw.VIDEOS[0])
        bad_video["segments"][0]["drive_id"] = "UNINDEXED_BOGUS_DRIVE_ID_12345"

        with self.assertRaises(ValueError) as ctx:
            blw.validate_videos_before_build([bad_video], "short", m_drive, m_cat, d_drive)
        self.assertIn("UNINDEXED_BOGUS_DRIVE_ID_12345", str(ctx.exception))

        # Invalid long title must also fail
        long_title_video = copy.deepcopy(blw.VIDEOS[0])
        long_title_video["title"] = "A" * 40 + " | B-Roll & Breds"
        with self.assertRaises(ValueError):
            blw.validate_video_title(long_title_video)

    def test_distribution_pack_resolves_titles_and_records_derivatives(self):
        jordan_title = bdp.resolve_compliant_title(
            "01_1989_Michael_Jordan_vs_Kings",
            "01B_1989_Michael_Jordan_Full_Reel_Motta_and_MJ_16x9_Master_60fps.mp4",
        )
        self.assertEqual(jordan_title, "Michael Jordan Uncut 1989 Practice | B-Roll & Breds")
        self.assertLess(len(jordan_title), 52)

        puente_title = bdp.resolve_compliant_title(
            "07_1988_Dorothea_Puente_Excavation_Reel1",
            "07A_1988_Dorothea_Puente_Excavation_Reel1_16x9_Master_60fps.mp4",
        )
        self.assertEqual(puente_title, "Dorothea Puente 1988 Crime Scene | Case Files")
        self.assertLess(len(puente_title), 52)

        parsed = bdp.parse_uploaded_drive_id("Uploaded file id: 1r_CHsukl4CL50hEl19wlgOzMh31Ko6-_")
        self.assertEqual(parsed, "1r_CHsukl4CL50hEl19wlgOzMh31Ko6-_")

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_idx = pathlib.Path(tmpdir) / "derivatives_index.json"
            rec = bdp.record_derivative(
                derivative_drive_id="1r_CHsukl4CL50hEl19wlgOzMh31Ko6-_",
                filename="01B_1989_Michael_Jordan_Full_Reel_Motta_and_MJ_16x9_Master_60fps.mp4",
                parent_drive_id="1bBHLUU0QnRcwxtIFvFLHEJr58zW-0HF4",
                parent_raw_name="FOR_AMY_2__Untitled_03_6039347.mov",
                job_slug="01_1989_Michael_Jordan_vs_Kings",
                mode="16x9_master",
                resolution="1920x1080",
                fps=59.94,
                duration_sec=89.1,
                index_path=tmp_idx,
            )
            self.assertEqual(rec["parent_catalog_id"], "FOX40-0014")
            saved = json.loads(tmp_idx.read_text(encoding="utf-8"))
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0]["parent_catalog_id"], "FOX40-0014")

    def test_pipeline_guardrails_preserved(self):
        src = (REPO_ROOT / "scripts" / "build_launch_wave1_videos.py").read_text(encoding="utf-8")
        self.assertIn("bwdif=mode=1:parity=-1:deint=0,fps=60000/1001", src)
        self.assertIn("scale=270:480:force_original_aspect_ratio=increase,crop=270:480", src)
        self.assertIn("boxblur=10:2", src)
        self.assertIn("amix=inputs=2:duration=first:dropout_transition=2:normalize=0", src)
        self.assertNotIn("apad", src)
        self.assertNotIn("ImageEnhance.Contrast", src)
        self.assertNotIn("ImageEnhance.Sharpness", src)
        self.assertNotIn("ImageEnhance.Color", src)
        self.assertIsNone(re.search(r"draw\.ellipse\(|draw\.arc\(", src))

    def test_longform_segment_durations_in_2m30_to_5m00_range(self):
        for vid in blw.VIDEOS:
            lf_segs = vid.get("longform_segments")
            self.assertTrue(lf_segs, f"{vid['id']} missing longform_segments")
            total_lf = sum(float(seg["t"]) for seg in lf_segs)
            self.assertGreaterEqual(total_lf, 150.0, f"{vid['id']} longform < 2:30 ({total_lf}s)")
            self.assertLessEqual(total_lf, 300.0, f"{vid['id']} longform > 5:00 ({total_lf}s)")
            total_short = sum(float(seg["t"]) for seg in vid["segments"])
            self.assertGreater(total_short, 0.0)
            self.assertLess(total_short, 60.0, f"{vid['id']} short >= 60s ({total_short}s)")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg/ffprobe required")
    def test_render_longform_16x9_pillarboxes_4x3_reel(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = pathlib.Path(tmpdir)
            src_4x3 = tmp_root / "src_4x3.mp4"
            out_16x9 = tmp_root / "out_16x9.mp4"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=navy:size=720x486:rate=30000/1001:duration=3",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=3",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-ar", "48000",
                    str(src_4x3),
                ],
                check=True,
            )
            with mock.patch.object(blw, "X264_PRESET", "ultrafast"):
                blw.render_longform_16x9(blw.VIDEOS[0], src_4x3, out_16x9, pre_framed=False)
            meta = blw.probe_mp4_metadata(out_16x9)
            self.assertEqual(meta["resolution"], "1920x1080")
            self.assertAlmostEqual(meta["fps"], 59.94, places=2)
            self.assertGreaterEqual(meta["duration_sec"], 2.5)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg/ffprobe required")
    def test_end_to_end_mtv01_format_both_with_ffmpeg_and_ffprobe(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = pathlib.Path(tmpdir)
            work_root = tmp_root / "work"
            raw_cache = work_root / "raw_cache"
            raw_cache.mkdir(parents=True, exist_ok=True)
            tmp_manifest = tmp_root / "launch_wave1_manifest.json"
            tmp_thumbs = tmp_root / "thumbs"
            tmp_thumbs.mkdir(parents=True, exist_ok=True)

            # Generate a fast synthetic 10s 1920x1080 @ 59.94fps source MP4 for 01B
            raw_01b = raw_cache / "01B_1989_Michael_Jordan_Full_Reel_Motta_and_MJ_16x9_Master_60fps.mp4"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=navy:size=1920x1080:rate=60000/1001:duration=10",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=10",
                    "-c:v", "libx264", "-preset", "ultrafast", "-tune", "stillimage", "-crf", "28", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-ar", "48000",
                    str(raw_01b),
                ],
                check=True,
            )

            # Use short test durations on a deep copy of MTV_01 so CI runs in seconds
            test_videos = copy.deepcopy(blw.VIDEOS)
            test_videos[0]["thumb_ts"] = 1.0
            test_videos[0]["segments"] = [
                {
                    "drive_id": "1r_CHsukl4CL50hEl19wlgOzMh31Ko6-_",
                    "raw_name": raw_01b.name,
                    "ss": 0.0,
                    "t": 3.0,
                    "pre_deinterlaced_crop": "crop=1440:1080:240:0",
                    "keep_raw": True,
                },
            ]
            test_videos[0]["longform_segments"] = [
                {
                    "drive_id": "1r_CHsukl4CL50hEl19wlgOzMh31Ko6-_",
                    "raw_name": raw_01b.name,
                    "ss": 0.0,
                    "t": 4.0,
                    "pre_deinterlaced_crop": "crop=1440:1080:240:0",
                    "keep_raw": True,
                },
            ]

            def fake_download_raw(drive_id, raw_name):
                return raw_cache / raw_name

            def fake_vo_and_ass(vid_spec, vo_mp3_path, srt_path, ass_path):
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-f", "lavfi", "-i", "sine=frequency=660:sample_rate=48000:duration=2",
                        "-c:a", "libmp3lame", "-b:a", "128k",
                        str(vo_mp3_path),
                    ],
                    check=True,
                )
                srt_path.write_text("1\n00:00:00,000 --> 00:00:02,000\nUNSEEN 1989 MASTER TAPE\n", encoding="utf-8")
                ass_path.write_text(
                    "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n"
                    "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
                    "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, "
                    "Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
                    "Style: Default,DejaVu Sans,54,&H00FFFFFF,&H0055B4E2,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,4.5,2.0,2,80,140,480,1\n\n"
                    "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                    "Dialogue: 0,0:00:00.60,0:00:02.60,Default,,0,0,0,,UNSEEN 1989 MASTER TAPE\n",
                    encoding="utf-8",
                )

            with mock.patch.object(blw, "VIDEOS", test_videos), \
                 mock.patch.object(blw, "download_raw", side_effect=fake_download_raw), \
                 mock.patch.object(blw, "generate_vo_and_ass", side_effect=fake_vo_and_ass), \
                 mock.patch.object(blw, "THUMB_DT_DIR", tmp_thumbs), \
                 mock.patch.object(blw, "X264_PRESET", "ultrafast"):
                blw.main([
                    "--video", "MTV_01",
                    "--format", "both",
                    "--work-root", str(work_root),
                    "--manifest-out", str(tmp_manifest),
                ])

            rendered_manifest = json.loads(tmp_manifest.read_text(encoding="utf-8"))
            mtv01 = next(e for e in rendered_manifest if e["id"] == "MTV_01")

            short_fmt = mtv01["formats"]["short_9x16"]
            long_fmt = mtv01["formats"]["longform_16x9"]

            self.assertEqual(short_fmt["resolution"], "1080x1920")
            self.assertAlmostEqual(short_fmt["fps"], 59.94, places=2)
            self.assertGreater(short_fmt["duration_sec"], 2.0)
            self.assertLess(short_fmt["duration_sec"], 60.0)

            self.assertEqual(long_fmt["resolution"], "1920x1080")
            self.assertAlmostEqual(long_fmt["fps"], 59.94, places=2)
            self.assertGreater(long_fmt["duration_sec"], 3.0)

            self.assertNotIn("C:\\", tmp_manifest.read_text(encoding="utf-8"))
            self.assertEqual(mtv01["sources"][0]["catalog_id"], "FOX40-0014")
            self.assertEqual(mtv01["sources"][0]["derivative_drive_id"], "1r_CHsukl4CL50hEl19wlgOzMh31Ko6-_")


if __name__ == "__main__":
    unittest.main()
