"""Non-Destructive Individual Adjustment Layer for the Original 11 `storyroom-kit` Motion Graphics.

CRITICAL DESIGN INVARIANT:
- Never replaces, redesigns, or alters the composition, layout, typography, icons,
  animations, transitions, SFX, or narration sync of the 11 authoritative
  `storyroom-kit` (`truecrime` + `truecrime_ext`) templates.
- When a motion graphic has no manual adjustments (`has_active_adjustments(raw) is False`),
  `motion_render.py` executes `kit.G.build()` + `kit.G.frame()` directly with zero hooks.
- Manual adjustments apply strictly as isolated, per-instance overrides over the
  authoritative `storyroom-kit` graphic:
  1. `background_treatment`: `'default'` (original template bg) | `'scene_blended'` | `'pure_black'`
  2. `background_blur`: `0..100` (blurs ONLY the live background scene; foreground stays 100% sharp)
  3. `background_opacity`: `0..100` (dims ONLY the live background scene over `#000000`)
  4. `show_media_box`: `bool` (uses `storyroom-kit`'s native photo/no-photo layout where supported)
  5. `media_position`: `'left'` | `'right'` (uses `storyroom-kit`'s native `mirror` trait where supported)
  6. Independent text colours: `heading_color`, `accent_color`, `body_color`, `secondary_color`
"""
from __future__ import annotations

import copy
from functools import lru_cache
import subprocess
import threading
from pathlib import Path
from typing import Callable

import imageio_ffmpeg
from PIL import Image, ImageFilter

# Template key -> (collection, category)
TEMPLATE_TO_KIT: dict[str, tuple[str, str]] = {
    'investigative_findings': ('truecrime', 'findings'),
    'chronological_timeline': ('truecrime', 'timeline'),
    'conflicting_accounts': ('truecrime', 'contradiction'),
    'legal_proceedings': ('truecrime', 'legal'),
    'evidence_analysis': ('truecrime', 'digital'),
    'case_turning_point': ('truecrime', 'turning'),
    'person_dossier': ('truecrime_ext', 'dossier'),
    'audio_transcript': ('truecrime_ext', 'transcript'),
    'message_thread': ('truecrime_ext', 'messages'),
    'location_distance': ('truecrime_ext', 'location'),
    'financial_trail': ('truecrime_ext', 'financial'),
}

# Categories whose authoritative original `storyroom-kit` design includes a picture/photo slot
MEDIA_BOX_TEMPLATES = frozenset({
    'investigative_findings',
    'legal_proceedings',
    'evidence_analysis',
    'case_turning_point',
    'person_dossier',
})

# Categories whose authoritative original `storyroom-kit` design natively supports `mirror` (Left/Right)
# Value = whether `mirror=False` places the primary media/focus on `'left'` or `'right'`.
MIRROR_DEFAULT_SIDE: dict[str, str] = {
    'investigative_findings': 'left',
    'legal_proceedings': 'left',
    'case_turning_point': 'right',   # TurningGraphic default (mirror=False) places portrait on Right, mirror=True on Left
    'person_dossier': 'left',
    'message_thread': 'left',
}

_TEXT_HOOK_LOCK = threading.Lock()
_TEXT_HOOK_INSTALLED = False
_THREAD_COLOR_CTX = threading.local()


def normalize_hex_color(val) -> str | None:
    """Validate and normalize `#RGB` / `#RRGGBB` -> `#RRGGBB`, or return `None`."""
    s = str(val or '').strip()
    if not s:
        return None
    if not s.startswith('#'):
        s = '#' + s
    if len(s) == 4:
        try:
            int(s[1:], 16)
            return ('#' + ''.join(ch * 2 for ch in s[1:])).upper()
        except ValueError:
            return None
    if len(s) == 7:
        try:
            int(s[1:], 16)
            return s.upper()
        except ValueError:
            return None
    return None


def supports_left_right_positioning(tpl_key: str | None) -> bool:
    from motion_compositions import canonical_template
    canon = canonical_template(str(tpl_key or 'investigative_findings'))
    return canon in MIRROR_DEFAULT_SIDE


def supports_media_box_toggle(tpl_key: str | None) -> bool:
    from motion_compositions import canonical_template
    canon = canonical_template(str(tpl_key or 'investigative_findings'))
    return canon in MEDIA_BOX_TEMPLATES


def _norm_hex(val, fallback: str) -> str:
    n = normalize_hex_color(val)
    return n if n else fallback.upper()


def _hex_rgb(hx: str) -> tuple[int, int, int]:
    s = _norm_hex(hx, '#FFFFFF')
    return (int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16))


@lru_cache(maxsize=32)
def default_colors_for_template(tpl_key: str) -> dict[str, str]:
    """Return the exact original `storyroom-kit` Theme colours for `tpl_key`."""
    try:
        import kit_bridge as KB
        kit = KB.load_kit()
        col_k, cat_k = TEMPLATE_TO_KIT.get(tpl_key, ('truecrime', 'findings'))
        cat = kit.G.registry()[col_k].categories[cat_k]
        th = cat.theme
        ink = _norm_hex(getattr(th, 'ink', '#F4F1EA'), '#F4F1EA')
        acc = _norm_hex(getattr(th, 'accent', '#F2B33D'), '#F2B33D')
        mut = _norm_hex(getattr(th, 'muted', '#8E9AB3'), '#8E9AB3')
        return {
            'heading_color': ink,
            'accent_color': acc,
            'body_color': ink,
            'secondary_color': mut,
        }
    except Exception:
        return {
            'heading_color': '#F4F1EA',
            'accent_color': '#F2B33D',
            'body_color': '#F4F1EA',
            'secondary_color': '#8E9AB3',
        }


def category_capabilities(tpl_key: str, kit_item: dict | None = None) -> dict:
    """Authoritative compatibility matrix for the Individual Motion Inspector."""
    from motion_compositions import canonical_template
    tpl_key = canonical_template(str(tpl_key or 'investigative_findings'))
    supports_media = tpl_key in MEDIA_BOX_TEMPLATES
    supports_pos = tpl_key in MIRROR_DEFAULT_SIDE
    base_side = MIRROR_DEFAULT_SIDE.get(tpl_key, 'left')
    mirrored_in_item = bool((((kit_item or {}).get('style') or {}).get('type') or {}).get('mirror'))
    if supports_pos and mirrored_in_item:
        default_pos = 'right' if base_side == 'left' else 'left'
    else:
        default_pos = base_side
    return {
        'supports_media_box': supports_media,
        'supports_media_position': supports_pos,
        'default_media_position': default_pos,
        'default_colors': default_colors_for_template(tpl_key),
    }


def has_active_adjustments(raw: dict | None) -> bool:
    """True ONLY when the producer has explicitly overridden at least one inspector property."""
    if not isinstance(raw, dict) or not raw:
        return False
    bg = str(raw.get('background_treatment') or 'default').strip().lower()
    if bg in ('scene_blended', 'pure_black'):
        return True
    for k in (
        'background_blur',
        'background_opacity',
        'show_media_box',
        'media_position',
        'media_box_side',
        'heading_color',
        'accent_color',
        'body_color',
        'text_color',
        'secondary_color',
    ):
        if k in raw and raw[k] is not None and raw[k] != '':
            return True
    return False


def resolve_immersive_settings(raw: dict | None, tpl_key: str = 'investigative_findings', kit_item: dict | None = None) -> dict:
    """Resolve effective inspector state for UI display and non-destructive rendering."""
    from motion_compositions import canonical_template
    tpl_key = canonical_template(str(tpl_key or 'investigative_findings'))
    r = raw if isinstance(raw, dict) else {}
    caps = category_capabilities(tpl_key, kit_item)
    defs = caps['default_colors']

    bg_raw = str(r.get('background_treatment') or 'default').strip().lower()
    if bg_raw not in ('default', 'scene_blended', 'pure_black'):
        bg_raw = 'default'

    try:
        blur_pct = max(0, min(100, int(round(float(r.get('background_blur', 55))))))
    except (TypeError, ValueError):
        blur_pct = 55

    try:
        op_pct = max(0, min(100, int(round(float(r.get('background_opacity', 34))))))
    except (TypeError, ValueError):
        op_pct = 34

    show_media = bool(r.get('show_media_box', True)) if caps['supports_media_box'] else False

    pos_raw = str(r.get('media_position') or r.get('media_box_side') or caps['default_media_position']).strip().lower()
    if pos_raw not in ('left', 'right'):
        pos_raw = caps['default_media_position']

    return {
        'active': has_active_adjustments(r),
        'enabled': has_active_adjustments(r),
        'background_treatment': bg_raw,
        'background_blur': blur_pct,
        'background_opacity': op_pct,
        'show_media_box': show_media,
        'media_position': pos_raw,
        'media_box_side': pos_raw,
        'supports_left_right': bool(caps['supports_media_position']),
        'supports_media_box': bool(caps['supports_media_box']),
        'heading_color': _norm_hex(r.get('heading_color'), defs['heading_color']),
        'accent_color': _norm_hex(r.get('accent_color'), defs['accent_color']),
        'body_color': _norm_hex(r.get('body_color') or r.get('text_color'), defs['body_color']),
        'secondary_color': _norm_hex(r.get('secondary_color'), defs['secondary_color']),
        'text_color': _norm_hex(r.get('body_color') or r.get('text_color'), defs['body_color']),
        'capabilities': caps,
    }


def resolve_immersive_state(spec_or_raw: dict | None, index: int = 0) -> dict:
    """Resolve effective non-destructive inspector state for a sequence spec or raw dict."""
    from motion_compositions import canonical_template
    if isinstance(spec_or_raw, dict) and ('template' in spec_or_raw or 'immersive' in spec_or_raw or 'kit_item' in spec_or_raw):
        tpl = canonical_template(str(spec_or_raw.get('template') or 'investigative_findings'))
        raw = spec_or_raw.get('immersive') if isinstance(spec_or_raw.get('immersive'), dict) else {}
        kit_item = spec_or_raw.get('kit_item') if isinstance(spec_or_raw.get('kit_item'), dict) else None
        return resolve_immersive_settings(raw, tpl_key=tpl, kit_item=kit_item)
    return resolve_immersive_settings(spec_or_raw if isinstance(spec_or_raw, dict) else {})


# ==============================================================================
# SCENE-BLENDED / PURE-BLACK BACKGROUND HELPERS
# ==============================================================================

def extract_timeline_bg_frame(
    project: dict | None,
    root: Path | None,
    timeline_t_s: float,
    width: int,
    height: int,
    cache_dir: Path | None = None,
) -> Image.Image | None:
    """Decode one crisp RGB frame from the underlying documentary timeline shot at `timeline_t_s`."""
    if not project or not root:
        return None
    root = Path(root)
    scenes = project.get('scenes') or []
    assets = {a.get('id'): a for a in (project.get('assets') or []) if isinstance(a, dict) and a.get('id')}
    if not scenes or not assets:
        return None

    chosen_sc = None
    for sc in scenes:
        pr = sc.get('plan_row') or {}
        if pr.get('timeline_in_ms') is not None and pr.get('timeline_out_ms') is not None:
            t0 = float(pr['timeline_in_ms']) / 1000.0
            t1 = float(pr['timeline_out_ms']) / 1000.0
        else:
            t0 = float(sc.get('frame_in', 0)) / 30.0
            t1 = float(sc.get('frame_out', 0)) / 30.0
        if t0 <= timeline_t_s <= t1:
            chosen_sc = sc
            break
    if chosen_sc is None:
        chosen_sc = min(scenes, key=lambda s: abs((float(s.get('frame_in', 0)) / 30.0) - timeline_t_s))

    asset = assets.get(chosen_sc.get('asset_id'))
    if not asset or not asset.get('path'):
        return None
    src_path = root / asset['path']
    if not src_path.is_file():
        return None

    kind = str(asset.get('kind') or '').lower()
    if kind == 'image' or src_path.suffix.lower() in {'.jpg', '.jpeg', '.png', '.webp', '.bmp'}:
        try:
            with Image.open(src_path) as im:
                return _cover_rgb(im.convert('RGB'), width, height)
        except Exception:
            return None

    pr = chosen_sc.get('plan_row') or {}
    t0_tl = (float(pr['timeline_in_ms']) / 1000.0) if pr.get('timeline_in_ms') is not None else (float(chosen_sc.get('frame_in', 0)) / 30.0)
    src_in = float(chosen_sc.get('in_s', 0.0) or 0.0)
    src_out = float(chosen_sc.get('out_s', src_in + 4.0) or (src_in + 4.0))
    seek_s = max(0.0, min(max(src_in, src_out - 0.05), src_in + max(0.0, timeline_t_s - t0_tl)))

    bucket_ms = int(round(seek_s * 4.0)) * 250
    if cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        cf = cache_dir / f"bg_{asset['id']}_{bucket_ms}_{width}x{height}.jpg"
        if cf.is_file():
            try:
                with Image.open(cf) as im:
                    return im.convert('RGB')
            except Exception:
                pass
    else:
        cf = None

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    tmp_jpg = (cf if cf is not None else (root / '.cache' / f'_tmp_bg_{bucket_ms}.jpg'))
    tmp_jpg.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ff, '-y', '-loglevel', 'error',
        '-ss', f'{seek_s:.3f}',
        '-i', str(src_path),
        '-frames:v', '1',
        '-vf', f'scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}',
        '-q:v', '4',
        str(tmp_jpg),
    ]
    try:
        subprocess.run(cmd, check=True, timeout=8)
        with Image.open(tmp_jpg) as im:
            return im.convert('RGB')
    except Exception:
        return None


def _cover_rgb(img: Image.Image, w: int, h: int) -> Image.Image:
    sw, sh = img.size
    if sw <= 0 or sh <= 0:
        return Image.new('RGB', (w, h), (0, 0, 0))
    scale = max(w / sw, h / sh)
    nw, nh = max(w, int(round(sw * scale))), max(h, int(round(sh * scale)))
    resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
    ox = (nw - w) // 2
    oy = (nh - h) // 2
    return resized.crop((ox, oy, ox + w, oy + h))


def apply_scene_blended_background(
    scene_rgb: Image.Image | None,
    width: int,
    height: int,
    blur_pct: int,
    opacity_pct: int,
) -> Image.Image:
    """Apply producer-controlled Background Blur (`0..100`) and Background Opacity (`0..100`) over `#000000`."""
    black = Image.new('RGBA', (width, height), (0, 0, 0, 255))
    op = max(0.0, min(1.0, float(opacity_pct) / 100.0))
    if scene_rgb is None or op <= 0.002:
        return black

    fg = scene_rgb.convert('RGB')
    if fg.size != (width, height):
        fg = _cover_rgb(fg, width, height)

    radius = (max(0.0, min(100.0, float(blur_pct))) / 100.0) * 36.0 * (width / 1920.0)
    if radius >= 0.4:
        fg = fg.filter(ImageFilter.GaussianBlur(radius=radius))

    fg_rgba = fg.convert('RGBA')
    if op < 0.998:
        fg_rgba.putalpha(int(round(255 * op)))
    return Image.alpha_composite(black, fg_rgba)


# ==============================================================================
# THREAD-LOCAL HEADING vs BODY COLOUR SPLIT HOOK OVER `storyroom_kit.cinegfx.draw.text`
# ==============================================================================

def _ensure_draw_text_hook():
    """Install a zero-overhead thread-local colour-role hook on `D.text` in memory (never touches files on disk)."""
    global _TEXT_HOOK_INSTALLED
    if _TEXT_HOOK_INSTALLED:
        return
    with _TEXT_HOOK_LOCK:
        if _TEXT_HOOK_INSTALLED:
            return
        from storyroom_kit.cinegfx import draw as D
        orig_text = D.text

        def _hooked_text(canvas, s, key, size, color, x, y, alpha=1.0, tracking=0.0, anchor='l', clip=None):
            ctx = getattr(_THREAD_COLOR_CTX, 'active', None)
            if ctx is not None and s:
                rgba = D.col(color)
                ink_rgb = ctx['ink_rgb']
                if (rgba[0], rgba[1], rgba[2]) == ink_rgb:
                    base_font = str(key or '').split('@', 1)[0]
                    is_heading = (size >= 34) or (base_font == ctx['display_font'] and size >= 26)
                    target_rgb = ctx['heading_rgb'] if is_heading else ctx['body_rgb']
                    color = (target_rgb[0], target_rgb[1], target_rgb[2], rgba[3])
            return orig_text(canvas, s, key, size, color, x, y, alpha=alpha, tracking=tracking, anchor=anchor, clip=clip)

        D.text = _hooked_text
        _TEXT_HOOK_INSTALLED = True


# ==============================================================================
# NON-DESTRUCTIVE ADJUSTED SEQUENCE BUILDER OVER AUTHORITATIVE `storyroom-kit`
# ==============================================================================

def build_adjusted_kit_sequence(
    spec: dict,
    kit_item: dict,
    kit_files: dict,
    folder: Path,
    fps: int,
    width: int,
    height: int,
    project: dict | None = None,
    root: Path | None = None,
    live_bg_provider: Callable[[int, float], Image.Image | None] | None = None,
):
    """Build a `storyroom-kit` sequence applying ONLY the producer's explicit per-instance adjustments."""
    import kit_bridge as KB
    from motion_compositions import canonical_template

    kit = KB.load_kit()
    tpl_key = canonical_template(str(spec.get('template') or 'investigative_findings'))
    raw_imm = spec.get('immersive') if isinstance(spec.get('immersive'), dict) else {}
    cfg = resolve_immersive_settings(raw_imm, tpl_key=tpl_key, kit_item=kit_item)
    caps = cfg['capabilities']
    defs = caps['default_colors']

    # Work on a deep copy of `kit_item` so `spec['kit_item']` is NEVER mutated!
    import dataclasses
    adj_item = copy.deepcopy(kit_item)
    style = adj_item.setdefault('style', {})
    s_col = style.setdefault('colors', {})
    s_typ = style.setdefault('type', {})

    # 1. Left / Right media positioning (ONLY if explicitly set AND supported by this category)
    explicit_pos = raw_imm.get('media_position') or raw_imm.get('media_box_side')
    if caps['supports_media_position'] and explicit_pos in ('left', 'right'):
        base_side = MIRROR_DEFAULT_SIDE[tpl_key]
        want_mirror = (cfg['media_position'] != base_side)
        s_typ['mirror'] = want_mirror

    # 2. Show picture / video toggle (ONLY if explicitly set to False AND supported by this category)
    adj_files = dict(kit_files or {})
    adj_folder = folder
    if caps['supports_media_box'] and ('show_media_box' in raw_imm) and (raw_imm.get('show_media_box') is False):
        adj_files = {}
        adj_folder = None
        if tpl_key == 'person_dossier':
            adj_item.setdefault('payload', {})['_hide_media_box'] = True
    elif caps['supports_media_box'] and not adj_files and not (adj_folder and (adj_item.get('slots') or [])) and (explicit_pos in ('left', 'right') or raw_imm.get('show_media_box') is True):
        # If the producer explicitly requested a Left/Right media box on a shot that had no portrait photo,
        # supply a crisp still frame from the underlying timeline shot so `storyroom-kit`'s native photo_card displays it.
        start_tl_probe = float(spec.get('start_s', 0.0) or 0.0) + 1.0
        probe_dir = (Path(root) / '.cache' / 'mg-bg-frames') if root else None
        still_im = extract_timeline_bg_frame(project, root, start_tl_probe, 960, 540, cache_dir=probe_dir)
        if still_im is not None and probe_dir is not None:
            probe_dir.mkdir(parents=True, exist_ok=True)
            slot_jpg = probe_dir / f"slot_{spec.get('id', 'mg')}_{int(round(start_tl_probe * 10))}.jpg"
            if not slot_jpg.is_file():
                still_im.save(slot_jpg, format='JPEG', quality=88)
            payload_obj = adj_item.setdefault('payload', {})
            payload_obj.pop('person', None)
            slots_list = adj_item.get('slots') or []
            if not slots_list:
                person_q = payload_obj.get('source') or payload_obj.get('person_name') or payload_obj.get('subject') or 'Subject'
                slots_list = [{'key': f'person:{person_q}', 'kind': 'person', 'value': person_q, 'label': person_q}]
                adj_item['slots'] = slots_list
            for sl in slots_list:
                adj_item.setdefault('photos', {})[sl['key']] = {
                    'file': str(slot_jpg.resolve()),
                    'credit': '',
                    'month': '',
                }
            adj_files = kit.P.files_for(adj_item, Path(root) if root else Path.cwd())
            adj_folder = None

    # 3. Background mode (`default` | `scene_blended` | `pure_black`)
    bg_mode = cfg['background_treatment']
    if bg_mode == 'default' and ('background_blur' in raw_imm or 'background_opacity' in raw_imm):
        bg_mode = 'scene_blended'

    # Light-paper categories (`legal_proceedings` `#EFE9DC`) switching onto Pure Black or dark Scene Blended:
    base_ink_hex = defs['body_color']
    th_overrides: dict[str, str] = {}
    if bg_mode in ('pure_black', 'scene_blended') and tpl_key == 'legal_proceedings':
        base_ink_hex = '#F4EFE6'
        th_overrides['ink'] = '#F4EFE6'
        th_overrides['muted'] = '#B5AEA0'
        th_overrides['accent'] = '#E04F4F'
        th_overrides['bg'] = '#141210'
        th_overrides['bg2'] = '#1D1A17'

    # 4. Independent colour overrides (`accent_color`, `secondary_color`, `heading_color`, `body_color`)
    if 'accent_color' in raw_imm and raw_imm['accent_color']:
        th_overrides['accent'] = cfg['accent_color']
    if 'secondary_color' in raw_imm and raw_imm['secondary_color']:
        th_overrides['muted'] = cfg['secondary_color']

    has_heading_ov = bool('heading_color' in raw_imm and raw_imm['heading_color'])
    has_body_ov = bool(('body_color' in raw_imm and raw_imm['body_color']) or ('text_color' in raw_imm and raw_imm['text_color']))
    eff_heading_hex = cfg['heading_color'] if has_heading_ov else base_ink_hex
    eff_body_hex = cfg['body_color'] if has_body_ov else base_ink_hex

    split_heading_body = (eff_heading_hex.upper() != eff_body_hex.upper())
    if split_heading_body:
        _ensure_draw_text_hook()
        sentinel_hex = '#FEFDFA'
        th_overrides['ink'] = sentinel_hex
    elif has_heading_ov or has_body_ov:
        th_overrides['ink'] = eff_body_hex

    # Build the authoritative `storyroom-kit` graphic instance (preserves exact cues, SFX, narration sync, layout!)
    kit.G.set_fps(fps)
    g = kit.G.build(adj_item, files=adj_files, folder=str(adj_folder) if adj_folder else None)
    if th_overrides:
        g.th = dataclasses.replace(g.th, **th_overrides)
        # Re-run `g.build()` if graphic cached anything from `self.th` during `build()`
        g.cues = []
        g.build()

    start_tl_s = float(spec.get('start_s', 0.0) or 0.0)
    bg_cache_dir = (Path(root) / '.cache' / 'mg-bg-frames') if root else None

    display_font_base = str(getattr(g.th, 'display', 'oswald')).split('@', 1)[0]
    color_ctx = {
        'ink_rgb': _hex_rgb(g.th.ink),
        'heading_rgb': _hex_rgb(eff_heading_hex),
        'body_rgb': _hex_rgb(eff_body_hex),
        'display_font': display_font_base,
    } if split_heading_body else None

    def _draw_kit_with_ctx(draw_fn):
        if color_ctx is None:
            return draw_fn()
        _THREAD_COLOR_CTX.active = color_ctx
        try:
            return draw_fn()
        finally:
            _THREAD_COLOR_CTX.active = None

    total_frames = max(1, kit.G.frames_of(adj_item))
    full_s = kit.G.full_frames(adj_item) / float(fps)
    cut_s = (total_frames / float(fps)) if adj_item.get('cut_fade') else None

    def render_adjusted_frame(frame_idx: int, w_out: int = 1920, h_out: int = 1080) -> Image.Image:
        f_clamped = max(0, min(total_frames - 1, int(frame_idx)))
        kit.G.set_fps(fps)
        if bg_mode == 'default':
            return _draw_kit_with_ctx(lambda: kit.G.frame(g, adj_item, f_clamped, w_out, h_out))

        from storyroom_kit.cinegfx import draw as D
        t_local = f_clamped / float(fps)
        fg_1080 = Image.new('RGBA', (D.W, D.H), (0, 0, 0, 0))
        _draw_kit_with_ctx(lambda: g.draw(fg_1080, t_local))

        if (w_out, h_out) != (D.W, D.H):
            if abs(w_out / h_out - D.W / D.H) < 0.01:
                fg_layer = fg_1080.resize((w_out, h_out), Image.Resampling.LANCZOS)
            else:
                ph = round(w_out * D.H / D.W)
                fg_layer = Image.new('RGBA', (w_out, h_out), (0, 0, 0, 0))
                if ph <= h_out:
                    fg_layer.paste(fg_1080.resize((w_out, ph), Image.Resampling.LANCZOS), (0, (h_out - ph) // 2))
                else:
                    pw = round(h_out * D.W / D.H)
                    fg_layer.paste(fg_1080.resize((pw, h_out), Image.Resampling.LANCZOS), ((w_out - pw) // 2, 0))
        else:
            fg_layer = fg_1080

        if bg_mode == 'pure_black':
            base = Image.new('RGBA', (w_out, h_out), (0, 0, 0, 255))
        else:
            if live_bg_provider is not None:
                bg_live = live_bg_provider(f_clamped, t_local)
            else:
                bg_live = extract_timeline_bg_frame(
                    project, root, start_tl_s + t_local, w_out, h_out, cache_dir=bg_cache_dir
                )
            base = apply_scene_blended_background(
                bg_live, w_out, h_out, cfg['background_blur'], cfg['background_opacity']
            )
        comp = Image.alpha_composite(base, fg_layer)
        env_a = kit.G._envelope(t_local, full_s, cut_s)
        if env_a < 0.999:
            comp.putalpha(int(round(255 * env_a)))
        return comp

    return render_adjusted_frame, g, adj_item, cfg
