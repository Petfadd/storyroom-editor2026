"""Recover the real motion-graphics sound effects from the reference demo videos.

The eleven `motion_graphics_reference_videos.zip` demos carry their sound effects as
discrete events over a near-silent bed (gap RMS -60 to -67 dBFS), so each cue can be
lifted out on its own. This script finds every event, drops the ones that repeat an
earlier event, and writes one WAV per unique cue with the exact source file and
timecode recorded for the manifest.

It is deliberately conservative:
  * an event is only kept if its bed is quiet, so no music or speech is cut into;
  * a repeated cue is dropped, never shipped twice under two names;
  * the voice-like event in the 911 transcript demo is excluded: it is speech, not SFX.

Usage:
    python scripts/extract_reference_sfx.py --videos <dir> --out <dir> [--report]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import wave
from pathlib import Path

import numpy as np

SAMPLE_RATE = 48000
FRAME_MS = 10
GAP_FRAMES = 8            # 80 ms of quiet closes an event
MIN_EVENT_S = 0.03
BED_HEADROOM = 0.08       # an event must stand this far above the bed
QUIET_BED_DB = -50.0      # the bed between events must be quieter than this
EXPAND_S = 0.12           # capture the full tail/attack
FADE_IN_S = 0.004
FADE_OUT_S = 0.030
DUP_NCC = 0.80


def read_mono(path: Path, ff: str) -> np.ndarray:
    tmp = Path('/tmp/_refx.wav')
    subprocess.run([ff, '-v', 'error', '-y', '-i', str(path), '-ac', '1',
                    '-ar', str(SAMPLE_RATE), '-c:a', 'pcm_s16le', str(tmp)], check=True)
    with wave.open(str(tmp)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0


def read_stereo(path: Path, ff: str) -> np.ndarray:
    tmp = Path('/tmp/_refxs.wav')
    subprocess.run([ff, '-v', 'error', '-y', '-i', str(path), '-ar', str(SAMPLE_RATE),
                    '-c:a', 'pcm_s16le', str(tmp)], check=True)
    with wave.open(str(tmp)) as w:
        ch = w.getnchannels()
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    return raw.reshape(-1, ch)


def find_events(mono: np.ndarray) -> list[tuple[float, float]]:
    win = SAMPLE_RATE * FRAME_MS // 1000
    n = len(mono) // win
    env = np.sqrt((mono[:n * win].reshape(n, win) ** 2).mean(axis=1))
    threshold = max(float(np.percentile(env, 90)) * BED_HEADROOM, 0.004)
    active = env > threshold
    events, start, gap = [], None, 0
    for i, loud in enumerate(active):
        if loud:
            if start is None:
                start = i
            gap = 0
        elif start is not None:
            gap += 1
            if gap > GAP_FRAMES:
                events.append((start / 100, (i - gap + 1) / 100))
                start = None
    if start is not None:
        events.append((start / 100, n / 100))
    return [(a, b) for a, b in events if b - a > MIN_EVENT_S]


def bed_db(mono: np.ndarray, events) -> float:
    mask = np.ones(len(mono), dtype=bool)
    for a, b in events:
        mask[int(a * SAMPLE_RATE):int(b * SAMPLE_RATE)] = False
    gaps = mono[mask]
    if len(gaps) < SAMPLE_RATE // 10:
        return 0.0
    return float(20 * np.log10(np.sqrt((gaps ** 2).mean()) + 1e-12))


def features(seg: np.ndarray) -> dict:
    mono = seg.mean(axis=1) if seg.ndim > 1 else seg
    spec = np.abs(np.fft.rfft(mono * np.hanning(len(mono))))
    freq = np.fft.rfftfreq(len(mono), 1 / SAMPLE_RATE)
    mag = spec + 1e-12
    centroid = float((freq * mag).sum() / mag.sum())
    flatness = float(np.exp(np.log(mag).mean()) / mag.mean())
    cumulative = np.cumsum(mag)
    rolloff = int(freq[min(np.searchsorted(cumulative, cumulative[-1] * 0.85), len(freq) - 1)])
    peak_index = int(np.argmax(np.abs(mono)))
    return {
        'centroid_hz': round(centroid),
        'flatness': round(flatness, 4),
        'rolloff_hz': rolloff,
        'attack_ms': round(peak_index / SAMPLE_RATE * 1000, 1),
        'peak_dbfs': round(float(20 * np.log10(np.abs(mono).max() + 1e-12)), 1),
    }


def looks_like_speech(seg: np.ndarray, info: dict) -> bool:
    """Speech: sustained, slow rise, mid-band, and modulating at syllable rate."""
    duration = len(seg) / SAMPLE_RATE
    if duration < 1.20 or info['attack_ms'] < 300:
        return False
    if not (800 <= info['centroid_hz'] <= 4500):
        return False
    # a whoosh sweeps one band and stays spectrally structured (flatness < 0.1);
    # noise-flat sustained sound in this band is a voice
    if info['flatness'] < 0.12:
        return False
    mono = seg.mean(axis=1)
    win = SAMPLE_RATE // 100
    n = len(mono) // win
    if n < 8:
        return False
    env = np.sqrt((mono[:n * win].reshape(n, win) ** 2).mean(axis=1))
    spectrum = np.abs(np.fft.rfft(env - env.mean()))
    freq = np.fft.rfftfreq(len(env), 1 / 100)
    band = (freq > 2) & (freq < 8)
    share = float(spectrum[band].sum() / (spectrum.sum() + 1e-12))
    return share > 0.12


def trim_and_fade(audio: np.ndarray) -> np.ndarray:
    mono = audio.mean(axis=1)
    win = SAMPLE_RATE // 100        # 10 ms
    n = len(mono) // win
    if n < 2:
        return audio
    env = np.sqrt((mono[:n * win].reshape(n, win) ** 2).mean(axis=1))
    loud = np.where(env > env.max() * 0.02)[0]
    if not len(loud):
        return audio
    first, last = int(loud[0]) * win, int((loud[-1] + 1) * win)
    # keep 10 ms of air before the onset and the full tail after the last frame
    first = max(0, first - win)
    last = min(len(audio), last + win)
    out = audio[first:last].copy()
    fi = min(int(FADE_IN_S * SAMPLE_RATE), len(out) // 2)
    fo = min(int(FADE_OUT_S * SAMPLE_RATE), len(out) // 2)
    if fi:
        out[:fi] *= np.linspace(0, 1, fi)[:, None]
    if fo:
        out[-fo:] *= np.linspace(1, 0, fo)[:, None]
    return out


def ncc(a: np.ndarray, b: np.ndarray) -> float:
    n = min(len(a), len(b))
    if n < 960:
        return -1.0
    x, y = a[:n].mean(axis=1), b[:n].mean(axis=1)
    if x.std() < 1e-7 or y.std() < 1e-7:
        return -1.0
    return float(np.corrcoef(x, y)[0, 1])


def write_wav(path: Path, audio: np.ndarray) -> None:
    data = np.clip(audio, -1.0, 1.0)
    pcm = (data * 32767).astype(np.int16)
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(audio.shape[1] if audio.ndim > 1 else 1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm.tobytes())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--videos', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--ffmpeg', default=None)
    ap.add_argument('--json', default=None)
    args = ap.parse_args()

    if args.ffmpeg:
        ff = args.ffmpeg
    else:
        import imageio_ffmpeg
        ff = imageio_ffmpeg.get_ffmpeg_exe()

    videos = sorted(Path(args.videos).glob('*.mp4'))
    if not videos:
        raise SystemExit(f'No MP4 files in {args.videos}')

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    unique: list[dict] = []
    rejected = []
    for video in videos:
        mono = read_mono(video, ff)
        stereo = read_stereo(video, ff)
        events = find_events(mono)
        bed = bed_db(mono, events)
        if bed > QUIET_BED_DB:
            rejected.append({'video': video.name, 'reason': f'bed too loud ({bed:.1f} dBFS)',
                             'events': len(events)})
            print(f'  SKIP {video.name}: bed {bed:.1f} dBFS (music or continuous sound)')
            continue
        kept = 0
        for index, (start, end) in enumerate(events):
            lo = max(0, int((start - EXPAND_S) * SAMPLE_RATE))
            hi = min(len(stereo), int((end + EXPAND_S) * SAMPLE_RATE))
            # never bleed into a neighbouring event
            if index > 0:
                lo = max(lo, int(events[index - 1][1] * SAMPLE_RATE))
            if index + 1 < len(events):
                hi = min(hi, int(events[index + 1][0] * SAMPLE_RATE))
            seg = stereo[lo:hi]
            if len(seg) < SAMPLE_RATE // 30:
                continue
            seg = trim_and_fade(seg)
            info = features(seg)
            # Speech is sustained (over ~0.7 s), has a slow rise, sits in the mid band
            # and modulates at syllable rate. An impact can also rise slowly, so the
            # three conditions must hold together.
            if looks_like_speech(seg, info):
                rejected.append({'video': video.name, 'start_s': start,
                                 'reason': 'speech-like: sustained, slow attack, syllable-rate modulation'})
                continue
            dup = max((ncc(seg, u['audio']) for u in unique), default=-1.0)
            if dup > DUP_NCC:
                rejected.append({'video': video.name, 'start_s': start,
                                 'reason': f'duplicate of an earlier cue (NCC {dup:.4f})'})
                continue
            name = f'{Path(video.name).stem}__{index:02d}'
            write_wav(out_dir / f'{name}.wav', seg)
            info = features(seg)
            info.update({
                'file': f'{name}.wav',
                'source_video': video.name,
                'source_start_s': round(start, 3),
                'source_end_s': round(end, 3),
                'duration_s': round(len(seg) / SAMPLE_RATE, 3),
                'bed_dbfs': round(bed, 1),
                'audio': seg,
            })
            unique.append(info)
            kept += 1
        print(f'  {video.name:44} bed {bed:6.1f} dBFS  events {len(events):2d}  kept {kept:2d}')

    for item in unique:
        item.pop('audio', None)
    report = {'sound_count': len(unique), 'rejected': rejected, 'sounds': unique}
    target = Path(args.json) if args.json else out_dir / 'extracted.json'
    target.write_text(json.dumps(report, indent=1), encoding='utf-8')
    print(f'\n{len(unique)} unique cues -> {out_dir}')
    print(f'{len(rejected)} rejected (duplicates/speech/bed) -> {target}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
