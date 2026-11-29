"""Cinematic Sound Effects Engine & Speech-Aware Audio Mixer for Storyroom.

Connects directly to motion graphics animation keyframes so every sound effect:
  * comes from verified speech-free, music-free WAV assets in data/cinematic_sfx/
  * accounts for its measured acoustic onset and peak impact point
  * moves, updates, disables, or deletes automatically with its animation element
  * remains a separate cached audio asset (never baked destructively into source media)
  * ducks automatically beneath active narration and never plays over sensitive soundbites
"""
from __future__ import annotations

from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import subprocess
import wave

import av
import imageio_ffmpeg
import numpy as np

import reference_sfx_roles

BASE = Path(__file__).resolve().parent
SFX_DIR = BASE / 'data' / 'cinematic_sfx'
MANIFEST_PATH = SFX_DIR / 'manifest.json'
SAMPLE_RATE = 48000

# Default mapping from semantic animation event -> SFX filename and alignment mode.
# 'peak' aligns the WAV's acoustic peak to the visual contact frame (ticks, pops, stamps, hits).
# 'onset' aligns the WAV's acoustic onset to the start of a motion curve (swishes, sweeps, rises).
CATEGORY_SFX_DEFAULTS = {
    'investigative_findings': {
        'panel_entry':    ('slot_panel_entry.wav', 'onset', -1.5),
        'finding_reveal': ('slot_finding_reveal.wav', 'peak', -2.0),
        'status_pop':     ('slot_status_pop.wav', 'peak', -2.5),
    },
    'chronological_timeline': {
        'line_sweep':     ('slot_line_sweep.wav', 'onset', -1.5),
        'date_tick':      ('slot_date_tick.wav', 'peak', -2.0),
        'event_reveal':   ('slot_event_reveal.wav', 'peak', -4.0),
    },
    'conflicting_accounts': {
        'panel_entry':    ('slot_panel_entry.wav', 'onset', -1.5),
        'word_highlight': ('slot_word_highlight.wav', 'peak', -2.5),
        'comparison_hit': ('slot_comparison_hit.wav', 'peak', -0.5),
    },
    'legal_proceedings': {
        'paper_reveal':   ('slot_paper_reveal.wav', 'onset', -1.0),
        'charge_tick':    ('slot_charge_tick.wav', 'peak', -2.0),
        'stamp_contact':  ('slot_stamp_contact.wav', 'peak', 0.0),
    },
    'evidence_analysis': {
        'card_pop':         ('slot_card_pop.wav', 'peak', -1.5),
        'status_click':     ('slot_status_click.wav', 'peak', -3.0),
        'connection_sweep': ('slot_connection_sweep.wav', 'onset', -1.5),
    },
    'case_turning_point': {
        'turning_rise':   ('slot_turning_rise.wav', 'onset', -1.0),
        'turning_impact': ('slot_turning_impact.wav', 'peak', 0.0),
        'type_reveal':    ('slot_type_reveal.wav', 'peak', -3.0),
    },
    'person_dossier': {
        'panel_entry':    ('slot_panel_entry.wav', 'onset', -1.5),
        'finding_reveal': ('slot_finding_reveal.wav', 'peak', -2.0),
        'stamp_contact':  ('slot_stamp_contact.wav', 'peak', -1.0),
    },
    'audio_transcript': {
        'panel_entry':    ('slot_panel_entry.wav', 'onset', -2.0),
        'word_highlight': ('slot_word_highlight.wav', 'peak', -2.5),
    },
    'message_thread': {
        'card_pop':       ('slot_card_pop.wav', 'peak', -1.5),
        'status_click':   ('slot_status_click.wav', 'peak', -2.5),
    },
    'location_distance': {
        'line_sweep':     ('slot_line_sweep.wav', 'onset', -1.5),
        'date_tick':      ('slot_date_tick.wav', 'peak', -2.0),
    },
    'financial_trail': {
        'paper_reveal':   ('slot_paper_reveal.wav', 'onset', -1.0),
        'charge_tick':    ('slot_charge_tick.wav', 'peak', -2.0),
        'stamp_contact':  ('slot_stamp_contact.wav', 'peak', -1.0),
    },
}


@lru_cache(maxsize=1)
def catalogue() -> list[dict]:
    """Return metadata + measured onset/peak timings for all available clean SFX."""
    raw = []
    if MANIFEST_PATH.is_file():
        try:
            raw = json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            raw = []
    out = []
    seen = set()
    for item in raw:
        fname = str(item.get('file') or '').strip()
        path = (SFX_DIR / fname).resolve()
        if not fname or not path.is_relative_to(SFX_DIR.resolve()) or not path.is_file():
            continue
        seen.add(fname)
        info = _load_sfx_waveform(fname)
        out.append({
            'file': fname,
            'category': item.get('category', ''),
            'event': item.get('event', ''),
            'duration_seconds': round(info['duration_s'], 3),
            'onset_ms': round(info['onset_s'] * 1000.0, 1),
            'peak_ms': round(info['peak_s'] * 1000.0, 1),
            'default_gain_db': float(item.get('default_gain_db', -18.0)),
            'origin': item.get('origin', 'synthesized clean approximation'),
        })
    for wav in sorted(SFX_DIR.glob('*.wav')):
        if wav.name in seen:
            continue
        info = _load_sfx_waveform(wav.name)
        out.append({
            'file': wav.name,
            'category': 'Custom',
            'event': wav.stem,
            'duration_seconds': round(info['duration_s'], 3),
            'onset_ms': round(info['onset_s'] * 1000.0, 1),
            'peak_ms': round(info['peak_s'] * 1000.0, 1),
            'default_gain_db': -18.0,
            'origin': 'local clean sfx',
        })
    try:
        import kit_bridge as KB
        out = KB.sfxlib_catalogue() + out
    except Exception:
        pass
    return out


def valid_sfx_file(filename: str) -> Path | None:
    if not filename:
        return None
    if filename.startswith('sfxlib:'):
        sid = filename.split(':', 1)[1].strip()
        try:
            import kit_bridge as KB
            kit = KB.load_kit()
            if sid in kit.sfxlib.BY_ID:
                return kit.sfxlib.path_of(BASE / '.cache' / 'kit-sfx', sid)
        except Exception:
            return None
        return None
    if '/' in filename or '\\' in filename or '..' in filename:
        return None
    # Also allow bare sfxlib recipe id
    try:
        import kit_bridge as KB
        kit = KB.load_kit()
        sk = filename[:-4] if filename.lower().endswith('.wav') else filename
        if sk in kit.sfxlib.BY_ID and not (SFX_DIR / filename).is_file():
            return kit.sfxlib.path_of(BASE / '.cache' / 'kit-sfx', sk)
    except Exception:
        pass
    path = (SFX_DIR / filename).resolve()
    if path.is_relative_to(SFX_DIR.resolve()) and path.is_file() and path.suffix.lower() == '.wav':
        return path
    return None


@lru_cache(maxsize=64)
def _load_sfx_waveform(filename: str) -> dict:
    """Decode a 48 kHz mono float32 [-1..1] waveform and measure onset & peak offsets."""
    path = valid_sfx_file(filename)
    if path is None:
        return {'samples': np.zeros(0, dtype=np.float32), 'duration_s': 0.0, 'onset_s': 0.0, 'peak_s': 0.0}
    with av.open(str(path)) as container:
        resampler = av.AudioResampler(format='fltp', layout='mono', rate=SAMPLE_RATE)
        chunks = []
        for frame in container.decode(audio=0):
            for out_f in resampler.resample(frame):
                chunks.append(out_f.to_ndarray().reshape(-1))
        for out_f in resampler.resample(None):
            chunks.append(out_f.to_ndarray().reshape(-1))
    samples = np.concatenate(chunks).astype(np.float32) if chunks else np.zeros(0, dtype=np.float32)
    if len(samples) == 0:
        return {'samples': samples, 'duration_s': 0.0, 'onset_s': 0.0, 'peak_s': 0.0}
    abs_s = np.abs(samples)
    peak_val = float(np.max(abs_s))
    if peak_val > 1e-6:
        # Normalise internal buffer to -1 dBFS peak so gain_db controls behave predictably
        samples = (samples / peak_val * 0.89125).astype(np.float32)
        abs_s = np.abs(samples)
        peak_idx = int(np.argmax(abs_s))
        thresh = float(np.max(abs_s)) * 0.12
        onset_idx = int(np.argmax(abs_s >= thresh))
    else:
        peak_idx = onset_idx = 0
    # Smooth 3ms fade-in/out to prevent any zero-crossing clicks
    fade_n = min(int(0.003 * SAMPLE_RATE), len(samples) // 4)
    if fade_n > 1:
        ramp = np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
        samples[:fade_n] *= ramp
        samples[-fade_n:] *= ramp[::-1]
    return {
        'samples': samples,
        'duration_s': len(samples) / SAMPLE_RATE,
        'onset_s': onset_idx / SAMPLE_RATE,
        'peak_s': peak_idx / SAMPLE_RATE,
    }


def plan_sequence_sfx(sequence, seq_spec: dict | None = None) -> list[dict]:
    """Derive frame-accurate SFX cues directly from a Sequence's animated elements.

    Respects per-sequence user overrides (`seq_spec['sfx_events']` / `seq_spec['sfx_enabled']`)
    and enforces minimum spacing so effects never pile up or sound robotic.
    """
    spec = seq_spec or {}
    if spec.get('sfx_enabled') is False:
        return []
    cat_map = CATEGORY_SFX_DEFAULTS.get(sequence.template_id, {})
    overrides = {
        str(ev.get('id') or ''): ev
        for ev in (spec.get('sfx_events') or [])
        if isinstance(ev, dict)
    }

    raw_events = []
    for idx, el in enumerate(sequence.elements):
        sfx_role = (el.style or {}).get('sfx_event')
        if not sfx_role or sfx_role not in cat_map:
            continue
        default_file, align_mode, rel_db = cat_map[sfx_role]
        ev_id = str((el.style or {}).get('element_id') or f'{el.kind}_{idx}')
        ov = overrides.get(ev_id, {})
        if ov.get('removed') or ov.get('enabled') is False:
            continue
        chosen_file = str(ov.get('file') or default_file)
        if valid_sfx_file(chosen_file) is None:
            chosen_file = default_file
        if valid_sfx_file(chosen_file) is None:
            continue
        info = _load_sfx_waveform(chosen_file)
        # Visual contact moment:
        # - For 'stamp_slam', visual contact happens when the stamp hits the paper (end of slam_in)
        # - For 'turning_rise', rise leads into the element's t_in
        # - Otherwise, keyframe moment is element.t_in
        keyframe_t = float(el.t_in)
        if el.anim_in == 'stamp_slam':
            keyframe_t = float(el.t_in) + float(el.anim_in_dur) * 0.72
        elif sfx_role == 'turning_rise':
            # Crescendo peaks right at keyframe_t
            start_t = max(0.0, keyframe_t - info['peak_s'])
            raw_events.append({
                'id': ev_id,
                'role': sfx_role,
                'label': (el.style or {}).get('sfx_label') or sfx_role.replace('_', ' ').title(),
                'file': chosen_file,
                'keyframe_s': round(keyframe_t, 4),
                'start_s': round(start_t, 4),
                'duration_s': round(info['duration_s'], 3),
                'gain_db': float(ov.get('gain_db', rel_db)),
                'enabled': True,
            })
            continue

        offset = info['peak_s'] if align_mode == 'peak' else info['onset_s']
        start_t = max(0.0, keyframe_t - offset)
        raw_events.append({
            'id': ev_id,
            'role': sfx_role,
            'label': (el.style or {}).get('sfx_label') or sfx_role.replace('_', ' ').title(),
            'file': chosen_file,
            'keyframe_s': round(keyframe_t, 4),
            'start_s': round(start_t, 4),
            'duration_s': round(info['duration_s'], 3),
            'gain_db': float(ov.get('gain_db', rel_db)),
            'enabled': True,
        })

    # Sort chronologically and prevent overlapping identical/rapid transient clutter (< 140 ms)
    raw_events.sort(key=lambda e: (e['keyframe_s'], e['id']))
    filtered = []
    last_by_role: dict[str, float] = {}
    last_any = -999.0
    for ev in raw_events:
        role = ev['role']
        kf = ev['keyframe_s']
        if kf - last_by_role.get(role, -999.0) < 0.18:
            continue
        # Allow a subtle whoosh + first reveal within 90ms, otherwise space percussive hits
        if kf - last_any < 0.085 and role not in ('panel_entry', 'paper_reveal', 'line_sweep', 'turning_impact', 'stamp_contact'):
            continue
        last_by_role[role] = kf
        last_any = kf
        filtered.append(ev)
    return filtered


def _db_to_lin(db: float) -> float:
    return float(10.0 ** (float(db) / 20.0))


def _waveform_peak(samples: np.ndarray) -> float:
    """Peak amplitude of a mono sample buffer, in the same scale as the kit's peaks."""
    if samples is None or len(samples) == 0:
        return 0.0
    return float(np.max(np.abs(samples)))


def _soft_limit(stereo: np.ndarray, ceiling_db: float = -1.5) -> np.ndarray:
    ceiling = _db_to_lin(ceiling_db)
    peak = float(np.max(np.abs(stereo))) if stereo.size else 0.0
    if peak <= ceiling:
        return stereo
    # Smooth tanh soft-knee limiting so peaks never clip
    scaled = stereo / ceiling
    return (np.tanh(scaled) * ceiling).astype(np.float32)


def plan_kit_sequence_sfx(seq_spec: dict, project: dict | None = None, root: Path | None = None, fps: float = 24.0) -> list[dict]:
    """Derive exact `storyroom-kit` (`cinegfx` + `sfxlib`) cues for `seq_spec`, honouring user overrides."""
    if not isinstance(seq_spec, dict) or seq_spec.get('sfx_enabled') is False:
        return []
    import kit_bridge as KB
    kit = KB.load_kit()
    _, _, raw_cues, _, _ = KB.build_kit_graphic_and_cues(seq_spec, project, root, fps=fps)

    saved_events = seq_spec.get('sfx_events')
    # If the user explicitly saved custom sfx_events in the Studio UI, honour their enabled/file/time/gain edits
    if isinstance(saved_events, list) and saved_events:
        has_custom = any(str(e.get('id') or '').startswith('sfx_') or not str(e.get('file') or '').startswith('sfxlib:') for e in saved_events if isinstance(e, dict))
        if has_custom or len(saved_events) != len(raw_cues):
            out = []
            for idx, ev in enumerate(saved_events):
                if not isinstance(ev, dict) or ev.get('removed') or ev.get('enabled') is False:
                    continue
                fname = str(ev.get('file') or '')
                if not fname:
                    continue
                kf = float(ev.get('keyframe_s', ev.get('at_s', ev.get('relative_s', 0.0))))
                if fname.startswith('sfxlib:'):
                    sid = fname.split(':', 1)[1]
                    if sid not in kit.sfxlib.BY_ID:
                        continue
                    arr, sync = kit.sfxlib.synth(sid)
                    dur = arr.shape[1] / float(kit.sfxlib.SR)
                    start_t = max(0.0, kf - float(sync))
                elif valid_sfx_file(fname) is not None:
                    info = _load_sfx_waveform(fname)
                    dur = info['duration_s']
                    start_t = max(0.0, kf - info['onset_s'])
                else:
                    continue
                out.append({
                    'id': str(ev.get('id') or f'sfx_{idx}'),
                    'role': str(ev.get('role') or ev.get('event') or 'cue'),
                    'label': str(ev.get('label') or ev.get('event') or fname),
                    'file': fname,
                    'keyframe_s': round(kf, 4),
                    'start_s': round(start_t, 4),
                    'duration_s': round(dur, 3),
                    'gain_db': float(ev.get('gain_db', -6.0)),
                    'enabled': True,
                })
            return out

    out = []
    saved_by_idx = {i: e for i, e in enumerate(saved_events or []) if isinstance(e, dict)}
    for idx, c in enumerate(raw_cues):
        ov = saved_by_idx.get(idx) or {}
        if ov.get('removed') or ov.get('enabled') is False:
            continue
        sid = c['sfx']
        if sid not in kit.sfxlib.BY_ID:
            continue
        kf = float(c['t'])
        # Sound comes from the reference videos, never from the synthesiser.
        ref_file = reference_sfx_roles.reference_cue(sid, seq_spec.get('template'))
        if ref_file:
            info = _load_sfx_waveform(ref_file)
            out.append({
                'id': str(ov.get('id') or f"{seq_spec.get('id', 'cg')}-sfx-{idx:02d}"),
                'role': str(c.get('why') or sid),
                'label': f"{c.get('why') or sid} ({sid} → {ref_file})",
                'file': ref_file,
                'sfx_id': sid,
                'keyframe_s': round(kf, 4),
                'start_s': round(max(0.0, kf - float(info['onset_s'])), 4),
                'duration_s': round(float(info['duration_s']), 3),
                'gain_db': float(ov.get('gain_db', c.get('gain_db', -6.0))),
                'enabled': True,
            })
            continue
        arr, sync = kit.sfxlib.synth(sid)
        out.append({
            'id': str(ov.get('id') or f"{seq_spec.get('id', 'cg')}-sfx-{idx:02d}"),
            'role': str(c.get('why') or sid),
            'label': f"{c.get('why') or sid} ({sid})",
            'file': f'sfxlib:{sid}',
            'sfx_id': sid,
            'keyframe_s': round(kf, 4),
            'start_s': round(max(0.0, kf - float(sync)), 4),
            'duration_s': round(arr.shape[1] / float(kit.sfxlib.SR), 3),
            'gain_db': float(ov.get('gain_db', c.get('gain_db', -6.0))),
            'enabled': True,
        })
    return out


def render_kit_sequence_sfx_array(seq_spec: dict, project: dict | None = None, root: Path | None = None,
                                  fps: float = 24.0, global_sfx: dict | None = None,
                                  speech_mono: np.ndarray | None = None) -> np.ndarray:
    """Synthesize stereo 48 kHz float32 [N, 2] SFX buffer using `storyroom-kit`'s `sfxlib` + custom WAV overrides."""
    import kit_bridge as KB
    kit = KB.load_kit()
    g_conf = global_sfx or {}
    item = KB.sequence_to_kit_item(seq_spec, project, root, fps=fps)
    fps_i = KB.snap_fps(fps)
    dur_s = max(0.2, kit.G.frames_of(item) / float(fps_i))
    total_samples = max(1, int(round(dur_s * SAMPLE_RATE)))

    if g_conf.get('enabled') is False or seq_spec.get('sfx_enabled') is False:
        return np.zeros((total_samples, 2), dtype=np.float32)

    # Casefile Studio's approved reference level is EFFECTS_DB = +4.0 dB relative to sfxlib's built-in peak_db;
    # Storyroom's default global_gain_db slider is -18.0 dB -> 0.0 dB offset from Casefile reference.
    slider_db = float(g_conf.get('global_gain_db', -18.0))
    user_offset_db = slider_db - (-18.0)
    seq_db = float(seq_spec.get('sfx_gain_db', 0.0))
    bus_db = float(kit.X.EFFECTS_DB) + user_offset_db + seq_db

    mix = np.zeros((total_samples, 2), dtype=np.float32)
    auto_overrides = ((project or {}).get('sfx_timeline') or {}).get('auto_overrides') or {}
    events = plan_kit_sequence_sfx(seq_spec, project, root, fps=fps)
    for c_idx, ev in enumerate(events):
        if f"auto:mg:{seq_spec.get('id')}:{c_idx}" in auto_overrides:
            # Handled exclusively by sfx_library.render_manual_and_overridden_sfx_bus (no duplicate trigger!)
            continue
        fname = str(ev.get('file') or '')
        if fname.startswith('sfxlib:'):
            sid = fname.split(':', 1)[1]
            if sid not in kit.sfxlib.BY_ID:
                continue
            # Prefer the extracted reference cue; synthesis is only a last resort.
            ref_file = reference_sfx_roles.reference_cue(sid, seq_spec.get('template'))
            if ref_file:
                info = _load_sfx_waveform(ref_file)
                wav_s = info['samples']
                if len(wav_s) == 0:
                    continue
                start = int(round((float(ev['keyframe_s']) - float(info['onset_s'])) * SAMPLE_RATE))
                a = max(0, start)
                b = min(total_samples, start + len(wav_s))
                if b > a:
                    # The kit's cues are authored to sound at `bus_db`; an extracted cue
                    # must land at that same level, not at the raw file's level, or the
                    # design plays quieter than its approved reference recording.
                    peak = _waveform_peak(wav_s)
                    gain_db = bus_db + float(ev.get('gain_db', 0.0))
                    if peak > 0:
                        gain_db -= 20.0 * float(np.log10(peak))
                    gain = _db_to_lin(gain_db)
                    seg = wav_s[:b - a] * gain
                    mix[a:b, 0] += seg
                    mix[a:b, 1] += seg
                continue
            x, sync = kit.sfxlib.synth(sid)  # [2, m] stereo at designed peak_db
            start = int(round((float(ev['keyframe_s']) - float(sync)) * SAMPLE_RATE))
            a = max(0, start)
            b = min(total_samples, start + x.shape[1])
            if b > a:
                gain = _db_to_lin(float(ev.get('gain_db', 0.0)) + bus_db)
                mix[a:b, :] += (x[:, a - start:b - start].T) * gain
        else:
            info = _load_sfx_waveform(fname)
            wav_s = info['samples']
            if len(wav_s) == 0:
                continue
            start_idx = max(0, int(round(float(ev['start_s']) * SAMPLE_RATE)))
            end_idx = min(total_samples, start_idx + len(wav_s))
            if end_idx > start_idx:
                # Same target level as the kit's own cues: normalise the extracted
                # recording up to the bus level the design was approved at.
                peak = _waveform_peak(wav_s)
                gain_db = slider_db + seq_db + float(ev.get('gain_db', 0.0))
                if peak > 0:
                    gain_db -= 20.0 * float(np.log10(peak))
                gain = _db_to_lin(gain_db)
                seg = wav_s[:end_idx - start_idx] * gain
                mix[start_idx:end_idx, 0] += seg
                mix[start_idx:end_idx, 1] += seg

    if speech_mono is not None and len(speech_mono) > 0 and g_conf.get('speech_aware', True):
        # Casefile's exact -4.0 dB speech-aware ducking envelope
        mix = _apply_speech_ducking(mix, speech_mono, duck_db=-4.0)

    return _soft_limit(mix, ceiling_db=-1.0)


def render_sequence_sfx_array(sequence, seq_spec: dict | None, global_sfx: dict | None,
                              speech_mono: np.ndarray | None = None,
                              project: dict | None = None, root: Path | None = None,
                              fps: float = 24.0) -> np.ndarray:
    """Synthesize stereo 48 kHz float32 SFX buffer for a single sequence [0..duration_s]."""
    if isinstance(seq_spec, dict) and (seq_spec.get('kit_item') or seq_spec.get('engine') == 'storyroom-kit' or seq_spec.get('template')):
        try:
            return render_kit_sequence_sfx_array(seq_spec, project=project, root=root, fps=fps, global_sfx=global_sfx, speech_mono=speech_mono)
        except Exception:
            pass
    g_conf = global_sfx or {}
    if g_conf.get('enabled') is False or (seq_spec or {}).get('sfx_enabled') is False:
        n = max(1, int(round(float(sequence.duration_s) * SAMPLE_RATE)))
        return np.zeros((n, 2), dtype=np.float32)

    total_samples = max(1, int(round(float(sequence.duration_s) * SAMPLE_RATE)))
    mix = np.zeros((total_samples, 2), dtype=np.float32)
    global_db = float(g_conf.get('global_gain_db', -18.0))
    seq_db = float((seq_spec or {}).get('sfx_gain_db', 0.0))

    events = plan_sequence_sfx(sequence, seq_spec)
    for ev in events:
        info = _load_sfx_waveform(ev['file'])
        wav_s = info['samples']
        if len(wav_s) == 0:
            continue
        start_idx = max(0, int(round(ev['start_s'] * SAMPLE_RATE)))
        if start_idx >= total_samples:
            continue
        end_idx = min(total_samples, start_idx + len(wav_s))
        clip_len = end_idx - start_idx
        if clip_len <= 0:
            continue
        gain = _db_to_lin(global_db + seq_db + float(ev.get('gain_db', 0.0)))
        # Subtle stereo width for sweeps/rises, dead-center precision for ticks/stamps
        pan_l, pan_r = 1.0, 1.0
        if ev['role'] in ('panel_entry', 'line_sweep', 'connection_sweep'):
            pan_l, pan_r = 0.96, 1.04
        seg = wav_s[:clip_len] * gain
        mix[start_idx:end_idx, 0] += seg * pan_l
        mix[start_idx:end_idx, 1] += seg * pan_r

    if speech_mono is not None and len(speech_mono) > 0 and g_conf.get('speech_aware', True):
        mix = _apply_speech_ducking(mix, speech_mono)

    return _soft_limit(mix, ceiling_db=-1.5)


def _apply_speech_ducking(sfx_stereo: np.ndarray, speech_mono: np.ndarray,
                          duck_db: float = -5.5) -> np.ndarray:
    """Attenuate SFX smoothly whenever active narration/dialogue energy is present."""
    n = len(sfx_stereo)
    sp = speech_mono[:n] if len(speech_mono) >= n else np.pad(speech_mono, (0, n - len(speech_mono)))
    # Compute 40 ms RMS envelope
    win = max(1, int(0.040 * SAMPLE_RATE))
    n_frames = (n + win - 1) // win
    padded = np.pad(sp, (0, n_frames * win - n))
    rms = np.sqrt(np.mean(padded.reshape(n_frames, win) ** 2, axis=1) + 1e-12)
    # Active speech threshold (~ -38 dBFS)
    active = (rms > 0.012).astype(np.float32)
    # Smooth attack/release across 4 windows (~160 ms)
    kernel = np.array([0.15, 0.25, 0.30, 0.20, 0.10], dtype=np.float32)
    smooth = np.convolve(active, kernel, mode='same')
    min_gain = _db_to_lin(duck_db)
    frame_gain = 1.0 - smooth * (1.0 - min_gain)
    sample_gain = np.repeat(frame_gain, win)[:n].astype(np.float32)
    out = sfx_stereo.copy()
    out[:, 0] *= sample_gain
    out[:, 1] *= sample_gain
    return out


def write_wav_s16(path: Path, stereo: np.ndarray) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(stereo * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(path), 'wb') as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())
    return path


def decode_audio_slice_mono(audio_path: Path, start_s: float, duration_s: float) -> np.ndarray:
    """Decode [start_s, start_s + duration_s] from an audio file into 48 kHz mono float32."""
    n_target = max(1, int(round(duration_s * SAMPLE_RATE)))
    if not audio_path or not Path(audio_path).is_file():
        return np.zeros(n_target, dtype=np.float32)
    try:
        with av.open(str(audio_path)) as container:
            if not container.streams.audio:
                return np.zeros(n_target, dtype=np.float32)
            astream = container.streams.audio[0]
            if start_s > 0.5 and astream.time_base:
                container.seek(int((start_s - 0.25) / float(astream.time_base)), stream=astream)
            resampler = av.AudioResampler(format='fltp', layout='mono', rate=SAMPLE_RATE)
            chunks = []
            end_s = start_s + duration_s + 0.05
            for frame in container.decode(audio=0):
                ft = float(frame.pts * astream.time_base) if frame.pts is not None and astream.time_base else 0.0
                if ft > end_s:
                    break
                for rf in resampler.resample(frame):
                    rt = float(rf.pts * rf.time_base) if rf.pts is not None and rf.time_base else ft
                    arr = rf.to_ndarray().reshape(-1)
                    r_end = rt + len(arr) / SAMPLE_RATE
                    if r_end <= start_s:
                        continue
                    s_off = max(0, int(round((start_s - rt) * SAMPLE_RATE)))
                    chunks.append(arr[s_off:])
            if not chunks:
                return np.zeros(n_target, dtype=np.float32)
            joined = np.concatenate(chunks).astype(np.float32)
            if len(joined) >= n_target:
                return joined[:n_target]
            return np.pad(joined, (0, n_target - len(joined)))
    except Exception:
        return np.zeros(n_target, dtype=np.float32)


def sfx_signature(sequences_with_specs: list[tuple], global_sfx: dict, duration_s: float) -> str:
    payload = {
        'version': 3,
        'engine': 'storyroom-kit',
        'duration_s': round(float(duration_s), 4),
        'global_sfx': global_sfx,
        'items': [
            {
                'id': spec.get('id'),
                'template': spec.get('template'),
                'start_s': round(float(spec.get('start_s', 0.0)), 4),
                'end_s': round(float(spec.get('end_s', 0.0)), 4),
                'sfx_enabled': spec.get('sfx_enabled', True),
                'sfx_gain_db': spec.get('sfx_gain_db', 0.0),
                'events': plan_kit_sequence_sfx(spec) if isinstance(spec, dict) else plan_sequence_sfx(seq, spec),
            }
            for seq, spec in sequences_with_specs
        ],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode('utf-8')).hexdigest()[:24]


def _synth_editorial_accent(kind: str, dur_s: float = 0.42, gain_db: float = -21.0) -> np.ndarray:
    """Synthesize a restrained 48kHz stereo documentary transition or name-label accent."""
    n = max(64, int(round(dur_s * SAMPLE_RATE)))
    t = np.linspace(0.0, dur_s, n, endpoint=False, dtype=np.float32)
    rng = np.random.default_rng(abs(hash(kind)) & 0xFFFFFFFF)
    if kind == 'hook_pulse':
        env = np.exp(-t * 9.5) * np.sin(np.pi * np.minimum(1.0, t / 0.018))
        sig = 0.72 * np.sin(2.0 * np.pi * (92.0 - 34.0 * (t / dur_s)) * t) * env
    elif kind == 'chapter_sub':
        env = np.sin(np.pi * np.minimum(1.0, t / 0.06)) * np.exp(-t * 3.4)
        sig = 0.80 * np.sin(2.0 * np.pi * (68.0 - 22.0 * (t / dur_s)) * t) * env
    elif kind == 'shutter_click':
        env = np.exp(-t * 42.0)
        noise = rng.standard_normal(n).astype(np.float32)
        sig = (0.55 * noise + 0.45 * np.sin(2.0 * np.pi * 1150.0 * t)) * env
    elif kind == 'soft_tick':
        env = np.exp(-t * 58.0)
        sig = (0.65 * np.sin(2.0 * np.pi * 920.0 * t) + 0.35 * np.sin(2.0 * np.pi * 1840.0 * t)) * env
    else:
        # soft_whoosh / subtle_whoosh / ambient_bridge: gentle filtered air envelope
        noise = rng.standard_normal(n).astype(np.float32)
        k = 24 if kind == 'ambient_bridge' else 12
        kernel = np.ones(k, dtype=np.float32) / float(k)
        smooth_noise = np.convolve(noise, kernel, mode='same')
        env = np.sin(np.pi * (t / dur_s)) ** 1.8
        sig = smooth_noise * env * 1.35

    amp = float(10.0 ** (gain_db / 20.0))
    mono = (sig * amp).astype(np.float32)
    # Subtle stereo width (1.5 ms Haas micro-offset on right channel)
    shift = min(len(mono) - 1, int(0.0015 * SAMPLE_RATE))
    right = np.concatenate([np.zeros(shift, dtype=np.float32), mono[:-shift]]) if shift > 0 else mono
    return np.stack([mono, right], axis=1)


def _plan_transition_and_label_accents(project: dict, root: Path) -> list[tuple[float, str, float, float]]:
    """Return `(at_s, kind, dur_s, gain_db)` for active transition audio bridges & name-label SFX."""
    events: list[tuple[float, str, float, float]] = []
    auto_overrides = ((project or {}).get('sfx_timeline') or {}).get('auto_overrides') or {}
    # 1. Transition audio bridges
    scenes = project.get('scenes') or []
    try:
        import transitions
        cuts = set(transitions.documentary_cuts(scenes))
        for c in cuts:
            sc = scenes[c]
            nxt = scenes[c + 1]
            if f"auto:tr:{sc.get('id')}" in auto_overrides:
                continue
            tr_key = sc.get('transition') or 'cut'
            if tr_key == 'cut':
                continue
            aud = str(sc.get('transition_audio') or transitions.default_audio_for(tr_key)).strip().lower()
            if aud in ('', 'clean', 'muted'):
                continue
            at_s = max(0.0, float(nxt.get('frame_in', 0)) / 30.0 - 0.12)
            dur_map = {'hook_pulse': 0.34, 'chapter_sub': 0.78, 'shutter_click': 0.18, 'soft_whoosh': 0.42, 'ambient_bridge': 0.65}
            gain_map = {'hook_pulse': -19.5, 'chapter_sub': -18.5, 'shutter_click': -21.5, 'soft_whoosh': -21.0, 'ambient_bridge': -23.0}
            events.append((round(at_s, 3), aud, dur_map.get(aud, 0.40), gain_map.get(aud, -21.0)))
    except Exception:
        pass

    # 2. Optional subtle Animated Name Label SFX
    import name_label_engine as NLE
    nl_cfg = NLE.default_label_settings(project)
    if nl_cfg.get('sfx_enabled'):
        try:
            from documentary import annotate_plan, load_plan
            raw_plan = load_plan(root)
            ann = annotate_plan(project, root, raw_plan) if raw_plan else {}
            entries = NLE.plan_animated_name_labels(project, root, ann)
            for ent in entries:
                if f"auto:nl:{ent.get('id')}" in auto_overrides:
                    continue
                if ent.get('enabled') is False or ent.get('sfx') in (False, 'none', 'muted'):
                    continue
                sfx_kind = 'subtle_whoosh' if ent.get('sfx') == 'whoosh' else 'soft_tick'
                events.append((round(float(ent.get('start_s', 0.0)), 3), sfx_kind, 0.22, -23.5))
        except Exception:
            pass
    return events


def mix_project_sfx_with_master_audio(project: dict, root: Path, master_audio_path: Path,
                                      video_duration_s: float, out_audio_path: Path,
                                      protected_windows: list[tuple[float, float]] | None = None) -> Path | None:
    """Mix approved motion-graphics, transition, name-label, and timeline SFX non-destructively with master_audio_path.

    Returns None when no SFX events are active, allowing the caller to mux master_audio_path
    directly without touching a single sample. Never modifies master_audio_path!
    """
    mg = project.get('motion_graphics') or {}
    sfx_conf = mg.get('sfx') or {}
    seq_pairs = []
    if mg.get('enabled') and sfx_conf.get('enabled') is not False:
        from motion_render import active_sequences
        import kit_bridge as KB
        approved = KB.refresh_sequence_handoffs(active_sequences(project), project, root, fps=24)
        for spec in (approved or []):
            if spec.get('sfx_enabled') is False:
                continue
            if plan_kit_sequence_sfx(spec, project, root, fps=24):
                seq_pairs.append((None, spec))

    extra_accents = _plan_transition_and_label_accents(project, Path(root))
    import sfx_library as SFXLIB
    sfx_tl = SFXLIB.get_project_sfx_timeline(project)
    has_tl_sfx = bool(sfx_tl.get('manual_clips')) or bool(sfx_tl.get('auto_overrides'))
    if not seq_pairs and not extra_accents and not has_tl_sfx:
        return None

    # Cache the pure SFX stem by signature; only mix with master audio when needed
    cache_dir = Path(root) / '.cache' / 'motion-sfx-v3-kit'
    cache_dir.mkdir(parents=True, exist_ok=True)
    sig_conf = dict(sfx_conf, _extra_accents=extra_accents, _sfx_timeline=sfx_tl)
    sig = sfx_signature(seq_pairs, sig_conf, video_duration_s)
    stem_wav = cache_dir / f'stem-{sig}.wav'

    total_samples = max(1, int(round(float(video_duration_s) * SAMPLE_RATE)))
    protected = list(protected_windows or [])

    if not stem_wav.is_file():
        full_sfx = np.zeros((total_samples, 2), dtype=np.float32)
        for _, spec in seq_pairs:
            s0 = float(spec.get('start_s', 0.0))
            s1 = float(spec.get('end_s', s0))
            if s1 <= s0:
                continue
            # Suppress dramatic SFX if sequence overlaps a protected soundbite/interview window
            if any(p0 < s1 - 0.05 and p1 > s0 + 0.05 for p0, p1 in protected):
                continue
            speech_slice = decode_audio_slice_mono(master_audio_path, s0, s1 - s0) if sfx_conf.get('speech_aware', True) else None
            seq_buf = render_kit_sequence_sfx_array(spec, project=project, root=root, fps=24, global_sfx=sfx_conf, speech_mono=speech_slice)
            i0 = max(0, int(round(s0 * SAMPLE_RATE)))
            if i0 >= total_samples:
                continue
            i1 = min(total_samples, i0 + len(seq_buf))
            full_sfx[i0:i1] += seq_buf[:i1 - i0]
        for at_s, acc_kind, acc_dur, acc_gain in extra_accents:
            acc_buf = _synth_editorial_accent(acc_kind, dur_s=acc_dur, gain_db=acc_gain)
            i0 = max(0, int(round(at_s * SAMPLE_RATE)))
            if i0 >= total_samples:
                continue
            i1 = min(total_samples, i0 + len(acc_buf))
            full_sfx[i0:i1] += acc_buf[:i1 - i0]
        if has_tl_sfx:
            tl_bus, _ = SFXLIB.render_manual_and_overridden_sfx_bus(
                project, Path(root), total_samples,
                master_audio_path=master_audio_path,
                speech_aware=bool(sfx_conf.get('speech_aware', True)),
            )
            full_sfx += tl_bus
        full_sfx = _soft_limit(full_sfx, ceiling_db=-3.0)
        tmp = stem_wav.with_suffix('.tmp.wav')
        write_wav_s16(tmp, full_sfx)
        tmp.replace(stem_wav)

    # Mix lossless master_audio_path + lossless stem_wav via FFmpeg with alimiter protection
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    out_audio_path = Path(out_audio_path)
    out_audio_path.parent.mkdir(parents=True, exist_ok=True)
    graph = (
        f'[0:a]aresample={SAMPLE_RATE},aformat=sample_fmts=fltp:sample_rates={SAMPLE_RATE}:channel_layouts=stereo[main];'
        f'[1:a]aresample={SAMPLE_RATE},aformat=sample_fmts=fltp:sample_rates={SAMPLE_RATE}:channel_layouts=stereo[sfx];'
        '[main][sfx]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,'
        'alimiter=limit=0.95:level=false:attack=5:release=50[out]'
    )
    subprocess.run([
        ff, '-hide_banner', '-loglevel', 'error', '-y',
        '-i', str(master_audio_path),
        '-i', str(stem_wav),
        '-filter_complex', graph,
        '-map', '[out]',
        '-c:a', 'pcm_s16le',
        str(out_audio_path),
    ], check=True, timeout=300)
    return out_audio_path
