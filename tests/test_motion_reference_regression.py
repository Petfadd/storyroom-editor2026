"""A change may not alter an approved motion-graphics design without approval.

The comparator is the gate, so the gate itself is tested against alterations a
redesign would actually make. It must catch a moved composition and a lost soundtrack,
and it must NOT call different names, dates and photographs a design change -- that is
the whole point of a template.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

REFERENCE = ROOT / 'motion_graphics_reference_videos' / '05_evidence_analysis_demo.mp4'


@pytest.fixture(scope='module')
def ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


@pytest.fixture(scope='module')
def variants(tmp_path_factory, ffmpeg):
    """Altered copies of one reference design, built once."""
    out = tmp_path_factory.mktemp('variants')
    if not REFERENCE.is_file():
        pytest.skip('reference videos are not present in this checkout')

    def make(name, args):
        target = out / name
        subprocess.run([ffmpeg, '-v', 'error', '-y', '-i', str(REFERENCE), *args, str(target)],
                       check=True)
        return target

    # same design, different content: a legitimate re-use of the template
    content = make('content.mp4', ['-vf', 'eq=brightness=0.04:saturation=1.15',
                                   '-c:v', 'libx264', '-threads', '2', '-c:a', 'aac'])
    # composition changed
    mirrored = make('mirrored.mp4', ['-vf', 'hflip', '-c:v', 'libx264', '-threads', '2', '-c:a', 'aac'])
    # soundtrack removed
    silent = make('silent.mp4', ['-an', '-c:v', 'libx264', '-threads', '2'])
    return {'content': content, 'mirrored': mirrored, 'silent': silent}


def test_the_reference_matches_itself(variants):
    import compare_motion_reference as C
    result = C.compare(REFERENCE, REFERENCE)
    assert result['ok'], result['problems']
    assert result['layout_match'] > 0.99


def test_different_names_and_photos_in_the_same_design_still_pass(variants):
    """A documentary's own names, dates and pictures must not read as a redesign."""
    import compare_motion_reference as C
    result = C.compare(REFERENCE, variants['content'])
    assert result['ok'], result['problems']


def test_a_moved_composition_is_caught(variants):
    import compare_motion_reference as C
    result = C.compare(REFERENCE, variants['mirrored'])
    assert not result['ok']
    assert any('layout' in p for p in result['problems'])


def test_a_missing_soundtrack_is_caught(variants):
    import compare_motion_reference as C
    result = C.compare(REFERENCE, variants['silent'])
    assert not result['ok']
    assert any('audio' in p or 'sound' in p for p in result['problems'])


def test_a_render_with_no_sound_never_crashes_the_gate(variants):
    """It must report, not raise: a crashed gate tells the editor nothing."""
    import compare_motion_reference as C
    result = C.compare(REFERENCE, variants['silent'])
    assert isinstance(result.get('problems'), list)


def test_the_category_resolves_to_its_own_video():
    import reference_lock
    assert reference_lock.reference_for_category('evidence_analysis') == \
        '05_evidence_analysis_demo.mp4'
    assert reference_lock.reference_for_category('message_thread') == \
        '03_message_thread_demo.mp4'
    # the style showcase covers six categories but must not stand in for a dedicated video
    assert reference_lock.reference_for_category('legal_proceedings') == \
        '04_legal_proceedings_demo.mp4'
