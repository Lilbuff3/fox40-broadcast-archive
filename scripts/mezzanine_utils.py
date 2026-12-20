"""
Shared mezzanine catalog resolution and FFprobe audio inspection utilities
for the FOX40 Broadcast Archive pipeline.
"""

from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
from typing import Any, Dict, Optional, Tuple

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_VAULT_CATALOG_PATH = REPO_ROOT / "catalog" / "vault_75_audit_results.json"
DEFAULT_FFPROBE_BIN = shutil.which("ffprobe") or r"C:\ProgramData\chocolatey\bin\ffprobe.exe"


def load_vault_catalog(
    catalog_path: Optional[pathlib.Path | str] = None,
) -> Dict[str, Dict[str, Any]]:
    """Loads catalog/vault_75_audit_results.json safely, returning {} if missing."""
    path = pathlib.Path(catalog_path) if catalog_path else DEFAULT_VAULT_CATALOG_PATH
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def resolve_source_asset(
    drive_id: str,
    raw_name: str,
    catalog_path: Optional[pathlib.Path | str] = None,
    prefer_mezzanine: bool = True,
    catalog: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Tuple[str, str, bool]:
    """
    Resolves a raw vault Drive ID to its verified mezzanine Drive ID & filename
    when available in vault_75_audit_results.json.

    Falls back gracefully to (drive_id, raw_name, False) for un-ingested raw
    files, ad-hoc clips not in the catalog, or when prefer_mezzanine=False.
    """
    if not prefer_mezzanine:
        return drive_id, raw_name, False

    entries = catalog if catalog is not None else load_vault_catalog(catalog_path)
    rec = entries.get(drive_id)
    if not rec:
        for candidate in entries.values():
            if candidate.get("raw_drive_id") == drive_id or candidate.get("drive_id") == drive_id:
                rec = candidate
                break

    if not rec:
        return drive_id, raw_name, False

    mezz_id = rec.get("mezzanine_drive_id")
    mezz_status = rec.get("mezzanine_status")
    if mezz_id and mezz_status in (None, "verified"):
        mezz_name = rec.get("mezzanine_filename") or f"{pathlib.Path(raw_name).stem}__MEZZ_48k_24b_ST.mov"
        return str(mezz_id), str(mezz_name), True

    return drive_id, raw_name, False


def probe_audio_summary(
    media_path: pathlib.Path | str,
    ffprobe_bin: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Inspects all audio streams in a local media file via ffprobe.
    Returns stream count, first-stream channels/sample_rate/codec, and duration.
    """
    probe_bin = ffprobe_bin or DEFAULT_FFPROBE_BIN
    cmd = [
        probe_bin,
        "-v", "error",
        "-show_format",
        "-show_streams",
        "-of", "json",
        str(media_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    meta = json.loads(res.stdout)
    streams = meta.get("streams", [])
    fmt = meta.get("format", {})
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    video_streams = [s for s in streams if s.get("codec_type") == "video"]

    duration = float(fmt.get("duration", 0.0) or 0.0)
    if duration <= 0.0 and video_streams:
        duration = float(video_streams[0].get("duration", 0.0) or 0.0)

    first_audio = audio_streams[0] if audio_streams else None
    return {
        "audio_stream_count": len(audio_streams),
        "channels": int(first_audio.get("channels", 0) or 0) if first_audio else 0,
        "sample_rate": int(first_audio.get("sample_rate", 0) or 0) if first_audio else 0,
        "codec_name": first_audio.get("codec_name") if first_audio else None,
        "duration_sec": round(duration, 3),
    }
