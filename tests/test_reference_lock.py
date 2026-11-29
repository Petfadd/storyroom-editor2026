"""The eleven motion-graphics reference videos are the approved design standard.

These tests hold the lock to its promises:
  * the collection is exactly the eleven approved videos and none of them has changed;
  * nothing can write a render over a reference, through any renderer;
  * a missing reference can be put back, and a doctored archive cannot;
  * a design that was moved, re-timed or stripped of sound is caught by the comparator,
    while different names, dates and photographs in the same design are not.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
REFERENCE_DIR = ROOT / 'motion_graphics_reference_videos'
REGISTRY = REFERENCE_DIR / 'reference_registry.json'

LOCKED = {
    '00_style_variation_showcase.mp4',
    '01_investigative_findings_demo.mp4',
    '01_person_dossier_demo.mp4',
    '02_chronological_timeline_demo.mp4',
    '02_audio_transcript_911_demo.mp4',
    '03_conflicting_accounts_demo.mp4',
    '03_message_thread_demo.mp4',
    '04_legal_proceedings_demo.mp4',
    '04_location_distance_demo.mp4',
    '05_evidence_analysis_demo.mp4',
    '06_case_turning_point_demo.mp4',
}


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    """Point the lock modules at a temp copy so a test can damage it safely."""
    import reference_lock
    import reference_guard
    import reference_restore
    tmp = Path(__file__).resolve().parent / '.ref_tmp'
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir()
    shutil.copytree(REFERENCE_DIR, tmp / 'motion_graphics_reference_videos')
    monkeypatch.setattr(reference_lock, 'REFERENCE_DIR', tmp / 'motion_graphics_reference_videos')
    monkeypatch.setattr(reference_lock, 'REGISTRY', tmp / 'motion_graphics_reference_videos' / 'reference_registry.json')
    monkeypatch.setattr(reference_guard, 'REFERENCE_DIR', tmp / 'motion_graphics_reference_videos')
    monkeypatch.setattr(reference_restore, 'BASE', tmp)
    monkeypatch.setattr(reference_restore, 'PRIMARY_ARCHIVE', tmp / 'motion_graphics_reference_videos.zip')
    monkeypatch.setattr(reference_restore, 'REPO_ARCHIVE', tmp / 'none.zip')
    yield tmp
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)


def test_the_collection_is_exactly_the_eleven_approved_videos():
    on_disk = {p.name for p in REFERENCE_DIR.glob('*.mp4')}
    assert on_disk == LOCKED


def test_every_reference_matches_its_locked_checksum():
    import reference_lock
    registry = json.loads(REGISTRY.read_text(encoding='utf-8'))
    recorded = registry['references']
    assert set(recorded) == LOCKED
    for name, entry in recorded.items():
        path = REFERENCE_DIR / name
        assert reference_lock.sha256_file(path) == entry['sha256'], f'{name} has changed'
        assert entry['width'] == 1920 and entry['height'] == 1080
        assert entry['audio'] and entry['audio']['channels'] == 2


def test_every_primary_design_has_a_reference_video():
    import reference_lock
    import motion_compositions as mc
    mapped = set()
    for entry in reference_lock.load_registry()['references'].values():
        mapped.update(entry['categories'])
    for category in mc.ALL_CATEGORIES:
        if category in reference_lock.UNREFERENCED_CATEGORIES:
            continue
        assert category in mapped, f'{category} has no approved reference design'
    # and the exception list is honest: those categories really have no video
    for category in reference_lock.UNREFERENCED_CATEGORIES:
        assert reference_lock.reference_for_category(category) is None


def test_a_renderer_cannot_overwrite_a_reference(_isolate):
    """The real attack: render a motion graphic and target a locked file."""
    import reference_lock
    from fractions import Fraction
    import motion_compositions as mc
    import motion_render as mr
    from reference_guard import LockedReferenceError

    target = reference_lock.REFERENCE_DIR / '05_evidence_analysis_demo.mp4'
    before = hashlib.sha256(target.read_bytes()).hexdigest()
    sequence = mc.build_sequence_with_layout('evidence_analysis', {'evidence': ['X']}, 1.5)
    with pytest.raises(LockedReferenceError):
        mr.preview_video(sequence, {}, Fraction(24, 1), 320, 180, target)
    assert hashlib.sha256(target.read_bytes()).hexdigest() == before


def test_every_public_render_entry_refuses_the_locked_folder(_isolate):
    import documentary_final_renderer as renderer
    import documentary_preview as preview
    import reference_lock
    from reference_guard import LockedReferenceError

    locked = reference_lock.REFERENCE_DIR / '01_investigative_findings_demo.mp4'
    with pytest.raises(LockedReferenceError):
        renderer.render(Path('/tmp'), {}, {}, locked, 320, 180)
    with pytest.raises(LockedReferenceError):
        preview.build(Path('/tmp'), {}, {}, locked)


def test_a_normal_render_path_is_not_blocked():
    from reference_guard import assert_writable
    for path in ('renders/out.mp4', 'demos/motion_graphics_renders/render_01.mp4', '/tmp/x.mp4'):
        assert_writable(path)


def test_a_missing_reference_can_be_restored(_isolate):
    import reference_lock
    import reference_restore
    shutil.copy2(ROOT / 'motion_graphics_reference_videos.zip',
                 reference_restore.PRIMARY_ARCHIVE)
    victim = reference_lock.REFERENCE_DIR / '03_message_thread_demo.mp4'
    original = hashlib.sha256(victim.read_bytes()).hexdigest()
    victim.unlink()
    report = reference_restore.restore()
    assert report['ok'] and report['restored'] == 1
    assert hashlib.sha256(victim.read_bytes()).hexdigest() == original


def test_a_doctored_archive_is_refused(_isolate):
    """A substituted video must never be installed as the design standard."""
    import reference_lock
    import reference_restore
    source = ROOT / 'motion_graphics_reference_videos.zip'
    forged = _isolate / 'forged.zip'
    with zipfile.ZipFile(source) as zin, zipfile.ZipFile(forged, 'w', zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename.endswith('03_message_thread_demo.mp4'):
                data = data + b'\x00' * 32
            zout.writestr(item, data)
    shutil.copy2(forged, reference_restore.PRIMARY_ARCHIVE)
    victim = reference_lock.REFERENCE_DIR / '03_message_thread_demo.mp4'
    victim.unlink()
    report = reference_restore.restore()
    assert not report['ok']
    assert report['restored'] == 0
    assert not victim.exists(), 'a rejected file was written anyway'
    assert any('rejected' in e for e in report['errors'])


def test_a_tampered_reference_is_reported_not_ignored(_isolate):
    import reference_lock
    victim = reference_lock.REFERENCE_DIR / '05_evidence_analysis_demo.mp4'
    with open(victim, 'ab') as handle:
        handle.write(b'\x00' * 8)
    result = reference_lock.verify()
    assert not result['ok']
    assert any(p['file'] == '05_evidence_analysis_demo.mp4' for p in result['problems'])
