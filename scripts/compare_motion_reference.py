"""Compare a rendered motion graphic against its locked reference design.

The eleven reference videos are the approved design standard. A change is only
acceptable if the rendered result still matches the reference on the things the lock
promises to preserve: composition and layout, element placement, the text hierarchy,
the entrance/exit timing, the pacing, and the sound synchronisation.

This cannot be a pixel diff: the reference shows one documentary's names, dates and
photographs, and a new film legitimately shows different ones. So the comparison is
structural --

  * **layout**: is there ink where the reference has ink? (element blocks, not content)
  * **pacing**: do elements appear, hold and leave on the same schedule?
  * **sound sync**: do the cues land at the same instants relative to the animation?

-- and it reports each separately, so "the words changed" is never confused with
"the design moved".

    python scripts/compare_motion_reference.py --category evidence_analysis \
        --render my_render.mp4
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import wave
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import numpy as np

SAMPLE_RATE = 48000
INK_THRESHOLD = 0.06          # a block is "inked" above this mean luminance rise
GRID = (12, 6)                # layout cells: 12 across, 6 down
LAYOUT_MIN_IOU = 0.75         # overlap of inked cells required to call the layout the same
PACING_MAX_SHIFT = 0.06       # fraction of the design's own length an element may move
SYNC_MAX_SHIFT = 0.04         # fraction of the design's own length a cue may drift
DURATION_TOLERANCE = 0.18     # how far the running time may differ before it is reported


def _decode_frames(path: Path, ff: str, size: int = 96) -> np.ndarray:
    """Grey frames, normalised, sampled at 10 fps."""
    out = Path('/tmp/_cmp_frames')
    if out.exists():
        import shutil
        shutil.rmtree(out)
    out.mkdir(parents=True)
    subprocess.run([ff, '-v', 'error', '-y', '-i', str(path), '-vf',
                    f'fps=10,scale={size}:-1,format=gray', str(out / '%05d.png')], check=True)
    from PIL import Image
    frames = []
    for p in sorted(out.glob('*.png')):
        frames.append(np.asarray(Image.open(p), dtype=np.float32) / 255.0)
    return np.stack(frames) if frames else np.zeros((0, size, size), np.float32)


def _layout_signature(frame: np.ndarray) -> np.ndarray:
    """Which grid cells carry content, independent of what the content says."""
    h, w = frame.shape
    rows, cols = GRID[1], GRID[0]
    cells = np.zeros((rows, cols), np.float32)
    for r in range(rows):
        for c in range(cols):
            block = frame[r * h // rows:(r + 1) * h // rows, c * w // cols:(c + 1) * w // cols]
            # local contrast: an empty area of a flat background scores ~0 even if bright
            cells[r, c] = float(block.std())
    return cells


def _activity_curve(frames: np.ndarray) -> np.ndarray:
    """Per-frame amount of change: when the design animates."""
    if len(frames) < 2:
        return np.zeros(len(frames), np.float32)
    diff = np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2))
    return np.concatenate([[0.0], diff])


def _decode_audio(path: Path, ff: str) -> np.ndarray:
    """Mono audio, or an empty array when the file has no audio track at all."""
    tmp = Path('/tmp/_cmp_audio.wav')
    if tmp.exists():
        tmp.unlink()
    run = subprocess.run([ff, '-v', 'error', '-y', '-i', str(path), '-ac', '1',
                          '-ar', str(SAMPLE_RATE), '-c:a', 'pcm_s16le', str(tmp)],
                         capture_output=True, text=True)
    if run.returncode or not tmp.is_file():
        return np.zeros(0, np.float32)
    with wave.open(str(tmp)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0


def _onsets(audio: np.ndarray, hop: int = 480) -> list[float]:
    n = len(audio) // hop
    if n < 3:
        return []
    env = np.sqrt((audio[:n * hop].reshape(n, hop) ** 2).mean(axis=1))
    rise = np.diff(env)
    threshold = max(float(np.percentile(rise, 92)), 0.004)
    times, last = [], -1.0
    for i, value in enumerate(rise):
        if value > threshold and (i * hop / SAMPLE_RATE) - last > 0.08:
            times.append(round(i * hop / SAMPLE_RATE, 3))
            last = i * hop / SAMPLE_RATE
    return times


def _best_shift(a: list[float], b: list[float]) -> float:
    """Median offset that best aligns two onset lists."""
    if not a or not b:
        return 0.0
    offsets = []
    for t in a:
        offsets.append(min(b, key=lambda u: abs(u - t)) - t)
    return float(np.median(offsets))


def compare(reference: Path, render: Path, verbose: bool = False) -> dict:
    import imageio_ffmpeg
    ff = imageio_ffmpeg.get_ffmpeg_exe()

    ref_frames = _decode_frames(reference, ff)
    out_frames = _decode_frames(render, ff)
    if len(ref_frames) < 4 or len(out_frames) < 4:
        return {'ok': False, 'detail': 'not enough frames to compare', 'problems': ['decode']}

    # --- layout: the inked cells of a representative frame ---
    ref_sig = np.mean([_layout_signature(f) for f in ref_frames[len(ref_frames) // 3:]], axis=0)
    out_sig = np.mean([_layout_signature(f) for f in out_frames[len(out_frames) // 3:]], axis=0)
    ref_ink = ref_sig > max(INK_THRESHOLD, float(ref_sig.max()) * 0.25)
    out_ink = out_sig > max(INK_THRESHOLD, float(out_sig.max()) * 0.25)
    union = float((ref_ink | out_ink).sum())
    iou = float((ref_ink & out_ink).sum()) / union if union else 1.0

    # --- pacing: when the design animates ---
    ref_act = _activity_curve(ref_frames)
    out_act = _activity_curve(out_frames)
    ref_peaks = np.where(ref_act > ref_act.mean() + ref_act.std())[0] / 10.0
    out_peaks = np.where(out_act > out_act.mean() + out_act.std())[0] / 10.0

    # --- sound: cue timing relative to the animation ---
    ref_audio = _decode_audio(reference, ff)
    out_audio = _decode_audio(render, ff)
    ref_onsets, out_onsets = _onsets(ref_audio), _onsets(out_audio)

    ref_dur = len(ref_frames) / 10.0
    out_dur = len(out_frames) / 10.0
    duration_ratio = out_dur / ref_dur if ref_dur else 0.0

    # A film may legitimately run longer or shorter than the design it uses, so both
    # timelines are compared as fractions of their own length. Otherwise "this film is
    # 8 seconds instead of 18" would be misreported as "the animation was re-timed",
    # and a content decision would look like a design change.
    ref_span = max(ref_dur, 1e-6)
    out_span = max(out_dur, 1e-6)
    pacing_ref = [t / ref_span for t in ref_peaks]
    pacing_out = [t / out_span for t in out_peaks]
    pacing_shift = _best_shift(pacing_ref, pacing_out)

    sync_ref = [t / ref_span for t in ref_onsets]
    sync_out = [t / out_span for t in out_onsets]
    sync_shift = _best_shift(sync_ref, sync_out)

    # A uniform speed change scales both timelines equally, so normalising hides it.
    # When the layout still matches and the cue count is close, compare the *spacing*
    # between cues: that ratio is the playback rate, and it must be ~1.
    # Measured on the animation, not the audio: transient detection shifts with a
    # tempo filter, but the pictures animate on an unchanged schedule.
    tempo_ratio = None
    if len(ref_peaks) >= 4 and len(out_peaks) >= 4:
        import statistics
        ref_gaps = statistics.median([b - a for a, b in zip(ref_peaks, ref_peaks[1:])])
        out_gaps = statistics.median([b - a for a, b in zip(out_peaks, out_peaks[1:])])
        if ref_gaps > 0:
            tempo_ratio = out_gaps / ref_gaps

    problems = []
    notes = []
    # When the running time differs but the layout still matches, this check cannot
    # tell "a shorter edit of the same design" from "the whole design sped up", because
    # normalising the timeline hides a uniform speed change. Say so instead of passing
    # silently; a speed change that also moves anything is caught above.
    if iou >= LAYOUT_MIN_IOU and not (1 - DURATION_TOLERANCE <= duration_ratio <= 1 + DURATION_TOLERANCE):
        notes.append('running time differs and the layout matches: verify by eye that the '
                     'design was not sped up or slowed down as a whole')
    if tempo_ratio is not None and iou >= LAYOUT_MIN_IOU and not (0.90 <= tempo_ratio <= 1.10):
        problems.append(f'pacing ran at {tempo_ratio:.2f}x the reference speed '
                        f'(a uniform speed change is invisible in normalised timing)')
    if iou < LAYOUT_MIN_IOU:
        problems.append(f'layout changed: only {iou:.0%} of the inked cells still match')
    if abs(pacing_shift) > PACING_MAX_SHIFT:
        problems.append(f'animation timing moved by {pacing_shift:+.0%} of the design length')
    if ref_onsets and out_onsets and abs(sync_shift) > SYNC_MAX_SHIFT:
        problems.append(f'sound cues drifted by {sync_shift:+.0%} of the design length')
    if ref_onsets and not out_onsets:
        problems.append('the reference has sound cues and the render has none'
                        if len(out_audio) else 'the render has no audio track at all')
    if not (1 - DURATION_TOLERANCE <= duration_ratio <= 1 + DURATION_TOLERANCE):
        notes.append(f'running time is {duration_ratio:.0%} of the reference '
                     f'(reported, not a failure: a different edit is legitimately shorter or longer)')
    if ref_onsets and out_onsets and abs(len(out_onsets) - len(ref_onsets)) > max(2, len(ref_onsets) // 3):
        notes.append(f'cue count differs ({len(ref_onsets)} in the reference, '
                     f'{len(out_onsets)} here): the render used different content or settings')

    result = {
        'ok': not problems,
        'reference': str(reference),
        'render': str(render),
        'layout_match': round(iou, 4),
        'pacing_shift_s': round(pacing_shift, 3),
        'sound_sync_shift_s': round(sync_shift, 3),
        'reference_duration_s': round(ref_dur, 2),
        'render_duration_s': round(out_dur, 2),
        'duration_ratio': round(duration_ratio, 3),
        'reference_cues': len(ref_onsets),
        'render_cues': len(out_onsets),
        'problems': problems,
        'notes': notes,
        'tempo_ratio': None if tempo_ratio is None else round(tempo_ratio, 3),
    }
    if verbose:
        result['reference_cue_times'] = ref_onsets[:24]
        result['render_cue_times'] = out_onsets[:24]
        result['reference_ink_cells'] = int(ref_ink.sum())
        result['render_ink_cells'] = int(out_ink.sum())
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument('--reference', help='a reference MP4')
    group.add_argument('--category', help='resolve the reference from the locked collection')
    ap.add_argument('--render', required=True)
    ap.add_argument('--verbose', action='store_true')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args()

    if args.category:
        import reference_lock
        name = reference_lock.reference_for_category(args.category)
        if not name:
            print(f'No locked reference video defines {args.category!r}.', file=sys.stderr)
            return 2
        reference = reference_lock.REFERENCE_DIR / name
    else:
        reference = Path(args.reference)

    if not reference.is_file():
        print(f'Reference not found: {reference}', file=sys.stderr)
        return 2
    result = compare(reference, Path(args.render), verbose=args.verbose)
    if args.json:
        print(json.dumps(result, indent=1))
    else:
        print(f"reference : {Path(result['reference']).name}")
        print(f"render    : {Path(result['render']).name}")
        print(f"layout    : {result['layout_match']:.1%} of inked cells match")
        print(f"pacing    : {result['pacing_shift_s']:+.1%} of the design length")
        print(f"sound sync: {result['sound_sync_shift_s']:+.1%} of the design length "
              f"({result['reference_cues']} vs {result['render_cues']} cues)")
        print(f"duration  : {result['render_duration_s']:.2f}s vs {result['reference_duration_s']:.2f}s")
        print('PASS' if result['ok'] else 'FAIL')
        for problem in result['problems']:
            print('  - ' + problem)
        for note in result.get('notes') or []:
            print('  note: ' + note)
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
