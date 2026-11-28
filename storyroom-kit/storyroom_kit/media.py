"""FFmpeg: found on the PATH, from `ffmpeg-binaries`, or from Storyroom's bundled `imageio_ffmpeg`."""
from __future__ import annotations

import importlib.util
import os
import shutil
import tempfile
from pathlib import Path


def _expose_as_ffmpeg_on_path(exe: Path) -> str:
    """Ensure `shutil.which('ffmpeg')` also resolves when `imageio_ffmpeg` uses a versioned binary name."""
    shim_dir = Path(tempfile.gettempdir()) / "storyroom-kit-ffmpeg-bin"
    try:
        shim_dir.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            shim = shim_dir / "ffmpeg.cmd"
            body = f'@echo off\r\n"{exe}" %*\r\n'
            if not shim.is_file() or shim.read_text(encoding="utf-8", errors="ignore") != body:
                shim.write_text(body, encoding="utf-8")
        else:
            shim = shim_dir / "ffmpeg"
            if not shim.exists():
                try:
                    shim.symlink_to(exe)
                except OSError:
                    shutil.copy2(exe, shim)
                    shim.chmod(0o755)
        cur = os.environ.get("PATH", "")
        if str(shim_dir) not in cur.split(os.pathsep):
            os.environ["PATH"] = str(shim_dir) + os.pathsep + cur
    except OSError:
        pass
    return str(exe)


def ensure_ffmpeg() -> str:
    """The ffmpeg to use; puts the bundled one on the PATH (for the engine and worker processes) when needed."""
    env = os.environ.get("STORYROOM_FFMPEG")
    if env and Path(env).is_file():
        return _expose_as_ffmpeg_on_path(Path(env).resolve())
    found = shutil.which("ffmpeg")
    if found and shutil.which("ffprobe"):
        return found
    spec = importlib.util.find_spec("ffmpeg")
    if spec and spec.submodule_search_locations:
        for loc in spec.submodule_search_locations:
            b = Path(loc) / "binaries"
            if (b / "ffmpeg").is_file() or (b / "ffmpeg.exe").is_file():
                os.environ["PATH"] = str(b) + os.pathsep + os.environ.get("PATH", "")
                return shutil.which("ffmpeg") or str(b / "ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            os.environ.setdefault("STORYROOM_FFMPEG", str(exe))
            return _expose_as_ffmpeg_on_path(Path(exe).resolve())
    except Exception:
        pass
    raise RuntimeError("FFmpeg was not found. Install it (macOS: brew install ffmpeg) or: pip install \"storyroom-kit[ffmpeg]\". "
                       "You can also point STORYROOM_FFMPEG at an ffmpeg file.")
