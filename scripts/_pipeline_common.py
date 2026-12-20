"""
Shared cross-platform runtime helpers for FOX40 Broadcast Archive pipeline scripts.

Provides lazy (zero import-time I/O) resolution for:
- External binaries (ffmpeg, ffprobe, gdrive)
- Working directories via CLI flags or FOX40_WORK_DIR
- Cross-platform font discovery and FFmpeg drawtext/ass path escaping
- Atomic JSON writes via temp file + os.replace()
- Portable POSIX relative manifest paths
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import tempfile
from typing import Iterable, Optional

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEVNULL = os.devnull

_FONT_CANDIDATES: dict[str, tuple[str, ...]] = {
    "impact": (
        "impact.ttf",
        "Impact.ttf",
        "LiberationSansNarrow-Bold.ttf",
        "DejaVuSansCondensed-Bold.ttf",
        "FreeSansBold.ttf",
        "LiberationSans-Bold.ttf",
        "arialbd.ttf",
        "Arial Bold.ttf",
        "DejaVuSans-Bold.ttf",
    ),
    "black": (
        "ariblk.ttf",
        "Arial Black.ttf",
        "LiberationSans-Bold.ttf",
        "FreeSansBold.ttf",
        "DejaVuSans-Bold.ttf",
        "arialbd.ttf",
    ),
    "bold": (
        "arialbd.ttf",
        "Arial Bold.ttf",
        "LiberationSans-Bold.ttf",
        "FreeSansBold.ttf",
        "DejaVuSans-Bold.ttf",
        "Helvetica.ttc",
    ),
    "regular": (
        "arial.ttf",
        "Arial.ttf",
        "LiberationSans-Regular.ttf",
        "FreeSans.ttf",
        "DejaVuSans.ttf",
        "Helvetica.ttc",
    ),
    "mono": (
        "consolab.ttf",
        "Consolas Bold.ttf",
        "LiberationMono-Bold.ttf",
        "FreeMonoBold.ttf",
        "DejaVuSansMono-Bold.ttf",
        "Menlo.ttc",
        "Courier New Bold.ttf",
        "DejaVuSansMono.ttf",
    ),
    "lucida": (
        "lucon.ttf",
        "LucidaConsole.ttf",
        "LiberationMono-Regular.ttf",
        "FreeMono.ttf",
        "DejaVuSansMono.ttf",
        "Menlo.ttc",
        "Courier New.ttf",
        "consolab.ttf",
    ),
}


def resolve_binary(
    name: str,
    env_var: Optional[str] = None,
    extra_candidates: Optional[Iterable[str]] = None,
) -> str:
    """Resolve an executable path via env var, PATH, or optional platform candidates."""
    if env_var:
        override = os.environ.get(env_var)
        if override:
            return override

    found = shutil.which(name)
    if found:
        return found

    if extra_candidates:
        for candidate in extra_candidates:
            if candidate and pathlib.Path(candidate).exists():
                return str(candidate)

    if os.name == "nt":
        choco = pathlib.Path(r"C:\ProgramData\chocolatey\bin") / f"{name}.exe"
        if choco.exists():
            return str(choco)

    return name


def get_ffmpeg_bin() -> str:
    return resolve_binary("ffmpeg", env_var="FOX40_FFMPEG_BIN")


def get_ffprobe_bin() -> str:
    return resolve_binary("ffprobe", env_var="FOX40_FFPROBE_BIN")


def get_gdrive_bin() -> str:
    return resolve_binary("gdrive", env_var="FOX40_GDRIVE_BIN")


def resolve_work_dir(
    default_subdir: str,
    cli_work_dir: Optional[str | os.PathLike[str]] = None,
    env_var: str = "FOX40_WORK_DIR",
) -> pathlib.Path:
    """
    Resolve a working directory without creating it on disk.

    Precedence:
    1. Explicit cli_work_dir argument (--work-dir)
    2. Environment variable (FOX40_WORK_DIR)
    3. System temp directory / default_subdir
    """
    if cli_work_dir:
        return pathlib.Path(cli_work_dir).expanduser()

    env_val = os.environ.get(env_var)
    if env_val:
        return pathlib.Path(env_val).expanduser()

    return pathlib.Path(tempfile.gettempdir()) / default_subdir


def ensure_dir(path: str | os.PathLike[str]) -> pathlib.Path:
    """Create directory (and parents) at runtime and return it as a Path."""
    p = pathlib.Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def _iter_font_search_dirs(font_dir: Optional[str | os.PathLike[str]] = None) -> list[pathlib.Path]:
    dirs: list[pathlib.Path] = []
    seen: set[pathlib.Path] = set()

    def _add(p: Optional[str | os.PathLike[str]]) -> None:
        if not p:
            return
        path = pathlib.Path(p).expanduser()
        if path not in seen and path.is_dir():
            seen.add(path)
            dirs.append(path)

    # 1. Explicit --font-dir CLI argument
    _add(font_dir)

    # 2. FOX40_FONT_DIR environment variable (supports os.pathsep-separated paths)
    env_fonts = os.environ.get("FOX40_FONT_DIR")
    if env_fonts:
        for entry in env_fonts.split(os.pathsep):
            _add(entry.strip())

    # 3. Repo-bundled font directories
    _add(REPO_ROOT / "assets" / "fonts")
    _add(REPO_ROOT / "fonts")

    # 4. OS font directories
    if os.name == "nt":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        _add(pathlib.Path(windir) / "Fonts")
        _add(pathlib.Path.home() / "AppData" / "Local" / "Microsoft" / "Windows" / "Fonts")
    else:
        # macOS
        _add("/System/Library/Fonts")
        _add("/System/Library/Fonts/Supplemental")
        _add("/Library/Fonts")
        _add(pathlib.Path.home() / "Library" / "Fonts")
        # Linux / BSD
        _add("/usr/share/fonts")
        _add("/usr/local/share/fonts")
        _add(pathlib.Path.home() / ".local" / "share" / "fonts")
        _add(pathlib.Path.home() / ".fonts")

    return dirs


def _index_font_dir(root: pathlib.Path) -> dict[str, pathlib.Path]:
    """Return a lowercase-filename -> Path mapping for font files under root."""
    index: dict[str, pathlib.Path] = {}
    try:
        for dirpath, _dirnames, filenames in os.walk(root):
            for fname in filenames:
                low = fname.lower()
                if low.endswith((".ttf", ".otf", ".ttc")) and low not in index:
                    index[low] = pathlib.Path(dirpath) / fname
    except OSError:
        pass
    return index


def resolve_font_path(
    name: str = "bold",
    font_dir: Optional[str | os.PathLike[str]] = None,
) -> Optional[pathlib.Path]:
    """
    Resolve a logical font style ('impact', 'black', 'bold', 'regular', 'mono', 'lucida')
    or explicit filename across --font-dir, FOX40_FONT_DIR, repo-bundled fonts, and OS font dirs.
    """
    direct = pathlib.Path(name)
    if direct.is_file():
        return direct

    candidates = list(_FONT_CANDIDATES.get(name.lower(), ()))
    if not candidates:
        candidates = [name]
    # Append generic bold fallback at the end if not already present
    for fb in _FONT_CANDIDATES["bold"]:
        if fb not in candidates:
            candidates.append(fb)

    search_dirs = _iter_font_search_dirs(font_dir=font_dir)
    for d in search_dirs:
        # Fast direct lookup first
        for cand in candidates:
            p = d / cand
            if p.is_file():
                return p
        # Recursive lookup for nested OS font trees (e.g. /usr/share/fonts/truetype/...)
        idx = _index_font_dir(d)
        for cand in candidates:
            hit = idx.get(cand.lower())
            if hit and hit.is_file():
                return hit

    return None


def load_font(
    name: str = "bold",
    size: int = 24,
    font_dir: Optional[str | os.PathLike[str]] = None,
):
    """Load a Pillow TrueType font cross-platform, falling back cleanly to Pillow's default font."""
    from PIL import ImageFont

    font_path = resolve_font_path(name, font_dir=font_dir)
    if font_path is not None:
        try:
            return ImageFont.truetype(str(font_path), size)
        except OSError:
            pass

    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def escape_ffmpeg_filter_path(path: str | os.PathLike[str]) -> str:
    """
    Escape a filesystem path for FFmpeg filter options like drawtext fontfile='...'
    and ass='...' on both Windows (drive colon escaping) and POSIX.
    """
    text = str(path).replace("\\", "/")
    text = text.replace(":", r"\:")
    text = text.replace("'", r"\'")
    return text


def ffmpeg_fontfile_option(
    name: str = "bold",
    font_dir: Optional[str | os.PathLike[str]] = None,
) -> str:
    """
    Return a drawtext `fontfile='<escaped>':` prefix if a font file is resolved,
    or an empty string so FFmpeg can fall back to fontconfig.
    """
    font_path = resolve_font_path(name, font_dir=font_dir)
    if font_path is None:
        return ""
    return f"fontfile='{escape_ffmpeg_filter_path(font_path)}':"


def atomic_write_json(
    path: str | os.PathLike[str],
    data,
    indent: int = 2,
    trailing_newline: bool = True,
) -> pathlib.Path:
    """Atomically write JSON to `path` via a sibling temp file and os.replace()."""
    target = pathlib.Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=indent)
    if trailing_newline:
        payload += "\n"

    fd, tmp_name = tempfile.mkstemp(
        dir=str(target.parent),
        prefix=f".{target.name}.",
        suffix=".tmp",
    )
    tmp_path = pathlib.Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return target


def to_portable_relpath(
    path: str | os.PathLike[str],
    root: str | os.PathLike[str],
) -> str:
    """Convert `path` under `root` into a portable POSIX-style relative path."""
    p = pathlib.Path(path)
    r = pathlib.Path(root)
    try:
        rel = p.resolve().relative_to(r.resolve())
        return rel.as_posix()
    except ValueError:
        return p.as_posix()


def resolve_manifest_path(
    entry_path: str | os.PathLike[str],
    work_dir: str | os.PathLike[str],
) -> pathlib.Path:
    """Resolve a manifest asset path against `work_dir` (handling relative POSIX paths)."""
    raw = str(entry_path)
    p = pathlib.Path(raw)
    if p.is_absolute():
        return p
    return pathlib.Path(work_dir) / pathlib.PurePosixPath(raw.replace("\\", "/"))


def clamp_seek_timestamp(ts: float, duration: float, margin: float = 0.5) -> float:
    """Clamp a seek timestamp safely within [0.0, max(0.0, duration - effective_margin)]."""
    if duration <= 0.0:
        return 0.0
    effective_margin = min(margin, duration * 0.1)
    upper = max(0.0, duration - effective_margin)
    return max(0.0, min(upper, ts))
