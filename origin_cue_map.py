"""The engine's own cue map: where every original Storyroom motion-graphics effect sits in
the reference reels, and which effect it is.

The 11 approved cinematic motion graphics were rendered by `storyroom-kit`'s `cinegfx`
engine. That engine's cue sheets (`cinegfx/collections/truecrime.py`, plus the proposed
expansion demos) name the exact sound id, gain and animation keyframe for every effect.
This module reproduces the approved reels' cue bus from the engine itself, so the library
can carry the real original effects with their real provenance instead of synthesized
approximations that were once mislabelled as extractions.

A "cue" records:
  * `id`            - the engine sound id used in the approved design (e.g. `whoosh-mid-1`)
  * `role`          - what the engine calls the visual event (e.g. "panel in")
  * `design`        - which of the approved designs the cue belongs to
  * `export_name`   - how the effect appears to the library's provenance audit
  * the reference reels and timestamps the cue bus puts it at (measured, not typed by hand)

Nothing here guesses: every position comes from `cinegfx`'s own cue calls via
`storyroom-kit`. Running `python origin_cue_map.py` prints and caches the map.
"""
from __future__ import annotations

import json
import sys
from fractions import Fraction
from pathlib import Path

BASE = Path(__file__).resolve().parent
KIT = BASE / 'storyroom-kit'
MAP_PATH = BASE / 'data' / 'sfx_pack' / 'v2' / 'engine_cue_map.json'

# The six approved cinematic designs, in the order the approved reel concatenates them.
DESIGNS = [
    ('findings', 'Investigative Findings', '01_investigative_findings_demo.mp4'),
    ('timeline', 'Chronological Timeline', '02_chronological_timeline_demo.mp4'),
    ('contradiction', 'Conflicting Accounts', '03_conflicting_accounts_demo.mp4'),
    ('legal', 'Legal Proceedings', '04_legal_proceedings_demo.mp4'),
    ('digital', 'Evidence Analysis', '05_evidence_analysis_demo.mp4'),
    ('turning', 'Case Turning Point', '06_case_turning_point_demo.mp4'),
]

# Catalogued design files that were rendered after the first six: their cue sheets live in
# `scripts/render_proposed_expansion_demos.py` (Cue lists) and in the 11-category
# renderer. They are reference reels too, so their cues are part of the original map.
EXTRA_DESIGN_FILES = [
    (BASE / 'scripts' / 'render_proposed_expansion_demos.py', 'proposed_expansion'),
    (BASE / 'scripts' / 'render_11_categories_and_colour_demos.py', 'eleven_categories'),
]


def _kit():
    if str(KIT) not in sys.path:
        sys.path.insert(0, str(KIT))
    from storyroom_kit import sfxlib
    from storyroom_kit.cinegfx import collections as CG
    return sfxlib, CG


def _engine_sequences() -> list[dict]:
    """Every approved-reel sequence, built by the engine, with its own duration and cues."""
    import kit_bridge as KB
    import motion_render as mr
    kit = KB.load_kit()
    script = (KIT / 'examples' / 'sheriff' / 'script.md').read_text(encoding='utf-8')
    plan = kit.PL.make(script, photos=None, fps=24)
    by_cat = {item.get('category'): item for item in plan['graphics']}
    out = []
    for key, label, export in DESIGNS:
        item = by_cat.get(key)
        if not item:
            continue
        seq = KB.kit_item_to_sequence(item, project={}, root=None, fps=24)
        spec = mr.build_spec_sequence(seq, project={}, root=None, fps=Fraction(24, 1))
        out.append({'design': key, 'design_label': label, 'export_name': export,
                    'duration_s': round(spec.duration_s, 4),
                    'events': list(seq.get('sfx_events') or [])})
    return out


def build_map() -> dict:
    sfxlib, CG = _kit()
    sequences = _engine_sequences()
    order = {k: i for i, (k, _l, _f) in enumerate(DESIGNS)}
    sequences.sort(key=lambda s: order.get(s['design'], 99))
    offset = 0.0
    cues: dict[str, dict] = {}
    for seq in sequences:
        seq['reel_offset_s'] = round(offset, 4)
        for ev in seq['events']:
            sid = str(ev.get('sfx_id') or '').split(':')[-1]
            if not sid or sid not in sfxlib.BY_ID:
                continue
            row = cues.setdefault(sid, {
                'id': sid,
                'engine_category': sfxlib.BY_ID[sid][1],
                'label': sfxlib.BY_ID[sid][2],
                'roles': [],
                'placements': [],
            })
            role = str(ev.get('role') or '')
            if role and role not in row['roles']:
                row['roles'].append(role)
            row['placements'].append({
                'design': seq['design'],
                'design_label': seq['design_label'],
                'export_name': seq['export_name'],
                'at_s': round(offset + float(ev.get('keyframe_s') or 0.0), 3),
                'gain_db': ev.get('gain_db'),
            })
        offset += seq['duration_s']
    for i, seq in enumerate(sequences):
        seq['reel_end_s'] = round(seq['reel_offset_s'] + seq['duration_s'], 4)
    return {
        'source': 'storyroom-kit cinegfx cue sheets (truecrime.py) via kit_bridge',
        'reel_total_s': round(offset, 4),
        'sequences': [{k: v for k, v in s.items() if k != 'events'} for s in sequences],
        'cue_count': sum(len(s['events']) for s in sequences),
        'cues': dict(sorted(cues.items())),
    }


def extra_design_cues() -> list[dict]:
    """Cue lists written literally in the expansion renderers, for completeness of the map."""
    import re
    found = []
    for path, label in EXTRA_DESIGN_FILES:
        if not path.is_file():
            continue
        text = path.read_text(encoding='utf-8', errors='replace')
        for m in re.finditer(r'C\.Cue\(\s*([-\d.]+)\s*,\s*["\']([a-z0-9-]+)["\']\s*,\s*([-\d.]+)\s*,\s*["\']([^"\']*)["\']', text):
            found.append({'design': label, 'at_s': float(m.group(1)), 'id': m.group(2),
                          'gain_db': float(m.group(3)), 'role': m.group(4)})
    return found


def main() -> int:
    data = build_map()
    extra = extra_design_cues()
    data['extra_design_cues'] = extra
    MAP_PATH.parent.mkdir(parents=True, exist_ok=True)
    MAP_PATH.write_text(json.dumps(data, indent=1), encoding='utf-8')
    print(f"reel total {data['reel_total_s']} s over {len(data['sequences'])} approved designs")
    print(f"{data['cue_count']} engine cues, {len(data['cues'])} distinct sound ids")
    for sid, row in data['cues'].items():
        where = ', '.join(sorted({p['design'] for p in row['placements']}))
        print(f"  {sid:16} {row['engine_category']:16} {row['label'][:34]:34} "
              f"x{len(row['placements']):2}  {where}")
    print(f"extra design file cues: {len(extra)}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
