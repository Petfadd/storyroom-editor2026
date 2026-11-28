"""Six Master-Reference Cinematic Motion Graphics Compositions for Storyroom.

Faithfully reproduces all six reference categories from `all-six-demos.mp4` using
dynamic, resolution-independent, independently editable and word-timed `Element` layers:
  01. investigative_findings  — Midnight-navy grid, gold-accented portrait & briefing rows
  02. chronological_timeline  — Charcoal horizontal axis, anchor bracket, dates & photo cards
  03. conflicting_accounts    — Warm/cool 50/50 split screen, inline highlights & ≠ badge
  04. legal_proceedings       — Ruled parchment docket, crimson court header & rubber stamp
  05. evidence_analysis       — Forensic teal HUD, E01..E04 cards & progressive node schematic
  06. case_turning_point      — Two-phase B&W portrait tension question -> crimson pivot reveal

Also supports non-occluding contextual `overlay` compositions for footage-primary moments.
"""
from __future__ import annotations

from motion_templates import Element, Sequence, rel

LEGACY_ALIASES = {
    'contradictory_statements': 'conflicting_accounts',
    'contradiction_comparison': 'conflicting_accounts',
    'legal_outcome': 'legal_proceedings',
    'legal_status': 'legal_proceedings',
    'court_filing': 'legal_proceedings',
    'key_findings': 'investigative_findings',
    'timeline_reconstruction': 'chronological_timeline',
    'turning_point': 'case_turning_point',
    'transcript_911': 'audio_transcript',
    'text_message_exchange': 'message_thread',
    'location_corridor': 'location_distance',
    'financial_flow': 'financial_trail',
}

ALL_CATEGORIES = (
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


def canonical_template(template_id: str) -> str:
    return LEGACY_ALIASES.get(template_id, template_id)


def get_available_layouts(template_id: str) -> list[str]:
    t = canonical_template(template_id)
    if t in ALL_CATEGORIES:
        return ['reference_v1', 'overlay_card']
    return ['reference_v1']


def _build_kit_ext_sequence(canon: str, content: dict, duration_s: float) -> Sequence:
    """Build a native `storyroom-kit` (`truecrime_ext`) `Sequence` with full `Element` layer metadata."""
    import kit_bridge as KB
    kit = KB.load_kit()
    spec = {
        'id': f'ext_{canon}',
        'template': canon,
        'start_s': 0.0,
        'end_s': max(3.0, float(duration_s)),
        'placement': 'full_screen',
        'content': content,
    }
    kit_item, g_obj, cues_list, kit_files, kit_folder = KB.build_kit_graphic_and_cues(spec, project={}, root=None, fps=24)
    title = str(content.get('subject') or content.get('headline') or content.get('speaker') or content.get('corridor') or canon.replace('_', ' ').title())
    els = [
        Element('panel', rel(0.08, 0.12, 0.84, 0.76), text='', style={'element_id': 'plate'}, t_in=0.0, anim_in='fade', anim_in_dur=0.28),
        Element('kicker', rel(0.12, 0.16, 0.50, 0.05), text=canon.upper(), style={'element_id': 'kicker'}, t_in=0.10, anim_in='fade', anim_in_dur=0.24),
        Element('headline', rel(0.12, 0.22, 0.70, 0.10), text=title, style={'element_id': 'headline'}, t_in=0.25, anim_in='slide_up', anim_in_dur=0.30),
        Element('body', rel(0.12, 0.40, 0.76, 0.35), text=title, style={'element_id': 'body'}, t_in=0.65, anim_in='fade', anim_in_dur=0.30),
    ]
    seq = Sequence(canon, duration_s, title=title, elements=els, meta={
        'layout': 'reference_v1',
        'reference_category': canon,
        'engine': 'storyroom-kit',
        'kit_fps': 24,
        'kit_item': kit_item,
        'kit_files': kit_files,
        'kit_folder': kit_folder,
        'kit_cues': cues_list,
        'transparent': bool(kit.G.see_through(kit_item)),
    })
    seq._cached_kit_graphic = (24, g_obj)
    return seq


def build_sequence_with_layout(template_id: str, content: dict, duration_s: float,
                               layout: str | None = None,
                               placement: str = 'full_screen',
                               anchor: str = 'lower-left') -> Sequence:
    canon = canonical_template(template_id)
    duration_s = max(0.5, float(duration_s))
    content = dict(content or {})

    if layout == 'overlay_card' or placement == 'overlay':
        return _build_contextual_overlay(canon, content, duration_s, anchor=anchor)

    if canon in ('person_dossier', 'audio_transcript', 'message_thread', 'location_distance', 'financial_trail'):
        return _build_kit_ext_sequence(canon, content, duration_s)

    builders = {
        'investigative_findings': _build_01_investigative_findings,
        'chronological_timeline': _build_02_chronological_timeline,
        'conflicting_accounts': _build_03_conflicting_accounts,
        'legal_proceedings': _build_04_legal_proceedings,
        'evidence_analysis': _build_05_evidence_analysis,
        'case_turning_point': _build_06_case_turning_point,
    }
    builder = builders.get(canon)
    if not builder:
        raise ValueError(f'Unknown motion graphics template: {template_id}')
    return builder(content, duration_s)


def _stagger(index: int, count: int, duration_s: float, lead: float = 0.55, tail: float = 0.75) -> float:
    usable = max(0.25, duration_s - lead - tail)
    step = usable / max(1, count)
    return round(min(max(0.0, duration_s - 0.18), lead + index * step), 3)


def _timed(timings: list | None, idx: int, fallback: float, duration_s: float) -> float:
    if isinstance(timings, list) and idx < len(timings):
        try:
            v = float(timings[idx])
            return round(min(max(0.0, v), max(0.0, duration_s - 0.15)), 3)
        except (TypeError, ValueError):
            pass
    return round(min(max(0.0, fallback), max(0.0, duration_s - 0.15)), 3)


# ==============================================================================
# CATEGORY 01 — INVESTIGATIVE FINDINGS
# ==============================================================================

def _build_01_investigative_findings(content: dict, duration_s: float) -> Sequence:
    els: list[Element] = []
    photo_path = content.get('photo_path') or ''
    person_name = str(content.get('person_name') or '').strip()
    person_role = str(content.get('person_role') or '').strip()
    has_left_panel = bool(photo_path or person_name)

    item_times = content.get('item_timings')
    findings_raw = list(content.get('findings') or [])[:4]
    findings = []
    for i, item in enumerate(findings_raw):
        if isinstance(item, dict):
            findings.append({
                'title': str(item.get('title') or item.get('text') or '').strip(),
                'subline': str(item.get('subline') or item.get('attribution') or '').strip(),
                'status': str(item.get('status') or 'DOCUMENTED').strip().upper(),
            })
        else:
            txt = str(item).strip()
            findings.append({'title': txt, 'subline': '', 'status': 'DOCUMENTED'})

    # Left portrait card when person or photo is documented
    if has_left_panel:
        els.append(Element(
            'findings_portrait', rel(0.052, 0.068, 0.342, 0.852),
            text=person_name,
            style={
                'element_id': 'portrait_panel',
                'photo_path': photo_path,
                'photo_credit': str(content.get('photo_credit') or (f'CASE RECORD · {person_name.upper()}' if photo_path else '')),
                'person_role': person_role or 'INVESTIGATOR',
                'sfx_event': 'panel_entry',
                'sfx_label': 'Briefing panel entrance',
            },
            t_in=0.0, anim_in='slide_left', anim_in_dur=0.45,
        ))
        rx, rw = 0.438, 0.512
    else:
        els.append(Element(
            'accent_bar_v', rel(0.058, 0.075, 0.004, 0.845),
            style={'element_id': 'dossier_rule', 'color': '#DFAA3E', 'sfx_event': 'panel_entry', 'sfx_label': 'Briefing entrance'},
            t_in=0.0, anim_in='timeline_grow', anim_in_dur=0.42,
        ))
        rx, rw = 0.088, 0.858

    kicker = str(content.get('kicker') or 'INVESTIGATIVE FINDINGS').strip()
    title = str(content.get('title') or 'KEY INVESTIGATIVE FINDINGS').strip()
    subkicker = str(content.get('subkicker') or content.get('source_label') or 'DOCUMENTED CASE REVIEW').strip()

    els.append(Element(
        'kicker', rel(rx, 0.068, rw, 0.032), text=kicker,
        style={'element_id': 'kicker', 'font_kind': 'mono', 'size_ratio': 0.020, 'color': '#9AA8BE',
               'uppercase': True, 'letter_spacing_em': 0.16, 'max_lines': 1},
        t_in=0.04, anim_in='fade', anim_in_dur=0.32,
    ))
    els.append(Element(
        'title', rel(rx, 0.106, rw, 0.098), text=title,
        style={'element_id': 'title', 'font_kind': 'condensed', 'size_ratio': 0.076, 'color': '#F4F6FA',
               'uppercase': True, 'max_lines': 1},
        t_in=0.12, anim_in='mask_wipe', anim_in_dur=0.44,
    ))
    els.append(Element(
        'kicker', rel(rx, 0.212, rw, 0.028), text=subkicker,
        style={'element_id': 'subkicker', 'font_kind': 'mono', 'size_ratio': 0.018, 'color': '#E2AC42',
               'uppercase': True, 'letter_spacing_em': 0.13, 'max_lines': 1},
        t_in=0.22, anim_in='fade', anim_in_dur=0.32,
    ))
    els.append(Element(
        'divider', rel(rx, 0.250, rw, 0.002),
        style={'element_id': 'top_rule', 'color': '#1F304B'},
        t_in=0.25, anim_in='line_draw', anim_in_dur=0.40,
    ))

    quote = str(content.get('quote') or '').strip()
    quote_attr = str(content.get('quote_attribution') or '').strip()
    rows_bottom = 0.785 if quote else 0.905
    n_f = max(1, len(findings))
    row_step = min(0.132, (rows_bottom - 0.275) / n_f)

    for i, f in enumerate(findings):
        at = _timed(item_times, i, _stagger(i, n_f + (1 if quote else 0), duration_s, lead=0.52, tail=0.75), duration_s)
        ry = 0.275 + i * row_step
        badge_style = _findings_badge_kind(f['status'])
        els.append(Element(
            'finding_row', rel(rx, ry, rw, row_step * 0.94),
            text=f['title'],
            style={
                'element_id': f'finding_{i + 1}',
                'index_label': f'{i + 1:02d}',
                'subline': f['subline'],
                'status_text': f['status'],
                'badge_kind': badge_style,
                'sfx_event': 'finding_reveal',
                'sfx_label': f'Finding {i + 1} reveal',
            },
            t_in=at, anim_in='rise', anim_in_dur=0.38,
        ))
        els.append(Element(
            'finding_badge', rel(rx + rw - 0.135, ry + 0.012, 0.135, 0.048),
            text=f['status'],
            style={
                'element_id': f'status_{i + 1}',
                'badge_kind': badge_style,
                'sfx_event': 'status_pop',
                'sfx_label': f'Status indicator {i + 1}',
            },
            t_in=min(duration_s - 0.1, at + 0.16), anim_in='scale_in', anim_in_dur=0.28,
        ))

    if quote:
        q_at = _timed(content.get('quote_timing'), 0, max(0.65, duration_s - max(1.4, duration_s * 0.22)), duration_s)
        els.append(Element(
            'quote_block', rel(rx, 0.822, rw, 0.108),
            text=quote,
            style={
                'element_id': 'quote',
                'attribution': quote_attr,
                'bar_color': '#E2AC42',
                'text_color': '#F3F5F8',
                'attr_color': '#8D9BB0',
                'sfx_event': 'finding_reveal',
                'sfx_label': 'Attributed quotation reveal',
            },
            t_in=q_at, anim_in='mask_wipe', anim_in_dur=0.48,
        ))

    return Sequence('investigative_findings', duration_s, title=title, elements=els,
                    meta={'layout': 'reference_v1', 'reference_category': 'investigative_findings',
                          'findings': len(findings), 'has_photo': bool(photo_path)})


def _findings_badge_kind(status: str) -> str:
    s = status.upper()
    if any(k in s for k in ('NO INDICATION', 'RULED OUT', 'NONE', 'EXCLUDED', 'DISPROVED', 'FALSE')):
        return 'slate_outline'
    if any(k in s for k in ('NOT ANNOUNCED', 'UNRESOLVED', 'UNKNOWN', 'OPEN', 'PENDING', 'UNCONFIRMED', 'DISPUTED', 'NEVER DISCLOSED')):
        return 'rose_outline'
    return 'gold_fill'


# ==============================================================================
# CATEGORY 02 — CHRONOLOGICAL TIMELINE
# ==============================================================================

def _build_02_chronological_timeline(content: dict, duration_s: float) -> Sequence:
    els: list[Element] = []
    events = list(content.get('events') or [])[:5]
    anchor_ev = content.get('anchor_event')  # Optional {'date': 'OCT 29', 'label': 'THE SHOOTING', 'bracket_label': 'ONE WEEK AFTER', 'to_index': 1}
    item_times = content.get('item_timings')
    event_photos = content.get('event_photos') or {}

    kicker = str(content.get('kicker') or 'CASE CHRONOLOGY').strip()
    title = str(content.get('title') or 'CHRONOLOGICAL SEQUENCE OF EVENTS').strip()
    date_span = str(content.get('date_span') or '').strip()
    if not date_span and len(events) >= 2:
        d0 = str(events[0].get('date') or '').strip()
        d1 = str(events[-1].get('date') or '').strip()
        if d0 and d1:
            date_span = f'{d0} — {d1}'

    els.append(Element(
        'kicker', rel(0.062, 0.066, 0.50, 0.030), text=kicker,
        style={'element_id': 'kicker', 'font_kind': 'mono', 'size_ratio': 0.020, 'color': '#D94444',
               'uppercase': True, 'letter_spacing_em': 0.16, 'max_lines': 1},
        t_in=0.0, anim_in='fade', anim_in_dur=0.30,
    ))
    els.append(Element(
        'title', rel(0.062, 0.104, 0.68, 0.088), text=title,
        style={'element_id': 'title', 'font_kind': 'condensed', 'size_ratio': 0.066, 'color': '#F4F5F7',
               'uppercase': True, 'max_lines': 1},
        t_in=0.08, anim_in='mask_wipe', anim_in_dur=0.42,
    ))
    if date_span:
        els.append(Element(
            'kicker', rel(0.70, 0.072, 0.238, 0.028), text=date_span,
            style={'element_id': 'date_span', 'font_kind': 'mono', 'size_ratio': 0.018, 'color': '#8D9199',
                   'uppercase': True, 'align': 'right', 'letter_spacing_em': 0.10, 'max_lines': 1},
            t_in=0.14, anim_in='fade', anim_in_dur=0.35,
        ))

    axis_y = 0.504
    has_anchor = isinstance(anchor_ev, dict) and bool(anchor_ev.get('date'))
    main_x0 = 0.248 if has_anchor else 0.068
    main_w = (0.938 - main_x0)

    # Main axis line draws across
    els.append(Element(
        'timeline_axis', rel(0.062 if has_anchor else main_x0, axis_y, 0.876 if has_anchor else main_w, 0.003),
        style={
            'element_id': 'timeline_axis',
            'color': '#8A8E96',
            'has_break': has_anchor,
            'break_x': 0.212,
            'sfx_event': 'line_sweep',
            'sfx_label': 'Timeline axis sweep',
        },
        t_in=0.22, anim_in='line_draw', anim_in_dur=min(0.85, duration_s * 0.25),
    ))

    n = max(1, len(events))
    col_w = main_w / n

    if has_anchor:
        anc_t = _timed(content.get('anchor_timing'), 0, 0.35, duration_s)
        target_idx = min(n - 1, int(anchor_ev.get('to_index', min(1, n - 1))))
        target_x = main_x0 + target_idx * col_w + 0.032
        els.append(Element(
            'timeline_anchor', rel(0.062, 0.315, target_x - 0.062 + 0.02, 0.365),
            text=str(anchor_ev.get('date') or '').upper(),
            style={
                'element_id': 'anchor_event',
                'sublabel': str(anchor_ev.get('label') or '').upper(),
                'bracket_label': str(anchor_ev.get('bracket_label') or '').upper(),
                'node_x_rel': 0.112,
                'target_x_rel': target_x,
                'axis_y_rel': axis_y,
                'sfx_event': 'date_tick',
                'sfx_label': 'Anchor date marker',
            },
            t_in=anc_t, anim_in='fade', anim_in_dur=0.40,
        ))

    for i, ev in enumerate(events):
        at = _timed(item_times, i, _stagger(i, n, duration_s, lead=0.48, tail=0.65), duration_s)
        cx = main_x0 + i * col_w
        cw = col_w - 0.022
        ev_photo = event_photos.get(i) or event_photos.get(str(i)) or {}
        photo_p = ev.get('photo_path') or ev_photo.get('path') or ''
        photo_c = ev.get('photo_credit') or ev_photo.get('credit') or ''

        els.append(Element(
            'timeline_node', rel(cx, 0.375, cw, 0.545),
            text=str(ev.get('date') or '').strip(),
            style={
                'element_id': f'event_{i + 1}',
                'event_text': str(ev.get('event') or '').strip(),
                'detail_text': str(ev.get('detail') or ev.get('relationship') or '').strip(),
                'photo_path': photo_p,
                'photo_credit': photo_c,
                'axis_y_rel': axis_y,
                'sfx_event': 'date_tick',
                'sfx_label': f"Date marker · {ev.get('date', i + 1)}",
            },
            t_in=at, anim_in='rise', anim_in_dur=0.38,
        ))

    return Sequence('chronological_timeline', duration_s, title=title, elements=els,
                    meta={'layout': 'reference_v1', 'reference_category': 'chronological_timeline',
                          'events': len(events)})


# ==============================================================================
# CATEGORY 03 — CONFLICTING ACCOUNTS
# ==============================================================================

def _build_03_conflicting_accounts(content: dict, duration_s: float) -> Sequence:
    els: list[Element] = []
    left_hdr = str(content.get('verified_label') or content.get('first_header') or 'FIRST DOCUMENTED ACCOUNT').strip()
    right_hdr = str(content.get('conflicting_label') or content.get('second_header') or 'CONTRASTING ACCOUNT').strip()

    left_speaker = str(content.get('first_speaker') or 'ACCOUNT A').strip()
    right_speaker = str(content.get('second_speaker') or 'ACCOUNT B').strip()
    left_text = str(content.get('verified') or content.get('first_account') or '').strip()
    right_text = str(content.get('conflicting') or content.get('second_account') or '').strip()
    left_quote = str(content.get('first_quote') or '').strip()
    left_quote_lbl = str(content.get('first_quote_label') or '').strip()
    right_sub_speaker = str(content.get('second_sub_speaker') or '').strip()
    right_sub_text = str(content.get('second_sub_account') or '').strip()
    highlights = list(content.get('highlights') or ['did not', 'never', 'no record', 'no such', 'contrary', 'denied'])

    t_left = _timed(content.get('item_timings'), 0, 0.35, duration_s)
    t_right = _timed(content.get('item_timings'), 1, max(0.85, duration_s * 0.38), duration_s)
    t_cmp = _timed(content.get('item_timings'), 2, max(1.15, duration_s * 0.72), duration_s)

    # Panel headers & colored hairlines
    els.append(Element(
        'conflict_header', rel(0.058, 0.068, 0.388, 0.042), text=left_hdr,
        style={'element_id': 'left_header', 'color': '#D99B52', 'rule_color': '#5C4226',
               'sfx_event': 'panel_entry', 'sfx_label': 'Split-panel entrance'},
        t_in=0.0, anim_in='slide_left', anim_in_dur=0.40,
    ))
    els.append(Element(
        'conflict_header', rel(0.554, 0.068, 0.388, 0.042), text=right_hdr,
        style={'element_id': 'right_header', 'color': '#6FA8DC', 'rule_color': '#234260'},
        t_in=0.06, anim_in='slide_right', anim_in_dur=0.40,
    ))

    # Left speaker + statement
    els.append(Element(
        'conflict_statement', rel(0.058, 0.148, 0.385, 0.42),
        text=left_text,
        style={
            'element_id': 'left_account',
            'speaker': left_speaker,
            'speaker_color': '#D99B52',
            'highlight_color': '#EAB065',
            'highlights': highlights,
            'avatar_path': content.get('left_photo_path') or '',
            'sfx_event': 'word_highlight',
            'sfx_label': 'First account statement',
        },
        t_in=t_left, anim_in='mask_wipe', anim_in_dur=0.46,
    ))

    if left_quote:
        els.append(Element(
            'quote_block', rel(0.058, 0.615, 0.375, 0.24),
            text=left_quote,
            style={
                'element_id': 'left_quote',
                'kicker_above': left_quote_lbl or 'DOCUMENTED STATEMENT',
                'bar_color': '#D99B52',
                'text_color': '#F2E8DA',
                'attr_color': '#B89D7A',
            },
            t_in=min(duration_s - 0.2, t_left + 0.32), anim_in='fade', anim_in_dur=0.42,
        ))

    # Right speaker + statement
    els.append(Element(
        'conflict_statement', rel(0.554, 0.148, 0.388, 0.34 if right_sub_text else 0.62),
        text=right_text,
        style={
            'element_id': 'right_account',
            'speaker': right_speaker,
            'speaker_color': '#6FA8DC',
            'highlight_color': '#7AB8F5',
            'highlights': highlights,
            'avatar_path': content.get('right_photo_path') or content.get('photo_path') or '',
            'sfx_event': 'word_highlight',
            'sfx_label': 'Contrasting account highlight',
        },
        t_in=t_right, anim_in='mask_wipe', anim_in_dur=0.46,
    ))

    if right_sub_text:
        els.append(Element(
            'conflict_statement', rel(0.554, 0.515, 0.388, 0.38),
            text=right_sub_text,
            style={
                'element_id': 'right_sub_account',
                'speaker': right_sub_speaker or 'CORROBORATING RECORD',
                'speaker_color': '#6FA8DC',
                'highlight_color': '#7AB8F5',
                'highlights': highlights,
            },
            t_in=min(duration_s - 0.25, t_right + 0.38), anim_in='mask_wipe', anim_in_dur=0.46,
        ))

    # Center ≠ comparison badge
    els.append(Element(
        'compare_badge', rel(0.464, 0.595, 0.072, 0.128), text='≠',
        style={
            'element_id': 'compare_symbol',
            'sfx_event': 'comparison_hit',
            'sfx_label': 'Contradiction symbol impact',
        },
        t_in=t_cmp, anim_in='scale_in', anim_in_dur=0.32,
    ))

    return Sequence('conflicting_accounts', duration_s, title=f'{left_hdr} vs {right_hdr}', elements=els,
                    meta={'layout': 'reference_v1', 'reference_category': 'conflicting_accounts'})


# ==============================================================================
# CATEGORY 04 — LEGAL PROCEEDINGS
# ==============================================================================

def _build_04_legal_proceedings(content: dict, duration_s: float) -> Sequence:
    els: list[Element] = []
    court = str(content.get('court') or 'CRIMINAL COURT').strip()
    proceeding_date = str(content.get('proceeding') or content.get('date') or '').strip()
    defendant = str(content.get('defendant') or 'DEFENDANT').strip()
    charges = [str(c).strip() for c in (content.get('charges') or []) if str(c).strip()][:5]
    source_note = str(content.get('source_note') or '').strip()
    judge_or_plea = str(content.get('judge') or content.get('sentencing') or '').strip()
    judge_label = str(content.get('judge_label') or ('BEFORE' if content.get('judge') else 'SENTENCING' if content.get('sentencing') else '')).strip()
    stamp_main = str(content.get('stamp') or content.get('verdict') or content.get('status') or '').strip()
    stamp_sub = str(content.get('stamp_sub') or '').strip()
    photo_path = content.get('photo_path') or ''
    photo_caption = str(content.get('location') or content.get('photo_caption') or court).strip()
    photo_credit = str(content.get('photo_credit') or '').strip()
    item_times = content.get('item_timings')

    # Top crimson court header banner
    els.append(Element(
        'legal_header', rel(0.0, 0.0, 1.0, 0.115), text=court,
        style={
            'element_id': 'court_header',
            'right_meta': proceeding_date,
            'sfx_event': 'paper_reveal',
            'sfx_label': 'Court filing reveal',
        },
        t_in=0.0, anim_in='fade', anim_in_dur=0.35,
    ))

    # Left courthouse photo polaroid OR archival court docket seal card
    els.append(Element(
        'legal_photo_card', rel(0.062, 0.185, 0.295, 0.625), text=photo_caption,
        style={
            'element_id': 'courthouse_card',
            'photo_path': photo_path,
            'photo_credit': photo_credit,
            'court_name': court,
        },
        t_in=0.14, anim_in='rise', anim_in_dur=0.42,
    ))

    # Right docket: DEFENDANT row
    dx, dw = 0.412, 0.530
    els.append(Element(
        'legal_docket_row', rel(dx, 0.175, dw, 0.065), text=defendant,
        style={'element_id': 'defendant_row', 'label': 'DEFENDANT', 'has_rule': True},
        t_in=0.24, anim_in='mask_wipe', anim_in_dur=0.38,
    ))

    # CHARGES header + numbered formal serif charges
    if charges:
        els.append(Element(
            'kicker', rel(dx, 0.268, 0.25, 0.028), text='CHARGES',
            style={'element_id': 'charges_label', 'font_kind': 'mono', 'size_ratio': 0.017,
                   'color': '#8F2923', 'uppercase': True, 'letter_spacing_em': 0.14, 'max_lines': 1},
            t_in=0.36, anim_in='fade', anim_in_dur=0.28,
        ))
        n_c = len(charges)
        c_step = min(0.072, 0.30 / max(1, n_c))
        for i, ch in enumerate(charges):
            at = _timed(item_times, i, _stagger(i, n_c + 1, duration_s, lead=0.48, tail=1.15), duration_s)
            els.append(Element(
                'legal_charge_item', rel(dx, 0.312 + i * c_step, dw, c_step * 0.92),
                text=ch,
                style={
                    'element_id': f'charge_{i + 1}',
                    'number': str(i + 1),
                    'sfx_event': 'charge_tick',
                    'sfx_label': f'Charge {i + 1} reveal',
                },
                t_in=at, anim_in='typewriter', anim_in_dur=0.36,
            ))
        after_y = 0.312 + n_c * c_step + 0.012
        if source_note:
            els.append(Element(
                'kicker', rel(dx + 0.032, after_y, dw - 0.032, 0.028), text=f'— {source_note}',
                style={'element_id': 'source_note', 'font_kind': 'mono', 'size_ratio': 0.016,
                       'color': '#6E655B', 'uppercase': True, 'letter_spacing_em': 0.08, 'max_lines': 1},
                t_in=min(duration_s - 0.4, _stagger(n_c - 1, n_c + 1, duration_s) + 0.25), anim_in='fade', anim_in_dur=0.30,
            ))
            after_y += 0.038
    else:
        after_y = 0.285

    if judge_or_plea:
        j_at = _timed(content.get('judge_timing'), 0, max(0.65, duration_s * 0.62), duration_s)
        els.append(Element(
            'legal_docket_row', rel(dx, min(0.64, after_y + 0.015), dw, 0.068), text=judge_or_plea,
            style={'element_id': 'secondary_docket', 'label': judge_label or 'PROCEEDING', 'top_rule': True},
            t_in=j_at, anim_in='mask_wipe', anim_in_dur=0.40,
        ))

    if stamp_main:
        s_at = _timed(content.get('stamp_timing'), 0, max(0.85, duration_s - max(1.15, duration_s * 0.22)), duration_s)
        els.append(Element(
            'legal_stamp', rel(0.625, 0.745, 0.295, 0.195), text=stamp_main,
            style={
                'element_id': 'legal_stamp',
                'subtext': stamp_sub,
                'angle_deg': -6.0,
                'sfx_event': 'stamp_contact',
                'sfx_label': f'Legal stamp · {stamp_main}',
            },
            t_in=s_at, anim_in='stamp_slam', anim_in_dur=0.28,
        ))

    return Sequence('legal_proceedings', duration_s, title=court, elements=els,
                    meta={'layout': 'reference_v1', 'reference_category': 'legal_proceedings',
                          'charges': len(charges), 'has_stamp': bool(stamp_main)})


# ==============================================================================
# CATEGORY 05 — EVIDENCE ANALYSIS
# ==============================================================================

def _build_05_evidence_analysis(content: dict, duration_s: float) -> Sequence:
    els: list[Element] = []
    kicker = str(content.get('kicker') or 'EVIDENCE ANALYSIS').strip()
    source_hud = str(content.get('source_label') or 'SOURCE: DOCUMENTED CASE RECORD').strip()
    raw_items = list(content.get('evidence') or content.get('findings') or [])[:3]
    nodes_raw = list(content.get('connections') or content.get('nodes') or [])[:4]
    photo_path = content.get('photo_path') or ''
    photo_caption = str(content.get('subject') or content.get('photo_caption') or '').strip()
    photo_credit = str(content.get('photo_credit') or '').strip()
    item_times = content.get('item_timings')
    node_times = content.get('node_timings')

    # Top forensic HUD bar
    els.append(Element(
        'evidence_hud', rel(0.0, 0.0, 1.0, 0.068), text=kicker,
        style={'element_id': 'hud_bar', 'right_meta': source_hud},
        t_in=0.0, anim_in='fade', anim_in_dur=0.30,
    ))
    els.append(Element(
        'kicker', rel(0.045, 0.092, 0.35, 0.026), text='EVIDENCE LOG',
        style={'element_id': 'log_label', 'font_kind': 'mono', 'size_ratio': 0.016,
               'color': '#7A99A0', 'uppercase': True, 'letter_spacing_em': 0.14, 'max_lines': 1},
        t_in=0.10, anim_in='fade', anim_in_dur=0.28,
    ))

    # Left column: E01..E03 Forensic Evidence Cards
    cards = []
    for i, item in enumerate(raw_items):
        if isinstance(item, dict):
            cards.append({
                'code': str(item.get('code') or f'E{i + 1:02d}'),
                'title': str(item.get('title') or item.get('text') or '').strip(),
                'desc': str(item.get('description') or item.get('detail') or '').strip(),
                'status': str(item.get('status') or 'DOCUMENTED').strip().upper(),
            })
        else:
            cards.append({'code': f'E{i + 1:02d}', 'title': str(item).strip(), 'desc': '', 'status': 'DOCUMENTED'})

    n_cards = max(1, len(cards))
    for i, c in enumerate(cards):
        at = _timed(item_times, i, _stagger(i, n_cards + max(1, len(nodes_raw)), duration_s, lead=0.38, tail=0.85), duration_s)
        cy = 0.135 + i * 0.258
        is_warn = any(w in c['status'] for w in ('NOT RECOVERED', 'MISSING', 'UNVERIFIED', 'DISPUTED', 'UNKNOWN'))
        els.append(Element(
            'evidence_card', rel(0.045, cy, 0.398, 0.228), text=c['title'],
            style={
                'element_id': f"ev_card_{i + 1}",
                'code': c['code'],
                'description': c['desc'],
                'status_text': c['status'],
                'status_warn': is_warn,
                'sfx_event': 'card_pop',
                'sfx_label': f"Evidence card {c['code']}",
            },
            t_in=at, anim_in='slide_left', anim_in_dur=0.38,
        ))
        els.append(Element(
            'evidence_status_ping', rel(0.24, cy + 0.17, 0.19, 0.04), text=c['status'],
            style={'element_id': f"ev_status_{i + 1}", 'sfx_event': 'status_click', 'sfx_label': f"{c['code']} status"},
            t_in=min(duration_s - 0.1, at + 0.18), anim_in='fade', anim_in_dur=0.22,
        ))

    # Right column: Progressive Relationship / Route Schematic
    if not nodes_raw and cards:
        nodes_raw = [
            {'title': c['title'][:36], 'detail': c['status'], 'terminal': (idx == len(cards) - 1 and len(cards) > 1)}
            for idx, c in enumerate(cards)
        ]

    if nodes_raw:
        chain_hdr = str(content.get('chain_header') or 'ESTABLISHED CONNECTIONS · SCHEMATIC').strip()
        els.append(Element(
            'kicker', rel(0.495, 0.092, 0.455, 0.026), text=chain_hdr,
            style={'element_id': 'chain_label', 'font_kind': 'mono', 'size_ratio': 0.016,
                   'color': '#7A99A0', 'uppercase': True, 'letter_spacing_em': 0.12, 'max_lines': 1},
            t_in=0.25, anim_in='fade', anim_in_dur=0.30,
        ))

        n_nodes = len(nodes_raw)
        # Coordinates matching Demo 05's clean vertical chain + diagonal final hop!
        coords = []
        for idx in range(n_nodes):
            if idx == n_nodes - 1 and n_nodes >= 3:
                coords.append((0.795 if not photo_path else 0.745, 0.845))
            else:
                coords.append((0.525, 0.185 + idx * min(0.225, 0.56 / max(1, n_nodes - 1 if n_nodes > 1 else 1))))

        for idx, nd in enumerate(nodes_raw):
            nd_dict = nd if isinstance(nd, dict) else {'title': str(nd), 'detail': ''}
            at = _timed(node_times, idx, _stagger(len(cards) + idx, len(cards) + n_nodes, duration_s, lead=0.50, tail=0.65), duration_s)
            nx, ny = coords[idx]
            prev_xy = coords[idx - 1] if idx > 0 else None
            is_term = bool(nd_dict.get('terminal') or (idx == n_nodes - 1 and 'TRACKED' in str(nd_dict.get('detail', '')).upper()))
            els.append(Element(
                'evidence_node', rel(0.495, 0.14, 0.46, 0.78), text=str(nd_dict.get('title') or '').strip(),
                style={
                    'element_id': f'node_{idx + 1}',
                    'detail': str(nd_dict.get('detail') or '').strip(),
                    'badge': str(nd_dict.get('badge') or '').strip(),
                    'nx': nx, 'ny': ny,
                    'prev_x': prev_xy[0] if prev_xy else None,
                    'prev_y': prev_xy[1] if prev_xy else None,
                    'is_terminal': is_term,
                    'max_text_w': 0.23 if (photo_path and ny > 0.32 and ny < 0.78) else 0.38,
                    'sfx_event': 'connection_sweep' if prev_xy else 'status_click',
                    'sfx_label': f"Connection · {nd_dict.get('title', idx + 1)}",
                },
                t_in=at, anim_in='line_draw', anim_in_dur=0.42,
            ))

    if photo_path:
        els.append(Element(
            'evidence_photo', rel(0.795, 0.365, 0.148, 0.375), text=photo_caption,
            style={
                'element_id': 'evidence_photo',
                'photo_path': photo_path,
                'photo_credit': photo_credit,
            },
            t_in=min(duration_s - 0.3, duration_s * 0.48), anim_in='fade', anim_in_dur=0.42,
        ))

    return Sequence('evidence_analysis', duration_s, title=kicker, elements=els,
                    meta={'layout': 'reference_v1', 'reference_category': 'evidence_analysis',
                          'cards': len(cards), 'nodes': len(nodes_raw)})


# ==============================================================================
# CATEGORY 06 — CASE TURNING POINT
# ==============================================================================

def _build_06_case_turning_point(content: dict, duration_s: float) -> Sequence:
    els: list[Element] = []
    pivot_t = float(content.get('pivot_s') or round(min(max(1.4, duration_s * 0.35), max(0.4, duration_s - 1.2)), 3))
    photo_path = content.get('photo_path') or ''
    person_name = str(content.get('person_name') or '').strip()
    person_role = str(content.get('person_role') or '').strip()
    photo_credit = str(content.get('photo_credit') or '').strip()

    question = str(content.get('question') or 'WHAT CHANGED THE CASE?').strip().upper()
    q_lines = _split_turning_question(question)

    year_ctx = str(content.get('year') or content.get('kicker') or '').strip()
    pivot_header = str(content.get('pivot_date') or (content.get('dates') or [''])[0] or content.get('title') or 'BREAKTHROUGH').strip().upper()
    elapsed = str(content.get('elapsed') or content.get('context_line') or 'DOCUMENTED CASE TURNING POINT').strip().upper()
    headline = str(content.get('headline') or content.get('development') or '').strip().upper()
    status_banner = str(content.get('status') or '').strip().upper()

    # Phase A (0 .. pivot_t): Tension setup with B&W right portrait + stacked question words + crimson strike line
    els.append(Element(
        'turning_phase_a_portrait', rel(0.42, 0.0, 0.58, 1.0), text=person_name,
        style={
            'element_id': 'phase_a_portrait',
            'photo_path': photo_path,
            'photo_credit': photo_credit,
            'sfx_event': 'turning_rise',
            'sfx_label': 'Turning-point tension rise',
        },
        t_in=0.0, t_out=pivot_t, anim_in='fade', anim_in_dur=0.35,
    ))
    n_q = max(1, len(q_lines))
    q_span = max(0.3, pivot_t - 0.38)
    for i, line in enumerate(q_lines):
        at = round(0.08 + i * (q_span / n_q), 3)
        is_last = (i == n_q - 1)
        els.append(Element(
            'turning_q_line', rel(0.062, 0.22 + i * 0.132, 0.50, 0.125), text=line,
            style={
                'element_id': f'q_line_{i + 1}',
                'is_accent': is_last,
                'sfx_event': 'type_reveal' if i in (0, n_q - 1) else None,
                'sfx_label': f'Question reveal · {line}',
            },
            t_in=at, t_out=pivot_t, anim_in='slide_left', anim_in_dur=0.24,
        ))
    # Horizontal crimson strike line slicing across right before pivot_t
    strike_t = max(0.15, pivot_t - 0.26)
    els.append(Element(
        'turning_strike', rel(0.0, 0.22 + (n_q - 1) * 0.132 + 0.062, 1.0, 0.008),
        style={'element_id': 'crimson_strike', 'color': '#D92B2B'},
        t_in=strike_t, t_out=pivot_t, anim_in='line_draw', anim_in_dur=0.22,
    ))

    # Phase B (pivot_t .. duration_s): Framed Crimson Turning Point Reveal
    els.append(Element(
        'turning_phase_b_frame', rel(0.0, 0.0, 1.0, 1.0), text=person_name,
        style={
            'element_id': 'phase_b_frame',
            'photo_path': photo_path,
            'person_role': person_role,
            'photo_credit': photo_credit,
            'sfx_event': 'turning_impact',
            'sfx_label': 'Turning-point impact reveal',
        },
        t_in=pivot_t, anim_in='fade', anim_in_dur=0.14,
    ))
    lx, lw = 0.062, (0.625 if (photo_path or person_name) else 0.876)
    if year_ctx:
        els.append(Element(
            'kicker', rel(lx, 0.115, lw, 0.032), text=year_ctx,
            style={'element_id': 'year_ctx', 'font_kind': 'body', 'size_ratio': 0.022,
                   'color': '#D2D5DC', 'uppercase': True, 'max_lines': 1},
            t_in=pivot_t + 0.04, anim_in='fade', anim_in_dur=0.25,
        ))
    els.append(Element(
        'turning_pivot_header', rel(lx, 0.168, lw, 0.22), text=pivot_header,
        style={'element_id': 'pivot_header', 'max_lines': 1},
        t_in=pivot_t + 0.06, anim_in='scale_in', anim_in_dur=0.30,
    ))
    els.append(Element(
        'kicker', rel(lx, 0.415, lw, 0.036), text=elapsed,
        style={'element_id': 'elapsed_ctx', 'font_kind': 'body', 'size_ratio': 0.023,
               'color': '#D92B2B', 'uppercase': True, 'letter_spacing_em': 0.08, 'max_lines': 1},
        t_in=pivot_t + 0.22, anim_in='mask_wipe', anim_in_dur=0.34,
    ))
    if headline:
        h_at = min(duration_s - 0.25, pivot_t + max(0.45, (duration_s - pivot_t) * 0.34))
        els.append(Element(
            'turning_headline', rel(lx, 0.625, lw, 0.11), text=headline,
            style={'element_id': 'headline', 'sfx_event': 'type_reveal', 'sfx_label': 'Breakthrough headline'},
            t_in=h_at, anim_in='rise', anim_in_dur=0.34,
        ))
    if status_banner:
        b_at = min(duration_s - 0.18, pivot_t + max(0.70, (duration_s - pivot_t) * 0.54))
        els.append(Element(
            'turning_banner', rel(lx, 0.768, min(lw, 0.44), 0.088), text=status_banner,
            style={'element_id': 'status_banner'},
            t_in=b_at, anim_in='mask_wipe', anim_in_dur=0.32,
        ))

    return Sequence('case_turning_point', duration_s, title=headline or pivot_header, elements=els,
                    meta={'layout': 'reference_v1', 'reference_category': 'case_turning_point',
                          'pivot_s': pivot_t})


def _split_turning_question(q: str) -> list[str]:
    words = q.split()
    if len(words) <= 4:
        return words or ['TURNING', 'POINT?']
    lines, cur = [], []
    for w in words:
        cur.append(w)
        if len(' '.join(cur)) >= 9 or len(lines) == 2:
            if len(lines) < 3:
                lines.append(' '.join(cur))
                cur = []
    if cur:
        if len(lines) < 4:
            lines.append(' '.join(cur))
        else:
            lines[-1] = lines[-1] + ' ' + ' '.join(cur)
    return lines[:4]


# ==============================================================================
# CONTEXTUAL OVERLAY CARD (Non-occluding over authentic scene footage)
# ==============================================================================

def _build_contextual_overlay(canon: str, content: dict, duration_s: float, anchor: str = 'lower-left') -> Sequence:
    """Compact translucent editorial card leaving primary storyboard footage visible."""
    anchor_boxes = {
        'lower-left':  (0.045, 0.58, 0.44, 0.33),
        'lower-right': (0.515, 0.58, 0.44, 0.33),
        'upper-left':  (0.045, 0.08, 0.44, 0.33),
        'upper-right': (0.515, 0.08, 0.44, 0.33),
        'center':      (0.26,  0.60, 0.48, 0.30),
    }
    bx, by, bw, bh = anchor_boxes.get(anchor, anchor_boxes['lower-left'])
    accents = {
        'investigative_findings': '#E2AC42',
        'chronological_timeline': '#D94444',
        'conflicting_accounts':   '#6FA8DC',
        'legal_proceedings':      '#C43B33',
        'evidence_analysis':      '#43C6B8',
        'case_turning_point':     '#D92B2B',
    }
    accent = accents.get(canon, '#E2AC42')
    sfx_by_cat = {
        'investigative_findings': 'panel_entry',
        'chronological_timeline': 'date_tick',
        'conflicting_accounts':   'panel_entry',
        'legal_proceedings':      'paper_reveal',
        'evidence_analysis':      'card_pop',
        'case_turning_point':     'turning_impact',
    }

    title = str(content.get('title') or content.get('court') or content.get('headline') or canon.replace('_', ' ').title()).strip()
    kicker = str(content.get('kicker') or canon.replace('_', ' ').upper()).strip()
    bullets: list[str] = []
    if canon == 'investigative_findings':
        for f in (content.get('findings') or [])[:3]:
            bullets.append(str(f.get('title') or f.get('text') if isinstance(f, dict) else f))
    elif canon == 'chronological_timeline':
        for ev in (content.get('events') or [])[:3]:
            bullets.append(f"{ev.get('date', '')}: {ev.get('event', '')}".strip(': '))
    elif canon == 'conflicting_accounts':
        if content.get('verified'):
            bullets.append(str(content['verified'])[:95])
        if content.get('conflicting'):
            bullets.append('≠ ' + str(content['conflicting'])[:95])
    elif canon == 'legal_proceedings':
        bullets = [str(c) for c in (content.get('charges') or [])[:2]]
        if content.get('verdict') or content.get('stamp'):
            bullets.append(str(content.get('verdict') or content.get('stamp')))
    elif canon == 'evidence_analysis':
        for item in (content.get('evidence') or content.get('findings') or [])[:3]:
            bullets.append(str(item.get('title') or item.get('text') if isinstance(item, dict) else item))
    elif canon == 'case_turning_point':
        if content.get('pivot_date'):
            bullets.append(str(content['pivot_date']))
        if content.get('status'):
            bullets.append(str(content['status']))

    els = [
        Element(
            'overlay_glass_card', rel(bx, by, bw, bh), text=title,
            style={
                'element_id': 'overlay_card',
                'kicker': kicker,
                'bullets': [b for b in bullets if b][:3],
                'accent_color': accent,
                'sfx_event': sfx_by_cat.get(canon, 'panel_entry'),
                'sfx_label': f'Contextual overlay · {kicker}',
            },
            t_in=0.0, anim_in='slide_left' if 'left' in anchor else 'slide_right', anim_in_dur=0.38,
        )
    ]
    return Sequence(canon, duration_s, title=title, elements=els,
                    meta={'layout': 'overlay_card', 'transparent': True, 'anchor': anchor})
