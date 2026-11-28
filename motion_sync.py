"""Exact Narration, Word-Level & Final-Timeline Synchronisation for Motion Graphics.

Maps narrator-only SRT timestamps across soundbite pauses onto the master film clock,
and aligns individual visual elements (portraits, dates, findings, charges, quotes,
stamps, connectors) to the exact spoken words in the narration audio.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import numpy as np

_VOWEL_GROUPS = re.compile(r'[aeiouy]+', re.I)
_WORD_TOKEN = re.compile(r"[A-Za-z0-9'$%]+(?:[-'][A-Za-z0-9]+)*")


def syllable_weight(word: str) -> float:
    w = re.sub(r'[^a-zA-Z0-9]', '', word or '')
    if not w:
        return 0.4
    if w.isdigit():
        return max(1.2, len(w) * 0.65)
    groups = len(_VOWEL_GROUPS.findall(w))
    if w.lower().endswith('e') and groups > 1 and not w.lower().endswith('le'):
        groups -= 1
    return float(max(1, groups)) + (0.25 if len(w) >= 8 else 0.0)


def map_srt_to_master_windows(project: dict, clock: dict | None = None, root: Path | None = None) -> list[dict]:
    """Map narrator-only SRT cues onto the master film timeline, accounting for soundbites.

    Preserves all SRT gaps, soundbite offsets, and frame boundaries without modifying
    narration or scene timing.
    """
    srt_blocks = (project.get('srt') or {}).get('blocks') or []
    if not srt_blocks:
        return []

    if clock is None and project.get('edit_mode') == 'documentary' and root is not None:
        try:
            from documentary import build_timeline, load_plan
            clock = build_timeline(project, load_plan(Path(root)))
        except Exception:
            clock = None

    segments = [
        s for s in ((clock or {}).get('segments') or [])
        if s.get('kind') == 'narration'
    ]
    bite_Pause_windows = [
        (float(s.get('timeline_in_s', 0.0)), float(s.get('timeline_out_s', 0.0)), s)
        for s in ((clock or {}).get('segments') or [])
        if s.get('kind') == 'sound_bite'
    ]

    windows = []
    for idx, block in enumerate(srt_blocks):
        num = int(block.get('number') or block.get('index') or (idx + 1))
        vo_in_s = float(block.get('start_ms', 0)) / 1000.0
        vo_out_s = float(block.get('end_ms', 0)) / 1000.0
        if vo_out_s <= vo_in_s:
            continue

        if segments:
            master_in = _vo_to_master(vo_in_s, segments, is_end=False)
            master_out = _vo_to_master(vo_out_s, segments, is_end=True)
        else:
            master_in, master_out = vo_in_s, vo_out_s

        if master_out <= master_in:
            master_out = master_in + (vo_out_s - vo_in_s)

        # Check whether an inserted soundbite splits this cue
        contains_bite = any(
            b_in > master_in + 0.02 and b_out < master_out - 0.02
            for b_in, b_out, _ in bite_Pause_windows
        )
        windows.append({
            'number': num,
            'index': idx,
            'text': str(block.get('text') or '').strip(),
            'vo_in_s': round(vo_in_s, 4),
            'vo_out_s': round(vo_out_s, 4),
            'start_ms': int(round(master_in * 1000)),
            'end_ms': int(round(master_out * 1000)),
            'timeline_in_ms': int(round(master_in * 1000)),
            'timeline_out_ms': int(round(master_out * 1000)),
            'contains_soundbite': contains_bite,
        })
    return windows


def _vo_to_master(vo_s: float, narration_segments: list[dict], is_end: bool = False) -> float:
    """Convert a narration-audio timestamp (seconds) to master-timeline seconds."""
    eps = 1e-4
    for seg in narration_segments:
        n0 = float(seg.get('narration_in_s', seg.get('source_in_s', 0.0)))
        n1 = float(seg.get('narration_out_s', seg.get('source_out_s', 0.0)))
        t0 = float(seg.get('timeline_in_s', 0.0))
        if is_end:
            if n0 < vo_s <= n1 + eps:
                return t0 + (vo_s - n0)
        else:
            if n0 - eps <= vo_s < n1 - eps or abs(vo_s - n0) <= eps:
                return t0 + max(0.0, vo_s - n0)
    # Fallback: extrapolate from nearest segment
    last = narration_segments[-1]
    n1 = float(last.get('narration_out_s', last.get('source_out_s', 0.0)))
    t1 = float(last.get('timeline_out_s', 0.0))
    if vo_s >= n1:
        return t1 + (vo_s - n1)
    first = narration_segments[0]
    n0 = float(first.get('narration_in_s', first.get('source_in_s', 0.0)))
    t0 = float(first.get('timeline_in_s', 0.0))
    return max(0.0, t0 - (n0 - vo_s))


def build_narration_to_timeline_map(
    project: dict,
    root: Path | None = None,
    plan: dict | None = None,
    clock: dict | None = None,
) -> dict:
    """Return `{narr_to_prog, prog_to_narr, bite_narration_points, bite_timeline_spans}` for soundbite-safe mapping."""
    if clock is None and project.get('edit_mode') == 'documentary' and (root is not None or plan is not None):
        try:
            from documentary import build_timeline, load_plan
            use_plan = plan if plan is not None else load_plan(Path(root))
            clock = build_timeline(project, use_plan)
        except Exception:
            clock = None

    narr_segments = [s for s in ((clock or {}).get('segments') or []) if s.get('kind') == 'narration']
    bite_spans = [
        (float(s.get('timeline_in_s', 0.0)), float(s.get('timeline_out_s', 0.0)))
        for s in ((clock or {}).get('segments') or [])
        if s.get('kind') == 'sound_bite'
    ]
    bite_narr_pts = []
    for a, b in zip(narr_segments, narr_segments[1:]):
        t_gap = float(b.get('timeline_in_s', 0.0)) - float(a.get('timeline_out_s', 0.0))
        if t_gap > 0.04:
            bite_narr_pts.append(float(a.get('narration_out_s', a.get('source_out_s', 0.0))))

    if not narr_segments:
        # Fallback: inspect project['scenes'] plan_row mappings
        for sc in (project.get('scenes') or []):
            pr = sc.get('plan_row') or {}
            if pr.get('exact_dialogue') or sc.get('kind') == 'bite':
                t_in = float(pr.get('timeline_in_ms', 0)) / 1000.0
                t_out = float(pr.get('timeline_out_ms', 0)) / 1000.0
                if t_out > t_in:
                    bite_spans.append((t_in, t_out))
                if pr.get('narration_in_ms') is not None:
                    bite_narr_pts.append(float(pr['narration_in_ms']) / 1000.0)
            elif pr.get('narration_in_ms') is not None and pr.get('timeline_in_ms') is not None:
                n0 = float(pr['narration_in_ms']) / 1000.0
                n1 = float(pr.get('narration_out_ms', pr['narration_in_ms'])) / 1000.0
                t0 = float(pr['timeline_in_ms']) / 1000.0
                t1 = float(pr.get('timeline_out_ms', pr['timeline_in_ms'])) / 1000.0
                if n1 > n0 and t1 > t0:
                    narr_segments.append({
                        'narration_in_s': n0, 'narration_out_s': n1,
                        'timeline_in_s': t0, 'timeline_out_s': t1,
                    })

    def narr_to_prog(vo_s: float) -> float:
        if not narr_segments:
            return max(0.0, float(vo_s))
        return _vo_to_master(float(vo_s), narr_segments, is_end=False)

    def prog_to_narr(prog_s: float) -> float:
        p = max(0.0, float(prog_s))
        if not narr_segments:
            return p
        for seg in narr_segments:
            t0 = float(seg.get('timeline_in_s', 0.0))
            t1 = float(seg.get('timeline_out_s', 0.0))
            n0 = float(seg.get('narration_in_s', seg.get('source_in_s', 0.0)))
            n1 = float(seg.get('narration_out_s', seg.get('source_out_s', n0)))
            if t0 - 1e-3 <= p <= t1 + 1e-3:
                return max(n0, min(n1, n0 + (p - t0)))
            if p < t0:
                return n0
        last = narr_segments[-1]
        lt1 = float(last.get('timeline_out_s', 0.0))
        ln1 = float(last.get('narration_out_s', last.get('source_out_s', 0.0)))
        return ln1 + max(0.0, p - lt1)

    return {
        'narr_to_prog': narr_to_prog,
        'prog_to_narr': prog_to_narr,
        'bite_narration_points': sorted(set(round(x, 3) for x in bite_narr_pts)),
        'bite_timeline_spans': bite_spans,
    }


def align_words_in_passage(cues: list[dict], project: dict | None = None,
                           root: Path | None = None) -> list[dict]:
    """Produce word-level timestamps [{'word', 'norm', 'start_s', 'end_s'}] relative to passage start.

    1. Uses cached Whisper / semantic word timings from Storyroom if available.
    2. Refines cue-level timings with acoustic energy speech-burst detection on the
       actual narration audio file (cached on disk by SHA-256) so pauses and speech
       onsets match the narrator's real rhythm.
    3. Falls back cleanly to syllable-weighted + punctuation-pause timing per SRT cue.
    """
    if not cues:
        return []
    def _tin(c): return float(c.get('timeline_in_ms', c.get('start_ms', 0)))
    def _tout(c): return float(c.get('timeline_out_ms', c.get('end_ms', 0)))
    seq_start_s = _tin(cues[0]) / 1000.0
    seq_end_s = _tout(cues[-1]) / 1000.0

    # Check cached alignment on disk when root & voiceover exist
    cache_file = None
    vo_file = None
    if project and root:
        vo = project.get('voiceover') or {}
        if vo.get('path'):
            cand = (Path(root) / vo['path']).resolve()
            if cand.is_file():
                vo_file = cand
        sig_blob = json.dumps({
            'v': 2,
            'vo_rev': vo.get('revision', ''),
            'cues': [(_tin(c), _tout(c), c.get('vo_in_s'), c.get('vo_out_s'), c.get('text', '')) for c in cues],
        }, sort_keys=True).encode('utf-8')
        sig = hashlib.sha256(sig_blob).hexdigest()[:20]
        cache_dir = Path(root) / '.cache' / 'motion-word-align'
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file = cache_dir / f'{sig}.json'
        if cache_file.is_file():
            try:
                return json.loads(cache_file.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                pass

    # Check if Storyroom local_understanding already wrote word timestamps
    semantic_words = _load_existing_semantic_words(root) if root else None

    aligned: list[dict] = []
    for cue in cues:
        c_master_in = _tin(cue) / 1000.0 - seq_start_s
        c_master_out = _tout(cue) / 1000.0 - seq_start_s
        c_vo_in = float(cue.get('vo_in_s', float(cue.get('narr_start_ms', _tin(cue))) / 1000.0))
        c_vo_out = float(cue.get('vo_out_s', float(cue.get('narr_end_ms', _tout(cue))) / 1000.0))
        cue_dur = max(0.08, c_master_out - c_master_in)
        raw_text = str(cue.get('text') or '')

        # Option A: Exact Whisper words if present in semantic store
        if semantic_words:
            matched = [
                w for w in semantic_words
                if w['start'] >= c_vo_in - 0.08 and w['end'] <= c_vo_out + 0.12
            ]
            if matched:
                for w in matched:
                    rel_in = c_master_in + max(0.0, w['start'] - c_vo_in)
                    rel_out = c_master_in + min(cue_dur, max(0.04, w['end'] - c_vo_in))
                    tok = str(w['word']).strip()
                    aligned.append({
                        'word': tok,
                        'norm': re.sub(r'[^a-z0-9]', '', tok.lower()),
                        'start_s': round(rel_in, 4),
                        'end_s': round(rel_out, 4),
                    })
                continue

        # Option B: Acoustic envelope speech-window refinement + syllable & punctuation weighting
        speech_lead_s, speech_span_s = 0.0, cue_dur
        if vo_file is not None and (c_vo_out - c_vo_in) >= 0.4:
            speech_lead_s, speech_span_s = _detect_speech_span_in_cue(vo_file, c_vo_in, c_vo_out - c_vo_in, cue_dur)

        tokens = list(_WORD_TOKEN.finditer(raw_text))
        if not tokens:
            continue
        weights = []
        for i, m in enumerate(tokens):
            tok = m.group(0)
            w = syllable_weight(tok)
            # Account for punctuation pauses right after this word
            after = raw_text[m.end(): tokens[i + 1].start() if i + 1 < len(tokens) else len(raw_text)]
            pause = 0.0
            if any(ch in after for ch in '.!?'):
                pause = 1.35
            elif any(ch in after for ch in ',;:—–'):
                pause = 0.65
            weights.append((tok, w, pause))

        total_units = sum(w + p for _, w, p in weights) or 1.0
        cursor = c_master_in + speech_lead_s
        for tok, w, pause in weights:
            word_dur = speech_span_s * (w / total_units)
            pause_dur = speech_span_s * (pause / total_units)
            aligned.append({
                'word': tok,
                'norm': re.sub(r'[^a-z0-9]', '', tok.lower()),
                'start_s': round(cursor, 4),
                'end_s': round(cursor + word_dur, 4),
            })
            cursor += word_dur + pause_dur

    if cache_file is not None:
        try:
            cache_file.write_text(json.dumps(aligned), encoding='utf-8')
        except OSError:
            pass
    return aligned


def _load_existing_semantic_words(root: Path) -> list[dict] | None:
    sem = Path(root) / 'inputs' / 'semantic' / 'narration.json'
    if not sem.is_file():
        return None
    try:
        data = json.loads(sem.read_text(encoding='utf-8'))
        words = []
        for seg in (data.get('segments') or []):
            for w in (seg.get('words') or []):
                if 'start' in w and 'end' in w and 'word' in w:
                    words.append({'word': w['word'], 'start': float(w['start']), 'end': float(w['end'])})
        return words or None
    except Exception:
        return None


def _detect_speech_span_in_cue(vo_file: Path, start_s: float, vo_dur_s: float, master_dur_s: float) -> tuple[float, float]:
    """Find actual voice onset and trailing silence inside one cue's audio window."""
    try:
        from motion_sfx import decode_audio_slice_mono, SAMPLE_RATE
        mono = decode_audio_slice_mono(vo_file, start_s, min(vo_dur_s, 45.0))
        if len(mono) < SAMPLE_RATE // 10:
            return 0.0, master_dur_s
        win = max(1, int(0.025 * SAMPLE_RATE))  # 25 ms frames
        n_frames = len(mono) // win
        if n_frames < 4:
            return 0.0, master_dur_s
        rms = np.sqrt(np.mean(mono[:n_frames * win].reshape(n_frames, win) ** 2, axis=1))
        peak = float(np.max(rms))
        if peak < 1e-4:
            return 0.0, master_dur_s
        active = np.where(rms >= peak * 0.14)[0]
        if len(active) == 0:
            return 0.0, master_dur_s
        lead = min(0.35, float(active[0]) * 0.025)
        tail_end = min(master_dur_s, max(lead + 0.25, float(active[-1] + 1) * 0.025))
        return lead, max(0.2, min(master_dur_s - lead, tail_end - lead))
    except Exception:
        return 0.0, master_dur_s


def find_phrase_time(words: list[dict], phrase_or_terms, fallback_s: float,
                     min_s: float = 0.0, max_s: float | None = None) -> float:
    """Locate the spoken onset time (relative seconds) of a phrase or key terms in `words`."""
    if not words:
        return _clamp(fallback_s, min_s, max_s)

    candidates: list[list[str]] = []
    if isinstance(phrase_or_terms, str):
        toks = [re.sub(r'[^a-z0-9]', '', t.lower()) for t in _WORD_TOKEN.findall(phrase_or_terms)]
        toks = [t for t in toks if t]
        if len(toks) >= 2:
            candidates.append(toks[:3])
            candidates.append(toks[:2])
        # Distinctive content words (>=4 chars or digits)
        for t in toks:
            if len(t) >= 4 or any(ch.isdigit() for ch in t):
                candidates.append([t])
    elif isinstance(phrase_or_terms, (list, tuple)):
        for item in phrase_or_terms:
            toks = [re.sub(r'[^a-z0-9]', '', t.lower()) for t in _WORD_TOKEN.findall(str(item))]
            toks = [t for t in toks if t]
            if toks:
                candidates.append(toks[:3])
                if len(toks[0]) >= 3 or any(ch.isdigit() for ch in toks[0]):
                    candidates.append([toks[0]])

    norms = [w['norm'] for w in words]
    for pat in candidates:
        plen = len(pat)
        for i in range(len(norms) - plen + 1):
            w_t = float(words[i]['start_s'])
            if w_t < min_s - 0.05:
                continue
            if max_s is not None and w_t > max_s + 0.25:
                continue
            if norms[i:i + plen] == pat or (plen == 1 and len(pat[0]) >= 5 and norms[i].startswith(pat[0][:5])):
                return _clamp(w_t, min_s, max_s)

    return _clamp(fallback_s, min_s, max_s)


def _clamp(val: float, lo: float, hi: float | None) -> float:
    val = max(float(lo), float(val))
    if hi is not None:
        val = min(float(hi), val)
    return round(val, 3)
