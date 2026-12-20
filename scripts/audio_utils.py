"""Shared per-stream audio auditing and dynamic FFmpeg audio routing helpers.

Used by:
- scripts/audit_all_74_vault_reels.py
- scripts/inspect_bloopers_and_fire.py
- scripts/build_launch_wave1_videos.py
- scripts/build_distribution_pack.py
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
import pathlib
import re
import shutil
import subprocess
from typing import Any, Dict, List, Optional, Sequence, Tuple


NOISE_FLOOR_DB = -70.0
DEFAULT_WINDOW_SEC = 30.0
MULTI_WINDOW_MIN_DURATION_SEC = 90.0
LOUDNORM_FILTER = "loudnorm=I=-16:TP=-1.5:LRA=11"
STEREO_SILENCE_SOURCE = "anullsrc=r=48000:cl=stereo"

_MEAN_VOL_RE = re.compile(r"mean_volume:\s*([-\d.]+)\s*dB")
_MAX_VOL_RE = re.compile(r"max_volume:\s*([-\d.]+)\s*dB")
_DB_NUM_RE = re.compile(r"([-\d.]+)")


def get_ffmpeg_bin() -> str:
    return shutil.which("ffmpeg") or (
        r"C:\ProgramData\chocolatey\bin\ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    )


def get_ffprobe_bin() -> str:
    return shutil.which("ffprobe") or (
        r"C:\ProgramData\chocolatey\bin\ffprobe.exe" if os.name == "nt" else "ffprobe"
    )


def parse_volume_db(value: Any) -> Optional[float]:
    """Parse a volumedetect string like '-27.0 dB' or numeric value into a float."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = _DB_NUM_RE.search(str(value))
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


def format_volume_db(value: Optional[float]) -> Optional[str]:
    """Format a float dB measurement to match legacy volumedetect strings."""
    if value is None:
        return None
    return f"{value:.1f} dB"


def compute_sample_windows(
    duration_sec: float,
    window_sec: float = DEFAULT_WINDOW_SEC,
) -> List[Tuple[float, float]]:
    """Compute volume-probing windows (start_sec, duration_sec) for a media file.

    For reels longer than 90 seconds, returns three evenly spaced 30-second
    windows (start, middle, end) so mid-reel dialogue and clipping are detected.
    For shorter reels, returns a single window covering up to ``window_sec``.
    """
    dur = float(duration_sec or 0.0)
    if dur <= 0.0:
        return []

    win = float(window_sec)
    if dur > MULTI_WINDOW_MIN_DURATION_SEC:
        start_win = (0.0, win)
        mid_start = max(0.0, (dur - win) / 2.0)
        end_start = max(0.0, dur - win)
        return [
            start_win,
            (round(mid_start, 3), win),
            (round(end_start, 3), win),
        ]

    if dur <= win:
        return [(0.0, round(dur, 3))]

    ss = min(5.0, max(0.0, dur * 0.1))
    actual_t = min(win, max(0.1, dur - ss))
    return [(round(ss, 3), round(actual_t, 3))]


def _parse_volumedetect_stderr(stderr_text: str) -> Tuple[Optional[float], Optional[float]]:
    mean_match = _MEAN_VOL_RE.search(stderr_text)
    max_match = _MAX_VOL_RE.search(stderr_text)
    mean_db = float(mean_match.group(1)) if mean_match else None
    max_db = float(max_match.group(1)) if max_match else None
    return mean_db, max_db


def measure_stream_windows(
    media_path: os.PathLike[str] | str,
    audio_index: int,
    windows: Sequence[Tuple[float, float]],
    extra_af: Optional[str] = None,
    ffmpeg_bin: Optional[str] = None,
) -> Tuple[Optional[float], Optional[float], List[Dict[str, Any]]]:
    """Run FFmpeg volumedetect across one or more windows for ``0:a:<audio_index>``.

    Aggregates across windows by taking the maximum ``mean_volume`` (so mid-reel
    dialogue is not masked by silent intros/outros) and maximum ``max_volume``
    (so clipping anywhere in the sampled windows is surfaced).
    """
    ffmpeg = ffmpeg_bin or get_ffmpeg_bin()
    af = f"{extra_af},volumedetect" if extra_af else "volumedetect"
    window_results: List[Dict[str, Any]] = []
    mean_vals: List[float] = []
    max_vals: List[float] = []

    for ss, win_t in windows:
        cmd = [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-ss",
            f"{ss:.3f}",
            "-t",
            f"{win_t:.3f}",
            "-i",
            str(media_path),
            "-map",
            f"0:a:{audio_index}",
            "-vn",
            "-sn",
            "-dn",
            "-af",
            af,
            "-f",
            "null",
            os.devnull,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        w_mean, w_max = _parse_volumedetect_stderr(res.stderr)
        if w_mean is not None:
            mean_vals.append(w_mean)
        if w_max is not None:
            max_vals.append(w_max)
        window_results.append(
            {
                "start_sec": round(ss, 2),
                "duration_sec": round(win_t, 2),
                "mean_volume": format_volume_db(w_mean),
                "max_volume": format_volume_db(w_max),
                "mean_volume_db": w_mean,
                "max_volume_db": w_max,
            }
        )

    agg_mean = max(mean_vals) if mean_vals else None
    agg_max = max(max_vals) if max_vals else None
    return agg_mean, agg_max, window_results


def probe_media_metadata(
    media_path: os.PathLike[str] | str,
    ffprobe_bin: Optional[str] = None,
) -> Dict[str, Any]:
    """Run ffprobe and return parsed format + streams JSON metadata."""
    ffprobe = ffprobe_bin or get_ffprobe_bin()
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-print_format",
        "json",
        str(media_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(res.stdout)


def _classify_channel_mode(
    channels: int,
    is_active: bool,
    channel_volumes: Sequence[Dict[str, Any]],
) -> str:
    if channels <= 0:
        return "none"
    if channels == 1:
        return "mono" if is_active else "silent"
    if channels == 2:
        if len(channel_volumes) == 2:
            c0_active = bool(channel_volumes[0].get("is_active"))
            c1_active = bool(channel_volumes[1].get("is_active"))
            if c0_active and c1_active:
                return "stereo"
            if c0_active and not c1_active:
                return "left_only"
            if c1_active and not c0_active:
                return "right_only"
            return "silent"
        return "stereo" if is_active else "silent"
    return "multi" if is_active else "silent"


def probe_audio_streams(
    media_path: os.PathLike[str] | str,
    probe_meta: Optional[Dict[str, Any]] = None,
    noise_floor_db: float = NOISE_FLOOR_DB,
    window_sec: float = DEFAULT_WINDOW_SEC,
    ffprobe_bin: Optional[str] = None,
    ffmpeg_bin: Optional[str] = None,
) -> Dict[str, Any]:
    """Inspect every ``codec_type == 'audio'`` stream in ``media_path``.

    Records ``audio_stream_count`` and per-stream metrics (stream index, codec,
    channel count, sample rate, mean/max volume across 1 or 3 windows, and
    per-channel levels on 2-channel streams).
    """
    meta = probe_meta if probe_meta is not None else probe_media_metadata(media_path, ffprobe_bin=ffprobe_bin)
    fmt = meta.get("format", {}) or {}
    streams = meta.get("streams", []) or []
    dur = float(fmt.get("duration", 0.0) or 0.0)

    raw_audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    windows = compute_sample_windows(dur, window_sec=window_sec)

    audited_streams: List[Dict[str, Any]] = []
    for audio_idx, s in enumerate(raw_audio_streams):
        stream_dur = dur
        if stream_dur <= 0.0:
            stream_dur = float(s.get("duration", 0.0) or 0.0)
        stream_windows = windows if windows else compute_sample_windows(stream_dur, window_sec=window_sec)

        channels = int(s.get("channels") or 0)
        sample_rate_raw = s.get("sample_rate")
        sample_rate = int(sample_rate_raw) if sample_rate_raw not in (None, "") else None
        codec = s.get("codec_name")
        channel_layout = s.get("channel_layout")
        stream_index = s.get("index", audio_idx)

        mean_db: Optional[float] = None
        max_db: Optional[float] = None
        win_stats: List[Dict[str, Any]] = []
        channel_volumes: List[Dict[str, Any]] = []

        if stream_windows:
            mean_db, max_db, win_stats = measure_stream_windows(
                media_path,
                audio_idx,
                stream_windows,
                ffmpeg_bin=ffmpeg_bin,
            )

            if channels == 2:
                for ch_idx in (0, 1):
                    ch_mean, ch_max, _ = measure_stream_windows(
                        media_path,
                        audio_idx,
                        stream_windows,
                        extra_af=f"pan=mono|c0=c{ch_idx}",
                        ffmpeg_bin=ffmpeg_bin,
                    )
                    ch_active = ch_mean is not None and ch_mean > noise_floor_db
                    channel_volumes.append(
                        {
                            "channel": ch_idx,
                            "mean_volume": format_volume_db(ch_mean),
                            "max_volume": format_volume_db(ch_max),
                            "mean_volume_db": ch_mean,
                            "max_volume_db": ch_max,
                            "is_active": ch_active,
                        }
                    )

        is_active = mean_db is not None and mean_db > noise_floor_db
        if channels == 2 and channel_volumes:
            # If either channel individually exceeds the noise floor, treat the stream as active
            # even when a silent second channel drags down the combined average.
            if any(ch["is_active"] for ch in channel_volumes):
                is_active = True

        channel_mode = _classify_channel_mode(channels, is_active, channel_volumes)

        audited_streams.append(
            {
                "stream_index": stream_index,
                "audio_index": audio_idx,
                "codec": codec,
                "channels": channels,
                "sample_rate": sample_rate,
                "channel_layout": channel_layout,
                "mean_volume": format_volume_db(mean_db),
                "max_volume": format_volume_db(max_db),
                "mean_volume_db": mean_db,
                "max_volume_db": max_db,
                "is_active": is_active,
                "channel_mode": channel_mode,
                "channel_volumes": channel_volumes,
                "windows": win_stats,
            }
        )

    active_indices = [s["audio_index"] for s in audited_streams if s["is_active"]]
    return {
        "audio_stream_count": len(audited_streams),
        "audio_streams": audited_streams,
        "active_audio_stream_indices": active_indices,
    }


def summarize_primary_audio(audio_audit: Dict[str, Any]) -> Dict[str, Any]:
    """Return legacy top-level summary fields for backward-compatible catalog JSON."""
    streams = audio_audit.get("audio_streams") or []
    if not streams:
        return {
            "audio_codec": None,
            "audio_channels": 0,
            "mean_volume": None,
            "max_volume": None,
        }

    primary = next((s for s in streams if s.get("is_active")), streams[0])
    return {
        "audio_codec": primary.get("codec"),
        "audio_channels": primary.get("channels", 0),
        "mean_volume": primary.get("mean_volume"),
        "max_volume": primary.get("max_volume"),
    }


def format_audio_contact_summary(audio_audit: Dict[str, Any]) -> str:
    """Format a concise audio summary string for contact-sheet headers."""
    count = int(audio_audit.get("audio_stream_count") or 0)
    streams = audio_audit.get("audio_streams") or []
    if count == 0 or not streams:
        return "SILENT (0 streams)"

    active = [s for s in streams if s.get("is_active")]
    if not active:
        first = streams[0]
        return (
            f"{count}trk ALL SILENT ({first.get('codec')} {first.get('channels')}ch "
            f"mean {first.get('mean_volume')}, max {first.get('max_volume')})"
        )

    parts = []
    for s in active[:2]:
        mode = s.get("channel_mode", "")
        parts.append(
            f"a:{s['audio_index']} {s.get('codec')} {s.get('channels')}ch[{mode}] "
            f"{s.get('mean_volume')}/{s.get('max_volume')}"
        )
    extra = f" +{len(active) - 2} more" if len(active) > 2 else ""
    return f"{len(active)}/{count} active ({'; '.join(parts)}{extra})"


def load_vault_audit_catalog(
    catalog_path: Optional[os.PathLike[str] | str] = None,
) -> Dict[str, Dict[str, Any]]:
    """Load vault audit metadata keyed by both drive_id and drive_name."""
    if catalog_path is None:
        catalog_path = (
            pathlib.Path(__file__).resolve().parent.parent
            / "catalog"
            / "vault_75_audit_results.json"
        )
    path = pathlib.Path(catalog_path)
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}

    index: Dict[str, Dict[str, Any]] = {}
    if isinstance(raw, dict):
        for drive_id, rec in raw.items():
            if not isinstance(rec, dict):
                continue
            index[drive_id] = rec
            dname = rec.get("drive_name")
            if dname:
                index[dname] = rec
    return index


def _catalog_has_usable_multistream_metadata(catalog_entry: Optional[Dict[str, Any]]) -> bool:
    """Return True if a catalog entry contains enough multi-stream detail to route without probing."""
    if not isinstance(catalog_entry, dict):
        return False
    if "audio_stream_count" not in catalog_entry:
        return False
    count = int(catalog_entry.get("audio_stream_count") or 0)
    if count == 0:
        return True
    streams = catalog_entry.get("audio_streams")
    if not isinstance(streams, list) or len(streams) != count:
        return False
    for s in streams:
        if not isinstance(s, dict):
            return False
        if "audio_index" not in s or "channels" not in s:
            return False
        if s.get("channels") == 2 and not s.get("channel_mode"):
            return False
    return True


@dataclass
class AudioRoute:
    """FFmpeg audio routing decision for segment extraction or clip conversion."""

    mode: str
    extra_inputs: List[str] = field(default_factory=list)
    audio_map: str = "0:a:0"
    audio_filter: str = "aresample=48000"
    uses_filter_complex: bool = False
    needs_shortest: bool = False
    selected_streams: List[int] = field(default_factory=list)
    source: str = "live_probe"


def _append_loudnorm(af: str, normalize_loudness: bool) -> str:
    if not normalize_loudness:
        return af
    return f"{af},{LOUDNORM_FILTER},aresample=48000"


def resolve_audio_routing(
    media_path: Optional[os.PathLike[str] | str],
    catalog_entry: Optional[Dict[str, Any]] = None,
    audio_bed_path: Optional[os.PathLike[str] | str] = None,
    duration_sec: Optional[float] = None,
    force_silent: bool = False,
    normalize_loudness: bool = False,
    noise_floor_db: float = NOISE_FLOOR_DB,
    ffprobe_bin: Optional[str] = None,
    ffmpeg_bin: Optional[str] = None,
) -> AudioRoute:
    """Determine optimal FFmpeg audio inputs, map, and filter chain.

    Uses cached multi-stream metadata from ``catalog_entry`` when available and
    complete; otherwise inspects ``media_path`` live via FFprobe + volumedetect.
    """
    bed_exists = bool(audio_bed_path and pathlib.Path(audio_bed_path).exists())

    # 1. Inspect or load audio stream layout (unless explicitly forced silent)
    audio_audit: Dict[str, Any]
    source_tag = "catalog_cache"
    if force_silent:
        audio_audit = {"audio_stream_count": 0, "audio_streams": [], "active_audio_stream_indices": []}
        source_tag = "forced_silent"
    elif _catalog_has_usable_multistream_metadata(catalog_entry):
        audio_audit = catalog_entry  # type: ignore[assignment]
        source_tag = "catalog_cache"
    elif media_path is not None and pathlib.Path(media_path).exists():
        audio_audit = probe_audio_streams(
            media_path,
            noise_floor_db=noise_floor_db,
            ffprobe_bin=ffprobe_bin,
            ffmpeg_bin=ffmpeg_bin,
        )
        source_tag = "live_probe"
    else:
        audio_audit = {"audio_stream_count": 0, "audio_streams": [], "active_audio_stream_indices": []}
        source_tag = "fallback_silent"

    streams: List[Dict[str, Any]] = list(audio_audit.get("audio_streams") or [])
    active_streams: List[Dict[str, Any]] = []
    for s in streams:
        mean_db = s.get("mean_volume_db")
        if mean_db is None:
            mean_db = parse_volume_db(s.get("mean_volume"))
        ch_vols = s.get("channel_volumes") or []
        is_act = s.get("is_active")
        if is_act is None:
            is_act = (mean_db is not None and mean_db > noise_floor_db) or any(
                bool(ch.get("is_active")) for ch in ch_vols
            )
        if is_act:
            active_streams.append(s)

    # 2. Zero active audio streams -> explicit ambient audio bed OR 48 kHz stereo anullsrc
    if not active_streams:
        if bed_exists:
            extra_in: List[str] = []
            if duration_sec is not None:
                extra_in.extend(["-t", str(duration_sec)])
            extra_in.extend(["-i", str(audio_bed_path)])

            bed_audit = probe_audio_streams(
                audio_bed_path,  # type: ignore[arg-type]
                noise_floor_db=noise_floor_db,
                ffprobe_bin=ffprobe_bin,
                ffmpeg_bin=ffmpeg_bin,
            )
            bed_streams = bed_audit.get("audio_streams") or []
            bed_first = next((s for s in bed_streams if s.get("is_active")), bed_streams[0] if bed_streams else None)
            bed_idx = int(bed_first["audio_index"]) if bed_first else 0
            bed_mode = bed_first.get("channel_mode") if bed_first else "stereo"
            if bed_mode == "left_only" or (bed_first and bed_first.get("channels") == 1):
                bed_af = "aresample=48000,pan=stereo|c0=c0|c1=c0"
            elif bed_mode == "right_only":
                bed_af = "aresample=48000,pan=stereo|c0=c1|c1=c1"
            else:
                bed_af = "aresample=48000"

            return AudioRoute(
                mode="audio_bed",
                extra_inputs=extra_in,
                audio_map=f"1:a:{bed_idx}",
                audio_filter=_append_loudnorm(bed_af, normalize_loudness),
                uses_filter_complex=False,
                needs_shortest=(duration_sec is None),
                selected_streams=[bed_idx],
                source=source_tag,
            )

        extra_in = ["-f", "lavfi"]
        if duration_sec is not None:
            extra_in.extend(["-t", str(duration_sec)])
        extra_in.extend(["-i", STEREO_SILENCE_SOURCE])
        return AudioRoute(
            mode="silent_anullsrc",
            extra_inputs=extra_in,
            audio_map="1:a:0",
            audio_filter="aresample=48000",
            uses_filter_complex=False,
            needs_shortest=(duration_sec is None),
            selected_streams=[],
            source=source_tag,
        )

    # 3. Multiple mono streams (e.g. XDCAM pcm_s16be with 2+ mono tracks)
    mono_streams = [s for s in streams if int(s.get("channels") or 0) == 1]
    active_mono = [s for s in active_streams if int(s.get("channels") or 0) == 1]
    if len(mono_streams) >= 2 and active_mono:
        if len(active_mono) >= 2:
            idx0 = int(active_mono[0]["audio_index"])
            idx1 = int(active_mono[1]["audio_index"])
            chain = f"[0:a:{idx0}][0:a:{idx1}]amerge=inputs=2,aresample=48000"
            if normalize_loudness:
                chain += f",{LOUDNORM_FILTER},aresample=48000"
            chain += "[aout]"
            return AudioRoute(
                mode="merged_dual_mono",
                extra_inputs=[],
                audio_map="[aout]",
                audio_filter=chain,
                uses_filter_complex=True,
                needs_shortest=False,
                selected_streams=[idx0, idx1],
                source=source_tag,
            )

        idx0 = int(active_mono[0]["audio_index"])
        return AudioRoute(
            mode="single_mono_stream",
            extra_inputs=[],
            audio_map=f"0:a:{idx0}",
            audio_filter=_append_loudnorm("aresample=48000,pan=stereo|c0=c0|c1=c0", normalize_loudness),
            uses_filter_complex=False,
            needs_shortest=False,
            selected_streams=[idx0],
            source=source_tag,
        )

    # 4. Active 2-channel stream (distinguish true stereo vs single-channel Betacam SP)
    active_2ch = [s for s in active_streams if int(s.get("channels") or 0) == 2]
    if active_2ch:
        chosen = active_2ch[0]
        idx = int(chosen["audio_index"])
        ch_mode = chosen.get("channel_mode")
        if not ch_mode:
            ch_mode = _classify_channel_mode(2, True, chosen.get("channel_volumes") or [])

        if ch_mode == "left_only":
            return AudioRoute(
                mode="single_channel_left",
                extra_inputs=[],
                audio_map=f"0:a:{idx}",
                audio_filter=_append_loudnorm("aresample=48000,pan=stereo|c0=c0|c1=c0", normalize_loudness),
                uses_filter_complex=False,
                needs_shortest=False,
                selected_streams=[idx],
                source=source_tag,
            )
        if ch_mode == "right_only":
            return AudioRoute(
                mode="single_channel_right",
                extra_inputs=[],
                audio_map=f"0:a:{idx}",
                audio_filter=_append_loudnorm("aresample=48000,pan=stereo|c0=c1|c1=c1", normalize_loudness),
                uses_filter_complex=False,
                needs_shortest=False,
                selected_streams=[idx],
                source=source_tag,
            )
        return AudioRoute(
            mode="native_stereo",
            extra_inputs=[],
            audio_map=f"0:a:{idx}",
            audio_filter=_append_loudnorm("aresample=48000", normalize_loudness),
            uses_filter_complex=False,
            needs_shortest=False,
            selected_streams=[idx],
            source=source_tag,
        )

    # 5. Single mono stream or >2ch multichannel active stream
    chosen = active_streams[0]
    idx = int(chosen["audio_index"])
    channels = int(chosen.get("channels") or 0)
    if channels == 1:
        return AudioRoute(
            mode="single_mono_stream",
            extra_inputs=[],
            audio_map=f"0:a:{idx}",
            audio_filter=_append_loudnorm("aresample=48000,pan=stereo|c0=c0|c1=c0", normalize_loudness),
            uses_filter_complex=False,
            needs_shortest=False,
            selected_streams=[idx],
            source=source_tag,
        )

    return AudioRoute(
        mode="multichannel_downmix",
        extra_inputs=[],
        audio_map=f"0:a:{idx}",
        audio_filter=_append_loudnorm("aresample=48000,aformat=channel_layouts=stereo", normalize_loudness),
        uses_filter_complex=False,
        needs_shortest=False,
        selected_streams=[idx],
        source=source_tag,
    )


def build_ffmpeg_av_args(vf: str, audio_route: AudioRoute) -> List[str]:
    """Build FFmpeg filter + map CLI arguments combining ``vf`` with ``audio_route``."""
    args: List[str] = []
    if audio_route.uses_filter_complex:
        filter_complex = f"[0:v:0]{vf}[vout];{audio_route.audio_filter}"
        args.extend(["-filter_complex", filter_complex, "-map", "[vout]", "-map", audio_route.audio_map])
    else:
        args.extend(
            [
                "-vf",
                vf,
                "-af",
                audio_route.audio_filter,
                "-map",
                "0:v:0",
                "-map",
                audio_route.audio_map,
            ]
        )
    if audio_route.needs_shortest:
        args.append("-shortest")
    return args
