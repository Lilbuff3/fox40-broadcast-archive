#!/usr/bin/env python3
"""Deterministic drive_id-keyed catalog build pipeline for FOX40 Broadcast Archive.

Merges immutable file inventory (`catalog/base_inventory.json`) with authoritative
`drive_id`-keyed curation overrides (`catalog/curated_rankings.json`) and emits:
  - catalog/master_catalog.json
  - catalog/MASTER_CATALOG.html (rendered from catalog/templates/master_catalog.html.tmpl)
  - Delimited generated Markdown tables in:
      * docs/00_archive_state_and_catalog_audit.md
      * docs/01_archive_structure_and_drive_ids.md

Use `--check` in CI or locally to verify zero drift between generated artifacts
and committed files without modifying the working tree.
"""

from __future__ import annotations

import argparse
import difflib
import json
import pathlib
import re
import sys
from collections import defaultdict
from typing import Any

TIER_1 = "Tier 1: Crown Jewels"
TIER_2 = "Tier 2: High Significance"
TIER_3 = "Tier 3: Daily / Stock"
VALID_TIERS = {TIER_1, TIER_2, TIER_3}
HIGH_TIERS = {TIER_1, TIER_2}

IMMUTABLE_FIELDS = (
    "id",
    "filename",
    "orig_path",
    "drive_name",
    "drive_id",
    "drive_url",
    "parent_folder",
    "size_bytes",
    "size_display",
    "format",
    "quality_badge",
)

CURATED_OVERRIDE_FIELDS = (
    "tier",
    "rank",
    "composite_score",
    "title",
    "date",
    "pillar",
    "curated_vault",
    "description",
)

CANONICAL_RECORD_ORDER = (
    "id",
    "title",
    "filename",
    "orig_path",
    "drive_name",
    "drive_id",
    "drive_url",
    "parent_folder",
    "size_bytes",
    "size_display",
    "date",
    "pillar",
    "tier",
    "format",
    "quality_badge",
    "curated_vault",
    "rank",
    "composite_score",
    "description",
)

VIDEO_FORMATS = {
    "1080i Broadcast",
    "Apple ProRes 422",
    "Uncompressed 8-bit YUV",
    "4K Drone",
}

VAULT_METADATA = [
    (
        "Vault_00_Production_Elements_and_Projects",
        "Station graphics, audio sonic branding, motion templates, project files",
    ),
    (
        "Vault_01_True_Crime_Investigative",
        "Serial predator cases, murder excavations, trial hearings, crime sting tapes",
    ),
    (
        "Vault_02_Sports_Legends_and_Nostalgia",
        "NBA icons, Kings coaching legends, 2002 WCF, sneaker riots, CART racing",
    ),
    (
        "Vault_03_Historic_Disasters_and_Environment",
        "2018 Camp Fire drone flights, Carr Fire, Northridge earthquake, wildfire response",
    ),
    (
        "Vault_04_California_and_National_Politics",
        "Gubernatorial recall eve, Dianne Feinstein archives, Pete Wilson, Pete Buttigieg",
    ),
    (
        "Vault_05_Station_History_Bloopers_and_Retro_TV",
        "30-year uncut newsroom bloopers, 50th Anniversary specials, retro station opens",
    ),
    (
        "Vault_06_Scenic_Stock_and_B_Roll",
        "Sacramento skyline, Tower Bridge, agricultural flyovers, Sacramento Zoo archive",
    ),
    (
        "Vault_07_Daily_Broadcast_News_Archive",
        "High-definition daily news packages and local community coverage (2018–2020)",
    ),
]


class CatalogBuildError(Exception):
    """Raised when catalog inputs fail validation or guardrails."""


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise CatalogBuildError(f"Duplicate JSON key detected: {key!r}")
        result[key] = value
    return result


def load_json_strict(path: pathlib.Path) -> Any:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise CatalogBuildError(f"Required input file not found: {path}") from exc
    try:
        return json.loads(raw, object_pairs_hook=_reject_duplicate_keys)
    except json.JSONDecodeError as exc:
        raise CatalogBuildError(f"Invalid JSON in {path}: {exc}") from exc


def build_catalog_records(
    base_inventory: list[dict[str, Any]],
    curated_rankings: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    if not isinstance(base_inventory, list) or not base_inventory:
        raise CatalogBuildError("base_inventory.json must be a non-empty JSON array")
    if not isinstance(curated_rankings, dict):
        raise CatalogBuildError("curated_rankings.json must be a JSON object keyed by drive_id")

    seen_ids: set[str] = set()
    inventory_by_drive_id: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for idx, item in enumerate(base_inventory):
        if not isinstance(item, dict):
            raise CatalogBuildError(f"base_inventory[{idx}] must be an object")
        for field in IMMUTABLE_FIELDS:
            if field not in item:
                raise CatalogBuildError(f"base_inventory[{idx}] missing required field {field!r}")
        cid = item["id"]
        if cid in seen_ids:
            raise CatalogBuildError(f"Duplicate catalog id in base_inventory.json: {cid}")
        seen_ids.add(cid)
        did = item["drive_id"]
        if not isinstance(did, str) or not did.strip():
            raise CatalogBuildError(f"Invalid drive_id for {cid}: {did!r}")
        inventory_by_drive_id[did].append(item)

    # Validate curated_rankings entries strictly against inventory drive_ids
    for did, override in curated_rankings.items():
        if not isinstance(override, dict):
            raise CatalogBuildError(f"curated_rankings[{did!r}] must be an object")
        missing = [f for f in CURATED_OVERRIDE_FIELDS if f not in override]
        if missing:
            raise CatalogBuildError(
                f"curated_rankings[{did!r}] missing required override fields: {missing}"
            )
        tier = override["tier"]
        if tier not in VALID_TIERS:
            raise CatalogBuildError(
                f"curated_rankings[{did!r}] has invalid tier {tier!r}; expected one of {sorted(VALID_TIERS)}"
            )
        matches = inventory_by_drive_id.get(did)
        if not matches:
            raise CatalogBuildError(
                f"Unknown drive_id override in curated_rankings.json: {did!r} does not exist in base_inventory.json"
            )
        if len(matches) > 1:
            ids = [m["id"] for m in matches]
            raise CatalogBuildError(
                f"Ambiguous drive_id override in curated_rankings.json: {did!r} matches multiple inventory rows {ids}"
            )

        target = matches[0]
        if tier in HIGH_TIERS:
            size_bytes = target.get("size_bytes", 0)
            orig_path = str(target.get("orig_path", ""))
            if not isinstance(size_bytes, int) or size_bytes < 1024:
                raise CatalogBuildError(
                    f"Guardrail violation: {target['id']} ({did}) is sub-kilobyte ({size_bytes} bytes) "
                    f"and cannot be assigned to {tier}"
                )
            if "FINAL CUT BACKUP GRAVEYARD" in orig_path.upper():
                raise CatalogBuildError(
                    f"Guardrail violation: {target['id']} ({did}) is under FINAL CUT BACKUP GRAVEYARD "
                    f"({orig_path!r}) and cannot be assigned to {tier}"
                )

    merged: list[dict[str, Any]] = []
    for base in base_inventory:
        did = base["drive_id"]
        override = curated_rankings.get(did)

        if override is not None:
            record_data = {
                **base,
                "tier": override["tier"],
                "rank": override["rank"],
                "composite_score": override["composite_score"],
                "title": override["title"],
                "date": override["date"],
                "pillar": override["pillar"],
                "curated_vault": override["curated_vault"],
                "description": override["description"],
            }
        else:
            record_data = {
                **base,
                "tier": TIER_3,
                "rank": None,
                "composite_score": None,
            }

        ordered = {k: record_data[k] for k in CANONICAL_RECORD_ORDER}
        merged.append(ordered)

    return merged


def render_master_catalog_json(records: list[dict[str, Any]]) -> str:
    return json.dumps(records, indent=2, ensure_ascii=False) + "\n"


def render_master_catalog_html(records: list[dict[str, Any]], template_text: str) -> str:
    total_assets = len(records)
    video_items = [r for r in records if r["format"] in VIDEO_FORMATS]
    video_count = len(video_items)
    video_gib = sum(r["size_bytes"] for r in video_items) / (1024**3)
    total_gib = sum(r["size_bytes"] for r in records) / (1024**3)
    crown_count = sum(1 for r in records if r["tier"] == TIER_1)
    uncompressed_count = sum(1 for r in records if r["format"] == "Uncompressed 8-bit YUV")

    # Escape `</` so inline JSON inside <script> can never prematurely close the tag
    archive_data_js = json.dumps(records, ensure_ascii=True).replace("</", r"<\/")

    replacements = {
        "{{TOTAL_ASSETS}}": f"{total_assets:,}",
        "{{VIDEO_MASTERS_COUNT}}": f"{video_count:,}",
        "{{VIDEO_MASTERS_SIZE_GB}}": f"{video_gib:.2f}",
        "{{TOTAL_FOOTPRINT_GB}}": f"{total_gib:.2f}",
        "{{CROWN_JEWELS_COUNT}}": str(crown_count),
        "{{UNCOMPRESSED_SDI_COUNT}}": str(uncompressed_count),
        "{{ARCHIVE_DATA}}": archive_data_js,
    }

    rendered = template_text
    for placeholder, value in replacements.items():
        if placeholder not in rendered:
            raise CatalogBuildError(
                f"HTML template missing required placeholder: {placeholder}"
            )
        rendered = rendered.replace(placeholder, value)

    leftover = re.findall(r"\{\{[A-Z0-9_]+\}\}", rendered)
    if leftover:
        raise CatalogBuildError(f"Unresolved placeholders remain in HTML template: {leftover}")

    return rendered


def _escape_md_cell(value: str) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def _truncate_title(title: str, max_len: int) -> str:
    if len(title) <= max_len:
        return title
    return title[:max_len]


def _render_vault_inventory_table(records: list[dict[str, Any]]) -> str:
    by_vault: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        by_vault[r["curated_vault"]].append(r)

    lines = [
        "| Curated Vault Identifier | Editorial Scope & Themes | Item Count | Storage (GB) | Crown Jewels (Tier 1) | High Sig. (Tier 2) | Reference (Tier 3) |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: |",
    ]
    total_count = 0
    total_bytes = 0
    total_t1 = 0
    total_t2 = 0
    total_t3 = 0

    for vault_id, scope in VAULT_METADATA:
        rows = by_vault.get(vault_id, [])
        n = len(rows)
        b = sum(r["size_bytes"] for r in rows)
        gb = b / (1024**3)
        t1 = sum(1 for r in rows if r["tier"] == TIER_1)
        t2 = sum(1 for r in rows if r["tier"] == TIER_2)
        t3 = sum(1 for r in rows if r["tier"] == TIER_3)
        total_count += n
        total_bytes += b
        total_t1 += t1
        total_t2 += t2
        total_t3 += t3
        lines.append(
            f"| **`{vault_id}`** | {scope} | {n:,} | {gb:.2f} GB | {t1} | {t2} | {t3:,} |"
        )

    total_gb = total_bytes / (1024**3)
    lines.append(
        f"| **Total Cataloged Assets** | **Across 8 Curated Vaults** | **{total_count:,}** | **{total_gb:.2f} GB** | **{total_t1}** | **{total_t2}** | **{total_t3:,}** |"
    )
    return "\n".join(lines)


def _render_tier_counts_summary(records: list[dict[str, Any]]) -> str:
    t1_rows = [r for r in records if r["tier"] == TIER_1]
    t2_rows = [r for r in records if r["tier"] == TIER_2]
    t3_rows = [r for r in records if r["tier"] == TIER_3]

    t1_gb = sum(r["size_bytes"] for r in t1_rows) / (1024**3)
    t2_gb = sum(r["size_bytes"] for r in t2_rows) / (1024**3)
    t3_gb = sum(r["size_bytes"] for r in t3_rows) / (1024**3)

    t1_line = f"  ▲  TIER 1: CROWN JEWELS ({len(t1_rows)} Masters • {t1_gb:.2f} GB • 100% Monetizable)"
    t2_line = f"  ▲  TIER 2: HIGH SIGNIFICANCE ({len(t2_rows)} Masters • {t2_gb:.2f} GB • Strong Licensing)"
    t3_line = f"  ▲  TIER 3: DAILY NEWS & REFERENCE ({len(t3_rows):,} Assets • {t3_gb:.2f} GB • B-Roll Bed)"

    width = 77
    return "\n".join(
        [
            "```",
            "┌" + "─" * width + "┐",
            "│" + "ARCHIVE SIGNIFICANCE PYRAMID".center(width) + "│",
            "├" + "─" * width + "┤",
            "│" + t1_line.ljust(width) + "│",
            "│" + " ─── Michael Jordan 1989 (2vuy), Jaycee Dugard Discovery (2vuy),".ljust(width) + "│",
            "│" + "     Dorothea Puente Trial Vault (7 Reels), Camp Fire 4K Drones (7 Reels),".ljust(width) + "│",
            "│" + "     Kings Coaching Legends (2vuy), 30-Yr Bloopers (3 Reels), WCF 2002".ljust(width) + "│",
            "├" + "─" * width + "┤",
            "│" + t2_line.ljust(width) + "│",
            "│" + " ─── 2003 Recall Eve (Davis/Arnold), Dianne Feinstein 1991/2006 Archives,".ljust(width) + "│",
            "│" + "     1994 Northridge Quake, Colusa Double Murder, Pete Wilson, 50th Anniv".ljust(width) + "│",
            "├" + "─" * width + "┤",
            "│" + t3_line.ljust(width) + "│",
            "│" + " ─── 2018–2020 Daily News Packages, Station Graphics, Audio Beds, FCPX".ljust(width) + "│",
            "└" + "─" * width + "┘",
            "```",
        ]
    )


def _render_tier1_inventory_table(records: list[dict[str, Any]]) -> str:
    t1_rows = [r for r in records if r["tier"] == TIER_1]
    lines = [
        "| Catalog ID | Verified Title | Codec / Format | File Size | Capture Date | Google Drive ID | Curated Editorial Vault |",
        "| :---: | :--- | :--- | ---: | :---: | :---: | :--- |",
    ]
    for r in t1_rows:
        fmt = "Uncompressed 8-bit YUV (`2vuy`)" if r["format"] == "Uncompressed 8-bit YUV" else _escape_md_cell(r["format"])
        lines.append(
            f"| `{r['id']}` | {_escape_md_cell(r['title'])} | {fmt} | {r['size_display']} | {r['date']} | `{r['drive_id']}` | `{r['curated_vault']}` |"
        )
    return "\n".join(lines)


def _render_uncompressed_2vuy_masters(records: list[dict[str, Any]]) -> str:
    vuy_rows = [r for r in records if r["format"] == "Uncompressed 8-bit YUV"]
    lines = [
        "| Catalog ID | Tier | Verified Title | File Size | Capture Date | Google Drive ID | Original Path |",
        "| :---: | :--- | :--- | ---: | :---: | :---: | :--- |",
    ]
    for r in vuy_rows:
        lines.append(
            f"| `{r['id']}` | {_escape_md_cell(r['tier'])} | **{_escape_md_cell(r['title'])}** | {r['size_display']} | {r['date']} | `{r['drive_id']}` | `{r['orig_path']}` |"
        )
    return "\n".join(lines)


def _render_vault_summary_block(records: list[dict[str, Any]], vault_id: str, limit: int = 15) -> str:
    tier_order = {TIER_1: 1, TIER_2: 2, TIER_3: 3}
    rows = [r for r in records if r["curated_vault"] == vault_id]
    rows_sorted = sorted(
        rows,
        key=lambda r: (
            tier_order.get(r["tier"], 9),
            r["rank"] if r["rank"] is not None else 9999,
            r["id"],
        ),
    )

    total_n = len(rows_sorted)
    total_gb = sum(r["size_bytes"] for r in rows_sorted) / (1024**3)
    t1 = sum(1 for r in rows_sorted if r["tier"] == TIER_1)
    t2 = sum(1 for r in rows_sorted if r["tier"] == TIER_2)
    t3 = sum(1 for r in rows_sorted if r["tier"] == TIER_3)

    lines = [
        f"- **Total Assets Indexed**: **{total_n:,} items** ({total_gb:.2f} GB total storage)",
        f"- **Significance Distribution**: {t1} Crown Jewels (Tier 1), {t2} High Significance (Tier 2), {t3:,} Reference/Daily (Tier 3)",
        "",
        "#### Key Assets in this Vault:",
        "| Catalog ID | Verified Title | Codec / Format | File Size | Capture Date | Drive Link |",
        "| :--- | :--- | :--- | ---: | :---: | :--- |",
    ]

    shown = rows_sorted[:limit]
    for r in shown:
        short_title = _escape_md_cell(_truncate_title(r["title"], 55))
        lines.append(
            f"| `{r['id']}` | **{short_title}** | `{r['format']}` | {r['size_display']} | {r['date']} | [View in Drive]({r['drive_url']}) |"
        )

    remaining = total_n - len(shown)
    if remaining > 0:
        lines.append(
            f"| *...* | *[Plus {remaining:,} additional indexed assets in master_catalog.json]* | *Various* | *Various* | *Various* | *See Catalog* |"
        )

    return "\n".join(lines)


def _render_ranked_assets_table(records: list[dict[str, Any]]) -> str:
    ranked = [r for r in records if r["rank"] is not None]
    ranked.sort(key=lambda r: (r["rank"], r["id"]))

    lines = [
        "| Rank | ID | Verified Master Title | Content Pillar | Codec & Stream Quality | Size | Date | Google Drive File ID & View Link |",
        "| :-: | :--- | :--- | :--- | :--- | ---: | :---: | :--- |",
    ]
    for r in ranked:
        short_title = _escape_md_cell(_truncate_title(r["title"], 50))
        lines.append(
            f"| **#{r['rank']}** | `{r['id']}` | **{short_title}** | {_escape_md_cell(r['pillar'])} | `{r['format']}` | {r['size_display']} | {r['date']} | [`{r['drive_id']}`]({r['drive_url']}) |"
        )
    return "\n".join(lines)


def replace_generated_block(doc_text: str, marker_name: str, replacement_body: str, doc_label: str) -> str:
    begin_marker = f"<!-- BEGIN GENERATED: {marker_name} -->"
    end_marker = f"<!-- END GENERATED: {marker_name} -->"
    pattern = re.compile(
        re.escape(begin_marker) + r".*?" + re.escape(end_marker),
        re.DOTALL,
    )
    matches = pattern.findall(doc_text)
    if len(matches) != 1:
        raise CatalogBuildError(
            f"Expected exactly 1 generated block for {marker_name!r} in {doc_label}, found {len(matches)}"
        )
    replacement = f"{begin_marker}\n{replacement_body}\n{end_marker}"
    return pattern.sub(lambda _m: replacement, doc_text, count=1)


def render_audit_doc(doc_text: str, records: list[dict[str, Any]]) -> str:
    out = replace_generated_block(
        doc_text,
        "VAULT_INVENTORY_TABLE",
        _render_vault_inventory_table(records),
        "docs/00_archive_state_and_catalog_audit.md",
    )
    out = replace_generated_block(
        out,
        "TIER_COUNTS_SUMMARY",
        _render_tier_counts_summary(records),
        "docs/00_archive_state_and_catalog_audit.md",
    )
    out = replace_generated_block(
        out,
        "TIER1_INVENTORY_TABLE",
        _render_tier1_inventory_table(records),
        "docs/00_archive_state_and_catalog_audit.md",
    )
    out = replace_generated_block(
        out,
        "UNCOMPRESSED_2VUY_MASTERS",
        _render_uncompressed_2vuy_masters(records),
        "docs/00_archive_state_and_catalog_audit.md",
    )
    return out


def render_structure_doc(doc_text: str, records: list[dict[str, Any]]) -> str:
    out = doc_text
    for vault_id, _scope in VAULT_METADATA:
        out = replace_generated_block(
            out,
            f"VAULT_SUMMARY_{vault_id}",
            _render_vault_summary_block(records, vault_id),
            "docs/01_archive_structure_and_drive_ids.md",
        )
    out = replace_generated_block(
        out,
        "RANKED_ASSETS_TABLE",
        _render_ranked_assets_table(records),
        "docs/01_archive_structure_and_drive_ids.md",
    )
    return out


def build_all(repo_root: pathlib.Path, check: bool = False) -> int:
    base_inventory_path = repo_root / "catalog" / "base_inventory.json"
    curated_rankings_path = repo_root / "catalog" / "curated_rankings.json"
    template_path = repo_root / "catalog" / "templates" / "master_catalog.html.tmpl"

    master_json_path = repo_root / "catalog" / "master_catalog.json"
    master_html_path = repo_root / "catalog" / "MASTER_CATALOG.html"
    audit_doc_path = repo_root / "docs" / "00_archive_state_and_catalog_audit.md"
    structure_doc_path = repo_root / "docs" / "01_archive_structure_and_drive_ids.md"

    base_inventory = load_json_strict(base_inventory_path)
    curated_rankings = load_json_strict(curated_rankings_path)
    records = build_catalog_records(base_inventory, curated_rankings)

    if not template_path.exists():
        raise CatalogBuildError(f"HTML template not found: {template_path}")
    template_text = template_path.read_text(encoding="utf-8")

    expected_outputs: list[tuple[pathlib.Path, str]] = [
        (master_json_path, render_master_catalog_json(records)),
        (master_html_path, render_master_catalog_html(records, template_text)),
        (audit_doc_path, render_audit_doc(audit_doc_path.read_text(encoding="utf-8"), records)),
        (structure_doc_path, render_structure_doc(structure_doc_path.read_text(encoding="utf-8"), records)),
    ]

    if check:
        drifted: list[pathlib.Path] = []
        for target_path, expected_content in expected_outputs:
            actual_content = target_path.read_text(encoding="utf-8") if target_path.exists() else ""
            if actual_content != expected_content:
                drifted.append(target_path)
                rel = target_path.relative_to(repo_root)
                print(f"[DRIFT] {rel} is out of sync with catalog manifest", file=sys.stderr)
                diff_lines = list(
                    difflib.unified_diff(
                        actual_content.splitlines(),
                        expected_content.splitlines(),
                        fromfile=f"a/{rel}",
                        tofile=f"b/{rel}",
                        n=2,
                        lineterm="",
                    )
                )
                for line in diff_lines[:40]:
                    print(line, file=sys.stderr)
                if len(diff_lines) > 40:
                    print(f"... ({len(diff_lines) - 40} more diff lines omitted)", file=sys.stderr)
        if drifted:
            print(
                f"Catalog drift check FAILED ({len(drifted)} file(s) diverged). "
                "Run `python3 scripts/build_catalog.py` to regenerate.",
                file=sys.stderr,
            )
            return 1
        t1 = sum(1 for r in records if r["tier"] == TIER_1)
        t2 = sum(1 for r in records if r["tier"] == TIER_2)
        t3 = sum(1 for r in records if r["tier"] == TIER_3)
        print(
            f"Catalog drift check PASSED: {len(records):,} assets "
            f"({t1} Tier 1, {t2} Tier 2, {t3:,} Tier 3); zero diff across JSON, HTML, and docs."
        )
        return 0

    for target_path, content in expected_outputs:
        target_path.write_text(content, encoding="utf-8")
        print(f"[WROTE] {target_path.relative_to(repo_root)}")

    t1 = sum(1 for r in records if r["tier"] == TIER_1)
    t2 = sum(1 for r in records if r["tier"] == TIER_2)
    t3 = sum(1 for r in records if r["tier"] == TIER_3)
    print(
        f"Catalog build complete: {len(records):,} assets "
        f"({t1} Tier 1, {t2} Tier 2, {t3:,} Tier 3)."
    )
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build or verify FOX40 Broadcast Archive catalog JSON, HTML, and Markdown tables."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify generated outputs match committed files on disk without writing changes.",
    )
    parser.add_argument(
        "--repo-root",
        type=pathlib.Path,
        default=pathlib.Path(__file__).resolve().parent.parent,
        help="Path to repository root (defaults to parent of scripts/).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        return build_all(args.repo_root.resolve(), check=args.check)
    except CatalogBuildError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
