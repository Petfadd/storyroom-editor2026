"""Refuse to write into the locked reference collection.

Every renderer, exporter and helper asks `assert_writable()` before it creates or
replaces a file. Writing a *new* MP4 beside the references is refused because the
locked folder must contain exactly the eleven approved videos, and a same-named
render could otherwise stand in for an original.

The guard is deliberately blunt: it does not try to guess intent.
"""
from __future__ import annotations

from pathlib import Path

BASE = Path(__file__).resolve().parent
REFERENCE_DIR = BASE / 'motion_graphics_reference_videos'


class LockedReferenceError(PermissionError):
    """Raised when something tries to write into the locked reference collection."""


def is_reference_path(path) -> bool:
    """True when `path` sits inside the locked collection."""
    try:
        target = Path(path).resolve()
    except (OSError, TypeError):
        return False
    try:
        reference = REFERENCE_DIR.resolve()
    except OSError:
        return False
    return target == reference or reference in target.parents


def assert_writable(path) -> Path:
    """Return `path` unchanged, or raise if it is inside the locked collection."""
    if is_reference_path(path):
        raise LockedReferenceError(
            f'{path} is inside the locked motion-graphics reference collection. '
            'Those eleven videos are the approved design standard and are never written. '
            'Write the render somewhere else, for example demos/motion_graphics_renders/.')
    return Path(path)


def guard_ffmpeg_outputs(args) -> None:
    """Raise if an ffmpeg argv writes its output into the locked collection.

    ffmpeg takes the output as the last argument, so that is what is checked. Inputs
    that merely *read* a reference are fine.
    """
    args = list(args or [])
    if not args:
        return
    # skip a trailing option's value-less terminator
    candidate = args[-1]
    if not isinstance(candidate, str) or candidate.startswith('-'):
        return
    if candidate in ('-', '/dev/null', 'NUL'):
        return
    assert_writable(candidate)
