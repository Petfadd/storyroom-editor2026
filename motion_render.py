"""Pixel-Faithful Reference Motion Graphics Renderer & FFmpeg Compositor.

Reproduces all six master reference visual identities from `all-six-demos.mp4`
using dynamic, resolution-independent layers (Pillow + NumPy), content-addressed
caching, fast proxy previews with synchronised SFX audio, and lossless alpha
(`yuva420p`) compositing for 1080p, 2K and 4K exports.
"""
from __future__ import annotations

import copy
from fractions import Fraction
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from motion_templates import Element, Sequence

BASE = Path(__file__).resolve().parent
FONT_DIR = BASE / 'static' / 'fonts'
CACHE_DIR_NAME = 'motion-graphics-kit-v9'


# ------------------------------------------------------------------ utilities

def _rgba(value, opacity: float = 1.0, fallback=(244, 245, 248, 255)) -> tuple[int, int, int, int]:
    if isinstance(value, (tuple, list)) and len(value) in (3, 4):
        r, g, b = int(value[0]), int(value[1]), int(value[2])
        a = int(value[3]) if len(value) == 4 else 255
        return (r, g, b, max(0, min(255, int(round(a * opacity)))))
    if isinstance(value, str):
        s = value.strip().lstrip('#')
        if len(s) == 6:
            try:
                r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
                return (r, g, b, max(0, min(255, int(round(255 * opacity)))))
            except ValueError:
                pass
        elif len(s) == 8:
            try:
                r, g, b, a = (int(s[i:i + 2], 16) for i in (0, 2, 4, 6))
                return (r, g, b, max(0, min(255, int(round(a * opacity)))))
            except ValueError:
                pass
    return (fallback[0], fallback[1], fallback[2], max(0, min(255, int(round(fallback[3] * opacity)))))


@lru_cache(maxsize=256)
def _load_font(kind: str, size_px: int):
    size_px = max(8, int(size_px))
    candidates = {
        'condensed':  ['Inter-ExtraBold.otf', 'Inter-Black.otf', 'Montserrat-ExtraBold.ttf', 'DejaVuSans-Bold.ttf'],
        'display':    ['Inter-Black.otf', 'Montserrat-ExtraBold.ttf', 'Poppins-Bold.ttf', 'DejaVuSans-Bold.ttf'],
        'body_bold':  ['Inter-Bold.otf', 'Poppins-Bold.ttf', 'Inter-SemiBold.otf', 'DejaVuSans-Bold.ttf'],
        'body':       ['Inter-SemiBold.otf', 'Poppins-Medium.ttf', 'DejaVuSans.ttf'],
        'serif_bold': ['Lora-Variable.ttf', 'DejaVuSans-Bold.ttf'],
        'serif':      ['Lora-Variable.ttf', 'DejaVuSans.ttf'],
        'mono':       ['Inter-SemiBold.otf', 'DejaVuSans.ttf'],
    }
    for fname in candidates.get(kind, candidates['body']):
        p = FONT_DIR / fname
        if p.is_file():
            try:
                f = ImageFont.truetype(str(p), size_px)
                if fname == 'Lora-Variable.ttf':
                    try:
                        f.set_variation_by_axes([700 if kind == 'serif_bold' else 480])
                    except Exception:
                        pass
                return f
            except OSError:
                continue
    return ImageFont.load_default()


def _wrap_lines(draw: ImageDraw.ImageDraw, text: str, font, max_w: int, max_lines: int = 4) -> list[str]:
    if not text or max_w <= 8:
        return []
    words = str(text).split()
    lines, cur = [], ''
    for w in words:
        cand = (cur + ' ' + w).strip()
        if not cur:
            cur = w
            continue
        if draw.textlength(cand, font=font) <= max_w:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        kept = lines[:max_lines]
        last = kept[-1]
        while len(last) > 4 and draw.textlength(last + '…', font=font) > max_w:
            last = last[:-1].rstrip()
        kept[-1] = last + '…'
        return kept
    return lines


def _draw_tracked_text(draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, font,
                       fill: tuple[int, int, int, int], tracking_px: float = 0.0,
                       align: str = 'left', box_w: int = 0):
    if not text:
        return
    if abs(tracking_px) < 0.35:
        if align == 'right' and box_w > 0:
            tw = draw.textlength(text, font=font)
            draw.text((xy[0] + max(0, int(box_w - tw)), xy[1]), text, font=font, fill=fill)
        elif align == 'center' and box_w > 0:
            tw = draw.textlength(text, font=font)
            draw.text((xy[0] + int((box_w - tw) * 0.5), xy[1]), text, font=font, fill=fill)
        else:
            draw.text(xy, text, font=font, fill=fill)
        return
    advances = [draw.textlength(ch, font=font) for ch in text]
    total_w = sum(advances) + tracking_px * max(0, len(text) - 1)
    cx = float(xy[0])
    if align == 'right' and box_w > 0:
        cx += max(0.0, box_w - total_w)
    elif align == 'center' and box_w > 0:
        cx += (box_w - total_w) * 0.5
    cy = xy[1]
    for ch, adv in zip(text, advances):
        draw.text((int(round(cx)), cy), ch, font=font, fill=fill)
        cx += adv + tracking_px


def _draw_condensed_headline(canvas: Image.Image, xy: tuple[int, int], max_w: int, max_h: int,
                             text: str, size_px: int, fill: tuple[int, int, int, int],
                             condense: float = 0.78, clip_frac: float = 1.0, align: str = 'left'):
    """Render tall condensed display typography matching Demo 01 & Demo 02 headlines."""
    if not text or max_w <= 4 or max_h <= 4 or clip_frac <= 0.005:
        return
    font = _load_font('condensed', size_px)
    dummy = ImageDraw.Draw(canvas)
    raw_w = int(math.ceil(dummy.textlength(text, font=font))) + 8
    # Shrink font slightly if condensed width still exceeds max_w
    while raw_w * condense > max_w and size_px > 12:
        size_px = max(12, int(size_px * 0.92))
        font = _load_font('condensed', size_px)
        raw_w = int(math.ceil(dummy.textlength(text, font=font))) + 8
    raw_h = int(size_px * 1.32)
    strip = Image.new('RGBA', (max(4, raw_w), max(4, raw_h)), (0, 0, 0, 0))
    ImageDraw.Draw(strip).text((2, 0), text, font=font, fill=fill)
    target_w = max(2, int(round(raw_w * condense)))
    condensed = strip.resize((target_w, strip.height), Image.Resampling.LANCZOS)
    vis_w = max(1, int(round(condensed.width * min(1.0, clip_frac))))
    cropped = condensed.crop((0, 0, vis_w, condensed.height))
    dx = xy[0]
    if align == 'center':
        dx += int((max_w - condensed.width) * 0.5)
    elif align == 'right':
        dx += max(0, max_w - condensed.width)
    canvas.alpha_composite(cropped, (dx, xy[1]))


@lru_cache(maxsize=48)
def _cached_cover_photo(path_str: str, mtime_ns: int, w: int, h: int, bw_high_contrast: bool = False) -> Image.Image | None:
    if not path_str or w <= 2 or h <= 2:
        return None
    p = Path(path_str)
    if not p.is_file():
        return None
    try:
        with Image.open(p) as src:
            im = ImageOps.exif_transpose(src).convert('RGB')
            fitted = ImageOps.fit(im, (w, h), method=Image.Resampling.LANCZOS, centering=(0.5, 0.32))
            if bw_high_contrast:
                gray = ImageOps.grayscale(fitted)
                gray = ImageOps.autocontrast(gray, cutoff=1)
                gray = ImageEnhance.Contrast(gray).enhance(1.24)
                fitted = gray.convert('RGB')
            return fitted.convert('RGBA')
    except Exception:
        return None


def _photo_for(path_str: str, w: int, h: int, bw: bool = False) -> Image.Image | None:
    if not path_str:
        return None
    p = Path(path_str)
    try:
        st = p.stat().st_mtime_ns
    except OSError:
        return None
    return _cached_cover_photo(str(p), st, max(2, int(w)), max(2, int(h)), bw)


# ------------------------------------------------------- cached base backdrops

@lru_cache(maxsize=24)
def _category_backdrop(category: str, width: int, height: int) -> Image.Image:
    """Build & cache the exact reference background plate for each of the 6 categories."""
    if category == 'investigative_findings':
        arr = np.zeros((height, width, 4), dtype=np.uint8)
        # Subtle deep midnight-navy vignette (#09111F center -> #060B15 edges)
        yy = np.linspace(-1.0, 1.0, height)[:, None]
        xx = np.linspace(-1.0, 1.0, width)[None, :]
        vign = np.clip(1.0 - 0.25 * (xx * xx + yy * yy), 0.72, 1.0)
        arr[..., 0] = (10 * vign).astype(np.uint8)
        arr[..., 1] = (18 * vign).astype(np.uint8)
        arr[..., 2] = (33 * vign).astype(np.uint8)
        arr[..., 3] = 255
        im = Image.fromarray(arr, 'RGBA')
        d = ImageDraw.Draw(im)
        step = max(28, height // 14)
        for gx in range(0, width, step):
            d.line([(gx, 0), (gx, height)], fill=(18, 30, 50, 255), width=1)
        for gy in range(0, height, step):
            d.line([(0, gy), (width, gy)], fill=(18, 30, 50, 255), width=1)
        return im

    if category == 'chronological_timeline':
        arr = np.zeros((height, width, 4), dtype=np.uint8)
        yy = np.linspace(-1.0, 1.0, height)[:, None]
        xx = np.linspace(-1.0, 1.0, width)[None, :]
        vign = np.clip(1.0 - 0.18 * (xx * xx + yy * yy), 0.80, 1.0)
        arr[..., 0] = (15 * vign).astype(np.uint8)
        arr[..., 1] = (16 * vign).astype(np.uint8)
        arr[..., 2] = (19 * vign).astype(np.uint8)
        arr[..., 3] = 255
        return Image.fromarray(arr, 'RGBA')

    if category == 'conflicting_accounts':
        arr = np.zeros((height, width, 4), dtype=np.uint8)
        mid = width // 2
        # Left warm espresso-umber (#1B140D), Right cool midnight-navy (#0A121C)
        arr[:, :mid, 0] = 27
        arr[:, :mid, 1] = 20
        arr[:, :mid, 2] = 13
        arr[:, mid:, 0] = 10
        arr[:, mid:, 1] = 18
        arr[:, mid:, 2] = 28
        arr[..., 3] = 255
        im = Image.fromarray(arr, 'RGBA')
        d = ImageDraw.Draw(im)
        d.line([(mid, 0), (mid, height)], fill=(44, 50, 60, 255), width=max(1, width // 960))
        return im

    if category == 'legal_proceedings':
        # Authentic warm parchment (#EDE7D9) with subtle deterministic paper grain & ledger rules
        rng = np.random.RandomState(202611)
        grain = rng.randint(-3, 4, size=(height, width, 1), dtype=np.int16)
        base = np.empty((height, width, 4), dtype=np.uint8)
        base[..., 0] = np.clip(237 + grain[..., 0], 0, 255).astype(np.uint8)
        base[..., 1] = np.clip(231 + grain[..., 0], 0, 255).astype(np.uint8)
        base[..., 2] = np.clip(217 + grain[..., 0], 0, 255).astype(np.uint8)
        base[..., 3] = 255
        im = Image.fromarray(base, 'RGBA')
        d = ImageDraw.Draw(im)
        rule_step = max(16, height // 24)
        for gy in range(int(height * 0.12), height, rule_step):
            d.line([(0, gy), (width, gy)], fill=(224, 216, 200, 255), width=1)
        margin_x = int(width * 0.386)
        d.line([(margin_x, int(height * 0.115)), (margin_x, height)], fill=(214, 205, 188, 255), width=max(1, width // 960))
        return im

    if category == 'evidence_analysis':
        arr = np.zeros((height, width, 4), dtype=np.uint8)
        arr[..., 0] = 7
        arr[..., 1] = 15
        arr[..., 2] = 19
        arr[..., 3] = 255
        im = Image.fromarray(arr, 'RGBA')
        d = ImageDraw.Draw(im)
        step = max(22, height // 18)
        for gx in range(0, width, step):
            d.line([(gx, 0), (gx, height)], fill=(13, 28, 34, 255), width=1)
        for gy in range(0, height, step):
            d.line([(0, gy), (width, gy)], fill=(13, 28, 34, 255), width=1)
        return im

    # case_turning_point default black canvas
    arr = np.zeros((height, width, 4), dtype=np.uint8)
    arr[..., 3] = 255
    return Image.fromarray(arr, 'RGBA')


# --------------------------------------------------------- per-frame renderer

def render_frame(sequence: Sequence, t: float, width: int, height: int,
                 design: dict | None = None) -> Image.Image:
    """Render one deterministic RGBA frame of `sequence` at `t` seconds (powered by `storyroom-kit` `cinegfx`)."""
    kit_item = (sequence.meta or {}).get('kit_item')
    if isinstance(kit_item, dict):
        imm_state = (sequence.meta or {}).get('immersive_state')
        if isinstance(imm_state, dict) and imm_state.get('active') is True:
            import motion_immersive as MI
            fps_i = int((sequence.meta or {}).get('kit_fps') or 24)
            cached_imm = getattr(sequence, '_cached_immersive_bundle', None)
            if cached_imm is None or cached_imm[0] != (fps_i, int(width), int(height)):
                seq_spec = getattr(sequence, '_seq_spec_ref', None) or {'template': sequence.template_id, 'start_s': 0.0, 'end_s': sequence.duration_s}
                proj_ref = getattr(sequence, '_project_ref', None)
                root_ref = getattr(sequence, '_root_ref', None)
                files = (sequence.meta or {}).get('kit_files') or {}
                folder = (sequence.meta or {}).get('kit_folder')
                render_fn, adj_g, adj_item, adj_cfg = MI.build_adjusted_kit_sequence(
                    seq_spec, kit_item, files, Path(folder) if folder else None,
                    fps_i, int(width), int(height), project=proj_ref, root=root_ref,
                )
                cached_imm = ((fps_i, int(width), int(height)), render_fn, adj_g, None, adj_cfg, adj_item)
                sequence._cached_immersive_bundle = cached_imm
            _, render_fn, _, _, _, _ = cached_imm
            frame_n = max(0, int(round(float(t) * fps_i)))
            return render_fn(frame_n, int(width), int(height))

        import kit_bridge as KB
        kit = KB.load_kit()
        fps_i = int((sequence.meta or {}).get('kit_fps') or 24)
        kit.G.set_fps(fps_i)
        cached = getattr(sequence, '_cached_kit_graphic', None)
        if cached is None or cached[0] != fps_i:
            files = (sequence.meta or {}).get('kit_files') or {}
            folder = (sequence.meta or {}).get('kit_folder')
            g = kit.G.build(kit_item, files=files, folder=folder)
            sequence._cached_kit_graphic = (fps_i, g)
        else:
            g = cached[1]
        n_max = max(0, kit.G.frames_of(kit_item) - 1)
        frame_n = max(0, min(n_max, int(round(float(t) * fps_i))))
        im = kit.G.frame(g, kit_item, frame_n, int(width), int(height))
        styling = kit_item.get('_styling')
        if isinstance(styling, dict):
            import motion_adaptive as MA
            total_s = kit.G.full_frames(kit_item) / float(fps_i)
            cut_s = (kit.G.frames_of(kit_item) / float(fps_i)) if kit_item.get('cut_fade') else None
            env_a = kit.G._envelope(frame_n / float(fps_i), total_s, cut_s)
            im = MA.apply_adaptive_frame_finish(im, styling, kit.G.see_through(kit_item), env_a)
        return im

    design = design or {}
    layout = sequence.meta.get('layout', 'reference_v1')
    is_transparent = bool(sequence.meta.get('transparent') or layout == 'overlay_card')

    if is_transparent:
        canvas = Image.new('RGBA', (width, height), (0, 0, 0, 0))
    else:
        canvas = _category_backdrop(sequence.template_id, width, height).copy()

    draw = ImageDraw.Draw(canvas)
    base_h = float(height)
    title_scale = float(design.get('title_scale', 1.0) or 1.0)
    body_scale = float(design.get('body_scale', 1.0) or 1.0)

    for el, state in sequence.states_at(t):
        op = float(state.get('opacity', 0.0))
        if op <= 0.004:
            continue
        x = int(round(el.geom['x'] * width))
        y = int(round(el.geom['y'] * height))
        w = max(1, int(round(el.geom['w'] * width)))
        h = max(1, int(round(el.geom['h'] * height)))
        tx = int(round(float(state.get('translate_x', 0.0)) * w))
        ty = int(round(float(state.get('translate_y', 0.0)) * h))
        dx, dy = x + tx, y + ty
        clip_r = float(state.get('clip_right', 0.0))
        clip_b = float(state.get('clip_bottom', 0.0))
        vis_frac_x = max(0.0, min(1.0, 1.0 - clip_r))
        vis_frac_y = max(0.0, min(1.0, 1.0 - clip_b))
        prog = float(state.get('progress', 1.0))
        scale = float(state.get('scale', 1.0))
        st = el.style or {}
        kind = el.kind

        if kind == 'kicker':
            sz = max(9, int(round(base_h * float(st.get('size_ratio', 0.020)) * body_scale)))
            fnt = _load_font(st.get('font_kind', 'mono'), sz)
            txt = el.text.upper() if st.get('uppercase', True) else el.text
            col = _rgba(st.get('color', '#9AA8BE'), op)
            trk = float(st.get('letter_spacing_em', 0.12)) * sz
            _draw_tracked_text(draw, (dx, dy), txt, fnt, col, tracking_px=trk,
                               align=st.get('align', 'left'), box_w=w)

        elif kind == 'title':
            sz = max(16, int(round(base_h * float(st.get('size_ratio', 0.070)) * title_scale)))
            txt = el.text.upper() if st.get('uppercase', True) else el.text
            col = _rgba(st.get('color', '#F4F6FA'), op)
            _draw_condensed_headline(canvas, (dx, dy), w, h, txt, sz, col,
                                     condense=0.78, clip_frac=vis_frac_x)
            draw = ImageDraw.Draw(canvas)

        elif kind == 'divider':
            eff_w = max(1, int(round(w * vis_frac_x)))
            draw.rectangle([dx, dy, dx + eff_w, dy + max(1, h)], fill=_rgba(st.get('color', '#2A3B55'), op))

        elif kind == 'accent_bar_v':
            eff_h = max(1, int(round(h * vis_frac_y)))
            draw.rectangle([dx, dy, dx + max(2, w), dy + eff_h], fill=_rgba(st.get('color', '#DFAA3E'), op))

        elif kind == 'findings_portrait':
            _render_findings_portrait(canvas, dx, dy, w, h, el.text, st, op)
            draw = ImageDraw.Draw(canvas)

        elif kind == 'finding_row':
            _render_finding_row(canvas, draw, dx, dy, w, h, el.text, st, op, base_h, body_scale)
            draw = ImageDraw.Draw(canvas)

        elif kind == 'finding_badge':
            _render_finding_badge(draw, dx, dy, w, h, el.text, st, op, scale, base_h)

        elif kind == 'quote_block':
            _render_quote_block(draw, dx, dy, w, h, el.text, st, op, vis_frac_x, base_h, body_scale)

        elif kind == 'timeline_axis':
            _render_timeline_axis(draw, dx, dy, w, h, st, op, vis_frac_x, width, height)

        elif kind == 'timeline_anchor':
            _render_timeline_anchor(canvas, draw, st, el.text, op, width, height, base_h)
            draw = ImageDraw.Draw(canvas)

        elif kind == 'timeline_node':
            _render_timeline_node(canvas, draw, dx, dy, w, h, el.text, st, op, width, height, base_h, body_scale)
            draw = ImageDraw.Draw(canvas)

        elif kind == 'conflict_header':
            sz = max(10, int(round(base_h * 0.022 * body_scale)))
            fnt = _load_font('mono', sz)
            _draw_tracked_text(draw, (dx, dy), el.text.upper(), fnt, _rgba(st.get('color', '#D99B52'), op), tracking_px=sz * 0.14)
            ry = dy + int(base_h * 0.036)
            draw.line([(dx, ry), (dx + w, ry)], fill=_rgba(st.get('rule_color', '#5C4226'), op), width=max(1, height // 540))

        elif kind == 'conflict_statement':
            _render_conflict_statement(canvas, draw, dx, dy, w, h, el.text, st, op, vis_frac_x, base_h, body_scale)
            draw = ImageDraw.Draw(canvas)

        elif kind == 'compare_badge':
            _render_compare_badge(canvas, dx, dy, w, h, el.text, op, scale, base_h)
            draw = ImageDraw.Draw(canvas)

        elif kind == 'legal_header':
            draw.rectangle([0, 0, width, h], fill=_rgba('#962519', op))
            f_court = _load_font('serif_bold', max(14, int(round(base_h * 0.046 * title_scale))))
            draw.text((int(width * 0.058), int((h - f_court.size * 1.15) * 0.5)), el.text.upper(),
                      font=f_court, fill=_rgba('#FAF3E6', op))
            rmeta = str(st.get('right_meta') or '').strip()
            if rmeta:
                f_meta = _load_font('mono', max(9, int(round(base_h * 0.018))))
                _draw_tracked_text(draw, (int(width * 0.52), int(h * 0.40)), rmeta.upper(), f_meta,
                                   _rgba('#F2DFC9', op * 0.92), tracking_px=f_meta.size * 0.10,
                                   align='right', box_w=int(width * 0.42))

        elif kind == 'legal_photo_card':
            _render_legal_photo_card(canvas, draw, dx, dy, w, h, el.text, st, op, base_h)
            draw = ImageDraw.Draw(canvas)

        elif kind == 'legal_docket_row':
            _render_legal_docket_row(draw, dx, dy, w, h, el.text, st, op, vis_frac_x, base_h, body_scale)

        elif kind == 'legal_charge_item':
            _render_legal_charge_item(draw, dx, dy, w, h, el.text, st, op, prog, base_h, body_scale)

        elif kind == 'legal_stamp':
            _render_legal_stamp(canvas, dx, dy, w, h, el.text, st, op, scale, base_h)
            draw = ImageDraw.Draw(canvas)

        elif kind == 'evidence_hud':
            draw.line([(int(width * 0.045), int(height * 0.058)), (int(width * 0.955), int(height * 0.058))],
                      fill=_rgba('#1A4C52', op), width=max(1, height // 500))
            f_hud = _load_font('mono', max(10, int(round(base_h * 0.020))))
            _draw_tracked_text(draw, (int(width * 0.045), int(height * 0.024)), el.text.upper(),
                               f_hud, _rgba('#43C6B8', op), tracking_px=f_hud.size * 0.14)
            rmeta = str(st.get('right_meta') or '').strip()
            if rmeta:
                f_sm = _load_font('mono', max(8, int(round(base_h * 0.015))))
                _draw_tracked_text(draw, (int(width * 0.48), int(height * 0.026)), rmeta.upper(),
                                   f_sm, _rgba('#7D9CA3', op), tracking_px=f_sm.size * 0.10,
                                   align='right', box_w=int(width * 0.475))

        elif kind == 'evidence_card':
            _render_evidence_card(draw, dx, dy, w, h, el.text, st, op, base_h, body_scale)

        elif kind == 'evidence_status_ping':
            pass  # Visual badge rendered on card; element triggers exact status_click SFX keyframe

        elif kind == 'evidence_node':
            _render_evidence_node(draw, el.text, st, op, prog, width, height, base_h, body_scale)

        elif kind == 'evidence_photo':
            _render_evidence_photo(canvas, draw, dx, dy, w, h, el.text, st, op, base_h)
            draw = ImageDraw.Draw(canvas)

        elif kind == 'turning_phase_a_portrait':
            _render_turning_phase_a_portrait(canvas, dx, dy, w, h, st, op, width, height)
            draw = ImageDraw.Draw(canvas)

        elif kind == 'turning_q_line':
            sz_q = max(20, int(round(base_h * 0.102 * title_scale)))
            f_q = _load_font('display', sz_q)
            while draw.textlength(el.text.upper(), font=f_q) > w and sz_q > 16:
                sz_q = int(sz_q * 0.92)
                f_q = _load_font('display', sz_q)
            col = _rgba('#D92B2B' if st.get('is_accent') else '#F6F7F9', op)
            draw.text((dx, dy), el.text.upper(), font=f_q, fill=col)

        elif kind == 'turning_strike':
            eff_w = max(2, int(round(w * vis_frac_x)))
            draw.rectangle([dx, dy, dx + eff_w, dy + max(3, h)], fill=_rgba('#D92B2B', op))

        elif kind == 'turning_phase_b_frame':
            _render_turning_phase_b_frame(canvas, draw, el.text, st, op, width, height, base_h)
            draw = ImageDraw.Draw(canvas)

        elif kind == 'turning_pivot_header':
            sz = max(28, int(round(base_h * 0.175 * title_scale * scale)))
            f_piv = _load_font('display', sz)
            while draw.textlength(el.text.upper(), font=f_piv) > w and sz > 20:
                sz = int(sz * 0.92)
                f_piv = _load_font('display', sz)
            draw.text((dx, dy), el.text.upper(), font=f_piv, fill=_rgba('#FFFFFF', op))

        elif kind == 'turning_headline':
            sz = max(16, int(round(base_h * 0.068 * title_scale)))
            f_hl = _load_font('display', sz)
            while draw.textlength(el.text.upper(), font=f_hl) > w and sz > 14:
                sz = int(sz * 0.92)
                f_hl = _load_font('display', sz)
            draw.text((dx, dy), el.text.upper(), font=f_hl, fill=_rgba('#F5F6F8', op))

        elif kind == 'turning_banner':
            eff_w = max(4, int(round(w * vis_frac_x)))
            banner = Image.new('RGBA', (w, h), (0, 0, 0, 0))
            bd = ImageDraw.Draw(banner)
            bd.rectangle([0, 0, w, h], fill=_rgba('#C81E24', op))
            f_bn = _load_font('body_bold', max(11, int(round(base_h * 0.033 * body_scale))))
            _draw_tracked_text(bd, (int(w * 0.045), int((h - f_bn.size * 1.15) * 0.5)), el.text.upper(),
                               f_bn, _rgba('#FFFFFF', op), tracking_px=f_bn.size * 0.06)
            canvas.alpha_composite(banner.crop((0, 0, eff_w, h)), (dx, dy))
            draw = ImageDraw.Draw(canvas)

        elif kind == 'overlay_glass_card':
            _render_overlay_glass_card(canvas, dx, dy, w, h, el.text, st, op, base_h, body_scale)
            draw = ImageDraw.Draw(canvas)

    # Running forensic timecode in bottom-right for Evidence Analysis (matching Demo 05!)
    if sequence.template_id == 'evidence_analysis' and not is_transparent:
        mins = int(t) // 60
        secs = t - mins * 60
        tc = f'T+{mins:02d}:{secs:05.2f}'
        f_tc = _load_font('mono', max(9, int(round(base_h * 0.017))))
        _draw_tracked_text(draw, (int(width * 0.78), int(height * 0.945)), tc, f_tc,
                           _rgba('#679099', 0.88), tracking_px=f_tc.size * 0.10,
                           align='right', box_w=int(width * 0.175))

    # Apply optional user position & scale transform (non-destructive adjustment)
    u_scale = float(design.get('box_scale', 1.0) or 1.0)
    u_ox = float(design.get('offset_x', 0.0) or 0.0)
    u_oy = float(design.get('offset_y', 0.0) or 0.0)
    if (abs(u_scale - 1.0) > 0.01 or abs(u_ox) > 0.002 or abs(u_oy) > 0.002) and is_transparent:
        nw = max(16, int(round(width * u_scale)))
        nh = max(16, int(round(height * u_scale)))
        scaled = canvas.resize((nw, nh), Image.Resampling.LANCZOS)
        shifted = Image.new('RGBA', (width, height), (0, 0, 0, 0))
        px = int(round((width - nw) * 0.5 + u_ox * width))
        py = int(round((height - nh) * 0.5 + u_oy * height))
        shifted.alpha_composite(scaled, (px, py))
        return shifted

    return canvas


# ------------------------------------------------ category sub-element drawers

def _render_findings_portrait(canvas: Image.Image, dx: int, dy: int, w: int, h: int,
                              person_name: str, st: dict, op: float):
    card = Image.new('RGBA', (w, h), _rgba('#10192B', op))
    cd = ImageDraw.Draw(card)
    photo = _photo_for(st.get('photo_path', ''), w, h, bw=False)
    if photo is not None:
        if op < 0.999:
            alpha = photo.getchannel('A').point(lambda a: int(a * op))
            photo = photo.copy()
            photo.putalpha(alpha)
        card.alpha_composite(photo, (0, 0))
    else:
        # Clean archival navy dossier plate when portrait photo is not supplied
        cd.rectangle([0, 0, w - 1, h - 1], fill=_rgba('#0F1A2E', op), outline=_rgba('#243756', op), width=2)
        initials = ''.join(p[0] for p in person_name.split()[:2]).upper() or 'CASE'
        f_ini = _load_font('serif_bold', max(24, int(h * 0.16)))
        tw = cd.textlength(initials, font=f_ini)
        cd.text((int((w - tw) * 0.5), int(h * 0.30)), initials, font=f_ini, fill=_rgba('#2A3F63', op))

    # Top archival credit bar
    credit = str(st.get('photo_credit') or '').strip()
    if credit:
        bar_h = max(14, int(h * 0.042))
        cd.rectangle([0, 0, w, bar_h], fill=_rgba('#182232', op * 0.82))
        f_cr = _load_font('mono', max(8, int(bar_h * 0.54)))
        _draw_tracked_text(cd, (int(w * 0.035), int(bar_h * 0.18)), credit[:42].upper(), f_cr,
                           _rgba('#C2CAD8', op), tracking_px=f_cr.size * 0.08)

    # Smooth bottom gradient vignette for crisp name/designation legibility
    grad_h = int(h * 0.38)
    grad = np.zeros((grad_h, w, 4), dtype=np.uint8)
    ramp = (np.linspace(0.0, 1.0, grad_h) ** 1.5 * 238 * op).astype(np.uint8)
    grad[..., 0] = 7
    grad[..., 1] = 11
    grad[..., 2] = 19
    grad[..., 3] = ramp[:, None]
    card.alpha_composite(Image.fromarray(grad, 'RGBA'), (0, h - grad_h))
    cd = ImageDraw.Draw(card)

    if person_name:
        f_nm = _load_font('serif_bold', max(14, int(h * 0.068)))
        while cd.textlength(person_name.upper(), font=f_nm) > w * 0.88 and f_nm.size > 12:
            f_nm = _load_font('serif_bold', f_nm.size - 2)
        cd.text((int(w * 0.055), int(h * 0.845)), person_name.upper(), font=f_nm, fill=_rgba('#F6F7FA', op))
    role = str(st.get('person_role') or '').strip()
    if role:
        f_rl = _load_font('mono', max(9, int(h * 0.026)))
        _draw_tracked_text(cd, (int(w * 0.058), int(h * 0.928)), role.upper(), f_rl,
                           _rgba('#E2AC42', op), tracking_px=f_rl.size * 0.14)

    # Signature vertical gold rule along right edge of portrait frame (exact Demo 01 detail!)
    gold_w = max(2, int(w * 0.010))
    cd.rectangle([w - gold_w, 0, w, h], fill=_rgba('#E2AC42', op))
    canvas.alpha_composite(card, (dx, dy))


def _render_finding_row(canvas: Image.Image, draw: ImageDraw.ImageDraw,
                        dx: int, dy: int, w: int, h: int,
                        title_txt: str, st: dict, op: float, base_h: float, body_scale: float):
    idx_lbl = str(st.get('index_label') or '01')
    f_idx = _load_font('mono', max(9, int(round(base_h * 0.019))))
    draw.text((dx, dy + int(h * 0.14)), idx_lbl, font=f_idx, fill=_rgba('#E2AC42', op))

    tx = dx + int(w * 0.068)
    tw_max = int(w * 0.64)
    sz_main = max(13, int(round(base_h * 0.042 * body_scale)))
    # If finding title is concise (<=38 chars), render tall condensed uppercase like Demo 01; else crisp 2-line bold
    if len(title_txt) <= 42:
        _draw_condensed_headline(canvas, (tx, dy + int(h * 0.04)), tw_max, int(h * 0.56),
                                 title_txt.upper(), sz_main, _rgba('#F2F5FA', op), condense=0.80)
        sub_y = dy + int(h * 0.56)
    else:
        f_b = _load_font('body_bold', max(11, int(round(base_h * 0.025 * body_scale))))
        lines = _wrap_lines(draw, title_txt, f_b, tw_max, max_lines=2)
        for li, ln in enumerate(lines):
            draw.text((tx, dy + int(h * 0.06) + li * int(f_b.size * 1.24)), ln, font=f_b, fill=_rgba('#F2F5FA', op))
        sub_y = dy + int(h * 0.08) + len(lines) * int(f_b.size * 1.24)

    sub = str(st.get('subline') or '').strip()
    if sub:
        f_sub = _load_font('body', max(9, int(round(base_h * 0.019 * body_scale))))
        sub_lines = _wrap_lines(draw, sub, f_sub, int(w * 0.86), max_lines=1)
        if sub_lines:
            draw.text((tx, min(dy + h - int(f_sub.size * 1.3), sub_y)), sub_lines[0],
                      font=f_sub, fill=_rgba('#8B9AB0', op))

    draw.line([(dx, dy + h), (dx + w, dy + h)], fill=_rgba('#182740', op), width=1)


def _render_finding_badge(draw: ImageDraw.ImageDraw, dx: int, dy: int, w: int, h: int,
                          status_txt: str, st: dict, op: float, scale: float, base_h: float):
    kind = st.get('badge_kind', 'gold_fill')
    bw = max(24, int(round(w * min(1.08, scale))))
    bh = max(14, int(round(h * min(1.08, scale))))
    bx = dx + (w - bw) // 2
    by = dy + (h - bh) // 2
    rad = max(3, bh // 5)
    f_st = _load_font('mono', max(8, int(round(base_h * 0.017))))
    lbl = status_txt.upper()[:18]
    # `_load_font` never returns a font smaller than 8 px, so this loop must stop on
    # that floor: `f_st.size > 7` alone spins forever on an empty label or a narrow
    # badge, hanging the whole render.
    _min_size = 8
    while lbl and f_st.size > _min_size and draw.textlength(lbl, font=f_st) > bw * 0.86:
        f_st = _load_font('mono', f_st.size - 1)
    if kind == 'gold_fill':
        draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=rad, fill=_rgba('#E5A93B', op))
        fg = _rgba('#121824', op)
    elif kind == 'slate_outline':
        draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=rad,
                               fill=_rgba('#101B2D', op * 0.85), outline=_rgba('#526582', op), width=max(1, bh // 16))
        fg = _rgba('#B4C3D9', op)
    else:
        draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=rad,
                               fill=_rgba('#241218', op * 0.85), outline=_rgba('#9E464C', op), width=max(1, bh // 16))
        fg = _rgba('#E5949A', op)
    _draw_tracked_text(draw, (bx, by + int((bh - f_st.size * 1.18) * 0.5)), lbl, f_st, fg,
                       tracking_px=f_st.size * 0.06, align='center', box_w=bw)


def _render_quote_block(draw: ImageDraw.ImageDraw, dx: int, dy: int, w: int, h: int,
                        quote_txt: str, st: dict, op: float, vis_frac_x: float,
                        base_h: float, body_scale: float):
    bar_w = max(3, int(round(base_h * 0.005)))
    draw.rectangle([dx, dy, dx + bar_w, dy + h], fill=_rgba(st.get('bar_color', '#E2AC42'), op))
    qx = dx + bar_w + int(w * 0.032)
    qw = w - (qx - dx)
    cy = dy
    kicker_above = str(st.get('kicker_above') or '').strip()
    if kicker_above:
        f_k = _load_font('mono', max(8, int(round(base_h * 0.016))))
        _draw_tracked_text(draw, (qx, cy), kicker_above.upper(), f_k,
                           _rgba(st.get('attr_color', '#B89D7A'), op), tracking_px=f_k.size * 0.08)
        cy += int(f_k.size * 1.55)

    q_clean = quote_txt.strip()
    if q_clean and not (q_clean.startswith('"') or q_clean.startswith('“')):
        q_clean = f'“{q_clean}”'
    # Progressive character reveal matching Demo 01 bottom quote
    shown = q_clean[:max(1, int(round(len(q_clean) * vis_frac_x)))] if vis_frac_x < 0.99 else q_clean
    f_q = _load_font('serif_bold', max(11, int(round(base_h * 0.028 * body_scale))))
    q_lines = _wrap_lines(draw, shown, f_q, qw, max_lines=3)
    for li, ln in enumerate(q_lines):
        draw.text((qx, cy + li * int(f_q.size * 1.28)), ln, font=f_q,
                  fill=_rgba(st.get('text_color', '#F3F5F8'), op))
    attr = str(st.get('attribution') or '').strip()
    if attr and vis_frac_x > 0.75:
        f_at = _load_font('mono', max(8, int(round(base_h * 0.015))))
        ay = min(dy + h - f_at.size, cy + len(q_lines) * int(f_q.size * 1.28) + int(base_h * 0.010))
        _draw_tracked_text(draw, (qx, ay), attr.upper(), f_at,
                           _rgba(st.get('attr_color', '#8D9BB0'), op), tracking_px=f_at.size * 0.10)


def _render_timeline_axis(draw: ImageDraw.ImageDraw, dx: int, dy: int, w: int, h: int,
                          st: dict, op: float, vis_frac_x: float, width: int, height: int):
    eff_w = max(2, int(round(w * vis_frac_x)))
    col = _rgba(st.get('color', '#8A8E96'), op)
    if st.get('has_break'):
        bx = int(round(float(st.get('break_x', 0.212)) * width))
        gap = max(10, int(width * 0.014))
        end_x = dx + eff_w
        if end_x <= bx - gap:
            draw.line([(dx, dy), (end_x, dy)], fill=col, width=max(1, height // 420))
        else:
            draw.line([(dx, dy), (bx - gap, dy)], fill=col, width=max(1, height // 420))
            if end_x > bx + gap:
                draw.line([(bx + gap, dy), (end_x, dy)], fill=col, width=max(1, height // 420))
            # Draw // axis break slashes
            sh = max(6, int(height * 0.014))
            for off in (-3, 3):
                draw.line([(bx + off - 3, dy + sh), (bx + off + 3, dy - sh)], fill=col, width=max(1, height // 450))
    else:
        draw.line([(dx, dy), (dx + eff_w, dy)], fill=col, width=max(1, height // 420))


def _render_timeline_anchor(canvas: Image.Image, draw: ImageDraw.ImageDraw,
                            st: dict, date_txt: str, op: float,
                            width: int, height: int, base_h: float):
    nx = int(round(float(st.get('node_x_rel', 0.112)) * width))
    tx = int(round(float(st.get('target_x_rel', 0.42)) * width))
    ay = int(round(float(st.get('axis_y_rel', 0.504)) * height))
    red = _rgba('#D94444', op)
    r = max(4, int(height * 0.009))
    draw.ellipse([nx - r, ay - r, nx + r, ay + r], fill=_rgba('#0E0F12', op), outline=red, width=max(2, height // 300))

    # Overhead red bracket connecting anchor node up & across to target node
    top_y = int(height * 0.352)
    lw = max(1, height // 450)
    draw.line([(nx, ay - r - 2), (nx, top_y)], fill=red, width=lw)
    draw.line([(nx, top_y), (tx, top_y)], fill=red, width=lw)
    draw.line([(tx, top_y), (tx, top_y + int(height * 0.022))], fill=red, width=lw)
    blbl = str(st.get('bracket_label') or '').strip()
    if blbl:
        f_br = _load_font('mono', max(8, int(round(base_h * 0.017))))
        _draw_tracked_text(draw, (nx, top_y - int(f_br.size * 1.45)), blbl, f_br, red,
                           tracking_px=f_br.size * 0.12, align='center', box_w=max(20, tx - nx))

    _draw_condensed_headline(canvas, (int(width * 0.062), ay + int(height * 0.036)),
                             int(width * 0.145), int(height * 0.08), date_txt,
                             max(16, int(round(base_h * 0.056))), red, condense=0.78)
    draw = ImageDraw.Draw(canvas)
    sub = str(st.get('sublabel') or '').strip()
    if sub:
        f_sub = _load_font('mono', max(8, int(round(base_h * 0.016))))
        _draw_tracked_text(draw, (int(width * 0.062), ay + int(height * 0.105)), sub, f_sub,
                           _rgba('#989CA4', op), tracking_px=f_sub.size * 0.08)


def _render_timeline_node(canvas: Image.Image, draw: ImageDraw.ImageDraw,
                          dx: int, dy: int, w: int, h: int, date_txt: str,
                          st: dict, op: float, width: int, height: int,
                          base_h: float, body_scale: float):
    ay = int(round(float(st.get('axis_y_rel', 0.504)) * height))
    dot_x = dx + int(min(w * 0.22, width * 0.032))
    r = max(4, int(height * 0.008))
    draw.ellipse([dot_x - r, ay - r, dot_x + r, ay + r], fill=_rgba('#F4F5F7', op))

    # Condensed white date ABOVE axis
    date_sz = max(16, int(round(base_h * 0.064)))
    _draw_condensed_headline(canvas, (dx, ay - int(height * 0.105)), w, int(height * 0.092),
                             date_txt.upper(), date_sz, _rgba('#F4F5F7', op), condense=0.78)
    draw = ImageDraw.Draw(canvas)

    # Crisp white horizontal tick bar right below axis segment
    tick_y = ay + int(height * 0.028)
    draw.line([(dx, tick_y), (dx + int(w * 0.88), tick_y)], fill=_rgba('#DCE0E6', op), width=max(2, height // 360))

    cur_y = tick_y + int(height * 0.022)
    photo = _photo_for(st.get('photo_path', ''), w, int(height * 0.155), bw=False)
    if photo is not None:
        if op < 0.999:
            photo = photo.copy()
            photo.putalpha(photo.getchannel('A').point(lambda a: int(a * op)))
        canvas.alpha_composite(photo, (dx, cur_y))
        draw = ImageDraw.Draw(canvas)
        cur_y += photo.height + int(height * 0.008)
        cred = str(st.get('photo_credit') or '').strip()
        if cred:
            f_cr = _load_font('mono', max(7, int(round(base_h * 0.012))))
            draw.text((dx, cur_y), cred[:34].upper(), font=f_cr, fill=_rgba('#7F848D', op))
            cur_y += int(f_cr.size * 1.45)

    ev_txt = str(st.get('event_text') or '').strip()
    if ev_txt:
        f_ev = _load_font('body_bold', max(10, int(round(base_h * 0.025 * body_scale))))
        lines = _wrap_lines(draw, ev_txt, f_ev, w, max_lines=4 if photo is None else 3)
        for li, ln in enumerate(lines):
            draw.text((dx, cur_y + li * int(f_ev.size * 1.28)), ln, font=f_ev, fill=_rgba('#EFF1F5', op))
        cur_y += len(lines) * int(f_ev.size * 1.28) + int(height * 0.008)

    det = str(st.get('detail_text') or '').strip()
    if det:
        f_dt = _load_font('body', max(9, int(round(base_h * 0.019 * body_scale))))
        d_lines = _wrap_lines(draw, det, f_dt, w, max_lines=2)
        for li, ln in enumerate(d_lines):
            draw.text((dx, cur_y + li * int(f_dt.size * 1.22)), ln, font=f_dt, fill=_rgba('#8B9099', op))


def _render_conflict_statement(canvas: Image.Image, draw: ImageDraw.ImageDraw,
                               dx: int, dy: int, w: int, h: int, text: str,
                               st: dict, op: float, vis_frac_x: float,
                               base_h: float, body_scale: float):
    spk = str(st.get('speaker') or '').strip()
    spk_col = _rgba(st.get('speaker_color', '#D99B52'), op)
    cy = dy

    # Optional circular speaker portrait avatar
    av_sz = max(18, int(round(base_h * 0.044)))
    av_photo = _photo_for(st.get('avatar_path', ''), av_sz, av_sz, bw=False)
    sx = dx
    if av_photo is not None:
        mask = Image.new('L', (av_sz, av_sz), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, av_sz - 1, av_sz - 1], fill=int(255 * op))
        circ = av_photo.copy()
        circ.putalpha(mask)
        canvas.alpha_composite(circ, (dx, cy))
        draw = ImageDraw.Draw(canvas)
        sx = dx + av_sz + int(base_h * 0.014)

    if spk:
        f_sp = _load_font('mono', max(9, int(round(base_h * 0.018))))
        _draw_tracked_text(draw, (sx, cy + (int((av_sz - f_sp.size) * 0.4) if av_photo else 0)),
                           spk.upper(), f_sp, spk_col, tracking_px=f_sp.size * 0.10)
        cy += max(av_sz if av_photo else 0, int(f_sp.size * 1.8)) + int(base_h * 0.014)

    # Render statement with inline highlighted & underlined conflict/negation phrases!
    f_body = _load_font('body_bold', max(12, int(round(base_h * 0.036 * body_scale))))
    lines = _wrap_lines(draw, text, f_body, w, max_lines=6)
    hl_phrases = [str(p).lower().strip() for p in (st.get('highlights') or []) if str(p).strip()]
    hl_col = _rgba(st.get('highlight_color', '#7AB8F5'), op)
    norm_col = _rgba('#F4F6F9', op)

    # Reveal words progressively with vis_frac_x
    all_words = [w_tok for ln in lines for w_tok in ln.split()]
    max_words = max(1, int(round(len(all_words) * vis_frac_x))) if vis_frac_x < 0.99 else len(all_words)
    seen_words = 0
    line_h = int(f_body.size * 1.34)
    space_w = draw.textlength(' ', font=f_body)

    for li, ln in enumerate(lines):
        ly = cy + li * line_h
        ln_low = ln.lower()
        hl_spans = []
        for hp in hl_phrases:
            for m in re.finditer(r'(?<!\w)' + re.escape(hp) + r'(?!\w)', ln_low):
                hl_spans.append((m.start(), m.end()))
        wx = float(dx)
        char_pos = 0
        for tok in ln.split():
            if seen_words >= max_words:
                break
            idx_in_ln = ln.find(tok, char_pos)
            c_end = idx_in_ln + len(tok)
            char_pos = c_end
            is_hl = any(idx_in_ln >= s0 and c_end <= s1 for s0, s1 in hl_spans)
            tw = draw.textlength(tok, font=f_body)
            draw.text((int(round(wx)), ly), tok, font=f_body, fill=hl_col if is_hl else norm_col)
            if is_hl:
                uy = ly + int(f_body.size * 1.14)
                draw.line([(int(round(wx)), uy), (int(round(wx + tw)), uy)],
                          fill=hl_col, width=max(2, int(base_h * 0.004)))
            wx += tw + space_w
            seen_words += 1


def _render_compare_badge(canvas: Image.Image, dx: int, dy: int, w: int, h: int,
                          sym: str, op: float, scale: float, base_h: float):
    diam = max(24, int(round(min(w, h) * min(1.12, scale))))
    cx = dx + w // 2
    cy = dy + h // 2
    layer = Image.new('RGBA', (diam + 12, diam + 12), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.ellipse([4, 6, diam + 4, diam + 6], fill=(0, 0, 0, int(110 * op)))
    ld.ellipse([6, 4, diam + 6, diam + 4], fill=_rgba('#F5F6F8', op))
    f_sym = _load_font('display', max(14, int(round(diam * 0.54))))
    bb = ld.textbbox((0, 0), sym, font=f_sym)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    ld.text((6 + int(round((diam - tw) * 0.5 - bb[0])), 4 + int(round((diam - th) * 0.5 - bb[1]))),
            sym, font=f_sym, fill=_rgba('#12151B', op))
    canvas.alpha_composite(layer, (cx - diam // 2 - 6, cy - diam // 2 - 4))


def _render_legal_photo_card(canvas: Image.Image, draw: ImageDraw.ImageDraw,
                             dx: int, dy: int, w: int, h: int, caption: str,
                             st: dict, op: float, base_h: float):
    frame_h = int(h * 0.86)
    pad = max(6, int(w * 0.036))
    # Subtle drop shadow on parchment
    shadow = Image.new('RGBA', (w + 14, frame_h + 14), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rectangle([8, 8, w + 6, frame_h + 6], fill=(40, 32, 24, int(48 * op)))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=3))
    canvas.alpha_composite(shadow, (dx - 4, dy - 2))

    card = Image.new('RGBA', (w, frame_h), _rgba('#FAF8F3', op))
    cd = ImageDraw.Draw(card)
    cd.rectangle([0, 0, w - 1, frame_h - 1], outline=_rgba('#D5CCB9', op), width=1)
    iw, ih = max(4, w - 2 * pad), max(4, frame_h - 2 * pad)
    photo = _photo_for(st.get('photo_path', ''), iw, ih, bw=False)
    if photo is not None:
        if op < 0.999:
            photo = photo.copy()
            photo.putalpha(photo.getchannel('A').point(lambda a: int(a * op)))
        card.alpha_composite(photo, (pad, pad))
    else:
        # Formal courtroom architectural/docket plate when no courthouse photo is supplied
        cd.rectangle([pad, pad, pad + iw, pad + ih], fill=_rgba('#E4DDD0', op), outline=_rgba('#962519', op), width=2)
        in2 = max(4, pad // 2)
        cd.rectangle([pad + in2, pad + in2, pad + iw - in2, pad + ih - in2], outline=_rgba('#B8A994', op), width=1)
        f_em = _load_font('serif_bold', max(13, int(ih * 0.095)))
        lines = _wrap_lines(cd, str(st.get('court_name') or 'OFFICIAL COURT RECORD').upper(), f_em, int(iw * 0.82), max_lines=3)
        start_y = pad + int((ih - len(lines) * f_em.size * 1.35) * 0.42)
        for li, ln in enumerate(lines):
            _draw_tracked_text(cd, (pad, start_y + li * int(f_em.size * 1.35)), ln, f_em,
                               _rgba('#7A231D', op), align='center', box_w=iw)
        f_sub = _load_font('mono', max(8, int(ih * 0.045)))
        _draw_tracked_text(cd, (pad, pad + int(ih * 0.78)), 'DOCUMENTED DOCKET SUMMARY', f_sub,
                           _rgba('#6B6054', op), tracking_px=f_sub.size * 0.08, align='center', box_w=iw)

    canvas.alpha_composite(card, (dx, dy))
    draw = ImageDraw.Draw(canvas)
    if caption:
        f_cp = _load_font('mono', max(8, int(round(base_h * 0.015))))
        draw.text((dx, dy + frame_h + int(base_h * 0.016)), caption.upper()[:44], font=f_cp, fill=_rgba('#26201B', op))
    cred = str(st.get('photo_credit') or '').strip()
    if cred:
        f_cr = _load_font('mono', max(7, int(round(base_h * 0.013))))
        draw.text((dx, dy + frame_h + int(base_h * 0.038)), cred.upper()[:48], font=f_cr, fill=_rgba('#6F665C', op))


def _render_legal_docket_row(draw: ImageDraw.ImageDraw, dx: int, dy: int, w: int, h: int,
                             val_txt: str, st: dict, op: float, vis_frac_x: float,
                             base_h: float, body_scale: float):
    if st.get('top_rule'):
        draw.line([(dx, dy), (dx + w, dy)], fill=_rgba('#BFB5A2', op), width=1)
    ty = dy + (int(base_h * 0.018) if st.get('top_rule') else 0)
    lbl = str(st.get('label') or '').upper()
    f_lb = _load_font('mono', max(9, int(round(base_h * 0.017))))
    _draw_tracked_text(draw, (dx, ty + int(base_h * 0.008)), lbl, f_lb, _rgba('#8F2923', op), tracking_px=f_lb.size * 0.12)

    vx = dx + int(w * 0.24)
    f_val = _load_font('serif_bold', max(12, int(round(base_h * 0.032 * body_scale))))
    shown = val_txt.upper()[:max(1, int(round(len(val_txt) * vis_frac_x)))] if vis_frac_x < 0.99 else val_txt.upper()
    lines = _wrap_lines(draw, shown, f_val, w - (vx - dx), max_lines=2)
    for li, ln in enumerate(lines):
        draw.text((vx, ty + li * int(f_val.size * 1.22)), ln, font=f_val, fill=_rgba('#1C1714', op))
    if st.get('has_rule'):
        ry = dy + h
        draw.line([(dx, ry), (dx + w, ry)], fill=_rgba('#BFB5A2', op), width=1)


def _render_legal_charge_item(draw: ImageDraw.ImageDraw, dx: int, dy: int, w: int, h: int,
                              charge_txt: str, st: dict, op: float, prog: float,
                              base_h: float, body_scale: float):
    num = str(st.get('number') or '1')
    f_num = _load_font('mono', max(9, int(round(base_h * 0.019))))
    draw.text((dx, dy + int(base_h * 0.008)), num, font=f_num, fill=_rgba('#8F2923', op))
    f_ch = _load_font('serif_bold', max(12, int(round(base_h * 0.032 * body_scale))))
    up = charge_txt.upper()
    shown = up[:max(1, int(round(len(up) * prog)))] if prog < 0.99 else up
    cx = dx + int(w * 0.055)
    lines = _wrap_lines(draw, shown, f_ch, w - (cx - dx), max_lines=2)
    for li, ln in enumerate(lines):
        draw.text((cx, dy + li * int(f_ch.size * 1.20)), ln, font=f_ch, fill=_rgba('#1B1613', op))


def _render_legal_stamp(canvas: Image.Image, dx: int, dy: int, w: int, h: int,
                        main_txt: str, st: dict, op: float, scale: float, base_h: float):
    sw = max(40, int(round(w * scale)))
    sh = max(24, int(round(h * scale)))
    stamp = Image.new('RGBA', (sw, sh), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stamp)
    ink = _rgba('#9B241E', op * 0.92)
    bw = max(2, int(sh * 0.042))
    sd.rectangle([2, 2, sw - 3, sh - 3], outline=ink, width=bw)
    ins = bw + max(3, int(sh * 0.045))
    sd.rectangle([ins, ins, sw - 1 - ins, sh - 1 - ins], outline=ink, width=max(1, bw // 2))

    sub = str(st.get('subtext') or '').strip().upper()
    f_main = _load_font('condensed', max(14, int(sh * (0.42 if sub else 0.50))))
    while sd.textlength(main_txt.upper(), font=f_main) > (sw - 2 * ins - 10) and f_main.size > 11:
        f_main = _load_font('condensed', f_main.size - 2)
    my = int(sh * (0.14 if sub else 0.24))
    _draw_tracked_text(sd, (ins, my), main_txt.upper(), f_main, ink, align='center', box_w=sw - 2 * ins)
    if sub:
        f_sub = _load_font('body_bold', max(9, int(sh * 0.17)))
        while sd.textlength(sub, font=f_sub) > (sw - 2 * ins - 8) and f_sub.size > 8:
            f_sub = _load_font('body_bold', f_sub.size - 1)
        _draw_tracked_text(sd, (ins, int(sh * 0.62)), sub, f_sub, ink,
                           tracking_px=f_sub.size * 0.06, align='center', box_w=sw - 2 * ins)

    # Subtle ink distress texture so it looks like a real rubber court stamp
    rng = np.random.RandomState(len(main_txt) + 77)
    arr = np.array(stamp)
    speckle = rng.uniform(0.76, 1.0, size=arr.shape[:2])
    arr[..., 3] = (arr[..., 3].astype(np.float32) * speckle).astype(np.uint8)
    rotated = Image.fromarray(arr, 'RGBA').rotate(-float(st.get('angle_deg', -6.0)),
                                                   resample=Image.Resampling.BICUBIC, expand=True)
    px = dx + (w - rotated.width) // 2
    py = dy + (h - rotated.height) // 2
    canvas.alpha_composite(rotated, (px, py))


def _render_evidence_card(draw: ImageDraw.ImageDraw, dx: int, dy: int, w: int, h: int,
                          title_txt: str, st: dict, op: float, base_h: float, body_scale: float):
    draw.rectangle([dx, dy, dx + w, dy + h], fill=_rgba('#0B171D', op * 0.94),
                   outline=_rgba('#1A3A43', op), width=max(1, int(base_h * 0.002)))
    bar_w = max(3, int(round(base_h * 0.004)))
    draw.rectangle([dx, dy, dx + bar_w, dy + h], fill=_rgba('#43C6B8', op))

    ix = dx + bar_w + int(w * 0.038)
    iw = w - (ix - dx) - int(w * 0.035)
    f_cd = _load_font('mono', max(8, int(round(base_h * 0.015))))
    draw.text((ix, dy + int(h * 0.10)), str(st.get('code') or 'E01'), font=f_cd, fill=_rgba('#43C6B8', op))

    f_ti = _load_font('body_bold', max(11, int(round(base_h * 0.030 * body_scale))))
    t_lines = _wrap_lines(draw, title_txt.upper(), f_ti, iw, max_lines=1)
    if t_lines:
        draw.text((ix, dy + int(h * 0.24)), t_lines[0], font=f_ti, fill=_rgba('#F2F6F7', op))

    desc = str(st.get('description') or '').strip()
    if desc:
        f_ds = _load_font('body', max(9, int(round(base_h * 0.020 * body_scale))))
        d_lines = _wrap_lines(draw, desc, f_ds, iw, max_lines=2)
        for li, ln in enumerate(d_lines):
            draw.text((ix, dy + int(h * 0.48) + li * int(f_ds.size * 1.24)), ln,
                      font=f_ds, fill=_rgba('#9BB2B8', op))

    # Bottom-right bordered status tag
    status_txt = str(st.get('status_text') or 'DOCUMENTED').upper()[:32]
    warn = bool(st.get('status_warn'))
    f_tg = _load_font('mono', max(8, int(round(base_h * 0.014))))
    tw = int(draw.textlength(status_txt, font=f_tg)) + int(f_tg.size * 1.4)
    th = int(f_tg.size * 1.65)
    tx = dx + w - tw - int(w * 0.035)
    ty = dy + h - th - int(h * 0.10)
    border_c = _rgba('#B84A4E' if warn else '#39A89D', op)
    fill_c = _rgba('#261215' if warn else '#0D2428', op * 0.92)
    fg_c = _rgba('#EA8E92' if warn else '#67DDD0', op)
    draw.rectangle([tx, ty, tx + tw, ty + th], fill=fill_c, outline=border_c, width=1)
    _draw_tracked_text(draw, (tx, ty + int((th - f_tg.size * 1.15) * 0.5)), status_txt, f_tg, fg_c,
                       align='center', box_w=tw)


def _render_evidence_node(draw: ImageDraw.ImageDraw, title_txt: str, st: dict,
                          op: float, prog: float, width: int, height: int,
                          base_h: float, body_scale: float):
    nx = int(round(float(st.get('nx', 0.525)) * width))
    ny = int(round(float(st.get('ny', 0.20)) * height))
    px = st.get('prev_x')
    py = st.get('prev_y')
    is_term = bool(st.get('is_terminal'))
    line_col = _rgba('#38A87C' if is_term else '#43C6B8', op)
    node_col = _rgba('#D85458' if is_term else '#43C6B8', op)

    if px is not None and py is not None:
        x0, y0 = int(round(float(px) * width)), int(round(float(py) * height))
        ex = int(round(x0 + (nx - x0) * prog))
        ey = int(round(y0 + (ny - y0) * prog))
        draw.line([(x0, y0), (ex, ey)], fill=line_col, width=max(2, height // 280))

    if prog >= 0.35 or px is None:
        r = max(5, int(height * 0.012))
        draw.ellipse([nx - r, ny - r, nx + r, ny + r], fill=_rgba('#081217', op),
                     outline=node_col, width=max(2, height // 280))
        tx = nx + r + int(width * 0.014)
        max_tw = min(int(float(st.get('max_text_w', 0.36)) * width), max(60, int(width * 0.965) - tx))
        f_nt = _load_font('body_bold', max(10, int(round(base_h * 0.025 * body_scale))))
        t_lines = _wrap_lines(draw, title_txt.upper(), f_nt, max_tw, max_lines=2)
        for li, ln in enumerate(t_lines):
            draw.text((tx, ny - int(f_nt.size * 0.65) + li * int(f_nt.size * 1.18)),
                      ln, font=f_nt, fill=_rgba('#F2F6F7', op))
        det = str(st.get('detail') or '').strip()
        if det:
            f_dt = _load_font('mono', max(8, int(round(base_h * 0.014))))
            d_lines = _wrap_lines(draw, det.upper(), f_dt, max_tw, max_lines=2)
            base_dy = ny - int(f_nt.size * 0.65) + len(t_lines) * int(f_nt.size * 1.18) + int(base_h * 0.004)
            for li, ln in enumerate(d_lines):
                draw.text((tx, base_dy + li * int(f_dt.size * 1.25)),
                          ln, font=f_dt, fill=_rgba('#7C9CA4', op))


def _render_evidence_photo(canvas: Image.Image, draw: ImageDraw.ImageDraw,
                           dx: int, dy: int, w: int, h: int, caption: str,
                           st: dict, op: float, base_h: float):
    fh = int(h * 0.84)
    pad = max(3, int(w * 0.03))
    photo = _photo_for(st.get('photo_path', ''), w - 2 * pad, fh - 2 * pad, bw=False)
    if photo is None:
        return
    card = Image.new('RGBA', (w, fh), _rgba('#F2F4F5', op))
    if op < 0.999:
        photo = photo.copy()
        photo.putalpha(photo.getchannel('A').point(lambda a: int(a * op)))
    card.alpha_composite(photo, (pad, pad))
    canvas.alpha_composite(card, (dx, dy))
    draw = ImageDraw.Draw(canvas)
    if caption:
        f_cp = _load_font('mono', max(7, int(round(base_h * 0.013))))
        draw.text((dx, dy + fh + int(base_h * 0.010)), caption.upper()[:28], font=f_cp, fill=_rgba('#C8D6DA', op))


def _render_turning_phase_a_portrait(canvas: Image.Image, dx: int, dy: int, w: int, h: int,
                                     st: dict, op: float, width: int, height: int):
    photo = _photo_for(st.get('photo_path', ''), w, h, bw=True)
    if photo is not None:
        # Smooth left-edge alpha ramp so the B&W portrait melts seamlessly into black on the left
        arr = np.array(photo)
        fade_cols = max(8, int(w * 0.28))
        ramp = np.ones(w, dtype=np.float32) * op
        ramp[:fade_cols] = np.linspace(0.0, 1.0, fade_cols, dtype=np.float32) * op
        arr[..., 3] = (arr[..., 3].astype(np.float32) * ramp[None, :]).astype(np.uint8)
        canvas.alpha_composite(Image.fromarray(arr, 'RGBA'), (dx, dy))
    else:
        # Subtle high-contrast monochrome architectural lines when text-only
        d = ImageDraw.Draw(canvas)
        for gx in range(dx + int(w * 0.25), width, max(32, width // 22)):
            d.line([(gx, 0), (gx, height)], fill=_rgba('#151517', op), width=1)


def _render_turning_phase_b_frame(canvas: Image.Image, draw: ImageDraw.ImageDraw,
                                  person_name: str, st: dict, op: float,
                                  width: int, height: int, base_h: float):
    bar_h = max(4, int(height * 0.016))
    red = _rgba('#C81E24', op)
    photo_path = st.get('photo_path', '')
    has_right = bool(photo_path or person_name)

    if has_right:
        div_x = int(width * 0.715)
        rw = width - div_x
        rh = height - 2 * bar_h
        photo = _photo_for(photo_path, rw, rh, bw=True)
        if photo is not None:
            if op < 0.999:
                photo = photo.copy()
                photo.putalpha(photo.getchannel('A').point(lambda a: int(a * op)))
            canvas.alpha_composite(photo, (div_x, bar_h))
        else:
            ImageDraw.Draw(canvas).rectangle([div_x, bar_h, width, height - bar_h], fill=_rgba('#121214', op))

        # Bottom dark name/role plate on right B&W portrait column
        if person_name:
            plate_h = int(height * 0.115)
            plate = Image.new('RGBA', (rw, plate_h), _rgba('#0A0A0C', op * 0.78))
            pd = ImageDraw.Draw(plate)
            f_nm = _load_font('body_bold', max(10, int(round(base_h * 0.022))))
            lbl = person_name.upper()
            role = str(st.get('person_role') or '').strip()
            if role:
                lbl = f'{lbl} · {role.upper()}'
            _draw_tracked_text(pd, (int(rw * 0.055), int(plate_h * 0.22)), lbl[:32], f_nm,
                               _rgba('#F4F5F7', op), tracking_px=f_nm.size * 0.06)
            cred = str(st.get('photo_credit') or '').strip()
            if cred:
                f_cr = _load_font('mono', max(7, int(round(base_h * 0.012))))
                pd.text((int(rw * 0.055), int(plate_h * 0.62)), cred.upper()[:38], font=f_cr, fill=_rgba('#A8ACB4', op))
            canvas.alpha_composite(plate, (div_x, height - bar_h - plate_h))

        d = ImageDraw.Draw(canvas)
        d.line([(div_x, bar_h), (div_x, height - bar_h)], fill=red, width=max(2, width // 480))
    d = ImageDraw.Draw(canvas)
    d.rectangle([0, 0, width, bar_h], fill=red)
    d.rectangle([0, height - bar_h, width, height], fill=red)


def _render_overlay_glass_card(canvas: Image.Image, dx: int, dy: int, w: int, h: int,
                               title_txt: str, st: dict, op: float,
                               base_h: float, body_scale: float):
    card = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(card)
    cd.rounded_rectangle([0, 0, w - 1, h - 1], radius=max(6, int(base_h * 0.012)),
                         fill=(9, 14, 24, int(224 * op)), outline=(52, 68, 92, int(210 * op)), width=1)
    acc = _rgba(st.get('accent_color', '#E2AC42'), op)
    bar_w = max(4, int(base_h * 0.006))
    cd.rounded_rectangle([0, 0, bar_w + 2, h - 1], radius=2, fill=acc)

    ix = bar_w + int(w * 0.045)
    iw = w - ix - int(w * 0.04)
    cy = int(h * 0.10)
    f_k = _load_font('mono', max(8, int(round(base_h * 0.016))))
    _draw_tracked_text(cd, (ix, cy), str(st.get('kicker') or '').upper(), f_k, acc, tracking_px=f_k.size * 0.12)
    cy += int(f_k.size * 1.55)

    f_t = _load_font('body_bold', max(11, int(round(base_h * 0.028 * body_scale))))
    t_lines = _wrap_lines(cd, title_txt.upper(), f_t, iw, max_lines=2)
    for ln in t_lines:
        cd.text((ix, cy), ln, font=f_t, fill=_rgba('#F5F7FA', op))
        cy += int(f_t.size * 1.22)
    cy += int(h * 0.04)

    f_b = _load_font('body', max(9, int(round(base_h * 0.020 * body_scale))))
    for b_txt in (st.get('bullets') or [])[:3]:
        if cy + f_b.size > h - 6:
            break
        b_lines = _wrap_lines(cd, '• ' + str(b_txt), f_b, iw, max_lines=1)
        if b_lines:
            cd.text((ix, cy), b_lines[0], font=f_b, fill=_rgba('#C8D2E2', op))
            cy += int(f_b.size * 1.38)
    canvas.alpha_composite(card, (dx, dy))


# ---------------------------------------------------- sequence batch & encode

def render_sequence_frames(sequence: Sequence, design: dict, fps: Fraction,
                           width: int, height: int, out_dir: Path,
                           progress=None, cancel_event=None) -> int:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    fps_f = float(fps)
    total = max(1, int(round(float(sequence.duration_s) * fps_f)))
    for i in range(total):
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError('Motion graphics render superseded by newer edit.')
        t = i / fps_f
        frame = render_frame(sequence, t, width, height, design)
        frame.save(out_dir / f'{i:06d}.png', format='PNG', compress_level=1)
        if progress and (i % 10 == 0 or i == total - 1):
            progress(i + 1, total)
    return total


def encode_sequence_video(frames_dir: Path, fps: Fraction, out_path: Path, total_frames: int) -> Path:
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ff, '-hide_banner', '-loglevel', 'error', '-y',
        '-framerate', str(fps),
        '-i', str(Path(frames_dir) / '%06d.png'),
        '-c:v', 'ffv1', '-pix_fmt', 'yuva420p',
        '-frames:v', str(total_frames),
        str(out_path),
    ]
    from reference_guard import guard_ffmpeg_outputs
    guard_ffmpeg_outputs(cmd)          # never write into the locked collection
    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                         timeout=max(120, total_frames // 6))
    if res.returncode != 0:
        err = res.stderr.decode(errors='replace')[-400:]
        raise ValueError(f'Motion graphics encode failed: {err}')
    return out_path


# --------------------------------------------------------------------- cache

def sequence_signature(sequence: Sequence, design: dict, fps: Fraction,
                       width: int, height: int, sfx_tag: str = '') -> str:
    payload = {
        'v': 16,
        'engine': 'storyroom-kit',
        'template': sequence.template_id,
        'duration_s': round(sequence.duration_s, 4),
        'meta': sequence.meta,
        'design': design or {},
        'fps': str(fps),
        'w': int(width),
        'h': int(height),
        'sfx': sfx_tag,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode('utf-8')).hexdigest()[:20]


def cache_path(root: Path, signature: str) -> Path:
    return Path(root) / '.cache' / CACHE_DIR_NAME / f'{signature}.mkv'


def build_asset(root: Path, sequence: Sequence, design: dict, fps: Fraction,
                width: int, height: int, force: bool = False,
                progress=None, cancel_event=None) -> Path:
    sig = sequence_signature(sequence, design, fps, width, height)
    target = cache_path(root, sig)
    if not force and target.is_file() and target.stat().st_size > 0:
        if progress:
            progress(1, 1)
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(f'.{os.getpid()}.tmp.mkv')
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    fps_f = float(fps)
    total = max(1, int(round(float(sequence.duration_s) * fps_f)))
    cmd = [
        ff, '-hide_banner', '-loglevel', 'error', '-y', '-nostdin',
        '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{int(width)}x{int(height)}',
        '-r', str(fps), '-i', '-',
        '-c:v', 'ffv1', '-pix_fmt', 'yuva420p',
        '-frames:v', str(total),
        str(temporary),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        for i in range(total):
            if cancel_event is not None and cancel_event.is_set():
                proc.kill()
                raise RuntimeError('Motion graphics render superseded by newer edit.')
            frame = render_frame(sequence, i / fps_f, width, height, design)
            proc.stdin.write(frame.tobytes())
            if progress and (i % 12 == 0 or i == total - 1):
                progress(i + 1, total)
        proc.stdin.close()
        stderr_out = proc.stderr.read()
        if proc.wait(timeout=max(120, total // 4)) != 0:
            raise ValueError(f"Motion graphics encode failed: {stderr_out.decode(errors='replace')[-400:]}")
        temporary.replace(target)
    finally:
        imm_bundle = getattr(sequence, '_cached_immersive_bundle', None)
        if imm_bundle is not None and imm_bundle[3] is not None:
            imm_bundle[3].close()
            sequence._cached_immersive_bundle = None
        if proc.stdin and not proc.stdin.closed:
            proc.stdin.close()
        if proc.stderr and not proc.stderr.closed:
            proc.stderr.close()
        if proc.poll() is None:
            proc.kill()
        temporary.unlink(missing_ok=True)
    return target


# ---------------------------------------------------- spec -> Sequence bridge

def active_sequences(project: dict) -> list[dict]:
    mg = project.get('motion_graphics') or {}
    if not mg.get('enabled'):
        return []
    cats = mg.get('categories') or {}
    from motion_compositions import canonical_template
    out = []
    for s in (mg.get('sequences') or []):
        if not isinstance(s, dict):
            continue
        if s.get('enabled') is False or s.get('status') == 'skipped':
            continue
        canon = canonical_template(str(s.get('template') or ''))
        if cats.get(canon, True) is False:
            continue
        out.append(s)
    return out


def hidden_caption_spans(project: dict, root: Path | None = None) -> list[tuple[float, float]]:
    """Timeline `(start_s, end_s)` spans where active graphics suppress burned-in captions (`STORYROOM.md`)."""
    seqs = active_sequences(project)
    if not seqs:
        return []
    import kit_bridge as KB
    refreshed = KB.refresh_sequence_handoffs(seqs, project, root, fps=24)
    spans = []
    for s in refreshed:
        if s.get('hide_captions', True) is False:
            continue
        st = float(s.get('start_s', 0.0))
        en = float(s.get('end_s', st))
        if en > st + 0.05:
            spans.append((st, en))
    return spans


def build_spec_sequence(spec: dict, project: dict | None = None, root: Path | None = None, fps: float = 24.0) -> Sequence:
    from motion_compositions import build_sequence_with_layout, canonical_template
    from motion_placement import resolve_visual_assets
    import kit_bridge as KB

    kit = KB.load_kit()
    fps_i = KB.snap_fps(fps)
    canon = canonical_template(str(spec.get('template') or 'investigative_findings'))
    content = dict(spec.get('content') or {})
    placement = str(spec.get('placement') or 'full_screen')
    anchor = str(spec.get('anchor') or (spec.get('composition') or {}).get('anchor') or 'lower-left')
    layout = (spec.get('composition') or {}).get('layout')

    spec_for_kit = copy.deepcopy(spec)
    spec_for_kit['template'] = canon

    if project is not None and root is not None:
        explicit_ref = spec.get('asset_ref') or spec.get('asset_id') or content.get('asset_ref') or content.get('asset_id')
        resolved = resolve_visual_assets(
            canon, str(spec.get('source_text') or ''), content, project, Path(root),
            explicit_asset_ref=str(explicit_ref) if explicit_ref else None,
        )
        if resolved.get('photo_path') and not content.get('photo_path'):
            content['photo_path'] = resolved['photo_path']
            content['photo_credit'] = content.get('photo_credit') or resolved.get('photo_credit', '')
        if explicit_ref == 'none':
            content['photo_path'] = ''
        if resolved.get('person_name') and not content.get('person_name'):
            content['person_name'] = resolved['person_name']
        if resolved.get('person_role') and not content.get('person_role'):
            content['person_role'] = resolved['person_role']

    kit_item, g_obj, cues_list, kit_files, kit_folder = KB.build_kit_graphic_and_cues(spec_for_kit, project, Path(root) if root else None, fps=fps_i)
    # If resolve_visual_assets found a verified photo for a slot not yet filled in kit_files, supply it cleanly
    if not kit_files and not kit_folder and content.get('photo_path') and Path(str(content['photo_path'])).is_file():
        slots = kit_item.get('slots') or []
        if slots:
            sl_key = slots[0]['key']
            kit_item.setdefault('photos', {})[sl_key] = {
                'file': str(Path(str(content['photo_path'])).resolve()),
                'credit': str(content.get('photo_credit') or ''),
                'month': '',
            }
            kit_files = kit.P.files_for(kit_item, Path(root) if root else Path.cwd())
            g_obj = kit.G.build(kit_item, files=kit_files, folder=None)
            cues_list = kit.G.cues(kit_item, g_obj)

    duration_s = max(0.5, kit.G.frames_of(kit_item) / float(fps_i))
    seq = build_sequence_with_layout(canon, content, duration_s, layout=layout,
                                     placement=placement, anchor=anchor)
    seq.duration_s = duration_s
    seq.meta['engine'] = 'storyroom-kit'
    seq.meta['kit_fps'] = fps_i
    seq.meta['kit_item'] = kit_item
    seq.meta['kit_files'] = kit_files
    seq.meta['kit_folder'] = kit_folder
    seq.meta['kit_cues'] = cues_list
    seq.meta['transparent'] = bool(kit.G.see_through(kit_item))
    seq._cached_kit_graphic = (fps_i, g_obj)
    import motion_immersive as MI
    if MI.has_active_adjustments(spec_for_kit.get('immersive')):
        imm_state = MI.resolve_immersive_state(spec_for_kit, index=int(spec_for_kit.get('_seq_index') or 0))
        seq.meta['immersive_state'] = imm_state
        seq.meta['transparent'] = False
        seq._seq_spec_ref = copy.deepcopy(spec_for_kit)
        seq._project_ref = project
        seq._root_ref = Path(root) if root else None
    return seq


# ---------------------------------------------------- final-render compositor

def render_filters(project: dict, root: Path, width: int, height: int, rate: str, work: Path,
                   first_input: int, between=None, cache: dict | None = None,
                   input_label: str = 'base'):
    """FFmpeg inputs and filter steps compositing active `storyroom-kit` graphics onto [input_label] -> [mg]."""
    import kit_bridge as KB
    store = cache if cache is not None else {}
    fps = Fraction(str(rate))
    fps_kit = KB.snap_fps(float(fps))
    if 'refreshed_seqs' not in store:
        raw_seqs = active_sequences(project)
        store['refreshed_seqs'] = KB.refresh_sequence_handoffs(raw_seqs, project, root, fps=fps_kit) if raw_seqs else []
    seqs = store['refreshed_seqs']
    if not seqs:
        return [], [], 0

    f0, f1 = between or (0, 4 * 3600 * fps)
    mg = project.get('motion_graphics') or {}
    base_design = mg.get('design') or {}
    inputs, steps, label, n = [], [], input_label, 0
    assets = store.setdefault('assets', {})

    for seq_spec in seqs:
        try:
            start_s = float(seq_spec['start_s'])
            end_s = float(seq_spec['end_s'])
            duration = end_s - start_s
        except (KeyError, TypeError, ValueError):
            continue
        if duration <= 0.05 or not (start_s * fps < f1 and end_s * fps > f0):
            continue
        sequence = build_spec_sequence(seq_spec, project, root, fps=float(fps))
        seq_design = {
            **base_design,
            **(seq_spec.get('design') or {}),
            'offset_x': seq_spec.get('offset_x', 0.0),
            'offset_y': seq_spec.get('offset_y', 0.0),
            'box_scale': seq_spec.get('scale', 1.0),
        }
        sig_key = sequence_signature(sequence, seq_design, fps, width, height)
        if sig_key not in assets:
            target = cache_path(root, sig_key)
            if not target.is_file():
                build_asset(root, sequence, seq_design, fps, width, height)
            assets[sig_key] = target
        video = assets[sig_key]
        if not video.is_file():
            continue
        index = first_input + inputs.count('-i')
        inputs += ['-i', str(video)]
        # Fades (0.2 s in, 0.3 s out, and cut_fade) are already drawn into the RGBA alpha by storyroom-kit!
        pts_shift = f'setpts=PTS-STARTPTS+{start_s:.6f}/TB'
        steps.append(f'[{index}:v]setpts=PTS-STARTPTS,{pts_shift},format=yuva420p[mgv{n}]')
        enable = f'between(t,{start_s:.6f},{end_s:.6f})'
        out = f'mg{n}'
        steps.append(f"[{label}][mgv{n}]overlay=eof_action=pass:format=yuv420:enable='{enable}'[{out}]")
        label = out
        n += 1

    if not steps:
        return [], [], 0
    steps[-1] = steps[-1][:steps[-1].rindex('[')] + '[mg]'
    return inputs, steps, n


# -------------------------------------------------------------- fast previews

def preview_video(sequence: Sequence, design: dict, fps: Fraction,
                  width: int, height: int, out_path: Path,
                  seq_spec: dict | None = None, global_sfx: dict | None = None,
                  cancel_event=None, project: dict | None = None, root: Path | None = None,
                  for_monitor: bool = False) -> Path:
    """Render a fast standalone MP4/WebM preview WITH synchronised `storyroom-kit` `sfxlib` audio!"""
    from reference_guard import assert_writable
    out_path = assert_writable(out_path)     # never write into the locked collection
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='mg-preview-', dir=out_path.parent))
    try:
        is_webm = out_path.suffix.lower() == '.webm'
        fps_f = float(fps)
        total = max(1, int(round(float(sequence.duration_s) * fps_f)))
        dur_s = total / fps_f

        # Synthesize synchronised `storyroom-kit` sfxlib cues (+ narration slice if project has voiceover!)
        from motion_sfx import decode_audio_slice_mono, render_sequence_sfx_array, write_wav_s16
        vo_mono = None
        if project is not None and root is not None and isinstance(seq_spec, dict):
            vo_rel = (project.get('voiceover') or {}).get('path')
            vo_file = (Path(root) / vo_rel) if vo_rel else None
            if vo_file and vo_file.is_file():
                narr_start = float((seq_spec.get('kit_item') or {}).get('narration_start', seq_spec.get('start_s', 0.0)))
                vo_mono = decode_audio_slice_mono(vo_file, max(0.0, narr_start), dur_s)

        sfx_arr = render_sequence_sfx_array(
            sequence, seq_spec, global_sfx,
            speech_mono=vo_mono, project=project, root=root, fps=fps_f,
        )
        if vo_mono is not None and len(vo_mono) > 0 and not is_webm and not for_monitor:
            n_min = min(len(sfx_arr), len(vo_mono))
            mixed = sfx_arr.copy()
            mixed[:n_min, 0] += vo_mono[:n_min] * 0.85
            mixed[:n_min, 1] += vo_mono[:n_min] * 0.85
            peak = float(np.max(np.abs(mixed))) if mixed.size else 0.0
            if peak > 0.92:
                mixed = (mixed * (0.92 / peak)).astype(np.float32)
            sfx_arr = mixed

        sfx_wav = tmp / 'sfx.wav'
        write_wav_s16(sfx_wav, sfx_arr)

        backdrop = None
        if sequence.meta.get('transparent') and not is_webm:
            backdrop = Image.new('RGBA', (width, height), (18, 22, 30, 255))
            bd = ImageDraw.Draw(backdrop)
            for gx in range(0, width, max(32, width // 16)):
                bd.line([(gx, 0), (gx, height)], fill=(28, 34, 46, 255), width=1)

        is_portrait_preview = bool(
            not for_monitor
            and not is_webm
            and project is not None
            and project.get('format') == 'portrait'
        )
        portrait_blur_on = bool((project or {}).get('portrait_blur', True))
        enc_w = 360 if is_portrait_preview else int(width)
        enc_h = 640 if is_portrait_preview else int(height)
        stage_w = 360 if is_portrait_preview else int(width)
        stage_h = 202 if is_portrait_preview else int(height)

        ff = imageio_ffmpeg.get_ffmpeg_exe()
        if is_webm:
            cmd = [
                ff, '-hide_banner', '-loglevel', 'error', '-y', '-nostdin',
                '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{enc_w}x{enc_h}',
                '-r', str(fps), '-i', '-',
                '-i', str(sfx_wav),
                '-c:v', 'libvpx-vp9', '-deadline', 'realtime', '-cpu-used', '6', '-row-mt', '1',
                '-pix_fmt', 'yuva420p', '-auto-alt-ref', '0', '-threads', '2',
                '-c:a', 'libopus', '-b:a', '128k', '-shortest',
                str(out_path),
            ]
        else:
            cmd = [
                ff, '-hide_banner', '-loglevel', 'error', '-y', '-nostdin',
                '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{enc_w}x{enc_h}',
                '-r', str(fps), '-i', '-',
                '-i', str(sfx_wav),
                '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '18',
                '-pix_fmt', 'yuv420p',
                '-c:a', 'aac', '-b:a', '160k', '-shortest',
                '-movflags', '+faststart',
                str(out_path),
            ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        is_imm = isinstance((sequence.meta or {}).get('immersive_state'), dict)
        use_kit_fast_scale = bool(not is_imm and (sequence.meta or {}).get('kit_item') and (stage_w, stage_h) != (1920, 1080))
        try:
            for i in range(total):
                if cancel_event is not None and cancel_event.is_set():
                    proc.kill()
                    raise RuntimeError('Preview superseded.')
                if use_kit_fast_scale:
                    fg = render_frame(sequence, i / fps_f, 1920, 1080, design).resize((stage_w, stage_h), Image.BILINEAR)
                elif is_portrait_preview:
                    # Render at crisp 640x360 then scale cleanly into 360x202 centred inside 360x640
                    fg640 = render_frame(sequence, i / fps_f, 640, 360, design)
                    fg = fg640.resize((stage_w, stage_h), Image.BILINEAR)
                else:
                    fg = render_frame(sequence, i / fps_f, stage_w, stage_h, design)

                if is_portrait_preview:
                    if portrait_blur_on:
                        import motion_immersive as MI
                        pbg = ImageOps.fit(fg.convert('RGB'), (enc_w, enc_h), method=Image.Resampling.BILINEAR)
                        pbg = MI.apply_scene_blended_background(pbg, enc_w, enc_h, 74, 28).convert('RGBA')
                    else:
                        pbg = Image.new('RGBA', (enc_w, enc_h), (0, 0, 0, 255))
                    pbg.alpha_composite(fg, (0, (enc_h - stage_h) // 2))
                    proc.stdin.write(pbg.tobytes())
                elif is_webm:
                    proc.stdin.write(fg.tobytes())
                elif backdrop is not None:
                    comp = backdrop.copy()
                    comp.alpha_composite(fg, (0, 0))
                    proc.stdin.write(comp.tobytes())
                else:
                    bg = Image.new('RGBA', (enc_w, enc_h), (0, 0, 0, 255))
                    bg.alpha_composite(fg, (0, 0))
                    proc.stdin.write(bg.tobytes())
            proc.stdin.close()
            err = proc.stderr.read()
            if proc.wait(timeout=max(120, total // 4)) != 0:
                raise RuntimeError(f"Preview FFmpeg failed: {err.decode(errors='replace')[-300:]}")
        finally:
            imm_bundle = getattr(sequence, '_cached_immersive_bundle', None)
            if imm_bundle is not None and imm_bundle[3] is not None:
                imm_bundle[3].close()
                sequence._cached_immersive_bundle = None
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
            if proc.stderr and not proc.stderr.closed:
                proc.stderr.close()
            if proc.poll() is None:
                proc.kill()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out_path
