"""The locked motion-graphics reference collection.

The eleven MP4 demo videos are the approved design standard for Storyroom's motion
graphics. They are the authority every future change is judged against, so they are
treated as immutable: their bytes are pinned here, and any verification path compares
the file on disk with the checksum recorded at lock time.

Nothing in this module edits a reference. `verify()` only reads.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
REFERENCE_DIR = BASE / 'motion_graphics_reference_videos'
REGISTRY = REFERENCE_DIR / 'reference_registry.json'
LOCK_VERSION = 1

# video file -> (ordered design categories it defines, note)
# `00_style_variation_showcase` is not a twelfth design: it re-renders the approved
# templates in alternate episode themes, so it is registered as a style variation of
# the six primary categories.
DESIGN_MAP = {
    '00_style_variation_showcase.mp4': (
        ['investigative_findings', 'chronological_timeline', 'conflicting_accounts',
         'legal_proceedings', 'evidence_analysis', 'case_turning_point'],
        'style variation showcase: the six primary designs in alternate episode themes'),
    '01_investigative_findings_demo.mp4': (
        ['investigative_findings'], 'primary design'),
    '01_person_dossier_demo.mp4': (
        ['person_dossier'], 'primary design'),
    '02_chronological_timeline_demo.mp4': (
        ['chronological_timeline'], 'primary design'),
    '02_audio_transcript_911_demo.mp4': (
        ['audio_transcript'], 'primary design'),
    '03_conflicting_accounts_demo.mp4': (
        ['conflicting_accounts'], 'primary design'),
    '03_message_thread_demo.mp4': (
        ['message_thread'], 'primary design'),
    '04_legal_proceedings_demo.mp4': (
        ['legal_proceedings'], 'primary design'),
    '04_location_distance_demo.mp4': (
        ['location_distance'], 'primary design'),
    '05_evidence_analysis_demo.mp4': (
        ['evidence_analysis'], 'primary design'),
    '06_case_turning_point_demo.mp4': (
        ['case_turning_point'], 'primary design'),
}

# Categories the app can build that have no reference video, so no design may be
# called approved for them.
UNREFERENCED_CATEGORIES = ('financial_trail',)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def load_registry() -> dict:
    if not REGISTRY.is_file():
        return {'version': LOCK_VERSION, 'references': {}}
    try:
        return json.loads(REGISTRY.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'version': LOCK_VERSION, 'references': {}}


def write_registry() -> dict:
    """Record the collection as it is on disk now. Run only when locking on purpose."""
    import av

    references = {}
    for path in sorted(REFERENCE_DIR.glob('*.mp4')):
        with av.open(str(path)) as media:
            video = media.streams.video[0]
            audio = media.streams.audio[0] if media.streams.audio else None
            info = {
                'file': path.name,
                'sha256': sha256_file(path),
                'bytes': path.stat().st_size,
                'width': video.codec_context.width,
                'height': video.codec_context.height,
                'fps': round(float(video.average_rate or 0), 6),
                'duration_s': round(float(media.duration or 0) / 1_000_000, 3),
                'audio': {
                    'codec': audio.codec_context.name if audio else None,
                    'sample_rate': audio.rate if audio else None,
                    'channels': audio.channels if audio else None,
                } if audio else None,
            }
        categories, note = DESIGN_MAP.get(path.name, (['*'], 'unregistered'))
        info['categories'] = list(categories)
        info['design_note'] = note
        info['template_id'] = categories[0] if len(categories) == 1 else None
        info['version'] = LOCK_VERSION
        references[path.name] = info
    data = {
        'version': LOCK_VERSION,
        'locked': True,
        'note': ('Authoritative motion-graphics design standard. Do not delete, replace, '
                 'modify, regenerate or overwrite. Verify with scripts/verify_reference_lock.py.'),
        'references': references,
        'unreferenced_categories': list(UNREFERENCED_CATEGORIES),
    }
    REGISTRY.write_text(json.dumps(data, indent=1), encoding='utf-8')
    return data


def verify() -> dict:
    """Compare the collection on disk with the lock. Read-only."""
    registry = load_registry()
    recorded = registry.get('references') or {}
    if not recorded:
        return {'locked': False, 'ok': False, 'detail': 'no reference registry', 'problems': []}

    problems: list[dict] = []
    on_disk = {p.name for p in REFERENCE_DIR.glob('*.mp4')}

    for name, entry in sorted(recorded.items()):
        path = REFERENCE_DIR / name
        if not path.is_file():
            problems.append({'file': name, 'problem': 'missing'})
            continue
        size = path.stat().st_size
        if size != entry.get('bytes'):
            problems.append({'file': name, 'problem': 'size changed',
                             'expected': entry.get('bytes'), 'actual': size})
            continue
        digest = sha256_file(path)
        if digest != entry.get('sha256'):
            problems.append({'file': name, 'problem': 'checksum changed',
                             'expected': entry.get('sha256'), 'actual': digest})

    for name in sorted(on_disk - set(recorded)):
        problems.append({'file': name, 'problem': 'not in the locked collection'})

    return {
        'locked': registry.get('locked', False),
        'ok': not problems,
        'checked': len(recorded),
        'problems': problems,
    }


def reference_for_category(category: str) -> str | None:
    """The locked reference video that defines `category`, or None."""
    registry = load_registry()
    for name, entry in sorted((registry.get('references') or {}).items()):
        if category in (entry.get('categories') or []):
            # prefer a dedicated video over the style showcase
            if len(entry.get('categories') or []) == 1:
                return name
    for name, entry in sorted((registry.get('references') or {}).items()):
        if category in (entry.get('categories') or []):
            return name
    return None


if __name__ == '__main__':
    import sys
    if '--lock' in sys.argv:
        data = write_registry()
        print(f'locked {len(data["references"])} reference videos')
    else:
        result = verify()
        print(json.dumps(result, indent=1))
        raise SystemExit(0 if result['ok'] else 1)
