#!/usr/bin/env python3
"""
Pre-Render Mezzanine Audio Normalization & Lossless Video Remux Ingest Stage
for the FOX40 Broadcast Archive.

Responsibilities:
1. Audits ALL codec_type == "audio" streams and per-channel loudness levels across
   full-reel or multi-window probes before remuxing.
2. Losslessly stream-copies original video (-c:v copy) into QuickTime (.mov)
   preserving archival codec (2vuy, prores, xdv9, h264), resolution, and interlacing.
3. Produces a single verified 48 kHz 24-bit stereo PCM (pcm_s24le) audio stream:
   - Merges active XDCAM mono streams into stereo, or centers a single active mono
     track when only one stream carries signal above the -70.0 dB noise floor.
   - Preserves native stereo channels on 2-channel reels where both channels are
     active, and duplicates the active channel only on verified single-channel
     Betacam SP tapes.
   - Synthesizes a 48 kHz stereo silent track (anullsrc=r=48000:cl=stereo) matched
     to video duration for zero-audio DJI drone reels and verified-silent reels.
4. Applies two-pass EBU R128 loudness normalization (I=-16.0 LUFS, TP=-1.5 dBTP,
   LRA=11.0) on active audio reels so low-audio ProRes reels and clipping reels
   land within +/- 1.0 LU of -16.0 LUFS and <= -1.5 dBTP.
5. Post-ingest verifies codec copy, 48 kHz 24-bit stereo PCM, duration sync, and
   loudness targets via FFprobe + FFmpeg EBU R128 measurement.
6. Uploads verified mezzanine assets to a dedicated Google Drive folder (keeping
   all original raw masters strictly read-only and unmodified) and records full
   audit & loudness metadata in catalog/vault_75_audit_results.json.
7. Re-evaluates the 15 quarantined FOX40_LIBRARIES__748_9725..9739 clips and
   FOX40_LIBRARIES__130_5951_01_9266876.mov across all audio streams.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(pathlib.Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

DEFAULT_CATALOG_PATH = REPO_ROOT / "catalog" / "vault_75_audit_results.json"
DEFAULT_WORK_ROOT = pathlib.Path(
    os.environ.get("FOX40_MEZZANINE_WORK_ROOT")
    or (pathlib.Path(tempfile.gettempdir()) / "fox40_mezzanine_ingest")
)

GDRIVE_BIN = shutil.which("gdrive") or "gdrive"
FFMPEG_BIN = shutil.which("ffmpeg") or r"C:\ProgramData\chocolatey\bin\ffmpeg.exe"
FFPROBE_BIN = shutil.which("ffprobe") or r"C:\ProgramData\chocolatey\bin\ffprobe.exe"

# Broadcast mezzanine audio standards
MEZZANINE_AUDIO_CODEC = "pcm_s24le"
MEZZANINE_SAMPLE_RATE = 48000
MEZZANINE_CHANNELS = 2
TARGET_LUFS = -16.0
TARGET_TP_DBTP = -1.5
TARGET_LRA_LU = 11.0
LOUDNESS_TOLERANCE_LU = 1.0
ACTIVE_AUDIO_THRESHOLD_DB = -70.0

# Quarantined XDCAM reels flagged by legacy single-stream probing
QUARANTINED_XDCAM_PATTERN = re.compile(
    r"^FOX40_LIBRARIES__(748_97(?:2[5-9]|3[0-9])|130_5951_01_9266876)",
    re.IGNORECASE,
)

# Video codecs supported for lossless stream-copy into QuickTime .mov
SUPPORTED_MOV_COPY_CODECS = {"rawvideo", "prores", "mpeg2video", "h264", "dvvideo", "dnxhd"}


def is_quarantined_xdcam_reel(drive_name: str) -> bool:
    """Returns True if the reel is one of the 16 near-silent XDCAM reels."""
    return bool(QUARANTINED_XDCAM_PATTERN.search(drive_name or ""))


def mezzanine_filename_for(raw_name: str) -> str:
    """Builds a canonical mezzanine QuickTime .mov filename from a raw filename."""
    stem = pathlib.Path(raw_name).stem
    if stem.endswith("__MEZZ_48k_24b_ST"):
        return f"{stem}.mov"
    return f"{stem}__MEZZ_48k_24b_ST.mov"


def _parse_volumedetect(stderr: str) -> Tuple[Optional[float], Optional[float]]:
    mean_match = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", stderr)
    max_match = re.search(r"max_volume:\s*([-\d.]+)\s*dB", stderr)
    mean_db = float(mean_match.group(1)) if mean_match else None
    max_db = float(max_match.group(1)) if max_match else None
    return mean_db, max_db


def _parse_loudnorm_json(stderr: str) -> Optional[Dict[str, Any]]:
    """Extracts the JSON object emitted by FFmpeg's loudnorm=print_format=json filter."""
    matches = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr, re.DOTALL)
    if not matches:
        return None
    try:
        return json.loads(matches[-1])
    except json.JSONDecodeError:
        return None


def _is_finite_float(val: Any) -> bool:
    try:
        f = float(val)
        return math.isfinite(f)
    except (TypeError, ValueError):
        return False


def _probe_windows(duration_sec: float, probe_mode: str, num_windows: int = 5, window_sec: float = 15.0) -> List[Tuple[float, Optional[float]]]:
    """
    Returns (start_sec, duration_sec_or_None) probe segments.
    - 'full': single full-reel probe (0.0, None)
    - 'multi-window': up to num_windows evenly spaced windows across the reel
    """
    if probe_mode != "multi-window" or duration_sec <= window_sec * num_windows:
        return [(0.0, None)]

    step = max(0.0, (duration_sec - window_sec) / max(1, num_windows - 1))
    return [(round(i * step, 2), window_sec) for i in range(num_windows)]


def _run_volumedetect_filter(
    media_path: pathlib.Path,
    map_spec: str,
    af_filter: str,
    windows: List[Tuple[float, Optional[float]]],
    ffmpeg_bin: str = FFMPEG_BIN,
) -> Tuple[Optional[float], Optional[float]]:
    """
    Runs FFmpeg volumedetect across one or more time windows and aggregates
    the loudest mean_volume and max_volume observed.
    """
    best_mean: Optional[float] = None
    best_max: Optional[float] = None

    for ss, win_dur in windows:
        cmd = [ffmpeg_bin, "-hide_banner", "-nostdin"]
        if ss > 0.0:
            cmd.extend(["-ss", f"{ss:.2f}"])
        if win_dur is not None:
            cmd.extend(["-t", f"{win_dur:.2f}"])
        cmd.extend([
            "-i", str(media_path),
            "-map", map_spec,
            "-vn", "-sn", "-dn",
            "-af", af_filter,
            "-f", "null", os.devnull,
        ])
        res = subprocess.run(cmd, capture_output=True, text=True)
        mean_db, max_db = _parse_volumedetect(res.stderr)
        if mean_db is not None and (best_mean is None or mean_db > best_mean):
            best_mean = mean_db
        if max_db is not None and (best_max is None or max_db > best_max):
            best_max = max_db

    return best_mean, best_max


def _is_signal_active(
    mean_db: Optional[float],
    max_db: Optional[float],
    threshold_db: float = ACTIVE_AUDIO_THRESHOLD_DB,
) -> bool:
    """
    Determines whether an audio stream or channel carries signal above the
    broadcast noise floor (-70.0 dB).
    """
    if mean_db is not None and mean_db > threshold_db:
        return True
    if max_db is not None and max_db > threshold_db:
        return True
    return False


def audit_media_audio(
    media_path: pathlib.Path | str,
    probe_mode: str = "full",
    threshold_db: float = ACTIVE_AUDIO_THRESHOLD_DB,
    ffprobe_bin: str = FFPROBE_BIN,
    ffmpeg_bin: str = FFMPEG_BIN,
) -> Dict[str, Any]:
    """
    Inspects video metadata, ALL codec_type == "audio" streams, and per-channel
    loudness levels across full-reel or multi-window probes.
    """
    path = pathlib.Path(media_path)
    probe_cmd = [
        ffprobe_bin,
        "-v", "error",
        "-show_format",
        "-show_streams",
        "-of", "json",
        str(path),
    ]
    pres = subprocess.run(probe_cmd, capture_output=True, text=True, check=True)
    meta = json.loads(pres.stdout)
    fmt = meta.get("format", {})
    streams = meta.get("streams", [])

    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    v_s = video_streams[0] if video_streams else {}

    duration_sec = float(fmt.get("duration", 0.0) or 0.0)
    if duration_sec <= 0.0 and v_s:
        duration_sec = float(v_s.get("duration", 0.0) or 0.0)

    windows = _probe_windows(duration_sec, probe_mode)
    audio_audit_list: List[Dict[str, Any]] = []

    for a_idx, a_s in enumerate(audio_streams):
        channels = int(a_s.get("channels", 0) or 0)
        sample_rate = int(a_s.get("sample_rate", 0) or 0)
        map_spec = f"0:a:{a_idx}"

        stream_mean, stream_max = _run_volumedetect_filter(
            path, map_spec, "volumedetect", windows, ffmpeg_bin=ffmpeg_bin
        )
        stream_active = _is_signal_active(stream_mean, stream_max, threshold_db=threshold_db)

        channels_audit: List[Dict[str, Any]] = []
        if channels == 1:
            channels_audit.append({
                "channel_index": 0,
                "mean_volume_db": stream_mean,
                "max_volume_db": stream_max,
                "is_active": stream_active,
            })
        elif channels >= 2:
            for ch in range(channels):
                ch_mean, ch_max = _run_volumedetect_filter(
                    path,
                    map_spec,
                    f"pan=mono|c0=c{ch},volumedetect",
                    windows,
                    ffmpeg_bin=ffmpeg_bin,
                )
                channels_audit.append({
                    "channel_index": ch,
                    "mean_volume_db": ch_mean,
                    "max_volume_db": ch_max,
                    "is_active": _is_signal_active(ch_mean, ch_max, threshold_db=threshold_db),
                })

        audio_audit_list.append({
            "audio_stream_ordinal": a_idx,
            "stream_index": a_s.get("index"),
            "codec_name": a_s.get("codec_name"),
            "sample_rate": sample_rate,
            "channels": channels,
            "channel_layout": a_s.get("channel_layout"),
            "mean_volume_db": stream_mean,
            "max_volume_db": stream_max,
            "is_active": stream_active,
            "channels_audit": channels_audit,
        })

    return {
        "file_path": str(path),
        "duration_sec": round(duration_sec, 3),
        "probe_mode": probe_mode,
        "video": {
            "stream_index": v_s.get("index"),
            "codec_name": v_s.get("codec_name"),
            "codec_tag": v_s.get("codec_tag_string"),
            "width": v_s.get("width"),
            "height": v_s.get("height"),
            "fps": v_s.get("r_frame_rate"),
            "field_order": v_s.get("field_order"),
            "pix_fmt": v_s.get("pix_fmt"),
        },
        "audio_stream_count": len(audio_streams),
        "audio_streams_audit": audio_audit_list,
    }


def plan_audio_routing(
    audit: Dict[str, Any],
    threshold_db: float = ACTIVE_AUDIO_THRESHOLD_DB,
) -> Dict[str, Any]:
    """
    Determines the exact FFmpeg audio routing plan from a multi-stream audit:
    - synthesize_silence: 0 audio streams (e.g. DJI drone reels)
    - verified_silence: >=1 audio streams, all below -70.0 dB noise floor
    - merge_mono_streams: >=2 active 1-channel streams (e.g. XDCAM) merged to L/R stereo
    - center_single_mono: exactly 1 active 1-channel stream centered to stereo
    - preserve_native_stereo: 2+ channel stream with both L & R active
    - duplicate_left_to_stereo: 2-channel Betacam SP with only Ch 0 active
    - duplicate_right_to_stereo: 2-channel tape with only Ch 1 active
    """
    streams = audit.get("audio_streams_audit", [])
    if not streams:
        return {
            "mode": "synthesize_silence",
            "needs_loudnorm": False,
            "source_streams": [],
            "filter_prefix": None,
            "secondary_track_recovered": False,
        }

    active_streams = [s for s in streams if s.get("is_active")]
    if not active_streams:
        return {
            "mode": "verified_silence",
            "needs_loudnorm": False,
            "source_streams": [],
            "filter_prefix": None,
            "secondary_track_recovered": False,
        }

    # Check if secondary stream(s) were recovered when 0:a:0 was silent
    primary_active = bool(streams[0].get("is_active"))
    secondary_recovered = (not primary_active) and any(
        s.get("is_active") for s in streams[1:]
    )

    # Case A: All active streams are mono (typical XDCAM multi-track mono layout)
    active_mono = [s for s in active_streams if int(s.get("channels", 0) or 0) == 1]
    active_multi = [s for s in active_streams if int(s.get("channels", 0) or 0) >= 2]

    if active_mono and not active_multi:
        if len(active_mono) >= 2:
            s0 = active_mono[0]["audio_stream_ordinal"]
            s1 = active_mono[1]["audio_stream_ordinal"]
            return {
                "mode": "merge_mono_streams",
                "needs_loudnorm": True,
                "source_streams": [s0, s1],
                "filter_prefix": f"[0:a:{s0}][0:a:{s1}]amerge=inputs=2,aformat=channel_layouts=stereo",
                "secondary_track_recovered": secondary_recovered or (s1 > 0),
            }
        s0 = active_mono[0]["audio_stream_ordinal"]
        return {
            "mode": "center_single_mono",
            "needs_loudnorm": True,
            "source_streams": [s0],
            "filter_prefix": f"[0:a:{s0}]pan=stereo|c0=c0|c1=c0",
            "secondary_track_recovered": secondary_recovered or (s0 > 0),
        }

    # Case B: Stereo or multi-channel stream
    target = active_multi[0] if active_multi else active_streams[0]
    s_ord = target["audio_stream_ordinal"]
    ch_audit = target.get("channels_audit", [])

    if len(ch_audit) >= 2:
        ch0_active = bool(ch_audit[0].get("is_active"))
        ch1_active = bool(ch_audit[1].get("is_active"))
        if ch0_active and ch1_active:
            return {
                "mode": "preserve_native_stereo",
                "needs_loudnorm": True,
                "source_streams": [s_ord],
                "filter_prefix": f"[0:a:{s_ord}]aformat=channel_layouts=stereo",
                "secondary_track_recovered": secondary_recovered,
            }
        if ch0_active and not ch1_active:
            return {
                "mode": "duplicate_left_to_stereo",
                "needs_loudnorm": True,
                "source_streams": [s_ord],
                "filter_prefix": f"[0:a:{s_ord}]pan=stereo|c0=c0|c1=c0",
                "secondary_track_recovered": secondary_recovered,
            }
        if ch1_active and not ch0_active:
            return {
                "mode": "duplicate_right_to_stereo",
                "needs_loudnorm": True,
                "source_streams": [s_ord],
                "filter_prefix": f"[0:a:{s_ord}]pan=stereo|c0=c1|c1=c1",
                "secondary_track_recovered": secondary_recovered,
            }

    # Fallback: preserve stereo layout on the selected stream
    return {
        "mode": "preserve_native_stereo",
        "needs_loudnorm": True,
        "source_streams": [s_ord],
        "filter_prefix": f"[0:a:{s_ord}]aformat=channel_layouts=stereo",
        "secondary_track_recovered": secondary_recovered,
    }


def measure_loudnorm_pass1(
    media_path: pathlib.Path,
    filter_prefix: str,
    target_lufs: float = TARGET_LUFS,
    target_tp: float = TARGET_TP_DBTP,
    target_lra: float = TARGET_LRA_LU,
    pre_gain_db: float = 0.0,
    ffmpeg_bin: str = FFMPEG_BIN,
) -> Optional[Dict[str, Any]]:
    """
    Runs EBU R128 Pass 1 loudness measurement on the routed audio filtergraph.
    """
    gain_stage = f",volume={pre_gain_db:.2f}dB" if abs(pre_gain_db) > 0.01 else ""
    fc = (
        f"{filter_prefix}{gain_stage},"
        f"loudnorm=I={target_lufs}:TP={target_tp}:LRA={target_lra}:print_format=json[aout]"
    )
    cmd = [
        ffmpeg_bin, "-hide_banner", "-nostdin",
        "-i", str(media_path),
        "-filter_complex", fc,
        "-map", "[aout]",
        "-vn", "-sn", "-dn",
        "-f", "null", os.devnull,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Loudnorm pass 1 failed: {res.stderr}")
    return _parse_loudnorm_json(res.stderr)


def measure_file_loudness(
    media_path: pathlib.Path | str,
    target_lufs: float = TARGET_LUFS,
    target_tp: float = TARGET_TP_DBTP,
    target_lra: float = TARGET_LRA_LU,
    ffmpeg_bin: str = FFMPEG_BIN,
) -> Dict[str, Any]:
    """
    Measures integrated loudness (LUFS), true peak (dBTP), LRA, and
    volumedetect mean/max dB on a produced mezzanine asset.
    """
    path = pathlib.Path(media_path)
    cmd = [
        ffmpeg_bin, "-hide_banner", "-nostdin",
        "-i", str(path),
        "-map", "0:a:0",
        "-vn", "-sn", "-dn",
        "-af", f"loudnorm=I={target_lufs}:TP={target_tp}:LRA={target_lra}:print_format=json,volumedetect",
        "-f", "null", os.devnull,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Post-ingest loudness measurement failed: {res.stderr}")

    ln = _parse_loudnorm_json(res.stderr) or {}
    # Also run volumedetect directly on raw 0:a:0 (before loudnorm filter alters it)
    mean_db, max_db = _run_volumedetect_filter(
        path, "0:a:0", "volumedetect", [(0.0, None)], ffmpeg_bin=ffmpeg_bin
    )

    input_i = float(ln["input_i"]) if _is_finite_float(ln.get("input_i")) else None
    input_tp = float(ln["input_tp"]) if _is_finite_float(ln.get("input_tp")) else None
    input_lra = float(ln["input_lra"]) if _is_finite_float(ln.get("input_lra")) else None

    return {
        "integrated_lufs": round(input_i, 2) if input_i is not None else None,
        "true_peak_dbtp": round(input_tp, 2) if input_tp is not None else None,
        "lra_lu": round(input_lra, 2) if input_lra is not None else None,
        "mean_volume_db": mean_db,
        "max_volume_db": max_db,
        "target_lufs": target_lufs,
        "target_tp_dbtp": target_tp,
    }


def _video_copy_args(video_meta: Dict[str, Any]) -> List[str]:
    """
    Returns lossless video copy arguments for QuickTime (.mov) container,
    preserving codec tags for 2vuy, prores, xdv9, and h264.
    """
    args = ["-c:v", "copy"]
    codec_name = (video_meta.get("codec_name") or "").lower()
    codec_tag = video_meta.get("codec_tag") or ""
    if codec_name == "mpeg2video" and codec_tag.lower().startswith("xdv"):
        args.extend(["-vtag", codec_tag])
    elif codec_name == "rawvideo" and codec_tag == "2vuy":
        args.extend(["-vtag", "2vuy"])
    return args


def remux_to_mezzanine(
    input_path: pathlib.Path | str,
    output_path: pathlib.Path | str,
    audit: Dict[str, Any],
    routing: Dict[str, Any],
    target_lufs: float = TARGET_LUFS,
    target_tp: float = TARGET_TP_DBTP,
    target_lra: float = TARGET_LRA_LU,
    ffmpeg_bin: str = FFMPEG_BIN,
) -> Dict[str, Any]:
    """
    Remuxes input_path losslessly (-c:v copy) into QuickTime .mov at output_path
    with a single verified 48 kHz 24-bit stereo PCM (pcm_s24le) audio stream.
    """
    in_p = pathlib.Path(input_path)
    out_p = pathlib.Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    duration_sec = float(audit.get("duration_sec", 0.0) or 0.0)
    video_meta = audit.get("video", {})
    mode = routing["mode"]
    v_copy_args = _video_copy_args(video_meta)

    pass1_stats: Optional[Dict[str, Any]] = None
    pre_gain_db = 0.0

    if not routing["needs_loudnorm"]:
        # Synthesize 48 kHz stereo silent PCM track matched to exact video duration
        cmd = [
            ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-nostdin",
            "-i", str(in_p),
            "-f", "lavfi",
        ]
        if duration_sec > 0.0:
            cmd.extend(["-t", f"{duration_sec:.6f}"])
        cmd.extend([
            "-i", f"anullsrc=r={MEZZANINE_SAMPLE_RATE}:cl=stereo",
            "-map", "0:v:0",
            "-map", "1:a:0",
            *v_copy_args,
            "-c:a", MEZZANINE_AUDIO_CODEC,
            "-ar", str(MEZZANINE_SAMPLE_RATE),
            "-ac", str(MEZZANINE_CHANNELS),
        ])
        if duration_sec <= 0.0:
            cmd.append("-shortest")
        cmd.extend(["-movflags", "+faststart", str(out_p)])
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"Silent mezzanine remux failed for {in_p.name}: {res.stderr}")
        return {"pass1_stats": None, "pre_gain_db": 0.0, "mode": mode}

    # Active audio: compute initial pre-gain if audited source mean is very low
    # (e.g. -60.2 dB or -47.7 dB ProRes reels) so EBU R128 gating (-70 LUFS)
    # does not return -inf on Pass 1.
    filter_prefix = routing["filter_prefix"]
    src_streams = audit.get("audio_streams_audit", [])
    src_ordinals = routing.get("source_streams", [])
    src_means = [
        src_streams[o]["mean_volume_db"]
        for o in src_ordinals
        if o < len(src_streams) and src_streams[o].get("mean_volume_db") is not None
    ]
    src_maxes = [
        src_streams[o]["max_volume_db"]
        for o in src_ordinals
        if o < len(src_streams) and src_streams[o].get("max_volume_db") is not None
    ]
    best_src_mean = max(src_means) if src_means else None
    best_src_max = max(src_maxes) if src_maxes else None

    if best_src_mean is not None and best_src_mean < -38.0:
        desired_gain = (-22.0) - best_src_mean
        if best_src_max is not None:
            # Cap pre-gain to avoid hard clipping before loudnorm
            headroom_cap = max(0.0, (-3.0) - best_src_max)
            pre_gain_db = round(min(48.0, desired_gain, max(desired_gain * 0.6, headroom_cap)), 2)
        else:
            pre_gain_db = round(min(48.0, desired_gain), 2)

    pass1_stats = measure_loudnorm_pass1(
        in_p, filter_prefix, target_lufs, target_tp, target_lra,
        pre_gain_db=pre_gain_db, ffmpeg_bin=ffmpeg_bin,
    )

    if (not pass1_stats or not _is_finite_float(pass1_stats.get("input_i"))) and pre_gain_db < 36.0:
        # Retry with +36 dB pre-gain before concluding the stream is silent
        pre_gain_db = 36.0
        pass1_stats = measure_loudnorm_pass1(
            in_p, filter_prefix, target_lufs, target_tp, target_lra,
            pre_gain_db=pre_gain_db, ffmpeg_bin=ffmpeg_bin,
        )

    if not pass1_stats or not _is_finite_float(pass1_stats.get("input_i")):
        # Fallback if loudnorm still reports -inf (effectively silent)
        fallback_routing = dict(routing, mode="verified_silence", needs_loudnorm=False)
        return remux_to_mezzanine(
            in_p, out_p, audit, fallback_routing, target_lufs, target_tp, target_lra, ffmpeg_bin=ffmpeg_bin
        )

    measured_i = float(pass1_stats["input_i"])
    if measured_i < -38.0:
        extra_gain = round(min(48.0 - pre_gain_db, (-22.0) - measured_i), 2)
        if extra_gain > 1.0:
            pre_gain_db = round(pre_gain_db + extra_gain, 2)
            pass1_stats = measure_loudnorm_pass1(
                in_p, filter_prefix, target_lufs, target_tp, target_lra,
                pre_gain_db=pre_gain_db, ffmpeg_bin=ffmpeg_bin,
            )

    gain_stage = f",volume={pre_gain_db:.2f}dB" if abs(pre_gain_db) > 0.01 else ""
    ln_params = (
        f"loudnorm=I={target_lufs}:TP={target_tp}:LRA={target_lra}:"
        f"measured_I={pass1_stats['input_i']}:"
        f"measured_TP={pass1_stats['input_tp']}:"
        f"measured_LRA={pass1_stats['input_lra']}:"
        f"measured_thresh={pass1_stats['input_thresh']}:"
        f"offset={pass1_stats['target_offset']}:"
        f"linear=true"
    )
    fc = f"{filter_prefix}{gain_stage},{ln_params},aresample={MEZZANINE_SAMPLE_RATE}[aout]"

    cmd = [
        ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-nostdin",
        "-i", str(in_p),
        "-filter_complex", fc,
        "-map", "0:v:0",
        "-map", "[aout]",
        *v_copy_args,
        "-c:a", MEZZANINE_AUDIO_CODEC,
        "-ar", str(MEZZANINE_SAMPLE_RATE),
        "-ac", str(MEZZANINE_CHANNELS),
        "-movflags", "+faststart",
        str(out_p),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Mezzanine remux failed for {in_p.name}: {res.stderr}")

    return {"pass1_stats": pass1_stats, "pre_gain_db": pre_gain_db, "mode": mode}


def verify_mezzanine(
    mezzanine_path: pathlib.Path | str,
    source_audit: Dict[str, Any],
    routing: Dict[str, Any],
    target_lufs: float = TARGET_LUFS,
    target_tp: float = TARGET_TP_DBTP,
    tolerance_lu: float = LOUDNESS_TOLERANCE_LU,
    ffprobe_bin: str = FFPROBE_BIN,
    ffmpeg_bin: str = FFMPEG_BIN,
) -> Dict[str, Any]:
    """
    Post-ingest verification of a mezzanine QuickTime .mov asset:
    - Confirms lossless video copy (codec, width, height, field_order).
    - Confirms exactly 1 audio stream: pcm_s24le, 48000 Hz, 2 channels.
    - Confirms audio/video duration sync (within 150 ms).
    - For active audio reels, confirms integrated loudness within +/-1.0 LU of
      -16.0 LUFS and true peak <= -1.5 dBTP.
    """
    mezz_p = pathlib.Path(mezzanine_path)
    cmd = [
        ffprobe_bin, "-v", "error",
        "-show_format", "-show_streams",
        "-of", "json",
        str(mezz_p),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    meta = json.loads(res.stdout)
    streams = meta.get("streams", [])
    fmt = meta.get("format", {})

    v_streams = [s for s in streams if s.get("codec_type") == "video"]
    a_streams = [s for s in streams if s.get("codec_type") == "audio"]
    errors: List[str] = []

    if len(v_streams) != 1:
        errors.append(f"Expected 1 video stream, found {len(v_streams)}")
    if len(a_streams) != 1:
        errors.append(f"Expected 1 audio stream, found {len(a_streams)}")

    v_out = v_streams[0] if v_streams else {}
    a_out = a_streams[0] if a_streams else {}
    v_src = source_audit.get("video", {})

    if v_src.get("codec_name") and v_out.get("codec_name") != v_src.get("codec_name"):
        errors.append(f"Video codec mismatch: expected {v_src.get('codec_name')}, got {v_out.get('codec_name')}")
    if v_src.get("width") and v_out.get("width") != v_src.get("width"):
        errors.append(f"Video width mismatch: expected {v_src.get('width')}, got {v_out.get('width')}")
    if v_src.get("height") and v_out.get("height") != v_src.get("height"):
        errors.append(f"Video height mismatch: expected {v_src.get('height')}, got {v_out.get('height')}")
    if v_src.get("field_order") and v_out.get("field_order") and v_out.get("field_order") != v_src.get("field_order"):
        errors.append(f"Field order mismatch: expected {v_src.get('field_order')}, got {v_out.get('field_order')}")

    if a_out.get("codec_name") != MEZZANINE_AUDIO_CODEC:
        errors.append(f"Audio codec mismatch: expected {MEZZANINE_AUDIO_CODEC}, got {a_out.get('codec_name')}")
    if int(a_out.get("sample_rate", 0) or 0) != MEZZANINE_SAMPLE_RATE:
        errors.append(f"Sample rate mismatch: expected {MEZZANINE_SAMPLE_RATE}, got {a_out.get('sample_rate')}")
    if int(a_out.get("channels", 0) or 0) != MEZZANINE_CHANNELS:
        errors.append(f"Audio channel count mismatch: expected {MEZZANINE_CHANNELS}, got {a_out.get('channels')}")

    v_dur = float(v_out.get("duration", 0.0) or fmt.get("duration", 0.0) or 0.0)
    a_dur = float(a_out.get("duration", 0.0) or fmt.get("duration", 0.0) or 0.0)
    sync_delta_ms = round(abs(v_dur - a_dur) * 1000.0, 2)
    if v_dur > 0.0 and sync_delta_ms > 150.0:
        errors.append(f"Audio/video duration drift {sync_delta_ms} ms exceeds 150 ms")

    loudness = measure_file_loudness(
        mezz_p, target_lufs=target_lufs, target_tp=target_tp, ffmpeg_bin=ffmpeg_bin
    )

    if routing.get("needs_loudnorm"):
        lufs = loudness.get("integrated_lufs")
        tp = loudness.get("true_peak_dbtp")
        if lufs is None or abs(lufs - target_lufs) > tolerance_lu:
            errors.append(
                f"Integrated loudness {lufs} LUFS outside {target_lufs} +/- {tolerance_lu} LU"
            )
        if tp is None or tp > target_tp + 0.05:
            errors.append(f"True peak {tp} dBTP exceeds {target_tp} dBTP")

    passed = len(errors) == 0
    loudness["verified"] = passed
    return {
        "verified": passed,
        "errors": errors,
        "video_codec": v_out.get("codec_name"),
        "video_codec_tag": v_out.get("codec_tag_string"),
        "video_field_order": v_out.get("field_order"),
        "audio_codec": a_out.get("codec_name"),
        "audio_sample_rate": int(a_out.get("sample_rate", 0) or 0),
        "audio_channels": int(a_out.get("channels", 0) or 0),
        "video_duration_sec": round(v_dur, 3),
        "audio_duration_sec": round(a_dur, 3),
        "sync_delta_ms": sync_delta_ms,
        "loudness": loudness,
    }


def classify_quarantine_reevaluation(drive_name: str, routing: Dict[str, Any]) -> Optional[str]:
    """
    Classifies quarantine re-evaluation status for the 15 FOX40_LIBRARIES__748_9725..9739
    clips and FOX40_LIBRARIES__130_5951_01_9266876.mov.
    """
    if not is_quarantined_xdcam_reel(drive_name):
        return None
    if routing["mode"] in ("verified_silence", "synthesize_silence"):
        return "confirmed_silent"
    if routing.get("secondary_track_recovered"):
        return "recovered_secondary_audio"
    return "active_primary_audio"


def ingest_local_file(
    input_path: pathlib.Path | str,
    output_path: pathlib.Path | str,
    drive_name: Optional[str] = None,
    probe_mode: str = "full",
    ffprobe_bin: str = FFPROBE_BIN,
    ffmpeg_bin: str = FFMPEG_BIN,
) -> Dict[str, Any]:
    """
    End-to-end local mezzanine ingest for a single file:
    1. Multi-stream & per-channel audio audit
    2. Deterministic audio routing plan
    3. Lossless video copy + 2-pass EBU R128 48kHz 24-bit stereo PCM remux
    4. Post-ingest FFprobe + loudness verification
    """
    in_p = pathlib.Path(input_path)
    out_p = pathlib.Path(output_path)
    name = drive_name or in_p.name

    audit = audit_media_audio(
        in_p, probe_mode=probe_mode, ffprobe_bin=ffprobe_bin, ffmpeg_bin=ffmpeg_bin
    )
    routing = plan_audio_routing(audit)
    remux_info = remux_to_mezzanine(
        in_p, out_p, audit, routing, ffmpeg_bin=ffmpeg_bin
    )
    verification = verify_mezzanine(
        out_p, audit, routing, ffprobe_bin=ffprobe_bin, ffmpeg_bin=ffmpeg_bin
    )
    quarantine_status = classify_quarantine_reevaluation(name, routing)

    return {
        "input_path": str(in_p),
        "output_path": str(out_p),
        "mezzanine_filename": out_p.name,
        "audit": audit,
        "routing": routing,
        "remux_info": remux_info,
        "verification": verification,
        "quarantine_reevaluation": quarantine_status,
    }


def _parse_gdrive_upload_id(stdout: str) -> Optional[str]:
    """Parses the uploaded Google Drive file ID from gdrive mutate upload output."""
    match = re.search(r"\b(?:Id|ID|id)\s*[:=]\s*([A-Za-z0-9_-]{15,})", stdout)
    if match:
        return match.group(1)
    try:
        data = json.loads(stdout)
        if isinstance(data, dict) and data.get("id"):
            return str(data["id"])
    except Exception:
        pass
    return None


def download_raw_from_drive(drive_id: str, dest_path: pathlib.Path, gdrive_bin: str = GDRIVE_BIN) -> pathlib.Path:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [gdrive_bin, "readonly", "download", drive_id, "--out", str(dest_path)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"gdrive download failed for {drive_id}: {res.stderr}")
    return dest_path


def upload_mezzanine_to_drive(
    mezz_path: pathlib.Path,
    mezzanine_folder_id: str,
    gdrive_bin: str = GDRIVE_BIN,
) -> Optional[str]:
    """
    Uploads the mezzanine file into a dedicated mezzanine Google Drive folder,
    never modifying or overwriting original raw masters.
    """
    cmd = [gdrive_bin, "mutate", "upload", str(mezz_path), "--parent", mezzanine_folder_id]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"gdrive upload failed for {mezz_path.name}: {res.stderr}")
    return _parse_gdrive_upload_id(res.stdout)


def update_catalog_entry(
    catalog_path: pathlib.Path | str,
    raw_drive_id: str,
    ingest_result: Dict[str, Any],
    mezzanine_drive_id: Optional[str] = None,
    mezzanine_folder_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Atomically updates a reel entry in catalog/vault_75_audit_results.json with
    mezzanine Drive ID, original raw Drive ID, per-stream audit findings, and
    verified mezzanine loudness metrics.
    """
    cat_p = pathlib.Path(catalog_path)
    data = json.loads(cat_p.read_text(encoding="utf-8")) if cat_p.exists() else {}
    rec = data.get(raw_drive_id, {"drive_id": raw_drive_id})

    audit = ingest_result["audit"]
    routing = ingest_result["routing"]
    verification = ingest_result["verification"]

    rec["raw_drive_id"] = raw_drive_id
    rec["mezzanine_drive_id"] = mezzanine_drive_id
    rec["mezzanine_drive_folder_id"] = mezzanine_folder_id
    rec["mezzanine_filename"] = ingest_result["mezzanine_filename"]
    rec["mezzanine_status"] = "verified" if verification["verified"] else "failed"
    rec["audio_stream_count"] = audit["audio_stream_count"]
    rec["audio_streams_audit"] = audit["audio_streams_audit"]
    rec["audio_routing_mode"] = routing["mode"]
    rec["mezzanine_audio_codec"] = verification["audio_codec"]
    rec["mezzanine_audio_sample_rate"] = verification["audio_sample_rate"]
    rec["mezzanine_audio_channels"] = verification["audio_channels"]
    rec["mezzanine_loudness"] = verification["loudness"]
    if ingest_result.get("quarantine_reevaluation") is not None:
        rec["quarantine_reevaluation"] = ingest_result["quarantine_reevaluation"]

    data[raw_drive_id] = rec
    tmp_p = cat_p.with_suffix(".json.tmp")
    tmp_p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp_p.replace(cat_p)
    return rec


def main() -> int:
    parser = argparse.ArgumentParser(
        description="FOX40 Broadcast Archive - Pre-Render Mezzanine Audio Normalization & Remux Ingest"
    )
    parser.add_argument("--local-file", type=str, default=None, help="Ingest a single local media file")
    parser.add_argument("--output", type=str, default=None, help="Output .mov path when using --local-file")
    parser.add_argument("--catalog", type=str, default=str(DEFAULT_CATALOG_PATH), help="Path to vault_75_audit_results.json")
    parser.add_argument(
        "--mezzanine-folder-id",
        type=str,
        default=os.environ.get("FOX40_MEZZANINE_DRIVE_FOLDER_ID", ""),
        help="Dedicated Google Drive folder ID for mezzanine uploads (raw masters remain read-only)",
    )
    parser.add_argument("--probe-mode", choices=("full", "multi-window"), default="full", help="Audio audit probe mode")
    parser.add_argument("--only-quarantined", action="store_true", help="Only process the 16 near-silent XDCAM reels")
    parser.add_argument("--drive-id", type=str, default=None, help="Process only a specific raw Drive ID from catalog")
    parser.add_argument("--limit", type=int, default=None, help="Maximum number of catalog reels to process")
    parser.add_argument("--skip-upload", action="store_true", help="Skip Google Drive upload (keep local mezzanine)")
    parser.add_argument("--keep-local", action="store_true", help="Keep local downloaded raw & mezzanine files")
    parser.add_argument("--dry-run", action="store_true", help="List matching reels without downloading or remuxing")
    args = parser.parse_args()

    if args.local_file:
        in_path = pathlib.Path(args.local_file)
        out_path = pathlib.Path(args.output) if args.output else in_path.with_name(mezzanine_filename_for(in_path.name))
        result = ingest_local_file(in_path, out_path, probe_mode=args.probe_mode)
        print(json.dumps(result, indent=2))
        return 0 if result["verification"]["verified"] else 1

    catalog_path = pathlib.Path(args.catalog)
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    items = list(catalog.items())

    if args.drive_id:
        items = [(k, v) for k, v in items if k == args.drive_id]
    if args.only_quarantined:
        items = [(k, v) for k, v in items if is_quarantined_xdcam_reel(v.get("drive_name", ""))]
    if args.limit is not None:
        items = items[: args.limit]

    if args.dry_run:
        print(f"Dry run: {len(items)} reels matched:")
        for raw_id, rec in items:
            q_tag = " [QUARANTINED-XDCAM]" if is_quarantined_xdcam_reel(rec.get("drive_name", "")) else ""
            print(f"  - {rec.get('drive_name')} ({raw_id}){q_tag}")
        return 0

    if not args.skip_upload and not args.mezzanine_folder_id:
        print(
            "[!] Provide --mezzanine-folder-id (or FOX40_MEZZANINE_DRIVE_FOLDER_ID) "
            "or pass --skip-upload for local-only ingest.",
            file=sys.stderr,
        )
        return 2

    work_root = DEFAULT_WORK_ROOT
    work_root.mkdir(parents=True, exist_ok=True)
    failures = 0

    for idx, (raw_id, rec) in enumerate(items, 1):
        dname = rec.get("drive_name", f"{raw_id}.mov")
        if rec.get("mezzanine_status") == "verified" and rec.get("mezzanine_drive_id"):
            print(f"[{idx}/{len(items)}] SKIP (already verified mezzanine): {dname}", flush=True)
            continue

        reel_dir = work_root / raw_id
        raw_local = reel_dir / dname
        mezz_local = reel_dir / mezzanine_filename_for(dname)
        t0 = time.time()
        try:
            print(f"[{idx}/{len(items)}] Downloading raw master {dname} ({raw_id})...", flush=True)
            download_raw_from_drive(raw_id, raw_local)

            result = ingest_local_file(raw_local, mezz_local, drive_name=dname, probe_mode=args.probe_mode)
            ver = result["verification"]
            if not ver["verified"]:
                failures += 1
                print(f"  [!] Verification failed for {dname}: {ver['errors']}", flush=True)

            mezz_drive_id = None
            if ver["verified"] and not args.skip_upload:
                print(f"  [*] Uploading verified mezzanine {mezz_local.name}...", flush=True)
                mezz_drive_id = upload_mezzanine_to_drive(mezz_local, args.mezzanine_folder_id)

            update_catalog_entry(
                catalog_path,
                raw_id,
                result,
                mezzanine_drive_id=mezz_drive_id,
                mezzanine_folder_id=args.mezzanine_folder_id or None,
            )
            elapsed = round(time.time() - t0, 1)
            print(
                f"  [OK] {dname} ({elapsed}s): mode={result['routing']['mode']} "
                f"lufs={ver['loudness'].get('integrated_lufs')} tp={ver['loudness'].get('true_peak_dbtp')} "
                f"mezz_id={mezz_drive_id}",
                flush=True,
            )
        except Exception as exc:
            failures += 1
            print(f"  [!] ERROR ingesting {dname} ({raw_id}): {exc}", flush=True)
        finally:
            if not args.keep_local:
                shutil.rmtree(reel_dir, ignore_errors=True)

    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
