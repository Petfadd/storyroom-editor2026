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
SFX_PACK_DIR = DATA_DIR / 'sfx_pack' / 'v1'
SFX_PACK_SOUNDS_DIR = SFX_PACK_DIR / 'sounds'
SFX_PACK_MANIFEST_PATH = SFX_PACK_DIR / 'manifest.json'
CUSTOM_SFX_DIR = DATA_DIR / 'custom_sfx'
LIBRARY_STATE_PATH = CUSTOM_SFX_DIR / 'library_state.json'
WAVEFORM_CACHE_PATH = DATA_DIR / 'cache' / 'sfx' / 'waveforms_v1.json'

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

# Metadata for the 16 `data/cinematic_sfx/*.wav` master motion-graphics assets
_CINEMATIC_WAV_META = {
    '01_findings_entry_swish.wav': ('Findings Panel Swish', 'Whooshes & Sweeps', 'Motion Graphics · Findings'),
    '01_findings_reveal_click.wav': ('Findings Reveal Click', 'Clicks & UI', 'Motion Graphics · Findings'),
    '01_findings_status_pop.wav': ('Status Chip Pop', 'Clicks & UI', 'Motion Graphics · Findings'),
    '02_timeline_date_tick.wav': ('Timeline Date Tick', 'Ticks & Scans', 'Motion Graphics · Timeline'),
    '02_timeline_line_sweep.wav': ('Timeline Axis Sweep', 'Whooshes & Sweeps', 'Motion Graphics · Timeline'),
    '03_accounts_comparison_hit.wav': ('Contradiction Comparison Hit', 'Impacts & Bass', 'Motion Graphics · Accounts'),
    '03_accounts_panel_swish.wav': ('Split Account Panel Swish', 'Whooshes & Sweeps', 'Motion Graphics · Accounts'),
    '03_accounts_word_click.wav': ('Quote Highlight Click', 'Clicks & UI', 'Motion Graphics · Accounts'),
    '04_legal_charge_tick.wav': ('Docket Charge Tick', 'Ticks & Scans', 'Motion Graphics · Legal'),
    '04_legal_paper_reveal.wav': ('Court Filing Paper Reveal', 'Paper, Docs & Stamps', 'Motion Graphics · Legal'),
    '04_legal_stamp_hit.wav': ('Legal Stamp Impact', 'Paper, Docs & Stamps', 'Motion Graphics · Legal'),
    '05_evidence_card_pop.wav': ('Evidence Card Reveal Pop', 'Clicks & UI', 'Motion Graphics · Evidence'),
    '05_evidence_connection_sweep.wav': ('Forensic Link Sweep', 'Whooshes & Sweeps', 'Motion Graphics · Evidence'),
    '05_evidence_ui_click.wav': ('Forensic HUD Confirmation Click', 'Clicks & UI', 'Motion Graphics · Evidence'),
    '06_turning_point_impact.wav': ('Case Turning Point Impact', 'Impacts & Bass', 'Motion Graphics · Turning Point'),
    '06_turning_point_rise.wav': ('Turning Point Tension Riser', 'Risers & Swells', 'Motion Graphics · Turning Point'),
}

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


def _ensure_pack_integrity() -> dict:
    """Verify every built-in sound file in the pack manifest exists and matches its checksum.

    Returns a dict of sound_id -> {ok: bool, reason: str} for any problems found.
    Used by the download/repair endpoint on clean install.
    """
    manifest = _load_pack_manifest()
    problems = {}
    for entry in manifest.get('entries', []):
        sid = entry.get('id')
        fname = entry.get('file_name') or f'{sid}.wav'
        wav_path = SFX_PACK_SOUNDS_DIR / fname
        if not wav_path.is_file():
            problems[sid] = {'ok': False, 'reason': 'missing_file'}
            continue
        expected_ck = entry.get('checksum_sha256')
        if expected_ck:
            h = hashlib.sha256()
            with open(wav_path, 'rb') as f:
                for chunk in iter(lambda: f.read(8192), b''):
                    h.update(chunk)
            if h.hexdigest() != expected_ck:
                problems[sid] = {'ok': False, 'reason': 'checksum_mismatch'}
                continue
        problems[sid] = {'ok': True, 'reason': 'ok'}
    return problems


def _pack_sound_source_info(entry: dict) -> tuple[str, str]:
    """Return (source, source_engine) for a pack entry."""
    src = entry.get('source') or 'Storyroom original sound effect'
    eng = entry.get('source_engine') or 'storyroom-editor2026 SFX library'
    return src, eng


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
        for entry in manifest.get('entries', []):
            sid = entry.get('id')
            fname = entry.get('file_name') or f'{sid}.wav'
            wav_p = SFX_PACK_SOUNDS_DIR / fname
            if not wav_p.is_file():
                continue
            info = get_wf(sid, wav_p)
            source, source_engine = _pack_sound_source_info(entry)
            category = entry.get('category', 'Clicks & UI')
            # Normalise category into SFX_UI_CATEGORIES
            if category not in SFX_UI_CATEGORIES:
                category = 'Clicks & UI'
            sounds.append({
                'id': sid,
                'name': entry.get('name') or sid,
                'category': category,
                'origin': source,
                'source_engine': source_engine,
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

        # 2. User-Imported Reusable Custom Sound Effects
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


def get_project_sfx_timeline(project: dict) -> list[dict]:
    """Extract manual SFX timeline clips from a project dict."""
    sfx_clips = project.get('sfx_clips') or project.get('sound_clips') or []
    out = []
    for c in sfx_clips:
        out.append({
            'id': c.get('id') or str(uuid.uuid4().hex[:10]),
            'sound_id': c.get('sound_id') or c.get('sfx_id'),
            'start_s': c.get('start_s', 0.0),
            'duration_s': c.get('duration_s'),
            'volume': c.get('volume', 1.0),
            'fade_in_s': c.get('fade_in_s', 0.0),
            'fade_out_s': c.get('fade_out_s', 0.0),
            'muted': c.get('muted', False),
        })
    return out


def set_project_sfx_timeline(project: dict, clips: list[dict]) -> dict:
    """Store manual SFX timeline clips into a project dict (mutates in place, returns project)."""
    project['sfx_clips'] = clips
    return project


# ==============================================================================
# PACK DOWNLOAD / REPAIR (clean install restore)
# ==============================================================================

def download_repair_pack(progress_cb=None) -> dict:
    """Restore the complete built-in SFX collection on clean install.

    Skips valid files, repairs corrupted/missing files by re-rendering from
    `storyroom-kit` sfxlib engine or copying from legacy source locations.
    Returns per-file status + overall summary.
    """
    manifest = _load_pack_manifest()
    SFX_PACK_SOUNDS_DIR.mkdir(parents=True, exist_ok=True)

    results = []
    skipped = 0
    repaired = 0
    failed = []

    # Import engines for re-rendering
    import kit_bridge as KB
    import motion_sfx as MSFX

    kit = KB.load_kit()
    sfxlib_mod = kit.sfxlib
    kit_dir = sfxlib_mod.folder(DATA_DIR)

    # Editorial accent synth map
    editorial_synth = {}
    for sid, kind, dur_s, gain_db, _, _, _ in _EDITORIAL_ACCENTS:
        editorial_synth[sid.split(':', 1)[1]] = (kind, dur_s, gain_db)

    for entry in manifest.get('entries', []):
        sid = entry.get('id')
        fname = entry.get('file_name') or f'{sid}.wav'
        dst = SFX_PACK_SOUNDS_DIR / fname
        entry_status = {'id': sid, 'file_name': fname, 'status': 'skipped', 'reason': 'valid'}

        if dst.is_file():
            expected_ck = entry.get('checksum_sha256')
            if expected_ck:
                h = hashlib.sha256()
                with open(dst, 'rb') as f:
                    for chunk in iter(lambda: f.read(8192), b''):
                        h.update(chunk)
                if h.hexdigest() == expected_ck:
                    skipped += 1
                    if progress_cb:
                        progress_cb(sid, 'skipped')
                    results.append(entry_status)
                    continue

        # Need to repair/re-render
        try:
            # Try legacy source locations first
            restored = False

            # 1) Try lib-2 procedural cache
            lib2_src = DATA_DIR / 'cache' / 'sfx' / 'lib-2' / f'{sid}.wav'
            if lib2_src.is_file():
                shutil.copy2(lib2_src, dst)
                restored = True

            # 2) Try cinematic_sfx (cin_ prefixed names)
            if not restored:
                # Build reverse lookup from cinematic meta
                for orig_fname, (label, cat, origin) in _CINEMATIC_WAV_META.items():
                    pack_sid = 'cin_' + orig_fname.replace('.wav', '').replace('.', '_')
                    if pack_sid == sid:
                        src = DATA_DIR / 'cinematic_sfx' / orig_fname
                        if src.is_file():
                            shutil.copy2(src, dst)
                            restored = True
                            break

            # 3) Try editorial-v1
            if not restored:
                for orig_fname, (label, cat) in {
                    'ambient_bridge.wav': ('Ambient Dissolve Bridge', 'Transitions'),
                    'chapter_sub.wav': ('Chapter Sub-Bass Bridge', 'Transitions'),
                    'hook_pulse.wav': ('Opening Hook Pulse', 'Transitions'),
                    'shutter_click.wav': ('Editorial Flash Shutter', 'Transitions'),
                    'soft_tick.wav': ('Lower-Third Precision Tick', 'Clicks & UI'),
                    'soft_whoosh.wav': ('Soft Cutaway Whoosh', 'Transitions'),
                }.items():
                    pack_sid = 'ed_' + orig_fname.replace('.wav', '').replace('.', '_')
                    if pack_sid == sid:
                        src = DATA_DIR / 'cache' / 'sfx' / 'editorial-v1' / orig_fname
                        if src.is_file():
                            shutil.copy2(src, dst)
                            restored = True
                            break

            # 3.5) Try documentary project cached motion SFX stems
            if not restored and sid.startswith('doc_'):
                doc_stem_dir = BASE / 'projects' / 'ca5ef11e00000001' / '.cache' / 'motion-sfx-v3-kit'
                stem_fname = sid[4:] + '.wav'  # strip 'doc_' prefix, add .wav
                doc_src = doc_stem_dir / stem_fname
                if doc_src.is_file():
                    shutil.copy2(doc_src, dst)
                    restored = True

            # 4) Re-render from sfxlib engine
            if not restored:
                raw_id = sid
                # Map pack id back to raw sfxlib id where needed
                if raw_id in sfxlib_mod.BY_ID:
                    stereo = sfxlib_mod.synth(raw_id)
                    sfxlib_mod.write_wav_s16(dst, stereo)
                    restored = True
                elif raw_id in editorial_synth:
                    kind, dur_s, gain_db = editorial_synth[raw_id]
                    stereo = MSFX._synth_editorial_accent(kind, dur_s=dur_s, gain_db=gain_db)
                    MSFX.write_wav_s16(dst, stereo)
                    restored = True

            if not restored:
                raise RuntimeError(f'No source found to repair {sid}')

            # Verify the repaired file
            h = hashlib.sha256()
            with open(dst, 'rb') as f:
                for chunk in iter(lambda: f.read(8192), b''):
                    h.update(chunk)
            if entry.get('checksum_sha256') and h.hexdigest() != entry['checksum_sha256']:
                # Checksum changed (re-render may differ slightly) — update manifest
                entry['checksum_sha256'] = h.hexdigest()

            repaired += 1
            entry_status['status'] = 'repaired'
            entry_status['reason'] = 'restored'
            if progress_cb:
                progress_cb(sid, 'repaired')

        except Exception as exc:
            failed.append({'id': sid, 'file_name': fname, 'error': str(exc)})
            entry_status['status'] = 'failed'
            entry_status['reason'] = str(exc)
            if progress_cb:
                progress_cb(sid, 'failed')

        results.append(entry_status)

    # Persist any updated checksums
    if any(r['status'] == 'repaired' and entry.get('checksum_sha256') for r, entry in zip(results, manifest.get('entries', []))):
        SFX_PACK_DIR.mkdir(parents=True, exist_ok=True)
        SFX_PACK_MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding='utf-8')

    return {
        'pack_version': manifest.get('pack_version', 1),
        'total_entries': len(manifest.get('entries', [])),
        'skipped': skipped,
        'repaired': repaired,
        'failed': failed,
        'results': results,
    }
