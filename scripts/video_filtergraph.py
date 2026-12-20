"""
FFprobe-driven adaptive video filtergraph builder for FOX40 Broadcast Archive.

Inspects each input video stream via ffprobe (and falls back to a short FFmpeg
`idet` scan when `field_order` is missing or `unknown`) to construct safe,
aspect-ratio-accurate FFmpeg filtergraphs:
- Gates `bwdif` strictly on detected `field_order` (`bt`/`bb` -> `parity=bff`,
  `tt`/`tb` -> `parity=tff`, `progressive` -> omitted).
- Normalizes non-square pixels via `scale=iw*sar:ih:flags=lanczos,setsar=1`,
  defaulting missing SAR on `720x486` NTSC SD reels to `10:11`.
- Supports explicit `contain` (default, letterbox/pillarbox) and opt-in `cover`
  (crop) framing modes.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import os
import pathlib
import re
import shutil
import subprocess
from typing import Any, Dict, List, Optional, Tuple, Union

logger = logging.getLogger(__name__)

DEFAULT_FFMPEG_BIN = shutil.which("ffmpeg") or r"C:\ProgramData\chocolatey\bin\ffmpeg.exe"
DEFAULT_FFPROBE_BIN = shutil.which("ffprobe") or r"C:\ProgramData\chocolatey\bin\ffprobe.exe"

BFF_FIELD_ORDERS = frozenset({"bt", "bb"})
TFF_FIELD_ORDERS = frozenset({"tt", "tb"})
PROGRESSIVE_FIELD_ORDERS = frozenset({"progressive"})
VALID_FRAMING_MODES = frozenset({"contain", "cover"})

NTSC_SD_DIMENSIONS = frozenset({(720, 486), (720, 480)})
NTSC_486_SAR = (10, 11)

_IDET_RE = re.compile(
    r"(Single|Multi)\s+frame\s+detection:\s*"
    r"TFF:\s*(\d+)\s+BFF:\s*(\d+)\s+Progressive:\s*(\d+)\s+Undetermined:\s*(\d+)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class VideoStreamMetadata:
    """Video stream properties extracted from ffprobe."""

    width: int
    height: int
    field_order: Optional[str] = None
    sample_aspect_ratio: Optional[str] = None
    display_aspect_ratio: Optional[str] = None
    r_frame_rate: Optional[str] = None
    codec_name: Optional[str] = None
    codec_tag_string: Optional[str] = None


def parse_ratio(ratio_str: Optional[str]) -> Optional[Tuple[int, int]]:
    """Parses a colon- or slash-separated ratio (e.g. '10:11') into (num, den)."""
    if not ratio_str:
        return None
    cleaned = str(ratio_str).strip()
    if not cleaned or cleaned.upper() == "N/A":
        return None
    sep = ":" if ":" in cleaned else ("/" if "/" in cleaned else None)
    if not sep:
        return None
    parts = cleaned.split(sep, 1)
    try:
        num = int(parts[0].strip())
        den = int(parts[1].strip())
    except ValueError:
        return None
    if num <= 0 or den <= 0:
        return None
    return (num, den)


def effective_sar(meta: VideoStreamMetadata) -> Tuple[Tuple[int, int], bool]:
    """
    Returns ((sar_num, sar_den), defaulted_ntsc_486).

    If `sample_aspect_ratio` is missing/invalid (`0:1`, `N/A`, None) on a
    `720x486` NTSC SD reel, defaults to `10:11` and sets `defaulted_ntsc_486=True`.
    """
    parsed = parse_ratio(meta.sample_aspect_ratio)
    if parsed is not None:
        return parsed, False
    if meta.width == 720 and meta.height == 486:
        return NTSC_486_SAR, True
    return (1, 1), False


def effective_dar(meta: VideoStreamMetadata) -> float:
    """Computes effective display aspect ratio using width, height, and effective SAR."""
    if meta.height <= 0 or meta.width <= 0:
        return 16.0 / 9.0
    (sar_num, sar_den), _ = effective_sar(meta)
    return (meta.width * (sar_num / sar_den)) / meta.height


def metadata_from_ffprobe_stream(stream: Dict[str, Any]) -> VideoStreamMetadata:
    """Builds VideoStreamMetadata from a single ffprobe video stream dictionary."""
    return VideoStreamMetadata(
        width=int(stream.get("width") or 0),
        height=int(stream.get("height") or 0),
        field_order=stream.get("field_order"),
        sample_aspect_ratio=stream.get("sample_aspect_ratio"),
        display_aspect_ratio=stream.get("display_aspect_ratio"),
        r_frame_rate=stream.get("r_frame_rate"),
        codec_name=stream.get("codec_name"),
        codec_tag_string=stream.get("codec_tag_string"),
    )


def probe_video_stream(
    video_path: Union[str, pathlib.Path],
    ffprobe_bin: Optional[str] = None,
) -> VideoStreamMetadata:
    """Probes the primary video stream (`v:0`) via ffprobe."""
    probe_exe = ffprobe_bin or DEFAULT_FFPROBE_BIN
    cmd = [
        probe_exe,
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height,field_order,sample_aspect_ratio,display_aspect_ratio,r_frame_rate,codec_name,codec_tag_string",
        "-of",
        "json",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    payload = json.loads(res.stdout or "{}")
    streams = payload.get("streams") or []
    if not streams:
        raise ValueError(f"No video stream found in {video_path}")
    return metadata_from_ffprobe_stream(streams[0])


def parse_idet_output(stderr_text: str) -> Optional[str]:
    """
    Parses FFmpeg `idet` filter output and returns 'tt', 'bt', 'progressive', or None.

    Prefers `Multi frame detection` over `Single frame detection` when classified
    frame counts are available.
    """
    counts: Dict[str, Tuple[int, int, int, int]] = {}
    for match in _IDET_RE.finditer(stderr_text or ""):
        kind = match.group(1).lower()
        tff = int(match.group(2))
        bff = int(match.group(3))
        prog = int(match.group(4))
        undet = int(match.group(5))
        counts[kind] = (tff, bff, prog, undet)

    for key in ("multi", "single"):
        if key not in counts:
            continue
        tff, bff, prog, _ = counts[key]
        classified = tff + bff + prog
        if classified == 0:
            continue
        interlaced = tff + bff
        if prog > interlaced:
            return "progressive"
        if bff > tff:
            return "bt"
        return "tt"
    return None


def detect_field_order_idet(
    video_path: Union[str, pathlib.Path],
    ffmpeg_bin: Optional[str] = None,
    ss: Optional[Union[float, str]] = None,
    duration: float = 5.0,
    max_frames: int = 120,
) -> Optional[str]:
    """Runs a short FFmpeg `idet` pass to infer field order when metadata is unknown."""
    ffmpeg_exe = ffmpeg_bin or DEFAULT_FFMPEG_BIN
    cmd = [ffmpeg_exe, "-hide_banner", "-nostats"]
    if ss is not None:
        cmd.extend(["-ss", str(ss)])
    cmd.extend(["-t", str(duration), "-i", str(video_path)])
    cmd.extend([
        "-vf",
        "idet",
        "-frames:v",
        str(max_frames),
        "-an",
        "-f",
        "null",
        os.devnull,
    ])
    try:
        res = subprocess.run(cmd, capture_output=True, text=True)
    except OSError as exc:
        logger.warning("Failed to run FFmpeg idet on %s: %s", video_path, exc)
        return None
    if res.returncode != 0:
        logger.warning(
            "FFmpeg idet exited with code %d on %s: %s",
            res.returncode,
            video_path,
            (res.stderr or "").strip()[:200],
        )
        return None
    return parse_idet_output(res.stderr)


def resolve_field_order(
    meta: VideoStreamMetadata,
    video_path: Optional[Union[str, pathlib.Path]] = None,
    ffmpeg_bin: Optional[str] = None,
    ss: Optional[Union[float, str]] = None,
) -> str:
    """
    Resolves canonical field_order ('bt', 'bb', 'tt', 'tb', or 'progressive').

    When metadata `field_order` is missing or 'unknown', runs a short FFmpeg
    `idet` check (if `video_path` is provided) and logs a warning before
    selecting a result or deterministic fallback.
    """
    raw = (meta.field_order or "").strip().lower()
    if raw in BFF_FIELD_ORDERS or raw in TFF_FIELD_ORDERS or raw in PROGRESSIVE_FIELD_ORDERS:
        return raw

    source_desc = str(video_path) if video_path is not None else f"{meta.width}x{meta.height}"
    detected: Optional[str] = None
    if video_path is not None:
        detected = detect_field_order_idet(video_path, ffmpeg_bin=ffmpeg_bin, ss=ss)

    if detected is not None:
        logger.warning(
            "Video %s has missing/unknown field_order (%r); idet detected '%s'.",
            source_desc,
            meta.field_order,
            detected,
        )
        return detected

    fallback = "bt" if (meta.width, meta.height) in NTSC_SD_DIMENSIONS else "progressive"
    logger.warning(
        "Video %s has missing/unknown field_order (%r) and idet was inconclusive; falling back to '%s'.",
        source_desc,
        meta.field_order,
        fallback,
    )
    return fallback


def build_deinterlace_filter(field_order: str, mode: int = 1) -> Optional[str]:
    """
    Returns the gated `bwdif` filter string for a resolved field_order, or None
    for progressive sources.

    - `mode=1`: field-bob (2x frame rate for 59.94 fps output)
    - `mode=0`: single-frame deinterlace (for contact sheets / stills)
    """
    if mode not in (0, 1):
        raise ValueError(f"Unsupported bwdif mode: {mode} (expected 0 or 1)")
    fo = field_order.strip().lower()
    if fo in BFF_FIELD_ORDERS:
        return f"bwdif=mode={mode}:parity=bff:deint=0"
    if fo in TFF_FIELD_ORDERS:
        return f"bwdif=mode={mode}:parity=tff:deint=0"
    if fo in PROGRESSIVE_FIELD_ORDERS:
        return None
    raise ValueError(f"Unrecognized resolved field_order: {field_order!r}")


def build_sar_normalization_filters(meta: VideoStreamMetadata) -> List[str]:
    """
    Returns filter steps to convert non-square pixels to square pixels before
    target scaling (`scale=iw*sar:ih:flags=lanczos,setsar=1`).

    Defaults missing SAR on `720x486` NTSC SD reels to `10:11`.
    """
    (sar_num, sar_den), defaulted_ntsc = effective_sar(meta)
    if defaulted_ntsc:
        return [
            f"setsar={sar_num}/{sar_den}",
            "scale=iw*sar:ih:flags=lanczos",
            "setsar=1",
        ]
    if sar_num != sar_den:
        return [
            "scale=iw*sar:ih:flags=lanczos",
            "setsar=1",
        ]
    return []


def build_framing_filters(
    target_w: int,
    target_h: int,
    framing: str = "contain",
    pad: bool = True,
    pad_color: str = "black",
) -> List[str]:
    """
    Builds target scaling and framing filters for `contain` (default) or `cover`.

    - `contain`: preserves full source frame with `force_original_aspect_ratio=decrease`
      and optional letterbox/pillarbox `pad` to exact `(target_w, target_h)`.
    - `cover`: fills `(target_w, target_h)` with `force_original_aspect_ratio=increase`
      and center `crop`.
    """
    if framing not in VALID_FRAMING_MODES:
        raise ValueError(f"Invalid framing mode {framing!r}; expected one of {sorted(VALID_FRAMING_MODES)}")
    if framing == "contain":
        filters = [f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease:flags=lanczos"]
        if pad:
            filters.append(f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:color={pad_color}")
        filters.append("setsar=1")
        return filters
    return [
        f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase:flags=lanczos",
        f"crop={target_w}:{target_h}",
        "setsar=1",
    ]


def _ensure_metadata(
    video_path: Optional[Union[str, pathlib.Path]],
    meta: Optional[VideoStreamMetadata],
    ffprobe_bin: Optional[str],
) -> VideoStreamMetadata:
    if meta is not None:
        return meta
    if video_path is None:
        raise ValueError("Either video_path or meta must be provided")
    return probe_video_stream(video_path, ffprobe_bin=ffprobe_bin)


def build_segment_filter(
    video_path: Optional[Union[str, pathlib.Path]] = None,
    meta: Optional[VideoStreamMetadata] = None,
    target_w: int = 1080,
    target_h: int = 810,
    framing: str = "contain",
    target_fps: str = "60000/1001",
    pre_deinterlaced_crop: Optional[str] = None,
    ffprobe_bin: Optional[str] = None,
    ffmpeg_bin: Optional[str] = None,
    ss: Optional[Union[float, str]] = None,
) -> str:
    """
    Builds the adaptive segment-normalization filtergraph for Wave 1/2 vertical shorts
    (`scripts/build_launch_wave1_videos.py`).

    Preserves `pre_deinterlaced_crop` overrides (e.g. `MTV_01` segments) verbatim.
    """
    if pre_deinterlaced_crop:
        return (
            f"{pre_deinterlaced_crop},"
            f"scale={target_w}:{target_h}:flags=lanczos,"
            f"setsar=1,fps={target_fps},format=yuv420p"
        )

    stream_meta = _ensure_metadata(video_path, meta, ffprobe_bin)
    field_order = resolve_field_order(stream_meta, video_path=video_path, ffmpeg_bin=ffmpeg_bin, ss=ss)

    parts: List[str] = []
    deint = build_deinterlace_filter(field_order, mode=1)
    if deint:
        parts.append(deint)
    parts.extend(build_sar_normalization_filters(stream_meta))
    parts.extend(build_framing_filters(target_w, target_h, framing=framing, pad=True))
    parts.append(f"fps={target_fps}")
    parts.append("format=yuv420p")
    return ",".join(parts)


def build_distribution_filter(
    mode: str,
    video_path: Optional[Union[str, pathlib.Path]] = None,
    meta: Optional[VideoStreamMetadata] = None,
    label: Optional[str] = None,
    framing: str = "contain",
    target_fps: str = "60000/1001",
    ffprobe_bin: Optional[str] = None,
    ffmpeg_bin: Optional[str] = None,
    ss: Optional[Union[float, str]] = None,
) -> str:
    """
    Builds the adaptive filtergraph for `scripts/build_distribution_pack.py`
    across `16x9_master`, `16x9_screener`, and `9x16_vertical` modes.

    Preserves the fast `270x480` background blur downscale path for `9x16_vertical`.
    """
    if mode not in ("16x9_master", "16x9_screener", "9x16_vertical"):
        raise ValueError(f"Unknown mode: {mode}")
    if framing not in VALID_FRAMING_MODES:
        raise ValueError(f"Invalid framing mode {framing!r}; expected one of {sorted(VALID_FRAMING_MODES)}")

    stream_meta = _ensure_metadata(video_path, meta, ffprobe_bin)
    field_order = resolve_field_order(stream_meta, video_path=video_path, ffmpeg_bin=ffmpeg_bin, ss=ss)

    pre_parts: List[str] = []
    deint = build_deinterlace_filter(field_order, mode=1)
    if deint:
        pre_parts.append(deint)
    pre_parts.extend(build_sar_normalization_filters(stream_meta))
    pre_prefix = ",".join(pre_parts) + "," if pre_parts else ""

    if mode in ("16x9_master", "16x9_screener"):
        dar = effective_dar(stream_meta)
        is_near_16x9 = abs(dar - (16.0 / 9.0)) < 0.02
        if framing == "cover" or is_near_16x9:
            fg_chain = ",".join(build_framing_filters(1920, 1080, framing=framing, pad=(framing == "contain")))
            graph = f"{pre_prefix}{fg_chain}"
        else:
            fg_chain = ",".join(build_framing_filters(1920, 1080, framing="contain", pad=False))
            graph = (
                f"{pre_prefix}split=2[bg][fg];"
                "[bg]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,"
                "boxblur=20:5,eq=brightness=-0.15[bgblur];"
                f"[fg]{fg_chain}[fgscale];"
                "[bgblur][fgscale]overlay=(W-w)/2:(H-h)/2"
            )

        if mode == "16x9_screener":
            safe_label = (label or "CALIFORNIA BROADCAST VAULT | ARCHIVAL SCREENER").replace(":", r"\:")
            graph += (
                ",drawbox=x=0:y=ih-85:w=iw:h=65:color=black@0.65:t=fill,"
                f"drawtext=fontfile='C\\:/Windows/Fonts/arialbd.ttf':text='{safe_label}':"
                "fontcolor=white@0.90:fontsize=26:x=(w-text_w)/2:y=h-65"
            )
        return f"{graph},fps={target_fps},format=yuv420p"

    # mode == "9x16_vertical": preserve fast 270x480 background downscale blur path
    fg_chain = ",".join(build_framing_filters(1080, 810, framing=framing, pad=False))
    return (
        f"{pre_prefix}split=2[bg][fg];"
        "[bg]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
        "boxblur=10:2,scale=1080:1920,eq=brightness=-0.18[bgblur];"
        f"[fg]{fg_chain}[fgscale];"
        f"[bgblur][fgscale]overlay=(W-w)/2:(H-h)/2,fps={target_fps},format=yuv420p"
    )


def build_contact_sheet_filter(
    video_path: Optional[Union[str, pathlib.Path]] = None,
    meta: Optional[VideoStreamMetadata] = None,
    target_w: int = 480,
    target_h: int = 270,
    framing: str = "contain",
    ffprobe_bin: Optional[str] = None,
    ffmpeg_bin: Optional[str] = None,
    ss: Optional[Union[float, str]] = None,
) -> str:
    """
    Builds a single-frame (`bwdif=mode=0` when interlaced, omitted when progressive)
    adaptive filtergraph for audit contact sheets (`audit_all_74_vault_reels.py`,
    `inspect_bloopers_and_fire.py`).
    """
    stream_meta = _ensure_metadata(video_path, meta, ffprobe_bin)
    field_order = resolve_field_order(stream_meta, video_path=video_path, ffmpeg_bin=ffmpeg_bin, ss=ss)

    parts: List[str] = []
    deint = build_deinterlace_filter(field_order, mode=0)
    if deint:
        parts.append(deint)
    parts.extend(build_sar_normalization_filters(stream_meta))
    parts.extend(build_framing_filters(target_w, target_h, framing=framing, pad=True))
    return ",".join(parts)
