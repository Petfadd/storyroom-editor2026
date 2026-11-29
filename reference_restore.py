"""Restore the locked motion-graphics reference collection.

The eleven videos are the design standard, so they must survive a clone that lost
them, a bad merge, or a machine that never had them. Restore copies the original
bytes back and refuses anything that does not match the recorded checksums.

Two sources, tried in order:
  1. `data/reference_media/motion_graphics_reference_videos.zip` shipped with the pack;
  2. the archive committed at the repository root.

A restored file is verified against `reference_registry.json` before it is accepted,
so a corrupted or substituted archive cannot be installed as the design standard.
"""
from __future__ import annotations

import hashlib
import shutil
import tempfile
import zipfile
from pathlib import Path

import reference_lock

BASE = Path(__file__).resolve().parent
PRIMARY_ARCHIVE = BASE / 'data' / 'reference_media' / 'motion_graphics_reference_videos.zip'
REPO_ARCHIVE = BASE / 'motion_graphics_reference_videos.zip'


def _candidates() -> list[Path]:
    return [p for p in (PRIMARY_ARCHIVE, REPO_ARCHIVE) if p.is_file()]


def _verify_member(name: str, data: bytes, locked: dict) -> tuple[bool, str]:
    entry = locked.get(name)
    if not entry:
        return False, 'not in the locked collection'
    if len(data) != entry.get('bytes'):
        return False, f'size {len(data)} != {entry.get("bytes")}'
    digest = hashlib.sha256(data).hexdigest()
    if digest != entry.get('sha256'):
        return False, 'checksum differs from the locked original'
    return True, ''


def restore(force: bool = False) -> dict:
    """Put every locked reference back. Returns a report; never raises on a bad archive."""
    locked = (reference_lock.load_registry().get('references') or {})
    if not locked:
        return {'ok': False, 'restored': 0, 'skipped': [], 'errors': ['no reference registry']}

    target = reference_lock.REFERENCE_DIR
    target.mkdir(parents=True, exist_ok=True)

    missing = [n for n in locked if force or not (target / n).is_file()]
    if not missing:
        return {'ok': True, 'restored': 0, 'skipped': [], 'errors': [],
                'detail': 'every reference is already present'}

    archives = _candidates()
    if not archives:
        return {'ok': False, 'restored': 0, 'skipped': missing, 'errors': [
            'No reference archive is available. Place '
            'motion_graphics_reference_videos.zip in data/reference_media/ or at the '
            'repository root, then restore again.']}

    errors: list[str] = []
    restored: list[str] = []

    for archive in archives:
        try:
            with zipfile.ZipFile(archive) as zf:
                members = {Path(n).name: n for n in zf.namelist() if n.lower().endswith('.mp4')}
                pending = [n for n in missing if n not in restored]
                if not pending:
                    break
                for name in pending:
                    member = members.get(name)
                    if member is None:
                        continue
                    data = zf.read(member)
                    ok, why = _verify_member(name, data, locked)
                    if not ok:
                        errors.append(f'{archive.name}: {name} rejected ({why})')
                        continue
                    destination = target / name
                    if destination.exists() and not force:
                        continue
                    with tempfile.NamedTemporaryFile(dir=target, delete=False) as tmp:
                        tmp.write(data)
                        temp_name = tmp.name
                    Path(temp_name).replace(destination)
                    restored.append(name)
        except (OSError, zipfile.BadZipFile) as exc:
            errors.append(f'{archive.name}: {exc}')

    still_missing = [n for n in missing if n not in restored]
    report = {
        'ok': not still_missing,
        'restored': len(restored),
        'restored_files': restored,
        'skipped': still_missing,
        'errors': errors,
        'sources_tried': [p.name for p in archives],
    }
    if still_missing:
        report['detail'] = (
            f'{len(still_missing)} of {len(locked)} reference videos could not be restored. '
            'Nothing unverified was written.')
    else:
        report['detail'] = f'All {len(locked)} reference videos verified against the lock.'
    return report


def status() -> dict:
    result = reference_lock.verify()
    result['archive_present'] = bool(_candidates())
    result['archive_paths'] = [str(p.relative_to(BASE)) for p in _candidates()]
    return result


if __name__ == '__main__':
    import argparse
    import json
    ap = argparse.ArgumentParser()
    ap.add_argument('--force', action='store_true', help='re-copy even files already present')
    ap.add_argument('--status', action='store_true')
    args = ap.parse_args()
    print(json.dumps(status() if args.status else restore(force=args.force), indent=1))
