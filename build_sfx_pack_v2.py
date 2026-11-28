"""Build the permanent Storyroom SFX pack (v2): accurate provenance, immutable manifest.

Pack v1's manifest called 16 synthesized stand-ins "extracted from the original cinematic
motion graphics design". That was not true, and v2 corrects it. Three kinds of material
now live in the pack, and each entry says which it is:

  engine_original         The exact waveform the approved designs were scored with. These
                          are rendered by `storyroom-kit`'s own `sfxlib` recipes, which is
                          the engine `cinegfx` used to place every cue in the 11 approved
                          motion graphics. `engine_cue_map.json` records the placements.
  reference_extraction    A cue recovered from a published reference reel. It carries the
                          reel's file name, checksum and source timestamp. Nothing is
                          extracted today: the reference audio available in this
                          repository (`all-six-demos.mp4`) does not reproduce the cue bus
                          (measured correlation <= 0.06 against the engine's own bus), so
                          no entry claims this kind yet.
  recovered_individual    An individual effect isolated from one of the two 180-second
                          documentary stems, with its source checksum, source timestamps
                          and the measurements that named it. Sustained music beds and
                          speech-like material are excluded, not "cleaned".

What is *not* in the pack any more
----------------------------------
  * the 16 synthesized approximations from Storyroom_Clean_SFX_Samples.zip, which are not
    original material and must not be presented as such;
  * the two 180-second stems, which are complete documentary mixes, not short effects.

Run: `python build_sfx_pack_v2.py` (writes `data/sfx_pack/v2/` and an archive beside the
data folder). It is deterministic: the same engine and the same stems give byte-identical
files, so the manifest checksums stay valid on every machine.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import wave
import zipfile
from pathlib import Path

import numpy as np

BASE = Path(__file__).resolve().parent
DATA = BASE / 'data'
PACK_DIR = DATA / 'sfx_pack' / 'v2'
SOUNDS = PACK_DIR / 'sounds'
VERSIONS = PACK_DIR / 'manifest_versions'
ARCHIVE = DATA / 'storyroom-sfx-pack-v2.zip'
KIT = BASE / 'storyroom-kit'
STEM_NAMES = (
    'doc_stem-6163513908e3cb8110b91706.wav',
    'doc_stem-dc1b66b3ae4908d657f2b849.wav',
)
V1 = DATA / 'sfx_pack' / 'v1'

# The v1 categories that were the 16 synthesized approximations.
FAKE_CINEMATIC_PREFIX = 'cin_'

CATEGORY_MAP = {
    'pop': 'Clicks & UI', 'click': 'Clicks & UI', 'click-muted': 'Clicks & UI',
    'cta-click': 'Bells & Subscribe', 'bell': 'Bells & Subscribe', 'notification': 'Bells & Subscribe',
    'typewriter': 'Typewriter & Keys', 'keyboard': 'Typewriter & Keys',
    'tick': 'Ticks & Scans', 'scan': 'Ticks & Scans',
    'paper': 'Paper, Docs & Stamps', 'document': 'Paper, Docs & Stamps', 'shutter': 'Paper, Docs & Stamps',
    'thump': 'Impacts & Bass', 'bass-impact': 'Impacts & Bass', 'pulse': 'Impacts & Bass',
    'riser': 'Risers & Swells', 'tonal-sweep': 'Whooshes & Sweeps', 'swell': 'Risers & Swells',
    'whoosh': 'Whooshes & Sweeps', 'reverse-whoosh': 'Whooshes & Sweeps',
    'transition-impact': 'Transitions',
}
CATEGORY_ORDER = ['Whooshes & Sweeps', 'Clicks & UI', 'Bells & Subscribe', 'Typewriter & Keys',
                  'Ticks & Scans', 'Paper, Docs & Stamps', 'Impacts & Bass', 'Risers & Swells',
                  'Transitions', 'Recovered from Stems']


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def write_wav16(path: Path, stereo: np.ndarray, rate: int = 48000) -> bytes:
    pcm = np.clip(as_samples_first(stereo), -1.0, 1.0)
    raw = (pcm * 32767.0).astype('<i2').tobytes()
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(raw)
    return (path.read_bytes())


def as_samples_first(stereo: np.ndarray) -> np.ndarray:
    """Accept either [n, channels] or [channels, n] and return [n, channels]."""
    arr = np.asarray(stereo, dtype=np.float32)
    if arr.ndim == 1:
        return np.stack([arr, arr], axis=1)
    if arr.shape[0] in (1, 2) and arr.shape[1] > 2:
        return arr.T
    return arr


def peak_rms(stereo: np.ndarray) -> tuple[float, float, float]:
    arr = as_samples_first(stereo)
    peak = float(np.abs(arr).max()) if arr.size else 0.0
    rms = float(np.sqrt((arr.astype(np.float64) ** 2).mean())) if arr.size else 0.0
    db = lambda v: round(20 * np.log10(v + 1e-12), 1)
    return db(peak), db(rms), round(arr.shape[0] / 48000.0, 4)


def kit():
    if str(KIT) not in sys.path:
        sys.path.insert(0, str(KIT))
    from storyroom_kit import sfxlib
    return sfxlib


def engine_entries() -> list[dict]:
    sfxlib = kit()
    entries = []
    for sid, row in sfxlib.BY_ID.items():
        category, label, intensity = row[1], row[2], row[3]
        stereo, sync = sfxlib.synth(sid)
        path = SOUNDS / f'{sid}.wav'
        raw = write_wav16(path, np.asarray(stereo, dtype=np.float32))
        peak_db, rms_db, dur = peak_rms(np.asarray(stereo, dtype=np.float32))
        entries.append({
            'id': sid,
            'name': label,
            'category': CATEGORY_MAP.get(category, 'Clicks & UI'),
            'engine_category': category,
            'duration_s': dur,
            'sample_rate': 48000,
            'channels': 2,
            'file_name': f'{sid}.wav',
            'checksum_sha256': sha256_bytes(raw),
            'bytes': len(raw),
            'peak_db': peak_db,
            'rms_db': rms_db,
            'sync_s': sync,
            'intensity': intensity,
            'provenance': 'engine_original',
            'source': 'Rendered by the approved engine: storyroom-kit/storyroom_kit/sfxlib.py recipe '
                      f'"{sid}" — the same engine (cinegfx) that scored the 11 approved motion graphics.',
            'source_engine': 'storyroom-kit sfxlib (cinegfx cue engine)',
            'original': True,
            'built_in': True,
            'attribution': 'None required.',
            'license': 'No third-party material. Made by this program; free to use, change and publish (CC0-equivalent).',
        })
    return entries


def cue_map() -> dict:
    path = PACK_DIR / 'engine_cue_map.json'
    if path.is_file():
        return json.loads(path.read_text(encoding='utf-8'))
    import origin_cue_map
    return origin_cue_map.build_map()


def stem_sources() -> list[Path]:
    out = []
    for name in STEM_NAMES:
        for candidate in (V1 / 'sounds' / name, DATA / 'custom_sfx' / name):
            if candidate.is_file():
                out.append(candidate)
                break
    return out


def recovered_entries(threshold: float = 0.95) -> tuple[list[dict], dict]:
    """Every individually isolatable effect from the stems, each kept exactly once.

    The two stems carry the same SFX bus (their extracted events correlate at 1.00), so an
    event found in both is ONE sound, recorded with both stems as sources, not two copies.
    """
    import sfx_recovery as REC
    from sfx_recovery import slug
    entries: list[dict] = []
    report: dict = {'stems': [], 'excluded': [], 'merged_across_stems': 0}
    library = REC._engine_library()
    kept_all: list[dict] = []
    for stem in stem_sources():
        result = REC.extract(stem, SOUNDS, threshold, library=library)
        report['stems'].append({
            'file': stem.name, 'sha256': result['source_sha256'],
            'duration_s': result['source_duration_s'], 'events_found': result['events_found'],
            'kept': len(result['kept']), 'excluded': len(result['rejected']),
        })
        for item in result['rejected']:
            report['excluded'].append({
                'source_file': stem.name, 'source_start_s': item['source_start_s'],
                'source_end_s': item['source_end_s'], 'reason': item['reason'],
                'duration_s': item['duration_s'],
            })
        for item in result['kept']:
            kept_all.append(dict(item, stem=stem, stem_sha=result['source_sha256']))

    unique: list[dict] = []
    for item in kept_all:
        duplicate = None
        for prior in unique:
            if prior['stem'] == item['stem']:
                continue
            n = min(len(prior['audio']), len(item['audio']))
            if n >= int(0.2 * 48000) and REC._corr(prior['audio'][:n], item['audio'][:n]) >= 0.98:
                duplicate = prior
                break
        if duplicate is not None:
            duplicate.setdefault('also_in', []).append({'file': item['stem'].name,
                                                        'start_s': item['start_s'], 'end_s': item['end_s']})
            report['merged_across_stems'] += 1
            continue
        unique.append(item)

    # Deterministic naming: family order, then source time; variants numbered per family.
    unique.sort(key=lambda it: (it['family'], it['start_s'], it['stem'].name))
    counters: dict[str, int] = {}
    for item in unique:
        family = item['family']
        counters[family] = counters.get(family, 0) + 1
        base = item['name'].split(',')[0].strip() if item['match'] else item['name']
        variant = counters[family]
        name = base if variant == 1 else f'{base} {variant}'
        sid = f'rec_{slug(name)}'
        path = SOUNDS / f'{sid}.wav'
        REC.write_wav(path, item['audio'])
        raw = path.read_bytes()
        m = item['measure']
        match = item['match']
        entry = {
            'id': sid,
            'name': name,
            'category': 'Recovered from Stems',
            'duration_s': m['duration_s'],
            'sample_rate': 48000,
            'channels': 2,
            'file_name': f'{sid}.wav',
            'checksum_sha256': sha256_bytes(raw),
            'bytes': len(raw),
            'peak_db': m['peak_db'],
            'rms_db': m['rms_db'],
            'sync_s': m['onset_s'],
            'intensity': 1 if m['peak_db'] <= -15 else 2,
            'provenance': 'recovered_individual',
            'source': f"Individual effect isolated from {item['stem'].name} "
                      f"({item['start_s']:.2f}-{item['end_s']:.2f} s of that stem). "
                      f"Named from measured descriptors: flatness {m['flatness']}, "
                      f"centroid {m['centroid_hz']} Hz, harmonicity {m['harmonicity']}.",
            'source_engine': 'documentary stem (SFX bus)',
            'source_file': item['stem'].name,
            'source_sha256': item['stem_sha'],
            'source_start_s': item['start_s'],
            'source_end_s': item['end_s'],
            'original': False,
            'built_in': True,
            'attribution': 'Recovered from this repository’s own documentary stem.',
            'license': 'No third-party material.',
            'measures': m,
            'engine_match': match,
        }
        if item.get('also_in'):
            entry['also_in'] = item['also_in']
            entry['source'] += (' The same waveform also appears in '
                                + ', '.join(f"{x['file']} at {x['start_s']:.2f} s" for x in item['also_in']) + '.')
        if match:
            entry['name'] = f"{name} (engine {match['engine_sound_id']})"
            entry['id'] = sid + '_engine_' + match['engine_sound_id']
            entry['file_name'] = entry['id'] + '.wav'
            (SOUNDS / f'{sid}.wav').replace(SOUNDS / entry['file_name'])
        entries.append(entry)
    return entries, report


def editorial_entries() -> list[dict]:
    import sfx_library as S
    import motion_sfx as MSFX
    out = []
    for raw_id, kind, dur_s, gain_db, label, category, origin in S._EDITORIAL_ACCENTS:
        stereo = MSFX._synth_editorial_accent(kind, dur_s=dur_s, gain_db=gain_db)
        sid = raw_id.replace(':', '_')
        path = SOUNDS / f'{sid}.wav'
        raw = write_wav16(path, stereo.astype(np.float32))
        peak_db, rms_db, dur = peak_rms(stereo.astype(np.float32))
        out.append({
            'id': sid,
            'legacy_id': raw_id,
            'name': label,
            'category': category,
            'engine_category': kind,
            'duration_s': dur,
            'sample_rate': 48000,
            'channels': 2,
            'file_name': f'{sid}.wav',
            'checksum_sha256': sha256_bytes(raw),
            'bytes': len(raw),
            'peak_db': peak_db,
            'rms_db': rms_db,
            'sync_s': 0.0,
            'intensity': 1,
            'provenance': 'engine_original',
            'source': f'Rendered by motion_sfx._synth_editorial_accent("{kind}"), the editorial '
                      'accent engine used for transitions, CTA and name labels.',
            'source_engine': 'motion_sfx editorial accent engine',
            'original': True,
            'built_in': True,
            'attribution': 'None required.',
            'license': 'No third-party material. Made by this program; free to use, change and publish (CC0-equivalent).',
        })
    return out


def attach_cue_placements(entries: list[dict]) -> None:
    mapping = cue_map()
    cues = mapping.get('cues') or {}
    for entry in entries:
        if entry['provenance'] != 'engine_original':
            continue
        row = cues.get(entry['id']) or cues.get(str(entry.get('legacy_id', '')).split(':')[-1])
        if not row:
            continue
        entry['reference_placements'] = row['placements']
        entry['reference_roles'] = row['roles']
        entry['source'] = (f"Rendered by the approved engine: storyroom-kit/storyroom_kit/sfxlib.py recipe "
                           f"\"{entry.get('engine_category')} / {entry['id']}\". Placed by cinegfx in the approved "
                           f"designs: " + ', '.join(sorted({p['design_label'] for p in row['placements']})) + '.')


def build(keep_archive: bool = True) -> dict:
    if SOUNDS.exists():
        shutil.rmtree(SOUNDS)
    SOUNDS.mkdir(parents=True)

    engine = engine_entries()
    attach_cue_placements(engine)
    editorial = editorial_entries()
    recovered, report = recovered_entries()

    entries = engine + editorial + recovered
    entries.sort(key=lambda e: (CATEGORY_ORDER.index(e['category']) if e['category'] in CATEGORY_ORDER else 99,
                                e['name'].lower()))

    fakes = sorted(p.name for p in (V1 / 'sounds').glob(f'{FAKE_CINEMATIC_PREFIX}*.wav'))
    stems = sorted(p.name for p in (V1 / 'sounds').glob('doc_stem-*.wav'))
    manifest = {
        'pack_version': 2,
        'pack_name': 'Storyroom Original SFX Library',
        'pack_description': 'The effects the approved designs were scored with, plus the individual effects '
                            'that can be cleanly isolated from the documentary stems. Complete mixes, music '
                            'beds, narration and dialogue are not part of this library.',
        'pack_date': '2026-11-28',
        'pack_license': 'No third-party material. Engine originals are made by this program (CC0-equivalent); '
                        'recovered individuals come from this repository’s own documentary stem.',
        'provenance_policy': {
            'engine_original': 'Rendered by the same engine (storyroom-kit sfxlib / motion_sfx) that scored the '
                               '11 approved motion graphics.',
            'reference_extraction': 'Recovered from a reference reel; carries the reel name, checksum and timestamp.',
            'recovered_individual': 'Isolated from a documentary stem with source checksum and timestamps.',
        },
        'corrections_from_v1': {
            'misrepresented_as_extractions': {
                'count': len(fakes),
                'files': fakes,
                'note': 'These 16 files are byte-identical to Storyroom_Clean_SFX_Samples.zip, which its own '
                        'README calls "original synthesized approximations ... NOT extracted from '
                        'all-six-demos.mp4". v1 called them extractions; v2 does not carry them at all.',
            },
            'stems_offered_as_sounds': {
                'count': len(stems),
                'files': stems,
                'note': 'Complete 180-second documentary mixes. Removed as sounds; the individual effects that '
                        'can be isolated cleanly now appear under "Recovered from Stems".',
            },
        },
        'stem_recovery': report,
        'cue_map': {k: v for k, v in cue_map().items() if k in ('source', 'reel_total_s', 'cue_count', 'sequences')},
        'counts': {
            'total': len(entries),
            'engine_original': sum(1 for e in entries if e['provenance'] == 'engine_original'),
            'reference_extraction': sum(1 for e in entries if e['provenance'] == 'reference_extraction'),
            'recovered_individual': sum(1 for e in entries if e['provenance'] == 'recovered_individual'),
        },
        'entries': entries,
    }
    PACK_DIR.mkdir(parents=True, exist_ok=True)
    (PACK_DIR / 'manifest.json').write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding='utf-8')
    (PACK_DIR / 'PROVENANCE.md').write_text(provenance_doc(manifest), encoding='utf-8')

    # The immutable reference manifest: written once, never rewritten by the app.
    VERSIONS.mkdir(parents=True, exist_ok=True)
    ref = VERSIONS / 'manifest-v2.json'
    ref.write_text(json.dumps(dict(manifest, immutable=True, committed_version=2), indent=1, ensure_ascii=False),
                   encoding='utf-8')

    if keep_archive:
        write_archive(manifest)
    return manifest


def write_archive(manifest: dict) -> Path:
    with zipfile.ZipFile(ARCHIVE, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr('manifest.json', json.dumps(manifest, indent=1, ensure_ascii=False))
        for entry in manifest['entries']:
            zf.write(SOUNDS / entry['file_name'], f"sounds/{entry['file_name']}")
        if (PACK_DIR / 'PROVENANCE.md').is_file():
            zf.write(PACK_DIR / 'PROVENANCE.md', 'PROVENANCE.md')
    return ARCHIVE


def provenance_doc(manifest: dict) -> str:
    c = manifest['counts']
    lines = [
        '# Storyroom SFX pack v2 - provenance',
        '',
        f"{c['total']} sounds: {c['engine_original']} engine originals, "
        f"{c['reference_extraction']} reference extractions, {c['recovered_individual']} recovered individuals.",
        '',
        '## What was wrong in v1',
        '',
        f"- {len(manifest['corrections_from_v1']['misrepresented_as_extractions']['files'])} files were called "
        '"extracted from the original cinematic motion graphics design". They are byte-identical to '
        'Storyroom_Clean_SFX_Samples.zip, whose own README says they are synthesized approximations. '
        'They are not in v2.',
        f"- {len(manifest['corrections_from_v1']['stems_offered_as_sounds']['files'])} complete 180-second "
        'documentary stems were listed as ordinary sounds. They are not in v2; the individual effects '
        'that isolate cleanly from them are, under "Recovered from Stems".',
        '',
        '## Recovered individuals',
        '',
    ]
    for row in manifest['stem_recovery']['stems']:
        lines.append(f"- {row['file']} (sha256 {row['sha256'][:16]}...): {row['events_found']} runs, "
                     f"{row['kept']} kept, {row['excluded']} excluded.")
    lines.append('')
    lines.append('Excluded material (never repackaged as short effects):')
    for row in manifest['stem_recovery']['excluded']:
        lines.append(f"- {row['source_start_s']:.2f}-{row['source_end_s']:.2f} s: {row['reason']}")
    lines.append('')
    lines.append('## Checksums')
    lines.append('')
    lines.append('Every entry’s checksum is fixed in `manifest_versions/manifest-v2.json`, which the '
                 'editor never rewrites. A file that fails its checksum is replaced from the official '
                 'release asset; it is never accepted by changing the manifest.')
    return '\n'.join(lines) + '\n'


def main() -> int:
    manifest = build()
    print(f"pack v2: {manifest['counts']} ")
    print(f"folder: {PACK_DIR}  archive: {ARCHIVE} ({ARCHIVE.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
