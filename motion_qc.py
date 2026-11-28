"""Visual, factual, and editorial quality control for motion graphics sequences.

Every candidate undergoes three deterministic, offline checks:
  1. Editorial & Factual QC — blocks emotional testimony, memorials, cold opens,
     CTAs, fabricated dates, and legal-status misrepresentation (e.g. confusing
     arrests/charges with convictions).
  2. Visual QC — ensures structured fields fit legibly within the reference layout.
  3. Timing QC — ensures sequence bounds and element reveals fit the narration window.
"""
from __future__ import annotations

import re

_TOO_THIN = re.compile(r'^(?:yes|no|okay|right|exactly|sure|uh|um|hmm|well|so|and|but|then|or)$', re.I)

_FILLER = [
    re.compile(r'^(?:and|but|so|well|now|then|also)\s*$', re.I),
    re.compile(r'^(?:the end|that is all|thank you|thanks for watching)$', re.I),
]

_SENSITIVE_EMOTION = re.compile(
    r'\b(?:in loving memory|rest in peace|forever missed|funeral service|'
    r'weeping uncontrollably|heart-?wrenching grief|subscribe and hit|like and comment|'
    r'thank you so much for watching)\b',
    re.I,
)


def editorial_qc(text: str, context: str = '', content: dict | None = None, template_id: str = '') -> tuple[bool, str]:
    """Return (passed: bool, reason: str)."""
    text = (text or '').strip()
    if not text:
        return False, 'No narration text.'
    if len(text) < 12:
        return False, f'Passage too brief ({len(text)} chars) for an analytical graphic.'
    if _TOO_THIN.match(text) or any(p.search(text) for p in _FILLER):
        return False, 'Conversational filler with no documentary information.'
    if _SENSITIVE_EMOTION.search(text):
        return False, 'Sensitive tribute, emotional grief, or viewer CTA — preserve clean footage.'

    # Strict factual & legal status guardrails when content is provided
    if isinstance(content, dict) and template_id:
        if template_id in ('legal_proceedings', 'legal_outcome'):
            stamp_txt = f"{content.get('stamp', '')} {content.get('verdict', '')}".upper()
            if ('GUILTY' in stamp_txt and 'NOT GUILTY' not in stamp_txt) or 'CONVICTED' in stamp_txt:
                if not re.search(r'\b(?:convict(?:ed|ion)|found\s+(?:\w+\s+){0,3}guilty|pleaded\s+guilty|guilty\s+verdict)\b', text, re.I):
                    return False, 'Legal guardrail: cannot display GUILTY/CONVICTED without an explicit conviction in narration.'
            if 'SENTENCED' in stamp_txt and not re.search(r'\bsentenc(?:ed|e|ing)\b', text, re.I):
                return False, 'Legal guardrail: cannot display SENTENCED without explicit sentencing in narration.'

        elif template_id == 'chronological_timeline':
            for ev in (content.get('events') or []):
                if not isinstance(ev, dict):
                    continue
                d_str = str(ev.get('date') or '').strip()
                # Check that at least the numeric day/year token appears in source text
                nums = re.findall(r'\d+', d_str)
                if nums and not any(re.search(r'\b' + re.escape(n) + r'(?:st|nd|rd|th)?\b', text) for n in nums):
                    return False, f'Factual guardrail: date "{d_str}" not grounded in narration passage.'

    return True, 'Passes editorial & factual review.'


def visual_qc(content: dict, template_id: str, duration_s: float) -> tuple[bool, str]:
    """Return (passed: bool, reason: str)."""
    if not isinstance(content, dict):
        return False, 'No content payload.'
    if duration_s < 3.0:
        return False, f'Duration too short ({duration_s:.1f}s) for legible reveal.'

    if template_id == 'investigative_findings':
        findings = content.get('findings') or []
        if len(findings) < 2:
            return False, 'At least two documented findings are required.'
        if len(findings) > 6:
            return False, f'Too many findings ({len(findings)}); max 6.'
        for f in findings:
            t = f.get('title', '') if isinstance(f, dict) else str(f)
            if len(str(t)) > 200:
                return False, 'Finding text exceeds 200 characters.'

    elif template_id == 'chronological_timeline':
        events = content.get('events') or []
        if len(events) < 2:
            return False, 'At least two dated events are required for a chronology.'
        if len(events) > 8:
            return False, f'Too many timeline events ({len(events)}); max 8.'
        for ev in events:
            if not isinstance(ev, dict) or (not str(ev.get('date', '')).strip() or not str(ev.get('event', '')).strip()):
                return False, 'Every timeline node requires both a verified date and event description.'

    elif template_id in ('conflicting_accounts', 'contradictory_statements'):
        left = str(content.get('first_account') or content.get('verified') or '').strip()
        right = str(content.get('second_account') or content.get('conflicting') or '').strip()
        if not left or not right:
            return False, 'Both contrasting accounts are required.'
        if len(left) > 400 or len(right) > 400:
            return False, 'Account statement exceeds 400 characters.'

    elif template_id in ('legal_proceedings', 'legal_outcome'):
        charges = content.get('charges') or []
        verdict = str(content.get('verdict') or '').strip()
        stamp = str(content.get('stamp') or '').strip()
        if not charges and not verdict and not stamp:
            return False, 'At least one documented charge, proceeding outcome, or legal status is required.'

    elif template_id == 'evidence_analysis':
        ev = content.get('evidence') or []
        conns = content.get('connections') or []
        if len(ev) + len(conns) < 2:
            return False, 'At least two documented evidence items or route/forensic links are required.'

    elif template_id == 'case_turning_point':
        hl = str(content.get('headline') or content.get('development') or '').strip()
        if not hl:
            return False, 'Case turning point requires a documented headline development.'

    elif template_id == 'person_dossier':
        if not str(content.get('subject') or content.get('person_name') or '').strip():
            return False, 'Person dossier requires a named subject.'

    elif template_id == 'audio_transcript':
        if not str(content.get('quote') or '').strip():
            return False, 'Audio transcript callout requires a verbatim quote.'

    elif template_id == 'message_thread':
        if len(content.get('messages') or []) < 1:
            return False, 'Message thread requires at least one documented message.'

    elif template_id == 'location_distance':
        if len(content.get('stops') or []) < 2:
            return False, 'Location reconstruction requires at least two waypoints.'

    elif template_id == 'financial_trail':
        if len(content.get('nodes') or []) < 1:
            return False, 'Financial trail requires at least one documented transaction entry.'

    return True, 'Passes visual layout review.'


def timing_qc(start_s: float, end_s: float, film_duration_s: float) -> tuple[bool, str]:
    """Return (passed: bool, reason: str)."""
    if start_s < 0:
        return False, f'Start before 0s ({start_s:.2f}s).'
    if end_s <= start_s:
        return False, f'End ({end_s:.2f}s) must follow start ({start_s:.2f}s).'
    if film_duration_s > 0 and end_s > film_duration_s + 1.5:
        return False, f'End ({end_s:.2f}s) exceeds master timeline ({film_duration_s:.2f}s).'
    dur = end_s - start_s
    if dur < 3.0:
        return False, f'Duration too brief ({dur:.2f}s < 3.0s).'
    if dur > 45.0:
        return False, f'Duration too long ({dur:.2f}s > 45.0s).'
    return True, 'Passes timing review.'


def full_qc(text: str, content: dict, template_id: str,
            start_s: float, end_s: float, film_duration_s: float,
            context: str = '') -> dict:
    """Run all three QC gates and return structured report."""
    ed_ok, ed_reason = editorial_qc(text, context=context, content=content, template_id=template_id)
    vis_ok, vis_reason = visual_qc(content, template_id, end_s - start_s)
    tim_ok, tim_reason = timing_qc(start_s, end_s, film_duration_s)
    reasons = []
    if not ed_ok:
        reasons.append(ed_reason)
    if not vis_ok:
        reasons.append(vis_reason)
    if not tim_ok:
        reasons.append(tim_reason)
    return {
        'passed': ed_ok and vis_ok and tim_ok,
        'reasons': reasons,
        'editorial': ed_ok,
        'editorial_reason': ed_reason,
        'visual': vis_ok,
        'visual_reason': vis_reason,
        'timing': tim_ok,
        'timing_reason': tim_reason,
    }
