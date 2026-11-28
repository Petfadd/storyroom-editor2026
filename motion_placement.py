"""Intelligent Visual Asset Selection & Face/Negative-Space Placement Engine.

Selects only authentic, verified project People portraits and case assets — never
substituting unrelated people or external stock — and inspects storyboard frames
with OpenCV so contextual overlays never obscure faces, captions, or CTAs.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import re

import cv2
import numpy as np


@lru_cache(maxsize=1)
def _face_cascade():
    try:
        xml = Path(cv2.data.haarcascades) / 'haarcascade_frontalface_default.xml'
        if xml.is_file():
            c = cv2.CascadeClassifier(str(xml))
            if not c.empty():
                return c
    except Exception:
        pass
    return None


def list_project_photo_choices(project: dict, root: Path | None = None) -> list[dict]:
    """All authentic visual assets in this project available for manual or auto selection."""
    choices = [{'id': 'none', 'label': 'Text-only (no photograph)', 'kind': 'none', 'path': ''}]
    project_root = Path(root).resolve() if root else None

    # 1. Registered People tab portraits
    from person_overlays import photo_at
    for person in (project.get('people') or []):
        pid = person.get('id') or person.get('name') or ''
        name = str(person.get('name') or '').strip()
        role = str(person.get('role') or '').strip()
        photos = person.get('photos') or ([person['photo']] if person.get('photo') else [])
        for idx in range(max(1, len(photos))):
            ph = photo_at(person, idx)
            if not ph or not ph.get('path'):
                continue
            if project_root:
                full = (project_root / ph['path']).resolve()
                if not full.is_relative_to(project_root) or not full.is_file():
                    continue
            suffix = f' (#{idx + 1})' if len(photos) > 1 else ''
            role_txt = f' · {role}' if role else ''
            choices.append({
                'id': f'person:{pid}:{idx}',
                'label': f'Person: {name}{role_txt}{suffix}',
                'kind': 'person',
                'person_name': name,
                'person_role': role,
                'path': ph['path'],
            })

    # 2. Uploaded project photographs
    for asset in (project.get('assets') or []):
        if asset.get('kind') != 'image' or asset.get('derived_from'):
            continue
        rel_p = str(asset.get('path') or '')
        if project_root:
            full = (project_root / rel_p).resolve()
            if not full.is_relative_to(project_root) or not full.is_file():
                continue
        label_name = str(asset.get('original_name') or asset.get('name') or asset.get('id'))
        ver = 'Verified' if asset.get('verified') else 'Project photo'
        choices.append({
            'id': f"asset:{asset['id']}",
            'label': f'{ver}: {label_name}',
            'kind': 'image',
            'asset_id': asset['id'],
            'verified': bool(asset.get('verified')),
            'path': rel_p,
        })
    return choices


def resolve_visual_assets(template_id: str, text: str, content: dict,
                          project: dict | None, root: Path | None,
                          explicit_asset_ref: str | None = None) -> dict:
    """Match authentic People portraits & verified location/evidence photos for a sequence.

    Strict rule: NEVER substitute an unrelated person's photograph!
    Returns {'photo_path': str|None, 'photo_credit': str, 'person_name': str,
             'person_role': str, 'asset_ref': str, 'missing_note': str, 'event_photos': dict}.
    """
    result = {
        'photo_path': None,
        'photo_credit': '',
        'person_name': str(content.get('person_name') or ''),
        'person_role': str(content.get('person_role') or ''),
        'asset_ref': explicit_asset_ref or '',
        'missing_note': '',
        'event_photos': {},
    }
    if not project or not root:
        return result
    project_root = Path(root).resolve()

    # Honour explicit producer selection ('none', 'person:...', 'asset:...', or raw asset id)
    if explicit_asset_ref:
        if explicit_asset_ref == 'none':
            result['asset_ref'] = 'none'
            return result
        resolved = _resolve_explicit_ref(explicit_asset_ref, project, project_root)
        if resolved:
            result.update(resolved)
            return result

    # 1. Exact person matching against People tab (full name, alias, or unambiguous surname + role)
    matched_person = _match_person_in_passage(text, content, project)
    if matched_person and template_id in ('investigative_findings', 'case_turning_point', 'conflicting_accounts', 'person_dossier'):
        from person_overlays import photo_at
        ph = photo_at(matched_person, 0)
        if ph and ph.get('path'):
            full = (project_root / ph['path']).resolve()
            if full.is_relative_to(project_root) and full.is_file():
                result['photo_path'] = str(full)
                result['person_name'] = result['person_name'] or str(matched_person.get('name') or '')
                result['person_role'] = result['person_role'] or str(matched_person.get('role') or '')
                result['photo_credit'] = str(matched_person.get('credit') or '').strip()
                result['asset_ref'] = f"person:{matched_person.get('id') or matched_person.get('name')}:0"
                return result
        else:
            result['person_name'] = result['person_name'] or str(matched_person.get('name') or '')
            result['person_role'] = result['person_role'] or str(matched_person.get('role') or '')
            result['missing_note'] = f"No verified portrait uploaded for {matched_person.get('name')}; using clean typographic layout."

    # 2. Match verified location / courthouse / evidence image assets by subject keywords
    subject_terms = _extract_subject_terms(template_id, text, content)
    matched_asset = _match_image_asset(subject_terms, project, project_root)
    if matched_asset and template_id in ('legal_proceedings', 'evidence_analysis', 'chronological_timeline'):
        full = (project_root / matched_asset['path']).resolve()
        if full.is_relative_to(project_root) and full.is_file():
            result['photo_path'] = str(full)
            result['photo_credit'] = str(matched_asset.get('credit') or '').strip()
            result['asset_ref'] = f"asset:{matched_asset['id']}"

    # 3. For chronological_timeline, match per-event thumbnails when verified assets match event text/people
    if template_id == 'chronological_timeline':
        for idx, ev in enumerate(content.get('events') or []):
            ev_txt = f"{ev.get('date', '')} {ev.get('event', '')}"
            ev_person = _match_person_in_passage(ev_txt, {}, project)
            if ev_person:
                from person_overlays import photo_at
                ph = photo_at(ev_person, 0)
                if ph and ph.get('path'):
                    full = (project_root / ph['path']).resolve()
                    if full.is_relative_to(project_root) and full.is_file():
                        result['event_photos'][idx] = {
                            'path': str(full),
                            'credit': str(ev_person.get('credit') or '').strip(),
                        }
                        continue
            ev_asset = _match_image_asset(_extract_subject_terms('chronological_timeline', ev_txt, {}), project, project_root)
            if ev_asset:
                full = (project_root / ev_asset['path']).resolve()
                if full.is_relative_to(project_root) and full.is_file():
                    result['event_photos'][idx] = {
                        'path': str(full),
                        'credit': str(ev_asset.get('credit') or '').strip(),
                    }

    if not result['photo_path'] and not result['missing_note']:
        if template_id in ('investigative_findings', 'case_turning_point', 'person_dossier'):
            result['missing_note'] = 'No matching person portrait in People tab; rendered cleanly in text-only mode.'
        elif template_id in ('legal_proceedings', 'evidence_analysis'):
            result['missing_note'] = 'No matching courthouse/evidence photograph in Media Pool; rendered cleanly in text-only docket mode.'
    return result


def _resolve_explicit_ref(ref: str, project: dict, project_root: Path) -> dict | None:
    from person_overlays import photo_at
    if ref.startswith('person:'):
        parts = ref.split(':')
        target_id = parts[1] if len(parts) > 1 else ''
        idx = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
        for p in (project.get('people') or []):
            if str(p.get('id') or p.get('name')) == target_id or str(p.get('name')) == target_id:
                ph = photo_at(p, idx)
                if ph and ph.get('path'):
                    full = (project_root / ph['path']).resolve()
                    if full.is_relative_to(project_root) and full.is_file():
                        return {
                            'photo_path': str(full),
                            'person_name': str(p.get('name') or ''),
                            'person_role': str(p.get('role') or ''),
                            'photo_credit': f"CASE FILE · {str(p.get('name') or '').upper()}",
                            'asset_ref': ref,
                            'missing_note': '',
                        }
    asset_id = ref.split(':', 1)[1] if ref.startswith('asset:') else ref
    for a in (project.get('assets') or []):
        if a.get('id') == asset_id and a.get('kind') == 'image' and a.get('path'):
            full = (project_root / a['path']).resolve()
            if full.is_relative_to(project_root) and full.is_file():
                return {
                    'photo_path': str(full),
                    'photo_credit': str(a.get('original_name') or a.get('name') or ''),
                    'asset_ref': f'asset:{asset_id}',
                    'missing_note': '',
                }
    return None


def _match_person_in_passage(text: str, content: dict, project: dict) -> dict | None:
    hay = ' '.join([
        str(text or ''),
        str(content.get('person_name') or ''),
        str(content.get('first_speaker') or ''),
        str(content.get('second_speaker') or ''),
        str(content.get('defendant') or ''),
        str(content.get('title') or ''),
    ])
    if not hay.strip():
        return None
    exact_hits = []
    surname_hits = []
    for person in (project.get('people') or []):
        name = str(person.get('name') or '').strip()
        if not name:
            continue
        names_to_check = [name] + [str(a).strip() for a in (person.get('aliases') or []) if str(a).strip()]
        matched_full = False
        for nm in names_to_check:
            if re.search(r'(?<!\w)' + re.escape(nm) + r'(?!\w)', hay, re.I):
                exact_hits.append(person)
                matched_full = True
                break
        if not matched_full:
            parts = name.split()
            if len(parts) >= 2 and len(parts[-1]) >= 4:
                surname = parts[-1]
                if re.search(r'(?<!\w)' + re.escape(surname) + r'(?!\w)', hay, re.I):
                    surname_hits.append(person)
    if len(exact_hits) == 1:
        return exact_hits[0]
    if len(exact_hits) > 1:
        # Prefer the person explicitly named in content['person_name'] if present
        target = str(content.get('person_name') or '').lower()
        for p in exact_hits:
            if str(p.get('name') or '').lower() in target:
                return p
        return exact_hits[0]
    # Only accept a surname match when it is completely unambiguous across the project
    if len(surname_hits) == 1:
        return surname_hits[0]
    return None


def _extract_subject_terms(template_id: str, text: str, content: dict) -> list[str]:
    blob = ' '.join([
        str(text or ''),
        str(content.get('court') or ''),
        str(content.get('location') or ''),
        str(content.get('title') or ''),
    ]).lower()
    words = [w for w in re.findall(r'[a-z]{4,}', blob) if w not in {
        'that', 'this', 'with', 'from', 'were', 'have', 'been', 'their', 'they',
        'what', 'when', 'where', 'which', 'after', 'before', 'between', 'under',
        'during', 'about', 'into', 'over', 'through', 'first', 'second', 'third',
    }]
    if template_id == 'legal_proceedings':
        words = ['courthouse', 'court', 'trial', 'hearing'] + words
    elif template_id == 'evidence_analysis':
        words = ['evidence', 'surveillance', 'station', 'record', 'scene'] + words
    return list(dict.fromkeys(words))[:14]


def _match_image_asset(terms: list[str], project: dict, project_root: Path) -> dict | None:
    if not terms:
        return None
    best, best_score = None, 0
    for asset in (project.get('assets') or []):
        if asset.get('kind') != 'image' or asset.get('derived_from'):
            continue
        # Never treat a person portrait as a generic location/courthouse photo
        if asset.get('people'):
            continue
        meta = ' '.join([
            str(asset.get('original_name') or ''),
            str(asset.get('name') or ''),
            str(asset.get('notes') or ''),
            str(asset.get('category') or ''),
        ]).lower()
        score = sum(2 if t in meta else 0 for t in terms)
        if asset.get('verified'):
            score += 1
        if score >= 3 and score > best_score:
            full = (project_root / str(asset.get('path') or '')).resolve()
            if full.is_relative_to(project_root) and full.is_file():
                best, best_score = asset, score
    return best


def decide_placement_mode(template_id: str, start_s: float, end_s: float,
                          project: dict | None, root: Path | None,
                          policy: str = 'automatic',
                          has_photo: bool = False) -> dict:
    """Inspect underlying storyboard visuals & faces to select full_screen, embedded, or overlay.

    Returns {'mode': 'full_screen'|'overlay'|'embedded',
             'anchor': 'lower-left'|'upper-left'|'upper-right'|'lower-right'|'center',
             'faces_detected': int, 'has_active_cta': bool, 'reason': str}.
    """
    if policy == 'full_screen':
        mode = 'embedded' if has_photo else 'full_screen'
        return {'mode': mode, 'anchor': 'center', 'faces_detected': 0, 'has_active_cta': False,
                'reason': 'Full-screen mode selected by project placement policy.'}
    if policy == 'overlay':
        anchor, faces, cta = _inspect_scene_quadrants(start_s, end_s, project, root)
        return {'mode': 'overlay', 'anchor': anchor, 'faces_detected': faces, 'has_active_cta': cta,
                'reason': f'Contextual overlay anchored at {anchor} (faces={faces}, safe negative space).'}
    if policy == 'manual':
        return {'mode': 'full_screen', 'anchor': 'center', 'faces_detected': 0, 'has_active_cta': False,
                'reason': 'Manual placement mode; customizable per sequence.'}

    # Automatic mode: inspect storyboard scenes, faces, captions, and CTA overlays
    anchor, faces, cta = _inspect_scene_quadrants(start_s, end_s, project, root)
    dur = end_s - start_s

    # Multi-column / split-screen / full-docket reference categories need full-frame focus
    # UNLESS faces are prominent in authentic interview/action footage and passage is brief.
    full_frame_preferred = template_id in (
        'conflicting_accounts', 'legal_proceedings', 'evidence_analysis',
        'case_turning_point', 'chronological_timeline', 'investigative_findings',
        'person_dossier', 'audio_transcript', 'message_thread', 'location_distance', 'financial_trail',
    )
    if faces > 0 and dur <= 9.0 and template_id in ('investigative_findings', 'chronological_timeline'):
        return {
            'mode': 'overlay',
            'anchor': anchor,
            'faces_detected': faces,
            'has_active_cta': cta,
            'reason': f'Detected {faces} face(s) in active footage; placed as non-occluding {anchor} contextual overlay.',
        }
    if has_photo:
        return {
            'mode': 'embedded',
            'anchor': 'center',
            'faces_detected': faces,
            'has_active_cta': cta,
            'reason': 'Full cinematic reference composition with embedded verified project asset.',
        }
    if full_frame_preferred:
        return {
            'mode': 'full_screen',
            'anchor': 'center',
            'faces_detected': faces,
            'has_active_cta': cta,
            'reason': 'Detailed multi-element visual explanation requires dedicated full-frame composition.',
        }
    return {
        'mode': 'overlay',
        'anchor': anchor,
        'faces_detected': faces,
        'has_active_cta': cta,
        'reason': f'Supporting contextual overlay in {anchor} negative space.',
    }


def _inspect_scene_quadrants(start_s: float, end_s: float,
                             project: dict | None, root: Path | None) -> tuple[str, int, bool]:
    """Sample underlying storyboard frame at midpoint, detect faces & saliency, avoid captions/CTAs."""
    if not project or not root:
        return 'lower-left', 0, False

    mid_frame = int(round(((start_s + end_s) * 0.5) * 30.0))
    scenes = project.get('scenes') or []
    hit_scene = next(
        (s for s in scenes if int(s.get('frame_in', 0)) <= mid_frame < int(s.get('frame_out', 0))),
        scenes[0] if scenes else None,
    )
    burn_captions = bool(project.get('burn_captions'))
    has_cta = False
    try:
        import channel_cta
        cta_cfg = channel_cta.settings(project)
        if cta_cfg.get('enabled') and cta_cfg.get('path'):
            has_cta = True
    except Exception:
        pass

    quadrant_cost = {
        'upper-left': 0.0,
        'upper-right': 0.1,
        'lower-left': 0.35 if burn_captions else 0.0,
        'lower-right': 0.40 if burn_captions else 0.05,
    }
    if has_cta:
        quadrant_cost['lower-right'] += 0.5
        quadrant_cost['lower-left'] += 0.3

    faces_count = 0
    if hit_scene and hit_scene.get('asset_id'):
        asset = next((a for a in (project.get('assets') or []) if a.get('id') == hit_scene['asset_id']), None)
        if asset and asset.get('path'):
            src = (Path(root) / asset['path']).resolve()
            bgr = _sample_bgr_frame(src, asset.get('kind'), float(hit_scene.get('in_s') or 0.0) + max(0.0, (mid_frame - int(hit_scene.get('frame_in', 0))) / 30.0))
            if bgr is not None:
                h, w = bgr.shape[:2]
                gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
                cascade = _face_cascade()
                if cascade is not None:
                    small = cv2.resize(gray, (320, max(90, int(320 * h / max(1, w)))))
                    sh, sw = small.shape[:2]
                    rects = cascade.detectMultiScale(small, scaleFactor=1.15, minNeighbors=4, minSize=(24, 24))
                    faces_count = len(rects)
                    for (fx, fy, fw, fh) in rects:
                        cx, cy = (fx + fw * 0.5) / sw, (fy + fh * 0.5) / sh
                        q = ('upper-' if cy < 0.5 else 'lower-') + ('left' if cx < 0.5 else 'right')
                        quadrant_cost[q] += 2.0  # Strongly penalize covering a face!
                # Add edge saliency cost per quadrant so negative space wins
                edges = cv2.Canny(cv2.resize(gray, (160, 90)), 60, 150).astype(np.float32) / 255.0
                quadrant_cost['upper-left'] += float(np.mean(edges[:45, :80]))
                quadrant_cost['upper-right'] += float(np.mean(edges[:45, 80:]))
                quadrant_cost['lower-left'] += float(np.mean(edges[45:, :80]))
                quadrant_cost['lower-right'] += float(np.mean(edges[45:, 80:]))

    best_anchor = min(quadrant_cost, key=lambda k: quadrant_cost[k])
    return best_anchor, faces_count, has_cta


def _sample_bgr_frame(src: Path, kind: str | None, at_s: float):
    if not src.is_file():
        return None
    try:
        if kind == 'image':
            return cv2.imread(str(src))
        cap = cv2.VideoCapture(str(src))
        try:
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, at_s) * 1000.0)
            ok, frame = cap.read()
            return frame if ok else None
        finally:
            cap.release()
    except Exception:
        return None
