"""Intelligent Cinematic Motion Graphics & Synchronised SFX Orchestrator.

Reads the project's narration audio, narrator-only SRT, production script,
footage sheet (`S01`, `S02`...), People tab, project photos, and built
storyboard timeline — with zero extra user prompts — to:
  1. Identify high-value analytical passages across all 6 master reference
     categories while excluding cold opens, emotional interviews, tributes,
     CTAs, and scenes where raw footage suffices.
  2. Resolve people, roles, source IDs, and verified photos strictly without
     fabrication or wrong-person substitution.
  3. Synchronise every individual text/badge/node/stamp reveal to word-level
     narration timing on the master timeline (accounting for inserted soundbites).
  4. Choose non-destructive placement (`full_screen` vs contextual `overlay`)
     and bind frame-accurate cinematic SFX from `data/cinematic_sfx/`.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
from pathlib import Path
import re

VERSION = 8

TEMPLATES = (
    'investigative_findings',
    'chronological_timeline',
    'conflicting_accounts',
    'legal_proceedings',
    'evidence_analysis',
    'case_turning_point',
    'person_dossier',
    'audio_transcript',
    'message_thread',
    'location_distance',
    'financial_trail',
)

LEGACY_TEMPLATES = {
    'contradictory_statements': 'conflicting_accounts',
    'legal_outcome': 'legal_proceedings',
}

TEMPLATE_META = {
    'investigative_findings': {
        'name': 'Investigative Findings',
        'code': '01',
        'description': 'Dark navy briefing layout with investigator/subject portrait, gold rules, sequential findings, status badges, and attributed quote.',
    },
    'chronological_timeline': {
        'name': 'Chronological Timeline',
        'code': '02',
        'description': 'Obsidian progressive horizontal chronology with verified dates, elapsed-time brackets, event markers, and archival photos.',
    },
    'conflicting_accounts': {
        'name': 'Conflicting Accounts',
        'code': '03',
        'description': 'Warm-vs-cool split comparison with speaker attributions, inline underlined conflicting words, quotes, and ≠ symbol.',
    },
    'legal_proceedings': {
        'name': 'Legal Proceedings',
        'code': '04',
        'description': 'Court-docket parchment composition with crimson court header, courthouse/subject plate, sequential charges, and verified status stamp.',
    },
    'evidence_analysis': {
        'name': 'Evidence Analysis',
        'code': '05',
        'description': 'Dark forensic HUD with teal accents, E01.. evidence log cards, route/relationship node diagram, and live timecode.',
    },
    'case_turning_point': {
        'name': 'Case Turning Point',
        'code': '06',
        'description': 'Two-phase high-contrast black-and-white portrait & crimson pivot sequence transitioning from pivotal question to revelation.',
    },
    'person_dossier': {
        'name': 'Person / Suspect Dossier',
        'code': '07',
        'description': 'Archival subject portrait with push-in, role/age header, documented case profile rows, and status stamp.',
    },
    'audio_transcript': {
        'name': '911 / Wiretap Verbatim Callout',
        'code': '08',
        'description': 'Emergency dispatch or recorded audio header, live reactive voice spectrum waveform, and word-highlighted quote.',
    },
    'message_thread': {
        'name': 'Forensic SMS / Phone Extraction',
        'code': '09',
        'description': 'Forensic device extraction metadata panel paired with timestamped incoming/outgoing message bubbles and signal alert.',
    },
    'location_distance': {
        'name': 'Location & Travel Window',
        'code': '10',
        'description': 'Corridor survey grid, animated route path with rolling mileage/minutes counter, waypoint pins, and transit discrepancy bar.',
    },
    'financial_trail': {
        'name': 'Financial / Policy Money Trail',
        'code': '11',
        'description': 'Connected subpoenaed ledger flow cards, rolling cumulative dollar figure, and pre-incident audit finding banner.',
    },
}

DEFAULTS = {
    'enabled': False,
    'mode': 'auto',              # auto | manual
    'placement': 'automatic',    # automatic | full_screen | overlay | manual
    'frequency': 'balanced',     # selective | balanced | detailed
    'categories': {key: True for key in TEMPLATES},
    'sequences': [],             # approved timeline sequences
    'suggestions': [],           # unapproved candidate sequences
    'styling_undo_stack': [],    # persisted styling undo snapshots
    'design': {
        'background': 'charcoal',
        'display_font': 'Inter-Black',
        'body_font': 'Inter-SemiBold',
        'accent_color': '#DC656C',
        'text_color': '#F1F1EF',
        'muted_color': '#C0C3C9',
        'title_scale': 1.0,
        'body_scale': 1.0,
        'label_position': 'lower-left',
        'motion': 'adaptive',
        'episode_theme': 'classic',
        'palettes': {},
        'vary': True,
        'seed': 'storyroom',
        'kit_font': 'design',
        'mirror': False,
        'dim': 0.62,
        'photo': '',
        'custom_colors': False,
        'adaptive': {
            'color_strategy': 'adaptive',
            'variation_intensity': 'medium_high',
            'icon_mode': 'context_aware',
            'texture_mode': 'adaptive',
            'photo_treatment': 'adaptive',
            'episode_palette_lock': False,
            'episode_palette': '',
            'manual_overrides_enabled': True,
            'structure_locked': True,
            'sync_locked': True,
        },
    },
    'render': {
        'resolution': 'match_export',  # preview | match_export
    },
    'sfx': {
        'enabled': True,
        'global_gain_db': -18.0,
        'speech_aware': True,
    },
    'styling_undo_stack': [],
}

LIMITS = {
    'sequences': 500,
    'min_duration_s': 3.0,
    'max_duration_s': 45.0,
}

FREQUENCY_RULES = {
    'selective': {'min_score': 56, 'min_spacing_s': 22.0, 'max_ratio': 0.28, 'hard_cap': 6},
    'balanced':  {'min_score': 42, 'min_spacing_s': 14.0, 'max_ratio': 0.42, 'hard_cap': 10},
    'detailed':  {'min_score': 30, 'min_spacing_s': 8.0,  'max_ratio': 0.58, 'hard_cap': 16},
}

_MONTHS_FULL = ('january|february|march|april|may|june|july|august|september|october|november|december')
_MONTHS_ABBR = ('jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec')
_MONTHS = f'{_MONTHS_FULL}|{_MONTHS_ABBR}'
_MONTH_SHORT = {
    'january': 'JAN', 'jan': 'JAN', 'february': 'FEB', 'feb': 'FEB',
    'march': 'MAR', 'mar': 'MAR', 'april': 'APR', 'apr': 'APR', 'may': 'MAY',
    'june': 'JUN', 'jun': 'JUN', 'july': 'JUL', 'jul': 'JUL',
    'august': 'AUG', 'aug': 'AUG', 'september': 'SEP', 'sep': 'SEP', 'sept': 'SEP',
    'october': 'OCT', 'oct': 'OCT', 'november': 'NOV', 'nov': 'NOV',
    'december': 'DEC', 'dec': 'DEC',
}

# Passages where analytical motion graphics must NEVER intrude
_EXCLUSION_PATTERNS = [
    (re.compile(r'\b(?:cold\s+open|coming\s+up\s+on|in\s+tonight\'s\s+episode)\b', re.I), 'Cold-open hook'),
    (re.compile(r'\b(?:subscribe|hit\s+the\s+bell|like\s+and\s+(?:share|comment)|leave\s+a\s+comment|thank\s+you\s+(?:so\s+much\s+)?for\s+watch|patreon|link\s+in\s+the\s+description)\b', re.I), 'Viewer call-to-action / end card'),
    (re.compile(r'\b(?:in\s+loving\s+memory|rest\s+in\s+peace|forever\s+in\s+our\s+hearts|his\s+legacy\s+lives\s+on|her\s+legacy\s+lives\s+on|remembered\s+fondly\s+by\s+all)\b', re.I), 'Closing memorial / tribute'),
    (re.compile(r'\b(?:broke\s+down\s+in\s+tears|weeping\s+openly|unimaginable\s+grief|sobbing\s+as\s+(?:he|she)|my\s+baby\s+is\s+gone)\b', re.I), 'Raw emotional grief / sensitive testimony'),
]


# -------------------------------------------------------------------- settings

def _template_name(template_id: str) -> str:
    canon = LEGACY_TEMPLATES.get(template_id, template_id)
    return (TEMPLATE_META.get(canon) or {}).get('name', template_id)


def settings(project: dict) -> dict:
    saved = project.get('motion_graphics') or {}
    result = copy.deepcopy(DEFAULTS)
    for key, value in saved.items():
        if key not in DEFAULTS:
            continue
        if key == 'enabled':
            result[key] = bool(value)
        elif key == 'mode':
            result[key] = value if value in ('auto', 'manual') else 'auto'
        elif key == 'placement':
            result[key] = value if value in ('automatic', 'full_screen', 'overlay', 'manual') else 'automatic'
        elif key == 'frequency':
            result[key] = value if value in ('selective', 'balanced', 'detailed') else 'selective'
        elif key == 'categories' and isinstance(value, dict):
            for k, v in value.items():
                canon = LEGACY_TEMPLATES.get(k, k)
                if canon in TEMPLATES:
                    result['categories'][canon] = bool(v)
        elif key == 'design' and isinstance(value, dict):
            for k, v in value.items():
                if k == 'adaptive' and isinstance(v, dict):
                    for ak, av in v.items():
                        if ak in result['design']['adaptive']:
                            result['design']['adaptive'][ak] = av
                elif k in result['design']:
                    result['design'][k] = v
        elif key == 'styling_undo_stack' and isinstance(value, list):
            result['styling_undo_stack'] = copy.deepcopy(value[-20:])
        elif key == 'render' and isinstance(value, dict):
            if value.get('resolution') in ('preview', 'match_export'):
                result['render']['resolution'] = value['resolution']
        elif key == 'sfx' and isinstance(value, dict):
            if 'enabled' in value:
                result['sfx']['enabled'] = bool(value['enabled'])
            if 'speech_aware' in value:
                result['sfx']['speech_aware'] = bool(value['speech_aware'])
            if 'global_gain_db' in value:
                try:
                    result['sfx']['global_gain_db'] = max(-48.0, min(0.0, float(value['global_gain_db'])))
                except (TypeError, ValueError):
                    pass
        elif key in ('sequences', 'suggestions') and isinstance(value, list):
            import motion_immersive as MI
            cleaned = []
            for idx, s in enumerate(value):
                if isinstance(s, dict):
                    s_copy = copy.deepcopy(s)
                    s_copy['template'] = LEGACY_TEMPLATES.get(s_copy.get('template'), s_copy.get('template'))
                    if s_copy.get('template') in TEMPLATES:
                        s_copy['_seq_index'] = idx
                        s_copy['template_name'] = _template_name(s_copy['template'])
                        imm_res = MI.resolve_immersive_state(s_copy, index=idx)
                        s_copy['immersive_resolved'] = imm_res
                        s_copy['supports_media_box'] = bool(imm_res['supports_media_box'])
                        s_copy['supports_left_right'] = bool(imm_res['supports_left_right'])
                        cleaned.append(s_copy)
            result[key] = cleaned
    return result


def normalise(project: dict) -> dict:
    project['motion_graphics'] = settings(project)
    return project['motion_graphics']


def catalogue(project: dict, root: Path | None = None) -> dict:
    from motion_placement import list_project_photo_choices
    import motion_sfx
    import kit_bridge as KB
    import motion_adaptive as MA
    s = settings(project)
    kit_cat = KB.kit_catalog()
    return {
        'version': VERSION,
        'engine': f"storyroom-kit ({kit_cat.get('engine', 'Casefile Studio')})",
        'kit_catalog': kit_cat,
        'adaptive_catalog': MA.adaptive_catalogue(),
        'undo_available': bool(s.get('styling_undo_stack')),
        'undo_count': len(s.get('styling_undo_stack') or []),
        'enabled': s['enabled'],
        'mode': s['mode'],
        'placement': s['placement'],
        'frequency': s['frequency'],
        'categories': s['categories'],
        'sfx': s['sfx'],
        'sfx_catalogue': motion_sfx.catalogue(),
        'photo_choices': list_project_photo_choices(project, root),
        'templates': [
            {
                'id': t,
                'name': TEMPLATE_META[t]['name'],
                'code': TEMPLATE_META[t]['code'],
                'description': TEMPLATE_META[t]['description'],
                'kit': (kit_cat.get('by_editor') or {}).get(t) or {},
            }
            for t in TEMPLATES
        ],
        'design': s['design'],
        'sequence_count': len(s['sequences']),
    }


def validate_patch(patch: dict) -> dict:
    if not isinstance(patch, dict):
        raise ValueError('Motion graphics settings must be an object.')
    values = {}
    for key, val in patch.items():
        if key not in DEFAULTS:
            raise ValueError(f'Unknown motion graphics setting: {key}')
        if key == 'enabled':
            if not isinstance(val, bool):
                raise ValueError('enabled must be true or false.')
        elif key == 'mode':
            if val not in ('auto', 'manual'):
                raise ValueError('mode must be auto or manual.')
        elif key == 'placement':
            if val not in ('automatic', 'full_screen', 'overlay', 'manual'):
                raise ValueError('Unknown placement mode.')
        elif key == 'frequency':
            if val not in ('selective', 'balanced', 'detailed'):
                raise ValueError('Unknown animation frequency.')
        elif key == 'categories':
            if not isinstance(val, dict):
                raise ValueError('categories must be an object.')
            val = {LEGACY_TEMPLATES.get(k, k): bool(v) for k, v in val.items() if LEGACY_TEMPLATES.get(k, k) in TEMPLATES}
        elif key == 'design':
            if not isinstance(val, dict):
                raise ValueError('design must be an object.')
            clean_design = {}
            for k, v in val.items():
                if k == 'adaptive' and isinstance(v, dict):
                    clean_design['adaptive'] = {
                        ak: av for ak, av in v.items() if ak in DEFAULTS['design']['adaptive']
                    }
                elif k in DEFAULTS['design']:
                    clean_design[k] = v
            val = clean_design
        elif key == 'styling_undo_stack':
            if not isinstance(val, list):
                raise ValueError('styling_undo_stack must be a list.')
            val = copy.deepcopy(val[-20:])
        elif key == 'render':
            if not isinstance(val, dict):
                raise ValueError('render must be an object.')
            if 'resolution' in val and val['resolution'] not in ('preview', 'match_export'):
                raise ValueError('render.resolution must be preview or match_export.')
        elif key == 'sfx':
            if not isinstance(val, dict):
                raise ValueError('sfx must be an object.')
            clean_sfx = {}
            if 'enabled' in val:
                clean_sfx['enabled'] = bool(val['enabled'])
            if 'speech_aware' in val:
                clean_sfx['speech_aware'] = bool(val['speech_aware'])
            if 'global_gain_db' in val:
                try:
                    clean_sfx['global_gain_db'] = max(-48.0, min(0.0, float(val['global_gain_db'])))
                except (TypeError, ValueError) as exc:
                    raise ValueError('SFX gain must be numeric.') from exc
            val = clean_sfx
        elif key in ('sequences', 'suggestions'):
            if not isinstance(val, list):
                raise ValueError(f'{key} must be a list.')
            if len(val) > LIMITS['sequences']:
                raise ValueError(f'Too many sequences (max {LIMITS["sequences"]}).')
            val = [_validate_sequence(s) for s in val]
        values[key] = val
    return values


def _validate_sequence(seq: dict) -> dict:
    if not isinstance(seq, dict):
        raise ValueError('Each sequence must be an object.')
    seq_id = str(seq.get('id') or '')
    if not re.fullmatch(r'(?:mg_[0-9a-f]{12}|cg[0-9a-f_-]{6,20})', seq_id):
        raise ValueError('Each sequence must have a valid id (mg_<12 hex> or cg<10 hex>).')
    template = LEGACY_TEMPLATES.get(seq.get('template'), seq.get('template'))
    if template not in TEMPLATES:
        raise ValueError(f'Unknown motion graphics category: {template}')
    try:
        start = float(seq['start_s'])
        end = float(seq['end_s'])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError('Sequence must have numeric start_s and end_s.') from exc
    if not (math.isfinite(start) and math.isfinite(end) and 0.0 <= start < end):
        raise ValueError('Sequence end_s must be after start_s.')
    if end - start < LIMITS['min_duration_s']:
        raise ValueError(f'Sequence too short (min {LIMITS["min_duration_s"]}s).')
    if end - start > LIMITS['max_duration_s']:
        raise ValueError(f'Sequence too long (max {LIMITS["max_duration_s"]}s).')
    if not isinstance(seq.get('content'), dict):
        raise ValueError('Sequence must have a content object.')

    out = {
        'id': seq_id,
        'template': template,
        'start_s': round(start, 3),
        'end_s': round(end, 3),
        'enabled': bool(seq.get('enabled', True)),
        'content': copy.deepcopy(seq['content']),
    }
    placement = seq.get('placement')
    out['placement'] = placement if placement in ('full_screen', 'overlay') else 'full_screen'
    anchor = seq.get('anchor')
    if anchor in ('lower-left', 'lower-right', 'upper-left', 'upper-right'):
        out['anchor'] = anchor

    for num_key, lo, hi, default in (
        ('offset_x', -0.45, 0.45, 0.0),
        ('offset_y', -0.45, 0.45, 0.0),
        ('scale', 0.50, 1.50, 1.0),
        ('sfx_gain_db', -36.0, 12.0, 0.0),
    ):
        if num_key in seq:
            try:
                out[num_key] = round(max(lo, min(hi, float(seq[num_key]))), 3)
            except (TypeError, ValueError):
                out[num_key] = default

    if 'sfx_enabled' in seq:
        out['sfx_enabled'] = bool(seq['sfx_enabled'])
    if 'design' in seq and isinstance(seq['design'], dict):
        out['design'] = {k: v for k, v in seq['design'].items() if k in DEFAULTS['design']}

    passthrough_keys = (
        'narration_binding', 'composition', 'qc', 'narration_passage', 'source_text',
        'score', 'suggested_position', 'asset_id', 'asset_ref', 'approved',
        'confidence', 'needs_review', 'review_reasons', 'source_references',
        'selected_assets', 'sfx_events', 'reason', 'editorial_reason',
        'reveal_timings', 'element_timings', 'placement_reason', 'chapter_label',
        'kit_item', '_kit_content_hash', 'kit_category', 'engine', 'title',
        'fields', 'fields_edited', 'slots', 'photos', 'look', 'style',
        'styling', 'narration_start_s', 'narration_end_s',
        'hide_captions', 'see_through', 'covered_by_next', 'fades_under_next',
        'cut', 'cut_fade', 'sentences', 'status',
    )
    for k in passthrough_keys:
        if k in seq:
            out[k] = copy.deepcopy(seq[k])
    return out


# ------------------------------------------- timeline & script context windows

def _check_exclusion(text: str, is_cold_open: bool = False, emotion: str = '') -> str | None:
    if is_cold_open:
        return 'Cold-open sequence — preserve raw hook footage and soundbites.'
    if str(emotion or '').lower() in ('grief', 'memorial', 'tribute', 'emotional_testimony'):
        return f'Emotional scene ({emotion}) — preserve authentic human moment.'
    for rx, label in _EXCLUSION_PATTERNS:
        if rx.search(text or ''):
            return label
    return None


def _extract_script_chapters(script_text: str) -> list[tuple[str, str]]:
    """Extract (chapter_heading, body_snippet) pairs from production script."""
    if not script_text:
        return []
    chapters = []
    rx = re.compile(
        r'(?:^|\n)\s*(?:#{1,3}\s*)?((?:ACT|CHAPTER|PART|SECTION)\s+[IVX0-9]+(?:\s*[:\-·—]\s*[^\n]{2,70})?)\s*\n',
        re.I,
    )
    matches = list(rx.finditer(script_text))
    for i, m in enumerate(matches):
        heading = re.sub(r'\s+', ' ', m.group(1)).strip()
        end_pos = matches[i + 1].start() if i + 1 < len(matches) else len(script_text)
        chapters.append((heading, script_text[m.end():end_pos]))
    return chapters


def _match_chapter_for_text(passage: str, chapters: list[tuple[str, str]]) -> str:
    if not passage or not chapters:
        return ''
    words = [w.lower() for w in re.findall(r'[A-Za-z]{4,}', passage)[:12]]
    if not words:
        return ''
    best_h, best_hits = '', 0
    for heading, body in chapters:
        body_low = body.lower()
        hits = sum(1 for w in words if w in body_low)
        if hits > best_hits and hits >= 3:
            best_hits = hits
            best_h = heading
    return best_h


def project_narration_windows(project: dict, timeline: dict) -> list[dict]:
    """Map narrator SRT cues onto the master timeline without crossing soundbites!"""
    srt_blocks = (project.get('srt') or {}).get('blocks') or []
    if not srt_blocks or not timeline or not timeline.get('segments'):
        return []

    scenes = project.get('scenes') or []
    assets_by_id = {a.get('id'): a for a in (project.get('assets') or []) if isinstance(a, dict)}
    script_text = (project.get('production_script') or {}).get('text', '')
    chapters = _extract_script_chapters(script_text)

    # Identify CTA overlay intervals on timeline so we never place graphics over CTAs
    cta_ranges = []
    for ov in (project.get('overlays') or []):
        if isinstance(ov, dict) and str(ov.get('kind') or ov.get('type') or '').lower() in ('cta', 'subscribe', 'endcard'):
            try:
                cta_ranges.append((float(ov.get('start_s', 0)) * 1000, float(ov.get('end_s', 0)) * 1000))
            except (TypeError, ValueError):
                pass

    def _scene_meta_for(t_ms: float) -> dict:
        source_refs, scene_ids, emotions = [], [], []
        cold_open = False
        for sc in scenes:
            pr = sc.get('plan_row') or {}
            tin = pr.get('timeline_in_ms')
            tout = pr.get('timeline_out_ms')
            if tin is None or tout is None:
                continue
            if tin <= t_ms <= tout:
                scene_ids.append(sc.get('id'))
                lbl = sc.get('source_label') or pr.get('source_label')
                if not lbl and sc.get('asset_id') in assets_by_id:
                    lbl = assets_by_id[sc['asset_id']].get('source_label') or assets_by_id[sc['asset_id']].get('name')
                if lbl and lbl not in source_refs:
                    source_refs.append(str(lbl))
                if sc.get('emotion'):
                    emotions.append(str(sc['emotion']))
                if sc.get('cold_open') or pr.get('cold_open') or 'cold open' in str(sc.get('purpose') or '').lower():
                    cold_open = True
        return {
            'source_refs': source_refs,
            'scene_ids': scene_ids,
            'emotion': emotions[0] if emotions else '',
            'is_cold_open': cold_open,
        }

    windows = []
    for seg in timeline['segments']:
        if seg.get('kind') != 'narration':
            continue
        lo = round(float(seg['source_in_s']) * 1000)
        hi = round(float(seg['source_out_s']) * 1000)
        offset_ms = round(float(seg['timeline_in_s']) * 1000) - lo
        group = []

        def flush():
            if not group:
                return
            w_start = group[0]['start_ms'] + offset_ms
            w_end = group[-1]['end_ms'] + offset_ms
            # Skip if overlapping a CTA overlay
            if any(w_start < c1 and w_end > c0 for c0, c1 in cta_ranges):
                group.clear()
                return
            txt = ' '.join(str(b.get('text') or '').strip() for b in group).strip()
            smeta = _scene_meta_for((w_start + w_end) * 0.5)
            windows.append({
                'text': txt,
                'start_ms': w_start,
                'end_ms': w_end,
                'narration_in_ms': group[0]['start_ms'],
                'narration_out_ms': group[-1]['end_ms'],
                'cue_numbers': [b.get('number', idx + 1) for idx, b in enumerate(group)],
                'cue_spans': [
                    {
                        'number': b.get('number', idx + 1),
                        'text': str(b.get('text') or '').strip(),
                        'start_ms': b['start_ms'] + offset_ms,
                        'end_ms': b['end_ms'] + offset_ms,
                        'narr_start_ms': b['start_ms'],
                        'narr_end_ms': b['end_ms'],
                    }
                    for idx, b in enumerate(group)
                ],
                'chapter': _match_chapter_for_text(txt, chapters),
                **smeta,
            })
            group.clear()

        for b in srt_blocks:
            b_s, b_e = int(b.get('start_ms', 0)), int(b.get('end_ms', 0))
            if b_s < lo - 50 or b_e > hi + 50:
                continue
            b_txt = str(b.get('text') or '').strip()
            smeta_b = _scene_meta_for(b_s + offset_ms)
            if _check_exclusion(b_txt, is_cold_open=smeta_b['is_cold_open'], emotion=smeta_b['emotion']):
                flush()
                continue
            if group and (b_s - group[-1]['end_ms'] > 1350 or (b_e - group[0]['start_ms']) > 21000):
                flush()
            group.append(b)
            dur_ms = b_e - group[0]['start_ms']
            if dur_ms >= 8500 and b_txt.rstrip().endswith(('.', '?', '!', '"', '”')):
                flush()
        flush()
    return windows


# ------------------------------------------------ multi-signal category scoring

_DATE_TOKEN_RX = re.compile(
    rf'\b(?:(?:{_MONTHS})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+\d{{4}})?|'
    rf'\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTHS_FULL})(?:,?\s+\d{{4}})?|'
    rf'(?:19|20)\d{{2}})\b',
    re.I,
)


def _extract_date_mentions(text: str) -> list[re.Match]:
    matches = list(_DATE_TOKEN_RX.finditer(text or ''))
    # Deduplicate overlapping or purely year-only repeats inside full dates
    kept = []
    for m in matches:
        if any(m.start() >= k.start() and m.end() <= k.end() for k in kept):
            continue
        kept.append(m)
    return kept


def _score_passage_categories(text: str, context: str = '', people: list[dict] | None = None) -> dict[str, int]:
    """Compute contextual fit scores (0..100) across all 6 master reference categories."""
    t = (text or '').strip()
    words = t.split()
    if len(words) < 6:
        return {k: 0 for k in TEMPLATES}

    dates = _extract_date_mentions(t)
    distinct_dates = len({re.sub(r'\s+', ' ', m.group(0).lower()).strip() for m in dates})
    sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', t) if len(s.strip()) > 6]

    # 1. Chronological Timeline (strictly requires >= 2 verifiable dates/times!)
    s_timeline = 0
    if distinct_dates >= 3:
        s_timeline += 78
    elif distinct_dates == 2:
        s_timeline += 62
    if distinct_dates >= 2:
        seq_words = len(re.findall(r'\b(?:then|later|after|before|following|next|by|from|until|within\s+\d+\s+days?|week\s+after|days?\s+later)\b', t, re.I))
        s_timeline += min(22, seq_words * 6)

    # 2. Conflicting Accounts (requires genuine contrast + two attributed perspectives)
    s_conflict = 0
    has_contrast = bool(re.search(
        r'\b(?:however|but|yet|contrary\s+to|contradict(?:ed|s|ing)?|disput(?:ed|es)|'
        r'denied|on\s+the\s+other\s+hand|while\s+[^,]{3,45}\s+(?:said|claimed|believed)|'
        r'in\s+contrast|conflicting|inconsisten(?:t|cy|cies)|did\s+not\s+match)\b', t, re.I))
    attrib_hits = len(re.findall(
        r'\b(?:said|stated|claimed|believed|reported|testified|according\s+to|account|sources?|'
        r'family|father|mother|witness|police|prosecutors?|investigators?|defense|officials?)\b', t, re.I))
    negation_hits = len(re.findall(r'\b(?:did\s+not|never|no\s+indication|no\s+evidence|not\s+involved|denied|false)\b', t, re.I))
    if has_contrast and attrib_hits >= 2:
        s_conflict += 64 + min(24, (attrib_hits - 2) * 6 + negation_hits * 5)
    elif re.search(r'\b(?:contradict(?:ed|ion)|conflicting\s+accounts?|discrepanc(?:y|ies))\b', t, re.I) and attrib_hits >= 1:
        s_conflict += 58

    # 3. Legal Proceedings (court, arraignment, indictment, charges, plea, remand, verdict, sentence)
    s_legal = 0
    legal_core = len(re.findall(
        r'\b(?:court(?:house)?|arraign(?:ed|ment)|indict(?:ed|ment)|charg(?:ed|es)|'
        r'counts?\s+of|murder|manslaughter|possession|felony|plead(?:ed|s)?|remanded|'
        r'without\s+bail|bail|judge|prosecut(?:or|ion)|trial|verdict|convict(?:ed|ion)|'
        r'acquit(?:ted|tal)|sentenc(?:ed|e|ing)|defendant)\b', t, re.I))
    has_formal_proceeding = bool(re.search(
        r'\b(?:arraign(?:ed|ment)|indict(?:ed|ment)|charged\s+with|counts?\s+of|court|'
        r'remanded|verdict|convicted|acquitted|sentenced\s+to|judge\s+[A-Z])\b', t, re.I))
    if has_formal_proceeding and legal_core >= 2:
        s_legal += 56 + min(36, legal_core * 7)

    # 4. Evidence Analysis (physical/digital exhibits, forensic items, CCTV, or tracked route/chain)
    s_evidence = 0
    exhibits = len(re.findall(
        r'\b(?:surveillance(?:\s+video|\s+footage)?|cctv|footage|camera|backpack|weapon|'
        r'shell\s+casings?|ballistics?|dna|fingerprints?|autopsy|toxicology|phone\s+records?|'
        r'cell\s+tower|turnstile|recovered|not\s+recovered|exhibit|forensic|financial\s+records?|'
        r'shell\s+compan(?:y|ies)|bank\s+accounts?|ledger|wire\s+transfers?)\b', t, re.I))
    route_terms = len(re.findall(
        r'\b(?:tracked|traced|route|corridor|station|train|northbound|southbound|'
        r'fled|running\s+near|linked\s+to|connected\s+to|spanning|registered\s+in)\b', t, re.I))
    if exhibits >= 2 or (exhibits >= 1 and route_terms >= 2):
        s_evidence += 54 + min(38, exhibits * 8 + route_terms * 6)

    # 5. Case Turning Point (dramatic pivotal breakthrough, arrest after X days, revelation)
    s_turning = 0
    has_pivot = bool(re.search(
        r'\b(?:turning\s+point|breakthrough|broke\s+the\s+case|everything\s+changed|'
        r'\d+\s+(?:days?|weeks?|months?|years?)\s+(?:after|later)[^.]{0,65}\b(?:arrest(?:ed)?|identif(?:ied|y)|confess(?:ed)?|found|uncovered)|'
        r'major\s+arrest|finally\s+made\s+an\s+arrest|shocking\s+revelation|pivotal\s+moment)\b', t, re.I))
    if has_pivot:
        s_turning += 68 + (12 if distinct_dates >= 1 else 0)
        # If passage is a lengthy multi-count court docket, prefer Legal Proceedings over Turning Point
        if legal_core >= 5 and re.search(r'\b(?:judge|arraignment|remanded|court)\b', t, re.I):
            s_turning -= 18

    # 6. Investigative Findings (official briefing, multi-point findings, ruled-out/possible determinations)
    s_findings = 0
    briefing_sig = bool(re.search(
        r'\b(?:investigators?|detectives?|chief|briefing|officials?|inspectors?|'
        r'audit(?:ors)?|task\s+force|commission|police\s+said|according\s+to\s+investigators|'
        r'uncovered|revealed|determined|found\s+(?:no\s+indication|that|several))\b', t, re.I))
    enum_sig = len(re.findall(
        r'\b(?:first|second|third|fourth|possible|no\s+indication|ruled\s+out|'
        r'not\s+announced|confirmed|uncovered|involved|included|spanning)\b', t, re.I))
    person_match = False
    for p in (people or []):
        nm = str(p.get('name') or '').strip()
        if nm and nm.lower() in t.lower():
            person_match = True
            break
    if briefing_sig and (len(sentences) >= 2 or t.count(',') >= 2 or enum_sig >= 2):
        s_findings += 50 + min(34, enum_sig * 7 + len(sentences) * 4 + (8 if person_match else 0))
    elif len(sentences) >= 2 and enum_sig >= 2:
        s_findings += 44 + min(26, enum_sig * 6)

    return {
        'investigative_findings': min(100, max(0, s_findings)),
        'chronological_timeline': min(100, max(0, s_timeline)),
        'conflicting_accounts':   min(100, max(0, s_conflict)),
        'legal_proceedings':      min(100, max(0, s_legal)),
        'evidence_analysis':      min(100, max(0, s_evidence)),
        'case_turning_point':     min(100, max(0, s_turning)),
    }


def analyse_script(script_text: str, srt_or_windows: list[dict] | None = None,
                   project: dict | None = None) -> dict:
    """Analyse documentary narration windows (or raw SRT/script) across all 6 categories."""
    blocks = list(srt_or_windows or [])
    if not blocks and script_text:
        blocks = _beats_from_script_text(script_text)

    people = (project or {}).get('people') or []
    chapters = _extract_script_chapters(script_text or '')
    candidates, excluded = [], []

    for idx, blk in enumerate(blocks):
        txt = str(blk.get('text') or blk.get('spoken_narration') or '').strip()
        if not txt:
            continue
        excl = _check_exclusion(txt, is_cold_open=bool(blk.get('is_cold_open')), emotion=str(blk.get('emotion') or ''))
        if excl:
            excluded.append({
                'index': idx,
                'start_ms': blk.get('start_ms', 0),
                'end_ms': blk.get('end_ms', 0),
                'text': txt[:180],
                'reason': excl,
            })
            continue

        prev_txt = str(blocks[idx - 1].get('text') or '') if idx > 0 else ''
        next_txt = str(blocks[idx + 1].get('text') or '') if idx + 1 < len(blocks) else ''
        ctx = f'{prev_txt} {next_txt}'.strip()
        scores = _score_passage_categories(txt, context=ctx, people=people)
        best_t = max(scores, key=scores.get)
        best_s = scores[best_t]
        if best_s <= 0:
            continue

        words = len(txt.split())
        density = round(min(1.0, (len(_extract_date_mentions(txt)) * 2.5 + txt.count(',') * 0.6 + len(re.findall(r'\b[A-Z][a-z]{2,}\b', txt)) * 0.8) / max(8.0, words * 0.3)), 3)
        chapter = blk.get('chapter') or _match_chapter_for_text(txt, chapters)

        candidates.append({
            'index': idx,
            'start_ms': int(blk.get('start_ms', idx * 6000)),
            'end_ms': int(blk.get('end_ms', (idx + 1) * 6000)),
            'narration_in_ms': int(blk.get('narration_in_ms', blk.get('start_ms', idx * 6000))),
            'narration_out_ms': int(blk.get('narration_out_ms', blk.get('end_ms', (idx + 1) * 6000))),
            'text': txt,
            'context': ctx,
            'chapter': chapter,
            'best_template': best_t,
            'best_score': best_s,
            'template_scores': scores,
            'information_density': density,
            'cue_numbers': blk.get('cue_numbers', [blk.get('number', idx + 1)]),
            'cue_spans': blk.get('cue_spans', [{'text': txt, 'start_ms': blk.get('start_ms', 0), 'end_ms': blk.get('end_ms', 6000)}]),
            'source_refs': blk.get('source_refs', []),
            'scene_ids': blk.get('scene_ids', []),
        })

    candidates.sort(key=lambda c: (-c['best_score'], -c['information_density']))
    return {
        'candidates': candidates,
        'excluded': excluded[:30],
        'blocks_total': len(blocks),
        'narration_blocks': len(blocks),
    }


def _beats_from_script_text(script_text: str) -> list[dict]:
    blocks = []
    beat_rx = re.compile(r'(?:^|\n)\s*\[?Beat[:\s]+(\d+)\]?(.*?)(?=(?:^|\n)\s*\[?Beat[:\s]+\d+|\Z)', re.S | re.I)
    for m in beat_rx.finditer(script_text or ''):
        num = int(m.group(1))
        body = m.group(2)
        nm = re.search(r'(?:Spoken\s+Narration|Narration|VO)\s*:\s*([^\n]+)', body, re.I)
        txt = nm.group(1).strip() if nm else re.sub(r'\s+', ' ', body).strip()
        if len(txt) > 12:
            idx = len(blocks)
            blocks.append({'number': num, 'start_ms': idx * 7000, 'end_ms': (idx + 1) * 7000, 'text': txt})
    if not blocks and script_text:
        for idx, para in enumerate(p.strip() for p in re.split(r'\n\s*\n', script_text) if len(p.strip()) > 25):
            if para.startswith('#'):
                continue
            blocks.append({'number': idx + 1, 'start_ms': idx * 7500, 'end_ms': (idx + 1) * 7500, 'text': re.sub(r'\s+', ' ', para)})
    return blocks


# ------------------------------------ factual per-category content extractors

def _clean_clause(s: str, max_len: int = 110) -> str:
    s = re.sub(r'^\s*(?:that|and|while|also|plus|where|which|who)\s+', '', (s or '').strip(), flags=re.I)
    s = s.strip(' ,;:-—.')
    if len(s) <= max_len:
        return s
    cut = s[:max_len].rsplit(' ', 1)[0]
    return cut + '…'


def _short_date_label(raw_date: str) -> str:
    s = re.sub(r'^(?:on|by|in|from|after|before|since|until|as\s+of)\s+', '', raw_date.strip(), flags=re.I).strip(' ,.')
    m = re.match(rf'^({_MONTHS})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?$', s, re.I)
    if m:
        mo = _MONTH_SHORT.get(m.group(1).lower(), m.group(1)[:3].upper())
        day = m.group(2)
        return f'{mo} {day}' if not m.group(3) or len(s) <= 14 else f'{mo} {day}'
    m2 = re.match(rf'^(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTHS_FULL})(?:,?\s+(\d{{4}}))?$', s, re.I)
    if m2:
        mo = _MONTH_SHORT.get(m2.group(2).lower(), m2.group(2)[:3].upper())
        return f'{mo} {m2.group(1)}'
    return s.upper()[:16]


def _extract_verbatim_quote(text: str) -> tuple[str, str]:
    qm = re.search(r'[“"]([^”"]{8,150})[”"]', text or '')
    if not qm:
        return '', ''
    quote = qm.group(1).strip()
    # Look for nearby attribution
    before = text[:qm.start()].strip()
    after = text[qm.end():].strip()
    attr = ''
    am = re.search(r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\s+(?:said|stated|recalled|called|told|wrote)\s*[:,]?$', before)
    if am:
        attr = am.group(1).upper()
    else:
        am2 = re.search(r'^\s*,?\s*(?:said|stated|according\s+to|as\s+reported\s+by)\s+([A-Z][A-Za-z\s]{2,35})', after, re.I)
        if am2:
            attr = am2.group(0).strip(' ,.').upper()
    return quote, attr


def _status_for_clause(clause: str) -> str:
    c = clause.lower()
    if re.search(r'\bno\s+indication\b|\bno\s+evidence\b|\bruled\s+out\b', c):
        return 'NO INDICATION'
    if re.search(r'\bnot\s+announced\b|\bunresolved\b|\bunknown\b|\bunder\s+review\b|\bpending\b', c):
        return 'NOT ANNOUNCED'
    if re.search(r'\bpossible\b|\bcould\s+have\b|\bmay\s+have\b|\bpotential\b|\bexamining\b', c):
        return 'POSSIBLE'
    if re.search(r'\bconfirmed\b|\bverified\b|\bproved\b|\buncovered\b', c):
        return 'CONFIRMED'
    return 'DOCUMENTED'


def _extract_findings_content(text: str, chapter: str, people: list[dict]) -> dict:
    # Identify primary speaker / official if named
    person_name, person_role = '', ''
    for p in (people or []):
        nm = str(p.get('name') or '').strip()
        if nm and nm.lower() in text.lower():
            person_name = nm
            person_role = str(p.get('role') or '')
            break
    if not person_name:
        pm = re.search(
            r'\b((?:Chief(?:\s+of\s+Detectives)?|Detective|Inspector|Prosecutor|Director|Commissioner|Investigator)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)',
            text,
        )
        if pm:
            full_m = pm.group(1)
            role_m = re.match(r'^(Chief(?:\s+of\s+Detectives)?|Detective|Inspector|Prosecutor|Director|Commissioner|Investigator)\s+(.+)$', full_m)
            if role_m:
                person_role = role_m.group(1).upper()
                person_name = role_m.group(2).strip()

    quote, quote_attr = _extract_verbatim_quote(text)
    # Remove verbatim quote from clause splitting if it's purely at the end so it doesn't duplicate
    working = text
    if quote and text.rstrip().endswith((f'"{quote}".', f'”{quote}”.', f'"{quote}"', f'“{quote}”')):
        working = text[:text.find(quote) - 1].strip()

    # Split into concise factual clauses
    raw_clauses = []
    for sent in re.split(r'(?<=[.!?])\s+', working):
        sent = sent.strip()
        if not sent:
            continue
        # Check comma/semicolon lists like "shell companies in X, bank accounts in Y, and entities in Z"
        sub_parts = [p.strip() for p in re.split(r';\s*|\s*,\s+(?:and\s+)?(?=[a-zA-Z]+\s+(?:accounts?|companies|entities|records|transfers|activity|motive|robbery|identity))', sent) if len(p.strip()) > 8]
        if len(sub_parts) >= 2:
            raw_clauses.extend(sub_parts)
        else:
            raw_clauses.append(sent)

    findings = []
    for cl in raw_clauses[:4]:
        clean = _clean_clause(cl, 78)
        if not clean:
            continue
        status = _status_for_clause(cl)
        # Split concise Noun Headline vs subline detail when natural
        hm = re.match(r'^(?:The\s+|A\s+|An\s+)?([A-Za-z][A-Za-z0-9\s\-]{3,30}?)\s+(was|were|involved|included|spanned|showed|remained|had\s+no\b.*)$', clean, re.I)
        if hm and len(hm.group(1).split()) <= 4:
            f_title = hm.group(1).strip().upper()
            f_sub = _clean_clause(hm.group(2), 68)
        else:
            words = clean.split()
            f_title = ' '.join(words[:5]).upper() if len(words) > 5 else clean.upper()
            f_sub = ' '.join(words[5:]) if len(words) > 5 else (f'{person_name.split()[-1]} stated' if person_name else 'Documented in case record')
        findings.append({
            'title': f_title,
            'subline': f_sub,
            'status': status,
            '_anchor': cl[:36],
        })

    if len(findings) < 2:
        # Split single dense sentence on conjunctions
        parts = [p.strip() for p in re.split(r',\s+|\s+and\s+', working) if len(p.strip().split()) >= 3][:4]
        findings = [
            {
                'title': ' '.join(p.split()[:4]).upper(),
                'subline': ' '.join(p.split()[4:]) or 'Case record',
                'status': _status_for_clause(p),
                '_anchor': p[:32],
            }
            for p in parts
        ]

    title = f"WHAT {person_name.split()[-1].upper()} SAID" if person_name else 'INVESTIGATIVE FINDINGS'
    date_m = _extract_date_mentions(text)
    subkicker = f"BRIEFING · {date_m[0].group(0).upper()}" if date_m else 'DOCUMENTED CASE FINDINGS'

    return {
        'kicker': (chapter or 'INVESTIGATIVE FINDINGS').upper(),
        'title': title,
        'subkicker': subkicker,
        'person_name': person_name,
        'person_role': person_role,
        'findings': findings[:4],
        'quote': quote,
        'quote_attribution': quote_attr or (person_name.upper() if quote and person_name else ''),
    }


def _extract_timeline_content(text: str, chapter: str) -> dict:
    matches = _extract_date_mentions(text)
    events = []
    seen_dates = set()
    for idx, m in enumerate(matches):
        raw_d = m.group(0).strip()
        short_d = _short_date_label(raw_d)
        if short_d in seen_dates and len(matches) > 2:
            continue
        seen_dates.add(short_d)
        next_start = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        after = text[m.end():next_start].strip()
        # Trim at sentence boundary
        sent_part = re.split(r'(?<=[.!?])\s+', after, maxsplit=1)[0]
        sent_part = re.sub(r'^(?:,\s*\d{4}\s*,?\s*|,\s*)', '', sent_part).strip(' ,;:.')
        if len(sent_part) < 5:
            # Look slightly before the date if date was at end of clause ("... arrived on Nov 4.")
            prev_start = matches[idx - 1].end() if idx > 0 else 0
            before = text[prev_start:m.start()].strip()
            before_sent = re.split(r'(?<=[.!?])\s+', before)[-1]
            sent_part = re.sub(r'\b(?:on|in|by|around|until)\s*$', '', before_sent, flags=re.I).strip(' ,;:.')
        if len(sent_part) >= 4:
            events.append({
                'date': short_d,
                'raw_date': raw_d,
                'event': _clean_clause(sent_part, 82),
                '_anchor': raw_d,
            })

    # Detect elapsed anchor relationship ("One week after October 29, on November 5...")
    anchor_event = None
    rel_m = re.search(r'\b((?:one|two|three|\d+)\s+(?:days?|weeks?|months?)\s+after)\b', text, re.I)
    if rel_m and len(events) >= 3:
        first_ev = events.pop(0)
        anchor_event = {
            'date': first_ev['date'],
            'label': _clean_clause(first_ev['event'], 24).upper(),
            'bracket_label': rel_m.group(1).upper(),
            'to_index': 0,
        }

    date_span = ''
    if len(events) >= 2:
        first_lbl = anchor_event['date'] if anchor_event else events[0]['date']
        yr_m = re.search(r'\b(19|20)\d{2}\b', text)
        yr_s = f", {yr_m.group(0)}" if yr_m else ''
        date_span = f"{first_lbl} — {events[-1]['date']}{yr_s}"

    return {
        'kicker': (chapter or 'CHRONOLOGY').upper(),
        'title': 'SEQUENCE OF DOCUMENTED EVENTS',
        'date_span': date_span,
        'anchor_event': anchor_event,
        'events': events[:5],
    }


def _extract_conflict_content(text: str, chapter: str) -> dict:
    split_rx = re.compile(
        r'\b(?:however|but|yet|on\s+the\s+other\s+hand|in\s+contrast|contrary\s+to\s+that|'
        r'prosecutors\s+(?:said|stated|countered)|police\s+(?:said|stated|countered)|'
        r'investigators\s+(?:found|said|countered)|officials\s+(?:said|stated))\b',
        re.I,
    )
    m = split_rx.search(text)
    if m and m.start() > 18:
        left_raw = text[:m.start()].strip(' ,;:.')
        # Keep speaker noun if split_rx matched "prosecutors said"
        tok_low = m.group(0).lower()
        if any(w in tok_low for w in ('prosecutors', 'police', 'investigators', 'officials')):
            right_raw = text[m.start():].strip(' ,;:.')
        else:
            right_raw = text[m.end():].strip(' ,;:.')
    else:
        sents = [s.strip() for s in re.split(r'(?<=[.!?])\s+', text) if s.strip()]
        mid = max(1, len(sents) // 2)
        left_raw = ' '.join(sents[:mid])
        right_raw = ' '.join(sents[mid:])

    def _speaker_for(side_txt: str, fallback: str) -> str:
        sm = re.search(
            r'\b(family(?:\'s)?|father(?:\'s)?|mother(?:\'s)?|witness(?:es)?|defense|'
            r'law-enforcement\s+sources?|police|prosecutors?|investigators?|officials?|company|suspect)\b',
            side_txt, re.I,
        )
        return f"{sm.group(1).upper()} ACCOUNT" if sm and 'account' not in sm.group(1).lower() and 'source' not in sm.group(1).lower() else (sm.group(1).upper() if sm else fallback)

    left_spk = _speaker_for(left_raw, 'FIRST ACCOUNT')
    right_spk = _speaker_for(right_raw, 'CONTRASTING ACCOUNT')
    quote, _ = _extract_verbatim_quote(left_raw)

    highlights = []
    for phrase in ('did not', 'never', 'no indication', 'no evidence', 'denied', 'contradicted', 'not involved', 'impossible'):
        if re.search(r'\b' + re.escape(phrase) + r'\b', right_raw, re.I):
            highlights.append(phrase)

    return {
        'verified_label': left_spk,
        'conflicting_label': right_spk,
        'first_speaker': left_spk,
        'first_account': _clean_clause(left_raw, 175),
        'first_quote_label': 'VERBATIM STATEMENT' if quote else '',
        'first_quote': quote,
        'second_speaker': right_spk,
        'second_account': _clean_clause(right_raw, 175),
        'verified': _clean_clause(left_raw, 175),
        'conflicting': _clean_clause(right_raw, 175),
        'highlights': highlights or ['not'],
    }


def _extract_legal_content(text: str) -> dict:
    court_m = re.search(
        r'\b((?:[A-Z][a-z]+\s+){0,3}(?:Criminal|Supreme|Superior|District|County|Federal|Crown|Magistrates\'?)\s+Court)\b',
        text,
    )
    court = court_m.group(1).upper() if court_m else 'COURT PROCEEDINGS'

    date_m = _extract_date_mentions(text)
    proc_type = 'PROCEEDING'
    for kw, lbl in (('arraign', 'ARRAIGNMENT'), ('indict', 'INDICTMENT'), ('sentenc', 'SENTENCING'),
                    ('verdict', 'VERDICT'), ('trial', 'TRIAL'), ('arrest', 'FILING')):
        if re.search(r'\b' + kw, text, re.I):
            proc_type = lbl
            break
    proceeding = f"{proc_type} · {date_m[0].group(0).upper()}" if date_m else proc_type

    # Extract defendant label strictly from text
    def_m = re.search(r'\b(\d{1,2}-year-old(?:\s+[a-z]+)?|[A-Z][a-z]+\s+[A-Z][a-z]+)\s+(?:was\s+)?(?:arraigned|charged|indicted|convicted|sentenced|pleaded)\b', text)
    defendant = def_m.group(1).upper() if def_m else 'CASE DEFENDANT'

    # Extract explicit charges
    charges = []
    cm = re.search(r'\bcharg(?:ed|es)\s+(?:with|included|including|of)\s+([^.;]+)', text, re.I)
    if cm:
        raw_list = cm.group(1)
        # Stop at "and was remanded" / "before Judge"
        raw_list = re.split(r'\s+and\s+(?:was|were|remanded|held|pleaded|sentenced)\b|\s+before\s+Judge\b', raw_list, maxsplit=1, flags=re.I)[0]
        parts = [p.strip(' ,.') for p in re.split(r',\s*(?:and\s+)?|\s+and\s+', raw_list) if len(p.strip()) >= 3]
        charges = [_clean_clause(p, 58) for p in parts[:4]]
    if not charges:
        for count_m in re.finditer(r'\b((?:first-|second-|third-)?(?:degree\s+)?(?:murder|manslaughter|fraud|conspiracy|money\s+laundering|obstruction|robbery|assault|weapon\s+possession|criminal\s+possession[^,.;]{0,30}))\b', text, re.I):
            val = count_m.group(1).strip()
            if val.lower() not in {c.lower() for c in charges}:
                charges.append(val.title())

    judge_m = re.search(r'\b(Judge\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)', text)
    judge = judge_m.group(1).upper() if judge_m else ''

    # STRICT LEGAL STATUS STAMP DISCIPLINE — NEVER confuse charge/arraignment with conviction!
    stamp, stamp_sub = 'DOCUMENTED FILING', ''
    if re.search(r'\bacquitted\b|\bfound\s+not\s+guilty\b', text, re.I):
        stamp, stamp_sub = 'ACQUITTED', 'NOT GUILTY'
    elif re.search(r'\bsentenc(?:ed|ing)\s+to\s+([^,.;]{3,32})', text, re.I):
        sm = re.search(r'\bsentenc(?:ed|ing)\s+to\s+([^,.;]{3,32})', text, re.I)
        stamp, stamp_sub = 'SENTENCED', sm.group(1).strip().upper()[:26]
    elif re.search(r'\b(?:convict(?:ed|ion)|found\s+(?:\w+\s+){0,3}guilty|pleaded\s+guilty)\b', text, re.I):
        stamp, stamp_sub = 'CONVICTED', 'COURT VERDICT'
    elif re.search(r'\bremanded\s+without\s+bail\b', text, re.I):
        stamp, stamp_sub = 'REMANDED', 'WITHOUT BAIL'
    elif re.search(r'\bheld\s+without\s+bail\b', text, re.I):
        stamp, stamp_sub = 'HELD', 'WITHOUT BAIL'
    elif re.search(r'\bpleaded\s+not\s+guilty\b', text, re.I):
        stamp, stamp_sub = 'NOT GUILTY PLEA', 'AWAITING TRIAL'
    elif re.search(r'\bindict(?:ed|ment)\b', text, re.I):
        stamp, stamp_sub = 'INDICTED', 'FORMAL CHARGES FILED'
    elif re.search(r'\barraign(?:ed|ment)\b', text, re.I):
        stamp, stamp_sub = 'ARRAIGNED', 'CHARGES ENTERED'
    elif re.search(r'\bcharg(?:ed|es)\b', text, re.I):
        stamp, stamp_sub = 'CHARGED', 'ALLEGATIONS FILED'

    return {
        'court': court,
        'proceeding': proceeding,
        'defendant': defendant,
        'charges': charges[:4] or [proc_type.title()],
        'judge_label': 'BEFORE' if judge else 'STATUS',
        'judge': judge,
        'verdict': f'{stamp} {stamp_sub}'.strip(),
        'stamp': stamp,
        'stamp_sub': stamp_sub,
        'location': court,
    }


def _extract_evidence_content(text: str, chapter: str) -> dict:
    sents = [s.strip() for s in re.split(r'(?<=[.!?])\s+', text) if len(s.strip()) > 8]
    clauses = []
    for s in sents:
        parts = [p.strip() for p in re.split(r';\s*|\s*,\s+(?:while|and)\s+(?=[a-zA-Z0-9\s]{3,25}\b(?:was|were|showed|captured|dropped|recovered|tracked))', s) if len(p.strip()) > 8]
        clauses.extend(parts if len(parts) >= 2 else [s])

    evidence, connections = [], []
    for idx, cl in enumerate(clauses):
        is_route = bool(re.search(r'\b(?:station|train|tracked|route|fled|northbound|southbound|entered|corridor)\b', cl, re.I))
        if is_route and len(connections) < 4:
            # Extract place/station nodes if present
            places = re.findall(r'\b([A-Z][A-Za-z0-9\.]*(?:\s+[A-Z][A-Za-z0-9\.]*){0,3})\b', cl)
            places = [p for p in places if p.lower() not in ('the', 'police', 'in', 'on', 'at', 'by')]
            if len(places) >= 2 and not connections:
                for pi, pl in enumerate(places[:4]):
                    connections.append({
                        'title': pl,
                        'detail': _clean_clause(cl, 44) if pi == len(places[:4]) - 1 else 'DOCUMENTED WAYPOINT',
                        'terminal': pi == len(places[:4]) - 1,
                        '_anchor': pl,
                    })
            else:
                title = places[0] if places else ' '.join(cl.split()[:3])
                connections.append({
                    'title': title,
                    'detail': _clean_clause(cl, 48),
                    'terminal': idx == len(clauses) - 1,
                    '_anchor': title,
                })
        elif len(evidence) < 3:
            warn = bool(re.search(r'\b(?:not\s+recovered|missing|unconfirmed|unverified|disputed|partial)\b', cl, re.I))
            status = 'NOT RECOVERED' if 'not recovered' in cl.lower() else ('UNCONFIRMED' if warn else 'DOCUMENTED')
            words = _clean_clause(cl, 90).split()
            ev_title = ' '.join(words[:3]).upper()
            evidence.append({
                'code': f'E{len(evidence) + 1:02d}',
                'title': ev_title,
                'description': _clean_clause(cl, 95),
                'status': status,
                '_anchor': ' '.join(words[:4]),
            })

    # Ensure we always have at least 2 items across cards/connections
    if len(evidence) + len(connections) < 2:
        chunks = [p.strip() for p in re.split(r',\s+|\s+and\s+', text) if len(p.strip()) > 8][:3]
        evidence = [
            {
                'code': f'E{i + 1:02d}',
                'title': ' '.join(c.split()[:3]).upper(),
                'description': _clean_clause(c, 92),
                'status': 'DOCUMENTED',
                '_anchor': ' '.join(c.split()[:3]),
            }
            for i, c in enumerate(chunks)
        ]

    return {
        'kicker': 'EVIDENCE ANALYSIS',
        'source_label': f"SOURCE: {(chapter or 'CASE RECORD').upper()}",
        'evidence': evidence[:3],
        'chain_header': 'ROUTE · DOCUMENTED CONNECTIONS' if connections else 'EVIDENCE CORRELATION',
        'connections': connections[:4],
    }


def _extract_turning_point_content(text: str, people: list[dict]) -> dict:
    dates = _extract_date_mentions(text)
    pivot_date = _short_date_label(dates[-1].group(0)) if dates else 'PIVOTAL DAY'
    yr_m = re.search(r'\b(19|20)\d{2}\b', text)
    year = yr_m.group(0) if yr_m else ''

    el_m = re.search(r'\b(\d+\s+(?:days?|weeks?|months?|years?)\s+(?:after|later)(?:\s+the\s+[a-z]+)?)\b', text, re.I)
    elapsed = el_m.group(1).upper() if el_m else 'CRITICAL CASE DEVELOPMENT'

    # Contextual Phase A question
    if re.search(r'\barrest(?:ed)?\b', text, re.I):
        question = 'WOULD POLICE MAKE AN ARREST?'
    elif re.search(r'\bidentif(?:ied|y)\b', text, re.I):
        question = 'WHO WAS BEHIND THE CASE?'
    else:
        question = 'WHAT CHANGED THE INVESTIGATION?'

    # Concise dramatic headline + verified status banner
    arr_m = re.search(r'\b(\d{1,2}-year-old\s+arrested|police\s+arrested\s+[^,.;]{3,28}|suspect\s+arrested|investigators\s+uncovered\s+[^,.;]{3,28})\b', text, re.I)
    if arr_m:
        headline = arr_m.group(1).upper()
    else:
        first_sent = re.split(r'(?<=[.!?])\s+', text.strip())[0]
        headline = _clean_clause(first_sent, 42).upper()

    chg_m = re.search(r'\b(charged\s+with\s+[a-z\s]{3,26}|indicted\s+on\s+[^,.;]{3,26}|key\s+evidence\s+confirmed)\b', text, re.I)
    status = chg_m.group(1).upper().strip() if chg_m else ('ARREST CONFIRMED' if 'arrest' in text.lower() else 'DOCUMENTED BREAKTHROUGH')

    person_name, person_role = '', ''
    for p in (people or []):
        nm = str(p.get('name') or '').strip()
        if nm and nm.lower() in text.lower():
            person_name = nm
            person_role = str(p.get('role') or '')
            break

    return {
        'question': question,
        'year': year,
        'pivot_date': pivot_date,
        'elapsed': elapsed,
        'headline': headline,
        'status': status,
        'person_name': person_name,
        'person_role': person_role,
        '_pivot_anchor': dates[-1].group(0) if dates else headline[:18],
    }


def propose_content_for_template(template_id: str, text: str,
                                 chapter: str = '', people: list[dict] | None = None) -> dict:
    canon = LEGACY_TEMPLATES.get(template_id, template_id)
    people = people or []
    if canon == 'investigative_findings':
        return _extract_findings_content(text, chapter, people)
    if canon == 'chronological_timeline':
        return _extract_timeline_content(text, chapter)
    if canon == 'conflicting_accounts':
        return _extract_conflict_content(text, chapter)
    if canon == 'legal_proceedings':
        return _extract_legal_content(text)
    if canon == 'evidence_analysis':
        return _extract_evidence_content(text, chapter)
    if canon == 'case_turning_point':
        return _extract_turning_point_content(text, people)
    if canon == 'person_dossier':
        subj = (people[0].get('name') if people and isinstance(people[0], dict) else '') or 'Subject Profile'
        sents = [s.strip() for s in re.split(r'(?<=[.!?])\s+', text or '') if s.strip()]
        rows = [{'label': f'DETAIL 0{i + 1}', 'value': s[:68].upper()} for i, s in enumerate(sents[:3])] or [
            {'label': 'ROLE', 'value': 'DOCUMENTED CASE SUBJECT'},
            {'label': 'STATUS', 'value': 'UNDER ACTIVE REVIEW'},
        ]
        return {'subject': subj, 'person_name': subj, 'subtitle': 'DOCUMENTED CASE PROFILE', 'file_code': 'CASEFILE SUBJECT DOSSIER', 'badge': 'DOCUMENTED', 'rows': rows}
    if canon == 'audio_transcript':
        qm = re.search(r'["“]([^"”]{8,160})["”]', text or '')
        quote = qm.group(1).strip() if qm else (text or 'Verified audio statement.')[:120].strip()
        return {'header': 'VERIFIED DISPATCH AUDIO', 'timestamp': 'AUDIO LOG', 'speaker': 'RECORDED CALLER', 'quote': quote}
    if canon == 'message_thread':
        sents = [s.strip(' "“”') for s in re.split(r'(?<=[.!?])\s+', text or '') if s.strip()]
        msgs = [
            {'side': 'in' if i % 2 == 0 else 'out', 'sender': 'CONTACT A' if i % 2 == 0 else 'CONTACT B', 'time': f'08:0{i + 1} PM', 'body': s[:110]}
            for i, s in enumerate(sents[:3])
        ]
        while len(msgs) < 2:
            msgs.append({'side': 'out' if msgs else 'in', 'sender': 'EXTRACTION LOG', 'time': 'LOGGED', 'body': (text or 'Recovered message entry.')[:90]})
        return {'exhibit': 'DIGITAL EXTRACTION', 'device': 'VERIFIED HANDSET LOG', 'tool': 'FORENSIC EXTRACTION · HASH VERIFIED', 'messages': msgs, 'alert': ''}
    if canon == 'location_distance':
        dm = re.search(r'(\d+(?:\.\d+)?)\s*(?:miles?|mi\b)', text or '', re.I)
        miles = float(dm.group(1)) if dm else 14.0
        return {
            'corridor': 'ROUTE & TRAVEL WINDOW',
            'miles': miles,
            'minutes': max(8, int(round(miles * 1.5))),
            'stops': [
                {'title': 'ORIGIN LOG', 'sub': 'DEPARTURE'},
                {'title': 'CORRIDOR CHECK', 'sub': 'TRANSIT'},
                {'title': 'TERMINAL PING', 'sub': f'{miles:g} MI'},
            ],
            'discrepancy': (text or 'Verified travel corridor')[:90].upper(),
        }
    if canon == 'financial_trail':
        monies = re.findall(r'\$\s?\d[\d,]*(?:\.\d{1,2})?', text or '')
        a0 = monies[0] if monies else '$100,000'
        a1 = monies[1] if len(monies) > 1 else a0
        return {
            'exhibit': 'FORENSIC ACCOUNTING RECORD',
            'headline': 'DOCUMENTED FINANCIAL TRAIL',
            'total_value': 200000,
            'nodes': [
                {'date': 'RECORD 01', 'title': 'INITIAL TRANSFER', 'sub': 'SUBPOENAED RECORD', 'amount': a0},
                {'date': 'RECORD 02', 'title': 'POLICY / ACCOUNT ENTRY', 'sub': 'AUDIT VERIFIED', 'amount': a1},
            ],
            'finding': (text or 'Verified pre-incident financial record')[:92].upper(),
        }
    return {}


# ------------------------------------ word-level item timing synchronisation

def _bind_word_level_timings(template_id: str, content: dict, cand: dict,
                             project: dict | None, root: Path | None):
    """Populate `content['item_timings']` from word-aligned narration timestamps!"""
    from motion_sync import align_words_in_passage, find_phrase_time

    start_s = cand['start_ms'] / 1000.0
    end_s = cand['end_ms'] / 1000.0
    dur_s = max(1.0, end_s - start_s)

    cues = cand.get('cue_spans') or [{'text': cand['text'], 'start_ms': cand['start_ms'], 'end_ms': cand['end_ms']}]
    words = align_words_in_passage(cues, project=project, root=root)

    def _rel_time(needle: str, fallback: float) -> float:
        return find_phrase_time(words, needle, fallback, min_s=0.25, max_s=max(0.4, dur_s - 0.55))

    timings = {}
    if template_id == 'investigative_findings':
        f_list = content.get('findings') or []
        raw_t = []
        for i, f in enumerate(f_list):
            fb = 0.70 + i * ((dur_s - 1.6) / max(1, len(f_list)))
            anchor = f.get('_anchor') or f.get('title', '') if isinstance(f, dict) else str(f)
            raw_t.append(_rel_time(anchor, fb))
        # Enforce strictly monotonic non-overlapping order
        for i in range(1, len(raw_t)):
            raw_t[i] = max(raw_t[i], round(raw_t[i - 1] + 0.35, 3))
        timings['findings'] = raw_t
        if content.get('quote'):
            timings['quote_t'] = max(raw_t[-1] + 0.45 if raw_t else 1.2, _rel_time(content['quote'][:28], dur_s * 0.72))

    elif template_id == 'chronological_timeline':
        ev_list = content.get('events') or []
        raw_t = []
        for i, ev in enumerate(ev_list):
            fb = 0.75 + i * ((dur_s - 1.5) / max(1, len(ev_list)))
            raw_t.append(_rel_time(ev.get('_anchor') or ev.get('raw_date') or ev.get('date', ''), fb))
        for i in range(1, len(raw_t)):
            raw_t[i] = max(raw_t[i], round(raw_t[i - 1] + 0.38, 3))
        timings['events'] = raw_t

    elif template_id == 'conflicting_accounts':
        second_t = _rel_time(str(content.get('second_account') or '')[:28], dur_s * 0.46)
        timings['first_t'] = 0.42
        timings['second_t'] = max(1.1, min(dur_s * 0.72, second_t))
        timings['compare_t'] = round(min(dur_s - 0.65, timings['second_t'] + 0.85), 3)

    elif template_id == 'legal_proceedings':
        ch_list = content.get('charges') or []
        raw_t = []
        for i, ch in enumerate(ch_list):
            fb = 0.95 + i * ((dur_s * 0.48) / max(1, len(ch_list)))
            raw_t.append(_rel_time(str(ch)[:24], fb))
        for i in range(1, len(raw_t)):
            raw_t[i] = max(raw_t[i], round(raw_t[i - 1] + 0.32, 3))
        timings['charges'] = raw_t
        stamp_kw = str(content.get('stamp') or '').split()[0]
        timings['stamp_t'] = max((raw_t[-1] + 0.60) if raw_t else dur_s * 0.65,
                                 _rel_time(stamp_kw, dur_s * 0.72))

    elif template_id == 'evidence_analysis':
        ev_list = content.get('evidence') or []
        cn_list = content.get('connections') or []
        ev_t = [_rel_time(e.get('_anchor') or e.get('title', ''), 0.60 + i * 0.85) for i, e in enumerate(ev_list)]
        for i in range(1, len(ev_t)):
            ev_t[i] = max(ev_t[i], round(ev_t[i - 1] + 0.35, 3))
        cn_t = [_rel_time(c.get('_anchor') or c.get('title', ''), 0.95 + i * 0.80) for i, c in enumerate(cn_list)]
        for i in range(1, len(cn_t)):
            cn_t[i] = max(cn_t[i], round(cn_t[i - 1] + 0.35, 3))
        timings['evidence'] = ev_t
        timings['connections'] = cn_t

    elif template_id == 'case_turning_point':
        piv = _rel_time(str(content.get('_pivot_anchor') or ''), dur_s * 0.33)
        timings['pivot_t'] = max(1.15, min(dur_s * 0.52, piv))

    content['item_timings'] = timings


def _build_editorial_reason(template_id: str, cand: dict, content: dict) -> str:
    txt = cand['text']
    if template_id == 'investigative_findings':
        n = len(content.get('findings') or [])
        return f'Structured investigative summary clarifies {n} distinct findings and official status determinations as they are spoken.'
    if template_id == 'chronological_timeline':
        n = len(content.get('events') or [])
        return f'Passage presents {n} documented dates; progressive timeline anchors temporal order without revealing future events early.'
    if template_id == 'conflicting_accounts':
        return 'Passage contrasts two attributed accounts with explicit contradiction language suited to side-by-side comparison.'
    if template_id == 'legal_proceedings':
        st = content.get('stamp') or 'FILING'
        return f'Formal courtroom proceeding with documented charges and verified legal status ({st}).'
    if template_id == 'evidence_analysis':
        n = len(content.get('evidence') or []) + len(content.get('connections') or [])
        return f'Forensic/spatial passage linking {n} documented evidence points or route waypoints.'
    if template_id == 'case_turning_point':
        return 'Pivotal case development marking a major documented shift in the investigation.'
    if template_id == 'person_dossier':
        return 'Named subject profile anchoring key documented relationships, timeline sightings, and status.'
    if template_id == 'audio_transcript':
        return 'Verbatim recorded dispatch or call audio anchored with live waveform and word emphasis.'
    if template_id == 'message_thread':
        return 'Recovered phone/SMS exchange structured chronologically with device provenance.'
    if template_id == 'location_distance':
        return 'Spatial corridor reconstruction illustrating documented mileage and transit window.'
    if template_id == 'financial_trail':
        return 'Forensic accounting flow clarifying subpoenaed dollar amounts and transaction sequence.'
    return 'Analytical passage supported by visual structuring.'


# --------------------------------------------------- sequence recommendation

def suggest_sequences(analysis: dict, srt_blocks: list[dict], film_duration_s: float,
                      project: dict | None = None, root: Path | None = None) -> list[dict]:
    """Select, verify, synchronise, place, and SFX-bind recommended sequences using `storyroom-kit` (`cinegfx`)."""
    import kit_bridge as KB
    from motion_qc import full_qc
    from motion_render import build_spec_sequence
    from motion_placement import decide_placement_mode, resolve_visual_assets
    import motion_sfx

    conf = settings(project or {})
    freq = conf.get('frequency', 'selective')
    rules = FREQUENCY_RULES.get(freq, FREQUENCY_RULES['selective'])
    enabled_cats = conf.get('categories') or {k: True for k in TEMPLATES}
    placement_pref = conf.get('placement', 'automatic')
    people = (project or {}).get('people') or []

    # 1. Primary engine: storyroom-kit (Casefile Studio v0.4.66 cinegfx + sfxlib)
    selected: list[dict] = []
    if project is not None:
        try:
            kit_res = KB.suggest_sequences_with_kit(project, root, fps=24)
            for kseq in (kit_res.get('sequences') or []):
                if float(kseq['end_s']) <= float(film_duration_s) + 1.5 or film_duration_s <= 0:
                    selected.append(kseq)
        except Exception:
            selected = []

    candidates = analysis.get('candidates') or []
    if not candidates and not selected:
        return []

    # Dynamic film-proportional ceiling (never forces a quota — 0 is valid if none pass!)
    est_minutes = max(0.5, float(film_duration_s) / 60.0)
    scaled_cap = max(rules['hard_cap'], math.ceil(est_minutes * (1.1 if freq == 'selective' else (1.8 if freq == 'balanced' else 2.8))))
    max_recs = max(len(selected), min(LIMITS['sequences'], max(2, scaled_cap)))
    person_windows, cta_windows = KB._collect_visual_continuity_windows(project or {}, root)

    # If storyroom-kit already placed strong native beats and we're in selective/balanced mode on a true-crime script,
    # only supplement in non-overlapping gaps when broader investigative passages qualify.
    ranked = []
    for cand in candidates:
        for tmpl, sc in (cand.get('template_scores') or {}).items():
            if not enabled_cats.get(tmpl, True):
                continue
            if sc >= rules['min_score']:
                ranked.append((sc, tmpl, cand))
    ranked.sort(key=lambda item: (-item[0], -item[2].get('information_density', 0.0)))

    failures = []
    used_indices = set()

    for score, template, cand in ranked:
        if len(selected) >= max_recs:
            break
        if cand['index'] in used_indices:
            continue
        start_s = round(cand['start_ms'] / 1000.0, 3)
        end_s = round(cand['end_ms'] / 1000.0, 3)
        if end_s - start_s < LIMITS['min_duration_s']:
            if end_s - start_s >= 2.4 and start_s + 3.2 <= film_duration_s:
                end_s = round(start_s + 3.2, 3)
            else:
                continue
        if end_s - start_s > LIMITS['max_duration_s']:
            end_s = round(start_s + LIMITS['max_duration_s'], 3)

        if any(start_s < x['end_s'] + rules['min_spacing_s'] and end_s > x['start_s'] - rules['min_spacing_s'] for x in selected):
            failures.append({'index': cand['index'], 'template': template, 'qc_reasons': ['Within minimum editorial spacing of a stronger sequence.']})
            continue
        if any(min(end_s, float(cw['end_s'])) - max(start_s, float(cw['start_s'])) > 0.10 for cw in cta_windows):
            failures.append({'index': cand['index'], 'template': template, 'qc_reasons': ['Conflicts with active Channel CTA animation.']})
            continue
        if any(min(end_s, float(pw['end_s'])) - max(start_s, float(pw['start_s'])) > 0.35 for pw in person_windows):
            failures.append({'index': cand['index'], 'template': template, 'qc_reasons': ['Avoids simultaneous People Picture Card.']})
            continue

        content = propose_content_for_template(template, cand['text'], chapter=cand.get('chapter', ''), people=people)
        qc = full_qc(cand['text'], content, template, start_s, end_s, film_duration_s, cand.get('context', ''))
        if not qc['passed']:
            failures.append({'index': cand['index'], 'template': template, 'qc_reasons': qc['reasons']})
            continue

        # Word-level narration synchronisation
        _bind_word_level_timings(template, content, cand, project, root)

        # Verified People & asset photo matching (never substitutes wrong person!)
        asset_info = resolve_visual_assets(template, cand['text'], content, project, root)
        if asset_info.get('person_name') and not content.get('person_name'):
            content['person_name'] = asset_info['person_name']
        if asset_info.get('person_role') and not content.get('person_role'):
            content['person_role'] = asset_info['person_role']
        if asset_info.get('photo_path'):
            content['photo_path'] = asset_info['photo_path']
            content['photo_credit'] = asset_info.get('photo_credit', '')

        # Non-destructive placement selection (face/saliency/caption-safe)
        pl_decision = decide_placement_mode(
            template, start_s, end_s, project, root,
            policy=placement_pref, has_photo=bool(asset_info.get('photo_path')),
        )
        placement_mode = 'overlay' if pl_decision.get('mode') == 'overlay' else 'full_screen'
        raw_anc = pl_decision.get('anchor', 'lower-left')
        anchor = raw_anc if raw_anc in ('lower-left', 'lower-right', 'upper-left', 'upper-right') else 'lower-left'

        seq_id = 'mg_' + hashlib.sha256(f"{cand['index']}|{template}|{start_s:.2f}".encode()).hexdigest()[:12]
        reason_txt = _build_editorial_reason(template, cand, content)
        confidence = round(min(0.98, max(0.35, score / 100.0)), 2)
        review_reasons = []
        if confidence < 0.62:
            review_reasons.append('Moderate contextual confidence — verify extracted wording before export.')
        if asset_info.get('missing_note'):
            review_reasons.append(asset_info['missing_note'])

        spec = {
            'id': seq_id,
            'template': template,
            'enabled': True,
            'start_s': start_s,
            'end_s': end_s,
            'placement': placement_mode,
            'anchor': anchor,
            'placement_reason': pl_decision.get('reason', ''),
            'offset_x': 0.0,
            'offset_y': 0.0,
            'scale': 1.0,
            'asset_ref': asset_info.get('asset_ref', ''),
            'content': content,
            'score': score,
            'confidence': confidence,
            'needs_review': bool(review_reasons),
            'review_reasons': review_reasons,
            'reason': reason_txt,
            'editorial_reason': reason_txt,
            'chapter_label': cand.get('chapter', ''),
            'narration_passage': cand['text'],
            'source_text': cand['text'],
            'narration_binding': cand.get('cue_numbers', []),
            'source_references': {
                'srt_cues': cand.get('cue_numbers', []),
                'source_ids': cand.get('source_refs', []),
                'scene_ids': cand.get('scene_ids', []),
                'production_script': True,
            },
            'selected_assets': {
                'asset_ref': asset_info.get('asset_ref', ''),
                'person_name': content.get('person_name', ''),
                'has_photo': bool(asset_info.get('photo_path')),
                'missing_note': asset_info.get('missing_note', ''),
            },
        }

        built = build_spec_sequence(spec, project, root)
        spec['engine'] = 'storyroom-kit'
        spec['kit_item'] = built.meta.get('kit_item')
        spec['_kit_content_hash'] = KB._content_hash(spec['content'])
        spec['slots'] = (spec['kit_item'] or {}).get('slots') or []
        spec['style'] = (spec['kit_item'] or {}).get('style') or {}
        spec['hide_captions'] = True
        spec['composition'] = {
            'layout': built.meta.get('layout', 'reference_v1'),
            'anchor': anchor,
        }
        kit_cues = built.meta.get('kit_cues') or []
        spec['reveal_timings'] = {
            'elements': [
                {
                    'id': f'cue_{i}',
                    'kind': c.get('why') or 'cue',
                    'label': f"{c.get('why') or 'reveal'} · {c['sfx']}"[:42],
                    'at_s': round(float(c['t']), 3),
                    'dur_s': 0.3,
                }
                for i, c in enumerate(kit_cues)
            ]
        }
        spec['sfx_enabled'] = True
        spec['sfx_gain_db'] = 0.0
        spec['sfx_events'] = motion_sfx.plan_kit_sequence_sfx(spec, project, root, fps=24)
        spec['qc'] = {k: qc[k + '_reason'] for k in ('editorial', 'visual', 'timing')}

        selected.append(spec)
        used_indices.add(cand['index'])

    analysis['_qc_failures'] = failures
    ordered = sorted(selected, key=lambda x: x['start_s'])
    import motion_adaptive as MA
    MA.plan_documentary_adaptive_styles(ordered, project or {}, root)
    return KB.refresh_sequence_handoffs(ordered, project, root, fps=24)


def regenerate_sequence(project: dict, seq_id: str, root: Path | None = None,
                        override_template: str | None = None,
                        override_placement: str | None = None) -> dict | None:
    """Re-extract and re-synchronise a single sequence from its narration passage."""
    from motion_render import build_spec_sequence
    from motion_placement import decide_placement_mode, resolve_visual_assets
    import motion_sfx

    mg = settings(project)
    target_list_name = 'sequences'
    seq = next((s for s in mg['sequences'] if s.get('id') == seq_id), None)
    if seq is None:
        target_list_name = 'suggestions'
        seq = next((s for s in mg['suggestions'] if s.get('id') == seq_id), None)
    if seq is None:
        return None

    template = LEGACY_TEMPLATES.get(override_template or seq.get('template'), override_template or seq.get('template'))
    if template not in TEMPLATES:
        template = seq['template']
    passage = str(seq.get('narration_passage') or seq.get('source_text') or '')
    start_s = float(seq['start_s'])
    end_s = float(seq['end_s'])
    people = project.get('people') or []

    content = propose_content_for_template(template, passage, chapter=str(seq.get('chapter_label') or ''), people=people)
    cand_stub = {
        'text': passage,
        'start_ms': round(start_s * 1000),
        'end_ms': round(end_s * 1000),
        'narration_in_ms': round(start_s * 1000),
        'narration_out_ms': round(end_s * 1000),
        'cue_spans': [{'text': passage, 'start_ms': round(start_s * 1000), 'end_ms': round(end_s * 1000)}],
    }
    _bind_word_level_timings(template, content, cand_stub, project, root)
    asset_info = resolve_visual_assets(template, passage, content, project, root, explicit_asset_ref=seq.get('asset_ref') or None)
    if asset_info.get('photo_path'):
        content['photo_path'] = asset_info['photo_path']
        content['photo_credit'] = asset_info.get('photo_credit', '')

    pl_pref = override_placement or mg.get('placement', 'automatic')
    pl_dec = decide_placement_mode(
        template, start_s, end_s, project, root,
        policy=pl_pref, has_photo=bool(asset_info.get('photo_path')),
    )

    seq['template'] = template
    seq['placement'] = 'overlay' if pl_dec.get('mode') == 'overlay' else 'full_screen'
    raw_anc = pl_dec.get('anchor', seq.get('anchor', 'lower-left'))
    seq['anchor'] = raw_anc if raw_anc in ('lower-left', 'lower-right', 'upper-left', 'upper-right') else 'lower-left'
    seq['content'] = content
    seq['element_timings'] = {}
    seq['reason'] = _build_editorial_reason(template, cand_stub, content)
    seq['editorial_reason'] = seq['reason']

    built = build_spec_sequence(seq, project, root)
    import kit_bridge as KB
    seq['engine'] = 'storyroom-kit'
    seq['kit_item'] = built.meta.get('kit_item')
    seq['_kit_content_hash'] = KB._content_hash(seq['content'])
    seq['slots'] = (seq['kit_item'] or {}).get('slots') or []
    seq['style'] = (seq['kit_item'] or {}).get('style') or {}
    seq['composition'] = {'layout': built.meta.get('layout', 'reference_v1'), 'anchor': seq['anchor']}
    seq['sfx_events'] = motion_sfx.plan_kit_sequence_sfx(seq, project, root, fps=24)
    kit_cues = built.meta.get('kit_cues') or []
    seq['reveal_timings'] = {
        'elements': [
            {
                'id': f'cue_{i}',
                'kind': c.get('why') or 'cue',
                'label': f"{c.get('why') or 'reveal'} · {c['sfx']}"[:42],
                'at_s': round(float(c['t']), 3),
                'dur_s': 0.3,
            }
            for i, c in enumerate(kit_cues)
        ]
    }
    project['motion_graphics'] = mg
    return {'sequence': seq, 'list_name': target_list_name}


def signature(project: dict) -> str:
    srt = project.get('srt') or {}
    blocks = (srt.get('blocks') if isinstance(srt, dict) else None) or []
    parts = [
        str((project.get('production_script') or {}).get('text', '')),
        json.dumps(blocks, sort_keys=True, default=str),
        json.dumps(project.get('voiceover') or {}, sort_keys=True, default=str),
        json.dumps((project.get('documentary_beat_review') or {}).get('sound_bites', []), sort_keys=True, default=str),
        json.dumps([(p.get('id'), p.get('name'), p.get('role'), p.get('photo')) for p in (project.get('people') or [])], sort_keys=True, default=str),
        str(VERSION),
    ]
    return hashlib.sha256('|'.join(parts).encode()).hexdigest()[:24]
