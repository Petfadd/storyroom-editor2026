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
