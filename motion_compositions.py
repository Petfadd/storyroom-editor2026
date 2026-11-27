"""Cinematic composition variations for motion graphics.

Each template has multiple layout variations. The analyzer selects the variation
that best fits the content characteristics (text length, density, structure).

Variations are defined as functions that take (content, duration_s) and return
a Sequence with appropriate geometry and animation timing.
"""
from __future__ import annotations

from motion_templates import (
    Element, Sequence, rel,
    anim_mask_wipe, anim_fade, anim_slide_in, anim_rise,
    anim_scale_in, anim_divider_expand, anim_none,
    ease_out_cubic, ease_in_out_cubic, ease_out_quart,
)


# ============================================================ Investigative Findings

def investigative_findings_classic(content, duration_s):
    """Classic: left-aligned, kicker → title → divider → sequential bullets."""
    kicker = content.get('kicker', 'Investigative Findings')
    title = content.get('title', 'Key Findings')
    findings = list(content.get('findings') or [])[:6]
    elements = []
    t = 0.0

    elements.append(Element('kicker', rel(0.06, 0.10, 0.5, 0.04), text=kicker,
                            style={'size_ratio': 0.022, 'color': 'accent', 'uppercase': True,
                                   'letter_spacing_em': 0.18, 'font_kind': 'body'},
                            t_in=t, anim_in='mask_wipe', anim_in_dur=0.45))
    t += 0.25
    elements.append(Element('title', rel(0.06, 0.17, 0.80, 0.14), text=title,
                            style={'size_ratio': 0.075, 'color': 'text', 'font_kind': 'display',
                                   'max_lines': 2},
                            t_in=t, anim_in='mask_wipe', anim_in_dur=0.55))
    t += 0.40
    elements.append(Element('divider', rel(0.06, 0.33, 0.12, 0.0045),
                            style={'color': 'accent'},
                            t_in=t, anim_in='divider_expand', anim_in_dur=0.55))
    t += 0.35

    if findings:
        bullet_start_y = 0.37
        bullet_step = min(0.10, 0.55 / max(1, len(findings)))
        per_bullet = max(0.4, (duration_s - t - 1.5) / max(1, len(findings)))
        for i, line in enumerate(findings):
            elements.append(Element('bullet', rel(0.06, bullet_start_y + i * bullet_step, 0.82, bullet_step * 0.95),
                                    text=line,
                                    style={'size_ratio': 0.028, 'color': 'muted', 'font_kind': 'body',
                                           'bullet': True, 'max_lines': 2},
                                    t_in=t, anim_in='rise', anim_in_dur=0.55))
            t += per_bullet

    return Sequence('investigative_findings', duration_s, title=title,
                    elements=elements, meta={'findings': len(findings), 'layout': 'classic'})


def investigative_findings_centered(content, duration_s):
    """Centered: title centered, divider centered, bullets stacked center."""
    kicker = content.get('kicker', 'Investigative Findings')
    title = content.get('title', 'Key Findings')
    findings = list(content.get('findings') or [])[:5]
    elements = []
    t = 0.0

    elements.append(Element('kicker', rel(0.25, 0.12, 0.5, 0.04), text=kicker,
                            style={'size_ratio': 0.020, 'color': 'accent', 'uppercase': True,
                                   'letter_spacing_em': 0.25, 'font_kind': 'body', 'center': True},
                            t_in=t, anim_in='fade', anim_in_dur=0.5))
    t += 0.30
    elements.append(Element('title', rel(0.15, 0.20, 0.70, 0.16), text=title,
                            style={'size_ratio': 0.070, 'color': 'text', 'font_kind': 'display',
                                   'max_lines': 2, 'center': True},
                            t_in=t, anim_in='scale_in', anim_in_dur=0.65))
    t += 0.50
    elements.append(Element('divider', rel(0.35, 0.38, 0.30, 0.004),
                            style={'color': 'accent'},
                            t_in=t, anim_in='divider_expand', anim_in_dur=0.60))
    t += 0.40

    if findings:
        bullet_start_y = 0.42
        bullet_step = min(0.11, 0.50 / max(1, len(findings)))
        per_bullet = max(0.5, (duration_s - t - 1.0) / max(1, len(findings)))
        for i, line in enumerate(findings):
            elements.append(Element('bullet', rel(0.20, bullet_start_y + i * bullet_step, 0.60, bullet_step * 0.90),
                                    text=line,
                                    style={'size_ratio': 0.026, 'color': 'muted', 'font_kind': 'body',
                                           'bullet': True, 'max_lines': 2, 'center': True},
                                    t_in=t, anim_in='fade', anim_in_dur=0.55))
            t += per_bullet

    return Sequence('investigative_findings', duration_s, title=title,
                    elements=elements, meta={'findings': len(findings), 'layout': 'centered'})


# ============================================================ Chronological Timeline

def chronological_timeline_vertical(content, duration_s):
    """Vertical timeline on left, events to right."""
    events = list(content.get('events') or [])[:8]
    title = content.get('title', 'Chronology')
    elements = []
    t = 0.0

    elements.append(Element('kicker', rel(0.06, 0.08, 0.5, 0.04), text=title,
                            style={'size_ratio': 0.022, 'color': 'accent', 'uppercase': True,
                                   'letter_spacing_em': 0.18, 'font_kind': 'body'},
                            t_in=t, anim_in='mask_wipe', anim_in_dur=0.45))
    t += 0.30

    line_top = 0.16; line_bottom = 0.88
    elements.append(Element('timeline_line', rel(0.08, line_top, 0.0025, line_bottom - line_top),
                            style={'color': 'accent'},
                            t_in=t, anim_in='timeline_grow', anim_in_dur=duration_s * 0.75))

    if events:
        per_event = max(0.6, (duration_s - t - 1.0) / max(1, len(events)))
        step = (line_bottom - line_top) / max(1, len(events))
        for i, ev in enumerate(events):
            y = line_top + i * step
            elements.append(Element('marker', rel(0.074, y + step * 0.2, 0.012, 0.012),
                                    style={'color': 'accent', 'shape': 'circle'},
                                    t_in=t + 0.05, anim_in='scale_in', anim_in_dur=0.4))
            date_text = (ev.get('date') or '').strip() or 'Date'
            elements.append(Element('date', rel(0.10, y, 0.18, step * 0.5),
                                    text=date_text,
                                    style={'size_ratio': 0.026, 'color': 'accent',
                                           'font_kind': 'display'},
                                    t_in=t + 0.10, anim_in='fade', anim_in_dur=0.4))
            event_text = (ev.get('event') or '').strip() or ''
            elements.append(Element('event', rel(0.10, y + step * 0.32, 0.78, step * 0.65),
                                    text=event_text,
                                    style={'size_ratio': 0.022, 'color': 'text', 'font_kind': 'body',
                                           'max_lines': 2},
                                    t_in=t + 0.25, anim_in='rise', anim_in_dur=0.5))
            t += per_event

    return Sequence('chronological_timeline', duration_s, title=title, elements=elements,
                    meta={'events': len(events), 'layout': 'vertical'})


def chronological_timeline_horizontal(content, duration_s):
    events=list(content.get('events') or [])[:3]
    title=content.get('title','Sequence of events')
    elements=[Element('kicker',rel(.07,.08,.86,.06),text='CHRONOLOGY',style={'size_ratio':.032,'color':'accent','uppercase':True},anim_in='mask_wipe',anim_in_dur=.35),
              Element('title',rel(.07,.17,.86,.16),text=title,style={'size_ratio':.085,'font_kind':'display','uppercase':True,'max_lines':2},t_in=.15,anim_in='mask_wipe',anim_in_dur=.55),
              Element('divider',rel(.07,.37,.86,.005),style={'color':'accent'},t_in=.45,anim_in='mask_wipe',anim_in_dur=.6)]
    n=max(1,len(events)); cell=.86/n
    for i,ev in enumerate(events):
        x=.07+i*cell; t=.7+i*max(.8,(duration_s-2)/n)
        elements.extend([Element('marker',rel(x,.43,.014,.024),style={'color':'accent','shape':'circle'},t_in=t,anim_in='fade',anim_in_dur=.35),
          Element('date',rel(x,.49,cell-.035,.12),text=ev.get('date',''),style={'size_ratio':.075,'color':'accent','font_kind':'display','uppercase':True},t_in=t,anim_in='mask_wipe',anim_in_dur=.45),
          Element('event',rel(x,.64,cell-.035,.24),text=ev.get('event',''),style={'size_ratio':.043,'font_kind':'body','max_lines':4},t_in=t+.25,anim_in='rise',anim_in_dur=.5)])
    return Sequence('chronological_timeline',duration_s,title=title,elements=elements,meta={'layout':'horizontal','events':len(events)})


# ============================================================ Contradictory Statements

def contradictory_statements_split(content, duration_s):
    """Split: verified top, conflicting bottom, divider between."""
    verified = content.get('verified', '') or ''
    conflicting = content.get('conflicting', '') or ''
    verified_label = content.get('verified_label', 'Verified')
    conflicting_label = content.get('conflicting_label', 'Conflicting')
    title = content.get('title', 'Discrepancy')
    elements = []
    t = 0.0

    elements.append(Element('kicker', rel(0.06, 0.10, 0.5, 0.04), text=title,
                            style={'size_ratio': 0.022, 'color': 'accent', 'uppercase': True,
                                   'letter_spacing_em': 0.18, 'font_kind': 'body'},
                            t_in=t, anim_in='mask_wipe', anim_in_dur=0.45))
    t += 0.35

    elements.append(Element('label', rel(0.06, 0.20, 0.30, 0.035), text=verified_label.upper(),
                            style={'size_ratio': 0.020, 'color': 'text', 'uppercase': True,
                                   'letter_spacing_em': 0.18, 'font_kind': 'body'},
                            t_in=t, anim_in='fade', anim_in_dur=0.4))
    elements.append(Element('body', rel(0.06, 0.25, 0.85, 0.20), text=verified,
                            style={'size_ratio': 0.032, 'color': 'text', 'font_kind': 'display',
                                   'max_lines': 3, 'accent_bar': True, 'accent_color': 'text'},
                            t_in=t + 0.15, anim_in='mask_wipe', anim_in_dur=0.6))
    t += 1.0

    elements.append(Element('divider', rel(0.06, 0.49, 0.85, 0.0035),
                            style={'color': 'accent'},
                            t_in=t, anim_in='divider_expand', anim_in_dur=0.55))
    t += 0.40

    elements.append(Element('label', rel(0.06, 0.53, 0.30, 0.035), text=conflicting_label.upper(),
                            style={'size_ratio': 0.020, 'color': 'accent', 'uppercase': True,
                                   'letter_spacing_em': 0.18, 'font_kind': 'body'},
                            t_in=t, anim_in='fade', anim_in_dur=0.4))
    elements.append(Element('body', rel(0.06, 0.58, 0.85, 0.20), text=conflicting,
                            style={'size_ratio': 0.032, 'color': 'muted', 'font_kind': 'display',
                                   'max_lines': 3, 'accent_bar': True, 'accent_color': 'accent',
                                   'italic': True},
                            t_in=t + 0.15, anim_in='mask_wipe', anim_in_dur=0.6))

    return Sequence('contradictory_statements', duration_s, title=title, elements=elements,
                    meta={'has_verified': bool(verified), 'has_conflicting': bool(conflicting), 'layout': 'split'})


def contradictory_statements_side_by_side(content, duration_s):
    """Side-by-side: verified left column, conflicting right column."""
    verified = content.get('verified', '') or ''
    conflicting = content.get('conflicting', '') or ''
    title = content.get('title', 'Discrepancy')
    elements = []
    t = 0.0

    elements.append(Element('kicker', rel(0.06, 0.08, 0.5, 0.04), text=title,
                            style={'size_ratio': 0.022, 'color': 'accent', 'uppercase': True,
                                   'letter_spacing_em': 0.18, 'font_kind': 'body'},
                            t_in=t, anim_in='mask_wipe', anim_in_dur=0.45))
    t += 0.35

    mid_x = 0.50
    elements.append(Element('divider_v', rel(mid_x - 0.0015, 0.16, 0.003, 0.65),
                            style={'color': 'accent'},
                            t_in=t, anim_in='timeline_grow', anim_in_dur=0.60))
    t += 0.30

    elements.append(Element('label', rel(0.06, 0.18, 0.40, 0.035), text='VERIFIED',
                            style={'size_ratio': 0.018, 'color': 'text', 'uppercase': True,
                                   'letter_spacing_em': 0.18, 'font_kind': 'body'},
                            t_in=t, anim_in='fade', anim_in_dur=0.4))
    elements.append(Element('body', rel(0.06, 0.24, 0.42, 0.50), text=verified,
                            style={'size_ratio': 0.028, 'color': 'text', 'font_kind': 'display',
                                   'max_lines': 5, 'accent_bar': True, 'accent_color': 'text'},
                            t_in=t + 0.15, anim_in='mask_wipe', anim_in_dur=0.60))

    elements.append(Element('label', rel(mid_x + 0.02, 0.18, 0.40, 0.035), text='CONFLICTING',
                            style={'size_ratio': 0.018, 'color': 'accent', 'uppercase': True,
                                   'letter_spacing_em': 0.18, 'font_kind': 'body'},
                            t_in=t + 0.30, anim_in='fade', anim_in_dur=0.4))
    elements.append(Element('body', rel(mid_x + 0.02, 0.24, 0.42, 0.50), text=conflicting,
                            style={'size_ratio': 0.028, 'color': 'muted', 'font_kind': 'display',
                                   'max_lines': 5, 'accent_bar': True, 'accent_color': 'accent',
                                   'italic': True},
                            t_in=t + 0.45, anim_in='mask_wipe', anim_in_dur=0.60))

    return Sequence('contradictory_statements', duration_s, title=title, elements=elements,
                    meta={'has_verified': bool(verified), 'has_conflicting': bool(conflicting), 'layout': 'side_by_side'})


# ============================================================ Legal Outcome

def legal_outcome_formal(content, duration_s):
    """Formal: court header, charges list, verdict, sentencing — top to bottom."""
    court = content.get('court', '')
    charges = list(content.get('charges') or [])[:5]
    verdict = content.get('verdict', '') or ''
    sentencing = content.get('sentencing', '') or ''
    elements = []
    t = 0.0

    elements.append(Element('kicker', rel(0.06, 0.10, 0.5, 0.04), text='Legal Outcome',
                            style={'size_ratio': 0.022, 'color': 'accent', 'uppercase': True,
                                   'letter_spacing_em': 0.18, 'font_kind': 'body'},
                            t_in=t, anim_in='mask_wipe', anim_in_dur=0.45))
    t += 0.25

    if court:
        elements.append(Element('label', rel(0.06, 0.16, 0.8, 0.035), text=court.upper(),
                                style={'size_ratio': 0.018, 'color': 'muted', 'uppercase': True,
                                       'letter_spacing_em': 0.14, 'font_kind': 'body'},
                                t_in=t, anim_in='fade', anim_in_dur=0.4))
        t += 0.30

    if charges:
        per_charge = max(0.35, (duration_s - t - 2.0) / max(1, len(charges) + 2))
        y = 0.22
        step = 0.05
        elements.append(Element('label', rel(0.06, y, 0.30, 0.035), text='CHARGES',
                                style={'size_ratio': 0.020, 'color': 'text', 'uppercase': True,
                                       'letter_spacing_em': 0.18, 'font_kind': 'body'},
                                t_in=t, anim_in='fade', anim_in_dur=0.4))
        t += 0.30
        for i, charge in enumerate(charges):
            elements.append(Element('charge', rel(0.08, y + 0.05 + i * step, 0.82, step),
                                    text=charge,
                                    style={'size_ratio': 0.024, 'color': 'text', 'font_kind': 'body',
                                           'bullet': True},
                                    t_in=t, anim_in='rise', anim_in_dur=0.45))
            t += per_charge

    if verdict:
        elements.append(Element('divider', rel(0.06, 0.60, 0.12, 0.0045),
                                style={'color': 'accent'},
                                t_in=t, anim_in='divider_expand', anim_in_dur=0.5))
        t += 0.35
        elements.append(Element('label', rel(0.06, 0.63, 0.30, 0.035), text='VERDICT',
                                style={'size_ratio': 0.020, 'color': 'muted', 'uppercase': True,
                                       'letter_spacing_em': 0.18, 'font_kind': 'body'},
                                t_in=t, anim_in='fade', anim_in_dur=0.4))
        elements.append(Element('verdict', rel(0.06, 0.68, 0.85, 0.08), text=verdict,
                                style={'size_ratio': 0.040, 'color': 'text', 'font_kind': 'display',
                                       'max_lines': 2},
                                t_in=t + 0.15, anim_in='scale_in', anim_in_dur=0.55))
        t += 0.60

    if sentencing:
        elements.append(Element('label', rel(0.06, 0.80, 0.30, 0.035), text='SENTENCING',
                                style={'size_ratio': 0.020, 'color': 'muted', 'uppercase': True,
                                       'letter_spacing_em': 0.18, 'font_kind': 'body'},
                                t_in=t, anim_in='fade', anim_in_dur=0.4))
        elements.append(Element('sentence', rel(0.06, 0.84, 0.85, 0.06), text=sentencing,
                                style={'size_ratio': 0.028, 'color': 'muted', 'font_kind': 'body',
                                       'max_lines': 2},
                                t_in=t + 0.15, anim_in='rise', anim_in_dur=0.5))

    return Sequence('legal_outcome', duration_s, title='Legal Outcome', elements=elements,
                    meta={'charges': len(charges), 'has_verdict': bool(verdict),
                          'has_sentencing': bool(sentencing), 'layout': 'formal'})


# ============================================================ Registry

TEMPLATE_BUILDERS = {
    'investigative_findings': {
        'classic': investigative_findings_classic,
        'centered': investigative_findings_centered,
    },
    'chronological_timeline': {
        'vertical': chronological_timeline_vertical,
        'horizontal': chronological_timeline_horizontal,
    },
    'contradictory_statements': {
        'split': contradictory_statements_split,
        'side_by_side': contradictory_statements_side_by_side,
    },
    'legal_outcome': {
        'formal': legal_outcome_formal,
    },
}


def build_sequence_with_layout(template_id, content, duration_s, layout=None):
    """Build one of the six reference-faithful, data-driven compositions.

    The legacy IDs remain accepted so old projects reopen safely, but every new
    sequence is rendered through the same six-category definition used by the
    editor, preview and final exporter.
    """
    aliases = {
        'contradictory_statements': 'conflicting_accounts',
        'legal_outcome': 'legal_proceedings',
    }
    return reference_sequence(aliases.get(template_id, template_id), content,
                              duration_s, layout)

    builders = TEMPLATE_BUILDERS.get(template_id)
    if not builders:
        raise ValueError(f'Unknown template: {template_id}')

    if layout and layout in builders:
        return builders[layout](content, duration_s)

    # Auto-select layout based on content characteristics.
    if template_id == 'investigative_findings':
        findings = content.get('findings') or []
        title_len = len(content.get('title', ''))
        # Long findings → centered (more breathing room), short → classic
        if len(findings) >= 4 and title_len > 30:
            return builders['centered'](content, duration_s)
        return builders['classic'](content, duration_s)

    if template_id == 'chronological_timeline':
        events = content.get('events') or []
        # Many events with short descriptions → horizontal (compact)
        if len(events) >= 5 and all(len(e.get('event', '')) < 60 for e in events):
            return builders['horizontal'](content, duration_s)
        return builders['vertical'](content, duration_s)

    if template_id == 'contradictory_statements':
        verified_len = len(content.get('verified', ''))
        conflicting_len = len(content.get('conflicting', ''))
        # Long text on both sides → side-by-side (better use of width)
        if verified_len > 80 and conflicting_len > 80:
            return builders['side_by_side'](content, duration_s)
        return builders['split'](content, duration_s)

    if template_id == 'legal_outcome':
        return builders['formal'](content, duration_s)

    # Fallback: first available
    first_builder = next(iter(builders.values()))
    return first_builder(content, duration_s)


def get_available_layouts(template_id):
    """Return list of available layout IDs for a template."""
    builders = TEMPLATE_BUILDERS.get(template_id, {})
    return list(builders.keys())


def reference_sequence(template_id, content, duration_s, layout=None):
    """Construct editable layers matching the six supplied demonstrations."""
    elements=[]
    duration_s=max(.1,float(duration_s))
    def add(kind,text,x,y,w,h,size=.045,at=0,color='text',anim='mask_wipe',**style):
        at=min(max(0.0,float(at)),max(0.0,duration_s-.08))
        elements.append(Element(kind,rel(x,y,w,h),text=str(text or ''),
            style={'size_ratio':size,'font_kind':style.pop('font_kind','display'),
                   'max_lines':style.pop('max_lines',4),'color':color,**style},
            t_in=at,anim_in=anim,anim_in_dur=min(.42,max(.08,duration_s-at))))
    def stagger(i,n,lead=.65,tail=.55):
        return lead+i*max(.35,(duration_s-lead-tail)/max(1,n))

    if template_id=='investigative_findings':
        findings=list(content.get('findings') or [])[:4]
        add('portrait',content.get('person_name',''),.055,.12,.30,.72,.034,0,
            photo_role='investigator',center=True,max_lines=2)
        add('kicker',content.get('kicker') or 'INVESTIGATIVE FINDINGS',.40,.07,.54,.05,.023,0,color='#C8A76B',uppercase=True,letter_spacing_em=.16)
        add('title',content.get('title') or 'WHAT INVESTIGATORS FOUND',.40,.13,.54,.13,.071,.10,uppercase=True,max_lines=2)
        for i,item in enumerate(findings):
            value=item.get('text') if isinstance(item,dict) else item
            status=(item.get('status') if isinstance(item,dict) else '') or ('VERIFIED' if i<2 else 'OPEN')
            y=.30+i*.145; at=stagger(i,max(1,len(findings)))
            add('index',f'{i+1:02d}',.40,y,.055,.095,.043,at,color='#C8A76B',center=True)
            add('finding',value,.465,y,.37,.095,.037,at,max_lines=3,font_kind='body')
            add('status',status,.845,y+.018,.10,.052,.019,at+.12,color='#101A2A',plate='#C8A76B',center=True,uppercase=True,max_lines=1)
        quote=content.get('quote') or ''
        if quote:add('quote',quote,.40,.89,.54,.065,.025,max(.2,duration_s-1.4),color='#D9CDB6',font_kind='body',max_lines=2)

    elif template_id=='chronological_timeline':
        events=list(content.get('events') or [])[:5]
        add('kicker',content.get('kicker') or 'CASE CHRONOLOGY',.06,.07,.88,.05,.023,0,color='#D84242',uppercase=True,letter_spacing_em=.18)
        add('title',content.get('title') or 'A SEQUENCE OF DOCUMENTED EVENTS',.06,.13,.88,.12,.068,.12,uppercase=True,max_lines=2)
        add('timeline_line','',.07,.48,.86,.006,.01,.50,color='#E7E7E7',anim='divider_expand')
        n=max(1,len(events)); cell=.86/n
        for i,event in enumerate(events):
            x=.07+i*cell; at=stagger(i,n,.55,.5)
            add('marker','',x+.012,.465,.022,.04,.01,at,color='#F1F1EF',anim='scale_in',shape='circle')
            add('date',event.get('date',''),x,.29,cell-.02,.13,.063,at,color='#F1F1EF',uppercase=True,max_lines=2)
            add('event',event.get('event',''),x,.55,cell-.025,.27,.032,at+.12,color='#D3D5D8',font_kind='body',max_lines=5)
            if event.get('relationship'): add('relation',event['relationship'],x,.84,cell-.025,.06,.019,at+.24,color='#D84242',uppercase=True,max_lines=2)

    elif template_id=='conflicting_accounts':
        left=content.get('verified') or content.get('first_account') or ''
        right=content.get('conflicting') or content.get('second_account') or ''
        add('label',content.get('verified_label') or 'FIRST DOCUMENTED ACCOUNT',.055,.08,.39,.06,.025,0,color='#E9BC73',uppercase=True,letter_spacing_em=.09)
        add('label',content.get('conflicting_label') or 'CONTRASTING ACCOUNT',.555,.08,.39,.06,.025,.12,color='#9CCFE4',uppercase=True,letter_spacing_em=.09)
        add('speaker',content.get('first_speaker',''),.055,.18,.39,.07,.038,.25,color='#F1F1EF',uppercase=True,max_lines=2)
        add('speaker',content.get('second_speaker',''),.555,.18,.39,.07,.038,.38,color='#F1F1EF',uppercase=True,max_lines=2)
        add('account',left,.07,.31,.36,.48,.043,.58,color='#F2E5D2',font_kind='body',max_lines=7)
        add('account',right,.57,.31,.36,.48,.043,stagger(1,2,.58,.8),color='#DCEAF2',font_kind='body',max_lines=7)
        add('compare','≠',.462,.42,.076,.16,.092,max(.8,duration_s-1.0),color='#FFFFFF',center=True,anim='scale_in',max_lines=1)

    elif template_id=='legal_proceedings':
        charges=list(content.get('charges') or [])[:4]
        add('court',content.get('court') or 'CRIMINAL COURT',.05,.035,.90,.075,.052,0,color='#FFF7EA',uppercase=True,center=True,max_lines=1)
        add('photo',content.get('location') or 'COURTHOUSE',.055,.18,.31,.61,.029,.15,color='#4A2A24',photo_role='court',center=True,max_lines=2)
        add('label',content.get('defendant') or 'LEGAL PROCEEDINGS',.41,.18,.52,.06,.027,.25,color='#742B28',uppercase=True,letter_spacing_em=.09)
        for i,charge in enumerate(charges):
            add('charge',charge,.41,.28+i*.105,.50,.085,.033,stagger(i,max(1,len(charges)),.55,.8),color='#2B2521',font_kind='body',max_lines=2)
        outcome=content.get('verdict') or content.get('status') or content.get('sentencing') or ''
        add('stamp',outcome,.59,.72,.31,.13,.045,max(.8,duration_s-1.15),color='#8C2825',uppercase=True,center=True,max_lines=2,anim='scale_in')
        if content.get('date'):add('date',content['date'],.71,.045,.23,.05,.022,.18,color='#FFF7EA',uppercase=True,max_lines=1)

    elif template_id=='evidence_analysis':
        items=list(content.get('evidence') or content.get('findings') or [])[:4]
        add('kicker',content.get('kicker') or 'EVIDENCE ANALYSIS',.055,.055,.50,.05,.023,0,color='#4FD2C5',uppercase=True,letter_spacing_em=.17)
        add('title',content.get('title') or 'DOCUMENTED CONNECTIONS',.055,.12,.62,.10,.061,.12,uppercase=True,max_lines=2)
        for i,item in enumerate(items):
            value=item.get('text') if isinstance(item,dict) else item
            status=(item.get('status') if isinstance(item,dict) else '') or 'DOCUMENTED'
            y=.29+i*.145;at=stagger(i,max(1,len(items)),.52,.7)
            add('evidence_card',value,.055,y,.43,.105,.033,at,color='#D7E5E2',plate='#132D2D',font_kind='body',max_lines=3)
            add('status',status,.37,y+.074,.105,.026,.014,at+.12,color='#071515',plate='#4FD2C5',center=True,uppercase=True,max_lines=1)
            add('connector','',.49,y+.05,.10,.004,.01,at+.18,color='#4FD2C5',anim='divider_expand')
            add('node','',.585,y+.032,.022,.04,.01,at+.25,color='#4FD2C5',anim='scale_in',shape='circle')
        add('photo',content.get('subject') or '',.65,.28,.29,.53,.027,.65,color='#D7E5E2',photo_role='evidence',center=True,max_lines=2)

    elif template_id=='case_turning_point':
        question=content.get('question') or content.get('title') or 'WHAT CHANGED THE CASE?'
        add('question',question,.055,.11,.48,.34,.086,0,color='#FFFFFF',uppercase=True,max_lines=4)
        add('portrait',content.get('person_name',''),.61,.08,.31,.75,.030,.10,color='#FFFFFF',photo_role='subject',center=True,max_lines=2)
        dates=list(content.get('dates') or [])[:2]
        for i,date in enumerate(dates):
            add('turn_date',date,.055,.52+i*.13,.48,.11,.071,stagger(i,max(1,len(dates)),.45,.7),color='#FFFFFF',uppercase=True,center=True,max_lines=1)
        add('headline',content.get('headline') or content.get('development') or '',.055,.76,.51,.105,.055,max(.65,duration_s-1.15),color='#FFFFFF',uppercase=True,max_lines=2)
        add('status',content.get('status') or '',.055,.88,.51,.055,.025,max(.75,duration_s-.75),color='#FFFFFF',plate='#B7192C',center=True,uppercase=True,max_lines=1)
    else:
        raise ValueError(f'Unknown motion graphics template: {template_id}')
    return Sequence(template_id,duration_s,title=content.get('title',''),elements=elements,
                    meta={'layout':layout or 'reference_v1','reference_category':template_id})


def premium_sequence(template_id, content, duration_s):
    """Cinematic typography, independent masks and meaningful editorial geometry."""
    elements=[]
    def add(kind,value,x,y,w,h,size=.07,at=0,banner=False,lines=3,anim='mask_wipe',color='text'):
        if not value and kind not in ('divider','marker'): return
        at=min(max(0,at),max(0,duration_s-.45))
        elements.append(Element(kind,rel(x,y,w,h),text=str(value or ''),style={'size_ratio':size,'font_kind':'display','center':True,'max_lines':lines,'color':color,'banner':banner,'uppercase':kind in ('title','date','label')},t_in=at,anim_in=anim,anim_in_dur=min(.38,max(.05,duration_s-at))))
    def timing(i,n): return i*min(1.1,max(.25,(duration_s-.7)/max(1,n)))
    if template_id=='investigative_findings':
        facts=[v for v in content.get('findings',[]) if v][:4]
        if len(facts)==1:
            add('body',facts[0],.07,.30,.86,.40,.115,banner=True,lines=4)
        else:
            add('title','Key findings',.08,.06,.84,.15,.09)
            n=len(facts); cols=2 if n>2 else 1; rows=(n+cols-1)//cols
            for i,v in enumerate(facts):
                x=.07+(i%cols)*(.88/cols); y=.25+(i//cols)*(.65/rows)
                add('body',v,x,y,.84/cols,.58/rows,.085,timing(i,n)+.12,True,4)
    elif template_id=='chronological_timeline':
        events=content.get('events',[])[:4]; n=max(1,len(events))
        add('title','Sequence of events',.07,.06,.86,.15,.08)
        for i,v in enumerate(events):
            w=.86/n; x=.07+i*w; at=timing(i,n)
            add('divider','',x,.43,w-.025,.006,at=at,anim='mask_wipe',color='accent')
            add('date',v.get('date'),x,.22,w-.025,.18,.095,at,True,3)
            add('event',v.get('event'),x,.49,w-.025,.38,.065,at+.12,False,5,anim='rise')
    elif template_id=='contradictory_statements':
        if content.get('verified') and content.get('conflicting'):
            for i,(key,label) in enumerate([('verified','First account'),('conflicting','Contrasting account')]):
                x=.065+i*.45; at=timing(i,2)
                add('label',content.get(key+'_label') or label,x,.13,.42,.15,.065,at,True,2)
                add('body',content[key],x,.31,.42,.55,.075,at+.1,False,7,anim='rise')
    elif template_id=='legal_outcome':
        rows=[('Verdict',content.get('verdict')),('Sentence',content.get('sentencing'))]
        rows=[(k,v) for k,v in rows if v] or [('Charges',v) for v in content.get('charges',[]) if v][:2]
        n=max(1,len(rows))
        for i,(label,v) in enumerate(rows):
            y=.12+i*.78/n; at=timing(i,n)
            add('label',label,.1,y,.8,.17/n,.065,at,False,1)
            add('charge' if label=='Charges' else label.lower(),v,.07,y+.19/n,.86,.55/n,.115,at+.08,True,4)
    return Sequence(template_id,duration_s,elements=elements,meta={'layout':'cinematic_v2'})
