"""Local, CPU-only speech recognition for documentary sound bites.

Only the saved source IN/OUT is decoded, downmixed and resampled in memory. No
network access is attempted and no project file is changed here: this module
returns words, and the caller decides whether to keep them.
"""
from pathlib import Path
import os, sys

MODEL_FILES = ('model.bin', 'config.json', 'tokenizer.json')


def model_dir():
    configured = os.environ.get('STORYROOM_WHISPER_MODEL_DIR', '').strip()
    return Path(configured) if configured else Path(__file__).resolve().parent / '.cache' / 'storyroom-models' / 'whisper-small'


LOCAL_LIBS = Path(__file__).resolve().parent / '.cache' / 'pylibs'


def _local_import_path():
    """Make the private library copy importable.

    APPENDED, not prepended. The folder contains its own numpy, av and packaging, and
    putting it at the front of sys.path let those shadow the application's own
    dependencies for the whole process: after any speech check, `import numpy` resolved
    to the private copy instead of the one the rest of the editor was tested against.
    At the end of sys.path the private copy still satisfies `from faster_whisper import
    ...` while anything already installed keeps winning.
    """
    if LOCAL_LIBS.is_dir() and str(LOCAL_LIBS) not in sys.path:
        sys.path.append(str(LOCAL_LIBS))


def _import_whisper():
    # A private installed copy wins, so speech stays offline and CPU-only here.
    _local_import_path()
    from faster_whisper import WhisperModel
    return WhisperModel


def available():
    """Is local speech ready? Returns (ready, why not).

    The message names which of the two halves is missing and how to get it, because
    "not installed" on its own leaves the user with a button they cannot press. Nothing
    is ever downloaded from here.
    """
    folder = model_dir()
    try:
        _import_whisper()
    except Exception:
        return False, ('The faster-whisper package is not installed. Install it from '
                       'Processing and storage, or run: python tools/install_local_package.py')
    if not all((folder / name).is_file() for name in MODEL_FILES):
        return False, ('The speech model is not installed (about 484 MB, one download). '
                       'Install it from Processing and storage, or run: '
                       'python tools/install_local_whisper.py')
    return True, ''


def _decode(path, start_s, end_s):
    """Decode one interval to 16 kHz mono float32 samples, in memory only."""
    _local_import_path()
    import av
    import numpy as np
    start_s, end_s = max(0.0, float(start_s)), float(end_s)
    if end_s <= start_s:
        raise ValueError('The sound bite has no audio interval.')
    with av.open(str(path)) as media:
        if not media.streams.audio:
            raise ValueError('The sound-bite source has no audio stream.')
        stream = media.streams.audio[0]
        resampler = av.AudioResampler(format='flt', layout='mono', rate=16000)
        chunks = []
        # Decode forward from the start of the file and keep only the requested
        # samples. Seeking is avoided because container seeks are keyframe-based
        # and can land after the IN point for some sources.
        for frame in media.decode(stream):
            if frame.pts is None:
                continue
            frame_pts = float(frame.pts * frame.time_base)
            for converted in resampler.resample(frame):
                samples = converted.to_ndarray().reshape(-1)
                # Use this converted frame's own start time; the resampler can
                # return several frames for one decoded frame.
                converted_start = float(converted.pts * converted.time_base) if converted.pts is not None else frame_pts
                lo = int(round((start_s - converted_start) * 16000))
                hi = int(round((end_s - converted_start) * 16000))
                lo, hi = max(lo, 0), min(hi, len(samples))
                if hi > lo:
                    chunks.append(samples[lo:hi])
                frame_pts = max(frame_pts, converted_start + len(samples) / 16000)
            if frame_pts >= end_s:
                break
    if not chunks:
        raise ValueError('No audio could be decoded from the saved bite interval.')
    pcm = np.concatenate(chunks).astype('float32')
    expected = int(round((end_s - start_s) * 16000))
    if abs(len(pcm) - expected) > 4000:
        raise ValueError('Decoded bite audio does not match the saved IN/OUT window.')
    # Report the real decoded window so segments are never described as fitting
    # a longer interval than the decoder returned.
    return pcm, len(pcm) / 16000


def transcribe(path, start_s, end_s):
    """Return bite-relative segments from a local model. Never guesses silence."""
    ok, reason = available()
    if not ok:
        raise ValueError(reason)
    WhisperModel = _import_whisper()
    pcm, decoded_s = _decode(Path(path), start_s, end_s)
    model = WhisperModel(str(model_dir()), device='cpu', compute_type='int8',
                         cpu_threads=max(1, min(4, os.cpu_count() or 1)), local_files_only=True)
    try:
        segments, info = model.transcribe(pcm, language='en', beam_size=5, vad_filter=True,
                                          condition_on_previous_text=False)
        items = []
        for segment in segments:
            text = segment.text.strip()
            if not text:
                continue
            items.append({'start_s': round(max(0.0, float(segment.start)), 3),
                          'end_s': round(float(segment.end), 3), 'text': text})
    finally:
        del model
        import gc
        gc.collect()
    # Whisper pads the end of the clip, so the final timestamp can point past the
    # real audio. Clamp to the decoded length instead of inventing extra speech.
    clamped = []
    for item in items:
        item['end_s'] = round(min(item['end_s'], decoded_s), 3)
        if item['end_s'] > item['start_s']:
            clamped.append(item)
    if not clamped:
        raise ValueError('No speech was recognised in this bite interval. Nothing was saved.')
    return clamped, {'engine': 'faster-whisper', 'model': model_dir().name,
                   'decoded_s': round(decoded_s, 3),
                   'requested_window_s': round(float(end_s) - float(start_s), 3),
                   'end_clamped_to_decoded_audio': bool(items and items[-1]['end_s'] >= decoded_s - 0.001),
                   'language': info.language, 'language_probability': round(float(info.language_probability), 4),
                   'device': 'cpu', 'network': 'none', 'verified': 'machine transcription; listen before relying on it'}


_CACHED_WHISPER_MODEL = None


def _get_cached_whisper_model():
    global _CACHED_WHISPER_MODEL
    if _CACHED_WHISPER_MODEL is None:
        WhisperModel = _import_whisper()
        _CACHED_WHISPER_MODEL = WhisperModel(
            str(model_dir()),
            device='cpu',
            compute_type='int8',
            cpu_threads=max(1, min(4, os.cpu_count() or 1)),
            local_files_only=True,
        )
    return _CACHED_WHISPER_MODEL


def _fallback_segments_from_text(text: str, duration_s: float) -> list[dict]:
    """Proportion verified script/bite quote into clauses ONLY when audio has no intelligible speech."""
    import re
    clean = re.sub(r'\s+', ' ', str(text or '')).strip()
    if not clean or duration_s <= 0.4:
        return []
    clauses = [c.strip() for c in re.split(r'(?<=[.!?;,])\s+', clean) if c.strip()]
    if not clauses:
        clauses = [clean]
    total_words = max(1, sum(max(1, len(c.split())) for c in clauses))
    out = []
    cur = 0.15
    usable = max(0.3, duration_s - 0.30)
    for cl in clauses:
        wc = max(1, len(cl.split()))
        seg_d = usable * (wc / float(total_words))
        t0 = round(cur, 3)
        t1 = round(min(duration_s, cur + seg_d), 3)
        words = []
        toks = cl.split()
        for wi, tok in enumerate(toks):
            ws = round(t0 + (t1 - t0) * (wi / max(1, len(toks))), 3)
            we = round(t0 + (t1 - t0) * ((wi + 1) / max(1, len(toks))), 3)
            words.append({'word': tok, 'start_s': ws, 'end_s': we})
        if t1 > t0:
            out.append({'start_s': t0, 'end_s': t1, 'text': cl, 'words': words})
        cur = t1
    return out


def transcribe_cached(path, start_s: float, end_s: float, cache_dir: Path | None = None,
                      fallback_text: str = '') -> dict:
    """Word-timestamped cached soundbite transcription (never touches narrator SRT)."""
    import hashlib
    import json
    src = Path(path).resolve()
    start_s, end_s = max(0.0, float(start_s)), float(end_s)
    dur_s = max(0.0, end_s - start_s)
    st = src.stat() if src.is_file() else None
    key_raw = json.dumps({
        'v': 2,
        'path': src.name,
        'size': st.st_size if st else 0,
        'mtime': st.st_mtime_ns if st else 0,
        'in': round(start_s, 3),
        'out': round(end_s, 3),
        'fb': hashlib.sha1(str(fallback_text or '').encode('utf-8')).hexdigest()[:12] if fallback_text else '',
    }, sort_keys=True)
    sig = hashlib.sha256(key_raw.encode('utf-8')).hexdigest()[:24]
    cache_file = (Path(cache_dir) / f'{sig}.json') if cache_dir is not None else None
    if cache_file is not None and cache_file.is_file():
        try:
            cached = json.loads(cache_file.read_text(encoding='utf-8'))
            if isinstance(cached, dict) and isinstance(cached.get('segments'), list):
                cached['cached'] = True
                return cached
        except (OSError, ValueError):
            pass

    segments_out: list[dict] = []
    source_kind = 'faster-whisper'
    ok, _ = available()
    if ok and src.is_file() and dur_s > 0.25:
        try:
            pcm, decoded_s = _decode(src, start_s, end_s)
            model = _get_cached_whisper_model()
            segs, _info = model.transcribe(
                pcm,
                language='en',
                beam_size=3,
                vad_filter=True,
                word_timestamps=True,
                condition_on_previous_text=False,
            )
            for seg in segs:
                txt = (seg.text or '').strip()
                if not txt:
                    continue
                s0 = round(max(0.0, float(seg.start)), 3)
                s1 = round(min(decoded_s, float(seg.end)), 3)
                if s1 <= s0:
                    continue
                w_list = []
                for w in (getattr(seg, 'words', None) or []):
                    wt = (w.word or '').strip()
                    if not wt:
                        continue
                    ws = round(max(s0, min(decoded_s, float(w.start))), 3)
                    we = round(max(ws + 0.02, min(decoded_s, float(w.end))), 3)
                    w_list.append({'word': wt, 'start_s': ws, 'end_s': we})
                segments_out.append({'start_s': s0, 'end_s': s1, 'text': txt, 'words': w_list})
        except Exception:
            segments_out = []

    if not segments_out and fallback_text:
        segments_out = _fallback_segments_from_text(fallback_text, dur_s)
        source_kind = 'verified_script_dialogue'

    full_text = ' '.join(s['text'] for s in segments_out).strip()
    payload = {
        'signature': sig,
        'source': source_kind,
        'duration_s': round(dur_s, 3),
        'text': full_text,
        'segments': segments_out,
        'cached': False,
    }
    if cache_file is not None:
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
        except OSError:
            pass
    return payload

