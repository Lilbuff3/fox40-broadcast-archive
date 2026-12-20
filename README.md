# FOX40 Broadcast Archive (`@DeadstockTapes` & `@UnairedCaseFiles`)

Complete cataloging, `59.94 fps` optical restoration (`bwdif`), narration, VCR OSD thumbnail generation, and multi-channel publishing repository for the **FOX40 Broadcast Archive** (`1,822` unique deduplicated broadcast assets totaling `447.78 GiB` / `480.80 GB`, including `30` Tier 1 Crown Jewels and `69` Tier 2 High Significance historical, sports, true-crime, and California wildfire master reels).

---

## Archive Inventory Summary

<!-- CATALOG_SYNC:START:README_ARCHIVE_SUMMARY -->
Generated from `catalog/master_catalog.json` via `scripts/sync_catalog.py`: **1,822 unique deduplicated assets** totaling **447.78 GiB** (**480.80 GB**, `480,801,428,756` bytes), including **1,383 broadcast video masters** (**30** Tier 1 Crown Jewels, **69** Tier 2 High Significance, **1,723** Tier 3 Daily / Stock).

### Curated Editorial Vaults

| Curated Vault | Assets | Storage (GiB / GB) | Tier 1 | Tier 2 | Tier 3 |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `Vault_00_Production_Elements_and_Projects` | 373 | 0.44 GiB / 0.47 GB | 0 | 0 | 373 |
| `Vault_01_True_Crime_Investigative` | 57 | 40.79 GiB / 43.80 GB | 12 | 8 | 37 |
| `Vault_02_Sports_Legends_and_Nostalgia` | 101 | 27.23 GiB / 29.23 GB | 8 | 4 | 89 |
| `Vault_03_Historic_Disasters_and_Environment` | 47 | 28.13 GiB / 30.20 GB | 7 | 2 | 38 |
| `Vault_04_California_and_National_Politics` | 69 | 31.39 GiB / 33.70 GB | 0 | 31 | 38 |
| `Vault_05_Station_History_Bloopers_and_Retro_TV` | 45 | 48.63 GiB / 52.21 GB | 3 | 23 | 19 |
| `Vault_06_Scenic_Stock_and_B_Roll` | 78 | 6.64 GiB / 7.13 GB | 0 | 1 | 77 |
| `Vault_07_Daily_Broadcast_News_Archive` | 1,052 | 264.54 GiB / 284.04 GB | 0 | 0 | 1,052 |
| **Total** | **1,822** | **447.78 GiB / 480.80 GB** | **30** | **69** | **1,723** |

### Technical Format Distribution

| Technical Format | Assets | Storage (GiB / GB) |
| :--- | ---: | ---: |
| `1080i Broadcast` | 1,293 | 324.24 GiB / 348.15 GB |
| `Broadcast Graphic` | 278 | 0.32 GiB / 0.34 GB |
| `Apple ProRes 422` | 75 | 90.80 GiB / 97.50 GB |
| `Project File` | 68 | 0.01 GiB / 0.01 GB |
| `High-Res Photo` | 63 | 0.81 GiB / 0.87 GB |
| `Audio 48kHz` | 25 | 2.23 GiB / 2.39 GB |
| `Uncompressed 8-bit YUV` | 8 | 15.90 GiB / 17.07 GB |
| `4K Drone` | 7 | 13.40 GiB / 14.38 GB |
| `Document` | 5 | 0.08 GiB / 0.09 GB |
| **Total** | **1,822** | **447.78 GiB / 480.80 GB** |
<!-- CATALOG_SYNC:END:README_ARCHIVE_SUMMARY -->

---

## Repository Structure

```text
fox40-broadcast-archive/
├── AGENTS.md                  # Canonical project rules, Drive IDs & pipeline architecture
├── CLAUDE.md                  # @AGENTS.md pointer for Claude Code
├── catalog/
│   ├── MASTER_CATALOG.html    # Interactive searchable HTML archive catalog
│   ├── master_catalog.json    # Single-source machine-readable metadata for 1,822 unique assets
│   ├── vault_75_audit_results.json
│   └── launch_wave1_manifest.json
├── docs/
│   ├── 01_archive_structure_and_drive_ids.md
│   ├── 02_complete_103_vault_visual_audit.md
│   ├── 03_channel_branding_and_thumbnail_system.md
│   ├── 04_footage_utilization_and_monetization_plan.md
│   ├── 05_launch_wave1_posting_pack.md
│   ├── 06_wave1_scripts_and_b2b_pitches.md
│   ├── 07_platform_distribution_evaluation.md
│   └── 08_vault_significance_ranking.md
├── assets/
│   ├── branding/              # 1-Word Deadstock Tapes crest avatars, Unaired Case Files logos & banners
│   ├── mockups/               # Full YouTube Channel Page Mockups & 60-frame candidate contact sheets
│   └── thumbnails/
│       ├── deadstock_tapes/   # MTV_01..05 VCR OSD 1280x720 YouTube thumbs & 1080x1920 vertical covers
│       └── unaired_case_files/# UCF_01..05 VCR OSD 1280x720 YouTube thumbs & 1080x1920 vertical covers
└── scripts/
    ├── audit_all_74_vault_reels.py
    ├── inspect_bloopers_and_fire.py
    ├── build_launch_wave1_videos.py
    ├── build_modern_2026_logos.py
    ├── rebuild_best_practice_thumbs_and_pages.py
    ├── build_distribution_pack.py
    └── sync_catalog.py
```

---

## Quick Start

1. **Read Project Rules & Drive IDs:** See [`AGENTS.md`](AGENTS.md) and [`docs/03_channel_branding_and_thumbnail_system.md`](docs/03_channel_branding_and_thumbnail_system.md).
2. **Browse the Visual Mockups:**
   * [`assets/mockups/YouTube_Page_Mockup_DeadstockTapes.png`](assets/mockups/YouTube_Page_Mockup_DeadstockTapes.png)
   * [`assets/mockups/YouTube_Page_Mockup_UnairedCaseFiles.png`](assets/mockups/YouTube_Page_Mockup_UnairedCaseFiles.png)
3. **Rebuild Thumbnails & Channel Page Mockups:**
   ```powershell
   & "C:\Program Files\Python312\python.exe" .\scripts\rebuild_best_practice_thumbs_and_pages.py
   ```
4. **Render / Re-build Launch Wave Videos (`59.94 fps`):**
   ```powershell
   & "C:\Program Files\Python312\python.exe" .\scripts\build_launch_wave1_videos.py
   ```
5. **Sync Catalog Portal & Documentation Counts (and Verify Parity):**
   ```powershell
   & "C:\Program Files\Python312\python.exe" .\scripts\sync_catalog.py
   & "C:\Program Files\Python312\python.exe" .\scripts\sync_catalog.py --check
   ```
