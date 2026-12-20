"""Unit and integration tests for the drive_id-keyed catalog build pipeline."""

from __future__ import annotations

import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import build_catalog  # noqa: E402


class TestCatalogBuildPipeline(unittest.TestCase):
    def test_committed_repo_passes_check_mode(self) -> None:
        res = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "build_catalog.py"), "--check"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, msg=f"stdout={res.stdout}\nstderr={res.stderr}")
        self.assertIn("26 Tier 1", res.stdout)
        self.assertIn("64 Tier 2", res.stdout)
        self.assertIn("1,891 Tier 3", res.stdout)

    def test_catalog_counts_and_collision_remediation(self) -> None:
        catalog = json.loads((REPO_ROOT / "catalog" / "master_catalog.json").read_text(encoding="utf-8"))
        curated = json.loads((REPO_ROOT / "catalog" / "curated_rankings.json").read_text(encoding="utf-8"))
        base = json.loads((REPO_ROOT / "catalog" / "base_inventory.json").read_text(encoding="utf-8"))

        self.assertEqual(len(catalog), 1981)
        self.assertEqual([r["id"] for r in catalog], [r["id"] for r in base])
        self.assertEqual([r["drive_id"] for r in catalog], [r["drive_id"] for r in base])

        t1 = [r for r in catalog if r["tier"] == build_catalog.TIER_1]
        t2 = [r for r in catalog if r["tier"] == build_catalog.TIER_2]
        t3 = [r for r in catalog if r["tier"] == build_catalog.TIER_3]
        self.assertEqual(len(t1), 26)
        self.assertEqual(len(t2), 64)
        self.assertEqual(len(t3), 1891)

        # Every Tier 1 and Tier 2 row must resolve exclusively from curated_rankings.json by drive_id
        for row in t1 + t2:
            self.assertIn(row["drive_id"], curated)
            self.assertEqual(row["tier"], curated[row["drive_id"]]["tier"])
            self.assertGreaterEqual(row["size_bytes"], 1024)
            self.assertNotIn("FINAL CUT BACKUP GRAVEYARD", row["orig_path"].upper())

        by_id = {r["id"]: r for r in catalog}

        # 4 FOR KATIE collisions excluded from Tier 1
        for cid in ("FOX40-0002", "FOX40-0011", "FOX40-0015", "FOX40-0028"):
            self.assertEqual(by_id[cid]["tier"], build_catalog.TIER_3)
            self.assertIsNone(by_id[cid]["rank"])
            self.assertIsNone(by_id[cid]["composite_score"])
            self.assertNotIn(by_id[cid]["drive_id"], curated)

        # 4 DENNIS collisions + KristinaWerner collision excluded from Tier 2
        for cid in ("FOX40-0056", "FOX40-0057", "FOX40-0062", "FOX40-0066", "FOX40-0094"):
            self.assertEqual(by_id[cid]["tier"], build_catalog.TIER_3)
            self.assertIsNone(by_id[cid]["rank"])
            self.assertIsNone(by_id[cid]["composite_score"])
            self.assertEqual(by_id[cid]["curated_vault"], "Vault_07_Daily_Broadcast_News_Archive")
            self.assertNotIn(by_id[cid]["drive_id"], curated)

        # Genuine Dennis Shanahan retrospective master stays Tier 2
        self.assertEqual(by_id["FOX40-0059"]["drive_id"], "1t0N5EF3KaEDlccXdRIngO7-dmq6Zd6Xz")
        self.assertEqual(by_id["FOX40-0059"]["tier"], build_catalog.TIER_2)

    def test_html_portal_is_self_contained_and_consistent(self) -> None:
        html = (REPO_ROOT / "catalog" / "MASTER_CATALOG.html").read_text(encoding="utf-8")
        self.assertIn('id="stat-crown-jewels">26<', html)
        self.assertIn('id="stat-total-assets">1,981<', html)
        self.assertNotIn("cdn.jsdelivr.net", html)
        self.assertNotIn("unpkg.com", html)
        self.assertNotIn("fetch(", html)

        match = re.search(r"^  const ARCHIVE_DATA = (\[.*\]);$", html, re.MULTILINE)
        self.assertIsNotNone(match, "Embedded ARCHIVE_DATA array not found in MASTER_CATALOG.html")
        embedded = json.loads(match.group(1))
        self.assertEqual(len(embedded), 1981)
        self.assertEqual(sum(1 for x in embedded if x["tier"] == build_catalog.TIER_1), 26)

    def test_docs_section_4_2_and_structure_tables_remediated(self) -> None:
        audit_doc = (REPO_ROOT / "docs" / "00_archive_state_and_catalog_audit.md").read_text(encoding="utf-8")
        m_vuy = re.search(
            r"<!-- BEGIN GENERATED: UNCOMPRESSED_2VUY_MASTERS -->(.*?)<!-- END GENERATED: UNCOMPRESSED_2VUY_MASTERS -->",
            audit_doc,
            re.DOTALL,
        )
        self.assertIsNotNone(m_vuy)
        vuy_block = m_vuy.group(1)
        for expected_id in ("FOX40-0001", "FOX40-0014", "FOX40-0027"):
            self.assertIn(expected_id, vuy_block)
        for excluded_id in ("FOX40-0002", "FOX40-0015", "FOX40-0028"):
            self.assertNotIn(excluded_id, vuy_block)

        structure_doc = (REPO_ROOT / "docs" / "01_archive_structure_and_drive_ids.md").read_text(encoding="utf-8")
        m_ranked = re.search(
            r"<!-- BEGIN GENERATED: RANKED_ASSETS_TABLE -->(.*?)<!-- END GENERATED: RANKED_ASSETS_TABLE -->",
            structure_doc,
            re.DOTALL,
        )
        self.assertIsNotNone(m_ranked)
        ranked_block = m_ranked.group(1)
        for excluded_id in ("FOX40-0002", "FOX40-0011", "FOX40-0015", "FOX40-0028"):
            self.assertNotIn(excluded_id, ranked_block)

        m_v5 = re.search(
            r"<!-- BEGIN GENERATED: VAULT_SUMMARY_Vault_05_Station_History_Bloopers_and_Retro_TV -->(.*?)<!-- END GENERATED: VAULT_SUMMARY_Vault_05_Station_History_Bloopers_and_Retro_TV -->",
            structure_doc,
            re.DOTALL,
        )
        self.assertIsNotNone(m_v5)
        v5_block = m_v5.group(1)
        for excluded_id in ("FOX40-0056", "FOX40-0057", "FOX40-0062", "FOX40-0066", "FOX40-0094"):
            self.assertNotIn(excluded_id, v5_block)

    def _copy_minimal_workspace(self, tmpdir: pathlib.Path) -> pathlib.Path:
        (tmpdir / "catalog" / "templates").mkdir(parents=True)
        (tmpdir / "docs").mkdir(parents=True)
        for rel in (
            "catalog/base_inventory.json",
            "catalog/curated_rankings.json",
            "catalog/templates/master_catalog.html.tmpl",
            "catalog/master_catalog.json",
            "catalog/MASTER_CATALOG.html",
            "docs/00_archive_state_and_catalog_audit.md",
            "docs/01_archive_structure_and_drive_ids.md",
        ):
            shutil.copy2(REPO_ROOT / rel, tmpdir / rel)
        return tmpdir

    def test_deterministic_repeated_runs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._copy_minimal_workspace(pathlib.Path(tmp))
            self.assertEqual(build_catalog.build_all(root, check=False), 0)
            snap1 = {
                rel: (root / rel).read_bytes()
                for rel in (
                    "catalog/master_catalog.json",
                    "catalog/MASTER_CATALOG.html",
                    "docs/00_archive_state_and_catalog_audit.md",
                    "docs/01_archive_structure_and_drive_ids.md",
                )
            }
            self.assertEqual(build_catalog.build_all(root, check=False), 0)
            snap2 = {rel: (root / rel).read_bytes() for rel in snap1}
            self.assertEqual(snap1, snap2)

    def test_check_fails_when_generated_file_altered(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._copy_minimal_workspace(pathlib.Path(tmp))
            html_path = root / "catalog" / "MASTER_CATALOG.html"
            html_path.write_text(html_path.read_text(encoding="utf-8") + "\n<!-- drift -->\n", encoding="utf-8")
            self.assertEqual(build_catalog.build_all(root, check=True), 1)

    def test_rejects_unknown_drive_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._copy_minimal_workspace(pathlib.Path(tmp))
            curated_path = root / "catalog" / "curated_rankings.json"
            curated = json.loads(curated_path.read_text(encoding="utf-8"))
            curated["NONEXISTENT_DRIVE_ID_12345"] = {
                "tier": build_catalog.TIER_2,
                "rank": None,
                "composite_score": 6.5,
                "title": "Unknown Asset",
                "date": "2020-01-01",
                "pillar": "Sports",
                "curated_vault": "Vault_02_Sports_Legends_and_Nostalgia",
                "description": "Should fail.",
            }
            curated_path.write_text(json.dumps(curated, indent=2), encoding="utf-8")
            with self.assertRaises(build_catalog.CatalogBuildError) as ctx:
                build_catalog.build_all(root, check=True)
            self.assertIn("Unknown drive_id", str(ctx.exception))

    def test_rejects_duplicate_drive_id_key_in_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._copy_minimal_workspace(pathlib.Path(tmp))
            curated_path = root / "catalog" / "curated_rankings.json"
            duplicate_json = (
                '{\n'
                '  "1cP1pOqrVx2fpuBKWd0y1hfJtR8tgvPR-": {"tier": "Tier 1: Crown Jewels", "rank": 1, "composite_score": 9.8, "title": "A", "date": "2009-08-27", "pillar": "True Crime", "curated_vault": "Vault_01_True_Crime_Investigative", "description": "A"},\n'
                '  "1cP1pOqrVx2fpuBKWd0y1hfJtR8tgvPR-": {"tier": "Tier 1: Crown Jewels", "rank": 1, "composite_score": 9.8, "title": "B", "date": "2009-08-27", "pillar": "True Crime", "curated_vault": "Vault_01_True_Crime_Investigative", "description": "B"}\n'
                '}\n'
            )
            curated_path.write_text(duplicate_json, encoding="utf-8")
            with self.assertRaises(build_catalog.CatalogBuildError) as ctx:
                build_catalog.build_all(root, check=True)
            self.assertIn("Duplicate JSON key", str(ctx.exception))

    def test_blocks_sub_kb_backup_stub_from_tier_1_or_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._copy_minimal_workspace(pathlib.Path(tmp))
            curated_path = root / "catalog" / "curated_rankings.json"
            curated = json.loads(curated_path.read_text(encoding="utf-8"))
            # FOX40-0066: 111-byte FINAL CUT BACKUP GRAVEYARD stub
            curated["1sJczGr6Y3uoMXduxj4Id9ck6Iy1mJqWq"] = {
                "tier": build_catalog.TIER_2,
                "rank": None,
                "composite_score": 6.6,
                "title": "Backup Stub",
                "date": "2018-07-26",
                "pillar": "Bloopers & Retro",
                "curated_vault": "Vault_05_Station_History_Bloopers_and_Retro_TV",
                "description": "Must be blocked.",
            }
            curated_path.write_text(json.dumps(curated, indent=2), encoding="utf-8")
            with self.assertRaises(build_catalog.CatalogBuildError) as ctx:
                build_catalog.build_all(root, check=True)
            self.assertIn("Guardrail violation", str(ctx.exception))

    def test_blocks_graveyard_path_even_if_over_1kb(self) -> None:
        base = [
            {
                "id": "FOX40-9999",
                "filename": "clip.mov",
                "orig_path": "FINAL CUT BACKUP GRAVEYARD/clip.mov",
                "drive_name": "clip.mov",
                "drive_id": "DRIVE_GRAVEYARD_LARGE",
                "drive_url": "https://drive.google.com/file/d/DRIVE_GRAVEYARD_LARGE/view",
                "parent_folder": "07_Videos_News_and_Stories",
                "size_bytes": 5_000_000,
                "size_display": "4.77 MB",
                "format": "1080i Broadcast",
                "quality_badge": "1080i Broadcast",
                "title": "Clip",
                "date": "2020-01-01",
                "pillar": "Daily News",
                "curated_vault": "Vault_07_Daily_Broadcast_News_Archive",
                "description": "Desc",
            }
        ]
        curated = {
            "DRIVE_GRAVEYARD_LARGE": {
                "tier": build_catalog.TIER_1,
                "rank": 1,
                "composite_score": 9.0,
                "title": "Clip",
                "date": "2020-01-01",
                "pillar": "Daily News",
                "curated_vault": "Vault_07_Daily_Broadcast_News_Archive",
                "description": "Desc",
            }
        }
        with self.assertRaises(build_catalog.CatalogBuildError) as ctx:
            build_catalog.build_catalog_records(base, curated)
        self.assertIn("FINAL CUT BACKUP GRAVEYARD", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
