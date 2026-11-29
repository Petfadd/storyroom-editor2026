"""Assign a semantic role to each extracted reference cue.

The role is not guessed from the filename: it comes from where the cue sits in its demo
and what it sounds like. Every demo opens with its panel/montage entrance; a tick is a
very short high-centroid click; a stamp/impact is broadband with an instant attack; a
sweep or rise has a long attack; a card pop is a short low-mid blip.

Used by `build_reference_sfx_library.py` to fill the slots `motion_sfx.CATEGORY_SFX_DEFAULTS`
expects, and to name the rest of the library by measurement.
"""
from __future__ import annotations

# demo file stem -> {event index: (role, description)}
ROLES = {
    '01_investigative_findings_demo': {
        0: ('panel_entry', 'panel entrance sweep'),
        1: ('tick', 'evidence marker tick'),
        2: ('card_pop', 'finding card reveal'),
        3: ('ui_click', 'status blip'),
        4: ('word_click', 'highlight click'),
        5: ('impact', 'finding impact'),
        6: ('sweep', 'panel exit sweep'),
    },
    '02_chronological_timeline_demo': {
        0: ('sweep', 'timeline build sweep'),
        1: ('tick', 'date tick'),
        2: ('tick', 'date tick'),
        3: ('tick', 'date tick'),
        4: ('sweep', 'timeline completion sweep'),
    },
    '03_conflicting_accounts_demo': {
        0: ('panel_entry', 'accounts panel entrance'),
        2: ('impact', 'comparison hit'),
        3: ('word_click', 'word highlight'),
        6: ('sweep', 'accounts panel sweep'),
    },
    '04_legal_proceedings_demo': {
        0: ('panel_entry', 'legal panel entrance'),
        1: ('impact', 'charge stamp'),
        2: ('tick', 'document tick'),
        3: ('sweep', 'paper reveal sweep'),
        4: ('tick', 'charge tick'),
        5: ('tick', 'charge tick'),
        6: ('sweep', 'legal panel exit sweep'),
    },
    '05_evidence_analysis_demo': {
        0: ('panel_entry', 'evidence board entrance'),
        1: ('sweep', 'connection sweep'),
        2: ('card_pop', 'evidence card pop'),
        3: ('ui_click', 'status click'),
        4: ('impact', 'evidence impact'),
        5: ('sweep', 'connection sweep'),
        6: ('ui_click', 'card blip'),
        9: ('sweep', 'evidence reveal sweep'),
    },
    '06_case_turning_point_demo': {
        0: ('impact', 'turning point impact'),
        1: ('ui_click', 'turning point blip'),
    },
    '01_person_dossier_demo': {
        0: ('panel_entry', 'dossier entrance'),
    },
    '02_audio_transcript_911_demo': {
        1: ('ui_click', 'transcript blip'),
    },
    '03_message_thread_demo': {
        0: ('panel_entry', 'message thread entrance'),
        1: ('card_pop', 'message bubble pop'),
        4: ('ui_click', 'message blip'),
        5: ('impact', 'thread impact'),
    },
    '04_location_distance_demo': {
        0: ('panel_entry', 'map entrance'),
        1: ('sweep', 'distance line draw'),
        2: ('ui_click', 'map blip'),
    },
    '00_style_variation_showcase': {
        0: ('ui_click', 'style variant blip'),
        1: ('sweep', 'style variant sweep'),
        2: ('card_pop', 'style variant card'),
        3: ('sweep', 'style variant sweep'),
        4: ('tick', 'style variant tick'),
        5: ('sweep', 'style variant sweep'),
        6: ('impact', 'style variant impact'),
    },
}

# Which extracted cue fills each slot `motion_sfx.CATEGORY_SFX_DEFAULTS` uses.
# Chosen across demos so the six category demos do not all sound identical.
SLOT_SOURCE = {
    'panel_entry': '01_investigative_findings_demo__00.wav',
    'finding_reveal': '01_investigative_findings_demo__02.wav',
    'status_pop': '01_investigative_findings_demo__03.wav',
    'line_sweep': '02_chronological_timeline_demo__04.wav',
    'date_tick': '02_chronological_timeline_demo__01.wav',
    'event_reveal': '01_investigative_findings_demo__05.wav',
    'word_highlight': '01_investigative_findings_demo__04.wav',
    'comparison_hit': '03_conflicting_accounts_demo__02.wav',
    'paper_reveal': '04_legal_proceedings_demo__03.wav',
    'charge_tick': '04_legal_proceedings_demo__01.wav',
    'stamp_contact': '04_legal_proceedings_demo__02.wav',
    'card_pop': '05_evidence_analysis_demo__02.wav',
    'status_click': '05_evidence_analysis_demo__03.wav',
    'connection_sweep': '05_evidence_analysis_demo__01.wav',
    'turning_rise': '06_case_turning_point_demo__00.wav',
    'turning_impact': '05_evidence_analysis_demo__04.wav',
    'type_reveal': '03_conflicting_accounts_demo__03.wav',
}

# names for slots that exist only because the same cue is reused in the defaults table
SLOT_ALIASES = {
    'finding_reveal': 'finding reveal click',
}


# ---------------------------------------------------------------------------
# The kit names its cues after its own synthesiser (`sfxlib:rwhoosh-2`). Those sounds
# are generated, and the approved rule is that motion-graphics sound comes from the
# reference videos and is never a synthesised approximation. So every kit cue is
# resolved to an extracted reference cue with the role it plays.
# ---------------------------------------------------------------------------
SFXLIB_ROLE = {
    'bass-hit-1': 'impact',      'bass-hit-2': 'impact',
    'click-mech-1': 'ui_click',  'click-mech-2': 'ui_click',
    'click-muted-1': 'ui_click', 'click-muted-2': 'ui_click', 'click-muted-3': 'ui_click',
    'doc-1': 'sweep',
    'impact-tr-1': 'impact',     'impact-tr-2': 'impact',
    'key-soft-1': 'ui_click',    'key-soft-3': 'ui_click',    'key-soft-5': 'ui_click',
    'notify-1': 'tick',
    'paper-1': 'sweep',          'paper-2': 'sweep',
    'pop-soft-1': 'card_pop',
    'pulse-low-2': 'impact',
    'riser-2': 'sweep',
    'rwhoosh-1': 'panel_entry',  'rwhoosh-2': 'panel_entry',  'rwhoosh-3': 'panel_entry',
    'scan-1': 'sweep',
    'thump-deep-2': 'impact',
    'tick-1': 'tick',            'tick-2': 'tick',            'tick-seq-1': 'tick',
    'type-strike-1': 'ui_click',
    'whoosh-dir-r': 'panel_entry', 'whoosh-mid-1': 'panel_entry',
    'whoosh-short-1': 'panel_entry', 'whoosh-short-2': 'panel_entry',
}

# Which reference demo belongs to each motion-graphics category.
CATEGORY_REFERENCE_STEM = {
    'investigative_findings': '01_investigative_findings_demo',
    'chronological_timeline': '02_chronological_timeline_demo',
    'conflicting_accounts':   '03_conflicting_accounts_demo',
    'legal_proceedings':      '04_legal_proceedings_demo',
    'evidence_analysis':      '05_evidence_analysis_demo',
    'case_turning_point':     '06_case_turning_point_demo',
    'person_dossier':         '01_person_dossier_demo',
    'audio_transcript':       '02_audio_transcript_911_demo',
    'message_thread':         '03_message_thread_demo',
    'location_distance':      '04_location_distance_demo',
    'style_showcase':         '00_style_variation_showcase',
}

_CUE_INDEX: dict | None = None


def _cue_index() -> dict:
    """{stem: {role: [filenames in the order they occur in the demo]}}."""
    global _CUE_INDEX
    if _CUE_INDEX is not None:
        return _CUE_INDEX
    index: dict = {}
    for stem, roles in ROLES.items():
        per: dict = {}
        for idx in sorted(roles):
            role = roles[idx][0]
            per.setdefault(role, []).append(f'{stem}__{idx:02d}.wav')
        index[stem] = per
    _CUE_INDEX = index
    return index


def reference_cue(sfxlib_id: str, category: str | None = None) -> str | None:
    """Filename of the extracted reference cue that should sound for this kit cue.

    Prefers a cue from the category's own demo so each design keeps its own sound;
    falls back to the same role taken from another demo.
    """
    role = SFXLIB_ROLE.get(str(sfxlib_id))
    if not role:
        return None
    index = _cue_index()
    stem = CATEGORY_REFERENCE_STEM.get(str(category or ''))
    if stem and index.get(stem, {}).get(role):
        return index[stem][role][0]
    # fall back: first demo that has this role, in a stable order
    for demo_stem in sorted(index):
        if index[demo_stem].get(role):
            return index[demo_stem][role][0]
    return None
