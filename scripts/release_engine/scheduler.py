"""
Multi-wave dual-format catalog release scheduler for Deadstock Tapes.

Enforces:
- Balanced per-franchise quotas across B-Roll & Breds, The Tunnel Tape, and The Raw Feed
  in both vertical (<60s) Shorts and horizontal (2:30-5:00) YouTube main-tab compilations.
- Strict priority ordering:
  1. Pre-rendered 60fps Drive masters (02A, 03A, 04A)
  2. Tier 1 Crown Jewel reels (sorted by composite_score desc, rank asc, catalog_id asc)
  3. Tier 2 High Significance reels (sorted by composite_score desc, rank asc, catalog_id asc)
- Wave 2 immediate packaging of 02A, 03A, 04A, BLOOPER1 18:28-21:06 Sprewell vs. Richmond,
  BLOOPER1-3 anchor outtakes, FOX40-0027, FOX40-0002, FOX40-0015, FOX40-0028, and ANNIVERSARY6.
- Automatic Wave 3, Wave 4, ... scheduling from remaining unproduced Tier 1 and Tier 2 reels.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .constants import (
    CHANNEL_DEADSTOCK,
    DEADSTOCK_FRANCHISES,
    DRIVE_DEADSTOCK_FOLDER_ID,
    DRIVE_READY_FOLDER_ID,
    FORMAT_HORIZONTAL,
    FORMAT_SHORT,
    FRANCHISE_BROLL_BREDS,
    FRANCHISE_RAW_FEED,
    FRANCHISE_SUFFIXES,
    FRANCHISE_TUNNEL_TAPE,
    HORIZONTAL_MAX_SEC,
    HORIZONTAL_MIN_SEC,
    MAX_TITLE_CHARS,
    PRE_RENDERED_60FPS_MASTERS,
    PRE_RENDERED_BY_CATALOG_ID,
    STATUS_PRODUCED,
    STATUS_QUEUED,
    STATUS_RESTRICTED,
    STATUS_UNPRODUCED,
    THUMB_HEIGHT,
    THUMB_HOOK_FONT,
    THUMB_HOOK_HEX_DEADSTOCK,
    THUMB_HOOK_SIZE,
    THUMB_HOOK_X,
    THUMB_HOOK_Y,
    THUMB_NATIVE_COLOR,
    THUMB_NATIVE_CONTRAST,
    THUMB_NATIVE_SHARPNESS,
    THUMB_OSD_FONT,
    THUMB_OSD_SIZE,
    THUMB_WIDTH,
)
from .ffmpeg_builder import (
    build_horizontal_compilation_job,
    build_vertical_short_job,
)
from .segments import get_segments_by_id, get_segments_for_catalog_id


def _make_thumb_spec(timecode: str, hook_text: str) -> dict[str, Any]:
    return {
        "width": THUMB_WIDTH,
        "height": THUMB_HEIGHT,
        "contrast": THUMB_NATIVE_CONTRAST,
        "color": THUMB_NATIVE_COLOR,
        "sharpness": THUMB_NATIVE_SHARPNESS,
        "osd_font": THUMB_OSD_FONT,
        "osd_size": THUMB_OSD_SIZE,
        "osd_mode": "PLAY",
        "osd_geometric_play_triangle": True,
        "timecode": timecode,
        "hook_text": hook_text,
        "hook_font": THUMB_HOOK_FONT,
        "hook_size": THUMB_HOOK_SIZE,
        "hook_color_hex": THUMB_HOOK_HEX_DEADSTOCK,
        "hook_x": THUMB_HOOK_X,
        "hook_y": THUMB_HOOK_Y,
        "bottom_right_clear": True,
    }


def _make_compliant_title(prefix: str, franchise: str) -> str:
    suffix = FRANCHISE_SUFFIXES[franchise]
    max_prefix = MAX_TITLE_CHARS - len(suffix) - 1
    clean_prefix = prefix.strip()
    if len(clean_prefix) > max_prefix:
        clean_prefix = clean_prefix[:max_prefix].rstrip(" ,:-")
    return f"{clean_prefix} {suffix}"


def _priority_sort_key(entry: dict[str, Any]) -> tuple[int, float, int, str]:
    """
    Strict priority key:
    0: Pre-rendered 60fps master (02A, 03A, 04A)
    1: Tier 1 Crown Jewel
    2: Tier 2 High Significance
    3: Other
    Followed by composite_score descending, rank ascending, catalog_id ascending.
    """
    cid = entry["catalog_id"]
    tier = str(entry.get("tier", ""))
    if cid in PRE_RENDERED_BY_CATALOG_ID:
        bucket = 0
    elif "Tier 1" in tier:
        bucket = 1
    elif "Tier 2" in tier:
        bucket = 2
    else:
        bucket = 3

    score = float(entry.get("composite_score") or 0.0)
    rank = int(entry.get("rank") or 9999)
    return (bucket, -score, rank, cid)


def _master_segment(master_code: str, start_sec: float, end_sec: float, desc: str) -> dict[str, Any]:
    m = PRE_RENDERED_60FPS_MASTERS[master_code]
    return {
        "segment_id": f"SEG_MASTER_{master_code}_{int(start_sec)}_{int(end_sec)}",
        "catalog_id": m["catalog_id"],
        "master_code": master_code,
        "use_pre_rendered_master": True,
        "pre_deinterlaced": True,
        "master_drive_id": m["master_drive_id"],
        "master_filename": m["master_filename"],
        "drive_id": m["source_drive_id"],
        "drive_name": m["source_drive_name"],
        "start_sec": float(start_sec),
        "end_sec": float(end_sec),
        "duration_sec": round(float(end_sec) - float(start_sec), 2),
        "description": desc,
        "is_blooper": False,
    }


def _reel_segment(
    entry: dict[str, Any],
    start_sec: float,
    end_sec: float,
    desc: str,
    is_blooper: bool = False,
) -> dict[str, Any]:
    return {
        "segment_id": f"SEG_{entry['catalog_id']}_{int(start_sec)}_{int(end_sec)}",
        "catalog_id": entry["catalog_id"],
        "drive_id": entry["drive_id"],
        "drive_name": entry["drive_name"],
        "start_sec": float(start_sec),
        "end_sec": float(end_sec),
        "duration_sec": round(float(end_sec) - float(start_sec), 2),
        "description": desc,
        "pre_deinterlaced": False,
        "is_blooper": is_blooper,
    }


def _generate_wave2_plan(
    ledger: dict[str, Any],
    segment_index: dict[str, Any],
) -> dict[str, Any]:
    """
    Packages Wave 2 immediately with:
    - 02A, 03A, 04A pre-rendered 60fps masters
    - BLOOPER1.mov Sprewell vs. Richmond (18:28-21:06)
    - BLOOPER1-3 anchor outtakes (15-45s clean cuts)
    - FOX40-0027 (Kings Coaching Legends 2vuy)
    - FOX40-0002, FOX40-0015, FOX40-0028 (Tier 1 NBA/Kings/Iverson reels)
    - ANNIVERSARY6 (FOX40-0042, 1980s 49ers & Joe Montana)

    Balanced 1:1:1 across all three franchises:
    - 3 vertical Shorts per franchise (9 Shorts total, each <60s)
    - 1 horizontal compilation per franchise (3 horizontal compilations, each 2:30-5:00)
    """
    entries = ledger["entries"]
    segs = get_segments_by_id(segment_index)

    deliverables: list[dict[str, Any]] = []

    # ==================== FRANCHISE 1: B-ROLL & BREDS (3 Shorts + 1 Horizontal) ====================
    deliverables.append(
        build_vertical_short_job(
            deliverable_id="W2_S01",
            title=_make_compliant_title("2004 Kings Bibby Throwbacks", FRANCHISE_BROLL_BREDS),
            franchise=FRANCHISE_BROLL_BREDS,
            segments=[
                _master_segment("02A", 0.0, 28.0, "02A 2004 Kings Bibby powder-blue Royals vs. Pistons"),
                _reel_segment(entries["FOX40-0002"], 5.0, 25.0, "FOX40-0002 Kings vs. Pistons Reel 2 highlights"),
            ],
            output_filename="W2_S01_2004_Kings_Bibby_Throwbacks_9x16_5994fps.mp4",
            thumbnail_spec=_make_thumb_spec("TC 03:01:05:02", "POWDER BLUE"),
        )
    )
    deliverables.append(
        build_vertical_short_job(
            deliverable_id="W2_S02",
            title=_make_compliant_title("2005 Kings Retro Warmups", FRANCHISE_BROLL_BREDS),
            franchise=FRANCHISE_BROLL_BREDS,
            segments=[
                _reel_segment(entries["FOX40-0028"], 4.0, 46.0, "FOX40-0028 Kings powder-blue shooting shirt warmups"),
            ],
            output_filename="W2_S02_2005_Kings_Retro_Warmups_9x16_5994fps.mp4",
            thumbnail_spec=_make_thumb_spec("TC 03:01:05:28", "RETRO WARMUPS"),
        )
    )
    deliverables.append(
        build_vertical_short_job(
            deliverable_id="W2_S03",
            title=_make_compliant_title("2005 Iverson vs Kings Hoops", FRANCHISE_BROLL_BREDS),
            franchise=FRANCHISE_BROLL_BREDS,
            segments=[
                _reel_segment(entries["FOX40-0015"], 6.0, 50.0, "FOX40-0015 Iverson & Kings first-half courtside"),
            ],
            output_filename="W2_S03_2005_Iverson_vs_Kings_Hoops_9x16_5994fps.mp4",
            thumbnail_spec=_make_thumb_spec("TC 03:01:05:15", "AI CROSSOVER"),
        )
    )
    deliverables.append(
        build_horizontal_compilation_job(
            deliverable_id="W2_H01",
            title=_make_compliant_title("2005 Kings Throwbacks & AI", FRANCHISE_BROLL_BREDS),
            franchise=FRANCHISE_BROLL_BREDS,
            segments=[
                _master_segment("02A", 0.0, 55.0, "02A Full 60fps master: Kings Bibby vs. Pistons"),
                _reel_segment(entries["FOX40-0002"], 0.0, 55.0, "FOX40-0002 Kings vs. Pistons Reel 2 uncut"),
                _reel_segment(entries["FOX40-0028"], 0.0, 50.0, "FOX40-0028 Powder-blue pre-game warmups"),
                _reel_segment(entries["FOX40-0015"], 0.0, 50.0, "FOX40-0015 Iverson & Kings first-half reel"),
            ],  # 210s (3:30)
            output_filename="W2_H01_2005_Kings_Throwbacks_and_Iverson_16x9_5994fps.mp4",
            thumbnail_spec=_make_thumb_spec("TC 03:01:05:00", "2005 VAULT"),
        )
    )

    # ==================== FRANCHISE 2: THE TUNNEL TAPE (3 Shorts + 1 Horizontal) ====================
    deliverables.append(
        build_vertical_short_job(
            deliverable_id="W2_S04",
            title=_make_compliant_title("Allen Iverson Tunnel Walk", FRANCHISE_TUNNEL_TAPE),
            franchise=FRANCHISE_TUNNEL_TAPE,
            segments=[
                _master_segment("03A", 4.0, 52.0, "03A Allen Iverson 76ers tunnel & warmups 60fps master"),
            ],
            output_filename="W2_S04_Allen_Iverson_76ers_Tunnel_9x16_5994fps.mp4",
            thumbnail_spec=_make_thumb_spec("TC 03:01:05:03", "AI TUNNEL"),
        )
    )
    deliverables.append(
        build_vertical_short_job(
            deliverable_id="W2_S05",
            title=_make_compliant_title("Kings Legends Motta & Peja", FRANCHISE_TUNNEL_TAPE),
            franchise=FRANCHISE_TUNNEL_TAPE,
            segments=[
                segs["SEG_KINGS_MOTTA_TISDALE"],  # 45s from FOX40-0027
            ],
            output_filename="W2_S05_Kings_Coaching_Legends_Motta_Peja_9x16_5994fps.mp4",
            thumbnail_spec=_make_thumb_spec("TC 11:14:91:27", "ARCO LEGENDS"),
        )
    )
    deliverables.append(
        build_vertical_short_job(
            deliverable_id="W2_S06",
            title=_make_compliant_title("1980s 49ers Joe Montana Raw", FRANCHISE_TUNNEL_TAPE),
            franchise=FRANCHISE_TUNNEL_TAPE,
            segments=[
                segs["SEG_ANN6_49ERS_MONTANA"],  # 45s from FOX40-0042 ANNIVERSARY6
            ],
            output_filename="W2_S06_1980s_49ers_Joe_Montana_Locker_9x16_5994fps.mp4",
            thumbnail_spec=_make_thumb_spec("TC 10:22:86:16", "1986 49ERS"),
        )
    )
    deliverables.append(
        build_horizontal_compilation_job(
            deliverable_id="W2_H02",
            title=_make_compliant_title("Iverson, Motta & 80s 49ers", FRANCHISE_TUNNEL_TAPE),
            franchise=FRANCHISE_TUNNEL_TAPE,
            segments=[
                _master_segment("03A", 0.0, 75.0, "03A Full 60fps master: Allen Iverson 76ers"),
                segs["SEG_KINGS_MOTTA_TISDALE"],  # 45s
                segs["SEG_KINGS_ADELMAN_PEJA"],   # 45s
                segs["SEG_ANN6_49ERS_MONTANA"],   # 45s
                segs["SEG_ANN6_MLB_HOF"],         # 45s
            ],  # 255s (4:15)
            output_filename="W2_H02_Iverson_Motta_and_1980s_49ers_16x9_5994fps.mp4",
            thumbnail_spec=_make_thumb_spec("TC 11:14:89:16", "TUNNEL VAULT"),
        )
    )

    # ==================== FRANCHISE 3: THE RAW FEED (3 Shorts + 1 Horizontal) ====================
    deliverables.append(
        build_vertical_short_job(
            deliverable_id="W2_S07",
            title=_make_compliant_title("Steve Mariucci Uncut 49ers", FRANCHISE_RAW_FEED),
            franchise=FRANCHISE_RAW_FEED,
            segments=[
                _master_segment("04A", 6.0, 52.0, "04A 1990s Steve Mariucci 49ers press conference 60fps master"),
            ],
            output_filename="W2_S07_Steve_Mariucci_49ers_Raw_9x16_5994fps.mp4",
            thumbnail_spec=_make_thumb_spec("TC 09:18:98:04", "OFF CAMERA"),
        )
    )
    deliverables.append(
        build_vertical_short_job(
            deliverable_id="W2_S08",
            title=_make_compliant_title("Sprewell vs Richmond 90s NBA", FRANCHISE_RAW_FEED),
            franchise=FRANCHISE_RAW_FEED,
            segments=[
                segs["SEG_BLP1_NBA_SHORT"],  # 45s from BLOOPER1 18:28-19:13
            ],
            output_filename="W2_S08_Sprewell_vs_Richmond_1990s_NBA_9x16_5994fps.mp4",
            thumbnail_spec=_make_thumb_spec("TC 18:28:95:15", "HIDDEN TAPE"),
        )
    )
    deliverables.append(
        build_vertical_short_job(
            deliverable_id="W2_S09",
            title=_make_compliant_title("1990s Anchor Live Bloopers", FRANCHISE_RAW_FEED),
            franchise=FRANCHISE_RAW_FEED,
            segments=[
                segs["SEG_BLP1_OUTTAKE_01"],  # 35s clean blooper outtake (<=45s)
            ],
            output_filename="W2_S09_1990s_Newsroom_Anchor_Bloopers_9x16_5994fps.mp4",
            thumbnail_spec=_make_thumb_spec("TC 10:02:94:01", "LIVE BLOOPER"),
        )
    )
    deliverables.append(
        build_horizontal_compilation_job(
            deliverable_id="W2_H03",
            title=_make_compliant_title("90s Raw Feeds & Bloopers", FRANCHISE_RAW_FEED),
            franchise=FRANCHISE_RAW_FEED,
            segments=[
                segs["SEG_BLP1_NBA_FULL"],      # 158s (18:28-21:06 Sprewell vs. Richmond)
                _master_segment("04A", 0.0, 42.0, "04A Steve Mariucci off-camera banter"),
                segs["SEG_BLP2_SET_COLLAPSE"],  # 35s from BLOOPER2
                segs["SEG_BLP3_DINOSAUR"],      # 30s from BLOOPER3
                segs["SEG_BLP1_OUTTAKE_02"],    # 30s from BLOOPER1
            ],  # 295s (4:55)
            output_filename="W2_H03_1990s_Sprewell_Mariucci_Bloopers_16x9_5994fps.mp4",
            thumbnail_spec=_make_thumb_spec("TC 18:28:95:00", "RAW FEED 90s"),
        )
    )

    return {
        "schema_version": "1.0.0",
        "wave": 2,
        "channel": CHANNEL_DEADSTOCK,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "staging": {
            "drive_ready_folder_id": DRIVE_READY_FOLDER_ID,
            "drive_deadstock_folder_id": DRIVE_DEADSTOCK_FOLDER_ID,
            "automated_platform_upload": False,
        },
        "quotas": {
            "shorts_per_franchise": 3,
            "horizontal_per_franchise": 1,
            "franchises": list(DEADSTOCK_FRANCHISES),
        },
        "deliverables": deliverables,
    }


def _build_short_segments_for_entry(
    entry: dict[str, Any],
    segment_index: dict[str, Any],
) -> list[dict[str, Any]]:
    cid = entry["catalog_id"]
    indexed = get_segments_for_catalog_id(segment_index, cid, format_type=FORMAT_SHORT)
    if indexed:
        return [indexed[0]]
    if cid in PRE_RENDERED_BY_CATALOG_ID:
        m = PRE_RENDERED_BY_CATALOG_ID[cid]
        return [_master_segment(m["master_code"], 0.0, 45.0, m["editorial_summary"])]
    return [_reel_segment(entry, 0.0, 42.0, entry.get("title", cid))]


def _build_horizontal_segments_for_entries(
    selected_entries: list[dict[str, Any]],
    segment_index: dict[str, Any],
) -> list[dict[str, Any]]:
    """
    Stitches clean segments from selected reels into a 2:30-5:00 (150-300s) compilation.
    """
    clips: list[dict[str, Any]] = []
    total = 0.0
    target_min = HORIZONTAL_MIN_SEC
    target_max = HORIZONTAL_MAX_SEC

    # Pass 1: use curated segment index entries first
    for entry in selected_entries:
        cid = entry["catalog_id"]
        indexed = get_segments_for_catalog_id(segment_index, cid, format_type=FORMAT_HORIZONTAL)
        if indexed:
            for seg in indexed:
                if total + seg["duration_sec"] <= target_max:
                    clips.append(seg)
                    total += seg["duration_sec"]
        else:
            clip_dur = 45.0
            if total + clip_dur <= target_max:
                clips.append(_reel_segment(entry, 0.0, clip_dur, entry.get("title", cid)))
                total += clip_dur

    # Pass 2: if total < 150s, pull additional clean windows from the selected reels
    offset_step = 48.0
    pass_idx = 1
    while total < target_min and selected_entries and pass_idx <= 4:
        for entry in selected_entries:
            if total >= target_min:
                break
            start = pass_idx * offset_step
            clip_dur = min(45.0, target_max - total)
            if clip_dur < 15.0:
                break
            clips.append(_reel_segment(entry, start, start + clip_dur, f"{entry.get('title', entry['catalog_id'])} (Part {pass_idx + 1})"))
            total += clip_dur
        pass_idx += 1

    return clips


def _short_label_from_entry(entry: dict[str, Any]) -> str:
    title = entry.get("title", entry["catalog_id"])
    # Condense into a clean front-loaded subject
    for prefix in (
        "FOX 40 50th Anniversary Vault ",
        "FOX 40 Political Anchor Career Retrospective: ",
        "FOX 40 Investigative Reporter Retrospective: ",
        "FOX 40 Meteorologist Retrospective: ",
        "FOX 40 Anchor Career Retrospective: ",
        "KTXL FOX 40 ",
    ):
        if title.startswith(prefix):
            title = title[len(prefix):]
    if ":" in title:
        title = title.split(":", 1)[0].strip()
    return title[:28].strip()


def generate_wave_plan(
    wave_number: int,
    ledger: dict[str, Any],
    segment_index: dict[str, Any],
    shorts_per_franchise: int = 2,
) -> dict[str, Any]:
    """
    Generates a balanced dual-format release plan for the requested wave number.
    - Wave 2 uses the curated Wave 2 package (Requirement 6).
    - Wave 3+ automatically pulls the next highest-ranked unproduced Tier 1 and Tier 2
      Deadstock reels across all three franchises in strict priority order.
    """
    if wave_number == 2:
        return _generate_wave2_plan(ledger, segment_index)

    entries = ledger.get("entries", {})
    candidates = [
        e for e in entries.values()
        if e.get("deadstock_eligible", False)
        and e.get("status") in (STATUS_UNPRODUCED, STATUS_QUEUED)
        and ("Tier 1" in str(e.get("tier", "")) or "Tier 2" in str(e.get("tier", "")) or e["catalog_id"] in PRE_RENDERED_BY_CATALOG_ID)
    ]
    candidates.sort(key=_priority_sort_key)

    # Group candidates by target franchise, then backfill any under-stocked franchise from highest-ranked remaining
    by_franchise: dict[str, list[dict[str, Any]]] = {f: [] for f in DEADSTOCK_FRANCHISES}
    for e in candidates:
        f = e.get("target_franchise", FRANCHISE_RAW_FEED)
        if f not in by_franchise:
            f = FRANCHISE_RAW_FEED
        by_franchise[f].append(e)

    selected_by_franchise: dict[str, list[dict[str, Any]]] = {f: [] for f in DEADSTOCK_FRANCHISES}
    used_ids: set[str] = set()

    # First pass: take natural franchise matches up to shorts_per_franchise
    for f in DEADSTOCK_FRANCHISES:
        for e in by_franchise[f]:
            if len(selected_by_franchise[f]) >= shorts_per_franchise:
                break
            if e["catalog_id"] not in used_ids:
                selected_by_franchise[f].append(e)
                used_ids.add(e["catalog_id"])

    # Second pass: ensure every franchise meets quota if unproduced Tier 1/2 reels remain
    remaining = [e for e in candidates if e["catalog_id"] not in used_ids]
    for f in DEADSTOCK_FRANCHISES:
        while len(selected_by_franchise[f]) < shorts_per_franchise and remaining:
            nxt = remaining.pop(0)
            selected_by_franchise[f].append(nxt)
            used_ids.add(nxt["catalog_id"])

    deliverables: list[dict[str, Any]] = []
    short_idx = 1
    horiz_idx = 1

    for f_idx, franchise in enumerate(DEADSTOCK_FRANCHISES, 1):
        f_entries = selected_by_franchise[franchise]
        if not f_entries:
            continue

        # Vertical Shorts (<60s)
        for entry in f_entries:
            did = f"W{wave_number}_S{short_idx:02d}"
            label = _short_label_from_entry(entry)
            segs = _build_short_segments_for_entry(entry, segment_index)
            deliverables.append(
                build_vertical_short_job(
                    deliverable_id=did,
                    title=_make_compliant_title(label, franchise),
                    franchise=franchise,
                    segments=segs,
                    output_filename=f"{did}_{entry['catalog_id']}_9x16_5994fps.mp4",
                    thumbnail_spec=_make_thumb_spec(f"TC 0{wave_number}:{short_idx:02d}:95:00", f"VAULT W{wave_number}"),
                )
            )
            short_idx += 1

        # Horizontal Compilation (2:30-5:00)
        hdid = f"W{wave_number}_H{horiz_idx:02d}"
        h_segs = _build_horizontal_segments_for_entries(f_entries, segment_index)
        h_prefix = f"Wave {wave_number} {franchise.split()[0]} Archive"
        if franchise == FRANCHISE_BROLL_BREDS:
            h_prefix = f"Wave {wave_number} Hoops & Throwbacks"
        elif franchise == FRANCHISE_TUNNEL_TAPE:
            h_prefix = f"Wave {wave_number} Locker & Sideline"
        elif franchise == FRANCHISE_RAW_FEED:
            h_prefix = f"Wave {wave_number} Retro TV & Control"

        deliverables.append(
            build_horizontal_compilation_job(
                deliverable_id=hdid,
                title=_make_compliant_title(h_prefix, franchise),
                franchise=franchise,
                segments=h_segs,
                output_filename=f"{hdid}_Wave{wave_number}_Franchise{f_idx}_16x9_5994fps.mp4",
                thumbnail_spec=_make_thumb_spec(f"TC 0{wave_number}:00:95:0{f_idx}", f"WAVE {wave_number} TAPE"),
            )
        )
        horiz_idx += 1

    return {
        "schema_version": "1.0.0",
        "wave": wave_number,
        "channel": CHANNEL_DEADSTOCK,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "staging": {
            "drive_ready_folder_id": DRIVE_READY_FOLDER_ID,
            "drive_deadstock_folder_id": DRIVE_DEADSTOCK_FOLDER_ID,
            "automated_platform_upload": False,
        },
        "quotas": {
            "shorts_per_franchise": shorts_per_franchise,
            "horizontal_per_franchise": 1,
            "franchises": list(DEADSTOCK_FRANCHISES),
        },
        "deliverables": deliverables,
    }


def queue_wave_in_ledger(ledger: dict[str, Any], wave_plan: dict[str, Any]) -> dict[str, Any]:
    """Marks unproduced reels referenced in wave_plan as QUEUED in the ledger."""
    wave_num = int(wave_plan["wave"])
    entries = ledger.get("entries", {})
    for job in wave_plan.get("deliverables", []):
        for seg in job.get("segments", []):
            cid = seg["catalog_id"]
            entry = entries.get(cid)
            if entry and entry["status"] == STATUS_UNPRODUCED:
                entry["status"] = STATUS_QUEUED
                entry["wave_assigned"] = wave_num
    return ledger
