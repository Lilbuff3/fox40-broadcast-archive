"""
Unit and dry-run integration tests for the quota-driven Launch Wave 2
Deadstock Tapes planner, validator, FFmpeg command generator, and manifest emitter.
"""

from __future__ import annotations

import copy
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from build_launch_wave2_videos import generate_dry_run_plan  # noqa: E402
from deadstock_wave_pipeline import (  # noqa: E402
    BLOOPER_CATALOG_IDS,
    DEFAULT_CATALOG_PATH,
    DEFAULT_WAVE1_MANIFEST_PATH,
    DEFAULT_WAVE2_CONFIG_PATH,
    DEFAULT_WAVE2_MANIFEST_PATH,
    FRANCHISES,
    FRANCHISE_SUFFIXES,
    MAX_TITLE_LENGTH,
    emit_wave_manifest,
    load_master_catalog,
    load_prior_wave_coverage,
    plan_wave2_config,
    validate_wave_config,
)


class TestWave2DeadstockPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = load_master_catalog(DEFAULT_CATALOG_PATH)
        cls.wave1_coverage = load_prior_wave_coverage([DEFAULT_WAVE1_MANIFEST_PATH])
        cls.wave2_config = plan_wave2_config(DEFAULT_CATALOG_PATH, DEFAULT_WAVE1_MANIFEST_PATH)

    def test_planned_wave2_config_passes_validation_with_zero_violations(self) -> None:
        result = validate_wave_config(self.wave2_config, self.catalog, prior_coverage=self.wave1_coverage)
        self.assertTrue(result.valid, f"Expected valid Wave 2 config, got errors: {result.errors}")
        self.assertEqual(len(result.errors), 0)

        # Franchise quotas & cumulative Raw Feed target (>= 4 cumulative, >= 3 in Wave 2)
        for franchise in FRANCHISES:
            self.assertGreaterEqual(result.franchise_counts[franchise], 2)
        self.assertGreaterEqual(result.franchise_counts["The Raw Feed"], 3)
        self.assertGreaterEqual(result.cumulative_franchise_counts["The Raw Feed"], 4)

        # At least 5 of 8 unproduced Tier 1 Deadstock reels produced in Wave 2
        self.assertGreaterEqual(len(result.tier1_produced_in_wave), 5)
        for required_t1 in ("FOX40-0024", "FOX40-0025", "FOX40-0026", "FOX40-0027", "FOX40-0002", "FOX40-0028", "FOX40-0011"):
            self.assertIn(required_t1, result.tier1_produced_in_wave)

    def test_wave2_config_includes_all_required_masters_and_curated_segments(self) -> None:
        deliverables = self.wave2_config["deliverables"]

        # 02A, 03A, 04A pre-rendered 60fps masters mapped to required franchises
        masters_by_code = {
            d["prerendered_master_code"]: d
            for d in deliverables
            if d.get("is_prerendered_master")
        }
        self.assertEqual(set(masters_by_code.keys()), {"02A", "03A", "04A"})
        self.assertEqual(masters_by_code["02A"]["franchise"], "B-Roll & Breds")
        self.assertEqual(masters_by_code["03A"]["franchise"], "The Tunnel Tape")
        self.assertEqual(masters_by_code["04A"]["franchise"], "The Raw Feed")

        # Required catalog IDs
        all_cids = set()
        for d in deliverables:
            all_cids.add(d["catalog_id"])
            all_cids.update(d.get("catalog_ids", []))
            for seg in d.get("segments", []):
                if seg.get("catalog_id"):
                    all_cids.add(seg["catalog_id"])
        for req_cid in ("FOX40-0027", "FOX40-0002", "FOX40-0028", "FOX40-0042", "FOX40-0024", "FOX40-0025", "FOX40-0026"):
            self.assertIn(req_cid, all_cids)

        # Hidden 1990s Sprewell vs. Richmond NBA clip (18:28-21:06 = 1108s-1266s) in BLOOPER1.mov
        sprewell_entries = [
            d
            for d in deliverables
            if d.get("source_window") == "18:28-21:06" and d["catalog_id"] == "FOX40-0026"
        ]
        self.assertEqual(len(sprewell_entries), 1)
        for seg in sprewell_entries[0]["segments"]:
            self.assertGreaterEqual(seg["ss"], 1108.0)
            self.assertLessEqual(seg["ss"] + seg["t"], 1266.0)

        # At least two 15-45s outtake cuts from BLOOPER1-BLOOPER3
        blooper_outtake_deliverables = [
            d
            for d in deliverables
            if d.get("source_window") != "18:28-21:06"
            and any(seg.get("catalog_id") in BLOOPER_CATALOG_IDS for seg in d["segments"])
        ]
        self.assertGreaterEqual(len(blooper_outtake_deliverables), 2)
        for d in blooper_outtake_deliverables:
            total_sec = sum(seg["t"] for seg in d["segments"])
            self.assertGreaterEqual(total_sec, 15.0)
            self.assertLessEqual(total_sec, 45.0)

        # Every title is <52 chars and ends with its franchise suffix
        for d in deliverables:
            self.assertLessEqual(len(d["title"]), MAX_TITLE_LENGTH)
            self.assertTrue(d["title"].endswith(FRANCHISE_SUFFIXES[d["franchise"]]))

    def test_validation_rejects_tier3_reel_ahead_of_unproduced_tier1_reel(self) -> None:
        bad_cfg = copy.deepcopy(self.wave2_config)
        # Remove deferral for Tier 1 FOX40-0015 (The Tunnel Tape) and assign Tier 3 FOX40-0634 (DODGERS.mov)
        bad_cfg["deferred_tier1"] = {}
        bad_cfg["deliverables"][4]["catalog_id"] = "FOX40-0634"
        bad_cfg["deliverables"][4]["catalog_ids"] = ["FOX40-0634"]
        bad_cfg["deliverables"][4]["segments"][0]["catalog_id"] = "FOX40-0634"
        bad_cfg["deliverables"][4]["segments"][1]["catalog_id"] = "FOX40-0634"

        result = validate_wave_config(bad_cfg, self.catalog, prior_coverage=self.wave1_coverage)
        self.assertFalse(result.valid)
        error_codes = {e.code for e in result.errors}
        self.assertIn("TIER1_PRIORITY_GATE", error_codes)

    def test_validation_rejects_empty_tier1_deferral_reason(self) -> None:
        bad_cfg = copy.deepcopy(self.wave2_config)
        bad_cfg["deferred_tier1"] = {"FOX40-0015": "   "}
        result = validate_wave_config(bad_cfg, self.catalog, prior_coverage=self.wave1_coverage)
        self.assertFalse(result.valid)
        self.assertIn("TIER1_DEFERRAL_REASON_REQUIRED", {e.code for e in result.errors})

    def test_validation_rejects_missing_franchise_quota(self) -> None:
        bad_cfg = copy.deepcopy(self.wave2_config)
        # Drop one B-Roll & Breds deliverable (leaves only 1 < 2 minimum)
        bad_cfg["deliverables"] = [d for d in bad_cfg["deliverables"] if d["id"] != "MTV_07"]
        result = validate_wave_config(bad_cfg, self.catalog, prior_coverage=self.wave1_coverage)
        self.assertFalse(result.valid)
        self.assertIn("QUOTA_FRANCHISE_MINIMUM", {e.code for e in result.errors})

        # Drop two Raw Feed deliverables in Wave 2 (leaves 2 < 3 Wave 2 Raw Feed minimum)
        bad_cfg2 = copy.deepcopy(self.wave2_config)
        bad_cfg2["deliverables"] = [
            d for d in bad_cfg2["deliverables"] if d["id"] not in ("MTV_13", "MTV_14")
        ]
        result2 = validate_wave_config(bad_cfg2, self.catalog, prior_coverage=self.wave1_coverage)
        self.assertFalse(result2.valid)
        self.assertIn("QUOTA_WAVE2_RAW_FEED", {e.code for e in result2.errors})

    def test_validation_rejects_title_over_51_chars_or_wrong_suffix(self) -> None:
        bad_cfg = copy.deepcopy(self.wave2_config)
        bad_cfg["deliverables"][0]["title"] = "2004 Sacramento Kings Powder Blue vs Pistons | B-Roll & Breds"
        self.assertGreater(len(bad_cfg["deliverables"][0]["title"]), MAX_TITLE_LENGTH)
        result = validate_wave_config(bad_cfg, self.catalog, prior_coverage=self.wave1_coverage)
        self.assertFalse(result.valid)
        self.assertIn("TITLE_TOO_LONG", {e.code for e in result.errors})

        bad_cfg2 = copy.deepcopy(self.wave2_config)
        bad_cfg2["deliverables"][0]["title"] = "2004 Kings Powder Blue | The Raw Feed"
        result2 = validate_wave_config(bad_cfg2, self.catalog, prior_coverage=self.wave1_coverage)
        self.assertFalse(result2.valid)
        self.assertIn("TITLE_SUFFIX_MISMATCH", {e.code for e in result2.errors})

    def test_validation_blocks_zanardi_crash_range_0009_to_0032_and_allows_safe_0000_to_0008(self) -> None:
        bad_cfg = copy.deepcopy(self.wave2_config)
        bad_cfg["deliverables"][4]["catalog_id"] = "FOX40-0098"
        bad_cfg["deliverables"][4]["catalog_ids"] = ["FOX40-0098"]
        bad_cfg["deliverables"][4]["drive_source_id"] = "1UnzmfwKXHscDIRyM880bIfd4z4KnediJ"
        bad_cfg["deliverables"][4]["segments"] = [
            {
                "catalog_id": "FOX40-0098",
                "drive_id": "1UnzmfwKXHscDIRyM880bIfd4z4KnediJ",
                "raw_name": "FOR_KATIE__Zanardi_Crash_8092929.mov",
                "ss": 10.0,
                "t": 15.0,
                "is_prerendered_master": False,
            }
        ]
        result = validate_wave_config(bad_cfg, self.catalog, prior_coverage=self.wave1_coverage)
        self.assertFalse(result.valid)
        self.assertIn("SAFETY_ZANARDI_RANGE_BLOCKED", {e.code for e in result.errors})

        # Safe 00:00-00:08 49ers sideline segment passes safety check
        safe_cfg = copy.deepcopy(bad_cfg)
        safe_cfg["deliverables"][4]["segments"][0]["ss"] = 0.0
        safe_cfg["deliverables"][4]["segments"][0]["t"] = 8.0
        safe_result = validate_wave_config(safe_cfg, self.catalog, prior_coverage=self.wave1_coverage)
        self.assertTrue(safe_result.valid, f"Expected safe 00:00-00:08 segment to pass, got: {safe_result.errors}")

    def test_validation_blocks_raw_or_overlong_blooper_uploads(self) -> None:
        bad_cfg = copy.deepcopy(self.wave2_config)
        # Attempt a 180-second (3-minute) blooper upload on BLOOPER3
        blooper3 = next(d for d in bad_cfg["deliverables"] if d["id"] == "MTV_14")
        blooper3["segments"][0]["t"] = 180.0
        result = validate_wave_config(bad_cfg, self.catalog, prior_coverage=self.wave1_coverage)
        self.assertFalse(result.valid)
        self.assertIn("SAFETY_BLOOPER_DURATION_VIOLATION", {e.code for e in result.errors})

        # Attempt unbounded raw upload (t=None)
        bad_cfg2 = copy.deepcopy(self.wave2_config)
        blooper3_raw = next(d for d in bad_cfg2["deliverables"] if d["id"] == "MTV_14")
        blooper3_raw["segments"][0]["t"] = None
        result2 = validate_wave_config(bad_cfg2, self.catalog, prior_coverage=self.wave1_coverage)
        self.assertFalse(result2.valid)
        self.assertIn("SAFETY_RAW_BLOOPER_BLOCKED", {e.code for e in result2.errors})

    def test_dry_run_ffmpeg_commands_bypass_bwdif_for_masters_and_apply_bwdif_for_interlaced(self) -> None:
        plans = generate_dry_run_plan(self.wave2_config, pathlib.Path("/tmp/wave2_test"))
        plans_by_id = {p["id"]: p for p in plans}

        # Pre-rendered 60fps masters (02A=MTV_06, 03A=MTV_08, 04A=MTV_11) MUST bypass bwdif
        for vid_id in ("MTV_06", "MTV_08", "MTV_11"):
            plan = plans_by_id[vid_id]
            self.assertTrue(plan["is_prerendered_master"])
            for sc in plan["segment_commands"]:
                cmd = sc["command"]
                vf = cmd[cmd.index("-vf") + 1]
                self.assertNotIn("bwdif", vf, f"{vid_id} must bypass bwdif deinterlacing")
                self.assertIn("crop=1440:1080:240:0", vf)
                self.assertIn("fps=60000/1001", vf)
                self.assertIn("format=yuv420p", vf)

        # Interlaced sources (FOX40-0027=MTV_09 and BLOOPER1-3=MTV_12..14) MUST apply bwdif=mode=1
        for vid_id in ("MTV_07", "MTV_09", "MTV_10", "MTV_12", "MTV_13", "MTV_14"):
            plan = plans_by_id[vid_id]
            self.assertFalse(plan["is_prerendered_master"])
            for sc in plan["segment_commands"]:
                cmd = sc["command"]
                vf = cmd[cmd.index("-vf") + 1]
                self.assertIn("bwdif=mode=1:parity=-1:deint=0", vf)
                self.assertIn("fps=60000/1001", vf)
                self.assertIn("format=yuv420p", vf)

        # Final vertical Short commands use two-pass fast blur canvas + safe amix
        for plan in plans:
            cmd = plan["final_short_command"]
            fc = cmd[cmd.index("-filter_complex") + 1]
            self.assertIn("scale=270:480", fc)
            self.assertIn("boxblur=10:2,scale=1080:1920", fc)
            self.assertIn("amix=inputs=2:duration=first:dropout_transition=2:normalize=0", fc)
            self.assertNotIn("apad", fc)
            self.assertEqual(cmd[cmd.index("-r") + 1], "60000/1001")

    def test_wave2_manifest_tracks_catalog_ids_and_franchises_for_wave3_planning(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            manifest_path = pathlib.Path(tmpdir) / "launch_wave2_manifest.json"
            manifest = emit_wave_manifest(
                self.wave2_config,
                pathlib.Path(tmpdir) / "ready_to_post",
                prior_coverage=self.wave1_coverage,
                status="planned",
            )
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

            # Wave 3 planning reads Wave 1 + Wave 2 manifests together
            wave3_prior = load_prior_wave_coverage([DEFAULT_WAVE1_MANIFEST_PATH, manifest_path])
            self.assertEqual(wave3_prior["franchise_counts"]["B-Roll & Breds"], 4)
            self.assertEqual(wave3_prior["franchise_counts"]["The Tunnel Tape"], 5)
            self.assertEqual(wave3_prior["franchise_counts"]["The Raw Feed"], 5)

            for cid in (
                "FOX40-0014", "FOX40-0029", "FOX40-0030",  # Wave 1 Tier 1
                "FOX40-0002", "FOX40-0011", "FOX40-0024", "FOX40-0025", "FOX40-0026", "FOX40-0027", "FOX40-0028",  # Wave 2 Tier 1
                "FOX40-0042", "FOX40-0669", "FOX40-0701",  # Wave 2 Tier 2 / pre-rendered masters
            ):
                self.assertIn(cid, wave3_prior["produced_catalog_ids"])

    def test_checked_in_config_and_manifest_are_valid_and_cli_exits_zero(self) -> None:
        self.assertTrue(DEFAULT_WAVE2_CONFIG_PATH.exists())
        self.assertTrue(DEFAULT_WAVE2_MANIFEST_PATH.exists())

        res = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "build_launch_wave2_videos.py"),
                "--config",
                str(DEFAULT_WAVE2_CONFIG_PATH),
                "--validate",
                "--dry-run",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, f"CLI failed:\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}")
        self.assertIn("Wave 2 validation PASSED (0 violations)", res.stdout)


if __name__ == "__main__":
    unittest.main()
