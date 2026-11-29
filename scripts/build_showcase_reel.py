"""Build a two-minute showcase of the eleven approved motion-graphics designs.

Every segment is rendered by the app's own engine (`motion_compositions` +
`motion_render`) from content that belongs to the template it is shown in, with the
real reference-extracted sound effects. Nothing here is a mock-up: this is the
product drawing the approved designs.

    python scripts/build_showcase_reel.py --out demos/showcase.mp4
"""
from __future__ import annotations

import argparse
import json
import subprocess
import re
import sys
import tempfile

import numpy as np
from fractions import Fraction
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

WIDTH, HEIGHT = 1280, 720
FPS = Fraction(24, 1)

# One documentary throughline so the reel reads as one film, not eleven stunts.
CASE = {
    'victim': 'MARCUS OKAFOR',
    'suspect': 'DANIEL REYES',
    'witness': 'HAYLEY BRENNAN',
    'dates': ['24 OCT', '29 OCT', '02 NOV', '09 NOV'],
}

SEGMENTS = [
    {
        'category': 'investigative_findings',
        'title': 'INVESTIGATIVE FINDINGS',
        'seconds': 12.0,
        'content': {
            'kicker': 'CHAPTER 3 · WHAT INVESTIGATORS SAID',
            'title': 'WHAT THE WITNESS SAW',
            'subkicker': 'CASE FILE · DOCUMENTED STATEMENTS',
            'findings': [
                {'text': 'VEHICLE SIGHTED', 'note': 'Witness account', 'status': 'POSSIBLE'},
                {'text': 'TIMELINE GAP', 'note': 'Eleven minutes', 'status': 'UNVERIFIED'},
                {'text': 'SECOND ACCOUNT', 'note': 'Contradicts first', 'status': 'RECORDED'},
            ],
        },
    },
    {
        'category': 'chronological_timeline',
        'title': 'CHRONOLOGICAL TIMELINE',
        'seconds': 12.0,
        'content': {
            'kicker': 'CASE CHRONOLOGY',
            'title': 'CHRONOLOGICAL SEQUENCE OF EVENTS',
            'date_span': '24 OCT — 09 NOV',
            'events': [
                {'date': '24 OCT', 'label': 'LAST CONFIRMED SIGHTING'},
                {'date': '29 OCT', 'label': 'REPORT FILED'},
                {'date': '02 NOV', 'label': 'SEARCH SUSPENDED'},
                {'date': '09 NOV', 'label': 'CASE REOPENED'},
            ],
        },
    },
    {
        'category': 'conflicting_accounts',
        'title': 'CONFLICTING ACCOUNTS',
        'seconds': 12.0,
        'content': {
            'kicker': 'CONFLICTING ACCOUNTS',
            'first_header': 'FIRST DOCUMENTED ACCOUNT',
            'second_header': 'CONTRASTING ACCOUNT',
            'first_speaker': CASE['witness'],
            'second_speaker': CASE['suspect'],
            'first_account': 'Said he never left the house that evening.',
            'second_account': 'Phone records place him four miles away at 21:40.',
            'first_quote': 'I did not drive anywhere that night',
            'highlights': ['never', 'did not'],
        },
    },
    {
        'category': 'legal_proceedings',
        'title': 'LEGAL PROCEEDINGS',
        'seconds': 12.0,
        'content': {
            'court': 'CROWN COURT',
            'proceeding': '02 NOV',
            'defendant': CASE['suspect'],
            'charges': ['OBSTRUCTION', 'FALSE STATEMENT'],
            'judge': 'REMANDED IN CUSTODY',
            'stamp': 'REMANDED',
            'source_note': 'TRANSCRIPT · DOCUMENTED PROCEEDING',
        },
    },
    {
        'category': 'evidence_analysis',
        'title': 'EVIDENCE ANALYSIS',
        'seconds': 12.0,
        'content': {
            'kicker': 'EVIDENCE ANALYSIS',
            'evidence': ['TOWER DUMP', 'VEHICLE TRACK', 'FINANCIAL LOG'],
            'connections': ['TOWER PING', 'BOAT RAMP', 'LAKEVIEW ROAD'],
            'source_label': 'SOURCE: DOCUMENTED CASE RECORD',
        },
    },
    {
        'category': 'case_turning_point',
        'title': 'CASE TURNING POINT',
        'seconds': 12.0,
        'content': {
            'question': 'WHAT CHANGED THE CASE?',
            'year': '09 NOV 2026',
            'pivot_date': 'BREAKTHROUGH',
            'elapsed': 'DOCUMENTED CASE TURNING POINT',
            'headline': 'ANALYST FINDS THE MISSING ELEVEN MINUTES',
            'status': 'CASE REOPENED',
        },
    },
    {
        'category': 'person_dossier',
        'title': 'PERSON DOSSIER',
        'seconds': 10.5,
        'content': {
            'subject': CASE['victim'],
            'subtitle': 'LAST SEEN 21:12',
            'file_code': 'CASE REF 4471',
            'badge': 'MISSING PERSON',
            'rows': [
                {'label': 'ROLE', 'value': 'KEY WITNESS'},
                {'label': 'LAST SEEN', 'value': '21:12 HAYLEY BRENNAN'},
                {'label': 'STATUS', 'value': 'UNDER INVESTIGATION'},
            ],
        },
    },
    {
        'category': 'audio_transcript',
        'title': 'AUDIO TRANSCRIPT',
        'seconds': 10.5,
        'content': {
            'header': 'DISPATCH CALL LOG',
            'timestamp': '18:04',
            'speaker': 'CALLER',
            'quote': 'He left the house about nine and never came back.',
        },
    },
    {
        'category': 'message_thread',
        'title': 'MESSAGE THREAD',
        'seconds': 10.5,
        'content': {
            'exhibit': 'EXHIBIT 12',
            'title_top': 'PHONE',
            'title_bottom': 'EXTRACTION',
            'thread_header': 'RECOVERED TEXT MESSAGES',
            'messages': [
                {'time': '9:12 PM', 'body': 'leaving now', 'side': 'out'},
                {'time': '9:19 PM', 'body': 'not answering', 'side': 'in'},
                {'time': '9:40 PM', 'body': 'call me', 'side': 'out'},
            ],
        },
    },
    {
        'category': 'location_distance',
        'title': 'LOCATION & DISTANCE',
        'seconds': 10.5,
        'content': {
            'corridor': 'LAKEVIEW ROAD',
            'miles': 4.2,
            'minutes': 26,
            'stops': [{'title': 'TOWER PING', 'sub': '21:40'},
                      {'title': 'SERVICE STATION', 'sub': '21:52'},
                      {'title': 'LAKEVIEW ROAD', 'sub': '22:06'}],
        },
    },
    {
        'category': 'financial_trail',
        'title': 'FINANCIAL TRAIL',
        'seconds': 10.5,
        'content': {
            'exhibit': 'EXHIBIT 7',
            'headline': 'ACCOUNT ACTIVITY',
            'total_value': 92449,
            'total_label': 'TOTAL MOVED',
            'nodes': [{'title': 'CASH WITHDRAWAL', 'amount': '$2,400'},
                      {'title': 'TRANSFER', 'amount': '$50,000'}],
            'finding': 'ELEVEN MINUTES',
        },
    },
]

SEGMENTS_BY_CATEGORY = {seg['category']: seg for seg in SEGMENTS}


# Content that proves the segment is showing this documentary and not demo placeholders.
_MUST_SHOW = {
    'person_dossier': ('MARCUS OKAFOR', 'CASE REF 4471', 'KEY WITNESS'),
    'audio_transcript': ('DISPATCH CALL LOG', 'He left the house'),
    'message_thread': ('EXHIBIT 12', 'leaving now'),
    'location_distance': ('TOWER PING', 'SERVICE STATION'),
    'financial_trail': ('CASH WITHDRAWAL', '$50,000'),
    'investigative_findings': ('WHAT THE WITNESS SAW',),
    'chronological_timeline': ('CHRONOLOGICAL SEQUENCE',),
    'conflicting_accounts': ('FIRST DOCUMENTED ACCOUNT',),
    'legal_proceedings': ('CROWN COURT',),
    'evidence_analysis': ('TOWER DUMP',),
    'case_turning_point': ('BREAKTHROUGH', '09 NOV 2026'),
}


# Text the kit substitutes when a nested key is wrong. Its presence means the film
# is showing shipped demo data instead of this documentary.
_DEMO_DEFAULTS = (
    'Incoming message.', 'Reply message.', 'HAROLD SUBJECT',
    'NAMED SUBJECT', 'STOP 1', 'STOP 2',
)


def _assert_segment_extracted(category: str) -> None:
    """Every cue must be a cue extracted from a reference video, never a synthesised one."""
    import motion_sfx as msfx
    import motion_compositions as mc
    sequence = mc.build_sequence_with_layout(category, SEGMENTS_BY_CATEGORY[category]['content'], 8.0)
    spec = {'template': category, 'start_s': 0.0, 'end_s': 8.0,
            'kit_item': sequence.meta.get('kit_item'), 'engine': sequence.meta.get('engine')}
    cues = msfx.plan_kit_sequence_sfx(spec, None, None, fps=24)
    synthetic = [c['file'] for c in cues if str(c['file']).startswith('sfxlib:')]
    if synthetic:
        raise SystemExit(f'{category}: {len(synthetic)} synthesised cue(s) remain '
                         f'({synthetic[:3]}); motion-graphics sound must come from the references')
    for c in cues:
        if not (Path('data/cinematic_sfx') / str(c['file'])).is_file():
            raise SystemExit(f'{category}: cue file missing: {c["file"]}')


def _assert_segment_audible(path: Path, ff: str, category: str) -> None:
    """A silent segment is a broken segment: the reference designs all carry sound."""
    work = Path(tempfile.mkdtemp(prefix='audible-'))
    wav = work / 'a.wav'
    subprocess.run([ff, '-v', 'error', '-y', '-i', str(path), '-ac', '1', '-ar', '8000',
                    '-c:a', 'pcm_s16le', str(wav)], check=True)
    import wave
    with wave.open(str(wav)) as w:
        raw = w.readframes(w.getnframes())
    import shutil
    shutil.rmtree(work, ignore_errors=True)
    if not raw:
        raise SystemExit(f'{category}: rendered with no audio track at all')
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    loud = np.count_nonzero(np.abs(samples) > 1e-4)
    if loud < 480:                      # less than 60 ms of sound over the whole segment
        raise SystemExit(f'{category}: rendered silent ({loud} audible samples)')


def _assert_content_used(category: str, content: dict, sequence) -> None:
    """Fail loudly if a template quietly dropped the content and drew demo defaults.

    The five kit-backed templates take their own field names; passing the wrong ones
    produced a film full of the kit's shipped demo text (`HAROLD SUBJECT`,
    `Incoming message.`). That is worse than a crash, because it renders fine.
    """
    if not _MUST_SHOW.get(category):
        return
    item = (sequence.meta or {}).get('kit_item') or {}
    payload = item.get('payload') or {}
    text = json.dumps({'title': sequence.title, 'payload': payload,
                       'elements': [e.text for e in sequence.elements]}, default=str)
    upper = text.upper()
    missing = [w for w in _MUST_SHOW[category] if w.upper() not in upper]
    leaked = [w for w in _DEMO_DEFAULTS if w.upper() in upper]
    if missing or leaked:
        raise SystemExit(
            f'{category}: the template did not use the supplied content '
            f'(missing {missing}, leaking demo defaults {leaked}). '
            f'Check the field names and nested keys this template reads.')


def _content_end(path: Path, ff: str) -> float:
    """Last moment the design is still drawing (ignores its fade-to-black tail).

    Measured on the *encoded* file, at a finer grid than the 10 fps above: the encoder
    adds a frame or two of black at each end, and at 10 fps those frames are skipped.
    """
    work = Path(tempfile.mkdtemp(prefix='content-'))
    subprocess.run([ff, '-v', 'error', '-y', '-i', str(path), '-vf',
                    'fps=24,scale=160:-1,format=gray', str(work / '%05d.png')], check=True)
    from PIL import Image
    last = 0
    for i, frame in enumerate(sorted(work.glob('*.png'))):
        if np.asarray(Image.open(frame), dtype=np.float32).std() / 255.0 > 0.010:
            last = i
    import shutil
    shutil.rmtree(work, ignore_errors=True)
    return (last + 1) / 24.0


def _lufs(path: Path, ff: str) -> float | None:
    """Integrated loudness of a file, or None if it cannot be measured."""
    r = subprocess.run([ff, '-hide_banner', '-nostats', '-i', str(path), '-af',
                        'loudnorm=print_format=json', '-f', 'null', '-'],
                       capture_output=True, text=True)
    m = re.search(r'"input_i"\s*:\s*"([-\d.]+)"', r.stderr)
    try:
        return float(m.group(1)) if m else None
    except ValueError:
        return None


def _probe(path: Path, ff: str) -> float:
    import av
    with av.open(str(path)) as media:
        return float(media.duration or 0) / 1_000_000


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(BASE / 'demos' / 'showcase_2min.mp4'))
    ap.add_argument('--width', type=int, default=WIDTH)
    ap.add_argument('--height', type=int, default=HEIGHT)
    ap.add_argument('--target-s', type=float, default=120.0)
    ap.add_argument('--target-lufs', type=float, default=-30.0,
                    help='common loudness for every segment (matches the reference range)')
    args = ap.parse_args()

    import imageio_ffmpeg
    import motion_compositions as mc
    import motion_render as mr

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    planned = sum(s['seconds'] for s in SEGMENTS)
    # Fit the requested length exactly, in proportion, rather than hunting by hand.
    scale = args.target_s / planned
    work = Path(tempfile.mkdtemp(prefix='showcase-'))
    pieces: list[Path] = []

    for index, segment in enumerate(SEGMENTS, 1):
        seconds = round(segment['seconds'] * scale, 3)
        sequence = mc.build_sequence_with_layout(segment['category'], segment['content'], seconds)
        _assert_content_used(segment['category'], segment['content'], sequence)
        _assert_segment_extracted(segment['category'])
        target = work / f'{index:02d}_{segment["category"]}.mp4'
        print(f'  [{index:02d}/{len(SEGMENTS)}] {segment["title"]:26} {seconds:5.2f}s ... ', end='', flush=True)
        # Hand the renderer the same description the editor hands it. The kit-backed
        # templates mix their audio from `kit_cues`; with a bare `{'sfx_enabled': True}`
        # spec they fall through to the element-role path and render silent.
        spec = {
            'template': segment['category'],
            'start_s': 0.0,
            # Without `end_s` the kit falls back to a 0.8 s default, so it mixes a
            # 6.5 s audio track and `-shortest` truncates the video to match.
            'end_s': seconds,
            'engine': sequence.meta.get('engine'),
            'kit_item': sequence.meta.get('kit_item'),
            'kit_cues': sequence.meta.get('kit_cues'),
            'layout': sequence.meta.get('layout'),
            'sfx_enabled': True,
            'sfx_gain_db': 0.0,
        }
        mr.preview_video(sequence, {}, FPS, args.width, args.height, target,
                         seq_spec=spec,
                         global_sfx={'enabled': True, 'global_gain_db': -14.0, 'speech_aware': True})
        _assert_segment_audible(target, ff, segment['category'])
        actual = _probe(target, ff)
        # Each design fades to black at its end. Left alone, the concat shows a black
        # flash between segments, so trim back to the last frame that still draws.
        hold = _content_end(target, ff)
        trimmed = work / f'trim_{index:02d}.mp4'
        subprocess.run([ff, '-hide_banner', '-loglevel', 'error', '-y', '-i', str(target),
                        '-t', f'{min(hold + 0.10, actual):.3f}',
                        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18',
                        '-pix_fmt', 'yuv420p', '-r', '24', '-threads', '2',
                        '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', str(trimmed)], check=True)
        # Level each design to one common loudness with a plain gain — no compression,
        # so nothing about the design's dynamics or timing changes. The eleven approved
        # designs sit between -35 and -25 LUFS, so a reel cut straight from them would
        # swing audibly; this is a delivery decision on the new film only.
        measured = _lufs(trimmed, ff)
        level = trimmed
        if measured is not None:
            gain = args.target_lufs - measured
            gain = max(-18.0, min(18.0, gain))
            if abs(gain) >= 0.1:
                level = work / f'level_{index:02d}.mp4'
                subprocess.run([ff, '-hide_banner', '-loglevel', 'error', '-y', '-i', str(trimmed),
                                '-af', f'volume={gain:.2f}dB', '-c:v', 'copy',
                                '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', str(level)], check=True)
        keep = _probe(level, ff)
        print(f'wrote {actual:5.2f}s, kept {keep:5.2f}s, {args.target_lufs:.0f} LUFS')
        pieces.append(level)

    # Join with a short crossfade. A hard cut between two designs reads as a glitch,
    # and it exposes any black frame left at a segment end.
    FADE = 0.30
    cmd = [ff, '-hide_banner', '-loglevel', 'error', '-y']
    for piece in pieces:
        cmd += ['-i', str(piece)]
    filters, video_label, audio_label = [], '0:v', '0:a'
    elapsed = _probe(pieces[0], ff)
    for i in range(1, len(pieces)):
        out_v, out_a = f'v{i}', f'a{i}'
        offset = max(0.0, elapsed - FADE)
        filters.append(f'[{video_label}][{i}:v]xfade=transition=fade:duration={FADE}:'
                       f'offset={offset:.3f}[{out_v}]')
        filters.append(f'[{audio_label}][{i}:a]acrossfade=d={FADE}[{out_a}]')
        elapsed = offset + _probe(pieces[i], ff)
        video_label, audio_label = out_v, out_a
    cmd += ['-filter_complex', ';'.join(filters),
             '-map', f'[{video_label}]', '-map', f'[{audio_label}]',
             '-c:v', 'libx264', '-preset', 'medium', '-crf', '19',
             '-pix_fmt', 'yuv420p', '-r', '24', '-threads', '2',
             '-c:a', 'aac', '-b:a', '192k', '-ar', '48000',
             '-movflags', '+faststart', str(out)]
    subprocess.run(cmd, check=True)

    total = _probe(out, ff)
    print(f'\n{out}  {args.width}x{args.height}  {total:.2f}s  {out.stat().st_size/1e6:.1f} MB')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
