"""
Mocked runtime unit tests for FOX40 Broadcast Archive pipeline scripts and shared helpers.
Requires only Python stdlib + Pillow (no Google Drive credentials or large media files).
"""

import contextlib
import io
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

from scripts import _pipeline_common as common
from scripts import audit_all_74_vault_reels as audit_mod
from scripts import build_distribution_pack as dist_mod
from scripts import build_launch_wave1_videos as wave1_mod
from scripts import inspect_bloopers_and_fire as inspect_mod
from tests import test_adversarial_empirical as empirical_mod


class TestImportSideEffects(unittest.TestCase):
    def test_importing_all_scripts_and_tests_creates_zero_directories(self):
        with tempfile.TemporaryDirectory() as tmp:
            nonexistent_work = pathlib.Path(tmp) / "should_not_be_created"
            env = os.environ.copy()
            env["FOX40_WORK_DIR"] = str(nonexistent_work)
            env["PYTHONPATH"] = str(REPO_ROOT)

            py_files = sorted((REPO_ROOT / "scripts").glob("*.py")) + sorted((REPO_ROOT / "tests").glob("*.py"))
            self.assertGreaterEqual(len(py_files), 8)

            code = (
                "import importlib.util, pathlib, sys\n"
                "for p in sys.argv[1:]:\n"
                "    path = pathlib.Path(p)\n"
                "    spec = importlib.util.spec_from_file_location(f'_chk_{path.stem}', path)\n"
                "    mod = importlib.util.module_from_spec(spec)\n"
                "    spec.loader.exec_module(mod)\n"
            )
            res = subprocess.run(
                [sys.executable, "-c", code, *[str(p) for p in py_files]],
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(res.returncode, 0, msg=f"Import failed:\nSTDOUT:{res.stdout}\nSTDERR:{res.stderr}")
            self.assertFalse(
                nonexistent_work.exists(),
                msg=f"Importing scripts/tests unexpectedly created {nonexistent_work}",
            )


class TestPipelineCommon(unittest.TestCase):
    def test_resolve_binary_env_override_and_which(self):
        with mock.patch.dict(os.environ, {"FOX40_FFMPEG_BIN": "/custom/ffmpeg"}, clear=False):
            self.assertEqual(common.get_ffmpeg_bin(), "/custom/ffmpeg")

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FOX40_FFMPEG_BIN", None)
            with mock.patch("shutil.which", return_value="/usr/bin/ffmpeg"):
                self.assertEqual(common.get_ffmpeg_bin(), "/usr/bin/ffmpeg")

    def test_resolve_work_dir_precedence(self):
        with mock.patch.dict(os.environ, {"FOX40_WORK_DIR": "/env/work"}, clear=False):
            self.assertEqual(common.resolve_work_dir("default_sub", cli_work_dir="/cli/work"), pathlib.Path("/cli/work"))
            self.assertEqual(common.resolve_work_dir("default_sub"), pathlib.Path("/env/work"))

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FOX40_WORK_DIR", None)
            resolved = common.resolve_work_dir("fox40_unit_test_sub")
            self.assertEqual(resolved, pathlib.Path(tempfile.gettempdir()) / "fox40_unit_test_sub")

    def test_font_resolution_precedence_and_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            cli_dir = pathlib.Path(tmp) / "cli_fonts"
            env_dir = pathlib.Path(tmp) / "env_fonts"
            cli_dir.mkdir()
            env_dir.mkdir()
            (cli_dir / "impact.ttf").write_bytes(b"fake")
            (env_dir / "impact.ttf").write_bytes(b"fake2")

            with mock.patch.dict(os.environ, {"FOX40_FONT_DIR": str(env_dir)}, clear=False):
                self.assertEqual(common.resolve_font_path("impact", font_dir=cli_dir), cli_dir / "impact.ttf")
                self.assertEqual(common.resolve_font_path("impact"), env_dir / "impact.ttf")

        self.assertEqual(
            common.escape_ffmpeg_filter_path(r"C:\Windows\Fonts\arialbd.ttf"),
            r"C\:/Windows/Fonts/arialbd.ttf",
        )
        self.assertEqual(
            common.escape_ffmpeg_filter_path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        )

    def test_atomic_write_json_success_and_failure_preserves_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = pathlib.Path(tmp) / "sub" / "state.json"
            common.atomic_write_json(target, {"a": 1})
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"a": 1})
            self.assertEqual(list(target.parent.glob("*.tmp")), [])

            with mock.patch("os.replace", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    common.atomic_write_json(target, {"a": 2})

            # Original file remains intact and temp file is cleaned up
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"a": 1})
            self.assertEqual(list(target.parent.glob("*.tmp")), [])

    def test_clamp_seek_timestamp_short_clips(self):
        self.assertEqual(common.clamp_seek_timestamp(5.0, 0.0), 0.0)
        ts_tiny = common.clamp_seek_timestamp(10.0, 0.4, margin=1.0)
        self.assertGreaterEqual(ts_tiny, 0.0)
        self.assertLess(ts_tiny, 0.4)
        self.assertAlmostEqual(common.clamp_seek_timestamp(15.0, 60.0, margin=0.5), 15.0)
        self.assertAlmostEqual(common.clamp_seek_timestamp(59.9, 60.0, margin=0.5), 59.5)

    def test_portable_relpath_and_manifest_has_no_workstation_paths(self):
        manifest = json.loads((REPO_ROOT / "catalog" / "launch_wave1_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(len(manifest), 10)
        for item in manifest:
            for key in ("mp4", "yt_thumb", "vert_cover"):
                val = item[key]
                self.assertNotIn("C:\\Users\\", val)
                self.assertNotIn("C:/Users/", val)
                self.assertFalse(pathlib.PureWindowsPath(val).is_absolute())
                self.assertFalse(pathlib.PurePosixPath(val).is_absolute())


class TestBuildLaunchWave1Videos(unittest.TestCase):
    def test_force_cleanup_removes_cached_segments_and_intermediates(self):
        with tempfile.TemporaryDirectory() as tmp:
            inter = pathlib.Path(tmp)
            to_delete = [
                inter / "MTV_01_vo.mp3",
                inter / "MTV_01_vo.srt",
                inter / "MTV_01_captions.ass",
                inter / "MTV_01_concat_raw.mp4",
                inter / "MTV_01_concat.txt",
                inter / "MTV_01_seg_00.mp4",
                inter / "MTV_01_seg_01.mp4",
                inter / "MTV_01_seg_05.mp4",
            ]
            other_vid = inter / "MTV_02_seg_00.mp4"
            for p in to_delete + [other_vid]:
                p.write_bytes(b"x" * 200_000)

            wave1_mod.cleanup_force_artifacts(inter, "MTV_01", num_segments=2)

            for p in to_delete:
                self.assertFalse(p.exists(), f"Expected {p.name} to be unlinked under --force")
            self.assertTrue(other_vid.exists(), "Other video's cached segment must not be deleted")

    def test_build_manifest_entry_emits_portable_relative_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_root = pathlib.Path(tmp) / "ready_to_post"
            sub = out_root / "01_Master_Tape_Vault_Launch"
            sub.mkdir(parents=True)
            entry = wave1_mod.build_manifest_entry(
                "MTV_01",
                "1989 Michael Jordan Uncut Practice | B-Roll & Breds",
                sub / "MTV_01.mp4",
                sub / "MTV_01_YT_Thumb_1280x720.jpg",
                sub / "MTV_01_Vertical_Cover_1080x1920.jpg",
                out_root,
            )
            self.assertEqual(entry["mp4"], "01_Master_Tape_Vault_Launch/MTV_01.mp4")
            self.assertEqual(entry["yt_thumb"], "01_Master_Tape_Vault_Launch/MTV_01_YT_Thumb_1280x720.jpg")
            self.assertEqual(entry["vert_cover"], "01_Master_Tape_Vault_Launch/MTV_01_Vertical_Cover_1080x1920.jpg")


class TestBuildDistributionPack(unittest.TestCase):
    def test_resolve_compliant_title_matches_job_slug(self):
        t_mj = dist_mod.resolve_compliant_title(
            "01_1989_Michael_Jordan_vs_Kings",
            "01A_1989_Michael_Jordan_Courtside_Only_16x9_Master_60fps.mp4",
        )
        self.assertEqual(t_mj, "1989 Michael Jordan Uncut Practice | B-Roll & Breds")
        self.assertLessEqual(len(t_mj), 52)

        t_puente = dist_mod.resolve_compliant_title(
            "07_1988_Dorothea_Puente_Excavation_Reel1",
            "07A_1988_Dorothea_Puente_Excavation_Reel1_16x9_Master_60fps.mp4",
        )
        self.assertEqual(t_puente, "Dorothea Puente 1426 F St Dig | Case Files")

    def test_convert_clip_uses_job_slug_for_metadata_title(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = pathlib.Path(tmp) / "ready_mp4"
            src = pathlib.Path(tmp) / "FOR_AMY_2__Untitled_03_6039347.mov"
            src.write_bytes(b"raw")
            out_spec = {
                "name": "01A_1989_Michael_Jordan_Courtside_Only_16x9_Master_60fps.mp4",
                "ss": "52.5",
                "t": "36.6",
                "mode": "16x9_master",
            }
            captured_cmds = []

            def fake_run_cmd(cmd, desc):
                captured_cmds.append(cmd)
                return True, ""

            with mock.patch.object(dist_mod, "OUT_DIR", out_dir), mock.patch.object(
                dist_mod, "run_cmd", side_effect=fake_run_cmd
            ):
                res = dist_mod.convert_clip(src, out_spec, job_slug="01_1989_Michael_Jordan_vs_Kings")

            self.assertEqual(res, out_dir / out_spec["name"])
            self.assertEqual(len(captured_cmds), 1)
            cmd = captured_cmds[0]
            meta_idx = cmd.index("-metadata")
            self.assertEqual(cmd[meta_idx + 1], "title=1989 Michael Jordan Uncut Practice | B-Roll & Breds")

    def test_main_fails_nonzero_when_gdrive_version_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch(
                "subprocess.run",
                side_effect=subprocess.CalledProcessError(1, ["gdrive", "--version"]),
            ):
                rc = dist_mod.main(["--work-dir", tmp])
            self.assertNotEqual(rc, 0)

    def test_main_fails_nonzero_when_upload_fails(self):
        fake_job = [
            {
                "slug": "01_1989_Michael_Jordan_vs_Kings",
                "drive_id": "abc123",
                "raw_name": "FOR_AMY_2__Untitled_03_6039347.mov",
                "outputs": [{"name": "01A_test.mp4", "ss": "0", "t": "5", "mode": "16x9_master"}],
            }
        ]
        with tempfile.TemporaryDirectory() as tmp:
            fake_out = pathlib.Path(tmp) / "ready_mp4" / "01A_test.mp4"
            with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess(["gdrive"], 0, "1.0", "")), \
                mock.patch.object(dist_mod, "WAVE1_JOBS", fake_job), \
                mock.patch.object(dist_mod, "download_from_drive", return_value=True), \
                mock.patch.object(dist_mod, "convert_clip", return_value=fake_out) as mock_conv, \
                mock.patch.object(dist_mod, "verify_mp4", return_value=True), \
                mock.patch.object(dist_mod, "upload_to_drive", return_value=False):
                rc = dist_mod.main(["--work-dir", tmp])

            self.assertNotEqual(rc, 0)
            self.assertEqual(mock_conv.call_args.kwargs.get("job_slug"), "01_1989_Michael_Jordan_vs_Kings")


class TestAuditAndInspectHardening(unittest.TestCase):
    def test_corrupt_cache_is_backed_up_with_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_p = pathlib.Path(tmp) / "vault_75_audit_results.json"
            cache_p.write_text("{corrupt json", encoding="utf-8")

            stderr_buf = io.StringIO()
            with contextlib.redirect_stderr(stderr_buf):
                loaded = audit_mod.load_results_cache(cache_p)

            self.assertEqual(loaded, {})
            self.assertIn("WARNING", stderr_buf.getvalue())
            backups = list(pathlib.Path(tmp).glob("vault_75_audit_results.corrupt.*.json"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_text(encoding="utf-8"), "{corrupt json")

    def test_audit_inspect_one_uses_timeouts_devnull_and_atomic_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_root = pathlib.Path(tmp)
            contacts_dir = out_root / "contacts_75"
            temp_dl = out_root / "temp_dl"
            results_json = out_root / "vault_75_audit_results.json"
            calls = []

            probe_payload = json.dumps({
                "format": {"duration": "2.5", "tags": {}},
                "streams": [
                    {"codec_type": "video", "codec_name": "prores", "width": 720, "height": 486, "r_frame_rate": "30000/1001"},
                    {"codec_type": "audio", "codec_name": "pcm_s16le", "channels": 2},
                ],
            })

            def fake_subproc(cmd, **kwargs):
                calls.append((cmd, kwargs))
                if "ffprobe" in str(cmd[0]):
                    return subprocess.CompletedProcess(cmd, 0, probe_payload, "")
                if "volumedetect" in cmd:
                    return subprocess.CompletedProcess(cmd, 0, "", "mean_volume: -20.0 dB\nmax_volume: -3.0 dB\n")
                return subprocess.CompletedProcess(cmd, 0, "", "")

            asset = {
                "drive_id": "id_1",
                "drive_name": "FOR_KATIE__clip.mov",
                "parent_folder": "06_Videos_Bloopers_and_Specials",
                "size_display": "10 MB",
                "size_bytes": 10_000_000,
            }

            with mock.patch.object(audit_mod, "OUT_ROOT", out_root), \
                mock.patch.object(audit_mod, "CONTACTS_DIR", contacts_dir), \
                mock.patch.object(audit_mod, "TEMP_DL_DIR", temp_dl), \
                mock.patch.object(audit_mod, "RESULTS_JSON", results_json), \
                mock.patch.object(audit_mod, "results", {}), \
                mock.patch("subprocess.run", side_effect=fake_subproc):
                rec = audit_mod.inspect_one(1, 1, asset)

            self.assertIsNotNone(rec)
            self.assertTrue(results_json.exists())
            saved = json.loads(results_json.read_text(encoding="utf-8"))
            self.assertIn("id_1", saved)

            for cmd, kwargs in calls:
                self.assertIn("timeout", kwargs)
                self.assertGreater(kwargs["timeout"], 0)
                self.assertTrue(kwargs.get("check"))
                self.assertNotIn("NUL", cmd)

            vol_calls = [c for c, _ in calls if "volumedetect" in c]
            self.assertEqual(len(vol_calls), 1)
            self.assertEqual(vol_calls[0][-1], os.devnull)

    def test_audit_main_exits_nonzero_when_worker_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_catalog = pathlib.Path(tmp) / "master_catalog.json"
            fake_catalog.write_text(
                json.dumps([
                    {
                        "drive_id": "fail_id",
                        "drive_name": "FOR_KATIE__broken.mov",
                        "parent_folder": "06_Videos_Bloopers_and_Specials",
                        "size_display": "1 MB",
                        "size_bytes": 1_000_000,
                    }
                ]),
                encoding="utf-8",
            )
            with mock.patch.object(audit_mod, "CATALOG_PATH", fake_catalog), \
                mock.patch.object(audit_mod, "inspect_one", return_value=None):
                rc = audit_mod.main(["--work-dir", tmp, "--workers", "1"])
            self.assertNotEqual(rc, 0)

    def test_inspect_bloopers_clamps_short_clip_and_uses_devnull_and_timeouts(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_root = pathlib.Path(tmp)
            calls = []
            probe_payload = json.dumps({
                "format": {"duration": "0.5", "size": "1048576", "tags": {}},
                "streams": [
                    {"codec_type": "video", "codec_name": "h264", "width": 640, "height": 480, "r_frame_rate": "30/1"},
                    {"codec_type": "audio", "codec_name": "aac", "channels": 2, "sample_rate": "48000"},
                ],
            })

            def fake_subproc(cmd, **kwargs):
                calls.append((cmd, kwargs))
                if "ffprobe" in str(cmd[0]):
                    return subprocess.CompletedProcess(cmd, 0, probe_payload, "")
                return subprocess.CompletedProcess(cmd, 0, "", "mean_volume: -18.0 dB\n")

            with mock.patch.object(inspect_mod, "OUT_ROOT", out_root), \
                mock.patch("subprocess.run", side_effect=fake_subproc):
                inspect_mod.inspect_target("short_clip", "fid_1", "short.mov")

            for cmd, kwargs in calls:
                self.assertIn("timeout", kwargs)
                self.assertTrue(kwargs.get("check"))
                self.assertNotIn("NUL", cmd)
                if "-ss" in cmd:
                    ss_val = float(cmd[cmd.index("-ss") + 1])
                    self.assertGreaterEqual(ss_val, 0.0)
                    self.assertLess(ss_val, 0.5)


class TestEmpiricalHarnessCLI(unittest.TestCase):
    def test_skip_media_does_not_overwrite_tracked_results(self):
        tracked = REPO_ROOT / "tests" / "test_results.json"
        before_mtime = tracked.stat().st_mtime_ns
        before_bytes = tracked.read_bytes()

        with tempfile.TemporaryDirectory() as tmp:
            report_out = pathlib.Path(tmp) / "ci_report.json"
            rc = empirical_mod.main(["--skip-media", "--report-out", str(report_out)])
            self.assertEqual(rc, 0)
            self.assertTrue(report_out.exists())
            data = json.loads(report_out.read_text(encoding="utf-8"))
            self.assertEqual(data["verdict"], "PASS")
            self.assertTrue(data["skip_media"])

        self.assertEqual(tracked.stat().st_mtime_ns, before_mtime)
        self.assertEqual(tracked.read_bytes(), before_bytes)


if __name__ == "__main__":
    unittest.main()
