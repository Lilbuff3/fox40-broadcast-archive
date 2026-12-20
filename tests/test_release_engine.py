"""
Comprehensive test suite for the Deadstock Tapes Dual-Format Shorts & Long-Form
Catalog Release Engine.

Covers all 5 Acceptance Criteria:
1. Production-status ledger reconciles all 11 Tier 1 and 27 Tier 2 reels in Vault_02
   and Vault_05 against catalog/launch_wave1_manifest.json with zero unmatched IDs.
2. Scheduler generates a Wave 2 plan consuming 02A, 03A, 04A, FOX40-0027, BLOOPER1-3
   clips (including 18:28-21:06 Sprewell vs. Richmond), FOX40-0002, FOX40-0015,
   FOX40-0028, and ANNIVERSARY6, with balanced per-franchise quotas in both vertical
   (<60s) and horizontal (2:30-5:00) formats.
3. Policy checks reject 00:09-00:32 overlap on FOX40-0098, damaged KRISTINA/KRISTINA2
   segments, quarantined silent minors reels, blooper Shorts > 45s, raw multi-minute
   blooper uploads, and Tier 3 selections while qualifying Tier 1 or Tier 2 reels remain.
4. Dry-run validation confirms <52-character front-loaded titles, franchise suffixes,
   VCR OSD thumbnail rules, and valid FFmpeg filter graphs for both 1080x1920 vertical
   and 1920x1080 horizontal outputs (bwdif on interlaced, bypassed on pre-rendered 60fps).
5. Completing Wave 2 updates the ledger so Wave 3 (and Wave 4) automatically queue
   the next highest-ranked unproduced Tier 1 and Tier 2 reels across all three franchises.
"""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from release_engine.constants import (
    DEADSTOCK_FRANCHISES,
    DEADSTOCK_VAULTS,
    FORMAT_HORIZONTAL,
    FORMAT_SHORT,
    FRANCHISE_BROLL_BREDS,
    FRANCHISE_RAW_FEED,
    FRANCHISE_TUNNEL_TAPE,
    STATUS_PRODUCED,
    STATUS_QUEUED,
    STATUS_RESTRICTED,
    STATUS_UNPRODUCED,
)
from release_engine.ffmpeg_builder import validate_ffmpeg_job
from release_engine.ledger import complete_wave_in_ledger, reconcile_ledger
from release_engine.policy import (
    validate_reel_selection,
    validate_segment_policy,
)
from release_engine.scheduler import generate_wave_plan, queue_wave_in_ledger
from release_engine.segments import build_default_segment_index
from release_engine.validators import (
    validate_duration,
    validate_thumbnail_spec,
    validate_title,
    validate_wave_plan,
)


class TestReleaseEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base_ledger = reconcile_ledger()
        cls.segment_index = build_default_segment_index()

    # ==================== ACCEPTANCE CRITERION 1 ====================
    def test_ledger_reconciles_vault02_vault05_and_wave1_zero_unmatched(self) -> None:
        rec = self.base_ledger["reconciliation"]
        self.assertEqual(rec["wave1_manifest_count"], 10)
        self.assertEqual(rec["wave1_unmatched_ids"], [])

        # Exact counts from master_catalog.json: 11 Tier 1 + 27 Tier 2 in Vault_02 & Vault_05
        self.assertEqual(rec["vault_02_05_tier1_total"], 11)
        self.assertEqual(rec["vault_02_05_tier1_produced"], 3)
        self.assertEqual(rec["vault_02_05_tier1_unproduced"], 8)

        self.assertEqual(rec["vault_02_05_tier2_total"], 27)
        self.assertEqual(rec["vault_02_05_tier2_produced"], 2)  # FOX40-0095 (MTV_03) & FOX40-0058 (UCF_02)
        self.assertEqual(rec["vault_02_05_tier2_restricted"], 3)  # FOX40-0096, FOX40-0097, FOX40-0098
        self.assertEqual(rec["vault_02_05_tier2_unproduced"], 22)

        # Verify Wave 1 produced entries carry Drive IDs and deliverable IDs
        entries = self.base_ledger["entries"]
        self.assertEqual(entries["FOX40-0014"]["status"], STATUS_PRODUCED)
        self.assertIn("MTV_01", entries["FOX40-0014"]["deliverable_ids"])
        self.assertTrue(len(entries["FOX40-0014"]["produced_drive_ids"]) >= 1)

        # Verify all 3 pre-rendered 60fps masters are tracked
        for cid, code in [("FOX40-0701", "02A"), ("FOX40-0011", "03A"), ("FOX40-0669", "04A")]:
            self.assertIn(cid, entries)
            self.assertEqual(entries[cid]["pre_rendered_master"]["master_code"], code)

        # Verify all 15 quarantined silent minors reels (748_9725..748_9739) are RESTRICTED
        restricted_748 = [
            e for e in entries.values()
            if "748_97" in e["drive_name"] and e["status"] == STATUS_RESTRICTED
        ]
        self.assertEqual(len(restricted_748), 15)

    # ==================== ACCEPTANCE CRITERION 2 ====================
    def test_wave2_plan_consumes_required_assets_and_balances_franchises(self) -> None:
        plan = generate_wave_plan(2, self.base_ledger, self.segment_index)
        self.assertEqual(plan["wave"], 2)

        deliverables = plan["deliverables"]
        shorts = [d for d in deliverables if d["format"] == FORMAT_SHORT]
        horizontals = [d for d in deliverables if d["format"] == FORMAT_HORIZONTAL]

        # 3 Shorts + 1 Horizontal per franchise = 9 Shorts + 3 Horizontals
        self.assertEqual(len(shorts), 9)
        self.assertEqual(len(horizontals), 3)

        for franchise in DEADSTOCK_FRANCHISES:
            f_shorts = [d for d in shorts if d["franchise"] == franchise]
            f_horiz = [d for d in horizontals if d["franchise"] == franchise]
            self.assertEqual(len(f_shorts), 3, f"Expected 3 Shorts for {franchise}")
            self.assertEqual(len(f_horiz), 1, f"Expected 1 Horizontal compilation for {franchise}")

        # Verify all required Wave 2 assets are consumed
        consumed_cids = {
            seg["catalog_id"]
            for job in deliverables
            for seg in job["segments"]
        }
        consumed_masters = {
            seg.get("master_code")
            for job in deliverables
            for seg in job["segments"]
            if seg.get("master_code")
        }
        self.assertTrue({"02A", "03A", "04A"}.issubset(consumed_masters))
        required_cids = {
            "FOX40-0701",  # 02A
            "FOX40-0011",  # 03A
            "FOX40-0669",  # 04A
            "FOX40-0002",  # Kings vs Pistons Reel 2
            "FOX40-0015",  # Iverson Reel 2
            "FOX40-0028",  # Kings Warmups
            "FOX40-0027",  # Kings Coaching Legends 2vuy
            "FOX40-0024",  # BLOOPER2
            "FOX40-0025",  # BLOOPER3
            "FOX40-0026",  # BLOOPER1 (Sprewell vs Richmond + outtakes)
            "FOX40-0042",  # ANNIVERSARY6 (1980s 49ers & Montana)
        }
        self.assertTrue(required_cids.issubset(consumed_cids))

        # Verify Sprewell vs. Richmond 18:28-21:06 (1108s-1266s) is included in horizontal compilation
        sprewell_full = [
            seg
            for job in horizontals
            for seg in job["segments"]
            if seg["catalog_id"] == "FOX40-0026"
            and seg["start_sec"] == 1108.0
            and seg["end_sec"] == 1266.0
        ]
        self.assertEqual(len(sprewell_full), 1)

    # ==================== ACCEPTANCE CRITERION 3 ====================
    def test_policy_blocks_zanardi_damaged_kristina_bloopers_and_tier3(self) -> None:
        # 1. Zanardi Crash 00:09-00:32 blocked; 00:00-00:08 clean 49ers allowed
        v_blocked = validate_segment_policy("FOX40-0098", 8.0, 15.0, FORMAT_SHORT)
        self.assertTrue(any(v.code == "ZANARDI_CRASH_BLOCKED" for v in v_blocked))

        v_exact = validate_segment_policy("FOX40-0098", 9.0, 32.0, FORMAT_SHORT)
        self.assertTrue(any(v.code == "ZANARDI_CRASH_BLOCKED" for v in v_exact))

        v_clean = validate_segment_policy("FOX40-0098", 0.0, 8.0, FORMAT_SHORT)
        self.assertEqual(v_clean, [])

        # 2. KRISTINA (FOX40-0096) fully blocked; KRISTINA2 (FOX40-0097) only 00:50-01:05 clean
        v_k1 = validate_segment_policy("FOX40-0096", 10.0, 30.0, FORMAT_SHORT)
        self.assertTrue(any(v.code == "DAMAGED_TAPE_KRISTINA" for v in v_k1))

        v_k2_bad = validate_segment_policy("FOX40-0097", 10.0, 40.0, FORMAT_SHORT)
        self.assertTrue(any(v.code == "DAMAGED_TAPE_KRISTINA2" for v in v_k2_bad))

        v_k2_ok = validate_segment_policy("FOX40-0097", 50.0, 65.0, FORMAT_SHORT)
        self.assertEqual(v_k2_ok, [])

        # 3. Quarantined silent minors reel (748_9725..748_9739) blocked
        v_minors = validate_segment_policy(
            "FOX40-1037", 0.0, 20.0, FORMAT_SHORT,
            drive_name="FOX40_LIBRARIES__748_9725_01_9345668.mov",
        )
        self.assertTrue(any(v.code == "QUARANTINED_SILENT_MINORS" for v in v_minors))

        # 4. Blooper Short > 45s rejected; raw 22-minute blooper upload rejected
        v_blp_long = validate_segment_policy("FOX40-0024", 100.0, 150.0, FORMAT_SHORT)
        self.assertTrue(any(v.code == "BLOOPER_SHORT_TOO_LONG" for v in v_blp_long))

        v_blp_raw = validate_segment_policy("FOX40-0025", 0.0, 1300.0, FORMAT_HORIZONTAL)
        self.assertTrue(any(v.code == "RAW_MULTI_MINUTE_BLOOPER_BLOCKED" for v in v_blp_raw))

        # Clean 35s blooper Short allowed
        v_blp_ok = validate_segment_policy("FOX40-0024", 110.0, 145.0, FORMAT_SHORT)
        self.assertEqual(v_blp_ok, [])

        # 5. Tier 3 reel selection blocked while qualifying Tier 1/2 reels remain
        v_tier3 = validate_reel_selection("FOX40-0634", self.base_ledger)
        self.assertTrue(any(v.code == "TIER3_BLOCKED_WHILE_HIGHER_TIERS_REMAIN" for v in v_tier3))

        # Pre-rendered 60fps masters 02A (FOX40-0701) and 04A (FOX40-0669) are allowed
        self.assertEqual(validate_reel_selection("FOX40-0701", self.base_ledger), [])
        self.assertEqual(validate_reel_selection("FOX40-0669", self.base_ledger), [])

    # ==================== ACCEPTANCE CRITERION 4 ====================
    def test_dry_run_validation_titles_thumbnails_and_ffmpeg_graphs(self) -> None:
        plan = generate_wave_plan(2, self.base_ledger, self.segment_index)
        report = validate_wave_plan(plan, ledger=self.base_ledger)
        self.assertTrue(report["valid"], f"Wave 2 validation failed: {report['errors']}")
        self.assertEqual(report["error_count"], 0)

        # Verify bwdif is used for interlaced sources and bypassed for pre-rendered 60fps masters
        saw_bwdif = False
        saw_bypass = False
        for job in plan["deliverables"]:
            self.assertEqual(validate_ffmpeg_job(job), [])
            for sp in job["ffmpeg"]["segment_prep"]:
                if sp["pre_deinterlaced"]:
                    saw_bypass = True
                    self.assertNotIn("bwdif", sp["vf"])
                    self.assertIn("fps=60000/1001", sp["vf"])
                else:
                    saw_bwdif = True
                    self.assertIn("bwdif=mode=1", sp["vf"])
                    self.assertIn("fps=60000/1001", sp["vf"])

        self.assertTrue(saw_bwdif, "Expected interlaced segments using bwdif=mode=1")
        self.assertTrue(saw_bypass, "Expected pre-rendered 60fps masters bypassing bwdif")

        # Negative title & thumbnail validator checks
        self.assertTrue(len(validate_title("A" * 40 + " | B-Roll & Breds", FRANCHISE_BROLL_BREDS)) > 0)
        self.assertTrue(len(validate_title("Missing Suffix Title", FRANCHISE_RAW_FEED)) > 0)
        self.assertTrue(len(validate_duration(65.0, FORMAT_SHORT)) > 0)
        self.assertTrue(len(validate_duration(120.0, FORMAT_HORIZONTAL)) > 0)
        self.assertTrue(len(validate_thumbnail_spec({"width": 1280, "height": 720, "contrast": 1.3})) > 0)

    # ==================== ACCEPTANCE CRITERION 5 ====================
    def test_completing_wave2_auto_queues_wave3_and_wave4(self) -> None:
        ledger = copy.deepcopy(self.base_ledger)
        wave2 = generate_wave_plan(2, ledger, self.segment_index)
        complete_wave_in_ledger(ledger, wave2)

        # All 11 Tier 1 reels in Vault_02 & Vault_05 are now PRODUCED!
        self.assertEqual(ledger["reconciliation"]["vault_02_05_tier1_produced"], 11)
        self.assertEqual(ledger["reconciliation"]["vault_02_05_tier1_unproduced"], 0)

        # Generate and validate Wave 3
        wave3 = generate_wave_plan(3, ledger, self.segment_index, shorts_per_franchise=2)
        report3 = validate_wave_plan(wave3, ledger=ledger)
        self.assertTrue(report3["valid"], f"Wave 3 validation failed: {report3['errors']}")

        # Wave 3 must cover all 3 franchises in both formats and consume top remaining Tier 2 reels
        w3_cids = {seg["catalog_id"] for d in wave3["deliverables"] for seg in d["segments"]}
        # Top remaining Tier 2 reels include ANNIVERSARY2-5, ANNIVERSARY7, FOX KIDS CLUB, OLD PROMOS, Kings Fan Fest
        self.assertTrue(
            len(w3_cids & {"FOX40-0039", "FOX40-0040", "FOX40-0041", "FOX40-0043", "FOX40-0044", "FOX40-0046", "FOX40-0048", "FOX40-0091", "FOX40-0092"}) >= 4,
            f"Wave 3 should prioritize highest-ranked unproduced Tier 2 reels, got {w3_cids}",
        )
        # Ensure zero overlap with already-produced Wave 2 reels
        w2_cids = {seg["catalog_id"] for d in wave2["deliverables"] for seg in d["segments"]}
        self.assertEqual(w3_cids & w2_cids, set())

        # Queue Wave 3 and complete it -> Wave 4 automatically queues the next unproduced Tier 2 reels
        queue_wave_in_ledger(ledger, wave3)
        for cid in w3_cids:
            self.assertEqual(ledger["entries"][cid]["status"], STATUS_QUEUED)

        complete_wave_in_ledger(ledger, wave3)
        wave4 = generate_wave_plan(4, ledger, self.segment_index, shorts_per_franchise=2)
        report4 = validate_wave_plan(wave4, ledger=ledger)
        self.assertTrue(report4["valid"], f"Wave 4 validation failed: {report4['errors']}")
        w4_cids = {seg["catalog_id"] for d in wave4["deliverables"] for seg in d["segments"]}
        self.assertEqual(w4_cids & w3_cids, set())
        self.assertTrue(len(w4_cids) >= 6)


if __name__ == "__main__":
    unittest.main()
