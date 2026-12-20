import json
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_launch_wave1_videos as wave1  # noqa: E402


CATALOG_PATH = REPO_ROOT / "catalog" / "master_catalog.json"
AUDIT_PATH = REPO_ROOT / "catalog" / "vault_75_audit_results.json"
AUDIT_DOC_PATH = REPO_ROOT / "docs" / "00_archive_state_and_catalog_audit.md"


def _parse_db(val):
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    return float(str(val).replace("dB", "").strip())


class TestCatalogReconciliation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.master = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        cls.audit = json.loads(AUDIT_PATH.read_text(encoding="utf-8"))
        cls.by_id = {entry["id"]: entry for entry in cls.master}
        cls.by_drive_id = {entry["drive_id"]: entry for entry in cls.master}

    def test_zero_ffprobe_mismatches_across_all_audited_entries(self):
        self.assertEqual(len(self.audit), 75)
        for drive_id, a in self.audit.items():
            self.assertIn(drive_id, self.by_drive_id, f"Audited drive_id missing from master catalog: {drive_id}")
            m = self.by_drive_id[drive_id]
            fmt = m["format"]
            badge = m["quality_badge"]
            self.assertEqual(fmt, badge, f"{m['id']} format/quality_badge mismatch: {fmt!r} vs {badge!r}")

            vc = a.get("video_codec")
            w, h = a.get("width"), a.get("height")
            fo = a.get("field_order")
            ac = a.get("audio_channels")
            mv = _parse_db(a.get("mean_volume"))

            if fmt == "4K Drone":
                self.fail(f"Audited drone {m['id']} is still labeled 4K Drone despite ffprobe {w}x{h}")
            elif fmt == "2.7K Drone (Silent)":
                self.assertEqual(vc, "h264")
                self.assertEqual((w, h), (2720, 1530))
                self.assertEqual(fo, "progressive")
                self.assertEqual(ac, 0)
            elif fmt == "720p60 Broadcast (Silent)":
                self.assertEqual(vc, "mpeg2video")
                self.assertEqual(a.get("codec_tag"), "xdv9")
                self.assertEqual((w, h), (1280, 720))
                self.assertEqual(fo, "progressive")
                self.assertEqual(ac, 1)
                self.assertAlmostEqual(mv, -87.3, places=1)
            elif fmt == "Apple ProRes 422":
                self.assertEqual(vc, "prores", f"{m['id']} claims ProRes 422 but ffprobe shows {vc}")
            elif fmt == "1080i Broadcast":
                self.assertEqual((w, h), (1920, 1080), f"{m['id']} claims 1080i but ffprobe shows {w}x{h}")
                self.assertNotEqual(fo, "progressive", f"{m['id']} claims 1080i but ffprobe shows progressive")
            elif fmt == "Uncompressed 8-bit YUV":
                self.assertEqual(vc, "rawvideo")

    def test_audited_and_unaudited_camp_fire_drones(self):
        audited_ids = ["FOX40-0016", "FOX40-0017", "FOX40-0019", "FOX40-0020", "FOX40-0021"]
        for cid in audited_ids:
            entry = self.by_id[cid]
            self.assertEqual(entry["format"], "2.7K Drone (Silent)")
            self.assertEqual(entry["quality_badge"], "2.7K Drone (Silent)")
            self.assertEqual(entry["video_codec"], "h264")
            self.assertEqual(entry["codec_tag"], "avc1")
            self.assertEqual(entry["width"], 2720)
            self.assertEqual(entry["height"], 1530)
            self.assertEqual(entry["fps"], "30000/1001")
            self.assertEqual(entry["field_order"], "progressive")
            self.assertEqual(entry["audio_channels"], 0)
            self.assertIsNone(entry["audio_codec"])
            self.assertEqual(entry["audit_status"], "verified")

        for cid in ("FOX40-0018", "FOX40-0022"):
            entry = self.by_id[cid]
            self.assertNotIn(entry["drive_id"], self.audit)
            self.assertEqual(entry["audit_status"], "unaudited")

    def test_fox40_0033_reconciled_with_audio_source_id(self):
        entry = self.by_id["FOX40-0033"]
        self.assertEqual(entry["format"], "720p60 Broadcast (Silent)")
        self.assertEqual(entry["quality_badge"], "720p60 Broadcast (Silent)")
        self.assertNotIn("1080p", entry["description"].lower())
        self.assertEqual(entry["audio_source_id"], "FOX40-0034")
        self.assertEqual(entry["video_codec"], "mpeg2video")
        self.assertEqual(entry["codec_tag"], "xdv9")
        self.assertEqual((entry["width"], entry["height"]), (1280, 720))
        self.assertEqual(entry["field_order"], "progressive")
        self.assertEqual(entry["audio_channels"], 1)
        self.assertAlmostEqual(entry["mean_volume_db"], -87.3, places=1)
        self.assertEqual(entry["audit_status"], "verified")

    def test_fox40_1031_through_1045_quarantined_silent_720p60(self):
        for num in range(1031, 1046):
            cid = f"FOX40-{num}"
            entry = self.by_id[cid]
            self.assertEqual(entry["format"], "720p60 Broadcast (Silent)")
            self.assertEqual(entry["quality_badge"], "720p60 Broadcast (Silent)")
            self.assertEqual(entry["video_codec"], "mpeg2video")
            self.assertEqual(entry["codec_tag"], "xdv9")
            self.assertEqual((entry["width"], entry["height"]), (1280, 720))
            self.assertEqual(entry["field_order"], "progressive")
            self.assertEqual(entry["audio_channels"], 1)
            self.assertAlmostEqual(entry["mean_volume_db"], -87.3, places=1)
            self.assertTrue(entry.get("quarantine"), f"{cid} should be marked quarantine=True")
            self.assertTrue(entry.get("quarantine_reason"))

    def test_fox40_0035_trim_hazards_present(self):
        entry = self.by_id["FOX40-0035"]
        hazards = entry.get("trim_hazards")
        self.assertIsInstance(hazards, dict)
        self.assertEqual(hazards.get("safe_range"), "00:00-00:35")
        self.assertIn("01:40-03:55", hazards.get("exclude_ranges", []))

    def test_audit_doc_format_table_synced(self):
        doc_text = AUDIT_DOC_PATH.read_text(encoding="utf-8")
        table_match = re.search(
            r"### 3\.2 Technical Codec & Format Distribution\s+(.*?)\n---",
            doc_text,
            re.DOTALL,
        )
        self.assertIsNotNone(table_match)
        table_text = table_match.group(1)

        self.assertNotIn("3840x2160", table_text)
        self.assertIn("2720x1530", table_text)
        self.assertIn("720p60 Broadcast (Silent)", table_text)

        counts = Counter(m["format"] for m in self.master)
        expected_rows = {
            "1080i Broadcast Masters": counts["1080i Broadcast"],
            "Broadcast Graphics": counts["Broadcast Graphic"],
            "Project Files": counts["Project File"],
            "Apple ProRes 422 Masters": counts["Apple ProRes 422"],
            "High-Resolution Photography": counts["High-Res Photo"],
            "Audio Sonic Assets (48kHz)": counts["Audio 48kHz"],
            "720p60 Broadcast (Silent)": counts["720p60 Broadcast (Silent)"],
            "Uncompressed 8-Bit YUV SDI": counts["Uncompressed 8-bit YUV"],
            "2.7K Aerial Drone Flights (Silent)": counts["2.7K Drone (Silent)"],
            "4K Aerial Drone Flights (Unaudited)": counts["4K Drone"],
            "Documentation & Styleguides": counts["Document"],
        }
        self.assertEqual(sum(expected_rows.values()), len(self.master))

        for label, expected_count in expected_rows.items():
            pattern = rf"\|\s*\*\*{re.escape(label)}\*\*\s*\|\s*([\d,]+)\s*\|"
            m = re.search(pattern, table_text)
            self.assertIsNotNone(m, f"Missing row for {label!r} in audit doc table")
            actual_count = int(m.group(1).replace(",", ""))
            self.assertEqual(actual_count, expected_count, f"Row count mismatch for {label!r}")


class TestExtractNormalizedSegmentGuards(unittest.TestCase):
    def _make_probe_proc(self, streams, returncode=0):
        return subprocess.CompletedProcess(
            args=[wave1.FFPROBE_BIN],
            returncode=returncode,
            stdout=json.dumps({"streams": streams, "format": {}}),
            stderr="",
        )

    def _make_vol_proc(self, mean_db, returncode=0):
        stderr = f"[Parsed_volumedetect_0] mean_volume: {mean_db:.1f} dB\n" if mean_db is not None else ""
        return subprocess.CompletedProcess(
            args=[wave1.FFMPEG_BIN],
            returncode=returncode,
            stdout="",
            stderr=stderr,
        )

    def _get_flag_value(self, cmd, flag):
        idx = cmd.index(flag)
        return cmd[idx + 1]

    def test_silent_zero_channel_progressive_drone_skips_bwdif_and_uses_fallback_audio(self):
        probe_res = self._make_probe_proc([
            {"codec_type": "video", "codec_name": "h264", "width": 2720, "height": 1530, "field_order": "progressive"}
        ])
        captured = {}

        def fake_run_cmd(cmd, desc):
            captured["cmd"] = cmd

        seg_spec = {"ss": 10.0, "t": 12.0, "raw_name": "DJI_0009.MOV"}
        with mock.patch.object(wave1.subprocess, "run", return_value=probe_res), \
             mock.patch.object(wave1, "run_cmd", side_effect=fake_run_cmd):
            wave1.extract_normalized_segment(
                pathlib.Path("/tmp/DJI_0009.MOV"),
                seg_spec,
                pathlib.Path("/tmp/out_drone.mp4"),
            )

        cmd = captured["cmd"]
        vf = self._get_flag_value(cmd, "-vf")
        self.assertNotIn("bwdif", vf)
        self.assertIn("anoisesrc", " ".join(cmd))
        self.assertIn("1:a:0", cmd)
        self.assertNotIn("0:a:0", cmd)

    def test_silent_drone_uses_audio_bed_when_available(self):
        probe_res = self._make_probe_proc([
            {"codec_type": "video", "codec_name": "h264", "width": 2720, "height": 1530, "field_order": "progressive"}
        ])
        captured = {}

        def fake_run_cmd(cmd, desc):
            captured["cmd"] = cmd

        with tempfile.NamedTemporaryFile(suffix=".mp4") as bed_file:
            seg_spec = {"ss": 5.0, "t": 8.0, "raw_name": "DJI_0013.MOV"}
            with mock.patch.object(wave1.subprocess, "run", return_value=probe_res), \
                 mock.patch.object(wave1, "run_cmd", side_effect=fake_run_cmd):
                wave1.extract_normalized_segment(
                    pathlib.Path("/tmp/DJI_0013.MOV"),
                    seg_spec,
                    pathlib.Path("/tmp/out_drone_bed.mp4"),
                    audio_bed_path=bed_file.name,
                )

        cmd = captured["cmd"]
        self.assertNotIn("bwdif", self._get_flag_value(cmd, "-vf"))
        self.assertIn(bed_file.name, cmd)
        self.assertIn("1:a:0", cmd)
        self.assertNotIn("0:a:0", cmd)

    def test_silent_minus_87_db_progressive_clip_auto_enables_silent_fallback(self):
        probe_res = self._make_probe_proc([
            {"codec_type": "video", "codec_name": "mpeg2video", "width": 1280, "height": 720, "field_order": "progressive"},
            {"codec_type": "audio", "codec_name": "pcm_s16be", "channels": 1},
        ])
        vol_res = self._make_vol_proc(-87.3)
        captured = {}

        def fake_run_cmd(cmd, desc):
            captured["cmd"] = cmd

        seg_spec = {"ss": 0.0, "t": 7.0, "raw_name": "FOX40_LIBRARIES__748_9730_01_9345707.mov"}
        with mock.patch.object(wave1.subprocess, "run", side_effect=[probe_res, vol_res]), \
             mock.patch.object(wave1, "run_cmd", side_effect=fake_run_cmd):
            wave1.extract_normalized_segment(
                pathlib.Path("/tmp/748_9730_01.mov"),
                seg_spec,
                pathlib.Path("/tmp/out_silent_lib.mp4"),
            )

        cmd = captured["cmd"]
        self.assertNotIn("bwdif", self._get_flag_value(cmd, "-vf"))
        self.assertIn("anoisesrc", " ".join(cmd))
        self.assertIn("1:a:0", cmd)
        self.assertNotIn("0:a:0", cmd)

    def test_interlaced_wave1_prores_with_live_audio_preserves_bwdif_and_0a0(self):
        probe_res = self._make_probe_proc([
            {"codec_type": "video", "codec_name": "prores", "width": 720, "height": 486, "field_order": "bt"},
            {"codec_type": "audio", "codec_name": "pcm_s24le", "channels": 2},
        ])
        vol_res = self._make_vol_proc(-25.5)
        captured = {}

        def fake_run_cmd(cmd, desc):
            captured["cmd"] = cmd

        seg_spec = {"ss": 15.0, "t": 20.0, "raw_name": "FOR_KATIE__KINGS_2002_7400145.mov"}
        with mock.patch.object(wave1.subprocess, "run", side_effect=[probe_res, vol_res]), \
             mock.patch.object(wave1, "run_cmd", side_effect=fake_run_cmd):
            wave1.extract_normalized_segment(
                pathlib.Path("/tmp/KINGS_2002.mov"),
                seg_spec,
                pathlib.Path("/tmp/out_kings.mp4"),
            )

        cmd = captured["cmd"]
        vf = self._get_flag_value(cmd, "-vf")
        self.assertTrue(vf.startswith("bwdif=mode=1:parity=-1:deint=0,"))
        self.assertIn("0:a:0", cmd)
        self.assertNotIn("1:a:0", cmd)

    def test_missing_field_order_falls_back_to_bwdif(self):
        probe_res = self._make_probe_proc([
            {"codec_type": "video", "codec_name": "rawvideo", "width": 720, "height": 486},
            {"codec_type": "audio", "codec_name": "pcm_s24le", "channels": 2},
        ])
        vol_res = self._make_vol_proc(-27.2)
        captured = {}

        def fake_run_cmd(cmd, desc):
            captured["cmd"] = cmd

        seg_spec = {"ss": 2.0, "t": 10.0, "raw_name": "2vuy_master.mov"}
        with mock.patch.object(wave1.subprocess, "run", side_effect=[probe_res, vol_res]), \
             mock.patch.object(wave1, "run_cmd", side_effect=fake_run_cmd):
            wave1.extract_normalized_segment(
                pathlib.Path("/tmp/2vuy_master.mov"),
                seg_spec,
                pathlib.Path("/tmp/out_2vuy.mp4"),
            )

        self.assertIn("bwdif=mode=1:parity=-1:deint=0", self._get_flag_value(captured["cmd"], "-vf"))

    def test_ffprobe_failure_falls_back_to_bwdif(self):
        failed_probe = subprocess.CompletedProcess(
            args=[wave1.FFPROBE_BIN], returncode=1, stdout="", stderr="ffprobe error"
        )
        captured = {}

        def fake_run_cmd(cmd, desc):
            captured["cmd"] = cmd

        seg_spec = {"ss": 1.0, "t": 5.0, "raw_name": "unknown_reel.mov"}
        with mock.patch.object(wave1.subprocess, "run", return_value=failed_probe), \
             mock.patch.object(wave1, "run_cmd", side_effect=fake_run_cmd):
            wave1.extract_normalized_segment(
                pathlib.Path("/tmp/unknown_reel.mov"),
                seg_spec,
                pathlib.Path("/tmp/out_unknown.mp4"),
            )

        self.assertIn("bwdif=mode=1:parity=-1:deint=0", self._get_flag_value(captured["cmd"], "-vf"))
        self.assertIn("0:a:0", captured["cmd"])

    def test_missing_video_stream_raises_clear_error_without_running_ffmpeg(self):
        probe_res = self._make_probe_proc([
            {"codec_type": "audio", "codec_name": "pcm_s24le", "channels": 2}
        ])
        seg_spec = {"ss": 0.0, "t": 5.0, "raw_name": "audio_only.mov"}
        with mock.patch.object(wave1.subprocess, "run", return_value=probe_res), \
             mock.patch.object(wave1, "run_cmd") as mock_run_cmd:
            with self.assertRaisesRegex(RuntimeError, "Missing video stream"):
                wave1.extract_normalized_segment(
                    pathlib.Path("/tmp/audio_only.mov"),
                    seg_spec,
                    pathlib.Path("/tmp/out_fail.mp4"),
                )
            mock_run_cmd.assert_not_called()

    def test_trim_hazard_overlap_rejected_for_fox40_0035_via_catalog_lookup(self):
        # FOX40-0035 drive_id has exclude_ranges=["01:40-03:55"] (100s..235s)
        seg_spec = {
            "drive_id": "1EsERWN640LFV6XdFXoKbXKiNewbjx4qz",
            "raw_name": "FOR_KATIE__NORTHRIDGE_QUAKE_7383988.mov",
            "ss": 95.0,
            "t": 20.0,  # 95s..115s overlaps 100s..235s
        }
        with mock.patch.object(wave1.subprocess, "run") as mock_subproc, \
             mock.patch.object(wave1, "run_cmd") as mock_run_cmd:
            with self.assertRaisesRegex(ValueError, "01:40-03:55"):
                wave1.extract_normalized_segment(
                    pathlib.Path("/tmp/NORTHRIDGE_QUAKE.mov"),
                    seg_spec,
                    pathlib.Path("/tmp/out_hazard.mp4"),
                )
            mock_subproc.assert_not_called()
            mock_run_cmd.assert_not_called()

    def test_safe_trim_on_fox40_0035_succeeds(self):
        probe_res = self._make_probe_proc([
            {"codec_type": "video", "codec_name": "prores", "width": 720, "height": 486, "field_order": "bt"},
            {"codec_type": "audio", "codec_name": "pcm_s24le", "channels": 2},
        ])
        vol_res = self._make_vol_proc(-24.0)
        captured = {}

        def fake_run_cmd(cmd, desc):
            captured["cmd"] = cmd

        seg_spec = {
            "drive_id": "1EsERWN640LFV6XdFXoKbXKiNewbjx4qz",
            "raw_name": "FOR_KATIE__NORTHRIDGE_QUAKE_7383988.mov",
            "ss": 0.0,
            "t": 35.0,
        }
        with mock.patch.object(wave1.subprocess, "run", side_effect=[probe_res, vol_res]), \
             mock.patch.object(wave1, "run_cmd", side_effect=fake_run_cmd):
            wave1.extract_normalized_segment(
                pathlib.Path("/tmp/NORTHRIDGE_QUAKE.mov"),
                seg_spec,
                pathlib.Path("/tmp/out_safe_quake.mp4"),
            )

        self.assertIn("bwdif=mode=1:parity=-1:deint=0", self._get_flag_value(captured["cmd"], "-vf"))


if __name__ == "__main__":
    unittest.main()
