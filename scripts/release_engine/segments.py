"""
Curated timestamp segment index for long Deadstock Tapes reels:
- BLOOPER1-3 (FOX40-0026, FOX40-0024, FOX40-0025), including 18:28-21:06 Sprewell vs. Richmond
- FOX40-0027 (Kings Coaching Legends 2vuy)
- ANNIVERSARY2-7 (FOX40-0039 through FOX40-0044)
- OLD PROMOS.mov (FOX40-0048)
- FOX KIDS CLUB.mov (FOX40-0046)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .constants import (
    FORMAT_HORIZONTAL,
    FORMAT_SHORT,
    FRANCHISE_RAW_FEED,
    FRANCHISE_TUNNEL_TAPE,
    SEGMENT_INDEX_PATH,
)


def _fmt_tc(sec: float) -> str:
    total = int(round(sec))
    mins, secs = divmod(total, 60)
    return f"{mins:02d}:{secs:02d}"


def _seg(
    segment_id: str,
    catalog_id: str,
    drive_id: str,
    drive_name: str,
    start_sec: float,
    end_sec: float,
    franchise: str,
    description: str,
    *,
    is_blooper: bool = False,
    allowed_formats: list[str] | None = None,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "segment_id": segment_id,
        "catalog_id": catalog_id,
        "drive_id": drive_id,
        "drive_name": drive_name,
        "start_sec": float(start_sec),
        "end_sec": float(end_sec),
        "duration_sec": round(float(end_sec) - float(start_sec), 2),
        "timecode_start": _fmt_tc(start_sec),
        "timecode_end": _fmt_tc(end_sec),
        "franchise": franchise,
        "description": description,
        "is_blooper": is_blooper,
        "clean": True,
        "allowed_formats": allowed_formats or [FORMAT_SHORT, FORMAT_HORIZONTAL],
        "tags": tags or [],
    }


def build_default_segment_index() -> dict[str, Any]:
    """
    Returns the canonical curated timestamp segment index covering all long reels
    so clean 15-45s clips feed both Shorts and 2:30-5:00 horizontal compilations.
    """
    segments: list[dict[str, Any]] = [
        # ---- BLOOPER1.mov (FOX40-0026, 21m06s = 1266s) ----
        _seg(
            "SEG_BLP1_NBA_SHORT",
            "FOX40-0026",
            "1oZA_GrAS169hvffUYnuQa5ccHLl3frwQ",
            "FOR_KATIE__BLOOPER1_7290786.mov",
            1108.0,  # 18:28
            1153.0,  # 19:13 (45s Short cut)
            FRANCHISE_RAW_FEED,
            "1990s Warriors #15 Latrell Sprewell vs. Kings #2 Mitch Richmond raw arena audio feed (Short cut)",
            is_blooper=False,
            allowed_formats=[FORMAT_SHORT],
            tags=["nba", "sprewell", "richmond", "warriors", "kings", "1990s"],
        ),
        _seg(
            "SEG_BLP1_NBA_FULL",
            "FOX40-0026",
            "1oZA_GrAS169hvffUYnuQa5ccHLl3frwQ",
            "FOR_KATIE__BLOOPER1_7290786.mov",
            1108.0,  # 18:28
            1266.0,  # 21:06 (158s full spliced NBA clip for horizontal compilation)
            FRANCHISE_RAW_FEED,
            "1990s Warriors #15 Latrell Sprewell vs. Kings #2 Mitch Richmond full uncut spliced arena feed (18:28-21:06)",
            is_blooper=False,
            allowed_formats=[FORMAT_HORIZONTAL],
            tags=["nba", "sprewell", "richmond", "warriors", "kings", "1990s"],
        ),
        _seg(
            "SEG_BLP1_OUTTAKE_01",
            "FOX40-0026",
            "1oZA_GrAS169hvffUYnuQa5ccHLl3frwQ",
            "FOR_KATIE__BLOOPER1_7290786.mov",
            62.0,
            97.0,  # 35s
            FRANCHISE_RAW_FEED,
            "1990s FOX40 news desk anchor teleprompter meltdown & live cross-talk outtake",
            is_blooper=True,
            tags=["blooper", "anchor", "teleprompter", "1990s"],
        ),
        _seg(
            "SEG_BLP1_OUTTAKE_02",
            "FOX40-0026",
            "1oZA_GrAS169hvffUYnuQa5ccHLl3frwQ",
            "FOR_KATIE__BLOOPER1_7290786.mov",
            245.0,
            275.0,  # 30s
            FRANCHISE_RAW_FEED,
            "Live field microwave link freeze-frame & off-air studio control room laugh",
            is_blooper=True,
            tags=["blooper", "live_fail", "studio"],
        ),
        # ---- BLOOPER2.mov (FOX40-0024, ~23m) ----
        _seg(
            "SEG_BLP2_SET_COLLAPSE",
            "FOX40-0024",
            "1_lCA24WFToBkaM8OHIC9y_N8_Z1_bRrh",
            "FOR_KATIE__BLOOPER2_7290791.mov",
            110.0,
            145.0,  # 35s
            FRANCHISE_RAW_FEED,
            "Studio lighting rig collapse & anchor recovery during 1990s broadcast",
            is_blooper=True,
            tags=["blooper", "set_collapse", "1990s"],
        ),
        _seg(
            "SEG_BLP2_CROSSTALK",
            "FOX40-0024",
            "1_lCA24WFToBkaM8OHIC9y_N8_Z1_bRrh",
            "FOR_KATIE__BLOOPER2_7290791.mov",
            420.0,
            450.0,  # 30s
            FRANCHISE_RAW_FEED,
            "Newsroom hot-mic cross-talk mishap and uncontrollable desk laughter",
            is_blooper=True,
            tags=["blooper", "crosstalk", "hot_mic"],
        ),
        # ---- BLOOPER3.mov (FOX40-0025, ~21.9m) ----
        _seg(
            "SEG_BLP3_DINOSAUR",
            "FOX40-0025",
            "1g_nzRBU5rPKW4fxXAq5enn7AcJEcUHud",
            "FOR_KATIE__BLOOPER3_7290801.mov",
            185.0,
            215.0,  # 30s
            FRANCHISE_RAW_FEED,
            "Giant green-screen weather dinosaur prank & anchor live break",
            is_blooper=True,
            tags=["blooper", "weather", "dinosaur", "1990s"],
        ),
        _seg(
            "SEG_BLP3_ANIMAL_CHAOS",
            "FOX40-0025",
            "1g_nzRBU5rPKW4fxXAq5enn7AcJEcUHud",
            "FOR_KATIE__BLOOPER3_7290801.mov",
            510.0,
            545.0,  # 35s
            FRANCHISE_RAW_FEED,
            "Morning show live animal guest chaos & reporter scramble",
            is_blooper=True,
            tags=["blooper", "morning_show", "live_tv"],
        ),
        # ---- FOX40-0027 (Untitled 04.mov, Kings Coaching Legends 2vuy, ~120s) ----
        _seg(
            "SEG_KINGS_MOTTA_TISDALE",
            "FOX40-0027",
            "1rLgfQk9VuVzN6qYHrAzs9tWhkKy9qW-p",
            "FOR_AMY_2__Untitled_04_6039352.mov",
            8.0,
            53.0,  # 45s
            FRANCHISE_TUNNEL_TAPE,
            "Dick Motta pacing Arco Arena sideline & Wayman Tisdale (#34) post-up action (2vuy master)",
            tags=["kings", "motta", "tisdale", "2vuy", "1990s"],
        ),
        _seg(
            "SEG_KINGS_ADELMAN_PEJA",
            "FOX40-0027",
            "1rLgfQk9VuVzN6qYHrAzs9tWhkKy9qW-p",
            "FOR_AMY_2__Untitled_04_6039352.mov",
            58.0,
            103.0,  # 45s
            FRANCHISE_TUNNEL_TAPE,
            "Jerry Reynolds & Rick Adelman running shooting drills with young Peja Stojakovic (2vuy master)",
            tags=["kings", "reynolds", "adelman", "peja", "2vuy"],
        ),
        # ---- ANNIVERSARY6 (FOX40-0042, 515.95s) ----
        _seg(
            "SEG_ANN6_49ERS_MONTANA",
            "FOX40-0042",
            "1fL53Zo6jiyz0UQhkCvIioE7HSEz0j0gE",
            "FOR_AMY_2__ANNIVERSARY6_6890405.mov",
            72.0,
            117.0,  # 45s
            FRANCHISE_TUNNEL_TAPE,
            "1980s SF 49ers Candlestick locker room: Keena Turner & Joe Montana 'Montana's Slump'",
            tags=["49ers", "montana", "keena_turner", "1980s"],
        ),
        _seg(
            "SEG_ANN6_MLB_HOF",
            "FOX40-0042",
            "1fL53Zo6jiyz0UQhkCvIioE7HSEz0j0gE",
            "FOR_AMY_2__ANNIVERSARY6_6890405.mov",
            280.0,
            325.0,  # 45s
            FRANCHISE_TUNNEL_TAPE,
            "1980s MLB Hall of Famers & vintage NBA scoreboard broadcast retrospective",
            tags=["mlb", "nba", "1980s", "retro_sports"],
        ),
        # ---- ANNIVERSARY2 (FOX40-0041, 552.82s) ----
        _seg(
            "SEG_ANN2_UHF_ORIGINS",
            "FOX40-0041",
            "1_7Fen7EdY8u4o6N6ZTj6XCdHwntfTVhv",
            "FOR_AMY_2__ANNIVERSARY2_6890300.mov",
            45.0,
            90.0,  # 45s
            FRANCHISE_RAW_FEED,
            "1970s KTXL UHF Channel 40 sign-on, analog tape decks & early studio control room",
            tags=["ktxl", "1970s", "retro_tv", "anniversary"],
        ),
        # ---- ANNIVERSARY3 (FOX40-0039, 620.09s) ----
        _seg(
            "SEG_ANN3_80S_NEWSROOM",
            "FOX40-0039",
            "1_EnPc1A_Sn7W-oWQPEqWEiZdHpAFqJYQ",
            "FOR_AMY_2__ANNIVERSARY3_6890314.mov",
            95.0,
            140.0,  # 45s
            FRANCHISE_RAW_FEED,
            "1980s KTXL 10 O'Clock News launch, CRT newsroom terminals & anchor legends",
            tags=["ktxl", "1980s", "newsroom", "anniversary"],
        ),
        # ---- ANNIVERSARY4 (FOX40-0043, 411.41s) ----
        _seg(
            "SEG_ANN4_FOX_AFFILIATION",
            "FOX40-0043",
            "1WOXFMPb7TTILaKa6uMgLwqNv7yTqYkz1",
            "FOR_AMY_2__ANNIVERSARY4_6890338.mov",
            60.0,
            105.0,  # 45s
            FRANCHISE_RAW_FEED,
            "1990s Fox Network affiliation cutover & vintage broadcast graphics transition",
            tags=["fox40", "1990s", "retro_tv", "anniversary"],
        ),
        # ---- ANNIVERSARY5 (FOX40-0040, 590.29s) ----
        _seg(
            "SEG_ANN5_Y2K_CONTROL_ROOM",
            "FOX40-0040",
            "1BUYPICGhLitIkxsKZKpjdEqOiuhLVzYg",
            "FOR_AMY_2__ANNIVERSARY5_6890391.mov",
            120.0,
            165.0,  # 45s
            FRANCHISE_RAW_FEED,
            "Year 2000 digital control room upgrade & millennium news set reveal",
            tags=["y2k", "control_room", "retro_tv", "anniversary"],
        ),
        # ---- ANNIVERSARY7 (FOX40-0044, 81.18s) ----
        _seg(
            "SEG_ANN7_GOLDEN_JUBILEE",
            "FOX40-0044",
            "1nKRm16B9N00t8kcQyGkBAxOAb_GmjDW9",
            "FOR_AMY_2__ANNIVERSARY7_6890419.mov",
            15.0,
            55.0,  # 40s
            FRANCHISE_RAW_FEED,
            "FOX40 50-year Golden Jubilee broadcast montage & classic station memories",
            tags=["fox40", "anniversary", "retro_tv"],
        ),
        # ---- OLD PROMOS.mov (FOX40-0048, 356.29s) ----
        _seg(
            "SEG_OLD_PROMOS_80S_IDENTS",
            "FOX40-0048",
            "1a9IDUTyynlQJuu0m6dXFgRd29HO7f4OS",
            "FOR_KATIE__OLD_PROMOS_7384006.mov",
            12.0,
            52.0,  # 40s
            FRANCHISE_RAW_FEED,
            "1985-1992 KTXL Channel 40 neon chrome station idents & prime-time movie promos",
            tags=["promos", "idents", "1980s", "retro_tv"],
        ),
        _seg(
            "SEG_OLD_PROMOS_90S_LINEUP",
            "FOX40-0048",
            "1a9IDUTyynlQJuu0m6dXFgRd29HO7f4OS",
            "FOR_KATIE__OLD_PROMOS_7384006.mov",
            140.0,
            182.0,  # 42s
            FRANCHISE_RAW_FEED,
            "1990s FOX40 Saturday morning & primetime bumper reel",
            tags=["promos", "1990s", "retro_tv"],
        ),
        # ---- FOX KIDS CLUB.mov (FOX40-0046, 36.77s) ----
        _seg(
            "SEG_FOX_KIDS_CLUB_90S",
            "FOX40-0046",
            "1Q2KI8PaeHG_rRbSXcJvsoF-AtaRQ4Ywu",
            "FOR_KATIE__FOX_KIDS_CLUB_7384004.mov",
            1.0,
            35.0,  # 34s
            FRANCHISE_RAW_FEED,
            "1990s FOX40 Kids Club local affiliate interstitial bumper & host segment",
            tags=["fox_kids", "1990s", "nostalgia", "retro_tv"],
        ),
    ]

    return {
        "schema_version": "1.0.0",
        "segment_count": len(segments),
        "indexed_catalog_ids": sorted({s["catalog_id"] for s in segments}),
        "segments": segments,
    }


def save_segment_index(index_data: dict[str, Any], path: Path = SEGMENT_INDEX_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(index_data, indent=2) + "\n", encoding="utf-8")
    return path


def load_segment_index(path: Path = SEGMENT_INDEX_PATH) -> dict[str, Any]:
    if not path.exists():
        data = build_default_segment_index()
        save_segment_index(data, path)
        return data
    return json.loads(path.read_text(encoding="utf-8"))


def get_segments_by_id(index_data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {s["segment_id"]: s for s in index_data.get("segments", [])}


def get_segments_for_catalog_id(
    index_data: dict[str, Any],
    catalog_id: str,
    format_type: str | None = None,
) -> list[dict[str, Any]]:
    results = []
    for s in index_data.get("segments", []):
        if s["catalog_id"] != catalog_id:
            continue
        if format_type and format_type not in s.get("allowed_formats", []):
            continue
        results.append(s)
    return results
