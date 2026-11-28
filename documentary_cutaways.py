"""Reviewed & Intelligent Automatic Picture-Only Cutaways inside Documentary Soundbites.

Cutaway timestamps are FILM/MASTER clock positions, never narrator-clock pauses.
Nothing here changes documentary_plan.json, the narration, narrator SRT, or soundbite audio:
  - Soundbite speech is locally transcribed with word timestamps and cached per interval.
  - Verified project photographs (People tab & case assets) and verified video subclips
    are matched to concrete spoken statements (`Speaker -> Cutaway -> Speaker`).
  - Soundbite audio remains 100% continuous and uninterrupted; cutaway video audio is muted.
  - Scripted or locked cutaways always take priority; unverified matches are never forced.
"""
from __future__ import annotations

import copy
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re

_TIME = re.compile(r'^\d{1,3}:\d{2}:\d{2}[,.]\d{3}$')
_ID = re.compile(r'^CUTAWAY-\d{3,5}$', re.I)

PHOTO_MOVES = ('auto', 'zoom_in', 'zoom_out', 'pan_right', 'pan_left', 'none')
CUTAWAY_TRANSITIONS = ('cut', 'fadefast', 'dissolve')

_GRIEF_SENSITIVE_RE = re.compile(
    r"\b(?:sob(?:bing|bed)?|weep(?:ing)?|broke\s+down|in\s+tears|crying|"
    r"miss\s+(?:him|her|them)\s+every\s+day|my\s+baby\s+is\s+gone|forgive\s+(?:him|her)|"
    r"rest\s+in\s+peace|unimaginable\s+pain)\b",
    re.I,
)

_VISUAL_CONCRETE_CUES = re.compile(
    r"\b(?:house|home|apartment|street|road|highway|milepost|bridge|parking|lot|warehouse|harbor|dock|pier|"
    r"car|truck|sedan|suv|van|vehicle|license|plate|camera|footage|surveillance|cctv|video|doorbell|"
    r"phone|text|message|call|911|dispatch|record|ledger|document|report|warrant|autopsy|court|hearing|judge|"
    r"gun|weapon|knife|casing|blood|dna|jacket|hoodie|bag|evidence|photo|picture|"
    r"detective|officer|deputy|sheriff|chief|agent|witness|neighbor|mother|father|sister|brother)\b",
    re.I,
)

_STOP_WORDS = frozenset(
    "the a an and or but if then so as at by for from in into of on onto out over to up with "
    "was were is are be been being have has had do does did will would should could can may might "
    "i we you he she it they me us him her them my our your his their this that these those there here "
    "what when where who whom which why how not no yes just very really about after before during "
    "said says told tell going went got get know knew think thought see saw look looked".split()
)


def default_settings(project: dict | None = None) -> dict:
    raw = (project or {}).get('cutaway_settings')
    if not isinstance(raw, dict):
        raw = {}
    return {
        'auto_enabled': bool(raw.get('auto_enabled', True)),
        'auto_approve': bool(raw.get('auto_approve', True)),
        'prefer_variety': bool(raw.get('prefer_variety', True)),
        'default_transition': raw.get('default_transition') if raw.get('default_transition') in CUTAWAY_TRANSITIONS else 'cut',
        'photo_motion': raw.get('photo_motion') if raw.get('photo_motion') in PHOTO_MOVES else 'auto',
    }


def millis(value, name):
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, float) and value >= 0:
        return int(round(value))
    value = str(value or '').strip()
    if re.fullmatch(r'\d+', value):
        return int(value)
    if not _TIME.fullmatch(value):
        raise ValueError(f'{name}: use HH:MM:SS.mmm on the finished-film clock.')
    hours, minutes, second = value.replace(',', '.').split(':')
    sec, ms = second.split('.')
    if int(minutes) > 59 or int(sec) > 59:
        raise ValueError(f'{name}: minute and second must be below 60.')
    return (int(hours) * 3600 + int(minutes) * 60 + int(sec)) * 1000 + int(ms)


def format_ms(ms: int | float | None) -> str:
    if ms is None:
        return 'N/A'
    total = max(0, int(round(float(ms))))
    h, rem = divmod(total, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, f = divmod(rem, 1000)
    return f'{h:02d}:{m:02d}:{s:02d}.{f:03d}'


def parse(payload):
    """Accept a JSON handoff or a Markdown table with the documented headings."""
    if isinstance(payload, str):
        source = payload.strip()
        if not source:
            return []
        if source.startswith('{') or source.startswith('['):
            try:
                payload = json.loads(source)
            except ValueError as err:
                raise ValueError('Cutaway JSON cannot be read.') from err
        else:
            lines = [line for line in source.splitlines() if line.strip().startswith('|')]
            if len(lines) < 3:
                raise ValueError('Upload CUTAWAY JSON or a Markdown table with the cutaway headings.')
            clean = lambda line: [x.strip() for x in line.strip().strip('|').split('|')]
            header = [re.sub(r'[^a-z0-9]+', '_', x.lower()).strip('_') for x in clean(lines[0])]
            aliases = {
                'cutaway_id': 'id', 'id': 'id',
                'soundbite_beat': 'soundbite_beat', 'anchor_beat': 'soundbite_beat',
                'film_in': 'timeline_in', 'film_out': 'timeline_out',
                'picture_file': 'picture_source', 'picture_source': 'picture_source',
                'picture_in': 'source_in', 'picture_out': 'source_out',
                'reviewed': 'approved', 'approved': 'approved',
                'claim': 'reason', 'reason': 'reason',
                'speaker_file': 'speaker_source', 'speaker_source': 'speaker_source',
            }
            if any(k not in aliases for k in header):
                raise ValueError('Cutaway table headings must use ID, Soundbite Beat, Film IN, Film OUT, Picture File, Picture IN, Picture OUT, Approved, Reason.')
            data = []
            for line in lines[1:]:
                cells = clean(line)
                if all(re.fullmatch(r'[-: ]+', x) for x in cells):
                    continue
                if len(cells) != len(header):
                    raise ValueError('A cutaway Markdown row has the wrong number of columns.')
                data.append({aliases[h]: x for h, x in zip(header, cells)})
            payload = data
    if isinstance(payload, dict):
        if payload.get('version') not in (None, 1):
            raise ValueError('Unsupported cutaway ledger version.')
        payload = payload.get('cutaways', [])
    if not isinstance(payload, list) or len(payload) > 300:
        raise ValueError('The cutaway ledger must contain a list of up to 300 rows.')

    results = []
    ids = set()
    for raw in payload:
        if not isinstance(raw, dict):
            raise ValueError('Each cutaway row must be an object.')
        id_ = str(raw.get('id') or '').strip().upper()
        if not _ID.fullmatch(id_) or id_ in ids:
            raise ValueError(f'Invalid or repeated cutaway ID: {id_}')
        ids.add(id_)
        approved = raw.get('approved', False)
        if isinstance(approved, str):
            approved = approved.strip().lower() in ('yes', 'true', 'approved', '1')
        t0 = millis(raw.get('timeline_in_ms', raw.get('timeline_in')), f'{id_} Film IN')
        t1 = millis(raw.get('timeline_out_ms', raw.get('timeline_out')), f'{id_} Film OUT')
        if t1 <= t0:
            raise ValueError(f'{id_}: Film OUT must follow Film IN.')
        photo = str(raw.get('picture_source') or '').strip()
        if not photo or photo != Path(photo).name or '/' in photo or '\\' in photo:
            raise ValueError(f'{id_}: picture filename must be an uploaded source basename.')
        raw_in = raw.get('source_in_ms', raw.get('source_in'))
        raw_out = raw.get('source_out_ms', raw.get('source_out'))
        s0 = None if raw_in in (None, '', 'N/A', 'n/a', '—', '-') else millis(raw_in, f'{id_} Picture IN')
        s1 = None if raw_out in (None, '', 'N/A', 'n/a', '—', '-') else millis(raw_out, f'{id_} Picture OUT')
        if (s0 is None) != (s1 is None) or (s0 is not None and s1 <= s0):
            raise ValueError(f'{id_}: provide both valid source IN and OUT, or neither for a photograph.')
        beat = str(raw.get('soundbite_beat') or '').strip().removeprefix('Beat ').strip()
        if not re.fullmatch(r'\d{1,4}', beat):
            raise ValueError(f'{id_}: name the original soundbite Beat number.')

        tr_in = str(raw.get('transition_in') or 'cut').strip().lower()
        if tr_in not in CUTAWAY_TRANSITIONS:
            tr_in = 'cut'
        tr_out = str(raw.get('transition_out') or tr_in).strip().lower()
        if tr_out not in CUTAWAY_TRANSITIONS:
            tr_out = tr_in
        pm = str(raw.get('photo_motion') or 'auto').strip().lower()
        if pm not in PHOTO_MOVES:
            pm = 'auto'
        origin = str(raw.get('origin') or 'script').strip().lower()
        if origin not in ('script', 'manual', 'auto'):
            origin = 'script'

        row_out = {
            'id': id_,
            'soundbite_beat': beat.zfill(3),
            'timeline_in_ms': t0,
            'timeline_out_ms': t1,
            'picture_source': photo,
            'source_in_ms': s0,
            'source_out_ms': s1,
            'approved': bool(approved),
            'reason': str(raw.get('reason') or '')[:1200],
            'speaker_source': str(raw.get('speaker_source') or '')[:128],
            'approved_script_sha256': str(raw.get('approved_script_sha256') or '')[:64],
            'approved_picture_revision': str(raw.get('approved_picture_revision') or '')[:128],
        }
        # Preserve optional intelligent cutaway fields cleanly
        if raw.get('spoken_statement'):
            row_out['spoken_statement'] = str(raw['spoken_statement'])[:600]
        if raw.get('editorial_reason'):
            row_out['editorial_reason'] = str(raw['editorial_reason'])[:600]
        if raw.get('source_reference'):
            row_out['source_reference'] = str(raw['source_reference'])[:240]
        if raw.get('bite_id'):
            row_out['bite_id'] = str(raw['bite_id'])[:64]
        if tr_in != 'cut' or 'transition_in' in raw:
            row_out['transition_in'] = tr_in
        if tr_out != 'cut' or 'transition_out' in raw:
            row_out['transition_out'] = tr_out
        if pm != 'auto' or 'photo_motion' in raw:
            row_out['photo_motion'] = pm
        if 'locked' in raw:
            row_out['locked'] = bool(raw.get('locked'))
        if 'origin' in raw or origin != 'script':
            row_out['origin'] = origin
        if 'confidence' in raw and raw.get('confidence') is not None:
            try:
                row_out['confidence'] = round(float(raw['confidence']), 3)
            except (TypeError, ValueError):
                pass
        results.append(row_out)

    results.sort(key=lambda x: (x['timeline_in_ms'], x['timeline_out_ms'], x['id']))
    return results


def _nearest(ms, fps):
    return int(Fraction(ms, 1000) * fps + Fraction(1, 2))


def _name(asset):
    return asset.get('original_name') or asset.get('name')


def _annotate_soundbite_beats(project: dict, spans: list[dict]) -> list[dict]:
    """Attach canonical 3-digit soundbite Beat labels (falling back to 1-based soundbite index)."""
    beats = {
        s.get('id'): str((s.get('plan_row') or {}).get('script_beat') or '')
        for s in project.get('scenes') or []
    }
    annotated = []
    sb_counter = 0
    for s in spans:
        clone = dict(s)
        if s.get('kind') == 'sound_bite':
            sb_counter += 1
            labels = [beats.get(x, '') for x in s.get('scene_ids') or []]
            explicit_beat = next((x for x in labels if re.fullmatch(r'\d+', x)), None)
            clone['soundbite_beat'] = explicit_beat if explicit_beat is not None else str(sb_counter)
        annotated.append(clone)
    return annotated


def validated(project, root, base_spans, fps):
    """Bind approved entries to uploaded assets and source audio slots; fail closed."""
    data = project.get('documentary_cutaways') or []
    entries = parse(data)
    assets = project.get('assets') or []
    bind = []
    previous_end = -1
    for row in entries:
        if not row['approved']:
            continue
        label = row['id']
        start = _nearest(row['timeline_in_ms'], fps)
        end = _nearest(row['timeline_out_ms'], fps)
        if start < previous_end:
            raise ValueError(f'{label}: overlaps another approved cutaway.')
        previous_end = end
        if end <= start:
            raise ValueError(f'{label}: shorter than one output frame.')
        bites = [s for s in base_spans if s['kind'] == 'sound_bite' and s['output_start_frame'] <= start and end <= s['output_end_frame']]
        if len(bites) != 1:
            raise ValueError(f'{label}: must fit inside one uninterrupted original soundbite; check film clock.')
        parent = bites[0]
        if row.get('speaker_source') and row['speaker_source'] != parent['source']:
            raise ValueError(f'{label}: expected speaker source {row["speaker_source"]} but this Beat plays {parent["source"]}.')
        if row.get('approved_script_sha256'):
            current = hashlib.sha256(((project.get('production_script') or {}).get('text') or '').encode()).hexdigest()
            if row['approved_script_sha256'] != current:
                raise ValueError(f'{label}: the production script changed after cutaway approval; review again.')
        beat = str(parent.get('soundbite_beat') or '').zfill(3)
        if beat != row['soundbite_beat']:
            raise ValueError(f'{label}: film time does not belong to soundbite Beat {row["soundbite_beat"]} (found {beat or "unknown"}).')
        matching = [a for a in assets if _name(a) == row['picture_source']]
        if len(matching) != 1:
            raise ValueError(f'{label}: source {row["picture_source"]} is missing or ambiguous.')
        asset = matching[0]
        root = Path(root).resolve()
        src = (root / str(asset.get('path') or '')).resolve()
        if row.get('approved_picture_revision') and row['approved_picture_revision'] != str(asset.get('revision') or ''):
            raise ValueError(f'{label}: cutaway picture was replaced after approval; review the new file.')
        home = root / ('assets' if asset.get('kind') == 'image' else 'sources')
        if asset.get('kind') not in ('image', 'video') or not (src.is_relative_to(home) or src.is_relative_to(root / 'sources')) or not src.is_file():
            raise ValueError(f'{label}: only a genuinely uploaded picture file can be a cutaway.')
        if asset.get('kind') == 'image':
            if row['source_in_ms'] is not None:
                raise ValueError(f'{label}: photographs use Picture IN/OUT N/A.')
            source_fps = fps
            first = 0
            mode = 'none'
        else:
            if row['source_in_ms'] is None:
                raise ValueError(f'{label}: videos require picture-local IN and OUT.')
            if row['source_out_ms'] > float(asset.get('duration') or 0) * 1000 + 1:
                raise ValueError(f'{label}: cutaway exceeds {row["picture_source"]} runtime.')
            from strict_cuts import source_rate
            source_fps = Fraction(source_rate(src))
            first = _nearest(row['source_in_ms'], source_fps)
            n_source = _nearest(row['source_out_ms'], source_fps) - first
            desired = Fraction(end - start, 1) / fps
            original = Fraction(n_source, 1) / source_fps
            if abs(desired - original) > Fraction(1, fps) + Fraction(1, source_fps):
                raise ValueError(f'{label}: picture range is {float(original):.3f}s but film window is {float(desired):.3f}s; correct IN/OUT.')
            mode = 'none' if source_fps == fps else 'conform'
            if source_fps == fps and n_source != end - start:
                raise ValueError(f'{label}: video window contains {n_source} frames but film needs {end - start}; align the cut.')
        bind.append(dict(
            row,
            asset_id=asset['id'],
            kind=asset['kind'],
            output_start_frame=start,
            output_end_frame=end,
            source_start_frame=first,
            source_fps=str(source_fps),
            frame_conversion=mode,
        ))
    return bind


def _photo_camera_for_cutaway(row: dict, index: int) -> dict | None:
    """Restrained documentary camera motion for photograph cutaways (keeps faces/evidence centred)."""
    pm = str(row.get('photo_motion') or 'auto').strip().lower()
    if pm == 'none':
        return None
    import cinematic
    if pm == 'auto':
        cycle = ('zoom_in', 'zoom_out', 'pan_right', 'pan_left')
        pm = cycle[index % len(cycle)]
    move_map = {
        'zoom_in': ('zoom_in', (0.5, 0.44)),
        'zoom_out': ('zoom_out', (0.5, 0.44)),
        'pan_right': ('pan_right', (0.5, 0.46)),
        'pan_left': ('pan_left', (0.5, 0.46)),
    }
    direction, focus = move_map.get(pm, ('zoom_in', (0.5, 0.44)))
    cam = cinematic.normalise(cinematic.preset(direction, intensity='subtle', focus=focus, base_zoom=100))
    cam['origin'] = 'auto'
    return cam


def split_spans(project, root, spans, fps):
    """Change PICTURE spans only; keep the master clock and all audio Beat ranges."""
    annotated = _annotate_soundbite_beats(project, spans)
    approved = validated(project, root, annotated, fps)
    if not approved:
        return spans, []
    out = []
    photo_idx = 0
    for span in annotated:
        start, end = span['output_start_frame'], span['output_end_frame']
        rows = [r for r in approved if start <= r['output_start_frame'] < end]
        if not rows:
            out.append(span)
            continue
        cursor = start
        for row in rows:
            if cursor < row['output_start_frame']:
                out.append(_original_piece(span, cursor, row['output_start_frame'], fps))
            count = row['output_end_frame'] - row['output_start_frame']
            cam = None
            if row['kind'] == 'image' and row.get('origin') in ('auto', 'manual'):
                cam = _photo_camera_for_cutaway(row, photo_idx)
                photo_idx += 1
            extra = {
                **span,
                'asset_id': row['asset_id'],
                'source': row['picture_source'],
                'kind': 'cutaway',
                'cutaway_id': row['id'],
                'cutaway_transition_in': row.get('transition_in', 'cut'),
                'cutaway_transition_out': row.get('transition_out', 'cut'),
                'source_start_frame': row['source_start_frame'],
                'source_end_frame': row['source_start_frame'] + (
                    count if row['kind'] == 'image' else
                    _nearest(round(count * 1000 / float(fps)), Fraction(row['source_fps']))
                ),
                'source_rate_fps': row['source_fps'],
                'source_fps': row['source_fps'],
                'frame_conversion': row['frame_conversion'],
                'camera': cam,
                'picture_scale': 100,
                'output_start_frame': row['output_start_frame'],
                'output_end_frame': row['output_end_frame'],
                'source_frame_count': count,
                'output_frame_count': count,
                'frame_difference': 0,
                'timeline_in_ms': round(row['output_start_frame'] * 1000 / float(fps)),
                'timeline_out_ms': round(row['output_end_frame'] * 1000 / float(fps)),
            }
            out.append(extra)
            cursor = row['output_end_frame']
        if cursor < end:
            out.append(_original_piece(span, cursor, end, fps))
    if sum(x['source_frame_count'] for x in out) != sum(x['source_frame_count'] for x in spans):
        raise ValueError('Cutaway picture would change the documentary frame count.')
    return out, approved


def _original_piece(span, start, end, fps):
    x = dict(span)
    src_fps = Fraction(str(span.get('source_rate_fps') or span['source_fps']))
    source_offset = _nearest(round((start - span['output_start_frame']) * 1000 / float(fps)), src_fps)
    x['source_start_frame'] = span['source_start_frame'] + source_offset
    x['source_end_frame'] = x['source_start_frame'] + _nearest(round((end - start) * 1000 / float(fps)), src_fps)
    x.update(
        output_start_frame=start,
        output_end_frame=end,
        source_frame_count=end - start,
        output_frame_count=end - start,
        timeline_in_ms=round(start * 1000 / float(fps)),
        timeline_out_ms=round(end * 1000 / float(fps)),
        frame_difference=0,
        camera=None,
        picture_scale=span.get('picture_scale', 100),
    )
    return x


def split_events(project, root, events):
    """Cutaway-aware browser schedule built from the same reviewed picture plan."""
    if not any(r.get('approved') for r in (project.get('documentary_cutaways') or [])):
        return events
    from documentary import annotate_plan, load_plan
    from documentary_render_plan import plan
    p = plan(project, root, annotate_plan(project, root, load_plan(root)))
    if not p['picture_compatible']:
        raise ValueError('; '.join(p['errors']))
    results = []
    for s in p['spans']:
        results.append({
            'label': s['labels'][0],
            'kind': s['kind'],
            'asset_id': s['asset_id'],
            'source': s['source'],
            'source_start_frame': s['source_start_frame'],
            'source_end_frame': s['source_end_frame'],
            'source_fps': s.get('source_rate_fps') or s.get('source_fps'),
            'timeline_in_ms': s['timeline_in_ms'],
            'timeline_out_ms': s['timeline_out_ms'],
            'cutaway_id': s.get('cutaway_id'),
        })
    return results


# ==============================================================================
# Intelligent Automatic Soundbite Transcription & Verified Media Matching Engine
# ==============================================================================

def _tokens(text: str) -> set[str]:
    return {
        w.lower().rstrip('s')
        for w in re.findall(r"[A-Za-z0-9']+", str(text or ''))
        if len(w) >= 3 and w.lower() not in _STOP_WORDS
    }


def _build_verified_media_index(project: dict, root: Path) -> list[dict]:
    """Index authentic verified photographs & B-roll clips already inside the project library."""
    root = Path(root).resolve()
    assets = project.get('assets') or []
    by_id = {a.get('id'): a for a in assets if isinstance(a, dict) and a.get('id')}
    by_path = {str(a.get('path') or ''): a for a in assets if isinstance(a, dict) and a.get('path')}
    people = project.get('people') or []
    scenes = project.get('scenes') or []
    script_text = str((project.get('production_script') or {}).get('text') or '')

    # Map People tab verified portraits -> asset filenames
    person_by_asset_id: dict[str, dict] = {}
    for person in people:
        if not isinstance(person, dict) or person.get('exclude'):
            continue
        p_name = str(person.get('name') or '').strip()
        if not p_name:
            continue
        ph = person.get('photo')
        ph_path = ph.get('path') if isinstance(ph, dict) else (ph if isinstance(ph, str) else '')
        mugshot = bool(ph.get('mugshot')) if isinstance(ph, dict) else False
        matched_asset = by_path.get(str(ph_path or ''))
        if not matched_asset and ph_path:
            base = Path(str(ph_path)).name
            matched_asset = next((a for a in assets if _name(a) == base or Path(str(a.get('path') or '')).name == base), None)
        if matched_asset:
            person_by_asset_id[matched_asset['id']] = {
                'name': p_name,
                'role': str(person.get('role') or ''),
                'aliases': [str(x).strip() for x in (person.get('aliases') or []) if str(x).strip()],
                'mugshot': mugshot,
            }

    # Map scene descriptions & B-roll intervals per video asset
    scene_usages: dict[str, list[dict]] = {}
    for sc in scenes:
        aid = sc.get('asset_id')
        if not aid:
            continue
        row = sc.get('plan_row') or {}
        desc = ' '.join(filter(None, [
            str(sc.get('narration') or ''),
            str(sc.get('purpose') or ''),
            str(sc.get('focus') or ''),
            str(row.get('visual_description') or ''),
            str(row.get('notes') or ''),
        ]))
        scene_usages.setdefault(aid, []).append({
            'in_s': float(sc.get('in_s') or 0.0),
            'dur_s': max(1.0, float((sc.get('frame_out') or 0) - (sc.get('frame_in') or 0)) / 30.0),
            'desc': desc,
            'tokens': _tokens(desc),
        })

    # Extract any footage-sheet descriptions from production_script (`S01.mp4 ...`)
    script_file_notes: dict[str, str] = {}
    for line in script_text.splitlines():
        for a in assets:
            nm = _name(a)
            if nm and nm in line:
                script_file_notes[nm] = (script_file_notes.get(nm, '') + ' ' + line).strip()[:600]

    candidates: list[dict] = []
    name_counts: dict[str, int] = {}
    for a in assets:
        nm = _name(a)
        if nm:
            name_counts[nm] = name_counts.get(nm, 0) + 1

    for a in assets:
        if not isinstance(a, dict):
            continue
        nm = _name(a)
        if not nm or name_counts.get(nm, 0) != 1:
            # Ambiguous duplicate basenames cannot be safely referenced in the ledger
            continue
        kind = a.get('kind')
        if kind not in ('image', 'video'):
            continue
        src = (root / str(a.get('path') or '')).resolve()
        home = root / ('assets' if kind == 'image' else 'sources')
        if not src.is_file() or not (src.is_relative_to(home) or src.is_relative_to(root / 'sources')):
            continue

        person_info = person_by_asset_id.get(a['id'])
        stem_words = re.sub(r'[_\-.]+', ' ', Path(nm).stem)
        meta_blob = ' '.join(filter(None, [
            stem_words,
            str(a.get('notes') or ''),
            str(a.get('caption') or ''),
            ' '.join(str(t) for t in (a.get('tags') or [])),
            script_file_notes.get(nm, ''),
            (f"{person_info['name']} {person_info['role']} {' '.join(person_info['aliases'])}" if person_info else ''),
        ]))
        base_tokens = _tokens(meta_blob)

        if kind == 'image':
            candidates.append({
                'asset_id': a['id'],
                'picture_source': nm,
                'kind': 'image',
                'path': src,
                'person': person_info,
                'tokens': base_tokens,
                'description': meta_blob.strip()[:240] or nm,
                'source_reference': f"Project photograph · {nm}" + (f" ({person_info['name']})" if person_info else ''),
                'duration_s': None,
            })
        else:
            dur = float(a.get('duration') or 0.0)
            if dur < 3.2:
                continue
            try:
                from strict_cuts import source_rate
                src_fps = Fraction(source_rate(src))
            except Exception:
                src_fps = Fraction(30, 1)
            usages = scene_usages.get(a['id']) or []
            if usages:
                for u_idx, u in enumerate(usages[:6]):
                    u_toks = base_tokens | u['tokens']
                    candidates.append({
                        'asset_id': a['id'],
                        'picture_source': nm,
                        'kind': 'video',
                        'path': src,
                        'src_fps': src_fps,
                        'duration_s': dur,
                        'preferred_in_s': max(0.0, min(dur - 3.0, u['in_s'])),
                        'person': None,
                        'tokens': u_toks,
                        'description': (u['desc'] or meta_blob).strip()[:240] or nm,
                        'source_reference': f"Verified footage · {nm} @ {format_ms(u['in_s'] * 1000)}",
                        'sub_id': f"{a['id']}#{u_idx}",
                    })
            else:
                # Sample clean non-overlapping windows across longer verified source videos
                step_s = max(8.0, dur / 4.0)
                w_idx = 0
                cur_s = min(1.5, dur * 0.1)
                while cur_s + 3.5 <= dur and w_idx < 4:
                    candidates.append({
                        'asset_id': a['id'],
                        'picture_source': nm,
                        'kind': 'video',
                        'path': src,
                        'src_fps': src_fps,
                        'duration_s': dur,
                        'preferred_in_s': round(cur_s, 3),
                        'person': None,
                        'tokens': base_tokens,
                        'description': meta_blob.strip()[:240] or nm,
                        'source_reference': f"Verified footage · {nm} @ {format_ms(cur_s * 1000)}",
                        'sub_id': f"{a['id']}#w{w_idx}",
                    })
                    cur_s += step_s
                    w_idx += 1

    return candidates


def _protected_overlay_windows(project: dict, root: Path) -> list[tuple[float, float]]:
    """Collect active Motion Graphics & Person Picture Card windows to avoid collisions."""
    protected: list[tuple[float, float]] = []
    mg = project.get('motion_graphics') or {}
    if mg.get('enabled'):
        for seq in (mg.get('sequences') or []):
            if seq.get('enabled') is not False:
                protected.append((float(seq.get('start_s', 0.0)), float(seq.get('end_s', 0.0))))
    try:
        from documentary import annotate_plan, load_plan
        from person_overlays import covered_spans
        raw_plan = load_plan(root)
        if raw_plan:
            ann = annotate_plan(project, root, raw_plan)
            for a_s, b_s in covered_spans(project, root, ann):
                protected.append((float(a_s), float(b_s)))
    except Exception:
        pass
    return protected


def _score_candidate_for_statement(
    cand: dict,
    stmt_text: str,
    stmt_tokens: set[str],
    speaker_source: str,
    speaker_in_s: float,
    speaker_out_s: float,
    used_counts: dict[str, int],
    last_picture_source: str,
    prefer_variety: bool = True,
) -> tuple[float, str]:
    """Score how authentically `cand` illustrates `stmt_text` (`0.0` = reject)."""
    # Never cut from a speaker to the exact same camera interval of the speaker!
    if cand['picture_source'] == speaker_source:
        if cand['kind'] == 'image':
            return 0.0, ''
        pref_in = float(cand.get('preferred_in_s') or 0.0)
        if speaker_in_s - 4.0 <= pref_in <= speaker_out_s + 4.0:
            return 0.0, ''

    stmt_low = stmt_text.lower()
    person = cand.get('person')
    if person:
        # STRICT IDENTITY GUARDRAIL: Only show a person's portrait if that exact person is named!
        names = [person['name']] + list(person.get('aliases') or [])
        Surname_tokens = [n.split()[-1].lower() for n in names if len(n.split()) >= 2 and len(n.split()[-1]) >= 4]
        full_hit = any(n.lower() in stmt_low for n in names if len(n) >= 3)
        sur_hit = any(re.search(rf'\b{re.escape(st)}\b', stmt_low) for st in Surname_tokens)
        if not (full_hit or sur_hit):
            return 0.0, ''
        if person.get('mugshot') and not re.search(r'\b(arrest(?:ed)?|booked|charged|custody|jail)\b', stmt_low):
            return 0.0, ''
        score = 0.82 if full_hit else 0.66
        reason = f"Verified portrait of {person['name']}" + (f" ({person['role']})" if person.get('role') else '') + " referenced in spoken testimony."
    else:
        overlap = stmt_tokens & cand['tokens']
        has_concrete = bool(_VISUAL_CONCRETE_CUES.search(stmt_text))
        if overlap:
            score = 0.28 + 0.14 * min(4, len(overlap)) + (0.10 if has_concrete else 0.0)
            matched_words = ', '.join(sorted(overlap)[:4])
            reason = f"Matches spoken reference ({matched_words}) using {cand['source_reference']}."
        elif has_concrete and cand['tokens']:
            # Secondary contextual case B-roll when concrete physical scene/action is described
            score = 0.34
            reason = f"Contextual scene B-roll ({cand['picture_source']}) supporting concrete visual description."
        else:
            return 0.0, ''

    if prefer_variety:
        uses = used_counts.get(cand['picture_source'], 0)
        score -= 0.16 * uses
        if cand['picture_source'] == last_picture_source:
            score -= 0.35

    return round(score, 4), reason


def _align_video_window_exact(
    cand: dict,
    film_in_ms: int,
    film_out_ms: int,
    fps: Fraction,
    speaker_source: str,
    speaker_in_s: float,
    speaker_out_s: float,
    used_ranges: list[tuple[str, float, float]],
) -> tuple[int, int, int, int] | None:
    """Compute exact `(aligned_film_in_ms, aligned_film_out_ms, source_in_ms, source_out_ms)` passing `validated()`."""
    f_start = _nearest(film_in_ms, fps)
    f_end = _nearest(film_out_ms, fps)
    out_frames = f_end - f_start
    if out_frames < int(fps) * 2:
        return None
    aligned_in_ms = round(f_start * 1000 / float(fps))
    aligned_out_ms = round(f_end * 1000 / float(fps))
    desired_s = float(Fraction(out_frames, 1) / fps)

    dur = float(cand.get('duration_s') or 0.0)
    if dur < desired_s + 0.25:
        return None
    src_fps: Fraction = cand.get('src_fps') or fps
    pref = float(cand.get('preferred_in_s') or 0.0)

    # Try preferred offset first, then step through the file to avoid speaker overlap or prior reuse
    offsets = [pref] + [round(x, 2) for x in [1.0, dur * 0.25, dur * 0.5, dur * 0.7] if 0.0 <= x <= dur - desired_s - 0.15]
    for cand_in_s in offsets:
        s_in = max(0.0, min(dur - desired_s - 0.08, cand_in_s))
        if cand['picture_source'] == speaker_source:
            if not (s_in + desired_s < speaker_in_s - 1.0 or s_in > speaker_out_s + 1.0):
                continue
        if any(src_nm == cand['picture_source'] and not (s_in + desired_s <= a_s + 0.2 or s_in >= b_s - 0.2)
               for src_nm, a_s, b_s in used_ranges):
            continue
        first_src_f = _nearest(round(s_in * 1000), src_fps)
        if src_fps == fps:
            end_src_f = first_src_f + out_frames
        else:
            end_src_f = first_src_f + int(round(float(Fraction(out_frames, 1) / fps * src_fps)))
        s0_ms = round(first_src_f * 1000 / float(src_fps))
        s1_ms = round(end_src_f * 1000 / float(src_fps))
        if s1_ms <= int(dur * 1000) and s1_ms > s0_ms:
            # Verify exact frame roundtrip matches `validated()`
            chk_first = _nearest(s0_ms, src_fps)
            chk_n = _nearest(s1_ms, src_fps) - chk_first
            if src_fps == fps and chk_n != out_frames:
                s1_ms = round((chk_first + out_frames) * 1000 / float(src_fps))
                chk_n = _nearest(s1_ms, src_fps) - chk_first
            if src_fps == fps and chk_n != out_frames:
                continue
            orig_dur = Fraction(chk_n, 1) / src_fps
            if abs(Fraction(out_frames, 1) / fps - orig_dur) <= Fraction(1, fps) + Fraction(1, src_fps):
                return aligned_in_ms, aligned_out_ms, s0_ms, s1_ms
    return None


def analyse_project_soundbites(
    project: dict,
    root: Path,
    sound: dict | None = None,
    only_cutaway_id: str | None = None,
    step_seed: int = 0,
) -> dict:
    """Transcribe soundbites locally and plan editorial picture-only cutaways.

    - Never alters narration SRT, soundbite audio, or master timeline duration.
    - Preserves any scripted or locked cutaways untouched.
    - Enforces `Speaker -> Cutaway -> Speaker` framing on both short bites and
      3-to-8-minute uninterrupted interviews / police briefings.
    """
    import bite_speech
    from documentary import annotate_plan, load_plan
    from documentary_render_plan import plan as make_picture

    root = Path(root).resolve()
    cfg = default_settings(project)
    raw_plan = sound if sound is not None else annotate_plan(project, root, load_plan(root))
    base_project = copy.deepcopy(project)
    base_project['documentary_cutaways'] = []
    base_pic = make_picture(base_project, root, raw_plan)
    fps = Fraction(str(base_pic.get('fps') or '30'))
    annotated_spans = _annotate_soundbite_beats(project, base_pic.get('spans') or [])

    existing_rows = parse(project.get('documentary_cutaways') or [])
    # Keep scripted or locked rows untouched (unless explicitly regenerating `only_cutaway_id`)
    preserved_rows = [
        r for r in existing_rows
        if (r.get('locked') or r.get('origin', 'script') in ('script', 'manual'))
        and (only_cutaway_id is None or r['id'].upper() != only_cutaway_id.upper())
    ]
    if only_cutaway_id is not None:
        preserved_rows = [r for r in existing_rows if r['id'].upper() != only_cutaway_id.upper()]

    candidates = _build_verified_media_index(project, root)
    protected = _protected_overlay_windows(project, root)
    assets_by_id = {a['id']: a for a in (project.get('assets') or []) if isinstance(a, dict) and a.get('id')}
    bites_by_id = {b.get('id'): b for b in (raw_plan.get('bites') or []) if isinstance(b, dict) and b.get('id')}

    transcript_cache_dir = root / '.cache' / 'bite-transcripts'
    bite_transcripts: list[dict] = []
    generated_rows: list[dict] = []
    used_counts: dict[str, int] = {}
    used_video_ranges: list[tuple[str, float, float]] = []
    last_pic = ''

    for r in preserved_rows:
        used_counts[r['picture_source']] = used_counts.get(r['picture_source'], 0) + 1
        if r.get('source_in_ms') is not None and r.get('source_out_ms') is not None:
            used_video_ranges.append((r['picture_source'], r['source_in_ms'] / 1000.0, r['source_out_ms'] / 1000.0))

    used_nums = {int(re.search(r'\d+', r['id']).group(0)) for r in preserved_rows if re.search(r'\d+', r['id'])}
    next_num = 1

    def _alloc_id() -> str:
        nonlocal next_num
        if only_cutaway_id and only_cutaway_id.upper() not in {r['id'].upper() for r in preserved_rows + generated_rows}:
            return only_cutaway_id.upper()
        while next_num in used_nums:
            next_num += 1
        used_nums.add(next_num)
        return f'CUTAWAY-{next_num:03d}'

    current_script_sha = hashlib.sha256(((project.get('production_script') or {}).get('text') or '').encode()).hexdigest()

    for span in annotated_spans:
        if span.get('kind') != 'sound_bite':
            continue
        film_start_ms = round(span['output_start_frame'] * 1000 / float(fps))
        film_end_ms = round(span['output_end_frame'] * 1000 / float(fps))
        bite_dur_s = (film_end_ms - film_start_ms) / 1000.0
        beat_code = str(span.get('soundbite_beat') or '1').zfill(3)
        asset = assets_by_id.get(span.get('asset_id')) or {}
        src_path = (root / str(asset.get('path') or '')).resolve()
        src_fps = Fraction(str(span.get('source_rate_fps') or span.get('source_fps') or fps))
        spk_in_s = float(Fraction(int(span.get('source_start_frame') or 0), 1) / src_fps)
        spk_out_s = float(Fraction(int(span.get('source_end_frame') or 0), 1) / src_fps)
        speaker_source = str(span.get('source') or _name(asset) or '')

        # Find matching bite metadata for fallback quote if synthetic/quiet audio
        matched_bite = next(
            (b for b in bites_by_id.values()
             if b.get('asset_id') == span.get('asset_id')
             and abs(float(b.get('source_in_s', 0.0)) - spk_in_s) < 0.5),
            None,
        )
        fallback_quote = str(
            (matched_bite or {}).get('quote')
            or (matched_bite or {}).get('text')
            or (matched_bite or {}).get('notes')
            or ''
        )

        tr = bite_speech.transcribe_cached(
            src_path, spk_in_s, spk_out_s,
            cache_dir=transcript_cache_dir,
            fallback_text=fallback_quote,
        )
        bite_transcripts.append({
            'soundbite_beat': beat_code,
            'speaker_source': speaker_source,
            'timeline_in_ms': film_start_ms,
            'timeline_out_ms': film_end_ms,
            'duration_s': round(bite_dur_s, 3),
            'source': tr.get('source'),
            'cached': bool(tr.get('cached')),
            'text': tr.get('text', ''),
            'segments_count': len(tr.get('segments') or []),
        })

        # Short soundbites (< 5.2s) keep the speaker on screen uninterrupted
        if bite_dur_s < 5.2 or not candidates:
            continue

        # Speaker-first lead-in and speaker-return tail
        lead_in_s = max(1.6, min(2.8, bite_dur_s * 0.16))
        tail_out_s = max(1.4, min(2.4, bite_dur_s * 0.14))
        # Natural documentary spacing (scales smoothly from 10s bites up to 8-minute interviews!)
        min_speaker_gap_s = 5.2 if bite_dur_s < 45.0 else (7.5 if bite_dur_s < 180.0 else 10.5)
        max_cutaways_for_bite = max(1, int((bite_dur_s - lead_in_s - tail_out_s) // (min_speaker_gap_s + 3.8)) + 1)

        segs = tr.get('segments') or []
        if not segs:
            continue

        # Group short Whisper segments into natural 3.0s..6.2s editorial statement windows
        windows: list[dict] = []
        idx_s = 0
        while idx_s < len(segs):
            w_start = float(segs[idx_s]['start_s'])
            w_end = float(segs[idx_s]['end_s'])
            texts = [str(segs[idx_s]['text']).strip()]
            j = idx_s + 1
            while j < len(segs) and (w_end - w_start) < 3.1:
                nxt_end = float(segs[j]['end_s'])
                if nxt_end - w_start > 6.4:
                    break
                w_end = nxt_end
                texts.append(str(segs[j]['text']).strip())
                j += 1
            dur_w = w_end - w_start
            if dur_w < 2.6:
                w_end = min(bite_dur_s - tail_out_s, w_start + 3.2)
            elif dur_w > 6.2:
                w_end = w_start + 5.6
            if w_start >= lead_in_s - 0.15 and w_end <= bite_dur_s - tail_out_s + 0.15 and (w_end - w_start) >= 2.4:
                windows.append({
                    'rel_in_s': round(max(lead_in_s, w_start), 3),
                    'rel_out_s': round(min(bite_dur_s - tail_out_s, w_end), 3),
                    'text': ' '.join(texts).strip(),
                })
            idx_s = max(idx_s + 1, j)

        last_cut_end_s = -999.0
        added_in_bite = 0
        for win in windows:
            if added_in_bite >= max_cutaways_for_bite:
                break
            if win['rel_in_s'] - last_cut_end_s < min_speaker_gap_s:
                continue
            stmt_txt = win['text']
            if not stmt_txt or _GRIEF_SENSITIVE_RE.search(stmt_txt):
                continue

            abs_in_ms = film_start_ms + round(win['rel_in_s'] * 1000)
            abs_out_ms = film_start_ms + round(win['rel_out_s'] * 1000)
            abs_in_s = abs_in_ms / 1000.0
            abs_out_s = abs_out_ms / 1000.0

            # Avoid colliding with preserved cutaways or active Motion Graphics / Person Cards
            if any(not (abs_out_ms <= r['timeline_in_ms'] - 1800 or abs_in_ms >= r['timeline_out_ms'] + 1800)
                   for r in preserved_rows):
                continue
            if any(not (abs_out_s <= pa - 0.35 or abs_in_s >= pb + 0.35) for pa, pb in protected):
                continue

            stmt_toks = _tokens(stmt_txt)
            scored: list[tuple[float, str, dict]] = []
            for cand in candidates:
                sc, why = _score_candidate_for_statement(
                    cand, stmt_txt, stmt_toks, speaker_source, spk_in_s, spk_out_s,
                    used_counts, last_pic, prefer_variety=cfg['prefer_variety'],
                )
                if sc >= 0.32:
                    scored.append((sc, why, cand))
            if not scored:
                continue
            scored.sort(key=lambda item: item[0], reverse=True)
            chosen_idx = min(len(scored) - 1, step_seed % max(1, min(3, len(scored)))) if step_seed else 0
            best_score, best_reason, best_cand = scored[chosen_idx]

            # Build frame-accurate row
            if best_cand['kind'] == 'image':
                f0 = _nearest(abs_in_ms, fps)
                f1 = _nearest(abs_out_ms, fps)
                if f1 - f0 < int(fps) * 2:
                    continue
                aligned_in_ms = round(f0 * 1000 / float(fps))
                aligned_out_ms = round(f1 * 1000 / float(fps))
                src_in_ms, src_out_ms = None, None
            else:
                aligned = _align_video_window_exact(
                    best_cand, abs_in_ms, abs_out_ms, fps,
                    speaker_source, spk_in_s, spk_out_s, used_video_ranges,
                )
                if aligned is None:
                    continue
                aligned_in_ms, aligned_out_ms, src_in_ms, src_out_ms = aligned
                used_video_ranges.append((best_cand['picture_source'], src_in_ms / 1000.0, src_out_ms / 1000.0))

            matched_asset = assets_by_id.get(best_cand['asset_id']) or {}
            approve_flag = bool(cfg['auto_approve'])
            row = {
                'id': _alloc_id(),
                'soundbite_beat': beat_code,
                'timeline_in_ms': aligned_in_ms,
                'timeline_out_ms': aligned_out_ms,
                'picture_source': best_cand['picture_source'],
                'source_in_ms': src_in_ms,
                'source_out_ms': src_out_ms,
                'approved': approve_flag,
                'reason': best_reason,
                'editorial_reason': best_reason,
                'spoken_statement': stmt_txt[:500],
                'source_reference': best_cand['source_reference'],
                'speaker_source': speaker_source,
                'transition_in': cfg['default_transition'],
                'transition_out': cfg['default_transition'],
                'photo_motion': cfg['photo_motion'],
                'locked': False,
                'origin': 'auto',
                'confidence': best_score,
                'approved_script_sha256': current_script_sha if approve_flag else '',
                'approved_picture_revision': str(matched_asset.get('revision') or '') if approve_flag else '',
            }
            generated_rows.append(row)
            used_counts[best_cand['picture_source']] = used_counts.get(best_cand['picture_source'], 0) + 1
            last_pic = best_cand['picture_source']
            last_cut_end_s = aligned_out_ms / 1000.0 - (film_start_ms / 1000.0)
            added_in_bite += 1

    combined = parse(preserved_rows + generated_rows)
    return {
        'cutaways': combined,
        'generated_count': len(generated_rows),
        'preserved_count': len(preserved_rows),
        'bite_transcripts': bite_transcripts,
        'settings': cfg,
    }
