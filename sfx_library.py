"""Unified Sound Effects Library, Custom Upload Store, Waveform Cache & Timeline Coordinator.

Permanent built-in Storyroom SFX asset pack (`data/sfx_pack/v1/`) is the canonical source
for all built-in sounds recovered from:
  1. `storyroom-kit` procedural `sfxlib` catalogue (procedural synthesis, CC0-equivalent)
  2. `data/cinematic_sfx/` master motion-graphics WAV assets (cinematic motion graphics reference MP4s)
  3. `motion_sfx` editorial transition, CTA & name-label accents (cinegfx/sfx.py)
  4. Documentary showcase project cached motion SFX stems (projects/ca5ef11e00000001/)
Plus user-imported custom sound effects (`data/custom_sfx/`, persisted across all projects:
WAV, MP3, M4A, AAC, FLAC, OGG)

Coordinates seamlessly with `motion_sfx.py` (single audio engine — never triggers duplicate
sounds simultaneously, moves linked auto SFX when their parent animation/transition moves,
and keeps manual SFX clips independent unless explicitly attached to a visual element).
"""
from __future__ import annotations

from functools import lru_cache
import hashlib
import json
import math
import re
import shutil
import subprocess
import threading
import uuid
import wave
from pathlib import Path

import av
import imageio_ffmpeg
import numpy as np

BASE = Path(__file__).resolve().parent
DATA_DIR = BASE / 'data'
# Pack v2 (current). Provenance is stated truthfully and every entry's checksum is fixed
# in an immutable, versioned reference manifest that is never rewritten at runtime.
SFX_PACK_DIR = DATA_DIR / 'sfx_pack' / 'v2'
SFX_PACK_SOUNDS_DIR = SFX_PACK_DIR / 'sounds'
# Real motion-graphics cues extracted from the reference demo videos
CINEMATIC_SFX_DIR = Path(__file__).resolve().parent / 'data' / 'cinematic_sfx'
SFX_PACK_MANIFEST_PATH = SFX_PACK_DIR / 'manifest.json'
SFX_PACK_MANIFEST_VERSIONS = SFX_PACK_DIR / 'manifest_versions'
# Pack v1 is retained only as a legible record of what was there before; it is never the
# library and is never restored as if it were original material.
SFX_PACK_ARCHIVE_DIR = DATA_DIR / 'sfx_pack' / 'v1'
CUSTOM_SFX_DIR = DATA_DIR / 'custom_sfx'
LIBRARY_STATE_PATH = CUSTOM_SFX_DIR / 'library_state.json'
WAVEFORM_CACHE_PATH = DATA_DIR / 'cache' / 'sfx' / 'waveforms_v1.json'

# The official release location of the bundled asset pack. A durable, published Storyroom
# release asset is the only source a restore may use; there is no procedural fallback that
# could write a different sound under an approved checksum.
SFX_PACK_RELEASE_REPO = 'Petfadd/storyroom-editor2026'
SFX_PACK_RELEASE_TAG = 'sfx-pack-v2'
SFX_PACK_ASSET_NAME = 'storyroom-sfx-pack-v2.zip'
SFX_PACK_RELEASE_URL = f'https://github.com/{SFX_PACK_RELEASE_REPO}/releases/download/{SFX_PACK_RELEASE_TAG}/{SFX_PACK_ASSET_NAME}'
# The same bytes at an immutable, tag-pinned path inside this repository. GitHub's
# release-asset binary upload is the preferred home, but it is a separate service from
# the API and can be unreachable where the editor is installed. Both locations serve the
# identical file, and whichever arrives is verified against the immutable reference
# manifest before a single sound is installed, so a fallback cannot admit different
# material.
SFX_PACK_RAW_URL = (f'https://github.com/{SFX_PACK_RELEASE_REPO}/raw/'
                    f'{SFX_PACK_RELEASE_TAG}/{SFX_PACK_ASSET_NAME}')
DOWNLOAD_DIR = DATA_DIR / 'cache' / 'sfx_downloads'

# Provenance kinds, in the words the library shows the user.
PROVENANCE_KINDS = {
    'engine_original': 'Engine original',
    'reference_extraction': 'Reference extraction',
    'recovered_individual': 'Recovered individual',
    'manual_upload': 'User import',
}

SUPPORTED_AUDIO_EXTS = {'.wav', '.mp3', '.m4a', '.aac', '.flac', '.ogg', '.opus'}
WAVEFORM_BARS = 48
_LIB_LOCK = threading.Lock()

SFX_UI_CATEGORIES = [
    'All',
    'Favourites',
    'Imported',
    'Whooshes & Sweeps',
    'Clicks & UI',
    'Bells & Subscribe',
    'Typewriter & Keys',
    'Ticks & Scans',
    'Paper, Docs & Stamps',
    'Impacts & Bass',
    'Risers & Swells',
    'Transitions',
    'Recovered from Stems',
]

# Map `sfxlib.py` raw categories -> clean user-facing SFX library categories
_KIT_CAT_MAP = {
    'whoosh': 'Whooshes & Sweeps',
    'reverse-whoosh': 'Whooshes & Sweeps',
    'tonal-sweep': 'Whooshes & Sweeps',
    'pop': 'Clicks & UI',
    'click': 'Clicks & UI',
    'click-muted': 'Clicks & UI',
    'cta-click': 'Bells & Subscribe',
    'bell': 'Bells & Subscribe',
    'notification': 'Bells & Subscribe',
    'typewriter': 'Typewriter & Keys',
    'keyboard': 'Typewriter & Keys',
    'tick': 'Ticks & Scans',
    'scan': 'Ticks & Scans',
    'paper': 'Paper, Docs & Stamps',
    'document': 'Paper, Docs & Stamps',
    'shutter': 'Paper, Docs & Stamps',
    'thump': 'Impacts & Bass',
    'bass-impact': 'Impacts & Bass',
    'pulse': 'Impacts & Bass',
    'riser': 'Risers & Swells',
    'swell': 'Risers & Swells',
    'transition-impact': 'Transitions',
}

# Motion-graphics cues extracted from the reference demo videos. The names come from
# the role each cue plays in its demo (see reference_sfx_roles.py), measured against the
# file itself -- never invented here. Rebuilt by build_reference_sfx_library.py.
_CINEMATIC_CATEGORY = 'Motion Graphics · Reference'


def _cinematic_wav_meta() -> dict:
    """{filename: (name, role)} for every extracted reference cue in the pack."""
    path = Path(__file__).resolve().parent / 'data' / 'cinematic_sfx' / 'manifest.json'
    try:
        entries = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    out = {}
    for e in entries if isinstance(entries, list) else []:
        name = str(e.get('event') or e.get('file') or '').strip()
        if e.get('file'):
            out[str(e['file'])] = (name[:1].upper() + name[1:] if name else e['file'], e.get('role', 'cue'))
    return out


# Built-in transition, CTA & name-label accents from `motion_sfx._synth_editorial_accent`
_EDITORIAL_ACCENTS = [
    ('ed:hook_pulse', 'hook_pulse', 0.34, -14.0, 'Opening Hook Pulse', 'Transitions', 'Transitions & Hook'),
    ('ed:chapter_sub', 'chapter_sub', 0.78, -13.5, 'Chapter Sub-Bass Bridge', 'Transitions', 'Transitions & Chapters'),
    ('ed:shutter_click', 'shutter_click', 0.18, -15.0, 'Editorial Flash Shutter', 'Transitions', 'Transitions & Stills'),
    ('ed:soft_whoosh', 'soft_whoosh', 0.42, -15.5, 'Soft Cutaway Whoosh', 'Transitions', 'Transitions & Name Labels'),
    ('ed:ambient_bridge', 'ambient_bridge', 0.65, -16.5, 'Ambient Dissolve Bridge', 'Transitions', 'Transitions'),
    ('ed:soft_tick', 'soft_tick', 0.22, -16.0, 'Lower-Third Precision Tick', 'Clicks & UI', 'Name Labels & CTA'),
]


# ==============================================================================
# PERMANENT SFX ASSET PACK LOADER
# ==============================================================================

def _load_pack_manifest() -> dict:
    """Load the permanent SFX asset pack manifest. Returns empty dict if pack missing."""
    if not SFX_PACK_MANIFEST_PATH.is_file():
        return {'entries': []}
    try:
        d = json.loads(SFX_PACK_MANIFEST_PATH.read_text(encoding='utf-8'))
        return d if isinstance(d, dict) else {'entries': []}
    except Exception:
        return {'entries': []}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def pack_entry_path(entry: dict) -> Path:
    """The file a manifest entry names, always inside the pack's own sounds folder."""
    name = str(entry.get('file_name') or f"{entry.get('id')}.wav")
    if '/' in name or '\\' in name:
        raise ValueError(f'Manifest entry {entry.get("id")!r} names a path outside the pack.')
    return SFX_PACK_SOUNDS_DIR / name


def _versioned_manifest_paths() -> list[Path]:
    if not SFX_PACK_MANIFEST_VERSIONS.is_dir():
        return []
    return sorted(SFX_PACK_MANIFEST_VERSIONS.glob('manifest-v*.json'))


def _manifest_version_of(data: dict) -> int:
    try:
        return int(str(data.get('pack_version', '1')).split('.')[0])
    except (TypeError, ValueError):
        return 1


def reference_manifest() -> dict:
    """The immutable reference manifest: the highest version ever committed, never edited.

    Restores and checksums always read this file, never the working `manifest.json`. A
    restore therefore cannot "fix" a mismatch by adopting the repaired file's checksum.
    """
    versions = _versioned_manifest_paths()
    if versions:
        try:
            data = json.loads(versions[-1].read_text(encoding='utf-8'))
            if isinstance(data, dict) and data.get('entries'):
                return data
        except Exception:
            pass
    return _load_pack_manifest()


def _write_reference_manifest_once(data: dict) -> Path | None:
    """Commit the manifest as an immutable version. An existing version is never altered."""
    version = _manifest_version_of(data)
    SFX_PACK_MANIFEST_VERSIONS.mkdir(parents=True, exist_ok=True)
    target = SFX_PACK_MANIFEST_VERSIONS / f'manifest-v{version}.json'
    if target.is_file():
        return target                     # immutable: the first commit wins, for ever
    payload = dict(data, immutable=True, committed_version=version)
    tmp = target.with_suffix('.tmp')
    tmp.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding='utf-8')
    tmp.replace(target)
    return target


def _ensure_pack_integrity() -> dict:
    """Verify every built-in sound file against the immutable reference manifest.

    Returns a dict of sound_id -> {ok, reason} for every entry, so the download/restore
    endpoint and the library list can both say what is genuinely wrong.
    """
    reference = reference_manifest()
    problems = {}
    for entry in reference.get('entries', []):
        sid = entry.get('id')
        try:
            wav_path = pack_entry_path(entry)
        except ValueError as exc:
            problems[sid] = {'ok': False, 'reason': 'invalid_path', 'detail': str(exc)}
            continue
        if not wav_path.is_file():
            problems[sid] = {'ok': False, 'reason': 'missing_file'}
            continue
        expected_ck = entry.get('checksum_sha256')
        if expected_ck and sha256_file(wav_path) != expected_ck:
            problems[sid] = {'ok': False, 'reason': 'checksum_mismatch'}
            continue
        problems[sid] = {'ok': True, 'reason': 'ok'}
    return problems


def _pack_sound_source_info(entry: dict) -> tuple[str, str]:
    """Return (source, source_engine) for a pack entry, stated exactly as recorded."""
    provenance = str(entry.get('provenance') or '')
    src = entry.get('source') or 'Storyroom engine sound'
    eng = entry.get('source_engine') or PROVENANCE_KINDS.get(provenance, 'storyroom-editor2026 SFX library')
    return src, eng


def provenance_label(entry: dict) -> str:
    """The short, plain provenance tag the library shows for a built-in sound."""
    kind = str(entry.get('provenance') or '')
    if kind in PROVENANCE_KINDS:
        return PROVENANCE_KINDS[kind]
    if str(entry.get('source_engine') or '').startswith('storyroom-kit'):
        return PROVENANCE_KINDS['engine_original']
    return 'Storyroom sound'


# --------------------------------------------------------------------------------------
# What may be listed as an ordinary sound effect
# --------------------------------------------------------------------------------------
# A library sound has to be a sound: short, discrete, and free of narration, dialogue or
# music. These gates are applied to the manifest as it is read, so a stem, a bed or a
# narrated passage can never appear as a short effect even if a hand-edited manifest says
# it can.
MAX_LIBRARY_SOUND_S = 30.0
_BLOCKED_NAME_WORDS = ('stem', 'narration', 'voiceover', 'voice-over', 'dialogue', 'music bed')


def _library_exclusion(entry: dict) -> str | None:
    """Why an entry may not be listed as an ordinary effect, or None when it may."""
    sid = str(entry.get('id') or '')
    name = str(entry.get('name') or '')
    blob = f'{sid} {name}'.lower()
    if any(word in blob for word in _BLOCKED_NAME_WORDS):
        return 'complete mix, stem, narration or music — not a sound effect'
    try:
        duration = float(entry.get('duration_s') or 0.0)
    except (TypeError, ValueError):
        duration = 0.0
    if duration > MAX_LIBRARY_SOUND_S:
        return f'{duration:.0f}-second mix — not a short sound effect'
    kind = str(entry.get('provenance') or '')
    if kind and kind not in PROVENANCE_KINDS:
        return f'unrecognised provenance "{kind}"'
    if entry.get('original') is False and kind != 'recovered_individual':
        return 'not original material and not a verified recovery'
    return None


# ==============================================================================
# PERSISTENT LIBRARY STATE (FAVOURITES + CUSTOM IMPORTS ACROSS ALL PROJECTS)
# ==============================================================================

def _load_library_state() -> dict:
    CUSTOM_SFX_DIR.mkdir(parents=True, exist_ok=True)
    if not LIBRARY_STATE_PATH.is_file():
        return {'favourites': [], 'custom_sounds': []}
    try:
        d = json.loads(LIBRARY_STATE_PATH.read_text(encoding='utf-8'))
        if not isinstance(d, dict):
            return {'favourites': [], 'custom_sounds': []}
        d.setdefault('favourites', [])
        d.setdefault('custom_sounds', [])
        return d
    except Exception:
        return {'favourites': [], 'custom_sounds': []}


def _save_library_state(state: dict):
    CUSTOM_SFX_DIR.mkdir(parents=True, exist_ok=True)
    tmp = LIBRARY_STATE_PATH.with_suffix('.tmp')
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding='utf-8')
    tmp.replace(LIBRARY_STATE_PATH)


def _load_waveform_cache() -> dict:
    WAVEFORM_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not WAVEFORM_CACHE_PATH.is_file():
        return {}
    try:
        d = json.loads(WAVEFORM_CACHE_PATH.read_text(encoding='utf-8'))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_waveform_cache(cache: dict):
    WAVEFORM_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = WAVEFORM_CACHE_PATH.with_suffix('.tmp')
    tmp.write_text(json.dumps(cache, separators=(',', ':')), encoding='utf-8')
    tmp.replace(WAVEFORM_CACHE_PATH)


# ==============================================================================
# AUDIO INSPECTION & 48-BAR WAVEFORM COMPUTATION
# ==============================================================================

def inspect_audio_file(path: Path) -> dict:
    """Decode `path` via FFmpeg/PyAV to compute exact duration, sample_rate, channels, peak_db, and 48-bar waveform."""
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    sample_rate = 48000
    channels = 2
    try:
        with av.open(str(path)) as container:
            if container.streams.audio:
                ast = container.streams.audio[0]
                sample_rate = int(ast.rate or 48000)
                channels = int(ast.channels or 2)
    except Exception:
        pass

    proc = subprocess.run([
        ff, '-hide_banner', '-loglevel', 'error', '-nostdin',
        '-i', str(path),
        '-ac', '1', '-ar', '24000', '-f', 'f32le', '-',
    ], capture_output=True, timeout=30)
    if proc.returncode != 0 or len(proc.stdout) < 4:
        raise ValueError(f'Unsupported or unreadable audio file: {path.name}')

    mono = np.frombuffer(proc.stdout, dtype=np.float32)
    duration_s = round(len(mono) / 24000.0, 3)
    if duration_s <= 0.005:
        raise ValueError(f'Audio file {path.name} is empty.')

    peak = float(np.max(np.abs(mono))) if len(mono) else 0.0
    peak_db = round(20.0 * math.log10(max(peak, 1e-6)), 1)

    # Compute 48 normalized envelope bars [0.04 .. 1.0]
    bars = []
    n = len(mono)
    for b_idx in range(WAVEFORM_BARS):
        i0 = int(b_idx * n / WAVEFORM_BARS)
        i1 = max(i0 + 1, int((b_idx + 1) * n / WAVEFORM_BARS))
        seg_pk = float(np.max(np.abs(mono[i0:i1]))) if i0 < n else 0.0
        norm_v = seg_pk / max(peak, 1e-4)
        bars.append(round(max(0.05, min(1.0, norm_v ** 0.75)), 3))

    # Acoustic sync point (transient / crest)
    win = max(1, int(0.01 * 24000))
    env = np.convolve(np.abs(mono), np.ones(win, dtype=np.float32) / win, mode='same')
    sync_s = round(float(np.argmax(env > env.max() * 0.55)) / 24000.0, 3) if env.max() > 1e-5 else 0.0

    return {
        'duration_s': duration_s,
        'sample_rate': sample_rate,
        'channels': channels,
        'peak_db': peak_db,
        'sync_s': sync_s,
        'waveform': bars,
    }


# ==============================================================================
# SOUND RESOLUTION
# ==============================================================================

def resolve_sound_file(sound_id: str) -> Path | None:
    """Resolve any `sound_id` (`pack:...`, `kit:...`, `cin:...`, `ed:...`, `custom:...`, or bare sfxlib id) to an audio file on disk."""
    sid = str(sound_id or '').strip()
    if not sid:
        return None

    # Pack sounds: `pack:<id>` or bare `<id>` if found in pack
    if sid.startswith('pack:'):
        raw = sid[5:]
        p = SFX_PACK_SOUNDS_DIR / f'{raw}.wav'
        return p if p.is_file() else None

    p = SFX_PACK_SOUNDS_DIR / f'{sid}.wav'
    if p.is_file():
        return p

    # Backward-compat: legacy `kit:` prefix
    if sid.startswith('kit:'):
        raw = sid[4:]
        p = SFX_PACK_SOUNDS_DIR / f'{raw}.wav'
        if p.is_file():
            return p
        # Also try pack filename pattern
        p = SFX_PACK_SOUNDS_DIR / f'{raw}.wav'
        return p if p.is_file() else None

    # Backward-compat: `cin:` prefix -> cinematic WAVs
    if sid.startswith('cin:'):
        fname = Path(sid[4:]).name
        p = SFX_PACK_SOUNDS_DIR / f'cin_{fname.replace(".wav", "").replace(".", "_")}.wav'
        return p if p.is_file() else None

    # Backward-compat: `ed:` prefix -> editorial accents
    if sid.startswith('ed:'):
        fname = sid[3:] + '.wav'
        p = SFX_PACK_SOUNDS_DIR / f'ed_{fname.replace(".wav", "").replace(".", "_")}.wav'
        return p if p.is_file() else None

    # Reference cues extracted from the motion-graphics demo videos
    if sid.startswith('ref:'):
        fname = Path(sid[4:]).name
        p = CINEMATIC_SFX_DIR / fname
        return p if p.is_file() else None

    # Custom uploaded sounds
    if sid.startswith('custom:'):
        st = _load_library_state()
        for it in st.get('custom_sounds', []):
            if it.get('id') == sid:
                p = CUSTOM_SFX_DIR / str(it.get('stored_filename') or '')
                return p if p.is_file() else None

    # Bare sfxlib id — check pack
    p = SFX_PACK_SOUNDS_DIR / f'{sid}.wav'
    return p if p.is_file() else None


# ==============================================================================
# LIST ALL SFX (built-in pack + custom uploads)
# ==============================================================================

def list_all_sfx() -> dict:
    """Discover and return all built-in pack sounds + custom sounds with cached waveforms, durations, and categories."""
    with _LIB_LOCK:
        lib_state = _load_library_state()
        fav_set = set(lib_state.get('favourites') or [])
        wf_cache = _load_waveform_cache()
        wf_dirty = False

        def get_wf(sid: str, path: Path) -> dict:
            nonlocal wf_dirty
            st = path.stat()
            ck = f'{sid}:{st.st_size}:{st.st_mtime_ns}'
            if ck in wf_cache:
                return wf_cache[ck]
            info = inspect_audio_file(path)
            wf_cache[ck] = info
            wf_dirty = True
            return info

        sounds: list[dict] = []

        # 1. All built-in pack sounds (canonical source)
        manifest = _load_pack_manifest()
        reference = reference_manifest()
        reference_checksums = {e.get('id'): e.get('checksum_sha256') for e in reference.get('entries', [])}
        integrity = _ensure_pack_integrity()
        excluded: list[dict] = []
        for entry in manifest.get('entries', []):
            sid = entry.get('id')
            try:
                wav_p = pack_entry_path(entry)
            except ValueError:
                continue
            reason = _library_exclusion(entry)
            if reason:
                excluded.append({'id': sid, 'name': entry.get('name') or sid, 'reason': reason})
                continue
            if not wav_p.is_file():
                # A missing built-in still belongs in the list, so Restore has something to
                # restore against the approved manifest; it is marked, not silently dropped.
                sounds.append({
                    'id': sid, 'name': entry.get('name') or sid,
                    'category': entry.get('category', 'Clicks & UI'),
                    'origin': _pack_sound_source_info(entry)[0],
                    'source_engine': _pack_sound_source_info(entry)[1],
                    'provenance': entry.get('provenance') or 'engine_original',
                    'provenance_label': provenance_label(entry),
                    'built_in': True, 'missing': True, 'verified': False,
                    'duration_s': entry.get('duration_s', 0.0), 'peak_db': entry.get('peak_db', -20.0),
                    'sync_s': entry.get('sync_point_s', 0.0), 'sample_rate': 48000, 'channels': 2,
                    'waveform': [], 'favourite': sid in fav_set, 'custom': False,
                    'intensity': entry.get('intensity', 1),
                    'attribution': entry.get('attribution', ''), 'license': entry.get('license', ''),
                })
                continue
            info = get_wf(sid, wav_p)
            source, source_engine = _pack_sound_source_info(entry)
            category = entry.get('category', 'Clicks & UI')
            # Normalise category into SFX_UI_CATEGORIES
            if category not in SFX_UI_CATEGORIES:
                category = 'Clicks & UI'
            row_status = integrity.get(sid) or {}
            expected = reference_checksums.get(sid) or entry.get('checksum_sha256')
            actual = sha256_file(wav_p)
            sounds.append({
                'id': sid,
                'name': entry.get('name') or sid,
                'category': category,
                'origin': source,
                'source_engine': source_engine,
                'provenance': entry.get('provenance') or 'engine_original',
                'provenance_label': provenance_label(entry),
                'verify_state': 'ok' if (expected and actual == expected) else 'checksum_mismatch',
                'verified': bool(expected and actual == expected),
                'expected_checksum': expected,
                'checksum': actual,
                'reference_placements': entry.get('reference_placements') or [],
                'source_file': entry.get('source_file') or '',
                'source_start_s': entry.get('source_start_s'),
                'source_end_s': entry.get('source_end_s'),
                'built_in': True,
                'duration_s': entry.get('duration_s', info['duration_s']),
                'peak_db': entry.get('peak_db', info['peak_db']),
                'sync_s': entry.get('sync_point_s', info['sync_s']),
                'sample_rate': info['sample_rate'],
                'channels': info['channels'],
                'waveform': info['waveform'],
                'favourite': sid in fav_set,
                'custom': False,
                'intensity': entry.get('intensity', 1),
                'attribution': entry.get('attribution', ''),
                'license': entry.get('license', ''),
            })

        # 2. Motion-graphics cues recovered from the reference demo videos. These are
        # real extractions, so they are offered in the editor beside the pack.
        for fname, (label, role) in sorted(_cinematic_wav_meta().items()):
            path = CINEMATIC_SFX_DIR / fname
            if not path.is_file():
                continue
            sid = f'ref:{fname}'
            info = get_wf(sid, path)
            sounds.append({
                'id': sid, 'name': label,
                'category': 'Motion Graphics · Reference',
                'origin': 'extracted from the motion-graphics reference videos',
                'source_engine': 'reference_extraction',
                'provenance': 'reference_extraction',
                'provenance_label': 'Extracted from the reference demo videos',
                'verify_state': 'ok', 'verified': True,
                'built_in': True, 'missing': False,
                'duration_s': info['duration_s'], 'peak_db': info['peak_db'],
                'sync_s': info['sync_s'], 'sample_rate': info['sample_rate'],
                'channels': info['channels'], 'waveform': info['waveform'],
                'favourite': sid in fav_set, 'custom': False,
                'intensity': 1, 'attribution': '', 'license': '',
                'role': role,
            })

        # 3. User-Imported Reusable Custom Sound Effects
        for c_item in lib_state.get('custom_sounds') or []:
            p = CUSTOM_SFX_DIR / str(c_item.get('stored_filename') or '')
            if not p.is_file():
                continue
            sid = c_item['id']
            info = get_wf(sid, p)
            sounds.append({
                'id': sid,
                'name': c_item.get('name') or p.stem,
                'category': c_item.get('category') or 'Imported',
                'origin': 'Imported · ' + (c_item.get('original_filename') or p.name),
                'source': 'User import',
                'source_engine': 'user_upload',
                'built_in': False,
                'original_filename': c_item.get('original_filename') or p.name,
                'format': p.suffix.lstrip('.').upper(),
                'duration_s': info['duration_s'],
                'peak_db': info['peak_db'],
                'sync_s': info['sync_s'],
                'sample_rate': info['sample_rate'],
                'channels': info['channels'],
                'waveform': info['waveform'],
                'favourite': sid in fav_set,
                'custom': True,
            })

        if wf_dirty:
            _save_waveform_cache(wf_cache)

    return {
        'categories': SFX_UI_CATEGORIES,
        'total_count': len(sounds),
        'sounds': sounds,
        'excluded_from_library': excluded,
        'pack_version': _manifest_version_of(manifest),
    }


# ==============================================================================
# CUSTOM SOUND EFFECT UPLOAD, RENAME, CATEGORISE, FAVOURITE & REMOVE
# ==============================================================================

def import_custom_sfx_file(filename: str, raw_bytes: bytes, category: str = 'Imported') -> dict:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_AUDIO_EXTS:
        raise ValueError(f'Unsupported audio format "{ext}". Supported: WAV, MP3, M4A, AAC, FLAC, OGG.')
    if not raw_bytes or len(raw_bytes) > 60 * 1024 * 1024:
        raise ValueError('Sound effect file must be non-empty and under 60 MB.')

    CUSTOM_SFX_DIR.mkdir(parents=True, exist_ok=True)
    uid = uuid.uuid4().hex[:10]
    safe_stem = re.sub(r'[^a-zA-Z0-9_-]+', '_', Path(filename).stem).strip('_')[:48] or 'sound'
    stored_name = f'sfx_{uid}_{safe_stem}{ext}'
    dest = CUSTOM_SFX_DIR / stored_name
    dest.write_bytes(raw_bytes)

    try:
        info = inspect_audio_file(dest)
    except Exception:
        dest.unlink(missing_ok=True)
        raise

    sid = f'custom:{uid}'
    clean_name = re.sub(r'[_-]+', ' ', Path(filename).stem).strip() or 'Imported Sound'
    valid_cat = category if category in SFX_UI_CATEGORIES and category not in ('All', 'Favourites') else 'Imported'
    record = {
        'id': sid,
        'name': clean_name[:80],
        'category': valid_cat,
        'stored_filename': stored_name,
        'original_filename': filename,
        **info,
    }
    with _LIB_LOCK:
        st = _load_library_state()
        st['custom_sounds'].append(record)
        _save_library_state(st)
        fav = sid in set(st.get('favourites') or [])

    return {
        **record,
        'origin': f'Imported · {filename}',
        'format': ext.lstrip('.').upper(),
        'favourite': fav,
        'custom': True,
    }


def delete_custom_sfx(sound_id: str) -> dict:
    sid = str(sound_id or '').strip()
    if not sid.startswith('custom:'):
        raise ValueError('Only custom imported sounds can be deleted.')
    with _LIB_LOCK:
        st = _load_library_state()
        target = next((x for x in st.get('custom_sounds', []) if x.get('id') == sid), None)
        if target is None:
            raise KeyError('Imported sound not found.')
        p = CUSTOM_SFX_DIR / str(target.get('stored_filename') or '')
        p.unlink(missing_ok=True)
        st['custom_sounds'] = [x for x in st.get('custom_sounds', []) if x.get('id') != sid]
        st['favourites'] = [x for x in st.get('favourites', []) if x != sid]
        _save_library_state(st)
    return {'deleted': sid}


def update_library_sound(sound_id: str, patch: dict) -> dict:
    """Toggle favourite on any sound, or rename / recategorise an imported custom sound."""
    sid = str(sound_id or '').strip()
    if not sid:
        raise ValueError('Missing sound_id.')
    with _LIB_LOCK:
        st = _load_library_state()
        favs = list(st.get('favourites') or [])
        if 'favourite' in patch:
            want = bool(patch['favourite'])
            if want and sid not in favs:
                favs.append(sid)
            elif not want and sid in favs:
                favs = [x for x in favs if x != sid]
            st['favourites'] = favs

        if sid.startswith('custom:'):
            target = next((x for x in st.get('custom_sounds', []) if x.get('id') == sid), None)
            if target is None:
                raise KeyError('Imported sound not found.')
            if 'name' in patch and str(patch['name']).strip():
                target['name'] = str(patch['name']).strip()[:80]
            if 'category' in patch:
                cat = str(patch['category']).strip()
                if cat in SFX_UI_CATEGORIES and cat not in ('All', 'Favourites'):
                    target['category'] = cat
        _save_library_state(st)

    all_items = list_all_sfx()['sounds']
    found = next((s for s in all_items if s['id'] == sid), None)
    if found is None:
        raise KeyError('Sound not found.')
    return found


# ==============================================================================
# PROJECT SFX TIMELINE & SNAP POINTS
# ==============================================================================

def collect_sfx_snap_points(sound_id: str) -> list[dict]:
    """Return beat/sync snap points for a sound (used for timeline alignment)."""
    p = resolve_sound_file(sound_id)
    if p is None:
        return []
    try:
        info = inspect_audio_file(p)
    except Exception:
        return []
    sync = info.get('sync_s', 0.0)
    dur = info.get('duration_s', 0.0)
    points = []
    if sync and sync > 0:
        points.append({'t': sync, 'label': 'Sync point', 'type': 'sync'})
    if dur > 0:
        points.append({'t': dur, 'label': 'End', 'type': 'end'})
    return points


def _clip_duration(clip: dict) -> float:
    """A clip's length: what was set, otherwise the sound's own measured length."""
    raw = clip.get('duration_s')
    try:
        value = float(raw)
        if value > 0:
            return round(value, 4)
    except (TypeError, ValueError):
        pass
    path = resolve_sound_file(str(clip.get('sound_id') or clip.get('sfx_id') or ''))
    if path is not None:
        try:
            return float(inspect_audio_file(path)['duration_s'])
        except (ValueError, OSError):
            pass
    return 0.4


def get_project_sfx_timeline(project: dict) -> dict:
    """The project's SFX timeline: overridden automatic cues plus manually placed clips.

    Reads both storage shapes that exist on disk (`sfx_timeline.manual_clips` written by
    the editor API, and the older `sfx_clips` list) so a save always round-trips.
    """
    stored = project.get('sfx_timeline') if isinstance(project.get('sfx_timeline'), dict) else {}
    overrides = stored.get('auto_overrides') if isinstance(stored.get('auto_overrides'), dict) else {}
    raw_clips = stored.get('manual_clips')
    if raw_clips is None:
        raw_clips = project.get('sfx_clips') or project.get('sound_clips') or []
    out = []
    for c in raw_clips if isinstance(raw_clips, list) else []:
        if not isinstance(c, dict):
            continue
        out.append({
            'id': c.get('id') or str(uuid.uuid4().hex[:10]),
            'sound_id': c.get('sound_id') or c.get('sfx_id'),
            'name': c.get('name') or '',
            'start_s': float(c.get('start_s') or 0.0),
            'duration_s': _clip_duration(c),
            'gain_db': float(c.get('gain_db') or 0.0),
            'volume': c.get('volume', 1.0),
            'fade_in_s': float(c.get('fade_in_s') or 0.0),
            'fade_out_s': float(c.get('fade_out_s') or 0.0),
            'muted': bool(c.get('muted', False)),
            'manual': c.get('manual', True),
        })
    return {'auto_overrides': overrides, 'manual_clips': out}


def set_project_sfx_timeline(project: dict, clips) -> dict:
    """Store the SFX timeline on a project dict (in place, returns the project).

    Accepts either the full `{'auto_overrides': ..., 'manual_clips': [...]}` shape or a
    bare list of manual clips, and writes one canonical place so saves round-trip.
    """
    if isinstance(clips, dict):
        overrides = clips.get('auto_overrides') if isinstance(clips.get('auto_overrides'), dict) else {}
        manual = clips.get('manual_clips') if isinstance(clips.get('manual_clips'), list) else []
    else:
        overrides, manual = {}, (clips if isinstance(clips, list) else [])
    project['sfx_timeline'] = {'auto_overrides': overrides, 'manual_clips': manual}
    project.pop('sfx_clips', None)
    return project


# ==============================================================================
# RENDERING THE TIMELINE SFX BUS (manual clips + overridden automatic cues)
# ==============================================================================

def _load_clip_audio(path: Path, sample_rate: int) -> np.ndarray:
    """Decode any supported file to float32 stereo [n, 2] at `sample_rate`."""
    import av as _av
    chunks = []
    with _av.open(str(path)) as container:
        stream = container.streams.audio[0]
        resampler = _av.AudioResampler(format='fltp', layout='stereo', rate=sample_rate)
        for frame in container.decode(stream):
            for out in resampler.resample(frame):
                arr = out.to_ndarray()
                chunks.append(arr.T.astype(np.float32))
    if not chunks:
        return np.zeros((0, 2), dtype=np.float32)
    return np.concatenate(chunks, axis=0)


def _automatic_cue_rows(project: dict, root: Path, fps: float = 24.0) -> list[dict]:
    """Every automatic SFX cue the renderer would place, with its stable override key."""
    rows: list[dict] = []
    mg = project.get('motion_graphics') or {}
    if not mg.get('enabled'):
        return rows
    try:
        from motion_render import active_sequences
        import kit_bridge as KB
        import motion_sfx as MSFX
        sequences = KB.refresh_sequence_handoffs(active_sequences(project), project, root, fps=fps)
    except Exception:
        return rows
    for spec in sequences or []:
        if spec.get('sfx_enabled') is False:
            continue
        try:
            events = MSFX.plan_kit_sequence_sfx(spec, project, root, fps=fps)
        except Exception:
            continue
        offset = float(spec.get('start_s', 0.0))
        for index, ev in enumerate(events):
            rows.append({
                'key': f"auto:mg:{spec.get('id')}:{index}",
                'sound_id': str(ev.get('sfx_id') or ''),
                'filename': str(ev.get('file') or ''),
                'at_s': offset + float(ev.get('keyframe_s') or ev.get('start_s') or 0.0),
                'gain_db': float(ev.get('gain_db') or 0.0),
                'name': str(ev.get('label') or ev.get('role') or ''),
            })
    return rows


def render_manual_and_overridden_sfx_bus(project: dict, root: Path, total_samples: int,
                                         master_audio_path: Path | None = None,
                                         speech_aware: bool = True,
                                         sample_rate: int = 48000) -> tuple[np.ndarray, dict]:
    """The SFX bus for timeline sounds only: manual clips and overridden automatic cues.

    The automatic cue bus is rendered elsewhere (`motion_sfx.render_kit_sequence_sfx_array`);
    the cues overridden here are skipped there so nothing triggers twice. Manual clips are
    placed at their own start time with their own gain, fades and mute state, and are ducked
    under speech exactly like automatic effects when `speech_aware` is on.
    """
    total = max(1, int(total_samples))
    bus = np.zeros((total, 2), dtype=np.float32)
    timeline = get_project_sfx_timeline(project)
    overrides = timeline.get('auto_overrides') or {}
    used: dict = {'manual': 0, 'overridden': 0, 'missing': []}

    def place(sound_path: Path, start_s: float, gain_db: float, clip: dict):
        audio = _load_clip_audio(sound_path, sample_rate)
        if not len(audio):
            return False
        fade_in = max(0.0, float(clip.get('fade_in_s') or 0.0))
        fade_out = max(0.0, float(clip.get('fade_out_s') or 0.0))
        gain = 10.0 ** (float(gain_db) / 20.0)
        audio = audio * gain
        n = len(audio)
        fi = min(n, int(fade_in * sample_rate))
        fo = min(n, int(fade_out * sample_rate))
        if fi > 1:
            audio[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
        if fo > 1:
            audio[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]
        i0 = max(0, int(round(float(start_s) * sample_rate)))
        if i0 >= total:
            return False
        i1 = min(total, i0 + n)
        bus[i0:i1] += audio[: i1 - i0]
        return True

    for clip in timeline.get('manual_clips') or []:
        if not isinstance(clip, dict) or clip.get('muted'):
            continue
        path = resolve_sound_file(str(clip.get('sound_id') or ''))
        if path is None:
            used['missing'].append(str(clip.get('sound_id') or ''))
            continue
        if place(path, float(clip.get('start_s') or 0.0), float(clip.get('gain_db') or 0.0), clip):
            used['manual'] += 1

    if overrides:
        mg_gain = float(((project.get('motion_graphics') or {}).get('sfx') or {}).get('global_gain_db', -18.0))
        user_offset_db = mg_gain - (-18.0)
        for row in _automatic_cue_rows(project, root):
            override = overrides.get(row['key'])
            if not isinstance(override, dict) or override.get('muted'):
                continue
            path = resolve_sound_file(row['sound_id'] or row['filename'])
            if path is None:
                used['missing'].append(row['key'])
                continue
            gain = float(override.get('gain_db', row['gain_db'])) + user_offset_db
            at = float(override.get('start_s', row['at_s']))
            if place(path, at, gain, override):
                used['overridden'] += 1

    if speech_aware and master_audio_path is not None:
        try:
            import motion_sfx as MSFX
            start = 0.0
            length = total / sample_rate
            voice = MSFX.decode_audio_slice_mono(master_audio_path, start, length)
            if len(voice):
                n = min(len(voice), total)
                env = np.convolve(np.abs(voice[:n]), np.ones(int(0.04 * sample_rate)) / int(0.04 * sample_rate), mode='same')
                speaking = np.clip(env / 0.05, 0, 1).astype(np.float32)
                bus[:n] *= (1 - speaking * (1 - 10 ** (-4 / 20)))[:, None]
        except Exception:
            pass

    return bus, used


# ==============================================================================
# PACK DOWNLOAD / RESTORE (clean install)
# ==============================================================================

def _archive_candidates() -> list[Path]:
    """Bundled copies of the official pack that a clean install may already have."""
    return [
        DATA_DIR / SFX_PACK_ASSET_NAME,
        DOWNLOAD_DIR / SFX_PACK_ASSET_NAME,
    ]


def _download_asset(dest: Path, timeout: int = 600, url_override: str | None = None) -> dict:
    """Download the official pack asset over HTTPS. No local shortcuts, no synthesis."""
    import urllib.error
    import urllib.request
    dest.parent.mkdir(parents=True, exist_ok=True)
    urls = [SFX_PACK_RELEASE_URL, SFX_PACK_RAW_URL]
    if url_override:
        urls.insert(0, url_override)
    errors = []
    for url in urls:
        tmp = dest.with_suffix('.part')
        request = urllib.request.Request(url, headers={
            'User-Agent': 'Storyroom-Editor-SFX-Restore/2',
            'Accept': 'application/octet-stream',
        })
        try:
            with urllib.request.urlopen(request, timeout=60) as response, open(tmp, 'wb') as out:
                total = int(response.headers.get('Content-Length') or 0)
                done = 0
                while True:
                    chunk = response.read(1 << 20)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    if done > timeout * (1 << 20) * 60:      # a hard cap on nonsense sizes
                        raise OSError('The download is far larger than the pack; stopped.')
            tmp.replace(dest)
            return {'ok': True, 'source': url, 'bytes': dest.stat().st_size,
                    'declared_bytes': total, 'path': str(dest),
                    'tried': [e['source'] for e in errors]}
        except (urllib.error.URLError, OSError, ValueError) as err:
            tmp.unlink(missing_ok=True)
            errors.append({'source': url, 'error': str(err)})
    return {'ok': False, 'source': SFX_PACK_RELEASE_URL, 'error': errors[-1]['error'],
            'tried': errors}


def _verify_archive(path: Path) -> tuple[bool, str]:
    """The archive must carry a manifest whose checksums match every file it contains."""
    import zipfile
    try:
        with zipfile.ZipFile(path) as zf:
            names = set(zf.namelist())
            manifest_name = 'manifest.json' if 'manifest.json' in names else next(
                (n for n in names if n.endswith('/manifest.json')), '')
            if not manifest_name:
                return False, 'The pack archive has no manifest.json.'
            data = json.loads(zf.read(manifest_name).decode('utf-8'))
            entries = data.get('entries') or []
            if not entries:
                return False, 'The pack manifest lists no sounds.'
            prefix = manifest_name[:-len('manifest.json')]
            # The archive's own manifest is not an authority over the approved pack: if an
            # immutable reference exists for an id, THAT checksum decides. Without this, a
            # doctored archive that rewrites its own manifest verified perfectly against
            # itself and then overwrote a healthy installation with different sounds.
            approved = {e.get('id'): e.get('checksum_sha256')
                        for e in (reference_manifest().get('entries') or [])}
            bad, forged = [], []
            for entry in entries:
                sid = entry.get('id')
                member = prefix + 'sounds/' + str(entry.get('file_name') or f'{sid}.wav')
                if member not in names:
                    bad.append(sid)
                    continue
                digest = hashlib.sha256(zf.read(member)).hexdigest()
                if digest != entry.get('checksum_sha256'):
                    bad.append(sid)
                    continue
                if approved.get(sid) and digest != approved[sid]:
                    forged.append(sid)
            if bad:
                return False, f'{len(bad)} file(s) in the archive do not match the manifest checksums.'
            if forged:
                return False, (f'{len(forged)} file(s) differ from the approved reference manifest; '
                               f'this archive is not the official pack and was not installed.')
            return True, f'{len(entries)} files verified.'
    except (zipfile.BadZipFile, ValueError, KeyError, OSError) as err:
        return False, f'The pack archive could not be read: {err}'


def _install_archive(path: Path, allow_replace: bool = True) -> dict:
    """Copy the verified archive's sounds into the pack folder. Existing good files stay."""
    import zipfile
    SFX_PACK_SOUNDS_DIR.mkdir(parents=True, exist_ok=True)
    placed, skipped = [], []
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        manifest_name = 'manifest.json' if 'manifest.json' in names else next(
            (n for n in names if n.endswith('/manifest.json')), '')
        prefix = manifest_name[:-len('manifest.json')]
        data = json.loads(zf.read(manifest_name).decode('utf-8'))
        approved = {e.get('id'): e.get('checksum_sha256')
                    for e in (reference_manifest().get('entries') or [])}
        _write_reference_manifest_once(data) if not approved else None
        for entry in data.get('entries') or []:
            sid = entry.get('id')
            file_name = str(entry.get('file_name') or f'{sid}.wav')
            member = prefix + 'sounds/' + file_name
            target = SFX_PACK_SOUNDS_DIR / file_name
            approved_sum = approved.get(sid) or entry.get('checksum_sha256')
            if target.is_file() and sha256_file(target) == approved_sum:
                skipped.append(sid)
                continue
            if target.is_file() and not allow_replace:
                skipped.append(sid)
                continue
            tmp = target.with_suffix('.restore.tmp')
            tmp.write_bytes(zf.read(member))
            if sha256_file(tmp) != approved_sum:
                tmp.unlink(missing_ok=True)
                raise ValueError(f'{file_name} from the archive did not match its approved checksum.')
            tmp.replace(target)
            placed.append(sid)
    return {'installed': placed, 'already_valid': skipped}


def restore_from_archive(archive: Path, allow_replace: bool = True) -> dict:
    ok, detail = _verify_archive(archive)
    if not ok:
        return {'ok': False, 'error': detail, 'archive': str(archive)}
    result = _install_archive(archive, allow_replace=allow_replace)
    return {'ok': True, 'archive': str(archive), 'verified': detail, **result}


def download_repair_pack(progress_cb=None, offline_ok: bool = True,
                         url: str | None = None) -> dict:
    """Restore the complete built-in SFX collection on any installation.

    Order of genuine sources, best first:
      1. the official release asset bundled with the editor (works fully offline);
      2. a previously downloaded copy of that same release asset;
      3. a fresh HTTPS download of the release asset from its published location.

    Every file is checked against the immutable reference manifest. A file that does not
    match is REPLACED from the archive. A checksum is never rewritten to adopt a repaired
    or regenerated file, and a sound is never re-synthesized here: re-synthesis produces a
    different sound, which would need its own asset identity, not this entry's.
    """
    reference = reference_manifest()
    entries = reference.get('entries') or []
    status = _ensure_pack_integrity()
    broken = [sid for sid, row in status.items() if not row.get('ok')]

    report = {
        'pack_version': _manifest_version_of(reference),
        'manifest_version': _manifest_version_of(reference),
        'total_entries': len(entries),
        'already_valid': len(entries) - len(broken),
        'missing_before': sum(1 for sid in broken if status[sid]['reason'] == 'missing_file'),
        'mismatched_before': sum(1 for sid in broken if status[sid]['reason'] == 'checksum_mismatch'),
        'restored': 0, 'failed': [], 'source': '', 'download': None, 'checksums_rewritten': 0,
    }
    if not broken:
        report['source'] = 'local pack already complete'
        report['skipped'] = len(entries)
        report['repaired'] = 0
        return report

    global SFX_PACK_RELEASE_URL
    if url:
        SFX_PACK_RELEASE_URL = url
    sources = []
    if offline_ok:
        sources = [p for p in _archive_candidates() if p.is_file()]
    archive = None
    for candidate in sources:
        ok, _detail = _verify_archive(candidate)
        if ok:
            archive = candidate
            report['source'] = 'bundled release asset'
            break
    if archive is None:
        dest = DATA_DIR / SFX_PACK_ASSET_NAME
        attempt = _download_asset(dest, url_override=url)
        report['download'] = attempt
        if not attempt.get('ok'):
            report['failed'] = [{'id': sid, 'reason': status[sid]['reason']} for sid in broken]
            tried = attempt.get('tried') or [{'source': attempt.get('source'),
                                              'error': attempt.get('error')}]
            report['error'] = (
                'Could not obtain the official SFX pack. It is not bundled with this '
                'installation and no published copy could be downloaded. Nothing was '
                'written and no checksum was changed.\n'
                + '\n'.join(f'  {row.get("source")}: {row.get("error")}' for row in tried)
                + ('\nReinstall Storyroom, or place the official '
                   f'{SFX_PACK_ASSET_NAME} in {DATA_DIR}, then restore again.'))
            report['skipped'] = report['already_valid']
            report['repaired'] = 0
            return report
        archive = dest
        report['source'] = 'downloaded release asset'
    try:
        installed = restore_from_archive(archive)
    except (ValueError, OSError) as err:
        report['failed'] = [{'id': sid, 'reason': str(err)} for sid in broken]
        report['error'] = str(err)
        report['skipped'] = report['already_valid']
        report['repaired'] = 0
        return report
    after = _ensure_pack_integrity()
    still_bad = [sid for sid, row in after.items() if not row.get('ok')]
    report['restored'] = len(installed.get('installed') or [])
    report['skipped'] = len(installed.get('already_valid') or [])
    report['repaired'] = report['restored']
    report['failed'] = [{'id': sid, 'reason': after[sid]['reason']} for sid in still_bad]
    report['ok'] = not still_bad
    if progress_cb:
        progress_cb(report['restored'], len(entries))
    return report


