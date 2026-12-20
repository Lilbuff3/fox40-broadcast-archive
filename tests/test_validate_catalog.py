"""Unit tests for scripts/validate_catalog.py and remediated catalog state."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import validate_catalog as vc  # noqa: E402


class TestValidateCatalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog_path = REPO_ROOT / "catalog" / "master_catalog.json"
        cls.html_path = REPO_ROOT / "catalog" / "MASTER_CATALOG.html"
        cls.catalog = json.loads(cls.catalog_path.read_text(encoding="utf-8"))
        cls.html_text = cls.html_path.read_text(encoding="utf-8")

    def _run_cli(self, catalog_path: Path, html_path: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "validate_catalog.py"),
                "--catalog",
                str(catalog_path),
                "--html",
                str(html_path),
            ],
            capture_output=True,
            text=True,
        )

    def _write_temp_pair(
        self, tmpdir: str, catalog_data: list[dict], html_text: str | None = None
    ) -> tuple[Path, Path]:
        cat_file = Path(tmpdir) / "master_catalog.json"
        html_file = Path(tmpdir) / "MASTER_CATALOG.html"
        cat_file.write_text(json.dumps(catalog_data, indent=2), encoding="utf-8")
        if html_text is None:
            tier1_count = sum(1 for r in catalog_data if r.get("tier") == vc.TIER_1)
            html_text = (
                f'<span class="stat-value" id="stat-crown-jewels">{tier1_count}</span>\n'
                f"<script>const ARCHIVE_DATA = {json.dumps(catalog_data)};</script>"
            )
        html_file.write_text(html_text, encoding="utf-8")
        return cat_file, html_file

    def test_remediated_repository_passes_cli(self) -> None:
        res = self._run_cli(self.catalog_path, self.html_path)
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertIn("CATALOG VALIDATION PASSED", res.stdout)

    def test_acceptance_criteria_catalog_and_docs(self) -> None:
        by_id = {row["id"]: row for row in self.catalog}
        tier1_rows = [row for row in self.catalog if row["tier"] == vc.TIER_1]
        self.assertEqual(len(tier1_rows), 26)

        for rid in ("FOX40-0002", "FOX40-0011", "FOX40-0015", "FOX40-0028"):
            self.assertNotEqual(by_id[rid]["tier"], vc.TIER_1)
            self.assertIsNone(by_id[rid]["rank"])

        for rid in ("FOX40-0056", "FOX40-0057", "FOX40-0062", "FOX40-0066"):
            self.assertEqual(by_id[rid]["tier"], "Tier 3: Daily / Stock")
            self.assertNotIn("2.27 GB", by_id[rid]["description"])
            self.assertNotIn("2018-07-26", by_id[rid]["date"])

        # Sole Dennis Shanahan retrospective master retained
        self.assertEqual(by_id["FOX40-0059"]["drive_id"], "1t0N5EF3KaEDlccXdRIngO7-dmq6Zd6Xz")
        self.assertEqual(by_id["FOX40-0059"]["tier"], vc.TIER_2)

        # Audit doc Section 4.2 pairings cleaned
        audit_doc = (REPO_ROOT / "docs" / "00_archive_state_and_catalog_audit.md").read_text(
            encoding="utf-8"
        )
        for bad_pair in ("FOX40-0014` / `FOX40-0015", "FOX40-0001` / `FOX40-0002", "FOX40-0027` / `FOX40-0028"):
            self.assertNotIn(bad_pair, audit_doc)

        # Structure doc omits collided rows from top tables and Dennis entries
        struct_doc = (REPO_ROOT / "docs" / "01_archive_structure_and_drive_ids.md").read_text(
            encoding="utf-8"
        )
        for rid in ("FOX40-0002", "FOX40-0011", "FOX40-0015", "FOX40-0028", "FOX40-0056", "FOX40-0057"):
            self.assertNotIn(f"`{rid}`", struct_doc)

    def test_fails_on_injected_tier1_filename_collision(self) -> None:
        mutated = copy.deepcopy(self.catalog)
        for row in mutated:
            if row["id"] == "FOX40-0002":
                row["tier"] = vc.TIER_1
                row["rank"] = 1
                row["composite_score"] = 9.8
                break
        with tempfile.TemporaryDirectory() as tmpdir:
            cat_file, html_file = self._write_temp_pair(tmpdir, mutated)
            res = self._run_cli(cat_file, html_file)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("[Check 1]", res.stderr)
            self.assertIn("[Check 2]", res.stderr)

    def test_fails_on_injected_backup_stub_in_tier2(self) -> None:
        mutated = copy.deepcopy(self.catalog)
        for row in mutated:
            if row["id"] == "FOX40-0066":
                row["tier"] = vc.TIER_2
                break
        with tempfile.TemporaryDirectory() as tmpdir:
            cat_file, html_file = self._write_temp_pair(tmpdir, mutated)
            res = self._run_cli(cat_file, html_file)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("[Check 3]", res.stderr)

    def test_fails_on_injected_gb_description_mismatch(self) -> None:
        mutated = copy.deepcopy(self.catalog)
        for row in mutated:
            if row["id"] == "FOX40-0056":
                row["description"] = "2.27 GB career retrospective master."
                break
        with tempfile.TemporaryDirectory() as tmpdir:
            cat_file, html_file = self._write_temp_pair(tmpdir, mutated)
            res = self._run_cli(cat_file, html_file)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("[Check 4]", res.stderr)

    def test_fails_on_injected_html_drift(self) -> None:
        mutated_html = self.html_text.replace(
            'id="stat-crown-jewels">26<', 'id="stat-crown-jewels">30<'
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            cat_file, html_file = self._write_temp_pair(tmpdir, self.catalog, mutated_html)
            res = self._run_cli(cat_file, html_file)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("[Check 5]", res.stderr)

        # Also test ARCHIVE_DATA drift
        drifted_catalog = copy.deepcopy(self.catalog)
        drifted_catalog[0]["title"] = "DRIFTED TITLE"
        with tempfile.TemporaryDirectory() as tmpdir:
            cat_file, html_file = self._write_temp_pair(tmpdir, drifted_catalog, self.html_text)
            res = self._run_cli(cat_file, html_file)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("[Check 5]", res.stderr)


if __name__ == "__main__":
    unittest.main()
