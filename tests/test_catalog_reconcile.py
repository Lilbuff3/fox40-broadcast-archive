"""Offline unit tests for scripts/catalog_reconcile.py and scripts/audit_all_74_vault_reels.py."""

from __future__ import annotations

import json
import pathlib
import shutil
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import audit_all_74_vault_reels as audit_mod  # noqa: E402
import catalog_reconcile as reconcile  # noqa: E402


class TestCatalogReconcileAgainstRepo(unittest.TestCase):
    """Verify offline gate behavior against the actual repository baseline."""

    def test_gate_reports_exact_baseline_failures(self) -> None:
        report = reconcile.run_reconciliation(
            catalog_path=REPO_ROOT / "catalog" / "master_catalog.json",
            audit_path=REPO_ROOT / "catalog" / "vault_75_audit_results.json",
            docs_dir=REPO_ROOT / "docs",
            quarantine_path=REPO_ROOT / "catalog" / "quarantined_assets.json",
            agents_path=REPO_ROOT / "AGENTS.md",
        )
        self.assertFalse(report["passed"])
        s = report["summary"]
        self.assertEqual(s["total_catalog_entries"], 1981)
        self.assertEqual(s["total_video_entries"], 1498)
        self.assertEqual(s["tier1_total"], 30)
        self.assertEqual(s["tier1_missing_count"], 17)
        self.assertEqual(s["tier2_total"], 69)
        self.assertEqual(s["tier2_missing_count"], 35)
        self.assertEqual(s["ffprobe_schema_error_count"], 75)
        self.assertEqual(s["format_mismatch_count"], 22)
        self.assertEqual(s["video_stub_count"], 41)
        self.assertEqual(s["unquarantined_stub_count"], 41)

        # Verify specific known mismatches
        mismatch_ids = {m["id"] for m in report["format_mismatches"]}
        expected_dji = {"FOX40-0016", "FOX40-0017", "FOX40-0019", "FOX40-0020", "FOX40-0021"}
        expected_xdv9 = {f"FOX40-{n}" for n in range(1031, 1046)}
        self.assertEqual(mismatch_ids, expected_dji | expected_xdv9 | {"FOX40-0033", "FOX40-0034"})

        # Verify Tier 2 stub FOX40-0066 (111 bytes) is detected
        stub_by_id = {st["id"]: st for st in report["video_stubs"]}
        self.assertIn("FOX40-0066", stub_by_id)
        self.assertEqual(stub_by_id["FOX40-0066"]["size_bytes"], 111)
        self.assertIn("HIGH_PRIORITY_TIER_STUB", stub_by_id["FOX40-0066"]["reason_codes"])

        # Verify doc drift findings
        doc_drift = report["doc_drift"]
        bad_ids = [item["drive_id"] for item in doc_drift["invalid_drive_ids"]]
        self.assertIn("1D13W3aRGLab57dB_SS2u3nV3cN-t7G9t", bad_ids)
        self.assertEqual(len(doc_drift["two_vuy_contradictions"]), 1)
        doc_counts = doc_drift["two_vuy_contradictions"][0]["doc_counts"]
        self.assertEqual(doc_counts.get("00_archive_state_and_catalog_audit.md"), 6)
        self.assertEqual(doc_counts.get("02_complete_103_vault_visual_audit.md"), 8)
        self.assertGreaterEqual(len(doc_drift["dji_resolution_drift"]), 1)
        self.assertGreaterEqual(len(doc_drift["audio_only_drift"]), 1)

    def test_cli_gate_exits_nonzero_and_is_read_only(self) -> None:
        catalog_path = REPO_ROOT / "catalog" / "master_catalog.json"
        before_bytes = catalog_path.read_bytes()
        exit_code = reconcile.main(["--gate"])
        self.assertEqual(exit_code, 1)
        self.assertEqual(catalog_path.read_bytes(), before_bytes)


class TestApplyAndReportModes(unittest.TestCase):
    """Verify --apply and --report in an isolated temporary workspace."""

    def test_apply_updates_22_formats_and_writes_41_stubs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = pathlib.Path(tmp)
            cat_copy = tmp_dir / "master_catalog.json"
            shutil.copy2(REPO_ROOT / "catalog" / "master_catalog.json", cat_copy)
            quarantine_out = tmp_dir / "quarantined_assets.json"

            exit_code = reconcile.main([
                "--apply",
                "--catalog", str(cat_copy),
                "--audit", str(REPO_ROOT / "catalog" / "vault_75_audit_results.json"),
                "--docs-dir", str(REPO_ROOT / "docs"),
                "--agents-md", str(REPO_ROOT / "AGENTS.md"),
                "--quarantine-out", str(quarantine_out),
            ])
            self.assertEqual(exit_code, 0)

            updated = json.loads(cat_copy.read_text(encoding="utf-8"))
            self.assertEqual(len(updated), 1981)
            by_id = {a["id"]: a for a in updated}

            # All 5 DJI audited reels updated to 2.7K Drone
            for aid in ("FOX40-0016", "FOX40-0017", "FOX40-0019", "FOX40-0020", "FOX40-0021"):
                self.assertEqual(by_id[aid]["format"], "2.7K Drone")
                self.assertEqual(by_id[aid]["quality_badge"], "2.7K Drone")

            # FOX40-0033, FOX40-0034, and 15 xdv9 reels updated to 720p60 Broadcast
            for aid in ["FOX40-0033", "FOX40-0034"] + [f"FOX40-{n}" for n in range(1031, 1046)]:
                self.assertEqual(by_id[aid]["format"], "720p60 Broadcast")
                self.assertEqual(by_id[aid]["quality_badge"], "720p60 Broadcast")

            # Quarantine manifest contains all 41 stubs including FOX40-0066
            q_data = json.loads(quarantine_out.read_text(encoding="utf-8"))
            self.assertEqual(q_data["total_quarantined"], 41)
            q_ids = {a["id"] for a in q_data["assets"]}
            self.assertIn("FOX40-0066", q_ids)
            self.assertTrue(by_id["FOX40-0066"]["quarantined"])
            self.assertIn("STUB_UNDER_10KB", by_id["FOX40-0066"]["quarantine_reason"])

            # Re-running reconciliation against updated catalog shows 0 format mismatches and 0 unquarantined stubs
            post = reconcile.run_reconciliation(
                catalog_path=cat_copy,
                audit_path=REPO_ROOT / "catalog" / "vault_75_audit_results.json",
                docs_dir=REPO_ROOT / "docs",
                quarantine_path=quarantine_out,
                agents_path=REPO_ROOT / "AGENTS.md",
            )
            self.assertEqual(post["summary"]["format_mismatch_count"], 0)
            self.assertEqual(post["summary"]["unquarantined_stub_count"], 0)

    def test_report_writes_json_and_md_without_modifying_catalog(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = pathlib.Path(tmp)
            cat_copy = tmp_dir / "master_catalog.json"
            shutil.copy2(REPO_ROOT / "catalog" / "master_catalog.json", cat_copy)
            before_bytes = cat_copy.read_bytes()
            report_dir = tmp_dir / "reports"
            quarantine_out = tmp_dir / "quarantined_assets.json"

            exit_code = reconcile.main([
                "--report",
                "--catalog", str(cat_copy),
                "--audit", str(REPO_ROOT / "catalog" / "vault_75_audit_results.json"),
                "--docs-dir", str(REPO_ROOT / "docs"),
                "--agents-md", str(REPO_ROOT / "AGENTS.md"),
                "--report-dir", str(report_dir),
                "--quarantine-out", str(quarantine_out),
            ])
            self.assertEqual(exit_code, 0)
            self.assertEqual(cat_copy.read_bytes(), before_bytes)
            self.assertTrue((report_dir / "catalog_reconcile_report.json").exists())
            self.assertTrue((report_dir / "catalog_reconcile_report.md").exists())
            self.assertTrue(quarantine_out.exists())

            md_text = (report_dir / "catalog_reconcile_report.md").read_text(encoding="utf-8")
            self.assertIn("FOX40-0034", md_text)
            self.assertIn("FOX40-0066", md_text)
            self.assertIn("1D13W3aRGLab57dB_SS2u3nV3cN-t7G9t", md_text)


class TestAuditScriptAndPassingGate(unittest.TestCase):
    """Verify updated audit_all_74_vault_reels.py helpers and a clean passing --gate."""

    def test_select_target_reels_covers_all_non_stub_tier1_and_tier2(self) -> None:
        catalog = json.loads((REPO_ROOT / "catalog" / "master_catalog.json").read_text(encoding="utf-8"))
        selected = audit_mod.select_target_reels(catalog)
        selected_ids = {a["id"] for a in selected}

        # Every Tier 1 reel (including Untitled_ and formerly ALREADY_DONE reels) must be selected.
        tier1_ids = {a["id"] for a in catalog if a.get("tier") == reconcile.TIER_1}
        self.assertTrue(tier1_ids.issubset(selected_ids))

        # Every non-stub Tier 2 reel must be selected; 111-byte stub FOX40-0066 is skipped.
        tier2_non_stub_ids = {
            a["id"]
            for a in catalog
            if a.get("tier") == reconcile.TIER_2 and a.get("size_bytes", 0) >= 10_240
        }
        self.assertTrue(tier2_non_stub_ids.issubset(selected_ids))
        self.assertNotIn("FOX40-0066", selected_ids)

    def test_build_audit_record_includes_all_required_ffprobe_fields_and_gate_passes(self) -> None:
        asset_2vuy = {
            "id": "FOX40-0001",
            "drive_id": "1cP1pOqrVx2fpuBKWd0y1hfJtR8tgvPR-",
            "drive_name": "FOR_AMY_2__Untitled_06_6328893.mov",
            "filename": "Untitled 06.mov",
            "parent_folder": "07_Videos_News_and_Stories",
            "size_bytes": 2843518032,
            "size_display": "2.65 GB",
            "tier": reconcile.TIER_1,
            "format": "Uncompressed 8-bit YUV",
            "quality_badge": "Uncompressed 8-bit YUV",
        }
        asset_stub = {
            "id": "FOX40-0066",
            "drive_id": "1StubDriveIdExample000000000000001",
            "drive_name": "FINAL_CUT_BACKUP_GRAVEYARD__10PM_DENNIS_PKG_10258079.mov",
            "filename": "10PM DENNIS PKG.mov",
            "parent_folder": "07_Videos_News_and_Stories",
            "size_bytes": 111,
            "size_display": "111 B",
            "tier": reconcile.TIER_2,
            "format": "Apple ProRes 422",
            "quality_badge": "Apple ProRes 422",
            "quarantined": True,
            "quarantine_reason": "STUB_UNDER_10KB,QT_REFERENCE_STUB,HIGH_PRIORITY_TIER_STUB",
        }
        fake_ffprobe = {
            "format": {"duration": "133.7", "bit_rate": "170100000", "tags": {"creation_time": "2009-08-27T12:00:00Z"}},
            "streams": [
                {
                    "codec_type": "video",
                    "codec_name": "rawvideo",
                    "codec_tag_string": "2vuy",
                    "width": 720,
                    "height": 486,
                    "r_frame_rate": "30000/1001",
                    "avg_frame_rate": "30000/1001",
                    "field_order": "bt",
                    "pix_fmt": "uyvy422",
                    "color_space": "smpte170m",
                    "color_primaries": "smpte170m",
                    "color_transfer": "bt709",
                    "sample_aspect_ratio": "10:11",
                    "display_aspect_ratio": "4:3",
                    "bit_rate": "167790000",
                    "nb_frames": "4007",
                },
                {
                    "codec_type": "audio",
                    "codec_name": "pcm_s24le",
                    "channels": 2,
                    "sample_rate": "48000",
                },
            ],
        }
        rec = audit_mod.build_audit_record(
            idx=1,
            asset=asset_2vuy,
            meta=fake_ffprobe,
            mean_db="-22.0 dB",
            max_db="-3.0 dB",
            contact_path="/tmp/contact_01.jpg",
            elapsed_sec=1.2,
        )
        self.assertTrue(audit_mod.has_complete_ffprobe_schema(rec))
        self.assertEqual(rec["pix_fmt"], "uyvy422")
        self.assertEqual(rec["audio_sample_rate"], 48000)
        self.assertEqual(rec["audio_stream_count"], 1)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = pathlib.Path(tmp)
            cat_path = tmp_dir / "master_catalog.json"
            audit_path = tmp_dir / "vault_75_audit_results.json"
            quarantine_path = tmp_dir / "quarantined_assets.json"
            docs_dir = tmp_dir / "docs"
            docs_dir.mkdir()

            cat_path.write_text(json.dumps([asset_2vuy, asset_stub]), encoding="utf-8")
            audit_path.write_text(json.dumps({asset_2vuy["drive_id"]: rec}), encoding="utf-8")
            reconcile.write_quarantine_manifest(
                reconcile.detect_video_stubs([asset_2vuy, asset_stub]),
                quarantine_path,
            )
            (docs_dir / "00_archive_state_and_catalog_audit.md").write_text(
                "| **Uncompressed 8-Bit YUV SDI** | 1 | Raw YUV 4:2:2 (`2vuy`) |\n"
                "| `FOX40-0001` | `1cP1pOqrVx2fpuBKWd0y1hfJtR8tgvPR-` |\n",
                encoding="utf-8",
            )
            (docs_dir / "02_complete_103_vault_visual_audit.md").write_text(
                "Verified 1 uncompressed `2vuy` masters: `1cP1pOqrVx2fpuBKWd0y1hfJtR8tgvPR-`\n",
                encoding="utf-8",
            )

            exit_code = reconcile.main([
                "--gate",
                "--catalog", str(cat_path),
                "--audit", str(audit_path),
                "--docs-dir", str(docs_dir),
                "--quarantine-out", str(quarantine_path),
            ])
            self.assertEqual(exit_code, 0)


if __name__ == "__main__":
    unittest.main()
