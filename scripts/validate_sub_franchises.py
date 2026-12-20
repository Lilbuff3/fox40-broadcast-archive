"""
Validation script for Retro TV (Channel 40 Retro) and Civic History (Civic Files)
sub-franchise mapping, Wave 2 scheduling, and documentation compliance.
"""

import json
import pathlib
import re
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent

VAULT_04 = "Vault_04_California_and_National_Politics"
VAULT_05 = "Vault_05_Station_History_Bloopers_and_Retro_TV"
TIER_2 = "Tier 2: High Significance"

EXPECTED_V4_NARRATIVE = {
    "FOX40-0033",
    "FOX40-0034",
    "FOX40-0036",
    "FOX40-0037",
    "FOX40-0038",
    "FOX40-0050",
    "FOX40-0052",
    "FOX40-0053",
}
EXPECTED_V4_BROLL_SCREENER = {f"FOX40-{i:04d}" for i in range(67, 70)} | {
    f"FOX40-{i:04d}" for i in range(71, 91)
}
EXPECTED_V5_DEDICATED = {
    "FOX40-0039",
    "FOX40-0040",
    "FOX40-0041",
    "FOX40-0042",
    "FOX40-0043",
    "FOX40-0044",
    "FOX40-0046",
    "FOX40-0048",
}
EXPECTED_V5_ANCHOR = {f"FOX40-{i:04d}" for i in range(56, 67)} | {
    f"FOX40-{i:04d}" for i in range(94, 98)
}


def validate_catalog() -> list[str]:
    errors: list[str] = []
    catalog_path = REPO_ROOT / "catalog" / "master_catalog.json"
    data = json.loads(catalog_path.read_text(encoding="utf-8"))

    if len(data) != 1981:
        errors.append(f"Expected 1981 total catalog items, found {len(data)}")
    t1 = sum(1 for x in data if x.get("tier") == "Tier 1: Crown Jewels")
    t2 = sum(1 for x in data if x.get("tier") == TIER_2)
    t3 = sum(1 for x in data if x.get("tier") == "Tier 3: Daily / Stock")
    if (t1, t2, t3) != (30, 69, 1882):
        errors.append(f"Unexpected tier counts: T1={t1}, T2={t2}, T3={t3}")

    v4_t2 = [x for x in data if x.get("curated_vault") == VAULT_04 and x.get("tier") == TIER_2]
    v5_t2 = [x for x in data if x.get("curated_vault") == VAULT_05 and x.get("tier") == TIER_2]

    if len(v4_t2) != 31:
        errors.append(f"Expected 31 Tier 2 reels in {VAULT_04}, found {len(v4_t2)}")
    if len(v5_t2) != 23:
        errors.append(f"Expected 23 Tier 2 reels in {VAULT_05}, found {len(v5_t2)}")

    for item in v4_t2:
        cid = item["id"]
        for field in ("target_channel", "target_franchise", "distribution_role"):
            val = item.get(field)
            if not isinstance(val, str) or not val.strip():
                errors.append(f"{cid} missing non-empty '{field}'")
        if item.get("target_channel") != "Unaired Case Files":
            errors.append(f"{cid} expected target_channel='Unaired Case Files', got {item.get('target_channel')!r}")
        if item.get("target_franchise") != "Civic Files":
            errors.append(f"{cid} expected target_franchise='Civic Files', got {item.get('target_franchise')!r}")
        if cid in EXPECTED_V4_NARRATIVE:
            if item.get("distribution_role") != "Wave 2 Narrative Episode":
                errors.append(f"{cid} expected narrative distribution_role, got {item.get('distribution_role')!r}")
        elif cid in EXPECTED_V4_BROLL_SCREENER:
            if item.get("distribution_role") != "B-Roll & B2B Screener":
                errors.append(f"{cid} expected B-Roll & B2B Screener role, got {item.get('distribution_role')!r}")
        else:
            errors.append(f"Unclassified {VAULT_04} Tier 2 reel: {cid}")

    for item in v5_t2:
        cid = item["id"]
        for field in ("target_channel", "target_franchise", "distribution_role"):
            val = item.get(field)
            if not isinstance(val, str) or not val.strip():
                errors.append(f"{cid} missing non-empty '{field}'")
        if item.get("target_channel") != "Deadstock Tapes":
            errors.append(f"{cid} expected target_channel='Deadstock Tapes', got {item.get('target_channel')!r}")
        if item.get("target_franchise") != "Channel 40 Retro":
            errors.append(f"{cid} expected target_franchise='Channel 40 Retro', got {item.get('target_franchise')!r}")
        if cid in EXPECTED_V5_DEDICATED:
            if item.get("distribution_role") != "Wave 2 Narrative Episode":
                errors.append(f"{cid} expected narrative distribution_role, got {item.get('distribution_role')!r}")
        elif cid in EXPECTED_V5_ANCHOR:
            if item.get("distribution_role") != "Station-History Segment Source":
                errors.append(f"{cid} expected Station-History Segment Source role, got {item.get('distribution_role')!r}")
        else:
            errors.append(f"Unclassified {VAULT_05} Tier 2 reel: {cid}")

    return errors


def validate_docs() -> list[str]:
    errors: list[str] = []

    for rel in ("AGENTS.md", "docs/03_channel_branding_and_thumbnail_system.md"):
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        for required in ("| Channel 40 Retro", "| Civic Files", "Deadstock Tapes", "Unaired Case Files"):
            if required not in text:
                errors.append(f"{rel} missing required reference: {required!r}")

    audit_text = (REPO_ROOT / "docs" / "00_archive_state_and_catalog_audit.md").read_text(encoding="utf-8")
    wave2_section = audit_text.split("## 6. Queued Pipeline Assets for Wave 2 Production", 1)[-1].split(
        "## 7. Technical Verification", 1
    )[0]

    retro_titles = re.findall(r"\*\*Front-Loaded Title\*\*:\s*`([^`]+\| Channel 40 Retro)`", wave2_section)
    civic_titles = re.findall(r"\*\*Front-Loaded Title\*\*:\s*`([^`]+\| Civic Files)`", wave2_section)

    if len(retro_titles) < 4:
        errors.append(f"Expected >= 4 Channel 40 Retro Wave 2 episodes, found {len(retro_titles)}")
    if len(civic_titles) < 4:
        errors.append(f"Expected >= 4 Civic Files Wave 2 episodes, found {len(civic_titles)}")

    for title in retro_titles + civic_titles:
        if len(title) >= 52:
            errors.append(f"Wave 2 title exceeds <52 character limit ({len(title)} chars): {title!r}")

    for rank in (14, 16, 17, 18, 20, 21, 22, 23):
        if f"Rank {rank}" not in wave2_section:
            errors.append(f"Wave 2 schedule missing Rank {rank}")

    dist_text = (REPO_ROOT / "docs" / "07_platform_distribution_evaluation.md").read_text(encoding="utf-8")
    pillar4_line = next((ln for ln in dist_text.splitlines() if "Pillar 4:" in ln), "")
    if not pillar4_line:
        errors.append("docs/07_platform_distribution_evaluation.md missing Pillar 4 row")
    else:
        for required in ("Channel 40 Retro", "Civic Files", "Reddit", "Internet Archive"):
            if required not in pillar4_line:
                errors.append(f"Pillar 4 row missing required reference: {required!r}")

    return errors


def main() -> int:
    errors = validate_catalog() + validate_docs()
    if errors:
        print("SUB-FRANCHISE VALIDATION FAILED:")
        for err in errors:
            print(f"  - {err}")
        return 1

    print(
        "Sub-franchise validation passed: 31/31 Vault_04 Tier 2 reels (8 narrative + 23 B-roll/B2B screener) "
        "and 23/23 Vault_05 Tier 2 reels (8 dedicated retro TV + 15 anchor retrospectives) mapped; "
        "Wave 2 schedule, <52-char titles, branding docs, and Pillar 4 routing verified."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
