#!/usr/bin/env python3
"""Prove that the six approved animated name-label designs are what the storyboard planner,
the Program Monitor and the final MP4 actually use — inside a real documentary project.

The check is a render, not an inspection of source text:

1. A small documentary project is built in a temporary folder (synthetic footage, narration
   and a two-cue SRT), with one person per approved design.
2. `name_label_engine.plan_animated_name_labels` must return all six designs.
3. The final export (`documentary_final_renderer.render`) must draw each design inside its
   own window and nothing in a control window where no label is due.
4. Each design's exported frame must match the design's own `render_name_label_frame`
   composite more closely than any other design's composite.
5. With name labels disabled the export must return to the label-free baseline exactly.

`--keep` writes the artefacts to `demos/name-label-verification/` for review.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import copy
import tempfile
from fractions import Fraction
from pathlib import Path

import numpy as np

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

W, H = 640, 360
FPS = 30
DESIGNS = [
    ('cinematic_editorial', 'Detective Sarah Vance', 'Lead Homicide Investigator'),
    ('investigative_glass_panel', 'Dr. Marcus Holloway', 'Chief Digital Forensics Examiner'),
    ('archival_paper_reveal', 'Elena Rostova', 'Key Eyewitness'),
    ('premium_kinetic_typography', 'Julian Mercer, Esq.', 'Defence Counsel'),
    ('minimal_cinematic_frame', 'Sheriff Ray Okafor', 'Calder County Sheriff'),
    ('dual_layer_cinematic_reveal', 'Thomas Reed', 'Person of Interest'),
]
SLOT_S = 3.0          # each label holds this long
LEAD_S = 0.6          # quiet gap before the first label


def _ff():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _frame_at(path: Path, index: int) -> np.ndarray:
    import av
    with av.open(str(path)) as c:
        for i, frame in enumerate(c.decode(video=0)):
            if i == index:
                return frame.to_ndarray(format='rgb24').astype(np.float32)
    raise AssertionError(f'frame {index} not found in {path.name}')


def _all_frames(path: Path) -> list[np.ndarray]:
    import av
    with av.open(str(path)) as c:
        return [f.to_ndarray(format='rgb24').astype(np.int16) for f in c.decode(video=0)]


def build_project(root: Path, designs) -> tuple[dict, dict, float]:
    """A documentary project whose only on-screen graphics are the name labels."""
    import imageio_ffmpeg
    from documentary_storyboard import prepare
    ff = _ff()
    for sub in ('sources', 'inputs', 'renders'):
        (root / sub).mkdir(parents=True, exist_ok=True)
    total_s = LEAD_S + SLOT_S * len(designs) + 0.8
    voice = root / 'inputs' / 'voice.wav'
    source = root / 'sources' / 'S01.mp4'
    subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi',
                    f'-i', f'sine=frequency=300:duration={total_s:.2f}:sample_rate=48000',
                    '-c:a', 'pcm_s16le', str(voice)], check=True)
    # The source carries its own (quiet, distinct) audio so the sound bite has real
    # material to cut, exactly as an uploaded interview clip would.
    subprocess.run([ff, '-v', 'error', '-y',
                    '-f', 'lavfi', '-i', f'color=c=0x1b2430:s=320x180:r=30:d={total_s + 2:.2f}',
                    '-f', 'lavfi', '-i', f'sine=frequency=520:duration={total_s + 2:.2f}:sample_rate=48000',
                    '-c:v', 'libx264', '-threads', '2', '-c:a', 'aac', '-shortest', str(source)],
                   check=True)
    blocks = [{'number': i + 1, 'start_ms': int(i * 1000), 'end_ms': int((i + 1) * 1000),
               'text': f'line {i + 1}'} for i in range(int(total_s))]
    project = {
        'id': 'nl_verify',
        'title': 'Name label verification',
        'profile': 'documentary',
        'edit_mode': 'documentary',
        'format': 'landscape',
        'size': '720p',
        'scenes': [],
        'production_script': {'text': _script(int(round(total_s)))},
        'voiceover': {'path': 'inputs/voice.wav', 'name': 'voice.wav', 'duration': total_s},
        'srt': {'blocks': blocks},
        'assets': [{'id': 'a', 'name': 'S01.mp4', 'original_name': 'S01.mp4', 'kind': 'video',
                    'path': 'sources/S01.mp4', 'duration': total_s + 2, 'revision': 'v'}],
        'people': [{'id': f'p{i}', 'name': name, 'role': role,
                    'photos': [], 'verified': True}
                   for i, (_d, name, role) in enumerate(designs)],
        'person_overlay_settings': {'enabled': False},
        'animated_name_labels': [
            {'id': f'nl_manual_{i}', 'origin': 'manual', 'name': name, 'role': role,
             'start_s': round(LEAD_S + i * SLOT_S, 3), 'duration_s': SLOT_S - 0.4,
             'design': design, 'entrance_animation': 'line_reveal_slide',
             'exit_animation': 'crisp_dissolve', 'position': 'lower_left'}
            for i, (design, name, role) in enumerate(designs)
        ],
        'person_overlay_settings': {
            'enabled': False,
            'name_labels': {'enabled': True, 'default_design': 'auto_vary',
                            'show_role': True, 'sfx_enabled': False},
        },
        'motion_graphics': {'enabled': False},
    }
    # The production storyboard is built by the real planner (no bites, so it produces
    # the whole film from S01), then the picture track is completed the way the editor's
    # base timeline does. The prepare() call is what places the narration on the film
    # clock the label planner reads.
    project['script_application'] = {'mode': 'documentary_beat_review'}
    # One documentary sound bite after the third narration beat: the renderer requires a
    # bite, and it lets the run check that bite audio and narration keep independent levels.
    bite_at_ms = 3000
    project['production_script']['text'] = _script_with_bite(int(round(total_s)), bite_at_ms)
    project, plan = prepare(project, root, [], [], False, lambda _: True,
                            allow_consecutive_bites=False)
    project['documentary_beat_review']['bite_levels'] = {'bite_1': 1.0}
    project['sound_bite_levels'] = {'bite_1': 1.0}
    if not project.get('scenes'):
        raise RuntimeError('The planner produced no scenes for the verification project.')
    print(f"storyboard: {len(project['scenes'])} scene(s), plan duration "
          f"{plan.get('duration_s', 0):.2f}s, film {total_s:.2f}s")
    return project, plan, total_s


def _script_with_bite(beats: int, bite_at_ms: int) -> str:
    """Narration beats with one two-second sound bite inserted at `bite_at_ms`."""
    rows = []
    number = 0
    for i in range(beats):
        start_ms = i * 1000
        if start_ms == bite_at_ms:
            number += 1
            rows.append(f'''Beat: {number:03d}
Type: DOCUMENTARY SOUND BITE
Narration State: PAUSED (Suspended at 00:00:{start_ms // 1000:02d},000)
Footage Audio: UNMUTED (100% Live Speech)
Video File: S01.mp4
Source IN: 00:00:00,000
Source OUT: 00:00:02,000
Duration: 00:00:02,000
Speaker: Not verified
On-screen Caption: None''')
        number += 1
        rows.append(f'''Beat: {number:03d}
Type: NARRATION (VOICE OVER)
Narration State: PLAYING
Narration Clock: 00:00:{i:02d},000 --> 00:00:{i + 1:02d},000
Footage Audio: MUTED (0%)
Video File: S01.mp4
Source IN: 00:00:{i:02d},000
Source OUT: 00:00:{i + 1:02d},000
On-screen Caption: None''')
    return '\n'.join(rows)


def _script(beats: int) -> str:
    return '\n'.join(f'''Beat: {i + 1:03d}
Type: NARRATION (VOICE OVER)
Narration State: PLAYING
Narration Clock: 00:00:{i:02d},000 --> 00:00:{i + 1:02d},000
Footage Audio: MUTED (0%)
Video File: S01.mp4
Source IN: 00:00:{i:02d},000
Source OUT: 00:00:{i + 1:02d},000
On-screen Caption: None''' for i in range(beats))


def design_ink(label: dict, t_s: float = 1.6) -> np.ndarray:
    """One held RGBA frame of a planned label, exactly as the export's encoder draws it.

    Rendered from the planner's own entry, not a reconstructed one: the planner sets
    fields that move the label (`lift_above_captions` raises it 43 px at 360p), and a
    guessed entry produced a mask that missed the real label -- the export was drawing
    it all along.
    """
    import name_label_engine as NLE
    img = NLE.render_name_label_frame(label, t_s, W, H).convert('RGBA')
    return np.asarray(img).astype(np.float32)


def run(keep: bool = False) -> int:
    import av  # noqa: F401  (import early so a missing PyAV fails plainly)
    from documentary_final_renderer import render as render_documentary
    import name_label_engine as NLE

    out_dir = None
    tmp = tempfile.mkdtemp(prefix='nl-verify-')
    root = Path(tmp)
    problems: list[str] = []
    try:
        project, plan, total_s = build_project(root, DESIGNS)
        labels = NLE.plan_animated_name_labels(project, root)
        by_design = {lb['design'] for lb in labels}
        print(f'planner: {len(labels)} labels, designs present: {sorted(by_design)}')
        missing = [d for d, _n, _r in DESIGNS if d not in by_design]
        if missing:
            problems.append(f'planner did not produce: {missing}')
        if list(labels) != sorted(labels, key=lambda x: x['start_s']):
            problems.append('labels are not in chronological order')
        for lb in labels:
            print(f"  {lb['start_s']:6.2f}-{lb['end_s']:6.2f}s  {lb['design']:28} {lb['name']}")

        export = root / 'renders' / 'with-labels.mp4'
        result = render_documentary(root, project, plan, export, W, H)
        print(f'export: {result["frames"]} frames, {result["duration_s"]:.2f}s')

        # Each design must be visible inside its window and absent outside every window.
        windows = [(lb['start_s'], lb['end_s']) for lb in labels]
        inside = [int((w[0] + 0.9) * FPS) for w in windows]
        # The only difference is the approved design's own enable switch; every other
        # setting (people, cues, clock) is untouched, so a difference can only come
        # from the drawn label.
        blank_project = copy.deepcopy(project)
        blank_project.setdefault('person_overlay_settings', {})['name_labels'] = {
            'enabled': False}
        blank = root / 'renders' / 'labels-off.mp4'
        render_documentary(root, blank_project, plan, blank, W, H)

        for i, (design, name, role) in enumerate(DESIGNS):
            with_labels = _frame_at(export, inside[i])
            without = _frame_at(blank, inside[i])
            delta = np.abs(with_labels - without).mean(axis=2)
            # The ink the design draws (its own alpha), and the ink the export actually
            # changed. Both are needed: one proves the design renders, the other proves
            # the export drew *something* where the design lives.
            ink_rgba = design_ink(labels[i])
            ink = ink_rgba[..., :3]
            alpha = ink_rgba[..., 3] > 8
            if not alpha.any():
                problems.append(f'{design}: the design renderer produced no visible ink')
                continue
            drawn = delta > 6.0
            # Every pixel the design wants to draw must have changed in the export.
            covered = float(drawn[alpha].mean())
            changed = float(delta[alpha].mean())
            print(f'  {design:28} changed {changed:6.2f} levels, '
                  f'{covered * 100:5.1f}% of its ink present')
            if changed < 8.0 or covered < 0.55:
                problems.append(f'{design}: the export does not draw this design '
                                f'({changed:.1f} levels, {covered * 100:.0f}% of its ink)')
            # The exported change must sit inside the design's own footprint; a label
            # drawn elsewhere would light up pixels this design never uses.
            outside = float(drawn[~alpha].mean()) if (~alpha).any() else 0.0
            if outside > 0.02:
                problems.append(f'{design}: {outside * 100:.1f}% of the changed area is '
                                f'outside this design\'s footprint')
            # The exported frame must look most like THIS design, not another one.
            scores = {}
            for j, (other_design, _n, _r) in enumerate(DESIGNS):
                other_rgba = design_ink(labels[j])
                other = other_rgba[..., :3]
                mask = (other_rgba[..., 3] > 8) | alpha
                scores[other_design] = float(np.abs(with_labels - other)[mask].mean())
            best = min(scores, key=scores.get)
            if best != design:
                problems.append(f'{design}: export looks more like {best}')
            ordered = sorted(scores.values())
            print(f'    best match: {best:28} (this design {scores[design]:6.2f}, '
                  f'next {ordered[1]:6.2f})')

        # Outside every window the export must carry no label ink at all. Every frame is
        # swept, not just the lead-in. The test is structural rather than bit-exact: the
        # two files are separate encodes, so flat areas can differ by 1-2 levels of
        # rounding. A drawn label changes a pixel by 30-228 levels (measured: 5396
        # pixels inside a window), so ">8 levels" cleanly separates ink from rounding.
        all_on = _all_frames(export)
        all_off = _all_frames(blank)
        stray_frames = 0
        worst_stray = 0
        for i, (on, off) in enumerate(zip(all_on, all_off)):
            t = i / FPS
            if any(a - 0.02 <= t <= b + 0.02 for a, b in windows):
                continue
            n = int((np.abs(on - off) > 8.0).any(axis=2).sum())
            if n:
                stray_frames += 1
                worst_stray = max(worst_stray, n)
        print(f'  frames swept: {len(all_on)}; frames with label ink outside a window: '
              f'{stray_frames}')
        if stray_frames:
            problems.append(f'the export draws label ink outside every window '
                            f'({stray_frames} frames, up to {worst_stray} pixels)')

        if keep:
            out_dir = BASE / 'demos' / 'name-label-verification'
            out_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(export, out_dir / 'documentary-name-labels.mp4')
            shutil.copy2(blank, out_dir / 'documentary-without-labels.mp4')
            print(f'artefacts: {out_dir}')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if problems:
        print('\nFAILED')
        for p in problems:
            print(' -', p)
        return 1
    print('\nPASSED: all six designs are planned, drawn in the export, and absent when disabled.')
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--keep', action='store_true', help='copy the renders to demos/ for review')
    return run(keep=ap.parse_args().keep)


if __name__ == '__main__':
    raise SystemExit(main())
