"""Intelligent Animated Name Labels & Documentary Lower-Thirds Engine.

Replaces legacy static bold-uppercase + red-underline name cards across the actual
documentary workflow (automatic storyboard generation, person introduction detection,
timeline track, Program Monitor live playback & seeking, right-sidebar individual
Name Label Inspector, and final MP4 export).

Features:
- 6 genuinely distinct animated documentary lower-third designs:
  1. `cinematic_editorial`        — Cinematic Editorial
  2. `investigative_glass_panel`  — Investigative Glass Panel
  3. `archival_paper_reveal`      — Archival Paper Reveal
  4. `premium_kinetic_typography` — Premium Kinetic Typography
  5. `minimal_cinematic_frame`    — Minimal Cinematic Frame
  6. `dual_layer_cinematic_reveal`— Dual-Layer Cinematic Reveal
- Separate `entrance_animation` and `exit_animation` with contextual auto-variation.
- Automatic first-meaningful-introduction sync (`3.2s – 4.6s`) from People tab,
  verified soundbite speakers, and spoken narration / SRT / production script cues —
  never repeating mechanically on every mention.
- Adaptive non-repetitive accent palettes, `background_opacity` (`0..100`), caption
  collision avoidance, and restrained optional entrance SFX.
"""
from __future__ import annotations

from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import uuid

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFilter, ImageFont

LABEL_DESIGNS: dict[str, tuple[str, str]] = {
    'cinematic_editorial': (
        'Cinematic Editorial',
        'Sweeping editorial hairline rule with clean serif/sans documentary hierarchy.',
    ),
    'investigative_glass_panel': (
        'Investigative Glass Panel',
        'Smoked frosted-glass slate panel with luminous vertical casefile bar.',
    ),
    'archival_paper_reveal': (
        'Archival Paper Reveal',
        'Warm archival casefile parchment card with crimson stamp rule and dossier tag.',
    ),
    'premium_kinetic_typography': (
        'Premium Kinetic Typography',
        'Open-air architectural display typography with precision accent bracket.',
    ),
    'minimal_cinematic_frame': (
        'Minimal Cinematic Frame',
        'Precision four-corner cinema viewfinder frame with structured two-tier type.',
    ),
    'dual_layer_cinematic_reveal': (
        'Dual-Layer Cinematic Reveal',
        'Interlocking dark primary name slab paired with an offset accent role ribbon.',
    ),
}

# Backwards-compatible aliases for earlier project files & unit tests
DESIGN_ALIASES: dict[str, str] = {
    'minimal_editorial_line': 'cinematic_editorial',
    'investigative_accent_bar': 'investigative_glass_panel',
    'archival_casefile_tag': 'archival_paper_reveal',
    'clean_broadcast_lower_third': 'premium_kinetic_typography',
    'floating_glass_badge': 'minimal_cinematic_frame',
    'split_name_role': 'dual_layer_cinematic_reveal',
}

LABEL_ANIMATIONS: dict[str, tuple[str, str]] = {
    'line_reveal_slide': ('Line Reveal + Slide', 'Accent rule draws out while typography rises smoothly.'),
    'mask_wipe': ('Directional Mask Wipe', 'Crisp horizontal reveal unveiling plate and name.'),
    'accent_bar_draw': ('Accent Bar Draw + Unfold', 'Leading accent bar locks in, then plate unfolds.'),
    'letter_settle': ('Kinetic Tracking Settle', 'Expanded letter spacing settles into crisp alignment.'),
    'staggered_name_role': ('Staggered Name & Role', 'Primary name lands first, followed by role ribbon.'),
    'glass_rise': ('Soft Floating Rise', 'Subtle upward float with smooth cubic alpha ease.'),
    'typewriter_tag': ('Archival Typewriter', 'Monospaced dossier tag types out above crisp name reveal.'),
    'crisp_dissolve': ('Clean Cinema Dissolve', 'Restrained broadcast alpha dissolve.'),
}

LABEL_POSITIONS = ('auto', 'lower_left', 'lower_right', 'lower_center', 'upper_left')

DESIGN_CYCLE = tuple(LABEL_DESIGNS.keys())
ENTRANCE_CYCLE = (
    'line_reveal_slide',
    'accent_bar_draw',
    'typewriter_tag',
    'letter_settle',
    'mask_wipe',
    'staggered_name_role',
)
EXIT_CYCLE = (
    'crisp_dissolve',
    'mask_wipe',
    'glass_rise',
    'line_reveal_slide',
    'crisp_dissolve',
    'mask_wipe',
)
ACCENT_PALETTE_CYCLE = (
    '#E2B45A',  # Warm documentary gold
    '#4ECDC4',  # Forensic slate cyan
    '#B83A3A',  # Archival stamp crimson (paired cleanly with archival paper or dark slate)
    '#7AA8F2',  # Investigative steel blue
    '#E09F5A',  # Warm amber copper
    '#7FD1AE',  # Muted editorial sage
)

_FONT_DIR = Path(__file__).resolve().parent / 'storyroom-kit' / 'storyroom_kit' / 'fonts'
_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}

_TITLE_ROLE_PREFIX_RE = re.compile(
    r'\b(?P<role>'
    r'Sheriff|Detective|Officer|Sergeant|Lieutenant|Captain|Chief|Deputy|'
    r'Prosecutor|District\s+Attorney|Defense\s+Attorney|Attorney|Judge|'
    r'Dr\.|Doctor|Medical\s+Examiner|Coroner|Forensic\s+Analyst|Investigator|'
    r'Ranger|Harbor\s+Master|Journalist|Reporter'
    r')\s+(?P<name>[A-Z][a-z]{1,15}\s+[A-Z][a-z]{1,18})\b'
)

_APPOSITIVE_INTRO_RE = re.compile(
    r'\b(?P<name>[A-Z][a-z]{2,15}\s+[A-Z][a-z]{2,18})\s*,\s*'
    r'(?:a\s+|an\s+|the\s+)?(?:(?P<age>\d{2})[- ]year[- ]old\s+)?'
    r'(?P<role>(?:[a-z]+\s+){0,3}'
    r'(?:contractor|partner|manager|supervisor|operator|dispatcher|watchman|witness|'
    r'neighbor|sister|brother|mother|father|wife|husband|daughter|son|friend|'
    r'accountant|engineer|captain|pilot|clerk|owner|resident|student|nurse|teacher))\b'
)

_NON_PERSON_PHRASES = frozenset({
    'king county', 'calder county', 'sandoval county', 'superior court', 'district court',
    'pier north', 'gate four', 'pine street', 'lake corrie', 'red mesa', 'harbor crest',
    'westbrook harbor', 'bellevue gantry', 'october fourteenth', 'november third',
    'united states', 'state police', 'county sheriff', 'north pier', 'south pier',
})


def canonical_design(key: str | None) -> str:
    k = str(key or '').strip()
    if k in LABEL_DESIGNS:
        return k
    if k in DESIGN_ALIASES:
        return DESIGN_ALIASES[k]
    return 'cinematic_editorial'


def _font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    size = max(10, int(round(size)))
    key = (kind, size)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    mapping = {
        'display': 'Oswald-Bold.ttf',
        'heading': 'Inter-Bold.otf',
        'black': 'Inter-Black.otf',
        'serif': 'Caladea-Bold.ttf',
        'mono': 'LiberationMono-Bold.ttf',
        'body': 'DejaVuSans-Bold.ttf',
    }
    fp = _FONT_DIR / mapping.get(kind, 'Inter-Bold.otf')
    if not fp.is_file():
        fp = _FONT_DIR / 'Inter-Bold.otf'
    try:
        fnt = ImageFont.truetype(str(fp), size)
    except Exception:
        fnt = ImageFont.load_default()
    _FONT_CACHE[key] = fnt
    return fnt


def _hex_rgba(hex_str: str, alpha: int = 255, fallback=(244, 246, 250)) -> tuple[int, int, int, int]:
    s = str(hex_str or '').strip().lstrip('#')
    if len(s) == 3:
        s = ''.join(ch * 2 for ch in s)
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), max(0, min(255, int(alpha))))
        except ValueError:
            pass
    return (fallback[0], fallback[1], fallback[2], max(0, min(255, int(alpha))))


def _ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, float(x)))
    return 1.0 - (1.0 - x) ** 3


def _ease_in_cubic(x: float) -> float:
    x = max(0.0, min(1.0, float(x)))
    return x * x * x


def default_label_settings(project: dict | None = None) -> dict:
    raw = (project or {}).get('person_overlay_settings') or {}
    nl = raw.get('name_labels') if isinstance(raw.get('name_labels'), dict) else {}
    des_raw = nl.get('default_design')
    if des_raw in DESIGN_ALIASES:
        des_raw = DESIGN_ALIASES[des_raw]
    return {
        'enabled': bool(nl.get('enabled', True)),
        'replace_portrait_labels': bool(nl.get('replace_portrait_labels', True)),
        'default_design': des_raw if des_raw in ('auto_vary', *LABEL_DESIGNS) else 'auto_vary',
        'default_animation': nl.get('default_animation') if nl.get('default_animation') in ('auto_vary', *LABEL_ANIMATIONS) else 'auto_vary',
        'show_role': bool(nl.get('show_role', True)),
        'allow_reintro': bool(nl.get('allow_reintro', False)),
        'reintro_gap_s': max(240.0, float(nl.get('reintro_gap_s', 420.0) or 420.0)),
        'text_color': str(nl.get('text_color') or '#F5F7FA'),
        'accent_color': str(nl.get('accent_color') or ''),
        'background_opacity': max(0, min(100, int(round(float(nl.get('background_opacity', 82)))))),
        'sfx_enabled': bool(nl.get('sfx_enabled', raw.get('sfx_enabled', True))),
    }


def _narration_to_master_time(nar_s: float, nar_segs: list[dict]) -> float:
    """Map narration-clock `nar_s` onto the documentary master timeline clock."""
    if not nar_segs:
        return nar_s
    for seg in nar_segs:
        a0 = float(seg.get('source_in_s', 0.0))
        a1 = float(seg.get('source_out_s', 0.0))
        if a0 - 0.02 <= nar_s <= a1 + 0.02:
            return float(seg['timeline_in_s']) + max(0.0, nar_s - a0)
    # Closest segment fallback
    best = min(nar_segs, key=lambda sg: min(abs(nar_s - float(sg.get('source_in_s', 0.0))), abs(nar_s - float(sg.get('source_out_s', 0.0)))))
    return float(best['timeline_in_s']) + max(0.0, nar_s - float(best.get('source_in_s', 0.0)))


def _caption_windows_s(project: dict, root: Path, sound_plan: dict | None, nar_segs: list[dict] | None = None) -> list[tuple[float, float]]:
    blocks = ((project.get('srt') or {}).get('blocks') or [])
    if not blocks:
        return []
    out = []
    if nar_segs:
        for b in blocks:
            ns = float(b.get('start_ms', 0)) / 1000.0
            ne = float(b.get('end_ms', 0)) / 1000.0
            for seg in nar_segs:
                a0 = float(seg.get('source_in_s', 0.0))
                a1 = float(seg.get('source_out_s', 0.0))
                if ne > a0 and ns < a1:
                    t0 = float(seg['timeline_in_s']) + max(0.0, ns - a0)
                    t1 = float(seg['timeline_in_s']) + min(a1 - a0, ne - a0)
                    if t1 > t0:
                        out.append((t0, t1))
    else:
        for b in blocks:
            out.append((float(b.get('start_ms', 0)) / 1000.0, float(b.get('end_ms', 0)) / 1000.0))
    return out


def _mg_and_cta_windows(project: dict) -> list[tuple[float, float]]:
    busy = []
    mg = project.get('motion_graphics') or {}
    if mg.get('enabled'):
        for s in (mg.get('sequences') or []):
            if s.get('enabled') is not False and s.get('status') != 'skipped':
                busy.append((float(s.get('start_s', 0.0)), float(s.get('end_s', 0.0))))
    cta = project.get('channel_cta') or {}
    for pl in (cta.get('placements') or []):
        if pl.get('enabled') is not False and pl.get('start_s') is not None:
            st = float(pl['start_s'])
            busy.append((st, st + float(pl.get('duration_s', 6.0))))
    return busy


def _resolve_non_colliding_window(st_s: float, dur_s: float, busy_windows: list[tuple[float, float]], max_nudge_s: float = 4.5) -> tuple[float, float] | None:
    """Keep name label clean of full-screen motion graphics: nudge slightly before/after if near boundary, else skip."""
    en_s = st_s + dur_s
    for ba, bb in busy_windows:
        if not (en_s <= ba + 0.12 or st_s >= bb - 0.12):
            # If the mention is near the end of a motion graphic, reveal right as footage resumes!
            if 0.0 <= (bb - st_s) <= max_nudge_s:
                st_s = round(bb + 0.22, 3)
                en_s = round(st_s + dur_s, 3)
            elif 0.0 <= (en_s - ba) <= 1.8 and (ba - 0.15 - st_s) >= 2.2:
                en_s = round(ba - 0.15, 3)
            else:
                return None
    # Re-verify no second collision after nudge
    if any(not (en_s <= ba + 0.10 or st_s >= bb - 0.10) for ba, bb in busy_windows):
        return None
    return round(st_s, 3), round(en_s, 3)


def _sanitize_verified_role(raw_role: str) -> str:
    r = str(raw_role or '').strip()
    if not r:
        return ''
    if re.search(r'\b(suspect|accused|killer|perpetrator|murderer|culprit)\b', r, re.I):
        return ''
    return r[:64]


def _extract_verified_speaker_from_bite(bite: dict, scenes: list[dict], people: list[dict]) -> tuple[str, str, str | None]:
    people_by_id = {p.get('id'): p for p in people if isinstance(p, dict) and p.get('id')}
    if bite.get('person_id') and bite['person_id'] in people_by_id:
        p = people_by_id[bite['person_id']]
        return str(p.get('name') or '').strip(), _sanitize_verified_role(p.get('role') or ''), p['id']

    explicit_spk = str(bite.get('speaker_name') or bite.get('speaker') or '').strip()
    explicit_role = str(bite.get('speaker_role') or bite.get('role') or '').strip()

    bid = bite.get('id')
    for sc in scenes:
        row = sc.get('plan_row') or {}
        if bid and row.get('bite_id') == bid:
            explicit_spk = explicit_spk or str(row.get('speaker_name') or row.get('speaker') or '').strip()
            explicit_role = explicit_role or str(row.get('speaker_role') or '').strip()

    if explicit_spk:
        for p in people:
            nm = str(p.get('name') or '').strip()
            if nm and nm.lower() == explicit_spk.lower():
                return nm, _sanitize_verified_role(explicit_role or p.get('role') or ''), p.get('id')
        if not re.fullmatch(r'(?:speaker|person|interview|clip|source|unknown)\s*\d*', explicit_spk, re.I):
            return explicit_spk, _sanitize_verified_role(explicit_role), None

    return '', '', None


def _detect_srt_narration_introductions(
    project: dict,
    people: list[dict],
    nar_segs: list[dict],
    already_introduced: dict[str, float],
    busy_windows: list[tuple[float, float]],
    show_role: bool,
) -> list[dict]:
    """Detect first meaningful spoken person introductions across SRT narration cues (`3.4s – 4.5s`)."""
    blocks = ((project.get('srt') or {}).get('blocks') or [])
    if not blocks:
        return []

    found: list[dict] = []

    # Build lookup of verified People tab entries (full name + aliases)
    people_entries = []
    for p in people:
        if p.get('unverified') is True:
            continue
        nm = str(p.get('name') or '').strip()
        if not nm:
            continue
        aliases = [nm] + [str(a).strip() for a in (p.get('aliases') or []) if str(a).strip() and len(str(a).strip()) >= 4]
        people_entries.append((nm, _sanitize_verified_role(p.get('role') or ''), str(p.get('id') or ''), aliases))

    for blk in blocks:
        txt = str(blk.get('text') or '').strip()
        if not txt:
            continue
        b_start_nar = float(blk.get('start_ms', 0)) / 1000.0
        b_end_nar = float(blk.get('end_ms', 0)) / 1000.0
        b_dur = max(0.4, b_end_nar - b_start_nar)

        # A) Check verified People tab records first
        for nm, p_role, pid, aliases in people_entries:
            norm_key = nm.lower()
            if norm_key in already_introduced:
                continue
            matched_pos = None
            for al in aliases:
                m = re.search(rf'\b{re.escape(al)}\b', txt, re.I)
                if m:
                    matched_pos = m.start()
                    break
            if matched_pos is None:
                continue

            # Estimate word offset inside the SRT block so the label triggers right as the name is spoken!
            rel_frac = min(0.65, max(0.0, matched_pos / max(1, len(txt))))
            nar_hit_s = b_start_nar + b_dur * rel_frac
            tl_start_s = _narration_to_master_time(nar_hit_s, nar_segs)

            # Also check if the SRT sentence states a titled role when `p_role` is blank
            eff_role = p_role
            if not eff_role:
                tm = _TITLE_ROLE_PREFIX_RE.search(txt)
                if tm and tm.group('name').lower() == norm_key:
                    eff_role = _sanitize_verified_role(tm.group('role').upper())

            already_introduced[norm_key] = tl_start_s
            win = _resolve_non_colliding_window(tl_start_s, 3.8, busy_windows)
            if win is None:
                continue
            lid = 'nl_vo_' + hashlib.sha1(f"{norm_key}:{round(win[0], 1)}".encode('utf-8')).hexdigest()[:10]
            found.append({
                'id': lid,
                'person_id': pid,
                'name': nm,
                'role': eff_role if show_role else '',
                'start_s': win[0],
                'end_s': win[1],
                'trigger': 'narration_intro',
                'origin': 'auto',
            })

        # B) Check explicit titled/appositive real-person introductions in the narration script/SRT
        for rx in (_TITLE_ROLE_PREFIX_RE, _APPOSITIVE_INTRO_RE):
            for m in rx.finditer(txt):
                cand_name = m.group('name').strip()
                norm_key = cand_name.lower()
                if norm_key in _NON_PERSON_PHRASES or norm_key in already_introduced:
                    continue
                cand_role = _sanitize_verified_role(m.group('role').strip())
                rel_frac = min(0.65, max(0.0, m.start() / max(1, len(txt))))
                nar_hit_s = b_start_nar + b_dur * rel_frac
                tl_start_s = _narration_to_master_time(nar_hit_s, nar_segs)
                already_introduced[norm_key] = tl_start_s
                win = _resolve_non_colliding_window(tl_start_s, 3.8, busy_windows)
                if win is None:
                    continue
                lid = 'nl_sc_' + hashlib.sha1(f"{norm_key}:{round(win[0], 1)}".encode('utf-8')).hexdigest()[:10]
                found.append({
                    'id': lid,
                    'person_id': '',
                    'name': cand_name,
                    'role': cand_role.title() if (show_role and cand_role) else '',
                    'start_s': win[0],
                    'end_s': win[1],
                    'trigger': 'narration_intro',
                    'origin': 'auto',
                })

    return found


def plan_animated_name_labels(project: dict, root: Path, sound_plan: dict | None = None) -> list[dict]:
    """Build the deduplicated, chronologically ordered list of verified Animated Name Labels."""
    cfg = default_label_settings(project)
    if not cfg['enabled']:
        return []

    root = Path(root).resolve()
    people = [p for p in (project.get('people') or []) if isinstance(p, dict) and p.get('name')]
    scenes = project.get('scenes') or []
    overrides = {
        str(o.get('id')): o
        for o in (project.get('animated_name_labels') or [])
        if isinstance(o, dict) and o.get('id')
    }

    if sound_plan is None:
        try:
            from documentary import annotate_plan, load_plan
            raw = load_plan(root)
            sound_plan = annotate_plan(project, root, raw) if raw else {}
        except Exception:
            sound_plan = {}

    try:
        from documentary import build_timeline
        tl_segs = build_timeline(project, sound_plan or {}).get('segments') or []
    except Exception:
        tl_segs = []
    nar_segs = [s for s in tl_segs if s.get('kind') == 'narration']

    busy_windows = _mg_and_cta_windows(project)
    cap_windows = _caption_windows_s(project, root, sound_plan, nar_segs=nar_segs)

    candidates: list[dict] = []
    introduced_by_key: dict[str, float] = {}

    # 1. Verified Soundbite Speaker First Introductions
    bites_by_id = {b.get('id'): b for b in ((sound_plan or {}).get('bites') or []) if isinstance(b, dict) and b.get('id')}
    for seg in tl_segs:
        if seg.get('kind') == 'narration':
            continue
        bite = bites_by_id.get(seg.get('bite_id')) or seg
        spk_name, spk_role, pid = _extract_verified_speaker_from_bite(bite, scenes, people)
        if not spk_name:
            continue
        seg_in = float(seg.get('timeline_in_s', 0.0))
        seg_out = float(seg.get('timeline_out_s', seg_in))
        seg_dur = seg_out - seg_in
        if seg_dur < 2.5:
            continue
        norm_key = spk_name.lower()
        prev_t = introduced_by_key.get(norm_key)
        is_reintro = False
        if prev_t is not None:
            if not cfg['allow_reintro'] or (seg_in - prev_t) < cfg['reintro_gap_s']:
                continue
            is_reintro = True

        st_s = round(seg_in + min(0.40, seg_dur * 0.10), 3)
        hold_s = min(4.2, max(3.0, seg_dur - 0.6))
        en_s = round(min(seg_out - 0.18, st_s + hold_s), 3)
        if en_s - st_s < 2.0:
            continue
        if any(not (en_s <= ba + 0.12 or st_s >= bb - 0.12) for ba, bb in busy_windows):
            continue

        lid = 'nl_sb_' + hashlib.sha1(f"{norm_key}:{round(seg_in, 1)}".encode('utf-8')).hexdigest()[:10]
        candidates.append({
            'id': lid,
            'person_id': pid or '',
            'name': spk_name,
            'role': spk_role if cfg['show_role'] else '',
            'start_s': st_s,
            'end_s': en_s,
            'trigger': 'soundbite_reintro' if is_reintro else 'soundbite_intro',
            'origin': 'auto',
        })
        introduced_by_key[norm_key] = st_s

    # 2. Verified People Portrait First Introductions (`replace_portrait_labels` defaults to True!)
    po_conf = project.get('person_overlay_settings') or {}
    if po_conf.get('enabled', True) and cfg['replace_portrait_labels']:
        try:
            import person_overlays as PO
            po_plan = PO.plan(project, root, sound_plan or {})
            people_map = {p['id']: p for p in people if p.get('id')}
            for w in (po_plan.get('windows') or []):
                if not w.get('name_intro'):
                    continue
                person = people_map.get(w.get('person_id'))
                if not person:
                    continue
                nm = str(person.get('name') or '').strip()
                if not nm:
                    continue
                norm_key = nm.lower()
                if norm_key in introduced_by_key:
                    continue
                st_s = round(float(w['start_ms']) / 1000.0, 3)
                en_s = round(min(float(w['end_ms']) / 1000.0, st_s + 4.0), 3)
                if en_s - st_s < 1.8:
                    en_s = round(st_s + 3.4, 3)
                introduced_by_key[norm_key] = st_s
                win = _resolve_non_colliding_window(st_s, round(en_s - st_s, 3), busy_windows)
                if win is None:
                    continue
                lid = 'nl_po_' + hashlib.sha1(f"{person['id']}:{w['start_ms']}".encode('utf-8')).hexdigest()[:10]
                safe_role = _sanitize_verified_role(person.get('role') or '')
                candidates.append({
                    'id': lid,
                    'person_id': person['id'],
                    'name': nm,
                    'role': safe_role if cfg['show_role'] else '',
                    'start_s': win[0],
                    'end_s': win[1],
                    'trigger': 'portrait_intro',
                    'origin': 'auto',
                })
        except Exception:
            pass

    # 3. Direct Narration / SRT First Meaningful Introductions (for People without portraits + script-introduced figures)
    nar_intros = _detect_srt_narration_introductions(
        project, people, nar_segs, introduced_by_key, busy_windows, show_role=cfg['show_role']
    )
    candidates.extend(nar_intros)

    # 4. Explicit Manual Producer Labels (`origin == 'manual'`)
    for oid, ov in overrides.items():
        if ov.get('origin') == 'manual' and not ov.get('removed'):
            st_s = max(0.0, float(ov.get('start_s', 0.0)))
            dur_s = max(1.5, min(12.0, float(ov.get('duration_s', 3.8))))
            candidates.append({
                'id': oid,
                'person_id': str(ov.get('person_id') or ''),
                'name': str(ov.get('name') or '').strip(),
                'role': str(ov.get('role') or '').strip(),
                'start_s': round(st_s, 3),
                'end_s': round(st_s + dur_s, 3),
                'trigger': 'manual',
                'origin': 'manual',
            })

    candidates.sort(key=lambda c: (c['start_s'], c['id']))

    # Enforce minimum spacing between consecutive automatic labels so the screen never feels cluttered
    spaced_candidates: list[dict] = []
    for cand in candidates:
        if cand['origin'] != 'manual' and spaced_candidates:
            prev = spaced_candidates[-1]
            if cand['start_s'] < prev['end_s'] + 1.2:
                # Shift slightly if within same breath, else keep first introduction clean
                nudged = round(prev['end_s'] + 1.4, 3)
                if nudged - cand['start_s'] <= 2.2:
                    dur = round(cand['end_s'] - cand['start_s'], 3)
                    win = _resolve_non_colliding_window(nudged, dur, busy_windows)
                    if win is None:
                        continue
                    cand = dict(cand, start_s=win[0], end_s=win[1])
                else:
                    continue
        spaced_candidates.append(cand)

    # Apply per-label overrides, varied designs/animations/accents, and caption-aware placement
    final_labels: list[dict] = []
    for idx, base in enumerate(spaced_candidates):
        lid = base['id']
        ov = overrides.get(lid) or {}
        if ov.get('removed'):
            continue

        default_des = cfg['default_design']
        if default_des == 'auto_vary':
            default_des = DESIGN_CYCLE[idx % len(DESIGN_CYCLE)]
        else:
            default_des = canonical_design(default_des)

        default_ent_anim = cfg['default_animation']
        if default_ent_anim == 'auto_vary':
            default_ent_anim = ENTRANCE_CYCLE[idx % len(ENTRANCE_CYCLE)]
        default_ext_anim = EXIT_CYCLE[idx % len(EXIT_CYCLE)]

        st_s = round(float(ov.get('start_s', base['start_s'])), 3)
        if 'duration_s' in ov and ov['duration_s'] is not None:
            en_s = round(st_s + max(1.5, min(12.0, float(ov['duration_s']))), 3)
        else:
            en_s = round(float(ov.get('end_s', base['end_s'])), 3)
        if en_s <= st_s:
            continue

        pos = str(ov.get('position') or 'auto')
        if pos not in LABEL_POSITIONS:
            pos = 'auto'
        has_cap_overlap = any(not (en_s <= ca + 0.05 or st_s >= cb - 0.05) for ca, cb in cap_windows)
        resolved_pos = ('lower_left' if idx % 2 == 0 else 'lower_right') if pos == 'auto' else pos

        name_txt = str(ov.get('name') if 'name' in ov else base['name']).strip()
        if not name_txt:
            continue
        role_txt = str(ov.get('role') if 'role' in ov else base['role']).strip()

        des = canonical_design(ov.get('design')) if ov.get('design') else default_des
        ent_anim = (
            ov.get('entrance_animation')
            if ov.get('entrance_animation') in LABEL_ANIMATIONS
            else (ov.get('animation') if ov.get('animation') in LABEL_ANIMATIONS else default_ent_anim)
        )
        ext_anim = (
            ov.get('exit_animation')
            if ov.get('exit_animation') in LABEL_ANIMATIONS
            else default_ext_anim
        )

        # Adaptive default text/accent colours matched to each design (unless manually overridden)
        auto_accent = cfg['accent_color'] if cfg['accent_color'] else ACCENT_PALETTE_CYCLE[idx % len(ACCENT_PALETTE_CYCLE)]
        auto_text = '#1A1714' if des == 'archival_paper_reveal' else (cfg['text_color'] or '#F5F7FA')
        if des == 'archival_paper_reveal' and not cfg['accent_color'] and 'accent_color' not in ov:
            auto_accent = '#9E2A2B'

        bg_op = int(round(float(ov.get('background_opacity', cfg['background_opacity']))))
        bg_op = max(0, min(100, bg_op))

        final_labels.append({
            'id': lid,
            'person_id': base.get('person_id', ''),
            'name': name_txt[:80],
            'role': role_txt[:80],
            'start_s': st_s,
            'end_s': en_s,
            'duration_s': round(en_s - st_s, 3),
            'design': des,
            'design_label': LABEL_DESIGNS[des][0],
            'animation': ent_anim,
            'entrance_animation': ent_anim,
            'exit_animation': ext_anim,
            'position': pos,
            'resolved_position': resolved_pos,
            'lift_above_captions': bool(has_cap_overlap and resolved_pos.startswith('lower')),
            'text_color': str(ov.get('text_color') or auto_text).upper(),
            'accent_color': str(ov.get('accent_color') or auto_accent).upper(),
            'background_opacity': bg_op,
            'sfx': str(ov.get('sfx') or ('tick' if cfg['sfx_enabled'] else 'none')),
            'enabled': bool(ov.get('enabled', True)),
            'locked': bool(ov.get('locked', False)),
            'origin': str(ov.get('origin') or base['origin']),
            'trigger': base['trigger'],
        })

    return final_labels


# ==============================================================================
# 6 DISTINCT CINEMATIC PROCEDURAL NAME LABEL DESIGNS
# ==============================================================================

def _draw_tracked(draw: ImageDraw.ImageDraw, x: int, y: int, text: str, font: ImageFont.FreeTypeFont, fill: tuple[int, int, int, int], tracking_px: float = 0.0):
    if not text:
        return 0
    if abs(tracking_px) < 0.25:
        draw.text((x, y), text, font=font, fill=fill)
        bb = draw.textbbox((0, 0), text, font=font)
        return bb[2] - bb[0]
    cx = float(x)
    for ch in text:
        draw.text((int(round(cx)), y), ch, font=font, fill=fill)
        cb = draw.textbbox((0, 0), ch, font=font)
        cx += (cb[2] - cb[0]) + tracking_px
    return int(round(cx - x))


def _measure_tracked(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, tracking_px: float = 0.0) -> tuple[int, int, int]:
    if not text:
        return 0, 0, 0
    bb = draw.textbbox((0, 0), text, font=font)
    w = (bb[2] - bb[0]) + int(round(tracking_px * max(0, len(text) - 1)))
    return w, bb[3] - bb[1], bb[1]


def render_name_label_frame(entry: dict, t_s: float, width: int, height: int) -> Image.Image:
    """Render one crisp RGBA frame of any of the 6 distinct animated documentary name labels."""
    dur = max(0.5, float(entry.get('duration_s') or (float(entry['end_s']) - float(entry['start_s']))))
    t = max(0.0, min(dur, float(t_s)))
    enter_d = min(0.56, dur * 0.24)
    exit_d = min(0.46, dur * 0.20)

    _ANIM_ALIASES = {
        'slide_left': 'staggered_name_role',
        'smooth_slide_left': 'staggered_name_role',
        'wipe_reveal': 'line_reveal_slide',
        'reveal_wipe': 'line_reveal_slide',
        'slide_down_out': 'glass_rise',
        'fade_out': 'crisp_dissolve',
        'clean_fade': 'crisp_dissolve',
    }
    if t < enter_d:
        p = _ease_out_cubic(t / max(0.01, enter_d))
        phase = 'enter'
        raw_a = str(entry.get('entrance_animation') or entry.get('animation') or 'line_reveal_slide')
        active_anim = _ANIM_ALIASES.get(raw_a, raw_a)
    elif t > dur - exit_d:
        p = 1.0 - _ease_in_cubic((t - (dur - exit_d)) / max(0.01, exit_d))
        phase = 'exit'
        raw_a = str(entry.get('exit_animation') or 'crisp_dissolve')
        active_anim = _ANIM_ALIASES.get(raw_a, raw_a)
    else:
        p = 1.0
        phase = 'hold'
        active_anim = 'hold'

    canvas = Image.new('RGBA', (width, height), (0, 0, 0, 0))
    if p <= 0.004:
        return canvas

    scale = height / 1080.0
    design = canonical_design(entry.get('design'))
    name_raw = str(entry.get('name') or '').strip()
    role_raw = str(entry.get('role') or '').strip()
    if not name_raw:
        return canvas

    bg_op_frac = max(0.0, min(1.0, float(entry.get('background_opacity', 82)) / 100.0))

    # Animation dynamics
    alpha_mul = p if active_anim in ('crisp_dissolve', 'glass_rise', 'letter_settle') else min(1.0, p * 1.45)
    y_offset = round((1.0 - p) * 22 * scale) if active_anim in ('glass_rise', 'line_reveal_slide') else 0
    x_slide = round((1.0 - p) * (-30 if phase == 'enter' else 24) * scale) if active_anim == 'staggered_name_role' else 0
    role_p = _ease_out_cubic(max(0.0, (p - 0.22) / 0.78)) if (active_anim == 'staggered_name_role' and phase == 'enter') else p
    extra_track = (1.0 - p) * 7.5 * scale if active_anim == 'letter_settle' else 0.0
    line_prog = _ease_out_cubic(min(1.0, p * 1.32))

    probe = ImageDraw.Draw(canvas)

    # Distinct typography per design!
    if design == 'cinematic_editorial':
        f_name = _font('serif', round(44 * scale))
        f_role = _font('heading', round(18 * scale))
        name_disp = name_raw  # Title Case editorial elegance
        role_disp = role_raw.upper()
        base_track = 0.6 * scale
    elif design == 'investigative_glass_panel':
        f_name = _font('heading', round(40 * scale))
        f_role = _font('mono', round(18 * scale))
        name_disp = name_raw
        role_disp = role_raw.upper()
        base_track = 0.4 * scale
    elif design == 'archival_paper_reveal':
        f_name = _font('display', round(42 * scale))
        f_role = _font('mono', round(17 * scale))
        name_disp = name_raw.upper()
        role_disp = role_raw.upper()
        base_track = 1.2 * scale
    elif design == 'premium_kinetic_typography':
        f_name = _font('display', round(52 * scale))
        f_role = _font('heading', round(19 * scale))
        name_disp = name_raw.upper()
        role_disp = role_raw.upper()
        base_track = 1.8 * scale
    elif design == 'minimal_cinematic_frame':
        f_name = _font('black', round(38 * scale))
        f_role = _font('mono', round(17 * scale))
        name_disp = name_raw.upper()
        role_disp = role_raw.upper()
        base_track = 1.4 * scale
    else:  # dual_layer_cinematic_reveal
        f_name = _font('black', round(40 * scale))
        f_role = _font('heading', round(18 * scale))
        name_disp = name_raw
        role_disp = role_raw.upper()
        base_track = 0.5 * scale

    f_tag = _font('mono', round(13 * scale))
    name_track = base_track + extra_track
    role_track = 1.6 * scale

    name_w, name_h, name_top = _measure_tracked(probe, name_disp, f_name, name_track)
    role_w, role_h, role_top = _measure_tracked(probe, role_disp, f_role, role_track) if role_disp else (0, 0, 0)

    pad_x = round(28 * scale)
    pad_y = round(16 * scale)
    content_w = max(name_w, role_w + round(24 * scale), round(240 * scale))
    box_w = min(width - round(120 * scale), content_w + pad_x * 2 + round(18 * scale))
    box_h = name_h + (role_h + round(14 * scale) if role_disp else 0) + pad_y * 2
    if design == 'archival_paper_reveal':
        box_h += round(22 * scale)
    elif design == 'dual_layer_cinematic_reveal' and role_disp:
        box_h += round(10 * scale)

    pos = entry.get('resolved_position') or 'lower_left'
    margin_x = round(width * 0.058)
    base_bottom_y = round(height * (0.735 if entry.get('lift_above_captions') else 0.855))
    if pos == 'lower_right':
        x0 = width - margin_x - box_w
        y0 = base_bottom_y - box_h
    elif pos == 'lower_center':
        x0 = (width - box_w) // 2
        y0 = base_bottom_y - box_h
    elif pos == 'upper_left':
        x0 = margin_x
        y0 = round(height * 0.105)
    else:
        x0 = margin_x
        y0 = base_bottom_y - box_h

    margin_pad = round(24 * scale)
    plate = Image.new('RGBA', (box_w + margin_pad * 2, box_h + margin_pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(plate)
    ox, oy = margin_pad, margin_pad

    # Ensure archival paper automatically uses dark readable ink if someone left default white text_color on it
    raw_tc = str(entry.get('text_color') or '#F5F7FA')
    if design == 'archival_paper_reveal' and raw_tc.upper() in ('#F5F7FA', '#FFFFFF', '#F8FAFC'):
        raw_tc = '#181512'

    ink_rgba = _hex_rgba(raw_tc, round(255 * alpha_mul))
    muted_rgba = _hex_rgba(raw_tc, round(196 * alpha_mul * role_p))
    acc_rgba = _hex_rgba(entry.get('accent_color', '#E2B45A'), round(255 * min(1.0, p * 1.55)))

    # ------------------------------------------------------------------
    # DESIGN 1: Cinematic Editorial (soft horizontal scrim + sweeping rule between serif name & tracked role)
    # ------------------------------------------------------------------
    if design == 'cinematic_editorial':
        if bg_op_frac > 0.01:
            # Soft horizontal editorial fade scrim (not a boxy card!)
            scrim = Image.new('RGBA', (box_w, box_h), (0, 0, 0, 0))
            sd = ImageDraw.Draw(scrim)
            max_a = round(178 * bg_op_frac * alpha_mul)
            for gx in range(box_w):
                fade_x = 1.0 - (gx / max(1, box_w)) ** 1.7
                sd.line([(gx, 0), (gx, box_h)], fill=(8, 11, 18, int(round(max_a * fade_x))))
            plate.alpha_composite(scrim, (ox, oy))
        tx = ox + round(14 * scale) + x_slide
        ty = oy + round(10 * scale)
        _draw_tracked(d, tx, ty - name_top, name_disp, f_name, ink_rgba, name_track)
        rule_y = ty + name_h + round(8 * scale)
        rule_w = max(4, round((box_w - round(28 * scale)) * line_prog))
        d.rectangle((ox + round(14 * scale), rule_y, ox + round(14 * scale) + rule_w, rule_y + max(2, round(2 * scale))), fill=acc_rgba)
        # Small diamond editorial pip at start of rule
        pip = max(3, round(4 * scale))
        d.polygon([(ox + round(6 * scale), rule_y + 1), (ox + round(6 * scale) + pip, rule_y + 1 - pip),
                   (ox + round(6 * scale) + pip * 2, rule_y + 1), (ox + round(6 * scale) + pip, rule_y + 1 + pip)], fill=acc_rgba)
        if role_disp and role_p > 0.02:
            _draw_tracked(d, tx, rule_y + round(8 * scale) - role_top, role_disp, f_role,
                          (acc_rgba[0], acc_rgba[1], acc_rgba[2], round(235 * role_p * alpha_mul)), role_track)

    # ------------------------------------------------------------------
    # DESIGN 2: Investigative Glass Panel (frosted dark glass + glowing vertical bar + subtle specular hairline)
    # ------------------------------------------------------------------
    elif design == 'investigative_glass_panel':
        plate_w = max(6, round(box_w * (_ease_out_cubic(max(0.0, (p - 0.12) / 0.88)) if active_anim == 'accent_bar_draw' else 1.0)))
        glass_a = round(220 * bg_op_frac * alpha_mul)
        d.rounded_rectangle(
            (ox, oy, ox + plate_w, oy + box_h),
            radius=round(10 * scale),
            fill=(12, 18, 29, glass_a),
            outline=(255, 255, 255, round(48 * bg_op_frac * alpha_mul)),
            width=max(1, round(1.5 * scale)),
        )
        # Top inner glass highlight
        d.line([(ox + round(12 * scale), oy + 1), (ox + plate_w - round(12 * scale), oy + 1)],
               fill=(255, 255, 255, round(68 * bg_op_frac * alpha_mul)), width=1)
        bar_w = max(5, round(6 * scale))
        bar_h = max(4, round((box_h - round(16 * scale)) * (line_prog if active_anim == 'accent_bar_draw' else 1.0)))
        d.rounded_rectangle((ox + round(10 * scale), oy + round(8 * scale), ox + round(10 * scale) + bar_w, oy + round(8 * scale) + bar_h),
                            radius=round(3 * scale), fill=acc_rgba)
        tx = ox + pad_x + round(4 * scale) + x_slide
        ty = oy + pad_y
        _draw_tracked(d, tx, ty - name_top, name_disp, f_name, ink_rgba, name_track)
        if role_disp and role_p > 0.02:
            ry = ty + name_h + round(9 * scale)
            _draw_tracked(d, tx, ry - role_top, role_disp, f_role, muted_rgba, role_track)

    # ------------------------------------------------------------------
    # DESIGN 3: Archival Paper Reveal (warm tactile cream stock + top stamp bar + typewriter micro-header)
    # ------------------------------------------------------------------
    elif design == 'archival_paper_reveal':
        paper_a = round(244 * max(0.35, bg_op_frac) * alpha_mul)
        # Subtle drop shadow under paper card
        d.rectangle((ox + round(5 * scale), oy + round(6 * scale), ox + box_w + round(5 * scale), oy + box_h + round(6 * scale)),
                    fill=(0, 0, 0, round(95 * alpha_mul)))
        d.rectangle(
            (ox, oy, ox + box_w, oy + box_h),
            fill=(238, 230, 213, paper_a),
            outline=(152, 138, 114, round(190 * alpha_mul)),
            width=max(1, round(1.5 * scale)),
        )
        # Top crimson/accent archival rule
        d.rectangle((ox, oy, ox + max(4, round(box_w * line_prog)), oy + max(4, round(5 * scale))), fill=acc_rgba)
        hdr = 'CASE RECORD // VERIFIED ID'
        if active_anim == 'typewriter_tag' and phase == 'enter':
            hdr = hdr[:max(1, int(round(len(hdr) * line_prog)))]
        _draw_tracked(d, ox + pad_x, oy + round(10 * scale), hdr, f_tag, acc_rgba, 1.1 * scale)
        tx = ox + pad_x + x_slide
        ty = oy + pad_y + round(18 * scale)
        _draw_tracked(d, tx, ty - name_top, name_disp, f_name, ink_rgba, name_track)
        if role_disp and role_p > 0.02:
            ry = ty + name_h + round(8 * scale)
            d.line([(tx, ry - round(4 * scale)), (tx + min(box_w - pad_x * 2, max(name_w, role_w)), ry - round(4 * scale))],
                   fill=(120, 108, 90, round(120 * role_p * alpha_mul)), width=1)
            _draw_tracked(d, tx, ry - role_top, role_disp, f_role,
                          (62, 54, 45, round(235 * role_p * alpha_mul)), role_track)

    # ------------------------------------------------------------------
    # DESIGN 4: Premium Kinetic Typography (bold open-air display type + crisp vertical bracket + soft shadow)
    # ------------------------------------------------------------------
    elif design == 'premium_kinetic_typography':
        if bg_op_frac > 0.05:
            # Very soft atmospheric radial shadow so open-air kinetic type stays readable on bright footage
            sh = Image.new('RGBA', plate.size, (0, 0, 0, 0))
            shd = ImageDraw.Draw(sh)
            shd.rounded_rectangle((ox - round(6 * scale), oy - round(2 * scale), ox + box_w, oy + box_h + round(2 * scale)),
                                  radius=round(16 * scale), fill=(5, 8, 14, round(128 * bg_op_frac * alpha_mul)))
            sh = sh.filter(ImageFilter.GaussianBlur(radius=max(2.0, 9.0 * scale)))
            plate.alpha_composite(sh, (0, 0))
            d = ImageDraw.Draw(plate)
        # Precision kinetic L-bracket on the leading edge
        bw = max(4, round(5 * scale))
        bh = max(6, round((box_h - round(12 * scale)) * line_prog))
        d.rectangle((ox + round(6 * scale), oy + round(6 * scale), ox + round(6 * scale) + bw, oy + round(6 * scale) + bh), fill=acc_rgba)
        d.rectangle((ox + round(6 * scale), oy + round(6 * scale), ox + round(24 * scale), oy + round(6 * scale) + bw), fill=acc_rgba)
        tx = ox + round(26 * scale) + x_slide
        ty = oy + round(8 * scale)
        # Crisp 2px drop shadow behind kinetic display characters
        _draw_tracked(d, tx + max(1, round(2 * scale)), ty - name_top + max(1, round(2 * scale)),
                      name_disp, f_name, (0, 0, 0, round(175 * alpha_mul)), name_track)
        _draw_tracked(d, tx, ty - name_top, name_disp, f_name, ink_rgba, name_track)
        if role_disp and role_p > 0.02:
            ry = ty + name_h + round(9 * scale)
            _draw_tracked(d, tx + 1, ry - role_top + 1, role_disp, f_role, (0, 0, 0, round(160 * role_p * alpha_mul)), role_track)
            _draw_tracked(d, tx, ry - role_top, role_disp, f_role,
                          (acc_rgba[0], acc_rgba[1], acc_rgba[2], round(245 * role_p * alpha_mul)), role_track)

    # ------------------------------------------------------------------
    # DESIGN 5: Minimal Cinematic Frame (precision 4-corner viewfinder brackets + structured two-tier layout)
    # ------------------------------------------------------------------
    elif design == 'minimal_cinematic_frame':
        bg_a = round(188 * bg_op_frac * alpha_mul)
        d.rectangle((ox, oy, ox + box_w, oy + box_h), fill=(9, 13, 20, bg_a),
                    outline=(255, 255, 255, round(28 * alpha_mul)), width=1)
        # 4 precision cinema corner ticks
        arm = max(8, round(15 * scale * line_prog))
        thk = max(2, round(2.5 * scale))
        for cx_c, cy_c, sx, sy in (
            (ox, oy, 1, 1),
            (ox + box_w, oy, -1, 1),
            (ox, oy + box_h, 1, -1),
            (ox + box_w, oy + box_h, -1, -1),
        ):
            x_a, x_b = sorted((cx_c, cx_c + sx * arm))
            y_a, y_b = sorted((cy_c, cy_c + sy * thk))
            d.rectangle((x_a, y_a, x_b, y_b), fill=acc_rgba)
            x_a2, x_b2 = sorted((cx_c, cx_c + sx * thk))
            y_a2, y_b2 = sorted((cy_c, cy_c + sy * arm))
            d.rectangle((x_a2, y_a2, x_b2, y_b2), fill=acc_rgba)

        tx = ox + pad_x + x_slide
        ty = oy + pad_y
        _draw_tracked(d, tx, ty - name_top, name_disp, f_name, ink_rgba, name_track)
        if role_disp and role_p > 0.02:
            ry = ty + name_h + round(10 * scale)
            _draw_tracked(d, tx, ry - role_top, role_disp, f_role, muted_rgba, role_track)

    # ------------------------------------------------------------------
    # DESIGN 6: Dual-Layer Cinematic Reveal (primary dark slab + offset interlocking accent role ribbon)
    # ------------------------------------------------------------------
    else:
        top_h = name_h + pad_y * 2 - round(4 * scale)
        top_w = max(name_w + pad_x * 2, round(220 * scale))
        slide_top = round((1.0 - line_prog) * -26 * scale)
        slide_bot = round((1.0 - role_p) * 26 * scale)

        # Primary upper dark charcoal slab
        d.rounded_rectangle(
            (ox + slide_top, oy, ox + slide_top + top_w, oy + top_h),
            radius=round(5 * scale),
            fill=(10, 14, 22, round(238 * max(0.25, bg_op_frac) * alpha_mul)),
            outline=(255, 255, 255, round(40 * alpha_mul)),
            width=1,
        )
        d.rectangle((ox + slide_top, oy, ox + slide_top + max(4, round(5 * scale)), oy + top_h), fill=acc_rgba)
        _draw_tracked(d, ox + slide_top + pad_x, oy + round(13 * scale) - name_top, name_disp, f_name, ink_rgba, name_track)

        # Offset lower solid accent ribbon for role
        if role_disp and role_p > 0.02:
            rib_x = ox + round(18 * scale) + slide_bot
            rib_y = oy + top_h - round(5 * scale)
            rib_pad_x = round(14 * scale)
            rib_pad_y = round(6 * scale)
            rib_w = role_w + rib_pad_x * 2
            rib_h = role_h + rib_pad_y * 2
            d.rounded_rectangle(
                (rib_x, rib_y, rib_x + rib_w, rib_y + rib_h),
                radius=round(4 * scale),
                fill=(acc_rgba[0], acc_rgba[1], acc_rgba[2], round(242 * role_p * alpha_mul)),
            )
            r_luma = (0.2126 * acc_rgba[0] + 0.7152 * acc_rgba[1] + 0.0722 * acc_rgba[2]) / 255.0
            rib_ink = (12, 15, 22, round(255 * role_p * alpha_mul)) if r_luma > 0.46 else (250, 252, 255, round(255 * role_p * alpha_mul))
            _draw_tracked(d, rib_x + rib_pad_x, rib_y + rib_pad_y - role_top, role_disp, f_role, rib_ink, role_track)

    # Directional horizontal mask wipe
    if active_anim == 'mask_wipe' and p < 0.999:
        wipe_w = max(1, round(plate.width * _ease_out_cubic(p)))
        masked = Image.new('RGBA', plate.size, (0, 0, 0, 0))
        if phase == 'exit':
            x_cut = plate.width - wipe_w
            masked.paste(plate.crop((x_cut, 0, plate.width, plate.height)), (x_cut, 0))
        else:
            masked.paste(plate.crop((0, 0, wipe_w, plate.height)), (0, 0))
        plate = masked

    canvas.alpha_composite(plate, (max(0, x0 - ox), max(0, y0 - oy + y_offset)))
    return canvas


def label_signature(entry: dict, fps: Fraction, width: int, height: int) -> str:
    payload = json.dumps({
        'v': 4,
        'name': entry.get('name'),
        'role': entry.get('role'),
        'dur': round(float(entry.get('duration_s', 3.5)), 3),
        'design': canonical_design(entry.get('design')),
        'ent_anim': entry.get('entrance_animation') or entry.get('animation'),
        'ext_anim': entry.get('exit_animation'),
        'pos': entry.get('resolved_position'),
        'lift': bool(entry.get('lift_above_captions')),
        'tc': entry.get('text_color'),
        'ac': entry.get('accent_color'),
        'bg_op': entry.get('background_opacity', 82),
        'fps': str(fps),
        'w': int(width),
        'h': int(height),
    }, sort_keys=True)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()[:24]


def build_label_asset(root: Path, entry: dict, fps: Fraction, width: int, height: int, force: bool = False) -> Path:
    """Encode (or reuse) a single animated lower-third clip as FFV1 `yuva420p` `.mkv`."""
    cache_dir = Path(root) / '.cache' / 'name-labels-v4'
    cache_dir.mkdir(parents=True, exist_ok=True)
    sig = label_signature(entry, fps, width, height)
    target = cache_dir / f'lbl-{sig}.mkv'
    if not force and target.is_file() and target.stat().st_size > 0:
        return target

    fps_f = float(fps)
    dur = max(0.5, float(entry['end_s']) - float(entry['start_s']))
    total = max(2, int(round(dur * fps_f)))
    tmp = target.with_suffix(f'.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp.mkv')
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ff, '-hide_banner', '-loglevel', 'error', '-y', '-nostdin',
        '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{int(width)}x{int(height)}',
        '-r', str(fps), '-i', '-',
        '-c:v', 'ffv1', '-pix_fmt', 'yuva420p',
        '-frames:v', str(total),
        str(tmp),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        for i in range(total):
            im = render_name_label_frame(entry, i / fps_f, width, height)
            proc.stdin.write(im.tobytes())
        proc.stdin.close()
        err = proc.stderr.read()
        if proc.wait(timeout=60) != 0:
            raise ValueError(f"Animated name label encode failed: {err.decode(errors='replace')[-300:]}")
        tmp.replace(target)
    finally:
        if proc.stdin and not proc.stdin.closed:
            proc.stdin.close()
        if proc.stderr and not proc.stderr.closed:
            proc.stderr.close()
        if proc.poll() is None:
            proc.kill()
        tmp.unlink(missing_ok=True)
    return target


def invalidate_single_label_cache(root: Path, label_id: str | None = None) -> int:
    removed = 0
    for dname in ('name-labels-v2', 'name-labels-v4'):
        cache_dir = Path(root) / '.cache' / dname
        if not cache_dir.is_dir():
            continue
        for p in cache_dir.glob('*.tmp.mkv'):
            try:
                p.unlink(missing_ok=True)
                removed += 1
            except OSError:
                pass
    return removed


def render_animated_label_filters(
    project: dict,
    root: Path,
    sound_plan: dict | None,
    width: int,
    height: int,
    rate,
    first_input: int,
    between: tuple[int, int] | None = None,
    in_label: str = 'base',
    out_label: str = 'cards',
    skip_portrait_intros_when_cards_drew: bool = False,
) -> tuple[list[str], list[str], int]:
    """Build FFmpeg inputs + overlay filter steps for active Animated Name Labels."""
    entries = [e for e in plan_animated_name_labels(project, Path(root), sound_plan) if e.get('enabled') is not False]
    if skip_portrait_intros_when_cards_drew:
        entries = [e for e in entries if e.get('trigger') != 'portrait_intro']
    if not entries:
        return [], [], 0

    fps = Fraction(str(rate))
    inputs: list[str] = []
    steps: list[str] = []
    cur = in_label
    used = 0

    for ent in entries:
        f0 = int((Fraction(str(ent['start_s'])) * fps + Fraction(1, 2)).__floor__())
        f1 = int((Fraction(str(ent['end_s'])) * fps + Fraction(1, 2)).__floor__())
        if f1 <= f0:
            continue
        if between is not None and not (f0 < between[1] and f1 > between[0]):
            continue
        mkv = build_label_asset(Path(root), ent, fps, width, height)
        idx = first_input + used
        inputs += ['-i', str(mkv)]
        start_sec = float(Fraction(f0, 1) / fps)
        t_lo = float((f0 - Fraction(1, 2)) / fps)
        t_hi = float((f1 - Fraction(1, 2)) / fps)
        nxt = f'nlbl{used}'
        steps.append(f'[{idx}:v]setpts=PTS-STARTPTS+{start_sec:.6f}/TB[nlsrc{used}]')
        steps.append(
            f"[{cur}][nlsrc{used}]overlay=0:0:format=auto:eof_action=pass:"
            f"enable='gte(t,{t_lo:.6f})*lt(t,{t_hi:.6f})'[{nxt}]"
        )
        cur = nxt
        used += 1

    if steps:
        steps[-1] = steps[-1][:steps[-1].rindex('[')] + f'[{out_label}]'
    return inputs, steps, used
