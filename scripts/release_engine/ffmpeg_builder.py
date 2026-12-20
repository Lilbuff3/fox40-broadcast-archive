"""
Dual-format FFmpeg filter graph & command builder for Deadstock Tapes.

Enforces AGENTS.md:L119-L125:
- Interlaced 29.97i sources: bwdif=mode=1:parity=-1:deint=0,fps=60000/1001
- Pre-rendered 60fps masters (02A, 03A, 04A): bypass bwdif, preserve fps=60000/1001
- Vertical Shorts (1080x1920): fast vertical blur canvas (downscale 270x480 -> boxblur=10:2 -> scale 1080x1920)
- Horizontal Compilations (1920x1080): 4:3 pillarboxed (1440x1080 centered over blurred 1920x1080 bg)
- Audio mixing: amix=inputs=2:duration=first:dropout_transition=2:normalize=0 (no infinite apad)
"""

from __future__ import annotations

from typing import Any

from .constants import (
    FORMAT_HORIZONTAL,
    FORMAT_SHORT,
    PRE_RENDERED_BY_CATALOG_ID,
)

DEINTERLACE_FILTER = "bwdif=mode=1:parity=-1:deint=0,fps=60000/1001"
PRE_RENDERED_FPS_FILTER = "fps=60000/1001"
FAST_VERTICAL_BLUR_SNIPPET = (
    "scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
    "boxblur=10:2,scale=1080:1920,eq=brightness=-0.28:saturation=0.75"
)
AMIX_RULE = "amix=inputs=2:duration=first:dropout_transition=2:normalize=0"


def _is_segment_pre_rendered(seg: dict[str, Any]) -> bool:
    if seg.get("pre_deinterlaced") is True:
        return True
    cid = seg.get("catalog_id", "")
    return cid in PRE_RENDERED_BY_CATALOG_ID and bool(seg.get("use_pre_rendered_master", False))


def build_segment_prep_filter(seg: dict[str, Any], target_format: str) -> str:
    """
    Builds the per-segment normalization filter string.
    - Interlaced sources use bwdif=mode=1:parity=-1:deint=0,fps=60000/1001.
    - Pre-rendered 60fps masters bypass bwdif and preserve 59.94 fps progressive output.
    """
    pre_rendered = _is_segment_pre_rendered(seg)
    if target_format == FORMAT_SHORT:
        if pre_rendered:
            # Pre-rendered 16:9 pillarboxed 60fps master -> crop 4:3 center (1440x1080), scale to 1080x810
            return (
                f"crop=1440:1080:240:0,scale=1080:810:flags=lanczos,setsar=1,"
                f"{PRE_RENDERED_FPS_FILTER},format=yuv420p"
            )
        return (
            f"{DEINTERLACE_FILTER},scale=1080:810:flags=lanczos,setsar=1,format=yuv420p"
        )

    # Horizontal 1920x1080 pillarboxed 4:3 compilation
    if pre_rendered:
        # Already 1920x1080 pillarboxed 59.94 fps progressive; bypass bwdif
        return (
            f"scale=1920:1080:flags=lanczos,setsar=1,{PRE_RENDERED_FPS_FILTER},format=yuv420p"
        )
    return (
        f"{DEINTERLACE_FILTER},"
        "split=2[bg][fg];"
        "[bg]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,"
        "boxblur=20:5,eq=brightness=-0.15[bgblur];"
        "[fg]scale=1440:1080:flags=lanczos,setsar=1[fgscale];"
        "[bgblur][fgscale]overlay=(W-w)/2:(H-h)/2,format=yuv420p"
    )


def build_vertical_short_job(
    deliverable_id: str,
    title: str,
    franchise: str,
    segments: list[dict[str, Any]],
    output_filename: str,
    thumbnail_spec: dict[str, Any],
    include_voiceover: bool = True,
) -> dict[str, Any]:
    """Builds a complete 1080x1920 @ 59.94fps vertical Short job definition."""
    segment_filters: list[dict[str, Any]] = []
    total_duration = 0.0
    for idx, seg in enumerate(segments):
        dur = round(float(seg["end_sec"]) - float(seg["start_sec"]), 2)
        total_duration += dur
        pre = _is_segment_pre_rendered(seg)
        segment_filters.append(
            {
                "index": idx,
                "catalog_id": seg["catalog_id"],
                "source_file": seg.get("master_filename") if pre else seg.get("drive_name", ""),
                "source_drive_id": seg.get("master_drive_id") if pre else seg.get("drive_id", ""),
                "ss": float(seg["start_sec"]),
                "t": dur,
                "pre_deinterlaced": pre,
                "uses_bwdif": not pre,
                "vf": build_segment_prep_filter(seg, FORMAT_SHORT),
            }
        )

    composite_vf = (
        "[0:v]split=2[bg][fg];"
        f"[bg]{FAST_VERTICAL_BLUR_SNIPPET}[bgblur];"
        "[bgblur][fg]overlay=0:420,format=yuv420p[vout]"
    )

    if include_voiceover:
        af = (
            "[0:a]volume='if(lt(t,0.7),0.85,0.26)':eval=frame[a_orig];"
            "[1:a]aresample=48000,adelay=600|600,pan=stereo|c0=c0|c1=c0,volume=1.35[a_vo];"
            f"[a_orig][a_vo]{AMIX_RULE},alimiter=limit=0.95[aout]"
        )
    else:
        af = "[0:a]aresample=48000,alimiter=limit=0.95[aout]"

    ffmpeg_cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", f"{deliverable_id}_concat_raw.mp4",
    ]
    if include_voiceover:
        ffmpeg_cmd.extend(["-i", f"{deliverable_id}_vo.mp3"])
    ffmpeg_cmd.extend(
        [
            "-filter_complex", f"{composite_vf};{af}",
            "-map", "[vout]", "-map", "[aout]",
            "-r", "60000/1001",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart",
            output_filename,
        ]
    )

    return {
        "deliverable_id": deliverable_id,
        "title": title,
        "franchise": franchise,
        "format": FORMAT_SHORT,
        "resolution": "1080x1920",
        "fps": "60000/1001",
        "duration_sec": round(total_duration, 2),
        "output_filename": output_filename,
        "segments": segments,
        "thumbnail_spec": thumbnail_spec,
        "ffmpeg": {
            "segment_prep": segment_filters,
            "composite_vf": composite_vf,
            "audio_filter": af,
            "command": ffmpeg_cmd,
        },
    }


def build_horizontal_compilation_job(
    deliverable_id: str,
    title: str,
    franchise: str,
    segments: list[dict[str, Any]],
    output_filename: str,
    thumbnail_spec: dict[str, Any],
    include_voiceover: bool = False,
) -> dict[str, Any]:
    """Builds a complete 1920x1080 pillarboxed 4:3 @ 59.94fps horizontal compilation job definition."""
    segment_filters: list[dict[str, Any]] = []
    total_duration = 0.0
    for idx, seg in enumerate(segments):
        dur = round(float(seg["end_sec"]) - float(seg["start_sec"]), 2)
        total_duration += dur
        pre = _is_segment_pre_rendered(seg)
        segment_filters.append(
            {
                "index": idx,
                "catalog_id": seg["catalog_id"],
                "source_file": seg.get("master_filename") if pre else seg.get("drive_name", ""),
                "source_drive_id": seg.get("master_drive_id") if pre else seg.get("drive_id", ""),
                "ss": float(seg["start_sec"]),
                "t": dur,
                "pre_deinterlaced": pre,
                "uses_bwdif": not pre,
                "vf": build_segment_prep_filter(seg, FORMAT_HORIZONTAL),
            }
        )

    composite_vf = "[0:v]scale=1920:1080:flags=lanczos,setsar=1,fps=60000/1001,format=yuv420p[vout]"
    if include_voiceover:
        af = (
            "[0:a]volume='if(lt(t,0.7),0.85,0.28)':eval=frame[a_orig];"
            "[1:a]aresample=48000,adelay=600|600,pan=stereo|c0=c0|c1=c0,volume=1.35[a_vo];"
            f"[a_orig][a_vo]{AMIX_RULE},alimiter=limit=0.95[aout]"
        )
    else:
        af = "[0:a]aresample=48000,loudnorm=I=-16:TP=-1.5:LRA=11,alimiter=limit=0.95[aout]"

    ffmpeg_cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", f"{deliverable_id}_concat_16x9.mp4",
    ]
    if include_voiceover:
        ffmpeg_cmd.extend(["-i", f"{deliverable_id}_vo.mp3"])
    ffmpeg_cmd.extend(
        [
            "-filter_complex", f"{composite_vf};{af}",
            "-map", "[vout]", "-map", "[aout]",
            "-r", "60000/1001",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart",
            output_filename,
        ]
    )

    return {
        "deliverable_id": deliverable_id,
        "title": title,
        "franchise": franchise,
        "format": FORMAT_HORIZONTAL,
        "resolution": "1920x1080",
        "fps": "60000/1001",
        "duration_sec": round(total_duration, 2),
        "output_filename": output_filename,
        "segments": segments,
        "thumbnail_spec": thumbnail_spec,
        "ffmpeg": {
            "segment_prep": segment_filters,
            "composite_vf": composite_vf,
            "audio_filter": af,
            "command": ffmpeg_cmd,
        },
    }


def validate_ffmpeg_job(job: dict[str, Any]) -> list[str]:
    """
    Validates FFmpeg filter graphs and render parameters for both vertical and horizontal outputs:
    - Preserves 59.94 fps (60000/1001) progressive output
    - Interlaced segments use bwdif=mode=1; pre-rendered 60fps masters bypass bwdif
    - Vertical 1080x1920 uses fast 270x480 blur canvas (never full-res boxblur=25:5)
    - Horizontal 1920x1080 uses pillarboxed 1440x1080 4:3 framing (for interlaced sources)
    - Audio mix never combines apad with amix without -shortest
    """
    errors: list[str] = []
    fmt = job.get("format")
    ff = job.get("ffmpeg", {})
    if not ff:
        return ["Missing ffmpeg job configuration."]

    if job.get("fps") != "60000/1001":
        errors.append(f"Output fps must be '60000/1001', got '{job.get('fps')}'.")

    expected_res = "1080x1920" if fmt == FORMAT_SHORT else "1920x1080"
    if job.get("resolution") != expected_res:
        errors.append(f"Resolution for {fmt} must be {expected_res}, got {job.get('resolution')}.")

    seg_prep = ff.get("segment_prep", [])
    if not seg_prep:
        errors.append("FFmpeg job has no segment_prep entries.")

    for sp in seg_prep:
        vf = str(sp.get("vf", ""))
        pre = bool(sp.get("pre_deinterlaced", False))
        if pre:
            if "bwdif" in vf:
                errors.append(
                    f"Pre-rendered 60fps master segment {sp.get('catalog_id')} must bypass bwdif."
                )
            if "fps=60000/1001" not in vf:
                errors.append(
                    f"Pre-rendered 60fps master segment {sp.get('catalog_id')} must preserve fps=60000/1001."
                )
        else:
            if "bwdif=mode=1" not in vf:
                errors.append(
                    f"Interlaced segment {sp.get('catalog_id')} must use bwdif=mode=1."
                )
            if "fps=60000/1001" not in vf:
                errors.append(
                    f"Interlaced segment {sp.get('catalog_id')} must output fps=60000/1001."
                )
            if fmt == FORMAT_HORIZONTAL and "scale=1440:1080" not in vf:
                errors.append(
                    f"Horizontal interlaced segment {sp.get('catalog_id')} must pillarbox 4:3 at 1440x1080."
                )

    comp_vf = str(ff.get("composite_vf", ""))
    if fmt == FORMAT_SHORT:
        if "scale=270:480" not in comp_vf or "boxblur=10:2" not in comp_vf:
            errors.append("Vertical Short composite_vf must use fast 270x480 boxblur=10:2 canvas.")
        if "boxblur=25:5" in comp_vf:
            errors.append("Vertical Short must never use full-res boxblur=25:5.")
        if "1080:1920" not in comp_vf:
            errors.append("Vertical Short composite_vf must output 1080x1920.")
    elif fmt == FORMAT_HORIZONTAL:
        if "1920:1080" not in comp_vf:
            errors.append("Horizontal compilation composite_vf must output 1920x1080.")

    af = str(ff.get("audio_filter", ""))
    if "apad" in af and "amix" in af and "-shortest" not in ff.get("command", []):
        errors.append("Audio filter must not combine apad with amix without -shortest.")
    if "amix" in af and AMIX_RULE not in af:
        errors.append(f"Audio mix must follow canonical rule '{AMIX_RULE}'.")

    cmd = ff.get("command", [])
    if "-r" not in cmd or "60000/1001" not in cmd:
        errors.append("FFmpeg command must explicitly set -r 60000/1001.")

    return errors
