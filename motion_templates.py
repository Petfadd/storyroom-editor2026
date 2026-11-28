"""Deterministic Animation Primitives, Easing Curves & Layer Model for Storyroom.

Defines resolution-independent `Element` and `Sequence` structures used identically
by fast low-resolution editor previews and full-resolution (1080p / 2K / 4K) exports.
"""
from __future__ import annotations

import math


# --------------------------------------------------------------------- easing

def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_out_quart(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 4


def ease_out_quint(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 5


def ease_in_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 4.0 * t * t * t if t < 0.5 else 1.0 - (-2.0 * t + 2.0) ** 3 / 2.0


def ease_out_back(t: float, overshoot: float = 1.35) -> float:
    t = max(0.0, min(1.0, t))
    c3 = overshoot + 1.0
    return 1.0 + c3 * ((t - 1.0) ** 3) + overshoot * ((t - 1.0) ** 2)


# ------------------------------------------------------------------ geometry

def rel(x: float, y: float, w: float, h: float) -> dict:
    return {'x': float(x), 'y': float(y), 'w': float(w), 'h': float(h)}


# ---------------------------------------------------------------- animations

def _default_state() -> dict:
    return {
        'opacity': 1.0,
        'translate_x': 0.0,
        'translate_y': 0.0,
        'scale': 1.0,
        'clip_right': 0.0,
        'clip_bottom': 0.0,
        'progress': 1.0,
    }


def anim_none(_p: float) -> dict:
    return _default_state()


def anim_mask_wipe(p: float) -> dict:
    s = _default_state()
    s['opacity'] = min(1.0, p * 4.0)
    s['clip_right'] = 1.0 - ease_out_quart(p)
    s['progress'] = ease_out_quart(p)
    return s


def anim_line_draw(p: float) -> dict:
    s = _default_state()
    e = ease_in_out_cubic(p)
    s['opacity'] = min(1.0, p * 5.0)
    s['clip_right'] = 1.0 - e
    s['progress'] = e
    return s


def anim_timeline_grow(p: float) -> dict:
    s = _default_state()
    e = ease_out_cubic(p)
    s['opacity'] = min(1.0, p * 4.0)
    s['clip_bottom'] = 1.0 - e
    s['progress'] = e
    return s


def anim_fade(p: float) -> dict:
    s = _default_state()
    s['opacity'] = ease_out_cubic(p)
    s['progress'] = p
    return s


def anim_slide_in(p: float, direction: str = 'left') -> dict:
    s = _default_state()
    s['opacity'] = min(1.0, ease_out_cubic(p * 1.3))
    amt = (1.0 - ease_out_quint(p)) * 0.18
    if direction == 'left':
        s['translate_x'] = -amt
    elif direction == 'right':
        s['translate_x'] = amt
    elif direction == 'up':
        s['translate_y'] = amt
    elif direction == 'down':
        s['translate_y'] = -amt
    s['progress'] = ease_out_quint(p)
    return s


def anim_rise(p: float) -> dict:
    s = _default_state()
    s['opacity'] = ease_out_cubic(p)
    s['translate_y'] = (1.0 - ease_out_quart(p)) * 0.24
    s['progress'] = ease_out_quart(p)
    return s


def anim_scale_in(p: float) -> dict:
    s = _default_state()
    s['opacity'] = min(1.0, p * 2.5)
    s['scale'] = max(0.5, 0.82 + 0.18 * ease_out_back(p, 1.25))
    s['progress'] = p
    return s


def anim_stamp_slam(p: float) -> dict:
    """Authoritative legal stamp impact: drops from larger scale into crisp paper contact."""
    s = _default_state()
    if p < 0.72:
        q = p / 0.72
        e = ease_out_quart(q)
        s['opacity'] = min(1.0, q * 2.2)
        s['scale'] = 1.55 - 0.58 * e
        s['translate_y'] = -(1.0 - e) * 0.16
    else:
        q = (p - 0.72) / 0.28
        s['opacity'] = 1.0
        s['scale'] = 0.97 + 0.03 * ease_out_cubic(q)
    s['progress'] = p
    return s


def anim_typewriter(p: float) -> dict:
    s = _default_state()
    s['opacity'] = 1.0
    s['progress'] = max(0.0, min(1.0, p))
    return s


def anim_divider_expand(p: float) -> dict:
    s = _default_state()
    e = ease_out_quart(p)
    s['scale'] = e
    s['clip_right'] = 1.0 - e
    s['opacity'] = min(1.0, p * 3.5)
    s['progress'] = e
    return s


ANIMATIONS = {
    'none': anim_none,
    'mask_wipe': anim_mask_wipe,
    'line_draw': anim_line_draw,
    'timeline_grow': anim_timeline_grow,
    'fade': anim_fade,
    'slide_left': lambda p: anim_slide_in(p, 'left'),
    'slide_right': lambda p: anim_slide_in(p, 'right'),
    'slide_up': lambda p: anim_slide_in(p, 'up'),
    'slide_down': lambda p: anim_slide_in(p, 'down'),
    'rise': anim_rise,
    'scale_in': anim_scale_in,
    'stamp_slam': anim_stamp_slam,
    'typewriter': anim_typewriter,
    'divider_expand': anim_divider_expand,
}


def resolve_animation(name: str, p: float) -> dict:
    fn = ANIMATIONS.get(name, anim_none)
    return fn(p)


# ------------------------------------------------------------------- elements

class Element:
    """One independently timed, dynamically editable visual layer."""

    __slots__ = (
        'kind', 'geom', 'text', 'lines', 'style',
        't_in', 't_out', 'anim_in', 'anim_out',
        'anim_in_dur', 'anim_out_dur',
    )

    def __init__(self, kind: str, geom: dict, text: str = '', lines=None, style: dict | None = None,
                 t_in: float = 0.0, t_out: float | None = None,
                 anim_in: str = 'mask_wipe', anim_out: str | None = None,
                 anim_in_dur: float = 0.42, anim_out_dur: float = 0.25):
        self.kind = kind
        self.geom = geom
        self.text = text
        self.lines = lines
        self.style = style or {}
        self.t_in = float(t_in)
        self.t_out = float(t_out) if t_out is not None else None
        self.anim_in = anim_in
        self.anim_out = anim_out
        self.anim_in_dur = max(0.01, float(anim_in_dur))
        self.anim_out_dur = max(0.01, float(anim_out_dur))

    def state_at(self, t: float) -> dict:
        if t < self.t_in - 1e-6:
            return {'opacity': 0.0, 'translate_x': 0.0, 'translate_y': 0.0,
                    'scale': 1.0, 'clip_right': 1.0, 'clip_bottom': 1.0, 'progress': 0.0}
        if self.t_out is not None and t >= self.t_out:
            if not self.anim_out:
                return {'opacity': 0.0, 'translate_x': 0.0, 'translate_y': 0.0,
                        'scale': 1.0, 'clip_right': 1.0, 'clip_bottom': 1.0, 'progress': 1.0}
            if t >= self.t_out + self.anim_out_dur:
                return {'opacity': 0.0, 'translate_x': 0.0, 'translate_y': 0.0,
                        'scale': 1.0, 'clip_right': 1.0, 'clip_bottom': 1.0, 'progress': 1.0}
            p_out = min(1.0, (t - self.t_out) / self.anim_out_dur)
            s = _default_state()
            s['opacity'] = max(0.0, 1.0 - ease_out_cubic(p_out))
            return s
        p = min(1.0, max(0.0, (t - self.t_in) / self.anim_in_dur))
        return resolve_animation(self.anim_in, p)


class Sequence:
    """Complete data-driven composition for one motion graphics instance."""

    def __init__(self, template_id: str, duration_s: float, title: str = '',
                 elements: list[Element] | None = None, meta: dict | None = None):
        self.template_id = template_id
        self.duration_s = max(0.1, float(duration_s))
        self.title = title
        self.elements = list(elements or [])
        self.meta = meta or {}

    def states_at(self, t: float) -> list[tuple[Element, dict]]:
        return [(el, el.state_at(t)) for el in self.elements]


def build_sequence(template_id: str, content: dict, duration_s: float, layout: str | None = None) -> Sequence:
    from motion_compositions import build_sequence_with_layout
    return build_sequence_with_layout(template_id, content, duration_s, layout=layout)
