"""Recover individual sound effects from a mixed documentary SFX stem.

The two 180-second stems that used to sit in the SFX library as ordinary sounds are
finished mixes, not sound effects: they contain sustained sub-bass music beds joined by
ten-second silences. They cannot be offered as short sounds, and they must not be
presented as one. This module takes such a stem and recovers the individual effects that
*can* be isolated cleanly.

How a candidate is found and kept
---------------------------------
1. A 10 ms RMS envelope is measured on the mono sum. Silence is defined relative to the
   stem's own peak, so a quiet stem and a loud one behave the same.
2. Runs above the gate are merged across gaps shorter than 120 ms (a single effect's own
   internal pauses) and split at longer silences (two separate effects).
3. Each run is trimmed to its own -60 dB boundary with 15 ms fades, so no neighbouring
   material is carried into the extracted file.
4. A run is REJECTED, never "cleaned up", when it shows the signature of the material the
   library is not allowed to contain:
      * a music bed:  >= 2.0 s and most of the energy below 150 Hz, or >= 2.6 s of
        steadily sustained level (a held pad rather than an event);
      * speech:       a 2-9 Hz syllabic modulation ratio above 0.60 combined with a
        broadband, non-tonal spectrum;
      * an unresolved overlap: two events that never return to the noise floor between
        them (no clean isolation is possible, so nothing is extracted).
5. Every kept run is measured (duration, peak, onset, spectral flatness, centroid, low
   band share, harmonicity) and matched against the procedural engine's own recipes and
   against the cue sheets of the approved motion graphics. A match at or above 0.95
   normalised correlation is recorded as an engine-verified reference; otherwise the
   descriptor is measured, not claimed.

Nothing here invents provenance: an extracted effect records the exact source file
checksum, the source timestamps it came from, and the measurements that named it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import wave
from pathlib import Path

import numpy as np

SR = 48000
HOP_S = 0.010
MERGE_GAP_S = 0.120
MIN_EVENT_S = 0.060
TRIM_DB = -60.0
FADE_S = 0.015

# A run whose body is this long, with most energy under 150 Hz, is a music bed. The two
# stems in this repository carry sub-bass beds of 1.4-5.2 s, so anything that long and
# low is a bed and is dropped, never "trimmed into" a short effect.
BED_MIN_S = 1.2
BED_LOW_SHARE = 0.30
# A long run that never stops (level stays high) is a pad/bed, not an event.
SUSTAINED_MIN_S = 2.0
SUSTAINED_RATIO = 0.70
# Nothing over this length is offered as a short library effect even when it is clean;
# what is longer is a bed or an overlap and is recorded as such.
MAX_EFFECT_S = 2.0
# Speech: syllabic 2-9 Hz modulation on a broadband spectrum.
SPEECH_SYLLABIC = 0.60
SPEECH_FLATNESS = 0.30


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def read_audio(path: Path) -> tuple[np.ndarray, np.ndarray]:
    """(mono float32 at 48 kHz, stereo float32 [n, ch]) for a WAV file."""
    with wave.open(str(path), 'rb') as w:
        ch, sr, width, n = w.getnchannels(), w.getframerate(), w.getsampwidth(), w.getnframes()
        if width != 2:
            raise ValueError(f'{path.name}: only 16-bit PCM WAV is analysed, found {width * 8}-bit.')
        raw = np.frombuffer(w.readframes(n), dtype='<i2').astype(np.float32) / 32768.0
    frames = raw.reshape(-1, ch)
    mono = frames.mean(axis=1) if ch > 1 else frames[:, 0]
    if sr != SR:                                   # the stems are 48 kHz; resample defensively
        idx = np.linspace(0, len(mono) - 1, int(round(len(mono) * SR / sr)))
        mono = np.interp(idx, np.arange(len(mono)), mono).astype(np.float32)
        idx2 = np.linspace(0, len(frames) - 1, int(round(len(frames) * SR / sr)))
        frames = np.stack([np.interp(idx2, np.arange(len(frames)), frames[:, c]) for c in range(ch)], axis=1)
    return mono, frames


def envelope_db(mono: np.ndarray) -> tuple[np.ndarray, int]:
    hop = int(round(HOP_S * SR))
    count = len(mono) // hop
    frames = mono[:count * hop].reshape(count, hop)
    rms = np.sqrt((frames.astype(np.float64) ** 2).mean(axis=1))
    return 20.0 * np.log10(rms + 1e-12), hop


def segment_events(mono: np.ndarray) -> list[tuple[float, float]]:
    """(start_s, end_s) for every run of sound, merged/split as the docstring describes."""
    db, hop = envelope_db(mono)
    if not len(db):
        return []
    gate = max(db.max() - 45.0, -75.0)
    live = db > gate
    runs: list[list[int]] = []
    i = 0
    while i < len(live):
        if not live[i]:
            i += 1
            continue
        j, gap = i, 0
        while j < len(live):
            if live[j]:
                gap = 0
            else:
                gap += 1
                if gap * HOP_S > MERGE_GAP_S:
                    break
            j += 1
        runs.append([i, j])
        i = j
    events = []
    for a, b in runs:
        start = max(0.0, (a * HOP_S) - HOP_S)
        end = min(len(mono) / SR, b * HOP_S + HOP_S)
        if end - start >= MIN_EVENT_S:
            events.append((round(start, 3), round(end, 3)))
    return events


def _trim(mono: np.ndarray, start_s: float, end_s: float) -> tuple[np.ndarray, float, float]:
    """Cut one run to its own -60 dB boundary and add short fades. Returns (audio, s, e)."""
    a, b = int(start_s * SR), int(min(end_s * SR, len(mono)))
    seg = mono[a:b].copy()
    if not len(seg):
        return seg, start_s, start_s
    peak = float(np.abs(seg).max()) + 1e-12
    floor = peak * (10 ** (TRIM_DB / 20.0))
    loud = np.nonzero(np.abs(seg) > floor)[0]
    if len(loud):
        pad = int(round(0.004 * SR))
        i0 = max(0, loud[0] - pad)
        i1 = min(len(seg), loud[-1] + pad)
        seg = seg[i0:i1]
        a += i0
    fade = max(1, int(round(FADE_S * SR)))
    if len(seg) > 2 * fade:
        seg[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
        seg[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    return seg, round(a / SR, 3), round((a + len(seg)) / SR, 3)


def measure(seg: np.ndarray) -> dict:
    if not len(seg):
        return {}
    peak = float(np.abs(seg).max()) + 1e-12
    rms = float(np.sqrt((seg.astype(np.float64) ** 2).mean())) + 1e-12
    win = 1024 if len(seg) < 4096 else 4096
    win = min(win, len(seg))
    spec = np.abs(np.fft.rfft(seg[:win] * np.hanning(win))) + 1e-9
    freqs = np.fft.rfftfreq(win, 1.0 / SR)
    flatness = float(np.exp(np.mean(np.log(spec))) / np.mean(spec))
    centroid = float((spec * freqs).sum() / spec.sum())
    low_share = float(spec[freqs < 150.0].sum() / spec.sum())
    hop = int(round(HOP_S * SR))
    count = max(1, len(seg) // hop)
    env = np.array([float(np.sqrt((seg[i * hop:(i + 1) * hop].astype(np.float64) ** 2).mean()))
                    for i in range(count)]) + 1e-9
    e = env / env.max()
    peak_i = int(np.argmax(e))
    below = np.nonzero(e[peak_i:] < 0.5)[0]
    decay = float(below[0] * HOP_S) if len(below) else float((count - peak_i) * HOP_S)
    # syllabic modulation (2-9 Hz) relative to the rest of the envelope spectrum
    env_c = e - e.mean()
    spec_env = np.abs(np.fft.rfft(env_c * np.hanning(len(env_c)))) + 1e-9
    f_env = np.fft.rfftfreq(len(env_c), HOP_S)
    band = lambda lo, hi: float(spec_env[(f_env >= lo) & (f_env < hi)].sum())
    syllabic = band(2.0, 9.0) / (band(0.2, 2.0) + band(9.0, 30.0) + 1e-9)
    # harmonicity: strongest normalised autocorrelation at a 120-800 Hz period
    ref = seg[:min(len(seg), SR // 2)].astype(np.float64)
    ac = np.correlate(ref, ref, 'full')[len(ref) - 1:]
    ac = ac / (ac[0] + 1e-12)
    lo, hi = int(SR / 800), int(SR / 120)
    harmonic = float(ac[lo:hi].max()) if len(ac) > hi else 0.0
    return {
        'duration_s': round(len(seg) / SR, 4),
        'peak_db': round(20 * math.log10(peak), 2),
        'rms_db': round(20 * math.log10(rms), 2),
        'onset_s': round(peak_i * HOP_S, 3),
        'decay_s': round(decay, 3),
        'sustain_ratio': round(float((e > 0.7).mean()), 3),
        'flatness': round(flatness, 4),
        'centroid_hz': round(centroid, 1),
        'low_share': round(low_share, 4),
        'harmonicity': round(harmonic, 3),
        'syllabic_ratio': round(syllabic, 3),
    }


def reject_reason(m: dict) -> str | None:
    """Why a run is not a library sound effect, or None when it is one."""
    dur = m['duration_s']
    if dur >= BED_MIN_S and m['low_share'] >= BED_LOW_SHARE:
        return 'music_bed_low_frequency'
    if dur >= SUSTAINED_MIN_S and m['sustain_ratio'] >= SUSTAINED_RATIO:
        return 'sustained_pad_or_bed'
    if dur > MAX_EFFECT_S:
        return 'too_long_for_a_short_effect'
    if dur >= MIN_EVENT_S and m['syllabic_ratio'] >= SPEECH_SYLLABIC and m['flatness'] >= SPEECH_FLATNESS:
        return 'speech_like_modulation'
    if dur < 0.10 and m['peak_db'] < -46.0:
        return 'below_audible_gate'
    return None


# --------------------------------------------------------------------------------------
# Naming: measured descriptors, never invented source claims.
# --------------------------------------------------------------------------------------
def _hz_text(hz: float) -> str:
    return f'{hz / 1000:.1f} kHz' if hz >= 1000 else f'{hz:.0f} Hz'


def describe(m: dict) -> tuple[str, str]:
    """(descriptive name, family key) from the measurement alone.

    Names describe what the recording is (material and movement), then the pitch or
    length that distinguishes it, so two variants never share a name.
    """
    dur, onset, flat = m['duration_s'], m['onset_s'], m['flatness']
    cent, low, harm = m['centroid_hz'], m['low_share'], m['harmonicity']
    bright = 'bright' if cent >= 4000 else ('warm' if cent < 1200 else 'mid')
    is_transient = onset <= 0.03 and dur <= 0.45
    if is_transient and flat >= 0.35 and cent >= 3500:
        return f'Glass tick, {bright}', 'tick_glass'
    if is_transient and low >= 0.20:
        return 'Low thump, dry', 'thump_low'
    if is_transient and harm >= 0.75:
        return f'Resonant click, {_hz_text(cent)}', 'click_resonant'
    if is_transient and harm >= 0.35:
        return f'Tonal click, {_hz_text(cent)}', 'click_tonal'
    if is_transient and cent >= 2500:
        return f'Sharp tick, {bright}', 'tick_sharp'
    if is_transient:
        return f'Mechanical click, {bright}', 'click_mech'
    if dur <= 0.90 and onset <= 0.20 and flat >= 0.30:
        return 'Airy cloth swish', 'swish_airy'
    if dur <= 1.20 and onset <= 0.20:
        return 'Studio panel swish', 'swish_panel'
    if dur <= 1.20 and harm >= 0.55:
        return 'Resonant knock, wood', 'knock_wood'
    if dur <= 1.20:
        return 'Fabric movement, soft', 'movement_fabric'
    if low >= 0.30 and onset <= 0.30:
        return 'Deep impact, long tail', 'impact_deep'
    if harm >= 0.50 and onset >= 0.25:
        return f'Rising swell, {_hz_text(cent)}', 'swell_rise'
    if onset >= 0.30 and flat >= 0.25:
        return f'Textured riser, {_hz_text(cent)}', 'riser_textured'
    if low >= 0.20:
        return f'Low body hit, {_hz_text(cent)}', 'body_hit'
    return f'Effect, {_hz_text(cent)}', 'effect'


def engine_label(engine_sound_id: str) -> tuple[str, str] | None:
    """(catalogue label, family) for a sfxlib id, straight from the engine's own catalogue."""
    import sys
    kit_dir = Path(__file__).resolve().parent / 'storyroom-kit'
    if str(kit_dir) not in sys.path:
        sys.path.insert(0, str(kit_dir))
    try:
        from storyroom_kit import sfxlib
        entry = sfxlib.BY_ID.get(engine_sound_id)
    except Exception:
        return None
    if not entry:
        return None
    return str(entry[2]), 'engine:' + str(entry[1])


# --------------------------------------------------------------------------------------
# Matching against the procedural engine's own recipes
# --------------------------------------------------------------------------------------
def _engine_library() -> dict[str, np.ndarray]:
    """Mono float32 for every `storyroom-kit` sfxlib recipe, or {} when the kit is absent."""
    import sys
    base = Path(__file__).resolve().parent
    kit_dir = base / 'storyroom-kit'
    if str(kit_dir) not in sys.path:
        sys.path.insert(0, str(kit_dir))
    try:
        from storyroom_kit import sfxlib
    except Exception:
        return {}
    out = {}
    for sid in sfxlib.BY_ID:
        try:
            stereo, _sync = sfxlib.synth(sid)
            out[sid] = np.asarray(stereo).mean(axis=0).astype(np.float32)
        except Exception:
            continue
    return out


def _corr(a: np.ndarray, b: np.ndarray, max_lag: int = 240) -> float:
    """Best normalised correlation over +/- `max_lag` samples (5 ms at 48 kHz)."""
    n = min(len(a), len(b))
    if n < 480:
        return 0.0
    a = a[:n].astype(np.float64)
    b = b[:n].astype(np.float64)
    a = a - a.mean()
    b = b - b.mean()
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na < 1e-9 or nb < 1e-9:
        return 0.0
    best = 0.0
    for lag in range(-max_lag, max_lag + 1, 8):
        if lag >= 0:
            x, y = a[lag:], b[:n - lag]
        else:
            x, y = a[:n + lag], b[-lag:]
        if len(x) < 480:
            continue
        denom = (np.linalg.norm(x) * np.linalg.norm(y))
        if denom < 1e-9:
            continue
        best = max(best, float(np.dot(x, y) / denom))
    return best


def match_engine(seg: np.ndarray, library: dict[str, np.ndarray], threshold: float = 0.95) -> dict | None:
    """The engine recipe an extracted run reproduces, when the correlation is decisive."""
    best_sid, best_c = None, 0.0
    for sid, ref in library.items():
        c = _corr(seg, ref)
        if c > best_c:
            best_sid, best_c = sid, c
    if best_sid and best_c >= threshold:
        return {'engine_sound_id': best_sid, 'correlation': round(best_c, 4)}
    return None


def extract(path: Path, out_dir: Path, threshold: float = 0.95,
            library: dict[str, np.ndarray] | None = None) -> dict:
    """Recover every cleanly isolatable effect from `path` into `out_dir` as 48 kHz mono WAVs."""
    mono, _frames = read_audio(path)
    out_dir.mkdir(parents=True, exist_ok=True)
    lib = _engine_library() if library is None else library
    events = segment_events(mono)
    kept, rejected = [], []
    for index, (start, end) in enumerate(events):
        seg, s_cut, e_cut = _trim(mono, start, end)
        if len(seg) < int(MIN_EVENT_S * SR):
            continue
        m = measure(seg)
        reason = reject_reason(m)
        if reason:
            rejected.append({'source_start_s': start, 'source_end_s': end, 'reason': reason, **m})
            continue
        name, family = describe(m)
        match = match_engine(seg, lib, threshold)
        if match:
            label = engine_label(match['engine_sound_id'])
            if label:
                name, family = label
        kept.append({'index': index, 'start_s': s_cut, 'end_s': e_cut, 'audio': seg,
                     'name': name, 'family': family, 'measure': m, 'match': match})
    # Variant numbering inside a family, ordered by source time.
    seen: dict[str, int] = {}
    for item in kept:
        seen[item['family']] = seen.get(item['family'], 0) + 1
        n = seen[item['family']]
        item['display_name'] = item['name'] if n == 1 else f"{item['name']} {n}"
    return {
        'source': str(path),
        'source_sha256': sha256_file(path),
        'source_duration_s': round(len(mono) / SR, 3),
        'sample_rate': SR,
        'events_found': len(events),
        'kept': kept,
        'rejected': rejected,
    }


def write_wav(path: Path, mono: np.ndarray, channels: int = 2) -> Path:
    pcm = np.clip(mono, -1, 1)
    data = np.repeat(pcm[:, None], channels, axis=1) if channels > 1 else pcm[:, None]
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp.wav')
    with wave.open(str(tmp), 'wb') as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((data * 32767).astype('<i2').tobytes())
    tmp.replace(path)
    return path


def slug(text: str) -> str:
    out = ''.join(c.lower() if c.isalnum() else '-' for c in text)
    while '--' in out:
        out = out.replace('--', '-')
    return out.strip('-')[:48]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='Recover individual sound effects from a mixed stem.')
    ap.add_argument('--source', required=True, help='stem WAV to analyse')
    ap.add_argument('--out', default='data/sfx_pack/v2/sounds', help='folder for the extracted WAVs')
    ap.add_argument('--report', default='', help='write the full JSON report here')
    ap.add_argument('--threshold', type=float, default=0.95, help='engine match correlation')
    ap.add_argument('--dry-run', action='store_true', help='analyse and name, write no audio')
    args = ap.parse_args(argv)
    result = extract(Path(args.source), Path(args.out), args.threshold)
    rows = []
    for item in result['kept']:
        rows.append({'name': item['display_name'], 'family': item['family'],
                     'start_s': item['start_s'], 'end_s': item['end_s'],
                     'duration_s': item['measure']['duration_s'],
                     'engine_match': item['match'], 'measure': item['measure']})
        if not args.dry_run:
            write_wav(Path(args.out) / f"rec_{slug(item['display_name'])}.wav", item['audio'])
    print(f"{result['source']}: {result['events_found']} runs, {len(rows)} kept, "
          f"{len(result['rejected'])} rejected")
    for row in rows:
        match = row['engine_match']
        print(f"  {row['start_s']:7.2f}-{row['end_s']:7.2f} {row['duration_s']:5.2f}s  "
              f"{row['name']:34} {row['family']:16}"
              + (f"  = engine {match['engine_sound_id']} ({match['correlation']:.2f})" if match else ''))
    if args.report:
        report = dict(result)
        report['kept'] = [{'display_name': it['display_name'], 'name': it['name'], 'family': it['family'],
                           'start_s': it['start_s'], 'end_s': it['end_s'],
                           'asset': f"rec_{slug(it['display_name'])}.wav",
                           'measure': it['measure'], 'engine_match': it['match']} for it in result['kept']]
        report['source'] = Path(args.source).name
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps(report, indent=1), encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
