"""
Validators for titles (<52 chars, front-loaded, franchise suffix),
durations (<60s Shorts, 2:30-5:00 horizontal compilations),
VCR OSD thumbnails (1280x720, native gamma, badge clearance),
and full wave plans.
"""

from __future__ import annotations

from typing import Any

from .constants import (
    DEADSTOCK_FRANCHISES,
    FORMAT_HORIZONTAL,
    FORMAT_SHORT,
    FRANCHISE_SUFFIXES,
    FRONT_LOAD_WINDOW_CHARS,
    HORIZONTAL_MAX_SEC,
    HORIZONTAL_MIN_SEC,
    MAX_TITLE_CHARS,
    SHORT_MAX_SEC,
    SHORT_MIN_SEC,
    THUMB_BADGE_CLEAR_X,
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


def validate_title(title: str, franchise: str) -> list[str]:
    """
    Validates AGENTS.md:L55 title rules:
    - Strictly < 52 characters (len <= 51)
    - Ends with exact franchise suffix (`| B-Roll & Breds`, `| The Tunnel Tape`, `| The Raw Feed`)
    - Front-loaded hook subject within the first 32 characters (non-empty prefix before `|`)
    """
    errors: list[str] = []
    if not title or not isinstance(title, str):
        return ["Title must be a non-empty string."]

    if len(title) > MAX_TITLE_CHARS:
        errors.append(
            f"Title '{title}' is {len(title)} chars; must be <52 chars (max {MAX_TITLE_CHARS})."
        )

    expected_suffix = FRANCHISE_SUFFIXES.get(franchise)
    if not expected_suffix:
        errors.append(f"Unknown franchise '{franchise}'; expected one of {DEADSTOCK_FRANCHISES}.")
    elif not title.endswith(expected_suffix):
        errors.append(
            f"Title '{title}' must end with franchise suffix '{expected_suffix}'."
        )
    else:
        prefix = title[: -len(expected_suffix)].strip()
        if not prefix:
            errors.append(f"Title '{title}' is missing front-loaded subject before '{expected_suffix}'.")
        elif len(prefix) > FRONT_LOAD_WINDOW_CHARS + 5:
            # Ensure the core subject fits cleanly in the front-load window
            errors.append(
                f"Title prefix '{prefix}' ({len(prefix)} chars) is too long to stay front-loaded."
            )

    return errors


def validate_duration(duration_sec: float, format_type: str) -> list[str]:
    """Validates <60s for vertical Shorts and 2:30-5:00 (150-300s) for horizontal compilations."""
    errors: list[str] = []
    if format_type == FORMAT_SHORT:
        if duration_sec < SHORT_MIN_SEC or duration_sec >= 60.0:
            errors.append(
                f"Vertical Short duration {duration_sec:.1f}s must be >= {SHORT_MIN_SEC:.0f}s and < 60s "
                f"(max {SHORT_MAX_SEC:.1f}s)."
            )
    elif format_type == FORMAT_HORIZONTAL:
        if duration_sec < HORIZONTAL_MIN_SEC or duration_sec > HORIZONTAL_MAX_SEC:
            errors.append(
                f"Horizontal compilation duration {duration_sec:.1f}s must be between "
                f"{HORIZONTAL_MIN_SEC:.0f}s (2:30) and {HORIZONTAL_MAX_SEC:.0f}s (5:00)."
            )
    else:
        errors.append(f"Unknown format type '{format_type}'.")
    return errors


def validate_thumbnail_spec(thumb_spec: dict[str, Any]) -> list[str]:
    """
    Validates VCR OSD thumbnail specification against AGENTS.md:L38-L50:
    - 1280x720 full-frame native broadcast still (Contrast=1.0, Color=1.0, Sharpness=1.0)
    - Top-left VCR OSD (`PLAY` + geometric triangle + `TC ...`, Lucida Console 44pt)
    - Bottom-left 2-3 word max condensed hook (Impact 118pt, #FFE400, x=52, y=558)
    - Bottom-right duration badge clearance (x > 1180, y > 650)
    """
    errors: list[str] = []
    if not isinstance(thumb_spec, dict):
        return ["Thumbnail spec must be a dict."]

    if thumb_spec.get("width") != THUMB_WIDTH or thumb_spec.get("height") != THUMB_HEIGHT:
        errors.append(
            f"Thumbnail dimensions {thumb_spec.get('width')}x{thumb_spec.get('height')} "
            f"must be {THUMB_WIDTH}x{THUMB_HEIGHT}."
        )

    if float(thumb_spec.get("contrast", -1)) != THUMB_NATIVE_CONTRAST:
        errors.append(f"Thumbnail contrast must be native {THUMB_NATIVE_CONTRAST} (no artificial boost).")
    if float(thumb_spec.get("color", -1)) != THUMB_NATIVE_COLOR:
        errors.append(f"Thumbnail color must be native {THUMB_NATIVE_COLOR}.")
    if float(thumb_spec.get("sharpness", -1)) != THUMB_NATIVE_SHARPNESS:
        errors.append(f"Thumbnail sharpness must be native {THUMB_NATIVE_SHARPNESS}.")

    if thumb_spec.get("osd_font") != THUMB_OSD_FONT or thumb_spec.get("osd_size") != THUMB_OSD_SIZE:
        errors.append(f"Thumbnail OSD font must be {THUMB_OSD_FONT} {THUMB_OSD_SIZE}pt.")
    if not thumb_spec.get("osd_geometric_play_triangle", False):
        errors.append("Thumbnail OSD must draw geometric play triangle (no Unicode glyph fallback).")
    tc = str(thumb_spec.get("timecode", ""))
    if not tc.startswith("TC "):
        errors.append(f"Thumbnail timecode '{tc}' must start with 'TC '.")

    hook = str(thumb_spec.get("hook_text", "")).strip()
    words = [w for w in hook.split() if w]
    if not (1 <= len(words) <= 3):
        errors.append(f"Thumbnail hook '{hook}' must be 1-3 words max (got {len(words)}).")
    if thumb_spec.get("hook_font") != THUMB_HOOK_FONT or thumb_spec.get("hook_size") != THUMB_HOOK_SIZE:
        errors.append(f"Thumbnail hook font must be {THUMB_HOOK_FONT} {THUMB_HOOK_SIZE}pt.")
    if str(thumb_spec.get("hook_color_hex", "")).upper() != THUMB_HOOK_HEX_DEADSTOCK:
        errors.append(f"Thumbnail hook color must be {THUMB_HOOK_HEX_DEADSTOCK}.")
    if thumb_spec.get("hook_x") != THUMB_HOOK_X or thumb_spec.get("hook_y") != THUMB_HOOK_Y:
        errors.append(f"Thumbnail hook position must be ({THUMB_HOOK_X}, {THUMB_HOOK_Y}).")

    # Conservative width check for Impact 118pt (avg condensed char ~54px + 18px stroke/shadow)
    estimated_x2 = THUMB_HOOK_X + len(hook) * 56 + 24
    if estimated_x2 >= THUMB_BADGE_CLEAR_X:
        errors.append(
            f"Thumbnail hook '{hook}' (est x2={estimated_x2}px) intrudes on bottom-right "
            f"YouTube duration badge clearance zone (x >= {THUMB_BADGE_CLEAR_X})."
        )
    if not thumb_spec.get("bottom_right_clear", False):
        errors.append("Thumbnail spec must assert bottom_right_clear=True.")

    return errors


def validate_wave_plan(plan: dict[str, Any], ledger: dict[str, Any] | None = None) -> dict[str, Any]:
    """
    Runs full dry-run validation on a wave plan:
    - Per-franchise balance across vertical Shorts and horizontal compilations
    - Titles (<52 chars, front-loaded, franchise suffix)
    - Durations (<60s vertical, 2:30-5:00 horizontal)
    - VCR OSD thumbnail rules
    - FFmpeg filter graph compliance
    - Safety & quarantine policies (when ledger is provided)
    """
    from .ffmpeg_builder import validate_ffmpeg_job
    from .policy import validate_plan_policies

    errors: list[str] = []
    deliverables = plan.get("deliverables", [])
    if not deliverables:
        errors.append("Wave plan contains zero deliverables.")

    franchise_format_counts: dict[str, dict[str, int]] = {
        f: {FORMAT_SHORT: 0, FORMAT_HORIZONTAL: 0} for f in DEADSTOCK_FRANCHISES
    }

    for job in deliverables:
        jid = job.get("deliverable_id", "UNKNOWN")
        franchise = job.get("franchise", "")
        fmt = job.get("format", "")
        if franchise in franchise_format_counts and fmt in franchise_format_counts[franchise]:
            franchise_format_counts[franchise][fmt] += 1

        for err in validate_title(job.get("title", ""), franchise):
            errors.append(f"[{jid}] {err}")

        for err in validate_duration(float(job.get("duration_sec", 0.0)), fmt):
            errors.append(f"[{jid}] {err}")

        for err in validate_thumbnail_spec(job.get("thumbnail_spec", {})):
            errors.append(f"[{jid}] {err}")

        for err in validate_ffmpeg_job(job):
            errors.append(f"[{jid}] {err}")

    # Check franchise balance across both formats
    for f, counts in franchise_format_counts.items():
        if counts[FORMAT_SHORT] == 0:
            errors.append(f"Franchise '{f}' has 0 vertical Shorts in wave {plan.get('wave')}.")
        if counts[FORMAT_HORIZONTAL] == 0:
            errors.append(f"Franchise '{f}' has 0 horizontal compilations in wave {plan.get('wave')}.")

    if ledger is not None:
        for violation in validate_plan_policies(plan, ledger):
            errors.append(f"[POLICY:{violation.code}] {violation.catalog_id}: {violation.message}")

    return {
        "valid": len(errors) == 0,
        "error_count": len(errors),
        "errors": errors,
        "franchise_format_counts": franchise_format_counts,
        "deliverable_count": len(deliverables),
    }
