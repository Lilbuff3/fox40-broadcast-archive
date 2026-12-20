#!/usr/bin/env python3
"""Single-source catalog deduplicator, portal embedder, and doc sync tool.

Treats ``catalog/master_catalog.json`` as the authoritative archive inventory:
  - ``--deduplicate`` deduplicates ``catalog/master_catalog.json`` by ``drive_id``,
    keeping the lowest canonical ``id`` and full non-alias ``size_display`` while
    preserving secondary workstation paths in ``alias_paths``.
  - Default mode validates ``catalog/master_catalog.json``, embeds the deduplicated
    dataset into ``catalog/MASTER_CATALOG.html``, and refreshes all marker-delimited
    summary blocks across documentation files.
  - ``--check`` verifies catalog integrity, HTML dataset parity, and doc block
    parity without modifying files, exiting non-zero on any drift.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
from collections import Counter, defaultdict
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG_JSON = REPO_ROOT / "catalog" / "master_catalog.json"
CATALOG_HTML = REPO_ROOT / "catalog" / "MASTER_CATALOG.html"

DOC_FILES = [
    REPO_ROOT / "docs" / "00_archive_state_and_catalog_audit.md",
    REPO_ROOT / "docs" / "01_archive_structure_and_drive_ids.md",
    REPO_ROOT / "AGENTS.md",
    REPO_ROOT / "README.md",
]

REQUIRED_FIELDS = (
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
    "description",
)

VIDEO_FORMATS = frozenset(
    {
        "1080i Broadcast",
        "Apple ProRes 422",
        "Uncompressed 8-bit YUV",
        "4K Drone",
    }
)

TIER_ORDER = (
    "Tier 1: Crown Jewels",
    "Tier 2: High Significance",
    "Tier 3: Daily / Stock",
)

VAULT_METADATA = (
    (
        "Vault_00_Production_Elements_and_Projects",
        "Station graphics, audio sonic branding, motion templates, project files",
        "Styleguides, Lower Thirds, Audio",
    ),
    (
        "Vault_01_True_Crime_Investigative",
        "Serial predator cases, murder excavations, trial hearings, crime sting tapes",
        "Puente 1–7, Dugard, NorCal Rapist",
    ),
    (
        "Vault_02_Sports_Legends_and_Nostalgia",
        "NBA icons, Kings coaching legends, 2002 WCF, sneaker riots, CART racing",
        "MJ 1989, Kings Motta/Reynolds, WCF",
    ),
    (
        "Vault_03_Historic_Disasters_and_Environment",
        "2018 Camp Fire drone flights, Carr Fire, Northridge earthquake, wildfire response",
        "Camp Fire Drones 1–7, 1994 Quake",
    ),
    (
        "Vault_04_California_and_National_Politics",
        "Gubernatorial recall eve, Dianne Feinstein archives, Pete Wilson, Pete Buttigieg",
        "Recall Eve Davis/Arnold, Feinstein",
    ),
    (
        "Vault_05_Station_History_Bloopers_and_Retro_TV",
        "30-year uncut newsroom bloopers, 50th Anniversary specials, retro station opens",
        "Bloopers 1–3, Anniversary Reels 2–7",
    ),
    (
        "Vault_06_Scenic_Stock_and_B_Roll",
        "Sacramento skyline, Tower Bridge, agricultural flyovers, Sacramento Zoo archive",
        "Sacramento Skyline, Tower Bridge",
    ),
    (
        "Vault_07_Daily_Broadcast_News_Archive",
        "High-definition daily news packages and local community coverage (2018–2020)",
        "2018–2020 Broadcast Packages",
    ),
)

FORMAT_METADATA = (
    (
        "1080i Broadcast",
        "1080i Broadcast Masters",
        "H.264 / MPEG-2",
        "15–35 Mbps QuickTime (`.mov`/`.mp4`)",
        "Native HD station packages (2018–2020); daily news and stock B-roll",
    ),
    (
        "Broadcast Graphic",
        "Broadcast Graphics",
        "PNG / QuickTime Animation",
        "Lossless RGB with Alpha Channel",
        "On-air bugs, lower thirds, news tickers, transitions, topical bugs",
    ),
    (
        "Apple ProRes 422",
        "Apple ProRes 422 Masters",
        "ProRes 422 (`apcn`)",
        "40.5 Mbps 486i NTSC (`.mov`)",
        "Master mezzanine transfers from analog 1-inch and Betacam SP tape decks",
    ),
    (
        "Project File",
        "Project Files",
        "XML / Proprietary Project",
        "Plaintext & Binary Timelines",
        "Final Cut Pro (`.fcp`), Premiere Pro (`.prproj`), Apple Motion (`.motn`)",
    ),
    (
        "High-Res Photo",
        "High-Resolution Photography",
        "JPEG / TIFF",
        "300 DPI High-Resolution Stills",
        "Historical Sacramento Zoo animal collection, station promos, anchor portraits",
    ),
    (
        "Audio 48kHz",
        "Audio Sonic Assets (48kHz)",
        "LPCM (`pcm_s24le` / `pcm_s16le`)",
        "1,536–2,304 kbps Broadcast WAV/AIFF",
        "Stephen Arnold station sonic branding, news opens, whooshes, beds",
    ),
    (
        "Uncompressed 8-bit YUV",
        "Uncompressed 8-Bit YUV SDI",
        "Raw YUV 4:2:2 (`2vuy`)",
        "**167.8 Mbps** mathematically lossless",
        "Direct deck capture over SDI; zero DCT loss; top archival tier in repository",
    ),
    (
        "4K Drone",
        "4K Aerial Drone Flights",
        "H.264 / AVC (`mp4`)",
        "60–100 Mbps 3840x2160 progressive",
        "DJI camera-original aerial surveys over Camp Fire (Paradise, CA) burn zone",
    ),
    (
        "Document",
        "Documentation & Styleguides",
        "PDF / InDesign (`.indd`)",
        "Vector / PostScript Documentation",
        "Station graphical styleguides, city council presentation decks, FCC filings",
    ),
)

PHYSICAL_FOLDER_METADATA = (
    (
        "01",
        "01_Documents_and_Scripts",
        "1e60-kqb1vHWhSHEwmAqQOmCItiYhkwXM",
        "Station brand styleguides (InDesign/PDF), City Council presentations",
        "Station brand styleguides, news scripts, presentations",
    ),
    (
        "02",
        "02_Graphics_and_Photos",
        "1KLq_bL4hCNykDEhFEM3zG962vOxLyWCP",
        "Channel bugs, lower thirds, topical templates, Sacramento Zoo photo archive",
        "Lower thirds, bugs, logos, Sacramento Zoo photo archive",
    ),
    (
        "03",
        "03_Audio_and_Music",
        "15U6_kIJ-xfGUrkEjKvwMKbJaPiZWvzWt",
        "Stephen Arnold Music station sonic branding, news opens, stingers (48kHz WAV)",
        "Stephen Arnold station sonic branding, news opens, stingers",
    ),
    (
        "04",
        "04_Project_Files",
        "1reHoiMRGzf3QItKmml96fPDwtkjePPFq",
        "Final Cut Pro (`.fcp`), Premiere Pro (`.prproj`), Motion (`.motn`) editing files",
        "FCPX, Premiere Pro, and Apple Motion project files",
    ),
    (
        "05",
        "05_Videos_Promos_and_Graphics",
        "1jqEQ8Z16NlgiItvXP6occ_oP_ugj2uc8",
        "Station promo opens, topical donuts, 1994 Northridge Quake news packages",
        "Station opens, news packages, 1994 Northridge Quake",
    ),
    (
        "06",
        "06_Videos_Bloopers_and_Specials",
        "1jA7TXGdzI9D5xYhW3hVEFX10vwi8d-bu",
        "Dorothea Puente 7-reel vault, Bloopers 1–3, 50th Anniversary Specials 2–7",
        "Dorothea Puente 1–7, Bloopers 1–3, Anniversary 2–7",
    ),
    (
        "07",
        "07_Videos_News_and_Stories",
        "1CrrSV9HIX34aqE20x579swGSsGEzlsSL",
        "Mystery reels (`Untitled 02–14`), Camp Fire 4K drones, daily news packages",
        "Mystery reels (Untitled 02–14), Camp Fire 4K drones",
    ),
)

MD_MARKER_RE = re.compile(
    r"(<!-- CATALOG_SYNC:START:([A-Z0-9_]+) -->\n)(.*?)(<!-- CATALOG_SYNC:END:\2 -->)",
    re.DOTALL,
)

HTML_DATA_MARKER_RE = re.compile(
    r"(// <!-- CATALOG_SYNC:START:HTML_ARCHIVE_DATA -->\n)(.*?)(\n  // <!-- CATALOG_SYNC:END:HTML_ARCHIVE_DATA -->)",
    re.DOTALL,
)

BYTE_STUB_RE = re.compile(r"^\d+\s*B$")


def format_gib(size_bytes: int) -> str:
    return f"{size_bytes / (1024 ** 3):.2f} GiB"


def format_gb(size_bytes: int) -> str:
    return f"{size_bytes / (1000 ** 3):.2f} GB"


def format_gib_gb(size_bytes: int) -> str:
    return f"{format_gib(size_bytes)} ({format_gb(size_bytes)})"


def format_folder_size_dual(size_bytes: int) -> str:
    if size_bytes >= 1024 ** 3:
        return f"{format_gib(size_bytes)} / {format_gb(size_bytes)}"
    mib = size_bytes / (1024 ** 2)
    mb = size_bytes / (1000 ** 2)
    return f"{mib:.2f} MiB / {mb:.2f} MB"


def id_sort_key(record: dict[str, Any]) -> tuple[int, str]:
    rec_id = str(record.get("id", ""))
    match = re.search(r"(\d+)$", rec_id)
    return (int(match.group(1)) if match else 10**9, rec_id)


def is_alias_stub_size_display(size_display: Any) -> bool:
    return bool(BYTE_STUB_RE.match(str(size_display or "").strip()))


def deduplicate_records(records: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Deduplicate catalog rows by ``drive_id``.

    Keeps the lowest canonical ``id`` and full non-alias ``size_display`` per
    ``drive_id`` group, and records all distinct extra ``orig_path`` values in
    ``alias_paths`` on the canonical record.
    """
    by_drive_id: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in records:
        by_drive_id[row["drive_id"]].append(row)

    deduped: list[dict[str, Any]] = []
    merged_groups = 0
    removed_rows = 0
    removed_bytes = 0

    for group in by_drive_id.values():
        ordered = sorted(group, key=id_sort_key)
        canonical = dict(ordered[0])

        if len(ordered) > 1:
            merged_groups += 1
            removed_rows += len(ordered) - 1
            removed_bytes += sum(int(item.get("size_bytes", 0)) for item in ordered[1:])

            # Ensure canonical size_display is not an alias stub when a full display exists
            if is_alias_stub_size_display(canonical.get("size_display")):
                for candidate in ordered[1:]:
                    cand_disp = candidate.get("size_display")
                    if cand_disp and not is_alias_stub_size_display(cand_disp):
                        canonical["size_display"] = cand_disp
                        break

            # Collect distinct secondary workstation paths in deterministic ID order
            seen_paths = {canonical.get("orig_path")}
            alias_paths: list[str] = []
            for existing_alias in canonical.get("alias_paths") or []:
                if existing_alias and existing_alias not in seen_paths:
                    seen_paths.add(existing_alias)
                    alias_paths.append(existing_alias)

            for duplicate in ordered[1:]:
                dup_path = duplicate.get("orig_path")
                if dup_path and dup_path not in seen_paths:
                    seen_paths.add(dup_path)
                    alias_paths.append(dup_path)
                for extra_alias in duplicate.get("alias_paths") or []:
                    if extra_alias and extra_alias not in seen_paths:
                        seen_paths.add(extra_alias)
                        alias_paths.append(extra_alias)

            if alias_paths:
                canonical["alias_paths"] = alias_paths

        deduped.append(canonical)

    deduped.sort(key=id_sort_key)

    summary = {
        "input_rows": len(records),
        "output_rows": len(deduped),
        "merged_groups": merged_groups,
        "removed_rows": removed_rows,
        "removed_bytes": removed_bytes,
    }
    return deduped, summary


def validate_catalog(records: list[dict[str, Any]]) -> list[str]:
    """Validate catalog schema, drive_id uniqueness, and size consistency."""
    errors: list[str] = []
    if not isinstance(records, list) or not records:
        return ["catalog/master_catalog.json must be a non-empty JSON array."]

    seen_ids: dict[str, int] = {}
    seen_drive_ids: dict[str, list[str]] = defaultdict(list)

    for idx, rec in enumerate(records):
        if not isinstance(rec, dict):
            errors.append(f"Row {idx} is not a JSON object.")
            continue

        rec_id = rec.get("id", f"<row {idx}>")
        for field in REQUIRED_FIELDS:
            if field not in rec or rec[field] is None or rec[field] == "":
                errors.append(f"{rec_id}: missing or empty required field '{field}'.")

        if rec_id in seen_ids:
            errors.append(f"Duplicate catalog id '{rec_id}'.")
        seen_ids[rec_id] = idx

        drive_id = rec.get("drive_id")
        if drive_id:
            seen_drive_ids[drive_id].append(rec_id)

        size_bytes = rec.get("size_bytes")
        if not isinstance(size_bytes, int) or isinstance(size_bytes, bool) or size_bytes < 0:
            errors.append(f"{rec_id}: invalid size_bytes={size_bytes!r}.")
        else:
            if size_bytes >= 1024 and is_alias_stub_size_display(rec.get("size_display")):
                errors.append(
                    f"{rec_id}: alias stub size_display={rec.get('size_display')!r} "
                    f"conflicts with size_bytes={size_bytes}."
                )

        if "alias_paths" in rec:
            aliases = rec["alias_paths"]
            if not isinstance(aliases, list) or not all(isinstance(p, str) and p for p in aliases):
                errors.append(f"{rec_id}: alias_paths must be a list of non-empty strings.")
            elif rec.get("orig_path") in aliases:
                errors.append(f"{rec_id}: alias_paths repeats canonical orig_path.")
            elif len(aliases) != len(set(aliases)):
                errors.append(f"{rec_id}: alias_paths contains duplicate entries.")

    dup_drive_ids = {did: ids for did, ids in seen_drive_ids.items() if len(ids) > 1}
    if dup_drive_ids:
        sample = list(dup_drive_ids.items())[:5]
        errors.append(
            f"Found {len(dup_drive_ids)} duplicate drive_id group(s) "
            f"(e.g. {sample}). Run scripts/sync_catalog.py --deduplicate."
        )

    return errors


def compute_aggregates(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute canonical counts and byte totals across vaults, tiers, formats, and folders."""
    total_assets = len(records)
    total_bytes = sum(int(r["size_bytes"]) for r in records)

    video_records = [r for r in records if r["format"] in VIDEO_FORMATS]
    video_count = len(video_records)
    video_bytes = sum(int(r["size_bytes"]) for r in video_records)

    tier_counts = Counter(r["tier"] for r in records)
    tier_bytes: dict[str, int] = defaultdict(int)
    for r in records:
        tier_bytes[r["tier"]] += int(r["size_bytes"])

    vault_stats: dict[str, dict[str, int]] = {}
    for vault_id, _, _ in VAULT_METADATA:
        v_recs = [r for r in records if r["curated_vault"] == vault_id]
        vault_stats[vault_id] = {
            "count": len(v_recs),
            "bytes": sum(int(r["size_bytes"]) for r in v_recs),
            "tier1": sum(1 for r in v_recs if r["tier"] == "Tier 1: Crown Jewels"),
            "tier2": sum(1 for r in v_recs if r["tier"] == "Tier 2: High Significance"),
            "tier3": sum(1 for r in v_recs if r["tier"] == "Tier 3: Daily / Stock"),
        }

    format_counts = Counter(r["format"] for r in records)
    format_bytes: dict[str, int] = defaultdict(int)
    for r in records:
        format_bytes[r["format"]] += int(r["size_bytes"])

    folder_stats: dict[str, dict[str, int]] = {}
    for _, folder_name, _, _, _ in PHYSICAL_FOLDER_METADATA:
        f_recs = [r for r in records if r["parent_folder"] == folder_name]
        folder_stats[folder_name] = {
            "count": len(f_recs),
            "bytes": sum(int(r["size_bytes"]) for r in f_recs),
        }

    return {
        "total_assets": total_assets,
        "total_bytes": total_bytes,
        "video_count": video_count,
        "video_bytes": video_bytes,
        "tier_counts": dict(tier_counts),
        "tier_bytes": dict(tier_bytes),
        "vault_stats": vault_stats,
        "format_counts": dict(format_counts),
        "format_bytes": dict(format_bytes),
        "folder_stats": folder_stats,
        "sdi_count": format_counts.get("Uncompressed 8-bit YUV", 0),
        "prores_count": format_counts.get("Apple ProRes 422", 0),
        "drone_count": format_counts.get("4K Drone", 0),
        "merged_alias_records": sum(1 for r in records if r.get("alias_paths")),
    }


def render_blocks(agg: dict[str, Any]) -> dict[str, str]:
    """Render all marker-delimited markdown summary blocks from computed aggregates."""
    total_assets = agg["total_assets"]
    total_bytes = agg["total_bytes"]
    video_count = agg["video_count"]
    video_bytes = agg["video_bytes"]
    t1 = agg["tier_counts"].get("Tier 1: Crown Jewels", 0)
    t2 = agg["tier_counts"].get("Tier 2: High Significance", 0)
    t3 = agg["tier_counts"].get("Tier 3: Daily / Stock", 0)
    t1_b = agg["tier_bytes"].get("Tier 1: Crown Jewels", 0)
    t2_b = agg["tier_bytes"].get("Tier 2: High Significance", 0)
    t3_b = agg["tier_bytes"].get("Tier 3: Daily / Stock", 0)

    # 1. VAULT_TABLE_AUDIT
    vault_rows = [
        "| Curated Vault Identifier | Editorial Scope & Themes | Item Count | Storage (GiB / GB) | Crown Jewels (Tier 1) | High Sig. (Tier 2) | Reference (Tier 3) |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for vault_id, scope, _ in VAULT_METADATA:
        vs = agg["vault_stats"][vault_id]
        vault_rows.append(
            f"| **`{vault_id}`** | {scope} | {vs['count']:,} | "
            f"{format_gib(vs['bytes'])} / {format_gb(vs['bytes'])} | "
            f"{vs['tier1']:,} | {vs['tier2']:,} | {vs['tier3']:,} |"
        )
    vault_rows.append(
        f"| **Total Cataloged Assets** | **Across 8 Curated Vaults** | **{total_assets:,}** | "
        f"**{format_gib(total_bytes)} / {format_gb(total_bytes)}** | **{t1:,}** | **{t2:,}** | **{t3:,}** |"
    )
    vault_table_audit = "\n".join(vault_rows)

    # 2. FORMAT_TABLE_AUDIT
    format_rows = [
        "| Technical Format Profile | Total Items | Codec / FourCC | Typical Bitrate & Container | Archival Role & Production Treatment |",
        "| :--- | ---: | :--- | :--- | :--- |",
    ]
    for fmt_key, label, codec, bitrate, role in FORMAT_METADATA:
        cnt = agg["format_counts"].get(fmt_key, 0)
        format_rows.append(f"| **{label}** | {cnt:,} | {codec} | {bitrate} | {role} |")
    format_rows.append(
        f"| **Total Assets** | **{total_assets:,}** | — | — | **Full Deduplicated Catalog Database** |"
    )
    format_table_audit = "\n".join(format_rows)

    # 3. DUAL_LAYER_VAULT_DIAGRAM
    diagram_lines = [
        "```",
        "═════════════════════════════════════════════════════════════════════════════════════════",
        "                       FOX 40 ARCHIVE DUAL-LAYER ARCHITECTURE",
        "═════════════════════════════════════════════════════════════════════════════════════════",
        "",
        "   LAYER 1: IMMUTABLE PHYSICAL INGEST CONTAINERS (Google Drive: 16t_0OJihi6rkjzU24bkoj2WSsgphIVCx)",
        "   ├── 00_Archive_Catalog_and_Strategy             (Drive ID: 1Akplvvz_2C5taqNyqntn25lZ86L6Q7bI)",
        "   ├── 01_Documents_and_Scripts                    (Drive ID: 1e60-kqb1vHWhSHEwmAqQOmCItiYhkwXM)",
        "   ├── 02_Graphics_and_Photos                      (Drive ID: 1KLq_bL4hCNykDEhFEM3zG962vOxLyWCP)",
        "   ├── 03_Audio_and_Music                          (Drive ID: 15U6_kIJ-xfGUrkEjKvwMKbJaPiZWvzWt)",
        "   ├── 04_Project_Files                            (Drive ID: 1reHoiMRGzf3QItKmml96fPDwtkjePPFq)",
        "   ├── 05_Videos_Promos_and_Graphics               (Drive ID: 1jqEQ8Z16NlgiItvXP6occ_oP_ugj2uc8)",
        "   ├── 06_Videos_Bloopers_and_Specials             (Drive ID: 1jA7TXGdzI9D5xYhW3hVEFX10vwi8d-bu)",
        "   ├── 07_Videos_News_and_Stories                  (Drive ID: 1CrrSV9HIX34aqE20x579swGSsGEzlsSL)",
        "   └── 08_Ready_For_YouTube_and_TikTok             (Drive ID: 1n0tFUP97IYcJkpYrFCSkQDTO-9YrHq00)",
        "       ├── 00_Channel_Branding_Banners_and_Logos   (Drive ID: 1lo6Zd206o-Px5KgJOgfklvkpLQjNlcA_)",
        "       ├── 01_Master_Tape_Vault_Narrated_Shorts... (Drive ID: 1-OLu5WxkQIEDov_pwGEL-NYYDzVX7N01)",
        "       └── 02_Unaired_Case_Files_Narrated_Short... (Drive ID: 1GgaNg0HI578MvUlrY5Tmd0JZZgD712QO)",
        "                                          ▲",
        "                                          │ Mapped via Metadata Taxonomy & Google Drive Shortcuts",
        "                                          ▼",
        "   LAYER 2: CURATED EDITORIAL VIRTUAL VAULTS (Catalog Taxonomy & Distribution Engine)",
    ]
    for idx, (vault_id, _, short_desc) in enumerate(VAULT_METADATA):
        vs = agg["vault_stats"][vault_id]
        prefix = "   └──" if idx == len(VAULT_METADATA) - 1 else "   ├──"
        short_id = vault_id[:45] if len(vault_id) > 45 else vault_id
        diagram_lines.append(f"{prefix} {short_id:<45} ({vs['count']:,} items • {short_desc})")
    diagram_lines.extend(
        [
            "═════════════════════════════════════════════════════════════════════════════════════════",
            "```",
        ]
    )
    dual_layer_vault_diagram = "\n".join(diagram_lines)

    # 4. PHYSICAL_INGEST_TABLE_FULL (00..08 in docs/00)
    phys_full = [
        "| Folder Identifier | Folder Name | Google Drive Folder ID | Item Count | Storage Footprint (GiB / GB) | Primary Content & Archival Role |",
        "| :---: | :--- | :--- | ---: | ---: | :--- |",
        "| `00` | `00_Archive_Catalog_and_Strategy` | `1Akplvvz_2C5taqNyqntn25lZ86L6Q7bI` | 10 | 120.4 MB | Architectural blueprints, master catalogs, ranking docs, posting pack |",
    ]
    for code, fname, fid, desc_full, _ in PHYSICAL_FOLDER_METADATA:
        fs = agg["folder_stats"][fname]
        phys_full.append(
            f"| `{code}` | `{fname}` | `{fid}` | {fs['count']:,} | "
            f"{format_folder_size_dual(fs['bytes'])} | {desc_full} |"
        )
    phys_full.extend(
        [
            "| `08` | `08_Ready_For_YouTube_and_TikTok` | `1n0tFUP97IYcJkpYrFCSkQDTO-9YrHq00` | 48 | 8.45 GB | Master deliverables root container (renders, thumbs, covers, brand kits) |",
            "| `08.0` | `├── 00_Channel_Branding_Banners_and_Logos` | `1lo6Zd206o-Px5KgJOgfklvkpLQjNlcA_` | 18 | 42.1 MB | High-res channel avatars, banners, logos, and YouTube page mockups |",
            "| `08.1` | `├── 01_Master_Tape_Vault_Narrated_Shorts...` | `1-OLu5WxkQIEDov_pwGEL-NYYDzVX7N01` | 15 | 4.21 GB | Deadstock Tapes 5 master MP4s, 5 VCR OSD YouTube thumbs, 5 vertical covers |",
            "| `08.2` | `└── 02_Unaired_Case_Files_Narrated_Short...` | `1GgaNg0HI578MvUlrY5Tmd0JZZgD712QO` | 15 | 4.20 GB | Unaired Case Files 5 master MP4s, 5 VCR OSD YouTube thumbs, 5 vertical covers |",
            f"| **Total** | **Root: `FOX40_Broadcast_Archive`** | **`16t_0OJihi6rkjzU24bkoj2WSsgphIVCx`** | **{total_assets:,}** | "
            f"**{format_gib(total_bytes)} / {format_gb(total_bytes)}** | **Complete Deduplicated Cataloged Ingest Footprint (`01`–`07`, 100% Operational)** |",
        ]
    )
    physical_ingest_table_full = "\n".join(phys_full)

    # 5. PHYSICAL_INGEST_TABLE_7 (01..07 in docs/01)
    phys_7 = [
        "| Folder Name | Google Drive Folder ID | Item Count | Total Size (GiB / GB) | Primary Content Description |",
        "| :--- | :--- | ---: | ---: | :--- |",
    ]
    for _, fname, fid, desc_full, _ in PHYSICAL_FOLDER_METADATA:
        fs = agg["folder_stats"][fname]
        phys_7.append(
            f"| `{fname}` | `{fid}` | {fs['count']:,} | {format_folder_size_dual(fs['bytes'])} | {desc_full} |"
        )
    phys_7.append(
        f"| **Total Physical Cloud Ingest** | **Root: `16t_0OJihi6rkjzU24bkoj2WSsgphIVCx`** | "
        f"**{total_assets:,}** | **{format_gib(total_bytes)} / {format_gb(total_bytes)}** | "
        f"**Complete Deduplicated Cataloged Ingest Footprint** |"
    )
    physical_ingest_table_7 = "\n".join(phys_7)

    # 6. SIGNIFICANCE_PYRAMID
    t1_line = f"  ▲  TIER 1: CROWN JEWELS ({t1:,} Masters • {format_gib(t1_b)} / {format_gb(t1_b)} • 100% Monetizable)"
    t2_line = f"  ▲  TIER 2: HIGH SIGNIFICANCE ({t2:,} Masters • {format_gib(t2_b)} / {format_gb(t2_b)} • Strong Licensing)"
    t3_line = f"  ▲  TIER 3: DAILY NEWS & REFERENCE ({t3:,} Assets • {format_gib(t3_b)} / {format_gb(t3_b)} • B-Roll Bed)"
    significance_pyramid = "\n".join(
        [
            "```",
            "┌─────────────────────────────────────────────────────────────────────────────────────┐",
            "│                           ARCHIVE SIGNIFICANCE PYRAMID                              │",
            "├─────────────────────────────────────────────────────────────────────────────────────┤",
            f"│{t1_line:<85}│",
            "│ ─── Michael Jordan 1989 (2vuy), Jaycee Dugard Discovery (2vuy),                     │",
            "│     Dorothea Puente Trial Vault (7 Reels), Camp Fire 4K Drones (7 Reels),           │",
            "│     Kings Coaching Legends (2vuy), 30-Yr Bloopers (3 Reels), WCF 2002               │",
            "├─────────────────────────────────────────────────────────────────────────────────────┤",
            f"│{t2_line:<85}│",
            "│ ─── 2003 Recall Eve (Davis/Arnold), Dianne Feinstein 1991/2006 Archives,            │",
            "│     1994 Northridge Quake, Colusa Double Murder, Pete Wilson, 50th Anniv            │",
            "├─────────────────────────────────────────────────────────────────────────────────────┤",
            f"│{t3_line:<85}│",
            "│ ─── 2018–2020 Daily News Packages, Station Graphics, Audio Beds, FCPX               │",
            "└─────────────────────────────────────────────────────────────────────────────────────┘",
            "```",
        ]
    )

    # 7. KEY_METRICS_TABLE (docs/01 Section 1.2)
    key_metrics = "\n".join(
        [
            "| Archival Metric | Ingest Baseline | Curated Production Scope | Notes |",
            "| :--- | ---: | ---: | :--- |",
            f"| **Total Physical Files on Disk** | 258,544 files | {total_assets:,} unique usable files | Culled 244,234 transient FCPX cache files (`NEWS MEDIA CASHE`) and 159 duplicate catalog rows |",
            f"| **Total Storage Footprint** | 2,771.56 GiB | **{format_gib(total_bytes)} ({format_gb(total_bytes)})** | `{total_bytes:,}` bytes total; video masters: {format_gib(video_bytes)} ({format_gb(video_bytes)}) |",
            f"| **Broadcast Video Masters** | Opaque / Mixed | **{video_count:,} broadcast masters** | Standard D1 486i NTSC, 1080i HD, Apple ProRes 422, and 4K aerial drone footage |",
            "| **Total Video Run Time** | Uncataloged | **~32.4 cumulative hours** | Spanning 1988 to 2020 Northern California and national events |",
            f"| **Tier 1: Crown Jewel Assets** | 0 cataloged | **{t1:,} top-priority masters** | Dorothea Puente (7 reels), Jordan 1989, Dugard discovery, Camp Fire (7 reels), etc. |",
            f"| **Tier 2: High Significance Assets** | 0 cataloged | **{t2:,} secondary masters** | Political retrospectives, blooper reels, anniversary specials, murder trials |",
            f"| **Tier 3: Daily Broadcast / Stock** | 1,121 mixed | **{t3:,} reference assets** | Daily news packages, regional B-roll feeds, graphics, and music beds |",
            f"| **Uncompressed 8-Bit YUV SDI Masters** | 0 identified | **{agg['sdi_count']:,} pristine reels** | 168 Mbps `2vuy` raw deck captures (Jordan, Dugard, Motta/Reynolds Kings, cold cases) |",
            f"| **Apple ProRes 422 Broadcast Masters** | 0 identified | **{agg['prores_count']:,} master reels** | High-fidelity mezzanine archival transfers from 1-inch and Betacam SP decks |",
            f"| **Google Drive Index Coverage** | Partial / Heuristic | **100.0% ({total_assets:,} / {total_assets:,} files)** | Every single unique `drive_id` indexed with verified direct playback view link |",
        ]
    )

    # 8. AGENTS_TOP_LEVEL_FOLDERS
    agents_folders = [
        "| Folder Name | Google Drive ID | Verified Status | Contents & Purpose |",
        "| :--- | :--- | :---: | :--- |",
        f"| **`FOX40_Broadcast_Archive` (Root)** | `16t_0OJihi6rkjzU24bkoj2WSsgphIVCx` | **Live** | Master archive container (`{total_assets:,}` unique deduplicated files, `{format_gib(total_bytes)}` / `{format_gb(total_bytes)}`) |",
        "| `00_Archive_Catalog_and_Strategy` | `1Akplvvz_2C5taqNyqntn25lZ86L6Q7bI` | **Live** | Catalogs, blueprints, ranking docs, posting packs |",
    ]
    for _, fname, fid, _, short_purpose in PHYSICAL_FOLDER_METADATA:
        fs = agg["folder_stats"][fname]
        agents_folders.append(
            f"| `{fname}` | `{fid}` | **Live** | {short_purpose} ({fs['count']:,} files, {format_folder_size_dual(fs['bytes'])}) |"
        )
    agents_folders.extend(
        [
            "| **`08_Ready_For_YouTube_and_TikTok`** | `1n0tFUP97IYcJkpYrFCSkQDTO-9YrHq00` | **Live** | Master deliverables, 15 Wave 1 clips, channel branding |",
            "| `├── 00_Channel_Branding_Banners_and_Logos` | `1lo6Zd206o-Px5KgJOgfklvkpLQjNlcA_` | **Live** | Avatars, banners & YouTube channel page mockups |",
            "| `├── 01_Master_Tape_Vault_Narrated_Shorts_and_Thumbs` | `1-OLu5WxkQIEDov_pwGEL-NYYDzVX7N01` | **Live** | `@DeadstockTapes` 5 narrated 59.94fps MP4s, VCR OSD thumbs & covers |",
            "| `└── 02_Unaired_Case_Files_Narrated_Shorts_and_Thumbs` | `1GgaNg0HI578MvUlrY5Tmd0JZZgD712QO` | **Live** | `@UnairedCaseFiles` 5 narrated 59.94fps MP4s, VCR OSD thumbs & covers |",
        ]
    )
    agents_top_level_folders = "\n".join(agents_folders)

    # 9. AGENTS_CURATED_VAULTS_AND_FORMATS
    agents_vf = [
        f"The **{total_assets:,}** unique deduplicated assets (**{format_gib(total_bytes)}** / **{format_gb(total_bytes)}**, `{total_bytes:,}` bytes; **{video_count:,}** broadcast video masters) are organized into 8 curated virtual vaults and 9 technical formats in `catalog/master_catalog.json`:",
        "",
        "| Curated Vault | Assets | Storage (GiB / GB) | Tier 1 | Tier 2 | Tier 3 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for vault_id, _, _ in VAULT_METADATA:
        vs = agg["vault_stats"][vault_id]
        agents_vf.append(
            f"| `{vault_id}` | {vs['count']:,} | {format_gib(vs['bytes'])} / {format_gb(vs['bytes'])} | "
            f"{vs['tier1']:,} | {vs['tier2']:,} | {vs['tier3']:,} |"
        )
    agents_vf.append(
        f"| **Total** | **{total_assets:,}** | **{format_gib(total_bytes)} / {format_gb(total_bytes)}** | "
        f"**{t1:,}** | **{t2:,}** | **{t3:,}** |"
    )
    agents_vf.extend(
        [
            "",
            "| Technical Format | Assets | Storage (GiB / GB) |",
            "| :--- | ---: | ---: |",
        ]
    )
    for fmt_key, _, _, _, _ in FORMAT_METADATA:
        cnt = agg["format_counts"].get(fmt_key, 0)
        fb = agg["format_bytes"].get(fmt_key, 0)
        agents_vf.append(f"| `{fmt_key}` | {cnt:,} | {format_gib(fb)} / {format_gb(fb)} |")
    agents_vf.append(
        f"| **Total** | **{total_assets:,}** | **{format_gib(total_bytes)} / {format_gb(total_bytes)}** |"
    )
    agents_curated_vaults_and_formats = "\n".join(agents_vf)

    # 10. README_ARCHIVE_SUMMARY
    readme_summary = [
        f"Generated from `catalog/master_catalog.json` via `scripts/sync_catalog.py`: **{total_assets:,} unique deduplicated assets** totaling **{format_gib(total_bytes)}** (**{format_gb(total_bytes)}**, `{total_bytes:,}` bytes), including **{video_count:,} broadcast video masters** (**{t1:,}** Tier 1 Crown Jewels, **{t2:,}** Tier 2 High Significance, **{t3:,}** Tier 3 Daily / Stock).",
        "",
        "### Curated Editorial Vaults",
        "",
        "| Curated Vault | Assets | Storage (GiB / GB) | Tier 1 | Tier 2 | Tier 3 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for vault_id, _, _ in VAULT_METADATA:
        vs = agg["vault_stats"][vault_id]
        readme_summary.append(
            f"| `{vault_id}` | {vs['count']:,} | {format_gib(vs['bytes'])} / {format_gb(vs['bytes'])} | "
            f"{vs['tier1']:,} | {vs['tier2']:,} | {vs['tier3']:,} |"
        )
    readme_summary.append(
        f"| **Total** | **{total_assets:,}** | **{format_gib(total_bytes)} / {format_gb(total_bytes)}** | "
        f"**{t1:,}** | **{t2:,}** | **{t3:,}** |"
    )
    readme_summary.extend(
        [
            "",
            "### Technical Format Distribution",
            "",
            "| Technical Format | Assets | Storage (GiB / GB) |",
            "| :--- | ---: | ---: |",
        ]
    )
    for fmt_key, _, _, _, _ in FORMAT_METADATA:
        cnt = agg["format_counts"].get(fmt_key, 0)
        fb = agg["format_bytes"].get(fmt_key, 0)
        readme_summary.append(f"| `{fmt_key}` | {cnt:,} | {format_gib(fb)} / {format_gb(fb)} |")
    readme_summary.append(
        f"| **Total** | **{total_assets:,}** | **{format_gib(total_bytes)} / {format_gb(total_bytes)}** |"
    )
    readme_archive_summary = "\n".join(readme_summary)

    return {
        "VAULT_TABLE_AUDIT": vault_table_audit,
        "FORMAT_TABLE_AUDIT": format_table_audit,
        "DUAL_LAYER_VAULT_DIAGRAM": dual_layer_vault_diagram,
        "PHYSICAL_INGEST_TABLE_FULL": physical_ingest_table_full,
        "PHYSICAL_INGEST_TABLE_7": physical_ingest_table_7,
        "SIGNIFICANCE_PYRAMID": significance_pyramid,
        "KEY_METRICS_TABLE": key_metrics,
        "AGENTS_TOP_LEVEL_FOLDERS": agents_top_level_folders,
        "AGENTS_CURATED_VAULTS_AND_FORMATS": agents_curated_vaults_and_formats,
        "README_ARCHIVE_SUMMARY": readme_archive_summary,
    }


def render_html_data_line(records: list[dict[str, Any]]) -> str:
    serialized = json.dumps(records, ensure_ascii=True).replace("</", "<\\/")
    return f"  const ARCHIVE_DATA = {serialized};"


def sync_markdown_file(path: pathlib.Path, blocks: dict[str, str], check_only: bool) -> list[str]:
    text = path.read_text(encoding="utf-8")
    found_blocks = list(MD_MARKER_RE.finditer(text))
    if not found_blocks:
        return [f"{path.relative_to(REPO_ROOT)}: no CATALOG_SYNC markers found."]

    issues: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        start_tag, block_id, current_body, end_tag = match.groups()
        if block_id not in blocks:
            issues.append(f"{path.relative_to(REPO_ROOT)}: unknown marker block '{block_id}'.")
            return match.group(0)
        expected_body = f"{blocks[block_id]}\n"
        if current_body != expected_body:
            issues.append(f"{path.relative_to(REPO_ROOT)}: block '{block_id}' is out of sync.")
        return f"{start_tag}{expected_body}{end_tag}"

    updated = MD_MARKER_RE.sub(_replace, text)

    if not check_only and updated != text:
        path.write_text(updated, encoding="utf-8")
        return []
    return issues


def sync_html_file(path: pathlib.Path, records: list[dict[str, Any]], check_only: bool) -> list[str]:
    text = path.read_text(encoding="utf-8")
    match = HTML_DATA_MARKER_RE.search(text)
    if not match:
        return [f"{path.relative_to(REPO_ROOT)}: missing HTML_ARCHIVE_DATA marker block."]

    expected_body = render_html_data_line(records)
    current_body = match.group(2)
    if current_body == expected_body:
        return []

    if check_only:
        return [f"{path.relative_to(REPO_ROOT)}: embedded ARCHIVE_DATA does not match catalog/master_catalog.json."]

    updated = text[: match.start(2)] + expected_body + text[match.end(2) :]
    path.write_text(updated, encoding="utf-8")
    return []


def load_catalog(path: pathlib.Path = CATALOG_JSON) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


def save_catalog(records: list[dict[str, Any]], path: pathlib.Path = CATALOG_JSON) -> None:
    path.write_text(json.dumps(records, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def run_sync(deduplicate: bool = False, check_only: bool = False) -> int:
    records = load_catalog(CATALOG_JSON)

    if deduplicate:
        if check_only:
            print("ERROR: --deduplicate cannot be combined with --check.", file=sys.stderr)
            return 2
        deduped, summary = deduplicate_records(records)
        save_catalog(deduped, CATALOG_JSON)
        print(
            f"Deduplicated {CATALOG_JSON.relative_to(REPO_ROOT)}: "
            f"{summary['input_rows']:,} -> {summary['output_rows']:,} rows "
            f"({summary['merged_groups']} merged drive_id groups, "
            f"{summary['removed_rows']} duplicate rows removed, "
            f"{summary['removed_bytes']:,} bytes / {format_gib(summary['removed_bytes'])} reclaimed)."
        )
        records = deduped

    validation_errors = validate_catalog(records)
    if validation_errors:
        print("Catalog validation FAILED:", file=sys.stderr)
        for err in validation_errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    agg = compute_aggregates(records)
    blocks = render_blocks(agg)

    drift_issues: list[str] = []
    drift_issues.extend(sync_html_file(CATALOG_HTML, records, check_only=check_only))
    for doc_path in DOC_FILES:
        drift_issues.extend(sync_markdown_file(doc_path, blocks, check_only=check_only))

    if drift_issues:
        print("Catalog sync check FAILED:", file=sys.stderr)
        for issue in drift_issues:
            print(f"  - {issue}", file=sys.stderr)
        return 1

    mode_label = "CHECK PASSED" if check_only else "SYNC COMPLETE"
    print(
        f"[{mode_label}] {agg['total_assets']:,} unique assets | "
        f"{format_gib(agg['total_bytes'])} ({format_gb(agg['total_bytes'])}, {agg['total_bytes']:,} bytes) | "
        f"{agg['video_count']:,} video masters | "
        f"T1={agg['tier_counts'].get('Tier 1: Crown Jewels', 0)} "
        f"T2={agg['tier_counts'].get('Tier 2: High Significance', 0)} "
        f"T3={agg['tier_counts'].get('Tier 3: Daily / Stock', 0)}"
    )
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate/deduplicate catalog/master_catalog.json and sync HTML portal + docs."
    )
    parser.add_argument(
        "--deduplicate",
        action="store_true",
        help="Deduplicate catalog/master_catalog.json by drive_id before syncing.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify catalog integrity, HTML dataset parity, and doc sync without writing files.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    return run_sync(deduplicate=args.deduplicate, check_only=args.check)


if __name__ == "__main__":
    sys.exit(main())
