"""Intelligent Cinematic Motion Graphics Engine.

Non-destructive kinetic typography layer for investigative documentaries. The engine
reads the narration SRT and production script, understands narrative context, and
proposes narration-synchronised motion graphics sequences where they genuinely
improve storytelling.

Six context-aware templates (Investigative Findings, Chronological Timeline,
Conflicting Accounts, Legal Proceedings, Evidence Analysis and Case Turning Point) produce genuinely animated per-frame
renders driven by Pillow, composited into the film by FFmpeg as a separate
overlay layer.

No Acts or chapters are required. The engine analyses the narration itself.

Rules that matter
  * The feature is optional and disabled by default. Nothing runs until the user
    enables it for a project.
  * Original soundbites, narration audio, source timestamps, footage IDs, approved
    clip ranges and intentional reuse are never modified.
  * Disabling or removing the layer restores exactly the film that was there before.
  * Authentic footage remains primary; motion graphics supplement, not replace.
  * Sequences are placed only where the documentary context genuinely supports them.
    A 20-25 minute film may receive 2-5 suggestions, or none if none are justified.
  * Cold-open soundbites, victim introductions, family interviews, witness testimony,
    police briefings, courtroom soundbites, tributes, emotional closings and CTA
    passages are excluded.
  * Each text element animates in at its corresponding narration timestamp; findings
    are not revealed prematurely.
  * All output is offline, Python + FFmpeg only, frame-accurate at the project fps.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Iterable

VERSION = 6
TEMPLATES = ('investigative_findings', 'chronological_timeline',
             'conflicting_accounts', 'legal_proceedings',
             'evidence_analysis', 'case_turning_point')
LEGACY_TEMPLATES = {'contradictory_statements':'conflicting_accounts',
                    'legal_outcome':'legal_proceedings'}
DEFAULTS = {
    'enabled': False,
    'mode': 'auto',              # auto | manual
    'placement': 'automatic',    # automatic | full_screen | overlay | manual
    'frequency': 'selective',    # selective | balanced | detailed
    'categories': {key: True for key in TEMPLATES},
    'sequences': [],             # user-approved placements
    'suggestions': [],           # last generated proposal (not committed)
    'design': {
        'background': 'charcoal',    # charcoal | midnight | warm | neutral
        'display_font': 'Inter-Black',
        'body_font': 'Inter-SemiBold',
        'accent_color': '#DC656C',
        'text_color': '#F1F1EF',
        'muted_color': '#C0C3C9',
        'title_scale': 1.0,
        'label_position': 'unverified',
        'body_scale': 1.0,
        'motion': 'adaptive',        # adaptive | mask | rise | slide | soft
    },
    'render': {
        'resolution': 'preview',     # preview | match_export
    },
    'sfx': {
        'enabled': True,
        'global_gain_db': -18.0,
        'speech_aware': True,
    },
}
LIMITS = {
    'sequences': 500,
    'min_duration_s': 3.0,
    'max_duration_s': 45.0,
    'max_per_film': 5,
    'min_spacing_s': 15.0,          # minimum gap between recommendations
}

# -------------------------------------------------------------------- exclusions
# Passages whose purpose makes a motion graphic inappropriate. Only the block's
# OWN text is checked (not surrounding context). Patterns are specific enough
# to avoid excluding ordinary documentary narration.

_EXCLUSION_PATTERNS = [
    # Cold opens / teasers
    re.compile(r'\b(?:cold open|teaser)\b', re.I),
    # Victim / family emotional content (specific phrases)
    re.compile(r'\b(?:victim(?:\'s)? (?:mother|father|sister|brother|daughter|son|family|loved))\b', re.I),
    re.compile(r'\b(?:family (?:interview|statement|tribute|grief|mourning))\b', re.I),
    re.compile(r'\b(?:in loving memory|remembering|tribute|memorial)\b', re.I),
    # Strong emotional language (specific words only)
    re.compile(r'\b(?:heart-?wrenching|devastat(?:ing|ed)|griev(?:ing|ed))\b', re.I),
    # Witness testimony (authentic footage should remain)
    re.compile(r'\b(?:witness (?:testif|statement|account|describ))\b', re.I),
    # Police / official briefings
    re.compile(r'\b(?:police (?:briefing|report|press|statement|chief))\b', re.I),
    # Courtroom soundbites
    re.compile(r'\b(?:courtroom (?:sound|audio|recording|gavel))\b', re.I),
    # CTA sequences
    re.compile(r'\b(?:subscribe|like and (?:share|comment)|hit the bell|call to action)\b', re.I),
    # Emotional closings (specific phrases)
    re.compile(r'\b(?:in closing|final thoughts|thank you for watch)\b', re.I),
]


# -------------------------------------------------------------------- settings

def settings(project):
    """The project's motion graphics settings with defaults filled in."""
    saved = project.get('motion_graphics') or {}
    result = json.loads(json.dumps(DEFAULTS))
    for key, value in saved.items():
        if key not in DEFAULTS:
            continue
        if key == 'enabled':
            result[key] = bool(value)
        elif key == 'mode':
            result[key] = value if value in ('auto', 'manual') else 'auto'
        elif key == 'placement':
            result[key] = value if value in ('automatic','full_screen','overlay','manual') else 'automatic'
        elif key == 'frequency':
            result[key] = value if value in ('selective','balanced','detailed') else 'selective'
        elif key == 'categories' and isinstance(value,dict):
            result[key].update({k:bool(v) for k,v in value.items() if k in TEMPLATES})
        elif key == 'design':
            if isinstance(value, dict):
                for k, v in value.items():
                    if k in result['design']:
                        result['design'][k] = v
        elif key == 'render':
            if isinstance(value, dict):
                for k, v in value.items():
                    if k in result['render']:
                        result['render'][k] = v
        elif key == 'sfx' and isinstance(value,dict):
            if 'enabled' in value:result['sfx']['enabled']=bool(value['enabled'])
            if 'speech_aware' in value:result['sfx']['speech_aware']=bool(value['speech_aware'])
            if 'global_gain_db' in value:
                try:result['sfx']['global_gain_db']=max(-48.0,min(0.0,float(value['global_gain_db'])))
                except (TypeError,ValueError):pass
        elif key == 'sequences':
            if isinstance(value, list):
                result[key] = [s for s in value if isinstance(s, dict)]
        elif key == 'suggestions':
            if isinstance(value, list):
                result[key] = [s for s in value if isinstance(s, dict)]
    return result


def normalise(project):
    """Persist the normalised settings into the project. Returns the settings."""
    project['motion_graphics'] = settings(project)
    return project['motion_graphics']


def catalogue(project):
    """Public summary for the editor: templates, availability, current design."""
    s = settings(project)
    return {
        'version': VERSION,
        'enabled': s['enabled'],
        'mode': s['mode'],
        'placement':s['placement'],'frequency':s['frequency'],'categories':s['categories'],'sfx':s['sfx'],
        'templates': [{'id': t, 'name': _template_name(t)} for t in TEMPLATES],
        'design': s['design'],
        'sequence_count': len(s['sequences']),
    }


def _template_name(template_id):
    return {
        'investigative_findings': 'Investigative Findings',
        'chronological_timeline': 'Chronological Timeline',
        'conflicting_accounts': 'Conflicting Accounts',
        'legal_proceedings': 'Legal Proceedings',
        'evidence_analysis': 'Evidence Analysis',
        'case_turning_point': 'Case Turning Point',
    }.get(template_id, template_id)


def validate_patch(patch):
    """Validate a PATCH payload; returns the subset that may be written."""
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
            if val not in ('automatic','full_screen','overlay','manual'):raise ValueError('Unknown placement mode.')
        elif key == 'frequency':
            if val not in ('selective','balanced','detailed'):raise ValueError('Unknown animation frequency.')
        elif key == 'categories':
            if not isinstance(val,dict):raise ValueError('categories must be an object.')
            val={k:bool(v) for k,v in val.items() if k in TEMPLATES}
        elif key == 'design':
            if not isinstance(val, dict):
                raise ValueError('design must be an object.')
            allowed = DEFAULTS['design'].keys()
            val = {k: v for k, v in val.items() if k in allowed}
        elif key == 'render':
            if not isinstance(val, dict):
                raise ValueError('render must be an object.')
            if 'resolution' in val and val['resolution'] not in ('preview', 'match_export'):
                raise ValueError('render.resolution must be preview or match_export.')
        elif key == 'sfx':
            if not isinstance(val,dict):raise ValueError('sfx must be an object.')
            val={k:v for k,v in val.items() if k in ('enabled','global_gain_db','speech_aware')}
            if 'global_gain_db' in val:
                try:val['global_gain_db']=max(-48.0,min(0.0,float(val['global_gain_db'])))
                except (TypeError,ValueError):raise ValueError('SFX gain must be numeric.')
        elif key == 'sequences':
            if not isinstance(val, list):
                raise ValueError('sequences must be a list.')
            if len(val) > LIMITS['sequences']:
                raise ValueError(f'Too many sequences (max {LIMITS["sequences"]}).')
            clean = []
            for s in val:
                item=_validate_sequence(s)
                if item['template']=='smart_label' and (item.get('design') or {}).get('label_position') not in ('upper-left','upper-right','lower-left','lower-right'):
                    raise ValueError('Review footage and select a safe label position before approval.')
                clean.append(item)
            val = clean
        elif key == 'suggestions':
            if not isinstance(val, list):
                raise ValueError('suggestions must be a list.')
            val = [_validate_sequence(s) for s in val]
        values[key] = val
    return values


def _validate_sequence(seq):
    if not isinstance(seq, dict):
        raise ValueError('Each sequence must be an object.')
    out = {}
    if 'id' not in seq or not isinstance(seq['id'], str) or not re.fullmatch(r'mg_[0-9a-f]{12}', seq['id']):
        raise ValueError('Each sequence must have a valid id.')
    out['id'] = seq['id']
    template=LEGACY_TEMPLATES.get(seq.get('template'),seq.get('template'))
    if template not in TEMPLATES:
        raise ValueError('Unknown template.')
    out['template'] = template
    try:
        start = float(seq['start_s']); end = float(seq['end_s'])
    except (KeyError, TypeError, ValueError):
        raise ValueError('Sequence must have numeric start_s and end_s.')
    if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end):
        raise ValueError('Sequence end must be after start.')
    if end - start < LIMITS['min_duration_s']:
        raise ValueError(f'Sequence too short (min {LIMITS["min_duration_s"]}s).')
    if end - start > LIMITS['max_duration_s']:
        raise ValueError(f'Sequence too long (max {LIMITS["max_duration_s"]}s).')
    out['start_s'] = round(start, 3); out['end_s'] = round(end, 3)
    if not isinstance(seq.get('content'), dict):
        raise ValueError('Sequence must have a content object.')
    out['content'] = copy.deepcopy(seq['content'])
    if 'design' in seq and isinstance(seq['design'], dict):
        out['design'] = {k: v for k, v in seq['design'].items() if k in DEFAULTS['design']}
    if 'narration_binding' in seq and isinstance(seq['narration_binding'], list):
        out['narration_binding'] = copy.deepcopy(seq['narration_binding'])
    for key in ('composition','qc','narration_passage','score','suggested_position','placement','asset_id','approved','confidence','source_references','sfx_events'):
        if key in seq: out[key] = copy.deepcopy(seq[key])
    if 'reason' in seq and isinstance(seq['reason'], str):
        out['reason'] = seq['reason']
    if 'reveal_timings' in seq and isinstance(seq['reveal_timings'], dict):
        out['reveal_timings'] = seq['reveal_timings']
    return out


# ---------------------------------------------------------------- text analysis

# Each function below returns a score 0..100. The total is the weighted sum.

_MONTHS = ('january|february|march|april|may|june|july|august|september|'
           'october|november|december')

def _is_excluded(text, context=''):
    """True when the block's OWN text matches an exclusion pattern.

    Context is NOT checked here: a block about a contradiction that happens to
    sit next to emotional content should still be eligible for a graphic. The
    surrounding context is used only for scoring, never for exclusion.
    """
    return any(p.search(text) for p in _EXCLUSION_PATTERNS)


def _count_dates(text):
    """Count distinct date references (month + year, or full date)."""
    return len(re.findall(rf'\b(?:{_MONTHS})\s+\d{{1,2}}(?:,?\s+\d{{2,4}})?|\b\d{{1,2}}\s+(?:{_MONTHS})\b', text, re.I))


def _count_facts(text):
    """Count distinct factual statements (sentences with concrete content)."""
    sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', text) if s.strip()]
    concrete = [s for s in sentences
                if re.search(r'\b(?:was|were|is|are|had|has|found|showed|revealed|'
                             r'uncovered|identified|reported|stated|charged|testified)\b',
                             s, re.I)]
    return len(concrete)


def _count_names(text):
    """Count capitalised multi-word names (people, places, organisations)."""
    return len(re.findall(r'\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\b', text))


def _count_legal_terms(text):
    """Count legal-domain terms."""
    return len(re.findall(
        r'\b(?:court|judge|jury|verdict|guilty|not guilty|charges?|indict(?:ment|ed)|'
        r'sentenc(?:e|ed|ing)?|convict(?:ion|ed)?|acquit(?:ted|tal)?|plea(?:d|s)?|'
        r'trial|prosecut(?:ion|or)?|defen[cs]e|defendant|attorney|lawyer|'
        r'warrant|arrest|bail|parole|probation|appeal)\b', text, re.I))


def _count_evidence_terms(text):
    """Count investigation / evidence terms."""
    return len(re.findall(
        r'\b(?:evidence|finding|clue|fact|proof|forensic|dna|fingerprint|'
        r'witness|suspect|detective|investigat(?:ion|or|ed)?|uncover(?:ed|s)?|'
        r'reveal(?:ed|s)?|discover(?:ed|y)?|examined|analys(?:ed|is)|'
        r'phone (?:records?|data|calls?)|surveillance|footage|video|audio|'
        r'document(?:ed|s)?|records?|statements?|reports?)\b', text, re.I))


def _count_timeline_terms(text):
    """Count time-sequence markers."""
    return len(re.findall(
        r'\b(?:then|after(?:wards)?|before|following|subsequently|later|'
        r'earlier|prior to|next|meanwhile|in the (?:meantime|aftermath)|'
        r'days? later|weeks? later|months? later|years? later|'
        r'(?:morning|afternoon|evening|night|midnight))\b', text, re.I))


def _count_contrast_terms(text):
    """Count contrast / contradiction markers."""
    return len(re.findall(
        r'\b(?:however|but|yet|nevertheless|instead|on the other hand|'
        r'contrary (?:to|)|discrepanc(?:y|ies)?|conflict(?:ing)?|'
        r'inconsisten(?:t|cy|cies)?|did.?not match|did not agree|'
        r'although|despite|even though|nonetheless|whereas)\b', text, re.I))


def _count_enumeration(text):
    """Count enumerated items (first/second/third..., 'several pieces')."""
    enumerations = len(re.findall(
        r'\b(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|'
        r'one|two|three|four|five|six|seven|eight|nine|ten)\s+'
        r'(?:finding|piece|fact|evidence|item|clue|statement|count|charge|'
        r'witness|person|element|detail|point)\b', text, re.I))
    # Also detect "several", "multiple" + noun
    enumerations += len(re.findall(
        r'\b(?:several|multiple|a number of|many)\s+'
        r'(?:pieces?|items?|facts?|findings?|evidence|elements?|clues?)\b',
        text, re.I))
    return enumerations


def _information_density(text):
    """How information-rich is this block? 0..1 normalised."""
    dates = _count_dates(text)
    facts = _count_facts(text)
    names = _count_names(text)
    nums = len(re.findall(r'\b\d+(?:st|nd|rd|th)?\b', text))
    clauses = text.count(',') + text.count(';') + len(re.findall(r'\band\b|\bor\b', text, re.I))
    words = len(text.split())
    if words < 5:
        return 0.0
    raw = dates * 3 + facts * 2 + names * 2 + nums * 1.5 + clauses * 0.5
    return min(1.0, raw / max(10, words * 0.25))


def _is_emotional_or_generic(text):
    """True when a block reads as filler or pure emotion with no concrete facts."""
    emotional = re.search(
        r'\b(?:sad|happy|angry|upset|crying|tears|joy|sorrow|grief|'
        r'difficult|hard|tough|challenging|beautiful|wonderful|amazing|'
        r'incredible|unbelievable|shocking|surprising)\b', text, re.I)
    generic = re.search(
        r'^(?:the (?:story|case|investigation) (?:of|about|began|continues|'
        r'went on|unfolded|developed)|it was (?:a|the)|this is (?:the|a)|'
        r'(?:everyone|people|they) (?:know|knew|said|felt|thought))\b',
        text, re.I)
    return bool(emotional or generic)


# ------------------------------------------------------- per-template scoring

def _score_findings(text, context):
    """Score Investigative Findings template fit."""
    score = 0
    enumerations = _count_enumeration(text)
    evidence_terms = _count_evidence_terms(text)
    facts = _count_facts(text)
    info_density = _information_density(text)

    # Strong signal: enumerated findings (3+ items listed)
    if enumerations >= 3:
        score += 60
    elif enumerations == 2:
        score += 40
    elif enumerations == 1:
        score += 20

    # Medium signal: multiple concrete facts in one block
    if facts >= 3:
        score += 25
    elif facts >= 2:
        score += 15

    # Context signal: surrounded by investigation content
    if re.search(
        r'\b(?:investigation|detective|evidence|finding|clue|suspect|'
        r'uncovered|discovered|revealed|examined)\b', context, re.I):
        score += 15

    # Information density boost
    if info_density >= 0.6:
        score += 10

    # Penalty: emotional or generic language
    if _is_emotional_or_generic(text):
        score = score // 3

    return min(score, 100)


def _score_timeline(text, context):
    """Score Chronological Timeline template fit."""
    score = 0
    dates = _count_dates(text)
    timeline_markers = _count_timeline_terms(text)

    # Strong signal: multiple dates in one block
    if dates >= 3:
        score += 70
    elif dates == 2:
        score += 55
    elif dates == 1:
        score += 25

    # Medium signal: time-sequence markers
    if timeline_markers >= 3:
        score += 25
    elif timeline_markers >= 2:
        score += 15
    elif timeline_markers == 1:
        score += 5

    # Context: surrounded by chronological content
    if re.search(
        r'\b(?:timeline|chronolog|sequence|progression|series of events|'
        r'(?:january|february|march|april|may|june|july|august|september|'
        r'october|november|december))\b', context, re.I):
        score += 10

    # Penalty: emotional or generic language
    if _is_emotional_or_generic(text):
        score = score // 3

    return min(score, 100)


def _score_contradiction(text, context):
    """Score Contradictory Statements template fit."""
    score = 0
    contrast_markers = _count_contrast_terms(text)

    # Strong signal: contrast marker present
    if contrast_markers >= 1:
        score += 40

    # Medium signal: both a claim and a counter-claim present
    claim = re.search(
        r'\b(?:report(?:ed|s)?|stated?|claimed?|testified|said|alleged|'
        r'asserted|declared|official|officials?)\b', text, re.I)
    counter = re.search(
        r'\b(?:however|but|instead|contrary|discrepanc|conflict|inconsisten|'
        r'otherwise|did not|didn\'t|failed to|not|no)\b', text, re.I)
    if claim and counter:
        score += 30

    # Context: previous blocks make claims that this block refutes
    if re.search(
        r'\b(?:report(?:ed|s)?|stated?|claimed?|testified|said)\b',
        context, re.I):
        score += 15

    # Information density boost (complex contradiction)
    if _information_density(text) >= 0.5:
        score += 10

    # Penalty: emotional or generic language
    if _is_emotional_or_generic(text):
        score = score // 3

    return min(score, 100)


def _score_legal(text, context):
    """Score Legal Outcome template fit."""
    score = 0
    legal_terms = _count_legal_terms(text)

    # Strong signal: multiple legal terms (full legal passage)
    if legal_terms >= 4:
        score += 60
    elif legal_terms >= 3:
        score += 45
    elif legal_terms >= 2:
        score += 30
    elif legal_terms == 1:
        score += 15

    # Specific legal concepts carry extra weight
    if re.search(r'\b(?:verdict|guilty|not guilty|acquitted?|convict(?:ed|ion))\b', text, re.I):
        score += 15
    if re.search(r'\b(?:sentenc(?:e|ed|ing)?|years? (?:in|of)|prison|jail|'
                 r'life (?:in|sentence)|death (?:penalty|sentence))\b', text, re.I):
        score += 15
    if re.search(r'\b(?:charg(?:es?|ed|ing)|indict(?:ment|ed)|count (?:of|one|two|three))\b', text, re.I):
        score += 10

    # Context: surrounded by legal content
    if re.search(
        r'\b(?:court|judge|jury|verdict|trial|prosecut|defen[cs]e|'
        r'attorney|lawyer|charges?|sentenc)\b', context, re.I):
        score += 10

    # Penalty: emotional or generic language
    if _is_emotional_or_generic(text):
        score = score // 3

    return min(score, 100)


def _score_evidence_analysis(text, context):
    """Require a real analytical relationship, not the word evidence alone."""
    terms=_count_evidence_terms(text)
    relations=len(re.findall(r'\b(?:linked?|connected?|matched?|corroborat(?:ed|es)|placed|showed|established|confirmed|ruled out|consistent with)\b',text,re.I))
    facts=_count_facts(text)
    score=(min(terms,4)*10)+(min(relations,3)*22)+(15 if facts>=2 else 0)
    if terms<2 or not relations:score=min(score,24)
    if re.search(r'\b(?:may|might|could|unconfirmed|unclear|unknown)\b',text,re.I):score=max(0,score-8)
    if _is_emotional_or_generic(text):score//=3
    return min(score,100)


def _score_turning_point(text, context):
    """Reserve the dramatic layout for an explicit documented breakthrough."""
    major=re.search(r'\b(?:breakthrough|turning point|positive identification|identified as|arrested|charged|confessed|admitted|remains? (?:were )?found|located|indicted|convicted|verdict|major discovery|new evidence (?:showed|revealed|confirmed))\b',text,re.I)
    if not major:return 0
    score=55
    if _count_dates(text):score+=12
    if _count_names(text):score+=10
    if re.search(r'\b(?:confirmed|officially|court|police|authorities|records?)\b',text,re.I):score+=15
    if re.search(r'\b(?:allegedly|reportedly|may|might|could)\b',text,re.I):score-=25
    if _is_emotional_or_generic(text):score//=2
    return max(0,min(score,100))


_SCORERS = {
    'investigative_findings': _score_findings,
    'chronological_timeline': _score_timeline,
    'conflicting_accounts': _score_contradiction,
    'legal_proceedings': _score_legal,
    'evidence_analysis': _score_evidence_analysis,
    'case_turning_point': _score_turning_point,
}


def _build_context(blocks, index, window=2):
    """Return the text of up to `window` blocks on each side of index."""
    start = max(0, index - window)
    end = min(len(blocks), index + window + 1)
    return ' '.join(
        (blocks[i].get('text') or blocks[i].get('spoken_narration') or '')
        for i in range(start, end)
        if i != index
    )


# ------------------------------------------------------------- main analysis

def analyse_script(script_text, srt_blocks):
    """Read the full SRT and script; return structured context for placement.

    No Acts or chapters required. The engine analyses narration context directly.
    """
    script_text = script_text or ''
    blocks = list(srt_blocks or [])

    # Also try to extract narration from a script text when no SRT is provided.
    if not blocks:
        blocks = _beats_from_script_text(script_text)

    candidates = []
    excluded = []

    for i, block in enumerate(blocks):
        text = (block.get('text') or block.get('spoken_narration') or '').strip()
        if not text:
            continue
        context = _build_context(blocks, i, window=2)
        combined = text + ' ' + context

        # Hard exclusions
        if _is_excluded(text, context):
            excluded.append({
                'reason': 'excluded_passage',
                'index': i,
                'start_ms': int(block.get('start_ms', 0)),
                'end_ms': int(block.get('end_ms', 0)),
                'text': text[:80],
            })
            continue

        # Per-template scoring
        scores = {}
        for template_id, scorer in _SCORERS.items():
            s = scorer(text, context)
            if s > 0:
                scores[template_id] = s

        if not scores:
            continue

        best_template = max(scores, key=scores.get)
        candidates.append({
            'index': i,
            'text': text,
            'start_ms': int(block.get('start_ms', 0)),
            'end_ms': int(block.get('end_ms', 0)),
            'template_scores': scores,
            'best_template': best_template,
            'best_score': scores[best_template],
            'information_density': _information_density(text),
            'context': context,
            'cue_numbers': block.get('cue_numbers', [block.get('number')]),
            'cue_spans': block.get('cue_spans', []),
        })

    # Sort by best score descending, breaking ties by information density.
    candidates.sort(key=lambda c: (-c['best_score'], -c['information_density']))

    return {
        'candidates': candidates,
        'excluded': excluded[:20],
        'blocks_total': len(blocks),
        'narration_blocks': len([b for b in blocks if (b.get('text') or b.get('spoken_narration') or '').strip()]),
    }


def _beats_from_script_text(script_text):
    """Extract narration segments from raw script text as a last-resort fallback."""
    blocks = []
    beat_pattern = re.compile(
        r'(?:^|\n)\s*Beat:\s*(\d+).*?(?:^|\n)\s*Type:\s*([^\n]+)(.*?)(?=(?:^|\n)\s*Beat:|\Z)',
        re.S | re.I)
    narration_pattern = re.compile(r'(?:^|\n)\s*(?:Spoken Narration|Narration):\s*([^\n]+)', re.I)
    for m in beat_pattern.finditer(script_text or ''):
        label = m.group(1)
        typ = m.group(2).strip().upper()
        body = m.group(3)
        if 'VOICE OVER' not in typ and 'NARRATION' not in typ:
            continue
        nm = narration_pattern.search(body)
        text = nm.group(1).strip() if nm else ''
        if not text:
            continue
        idx = len(blocks)
        blocks.append({
            'number': int(label),
            'start_ms': idx * 8000,
            'end_ms': (idx + 1) * 8000,
            'text': text,
        })
    return blocks


# --------------------------------------------------------- proposal generation

def _extract_findings(text):
    """Pull individual findings from a block of text."""
    findings = []
    # Pattern: "The Nth was..." or "N: ..." or short declarative sentences
    for m in re.finditer(
            r'(?:the\s+(?:first|second|third|fourth|fifth|sixth)\s+(?:was|is|showed|revealed|found)\s+)?'
            r'((?:a|an|the|one)\s+[^.]{8,120})', text, re.I):
        findings.append(m.group(1).strip().rstrip('.'))
    # Fallback: split by sentences, keep concrete ones
    if not findings:
        sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', text)
                     if len(s.strip()) > 8
                     and re.search(r'\b(?:was|were|found|showed|revealed|had|has)\b', s, re.I)]
        findings = sentences[:5]
    return findings[:6] or [text[:200]]


def _extract_events(text):
    """Pull date+event pairs from a block of text.

    Handles dates in multiple formats:
      - March 15th, 2020  (with ordinal suffix)
      - March 15, 2020    (without ordinal)
      - May 2020          (month + year, no day)
    Also handles leading prepositions (On, By, In) and sentence boundaries.
    """
    events = []

    # Primary: "On/By/In ... Month Day(st|nd|rd|th)?, Year? ... event"
    _lead = r'(?:On|By|In|During|From|After|Before|Since|Until|As of)\s+'
    _date_full = rf'{_lead}({_MONTHS})\s+(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:,\s*)?(\d{{2,4}})?'
    # Month + year only (no day)
    _date_mo_yr = rf'{_lead}({_MONTHS})\s+(\d{{2,4}})'

    def _event_text(after):
        """Extract event text from after a date match."""
        after = re.sub(r'^[,.]+\s*', '', after).strip()
        # Take until next date marker or sentence end
        m2 = re.search(rf'(?:{_MONTHS})\s+\d{{1,2}}|(?=[.?!]\s)', after)
        return after[:m2.start()].strip().rstrip('.,;')[:140] if m2 else after[:140]

    # Pass 1: full dates with day
    for m in re.finditer(_date_full, text, re.I):
        date_part = m.group(0).strip()
        event_part = _event_text(text[m.end():])
        if event_part and len(event_part) > 5:
            events.append({'date': date_part, 'event': event_part})

    # Pass 2: month + year only (skip if already captured)
    for m in re.finditer(_date_mo_yr, text, re.I):
        full = m.group(0).strip()
        num2 = int(m.group(2))
        if num2 <= 31:
            continue  # likely day, captured above
        if any(full in e['date'] for e in events):
            continue
        event_part = _event_text(text[m.end():])
        if event_part and len(event_part) > 5:
            events.append({'date': full, 'event': event_part})

    # Fallback: standalone date (without leading preposition)
    if not events:
        s = re.search(
            rf'({_MONTHS})\s+\d{{1,2}}(?:st|nd|rd|th)?(?:\s*,\s*\d{{2,4}})?(?![0-9])',
            text, re.I)
        if s:
            after = text[s.end():].strip().rstrip('.,;')
            events.append({'date': s.group(0), 'event': after[:140]})

    if not events:
        events = []
    # Day-first dates are common in documentary narration.
    day_first = re.compile(rf'\b(\d{{1,2}})\s+({_MONTHS})(?:\s+(\d{{4}}))?\b', re.I)
    for m in day_first.finditer(text):
        after = re.split(r'[.!?](?:\s|$)', text[m.end():].lstrip(' ,'), maxsplit=1)[0]
        if after.strip():
            events.append({'date': m.group(0), 'event': after.strip(), '_anchor': m.group(0)})
    for ev in events:
        raw=ev['event']
        ev['_source']=raw
        # Conservative, explicit forensic transformations; retain source attribution in passage.
        if re.search(r'\bidentified (?:her|him|the victim)\b', raw, re.I) and not re.search(r'\b(?:not|could|may|might|allegedly)\b',raw,re.I):
            ev['event']='Identification confirmed'
        elif re.search(r'\bruled\b.*\bhomicidal violence\b',raw,re.I) and not re.search(r'\b(?:not|could|may|might|allegedly)\b',raw,re.I):
            ev['event']='Homicidal violence ruling'
        ev.setdefault('_anchor',ev['date'])
    return events[:8]


def _extract_contradiction(text):
    """Split a contradiction block into verified vs conflicting parts."""
    contrast_markers = re.compile(
        r'\b(?:however|but|yet|nevertheless|instead|contrary to|'
        r'although|despite|on the other hand)\b', re.I)
    parts = contrast_markers.split(text, maxsplit=1)
    verified = parts[0].strip()[:240] if parts else text[:240]
    conflicting = parts[1].strip()[:240] if len(parts) > 1 else ''
    return verified, conflicting


def _extract_legal(text):
    """Pull charges, verdict, sentencing from a block of text."""
    charges = re.findall(
        r'\b(?:count (?:of|one|two|three|four|five)\s+[^.]{5,80}|'
        r'charg(?:ed|es)?\s+(?:of|including|with)?\s*[^.]{5,80}|'
        r'\b[\w]+\s+charges\s+(?:including|of|such as)\s*[^.]{5,120})', text, re.I)
    verdict_m = re.search(
        r'((?:verdict:\s*[^.]+|found\s+\w+(?:\s+\w+){0,5}\s+(?:guilty|not guilty)[^.]*|'
        r'acquitted[^.]*|verdict[^.]{5,80}))', text, re.I)
    sentence_m = re.search(
        r'((?:sentenc(?:ed|ing)\s+(?:to\s+|of\s+)?[^.]+))', text, re.I)
    court_m = re.search(
        r'\b((?:[A-Z][a-z]+\s+)?(?:County|District|Circuit|Supreme|Federal|'
        r'Appellate|Superior)\s+(?:Court|Tribunal))\b', text)
    clean = [c.strip().rstrip('.') for c in charges[:5]]
    return {
        'court': (court_m.group(1) if court_m else ''),
        'charges': clean,
        'verdict': (verdict_m.group(1) if verdict_m else '').strip(),
        'sentencing': (sentence_m.group(1) if sentence_m else '').strip(),
        '_charges_empty': not clean,
    }


def _compute_reveal_timings(template_id, content, duration_s):
    """Generate per-element reveal timings for a sequence."""
    timings = {'elements': []}
    t = 0.0
    if template_id == 'investigative_findings':
        timings['elements'].append({'id': 'kicker', 'at_s': 0.0, 'dur_s': 0.45})
        t = 0.45
        timings['elements'].append({'id': 'title', 'at_s': t, 'dur_s': 0.55})
        t += 0.45
        timings['elements'].append({'id': 'divider', 'at_s': t, 'dur_s': 0.55})
        t += 0.35
        findings = content.get('findings') or []
        per = max(0.6, (duration_s - t - 1.0) / max(1, len(findings)))
        for i in range(len(findings)):
            timings['elements'].append({'id': f'finding_{i}', 'at_s': t, 'dur_s': per})
            t += per
    elif template_id == 'chronological_timeline':
        timings['elements'].append({'id': 'kicker', 'at_s': 0.0, 'dur_s': 0.45})
        t = 0.40
        timings['elements'].append({'id': 'timeline_line', 'at_s': t, 'dur_s': duration_s * 0.75})
        events = content.get('events') or []
        per = max(0.8, (duration_s - t - 1.0) / max(1, len(events)))
        for i in range(len(events)):
            timings['elements'].append({'id': f'event_{i}_date', 'at_s': t + 0.1, 'dur_s': 0.4})
            timings['elements'].append({'id': f'event_{i}_desc', 'at_s': t + 0.35, 'dur_s': 0.5})
            t += per
    elif template_id == 'conflicting_accounts':
        timings['elements'].append({'id': 'kicker', 'at_s': 0.0, 'dur_s': 0.45})
        t = 0.35
        timings['elements'].append({'id': 'verified_label', 'at_s': t, 'dur_s': 0.4})
        timings['elements'].append({'id': 'verified_body', 'at_s': t + 0.15, 'dur_s': 0.6})
        t += 1.0
        timings['elements'].append({'id': 'divider', 'at_s': t, 'dur_s': 0.55})
        t += 0.40
        timings['elements'].append({'id': 'conflicting_label', 'at_s': t, 'dur_s': 0.4})
        timings['elements'].append({'id': 'conflicting_body', 'at_s': t + 0.15, 'dur_s': 0.6})
    elif template_id == 'legal_proceedings':
        timings['elements'].append({'id': 'kicker', 'at_s': 0.0, 'dur_s': 0.45})
        t = 0.30
        timings['elements'].append({'id': 'charges_label', 'at_s': t, 'dur_s': 0.4})
        t += 0.30
        charges = content.get('charges') or []
        per = max(0.4, (duration_s - t - 3.0) / max(1, len(charges) + 2))
        for i in range(len(charges)):
            timings['elements'].append({'id': f'charge_{i}', 'at_s': t, 'dur_s': per})
            t += per
        timings['elements'].append({'id': 'verdict_divider', 'at_s': t, 'dur_s': 0.5})
        t += 0.35
        timings['elements'].append({'id': 'verdict', 'at_s': t + 0.15, 'dur_s': 0.55})
        t += 0.60
        if content.get('sentencing'):
            timings['elements'].append({'id': 'sentencing', 'at_s': t + 0.15, 'dur_s': 0.5})
    return timings


def _build_reason(template_id, cand):
    """Human-readable reason why this block was recommended."""
    text = cand['text']
    density = cand.get('information_density', 0)
    scores = cand['template_scores']
    reasons = []
    if template_id == 'investigative_findings':
        if _count_enumeration(text) >= 2:
            reasons.append(f'block enumerates {_count_enumeration(text)} evidence items that benefit from structured visual presentation')
        if _count_facts(text) >= 3:
            reasons.append(f'contains {_count_facts(text)} concrete factual statements')
        if density >= 0.5:
            reasons.append('high information density rewards visual organisation')
    elif template_id == 'chronological_timeline':
        dates = _count_dates(text)
        if dates >= 2:
            reasons.append(f'presents {dates} distinct dates that a timeline clarifies for the viewer')
        if _count_timeline_terms(text) >= 2:
            reasons.append('sequential time markers benefit from a visual chronology')
    elif template_id == 'conflicting_accounts':
        if _count_contrast_terms(text) >= 1:
            reasons.append('explicit contrast marker signals two competing claims')
        claim = bool(re.search(r'\b(?:report|stated|claimed|testified|said)\b', text, re.I))
        counter = bool(re.search(r'\b(?:however|but|instead|contrary|discrepanc)\b', text, re.I))
        if claim and counter:
            reasons.append('contains both a claim and a counter-claim, ideal for side-by-side display')
    elif template_id == 'legal_proceedings':
        lt = _count_legal_terms(text)
        if lt >= 3:
            reasons.append(f'legal passage with {lt} legal-domain terms warrants structured presentation')
        if re.search(r'\b(?:verdict|guilty|not guilty)\b', text, re.I):
            reasons.append('verdict language carries high documentary significance')
    elif template_id == 'evidence_analysis':
        reasons.append('the narration establishes documented relationships between multiple evidence points')
    elif template_id == 'case_turning_point':
        reasons.append('the narration states a documented development that materially changes the case')
    if not reasons:
        reasons.append('narration passage fits the selected template context')
    return '. '.join(reasons).capitalize() + '.'


def _propose_content(template_id, text):
    """Build content payload for a template from the block text."""
    if template_id == 'investigative_findings':
        findings = _extract_findings(text)
        title = 'Key Findings'
        m = re.search(r'(?:the|a)\s+([a-z ]{4,30})\s+(?:was|were|is|are|showed)', text, re.I)
        if m:
            title = m.group(1).strip().title()[:60] or 'Key Findings'
        return {
            'kicker': 'Investigative Findings',
            'title': title,
            'findings': findings,
        }
    if template_id == 'chronological_timeline':
        events = _extract_events(text)
        return {'title': 'Forensic findings' if re.search(r'forensic sciences',text,re.I) else 'Sequence of events', 'events': events}
    if template_id == 'conflicting_accounts':
        v, c = _extract_contradiction(text)
        return {
            'title': 'Discrepancy',
            'verified': v,
            'verified_label': 'First account',
            'conflicting': c,
            'conflicting_label': 'Contrasting information',
        }
    if template_id == 'legal_proceedings':
        return {'title': 'Legal Outcome', **_extract_legal(text)}
    if template_id == 'evidence_analysis':
        sentences=[s.strip().rstrip('.') for s in re.split(r'(?<=[.!?])\s+',text)
                   if len(s.split())>=5 and (_count_evidence_terms(s) or re.search(r'\b(?:linked?|matched?|confirmed|showed|placed|connected)\b',s,re.I))]
        return {'title':'Documented connections','evidence':[{'text':s[:150],'status':'DOCUMENTED'} for s in sentences[:4]]}
    if template_id == 'case_turning_point':
        dates=re.findall(rf'\b(?:{_MONTHS})\s+\d{{1,2}}(?:,?\s+\d{{4}})?\b',text,re.I)[:2]
        headline=re.split(r'(?<=[.!?])\s+',text.strip())[0][:110]
        status='CONFIRMED' if re.search(r'\b(?:confirmed|convicted|identified|arrested|charged)\b',text,re.I) else 'DOCUMENTED DEVELOPMENT'
        return {'title':'Case turning point','question':'WHAT CHANGED THE CASE?',
                'dates':dates,'headline':headline,'status':status}
    return {}


# ----------------------------------------------------------- suggestions

def suggest_sequences(analysis, srt_blocks, film_duration_s):
    """Convert analysis candidates into concrete recommendations.

    For each template, picks the BEST candidate (highest per-template score),
    not the first one that happens to have a non-zero score. Templates whose
    best candidate scores below MIN_TEMPLATE_SCORE are skipped.

    MIN_TEMPLATE_SCORE is set very low (10) because real documentary narration
    is often terse — blocks of 5-15 words are common, and a single concrete
    detail (one date, one enumerated finding, one contrast marker) is enough
    signal to warrant surfacing. The user judges each recommendation via
    Preview / Approve / Reject. Volume is controlled by:
      - max 12 recommendations per film (LIMITS['max_per_film'])
      - 20s minimum spacing between adjacent recommendations
      - diversity constraint (each template used at most once)
    """
    candidates = analysis.get('candidates') or []
    if not candidates:
        return []

    MIN_TEMPLATE_SCORE = 10

    from motion_qc import full_qc
    from motion_render import build_spec_sequence
    selected, failures = [], []
    for cand in candidates:
        if len(_extract_events(cand['text'])) >= 2:
            cand['template_scores']['chronological_timeline'] = 100
    for score, template, cand in sorted(((score, template, cand) for cand in candidates
            for template, score in cand['template_scores'].items()), key=lambda x: -x[0]):
        if score < MIN_TEMPLATE_SCORE or len(selected) >= LIMITS['max_per_film']:
            failures.append({'index':cand['index'],'template':template,'qc_reasons':['Below relevance threshold or recommendation limit reached.']}); continue
        start, end = cand['start_ms']/1000, cand['end_ms']/1000
        if any(start < x['end_s'] + LIMITS['min_spacing_s'] and end > x['start_s'] - LIMITS['min_spacing_s'] for x in selected):
            failures.append({'index':cand['index'],'template':template,'qc_reasons':['Overlaps or is too close to a higher-ranked recommendation.']}); continue
        content = _propose_content(template, cand['text'])
        # Do not turn a single date or an incomplete contrast into an evidence card.
        if template == 'investigative_findings':
            content['findings'] = [x.strip().rstrip('.') for x in re.split(r'(?<=[.!?])\s+', cand['text']) if 5 <= len(x.split()) <= 15][:4]
            if len(_extract_events(cand['text'])) >= 2:
                failures.append({'index':cand['index'],'template':template,'qc_reasons':['Dated events are better suited to chronology.']}); continue
        if template == 'conflicting_accounts' and not re.search(r'\b(?:said|claimed|stated|reported|told|testified|account)\b',cand['text'],re.I):
            failures.append({'index':cand['index'],'template':template,'qc_reasons':['No attributed account.']}); continue
        if template == 'conflicting_accounts' and not all(re.search(r'\b(?:said|claimed|stated|reported|told|testified|showed|revealed|found|account)\b',content.get(k,''),re.I) for k in ('verified','conflicting')):
            failures.append({'index':cand['index'],'template':template,'qc_reasons':['Two supported accounts required.']}); continue
        if template == 'legal_proceedings' and not (content.get('verdict') or content.get('sentencing') or content.get('charges')):
            continue
        if template == 'investigative_findings' and re.search(r'\b(?:what follows|unbroken recording|probable cause hearing)\b',cand['text'],re.I):
            continue
        qc = full_qc(cand['text'], content, template, start, end, film_duration_s, cand.get('context',''))
        reasons = list(qc['reasons'])
        if template == 'chronological_timeline' and len(content['events']) < 2: reasons.append('At least two dated events required.')
        if template == 'conflicting_accounts' and not all(content.get(k) for k in ('verified','conflicting')): reasons.append('Both accounts required.')
        if template == 'investigative_findings' and (len(content['findings']) < 2 or not (_count_evidence_terms(cand['text']) or _count_enumeration(cand['text']))): reasons.append('At least two complete findings and an explicit evidence signal required.')
        if reasons:
            failures.append({'index':cand['index'],'template':template,'qc_reasons':reasons}); continue
        spec = {'id':'mg_'+hashlib.sha256(f"{cand['index']}|{template}|{start}".encode()).hexdigest()[:12],
                'template':template,'start_s':start,'end_s':end,'content':content,
                'score':score,'reason':_build_reason(template,cand),'narration_passage':cand['text'],
                'narration_binding':cand.get('cue_numbers',[])}
        if template == 'chronological_timeline' and len(content['events']) <= 3:
            spec['composition'] = {'layout':'horizontal'}
        seq = build_spec_sequence(spec)
        # Bind each group to its actual source phrase, never an arbitrary stagger.
        spans = cand.get('cue_spans', [])
        if seq.meta.get('layout') == 'cinematic_v3':
            joined = ' '.join(x['text'] for x in spans)
            offsets=[]; cursor=0
            for span in spans:
                offsets.append(cursor); cursor+=len(span['text'])+1
            def anchor(needle):
                at=joined.casefold().find(needle.casefold()) if needle else -1
                if at<0: return None
                idx=max(i for i,v in enumerate(offsets) if v<=at)
                return max(0,spans[idx]['start_ms']/1000-start)
            if template=='investigative_findings': needles=content['findings'][:4]
            elif template=='chronological_timeline': needles=[v.get('_anchor',v['date']) for v in content['events'][:4]]
            else: needles=[content['verified'],content['conflicting']]
            times=[anchor(v) for v in needles]
            if any(v is None for v in times):
                failures.append({'index':cand['index'],'template':template,'qc_reasons':['Source phrase timing unavailable; manual review required.']}); continue
            for el in seq.elements:
                group=el.style.get('group')
                if group is not None: el.t_in=times[group]
                el.anim_in_dur=min(.28,max(.01,end-start-el.t_in))
        spec['composition'] = {'layout':seq.meta.get('layout','default')}
        spec['reveal_timings'] = {'elements':[{'id':str(i),'at_s':e.t_in,'dur_s':e.anim_in_dur} for i,e in enumerate(seq.elements)]}
        sfx_map={
            'investigative_findings':('01_findings_entry_swish.wav','01_findings_reveal_click.wav'),
            'chronological_timeline':('02_timeline_line_sweep.wav','02_timeline_date_tick.wav'),
            'conflicting_accounts':('03_accounts_panel_swish.wav','03_accounts_word_click.wav'),
            'legal_proceedings':('04_legal_paper_reveal.wav','04_legal_charge_tick.wav'),
            'evidence_analysis':('05_evidence_card_pop.wav','05_evidence_connection_sweep.wav'),
            'case_turning_point':('06_turning_point_rise.wav','06_turning_point_impact.wav'),
        }
        entry,detail=sfx_map[template]
        keyframes=[e.t_in for e in seq.elements if e.kind in ('finding','date','account','charge','evidence_card','headline','stamp','status')]
        spec['sfx_events']=[{'id':'entry','at_s':0.0,'file':entry,'gain_db':-18.0,'enabled':True}]
        spec['sfx_events'] += [{'id':f'detail_{i}','at_s':round(v,3),'file':detail,'gain_db':-20.0,'enabled':True} for i,v in enumerate(keyframes[:5])]
        spec['placement']='full_screen'
        spec['confidence']=round(min(1.0,max(0.0,score/100.0)),2)
        spec['source_references']={'srt_cues':cand.get('cue_numbers',[]),'production_script':True}
        if any(e.t_in+e.anim_in_dur > end-start for e in seq.elements):
            failures.append({'index':cand['index'],'template':template,'qc_reasons':['Animation exceeds narration window.']}); continue
        spec['qc'] = {k:qc[k+'_reason'] for k in ('editorial','visual','timing')}
        selected.append(spec)
    analysis['_qc_failures'] = failures
    return sorted(selected,key=lambda x:x['start_s'])


def project_narration_windows(project, timeline):
    """Map SRT cues to the master clock; never cross inserted soundbites."""
    result=[]
    for seg in timeline['segments']:
        if seg['kind'] != 'narration': continue
        lo,hi=round(seg['source_in_s']*1000),round(seg['source_out_s']*1000)
        offset=round(seg['timeline_in_s']*1000)-lo
        group=[]
        def flush():
            if group:
                result.append({'text':' '.join(b['text'] for b in group),'start_ms':group[0]['start_ms']+offset,
                    'end_ms':group[-1]['end_ms']+offset,'cue_numbers':[b.get('number') for b in group], 'cue_spans':[{'text':b['text'],'start_ms':b['start_ms']+offset,'end_ms':b['end_ms']+offset} for b in group]})
                group.clear()
        for b in (project.get('srt') or {}).get('blocks',[]):
            if b['start_ms'] < lo or b['end_ms'] > hi: continue
            if _is_excluded(b['text']): flush(); continue
            if group and (b['start_ms']-group[-1]['end_ms']>1200 or b['end_ms']-group[0]['start_ms']>22000): flush()
            group.append(b)
            if b['end_ms']-group[0]['start_ms']>=10000 and b['text'].rstrip().endswith(('.', '?','!')): flush()
        flush()
    return result


# ---------------------------------------------------------------- signature

def signature(project):
    """Hash used to invalidate cached analysis when script/SRT change."""
    srt = project.get('srt') or {}
    blocks = (srt.get('blocks') if isinstance(srt, dict) else None) or []
    parts = [
        str((project.get('production_script') or {}).get('text', '')),
        json.dumps(blocks, sort_keys=True, default=str),
        json.dumps(project.get('voiceover') or {},sort_keys=True,default=str),
        json.dumps((project.get('documentary_beat_review') or {}).get('sound_bites',[]),sort_keys=True,default=str),
        str(VERSION),
    ]
    return hashlib.sha256('|'.join(parts).encode()).hexdigest()[:24]


