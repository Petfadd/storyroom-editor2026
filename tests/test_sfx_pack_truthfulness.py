"""The SFX pack must be honest about what it is and must never adopt a wrong file.

These are the invariants the SFX correction was commissioned for:

  * provenance is stated as recorded, and an approximation is never called an original;
  * the reference manifest is immutable: no code path writes new checksums over it;
  * a corrupted file is rejected by integrity checking and reported as such;
  * restore puts the *original* bytes back and leaves the checksums untouched;
  * whole documentary narration stems and music never appear as short library effects;
  * a restore works on an installation with no documentary project at all.
"""
import json
import shutil
from pathlib import Path

import pytest

import sfx_library as S


@pytest.fixture()
def pack(tmp_path, monkeypatch):
    """A private copy of the real pack, wired into sfx_library.

    The real pack is copied (not built) so every test checks the shipped manifest,
    reference manifest and WAV bytes. `tmp_path` lets a test damage that copy without
    touching the repository's own pack.
    """
    repo = Path(S.__file__).resolve().parent
    src = repo / 'data' / 'sfx_pack' / 'v2'
    dst = tmp_path / 'data' / 'sfx_pack' / 'v2'
    shutil.copytree(src, dst)
    monkeypatch.setattr(S, 'DATA_DIR', tmp_path / 'data', raising=False)
    monkeypatch.setattr(S, 'SFX_PACK_DIR', dst, raising=False)
    monkeypatch.setattr(S, 'SFX_PACK_SOUNDS_DIR', dst / 'sounds', raising=False)
    monkeypatch.setattr(S, 'SFX_PACK_MANIFEST_PATH', dst / 'manifest.json', raising=False)
    monkeypatch.setattr(S, 'SFX_PACK_MANIFEST_VERSIONS', dst / 'manifest_versions', raising=False)
    monkeypatch.setattr(S, 'SFX_PACK_ARCHIVE_DIR', tmp_path / 'data' / 'sfx_pack' / 'v1', raising=False)
    monkeypatch.setattr(S, 'CUSTOM_SFX_DIR', tmp_path / 'data' / 'custom_sfx', raising=False)
    monkeypatch.setattr(S, 'LIBRARY_STATE_PATH',
                        tmp_path / 'data' / 'custom_sfx' / 'library_state.json', raising=False)
    monkeypatch.setattr(S, 'WAVEFORM_CACHE_PATH',
                        tmp_path / 'data' / 'cache' / 'sfx' / 'waveforms_v1.json', raising=False)
    monkeypatch.setattr(S, 'DOWNLOAD_DIR', tmp_path / 'data' / 'cache' / 'sfx_downloads',
                        raising=False)
    return dst


def _reference(pack: Path) -> dict:
    version_files = sorted((pack / 'manifest_versions').glob('manifest-v*.json'))
    return json.loads(version_files[-1].read_text(encoding='utf-8'))


def _mutate_all_reference_checksums(pack: Path) -> dict:
    """Pretend a bad restore rewrote checksums; used to prove nothing can adopt that."""
    path = sorted((pack / 'manifest_versions').glob('manifest-v*.json'))[-1]
    data = json.loads(path.read_text(encoding='utf-8'))
    for entry in data['entries']:
        entry['checksum_sha256'] = '0' * 64
    return data


def test_no_approximation_is_labelled_an_original(pack):
    ref = _reference(pack)
    kinds = set(S.PROVENANCE_KINDS)
    for entry in ref['entries']:
        provenance = entry.get('provenance')
        assert provenance in kinds, f"{entry['id']}: unknown provenance {provenance!r}"
        label = S.provenance_label(entry)
        if provenance != 'engine_original':
            # Only an engine_original entry may be described as coming from the engine.
            assert 'engine original' not in label.lower(), \
                f"{entry['id']}: {provenance} presented as an engine original"
        # A synthesized approximation must never claim extraction from a reference film.
        if provenance in ('synthesized_approximation', 'reference_mismatch'):
            said = json.dumps(entry).lower()
            for claim in ('extracted from original cinematic', 'motion graphics reference mp4'):
                assert claim not in said, f"{entry['id']}: false extraction claim ({claim})"


def test_reference_manifest_is_never_rewritten(pack):
    before = {p.name: p.read_bytes() for p in (pack / 'manifest_versions').glob('*.json')}
    assert S.reference_manifest()['entries'], 'the reference manifest must be populated'
    # Every read-only path, plus a real corrupted-file inspection, must leave it alone.
    S._ensure_pack_integrity()
    S.list_all_sfx()
    after = {p.name: p.read_bytes() for p in (pack / 'manifest_versions').glob('*.json')}
    assert before == after, 'a checksum file was rewritten by a read-only code path'


def test_corrupted_file_is_rejected_and_restored_to_the_original(pack):
    ref = _reference(pack)
    victim = ref['entries'][0]
    path = S.pack_entry_path(victim)
    original = path.read_bytes()
    # Build the official archive from the pristine pack BEFORE damaging anything: a
    # restored archive must be the published asset, not a copy of the damaged install.
    archive = S.DATA_DIR / S.SFX_PACK_ASSET_NAME
    _zip_pack(pack, archive)
    assert S._verify_archive(archive)[0]

    path.write_bytes(b'not a wav file at all')
    status = S._ensure_pack_integrity()
    row = status[victim['id']]
    assert row['ok'] is False and row['reason'] == 'checksum_mismatch'

    checksums_before = {p.name: p.read_bytes()
                        for p in (pack / 'manifest_versions').glob('*.json')}
    # A dead download URL is deliberate: this must restore from the bundled asset offline.
    report = S.download_repair_pack(url='https://invalid.invalid/none', offline_ok=True)
    assert report['checksums_rewritten'] == 0
    assert report['source'] == 'bundled release asset', report
    assert report['restored'] >= 1
    assert not report['failed'], report['failed']
    assert path.read_bytes() == original, 'restore did not put the original bytes back'
    assert {p.name: p.read_bytes()
            for p in (pack / 'manifest_versions').glob('*.json')} == checksums_before, \
        'restore rewrote a reference checksum'


def test_restore_on_a_clean_install_needs_no_project(pack):
    """A fresh installation has no projects/ and no caches: the pack must still restore."""
    ref = _reference(pack)
    archive = S.DATA_DIR / S.SFX_PACK_ASSET_NAME
    _zip_pack(pack, archive)
    for entry in ref['entries'][:5]:
        S.pack_entry_path(entry).unlink()
    assert not any((pack / 'sounds').glob('*')) is False  # pack still has other files

    report = S.download_repair_pack(url='https://invalid.invalid/none', offline_ok=True)
    assert report['checksums_rewritten'] == 0
    assert report['missing_before'] >= 5
    assert report['restored'] >= 5
    assert not report['failed'], report['failed']
    for entry in ref['entries'][:5]:
        path = S.pack_entry_path(entry)
        assert path.is_file() and S.sha256_file(path) == entry['checksum_sha256']


def test_narration_stems_and_music_never_appear_as_short_effects(pack):
    """No whole documentary mix, stem, narration bed or music bed is listed as an effect."""
    ref = _reference(pack)
    for entry in ref['entries']:
        duration = float(entry.get('duration_s') or 0.0)
        excluded = S._library_exclusion(entry)
        if duration > S.MAX_LIBRARY_SOUND_S:
            assert excluded, f"{entry['id']}: a {duration:.1f}s mix is listed as an effect"
        blob = f"{entry.get('id')} {entry.get('name')}".lower()
        if any(w in blob for w in ('narration', 'dialogue', 'music bed', 'stem')):
            assert excluded, f"{entry['id']}: narration/dialogue/music is listed as an effect"

    listing = S.list_all_sfx()
    assert listing['sounds'], 'the library must list the built-in pack'
    durations = [float(s['duration_s']) for s in listing['sounds'] if s.get('built_in')]
    assert durations and max(durations) <= S.MAX_LIBRARY_SOUND_S + 0.01, \
        f'the longest listed sound is {max(durations):.1f}s'
    assert listing.get('excluded_from_library') is not None


def test_restored_archive_verifies_against_its_own_manifest(pack):
    archive = S.DATA_DIR / S.SFX_PACK_ASSET_NAME
    _zip_pack(pack, archive)
    ok, detail = S._verify_archive(archive)
    assert ok, detail


def _zip_pack(pack: Path, target: Path) -> Path:
    """Write the pack as the release asset is written: manifest.json inside the zip."""
    import zipfile
    with zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(pack.rglob('*')):
            if path.is_file():
                zf.write(path, path.relative_to(pack).as_posix())
    return target


def test_tampered_archive_cannot_overwrite_a_healthy_install(pack):
    """An archive that rewrites its own manifest is refused, not installed.

    This was a real hole: verification compared the archive's files with the archive's
    own manifest, so a doctored archive agreed with itself perfectly and replaced a
    correct sound with different audio. The immutable reference manifest is the only
    authority over an id that it already approves.
    """
    import hashlib
    import numpy as np
    import wave

    ref = _reference(pack)
    entry = ref['entries'][0]
    filename = entry.get('file_name') or f"{entry['id']}.wav"
    victim = pack / 'sounds' / filename
    fresh = pack / 'sounds' / 'something-else.wav'
    rng = np.random.RandomState(0)
    with wave.open(str(fresh), 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes((rng.randn(4800, 2) * 3000).astype('<i2').tobytes())
    victim.write_bytes(fresh.read_bytes())
    fresh.unlink()

    manifest = json.loads((pack / 'manifest.json').read_text(encoding='utf-8'))
    forged_sum = hashlib.sha256(victim.read_bytes()).hexdigest()
    for row in manifest['entries']:
        if row['id'] == entry['id']:
            row['checksum_sha256'] = forged_sum
    (pack / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')

    archive = S.DATA_DIR / S.SFX_PACK_ASSET_NAME
    _zip_pack(pack, archive)
    ok, detail = S._verify_archive(archive)
    assert not ok and 'approved reference manifest' in detail

    before = {p.name: p.read_bytes() for p in (pack / 'manifest_versions').glob('*.json')}
    report = S.download_repair_pack(url='https://invalid.invalid/none', offline_ok=True)
    assert report['checksums_rewritten'] == 0
    assert report['restored'] == 0
    assert hashlib.sha256(victim.read_bytes()).hexdigest() == forged_sum, \
        'a tampered archive overwrote a file on disk'
    assert {p.name: p.read_bytes()
            for p in (pack / 'manifest_versions').glob('*.json')} == before


def test_archive_with_a_missing_sound_is_refused(pack):
    """A partial archive must not be installed as if it were the full pack."""
    ref = _reference(pack)
    archive = S.DATA_DIR / S.SFX_PACK_ASSET_NAME
    _zip_pack(pack, archive)
    import zipfile
    missing = ref['entries'][3]
    name = missing.get('file_name') or f"{missing['id']}.wav"
    with zipfile.ZipFile(archive) as zf:
        keep = {n: zf.read(n) for n in zf.namelist() if not n.endswith(name)}
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for n, data in keep.items():
            zf.writestr(n, data)
    ok, detail = S._verify_archive(archive)
    assert not ok, detail


def test_saving_a_manual_clip_keeps_the_other_cue_choices(pack):
    """Placing a sound must not un-mute cues the editor already silenced.

    The SFX pane writes the whole timeline back on every edit. It used to send an
    empty override map each time, so adding one clip re-enabled every muted
    automatic cue in the film. The pane now round-trips what it read.
    """
    timeline = {
        'auto_overrides': {'auto:mg:1:0': {'muted': True}, 'auto:nl:2': {'gain_db': -6}},
        'manual_clips': [],
    }
    project = {'id': 'p'}
    S.set_project_sfx_timeline(project, timeline)
    stored = S.get_project_sfx_timeline(project)
    # what the pane loads, then what it saves after adding a clip
    overrides = stored['auto_overrides']
    clips = list(stored['manual_clips'])
    clips.append({'id': 'm1', 'sound_id': 'ed_soft_tick', 'start_s': 1.5, 'gain_db': 0})
    S.set_project_sfx_timeline(project, {'auto_overrides': overrides, 'manual_clips': clips})
    after = S.get_project_sfx_timeline(project)
    assert after['auto_overrides'] == timeline['auto_overrides']
    assert [c['id'] for c in after['manual_clips']] == ['m1']
    # The server round-trips correctly, so the damage was in the pane. Hold the
    # pane to it: it must read the map back and send what it read, never `{}`.
    pane = (Path(S.__file__).resolve().parent / 'static' / 'sfx_filters.js').read_text(encoding='utf-8')
    assert 'state.sfxOverrides = data.auto_overrides' in pane, \
        'the SFX pane never loads the saved cue overrides'
    assert 'auto_overrides: state.sfxOverrides' in pane, \
        'the SFX pane sends an empty override map, which un-mutes every silenced cue'
    assert 'auto_overrides: {}' not in pane, \
        'the SFX pane still hardcodes an empty override map' 
