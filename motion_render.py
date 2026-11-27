"""Motion graphics rendering: Pillow → per-frame PNGs → FFmpeg overlay layer.

Renders each approved motion graphics sequence as an alpha-preserving video
cached by content signature. The final renderer composites the cached videos
over the picture using FFmpeg's overlay filter, exactly like person cards,
stickers, CTA cards and watermarks. Original footage, narration and SRT are
never touched.

Preview rendering uses a low-resolution path for the editor UI. Final render
uses the export resolution; the preview asset is not reused for the final MP4.
"""
from __future__ import annotations

from functools import lru_cache
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from fractions import Fraction
from pathlib import Path

import imageio_ffmpeg

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = ImageDraw = ImageFont = None

from motion_templates import (
    Sequence, Element, build_sequence, resolve_animation,
)

BASE = Path(__file__).resolve().parent
FONT_DIR = BASE / 'static' / 'fonts'
CACHE_DIR_NAME = 'motion-graphics-v3'

# Colour tokens -> RGBA tuples.
_COLOUR_TOKENS = {
    'text': (241, 241, 239, 255),
    'muted': (192, 195, 201, 255),
    'accent': (220, 101, 108, 255),
    'divider': (220, 101, 108, 255),
    'bg': (16, 17, 20, 255),
}


def _colour(value, design=None):
    """Resolve a colour token or hex string to RGBA."""
    if design and value in ('accent','text','muted'):
        return _colour(design.get({'accent':'accent_color','text':'text_color','muted':'muted_color'}[value], {'accent':'#DC656C','text':'#F1F1EF','muted':'#C0C3C9'}[value]))
    if value in _COLOUR_TOKENS:
        return _COLOUR_TOKENS[value]
    if isinstance(value, str) and value.startswith('#') and len(value) in (7, 9):
        hexs = value.lstrip('#')
        if len(hexs) == 6:
            r, g, b = int(hexs[0:2], 16), int(hexs[2:4], 16), int(hexs[4:6], 16)
            return (r, g, b, 255)
        if len(hexs) == 8:
            r, g, b, a = (int(hexs[i:i+2], 16) for i in (0, 2, 4, 6))
            return (r, g, b, a)
    # Fall back to design overrides.
    if design:
        if value == 'accent':
            return _colour(design.get('accent_color', '#DC656C'))
        if value == 'text':
            return _colour(design.get('text_color', '#F1F1EF'))
        if value == 'muted':
            return _colour(design.get('muted_color', '#C0C3C9'))
    return (241, 241, 239, 255)


@lru_cache(maxsize=128)
def _load_font(kind, size_px):
    """Load a Pillow font from the bundled library; fall back to default."""
    if ImageFont is None:
        return None
    candidates = {
        'display': ['Inter-Black.otf', 'Inter-Black.ttf', 'Montserrat-ExtraBold.ttf',
                    'Poppins-Bold.ttf', 'DejaVuSans-Bold.ttf'],
        'body':    ['Inter-SemiBold.otf', 'Inter-SemiBold.ttf', 'Poppins-Medium.ttf',
                    'DejaVuSans.ttf'],
    }
    for name in candidates.get(kind, candidates['body']):
        path = FONT_DIR / name
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), size_px)
            except (OSError, IOError):
                continue
    try:
        return ImageFont.truetype('DejaVuSans.ttf', size_px)
    except (OSError, IOError):
        return ImageFont.load_default()


# -------------------------------------------------------------- frame rendering

def _wrap_text(text, font, max_width, draw):
    """Word-wrap text to fit within max_width pixels."""
    if not text:
        return []
    words = text.split()
    lines = []; cur = ''
    for w in words:
        test = (cur + ' ' + w).strip()
        if not cur:
            cur = w; continue
        bbox = draw.textbbox((0, 0), test, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            cur = test
        else:
            lines.append(cur); cur = w
    if cur:
        lines.append(cur)
    return lines


def render_frame(sequence: Sequence, t: float, width: int, height: int, design: dict) -> 'Image.Image':
    """Render a single RGBA frame of the sequence at time t seconds."""
    if Image is None:
        raise RuntimeError('Pillow is required for motion graphics rendering.')
    img = Image.new('RGBA', (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    base_size = min(width, height)

    # Subtle background gradient plate (the motion graphic's own backdrop, not
    # the underlying footage — footage remains the primary visual story).
    bg_kind = (design or {}).get('background', 'charcoal')
    if sequence.template_id == 'smart_label':
        return render_label(sequence,t,width,height,design)
    img = _premium_backdrop(width,height,bg_kind).copy()
    if sequence.meta.get('reference_category'):
        draw=ImageDraw.Draw(img)
        kind=sequence.template_id
        if kind=='investigative_findings':
            draw.rectangle((0,0,width,height),fill='#0C1729')
            grid=max(28,height//18)
            for x in range(0,width,grid):draw.line((x,0,x,height),fill='#15243A',width=1)
            for y in range(0,height,grid):draw.line((0,y,width,y),fill='#15243A',width=1)
            draw.line((int(width*.375),int(height*.07),int(width*.375),int(height*.93)),fill='#B99355',width=max(2,width//900))
        elif kind=='chronological_timeline':
            draw.rectangle((0,0,width,height),fill='#07090C')
            draw.rectangle((0,0,int(width*.018),height),fill='#B7192C')
        elif kind=='conflicting_accounts':
            draw.rectangle((0,0,int(width*.5),height),fill='#35271D')
            draw.rectangle((int(width*.5),0,width,height),fill='#102A3B')
            draw.line((width//2,int(height*.08),width//2,int(height*.92)),fill='#D7D8DA',width=max(1,width//960))
        elif kind=='legal_proceedings':
            draw.rectangle((0,0,width,height),fill='#E9DDC7')
            for y in range(0,height,max(9,height//70)):draw.line((0,y,width,y),fill='#E0D1B7',width=1)
            draw.rectangle((0,0,width,int(height*.13)),fill='#8B302C')
        elif kind=='evidence_analysis':
            draw.rectangle((0,0,width,height),fill='#071918')
            grid=max(24,height//22)
            for x in range(0,width,grid):draw.line((x,0,x,height),fill='#12302D',width=1)
            for y in range(0,height,grid):draw.line((0,y,width,y),fill='#12302D',width=1)
            draw.line((int(width*.055),int(height*.025),int(width*.945),int(height*.025)),fill='#42BDB3',width=max(1,height//360))
        elif kind=='case_turning_point':
            draw.rectangle((0,0,width,height),fill='#050505')
            red='#B7192C'; line=max(2,height//270)
            draw.line((int(width*.04),int(height*.045),int(width*.96),int(height*.045)),fill=red,width=line)
            draw.line((int(width*.04),int(height*.955),int(width*.96),int(height*.955)),fill=red,width=line)
    draw = ImageDraw.Draw(img)

    states = sequence.states_at(t)
    for element, state in states:
        if state['opacity'] <= 0.001:
            continue
        # Resolve geometry to pixels.
        x = int(element.geom['x'] * width)
        y = int(element.geom['y'] * height)
        w = int(element.geom['w'] * width)
        h = int(element.geom['h'] * height)
        # Apply animation.
        opacity = state['opacity']
        clip_r = state.get('clip_right', 0.0)
        tx = int(state.get('translate_x', 0.0) * w)
        ty = int(state.get('translate_y', 0.0) * h)
        scale = state.get('scale', 1.0)
        # Clip region: if clip_right > 0, reduce effective width.
        eff_w = max(0, int(w * (1 - clip_r)))
        if eff_w <= 0 or h <= 0:
            continue
        # Apply translation and scale by adjusting origin.
        draw_x = x + tx
        draw_y = y + ty
        # Resolve style.
        style = element.style or {}
        font_kind = style.get('font_kind', 'body')
        size_ratio = style.get('size_ratio', 0.028)
        font_size = max(10, int(base_size * size_ratio * scale * float(design.get('title_scale' if font_kind=='display' else 'body_scale',1))))
        font = _load_font(font_kind, font_size)
        color_tok = style.get('color', 'text')
        colour = _colour(color_tok, design)
        colour_with_alpha = (*colour[:3], int(colour[3] * opacity))
        max_lines = style.get('max_lines', 1)
        is_upper = style.get('uppercase', False)
        italic = style.get('italic', False)
        letter_sp = style.get('letter_spacing_em', 0.0)
        # Render based on element kind.
        if element.kind in ('divider','connector'):
            _draw_divider(draw, x, y, w, h, eff_w, colour_with_alpha, state)
        elif element.kind == 'marker':
            _draw_marker(draw, x, y, w, h, colour_with_alpha, opacity, style)
        elif element.kind == 'timeline_line':
            _draw_timeline_line(draw, x, y, w, h, t, sequence.duration_s,
                                element.t_in, colour_with_alpha, opacity)
        elif element.kind in ('portrait','photo'):
            plate=Image.new('RGBA',(w,h),(12,15,19,int(245*opacity)))
            pd=ImageDraw.Draw(plate)
            path=style.get('photo_path')
            if path:
                try:
                    from PIL import ImageOps,ImageEnhance
                    with Image.open(path) as source:
                        pic=ImageOps.fit(source.convert('RGB'),(w,h),method=Image.Resampling.LANCZOS)
                        if sequence.template_id=='case_turning_point':pic=ImageOps.grayscale(pic).convert('RGB')
                        plate=pic.convert('RGBA')
                except (OSError,ValueError):path=None
            if not path:
                pd.rectangle((0,0,w-1,h-1),outline=colour_with_alpha,width=max(2,height//360))
                label=element.text or 'VERIFIED IMAGE REQUIRED'
                font=_load_font('body',max(10,int(base_size*.025)))
                lines=_wrap_text(label,font,max(10,w-24),pd)[:3]
                for j,line in enumerate(lines):
                    pd.text((12,h-18-len(lines)*int(base_size*.032)+j*int(base_size*.032)),line,font=font,fill=colour_with_alpha)
            if opacity<1:plate.putalpha(plate.getchannel('A').point(lambda v:int(v*opacity)))
            img.alpha_composite(plate.crop((0,0,eff_w,h)),(draw_x,draw_y))
            border=ImageDraw.Draw(img);border.rectangle((draw_x,draw_y,draw_x+eff_w-1,draw_y+h-1),outline=colour_with_alpha,width=max(1,height//360))
        elif element.kind == 'stamp':
            layer=Image.new('RGBA',(w,h),(0,0,0,0));ld=ImageDraw.Draw(layer)
            font=_load_font('display',max(10,int(base_size*style.get('size_ratio',.045))))
            ld.rounded_rectangle((3,3,w-4,h-4),radius=max(3,h//12),outline=colour_with_alpha,width=max(2,h//16))
            lines=_wrap_text(element.text.upper(),font,max(10,w-22),ld)[:2]
            step=max(1,int(font.size*1.1));top=max(3,(h-step*len(lines))//2)
            for j,line in enumerate(lines):
                tw=ld.textlength(line,font=font);ld.text(((w-tw)/2,top+j*step),line,font=font,fill=colour_with_alpha)
            layer=layer.rotate(-5,resample=Image.Resampling.BICUBIC,expand=False)
            img.alpha_composite(layer,(draw_x,draw_y))
        else:
            text = element.text
            if is_upper:
                text = text.upper()
            # Lay out at full width, then mask a stable layer. Never reflow
            # words as the wipe advances or silently discard overflowing lines.
            layer = Image.new('RGBA', (w, h), (0,0,0,0))
            ld = ImageDraw.Draw(layer)
            inset = 0
            if style.get("plate"):
                ld.rounded_rectangle((0,0,w-1,h-1),radius=max(2,height//90),fill=_colour(style["plate"]))
                inset=max(8,width//65)
            if style.get('accent_bar'):
                bar_w=max(3,height//220); inset=bar_w+max(8,width//140)
                ld.rectangle((0,0,bar_w,h),fill=_colour(style.get('accent_color','accent'),design))
            if style.get('bullet'):
                r=max(3,font_size//5); inset=2*r+max(8,width//140)
                ld.ellipse((0,font_size//2-r,2*r,font_size//2+r),fill=_colour('accent',design))
            if style.get('banner'): inset=max(inset,min(w//12,h//5)+8)
            if style.get('photo_path'):
                try:
                    portrait=_motion_photo(style['photo_path'],style['photo_stamp'],max(1,w//3),max(1,h-12))
                    layer.alpha_composite(portrait,(6,6)); inset=max(inset,w//3+12)
                except (OSError,ValueError): pass
            while True:
                lines=_wrap_text(text,font,max(1,w-2*inset),ld)
                step=max(1,int(font_size*1.25))
                if (len(lines)<=max_lines and len(lines)*step<=h) or font_size<=8: break
                font_size-=1; font=_load_font(font_kind,font_size)
            if style.get('banner'):
                slant=min(w//12,h//5); ld.polygon([(slant,0),(w-1,0),(w-1-slant,h-1),(0,h-1)],fill=(169,23,35,255)); inset=max(inset,slant+8)
            top=max(0,(h-len(lines)*step)//2) if style.get('center') else 0
            for i,line in enumerate(lines):
                tw=ld.textlength(line,font=font)
                lx=max(inset,int((w+inset-tw)/2)) if style.get('photo_path') else (max(inset,int((w-tw)/2)) if style.get('center') else inset)
                ld.text((lx,top+i*step),line,font=font,fill=colour)
            if opacity<1: layer.putalpha(layer.getchannel('A').point(lambda v:int(v*opacity)))
            img.alpha_composite(layer.crop((0,0,eff_w,h)),(draw_x,draw_y))
    return img


@lru_cache(maxsize=4)
def _premium_backdrop(width,height,kind):
    from PIL import ImageFilter
    img=Image.new('RGBA',(width,height)); _draw_backdrop(ImageDraw.Draw(img),width,height,kind)
    glow=Image.new('RGBA',(width,height)); d=ImageDraw.Draw(glow)
    d.ellipse((-width*.35,-height*.65,width*.6,height*.45),fill=(120,25,34,75))
    glow=glow.filter(ImageFilter.GaussianBlur(max(8,height//5)))
    img=Image.alpha_composite(img,glow); d=ImageDraw.Draw(img); d.polygon([(0,height),(width*.32,height),(width*.76,0),(width*.65,0)],fill=(24,26,32,255)); d.line((width*.06,height*.91,width*.94,height*.91),fill=(95,29,38,255),width=max(1,height//540)); return img


def _draw_backdrop(draw, width, height, kind):
    """Draw the subtle background plate for the motion graphic."""
    if kind == 'charcoal':
        c1, c2 = (16, 17, 20, 235), (10, 12, 16, 240)
    elif kind == 'midnight':
        c1, c2 = (16, 29, 49, 235), (7, 16, 30, 240)
    elif kind == 'warm':
        c1, c2 = (45, 29, 25, 235), (20, 16, 15, 240)
    elif kind == 'neutral':
        c1, c2 = (41, 41, 43, 230), (20, 20, 22, 235)
    else:
        c1, c2 = (16, 17, 20, 235), (10, 12, 16, 240)
    # Vertical gradient: sample linearly from c1 (top) to c2 (bottom).
    for row in range(height):
        p = row / max(1, height - 1)
        r = int(c1[0] + (c2[0] - c1[0]) * p)
        g = int(c1[1] + (c2[1] - c1[1]) * p)
        b = int(c1[2] + (c2[2] - c1[2]) * p)
        a = int(c1[3] + (c2[3] - c1[3]) * p)
        draw.line([(0, row), (width - 1, row)], fill=(r, g, b, a))
    # A smooth restrained gradient is preferable to isolated transparent dots.


def _draw_divider(draw, x, y, w, h, eff_w, colour, state):
    """Horizontal accent divider drawn from its centre outward."""
    cx = x + w // 2
    cy = y + h // 2
    half = eff_w // 2
    draw.rectangle((cx - half, cy - h // 2, cx + half, cy + h // 2), fill=colour)


def _draw_marker(draw, x, y, w, h, colour, opacity, style):
    """Circle marker on the timeline."""
    shape = style.get('shape', 'circle')
    if shape == 'circle':
        draw.ellipse((x, y, x + w, y + h), fill=colour)
        # Inner bright dot.
        inner = (min(255, colour[0] + 40), min(255, colour[1] + 40),
                 min(255, colour[2] + 40), colour[3])
        ix = x + w // 4; iy = y + h // 4
        draw.ellipse((ix, iy, ix + w // 2, iy + h // 2), fill=inner)


def _draw_timeline_line(draw, x, y, w, h, t, total, t_in, colour, opacity):
    """Vertical timeline line that grows from top to bottom as time advances."""
    progress = max(0.0, min(1.0, (t - t_in) / max(0.001, total - t_in)))
    drawn_h = int(h * progress)
    if drawn_h <= 0:
        return
    draw.rectangle((x, y, x + (int(w*progress) if w>h else w), y + (h if w>h else drawn_h)), fill=colour)


def _draw_spaced_text(draw, text, x, y, font, colour, spacing_px):
    cx = x
    for ch in text:
        draw.text((cx, y), ch, font=font, fill=colour)
        try:
            advance = draw.textlength(ch, font=font)
        except AttributeError:
            bbox = draw.textbbox((0, 0), ch, font=font)
            advance = bbox[2] - bbox[0]
        cx += int(advance) + spacing_px


# ------------------------------------------------------------------- encoding

def render_sequence_frames(sequence: Sequence, design: dict, fps: Fraction,
                           width: int, height: int, out_dir: Path,
                           progress=None) -> int:
    """Render every frame of the sequence to out_dir as numbered PNGs."""
    out_dir.mkdir(parents=True, exist_ok=True)
    total_frames = max(1, int(round(float(sequence.duration_s) * float(fps))))
    for i in range(total_frames):
        t = i / float(fps)
        img = render_frame(sequence, t, width, height, design)
        img.save(out_dir / f'{i:06d}.png', format='PNG', compress_level=1)
        if progress:
            progress(i + 1, total_frames)
    return total_frames


def encode_sequence_video(frames_dir: Path, fps: Fraction, out_path: Path,
                          total_frames: int) -> Path:
    """Encode a PNG sequence into an alpha-preserving MP4 (yuva420p via ffv1)."""
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ff, '-hide_banner', '-loglevel', 'error', '-y',
        '-framerate', str(fps),
        '-i', str(frames_dir / '%06d.png'),
        '-c:v', 'ffv1', '-pix_fmt', 'yuva420p',
        '-frames:v', str(total_frames),
        str(out_path),
    ]
    result = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            timeout=max(120, total_frames // 10))
    if result.returncode != 0:
        err = result.stderr.decode(errors='replace')[-400:]
        raise ValueError(f'Motion graphics encode failed: {err}')
    return out_path


# --------------------------------------------------------------------- cache

def sequence_signature(sequence: Sequence, design: dict, fps: Fraction,
                       width: int, height: int) -> str:
    """Stable hash identifying one rendered sequence asset."""
    payload = {
        'template': sequence.template_id,
        'duration_s': sequence.duration_s,
        'elements': [
            {
                'kind': el.kind, 'geom': el.geom, 'text': el.text,
                'lines': el.lines, 'style': el.style,
                't_in': el.t_in, 't_out': el.t_out,
                'anim_in': el.anim_in, 'anim_out': el.anim_out,
                'anim_in_dur': el.anim_in_dur, 'anim_out_dur': el.anim_out_dur,
            } for el in sequence.elements
        ],
        'design': design,
        'fps': str(fps), 'width': width, 'height': height,
        'version': 8,
    }
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode('utf-8')
    return hashlib.sha256(blob).hexdigest()[:20]


def cache_path(root, signature: str) -> Path:
    return Path(root) / '.cache' / CACHE_DIR_NAME / f'{signature}.mkv'


def build_asset(root, sequence: Sequence, design: dict, fps: Fraction,
                width: int, height: int, force: bool = False,
                progress=None) -> Path:
    """Render (or reuse cached) alpha video for one sequence. Returns its path."""
    sig = sequence_signature(sequence, design, fps, width, height)
    target = cache_path(root, sig)
    if not force and target.is_file() and target.stat().st_size > 0:
        if progress:
            progress(1, 1)
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix='mg-frames-', dir=target.parent))
    try:
        total = render_sequence_frames(sequence, design, fps, width, height, tmp_dir,
                                       progress=progress)
        temporary = tmp_dir / 'asset.mkv'
        encode_sequence_video(tmp_dir, fps, temporary, total)
        temporary.replace(target)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return target


# ---------------------------------------------------- final-render integration

def active_sequences(project):
    """Return the approved, enabled sequences for this project."""
    if Image is None:
        return []
    mg = project.get('motion_graphics') or {}
    if not mg.get('enabled'):
        return []
    return [s for s in (mg.get('sequences') or []) if isinstance(s, dict)]


def build_spec_sequence(spec, project=None, root=None):
    from motion_compositions import build_sequence_with_layout
    if spec['template']=='smart_label':
        from motion_templates import Sequence, Element
        return Sequence('smart_label',float(spec['end_s'])-float(spec['start_s']),elements=[Element('title',{},text=spec['content']['title']),Element('kicker',{},text=spec['content'].get('kicker','')),Element('category',{},text=spec['content'].get('category',''))])
    seq = build_sequence_with_layout(spec['template'], spec['content'],
        float(spec['end_s'])-float(spec['start_s']), (spec.get('composition') or {}).get('layout'))
    for timing in ((spec.get('reveal_timings') or {}).get('elements', []) if (spec.get('composition') or {}).get('layout') in ('cinematic_v2','cinematic_v3') else []):
        idx=str(timing.get('id',''))
        if idx.isdigit() and int(idx)<len(seq.elements):
            e=seq.elements[int(idx)]
            e.t_in=max(0,float(timing['at_s'])); e.anim_in_dur=max(.01,float(timing['dur_s']))
    if project is not None and root is not None and seq.meta.get('reference_category'):
        from person_overlays import photo_at
        project_root=Path(root).resolve()
        selected=None
        asset_id=spec.get('asset_id') or (spec.get('content') or {}).get('asset_id')
        if asset_id:
            asset=next((a for a in project.get('assets',[]) if a.get('id')==asset_id),None)
            if asset and asset.get('verified') and asset.get('path'):
                candidate=(project_root/asset['path']).resolve()
                if candidate.is_relative_to(project_root) and candidate.is_file():selected=candidate
        for e in seq.elements:
            if e.kind in ('portrait','photo') and selected:
                e.style['photo_path']=str(selected);e.style['photo_stamp']=selected.stat().st_mtime_ns
                continue
            if not e.text:continue
            matches=[p for p in project.get('people',[]) if p.get('name') and re.search(r'(?<!\w)'+re.escape(p['name'])+r'(?!\w)',e.text,re.I)]
            if len(matches)!=1:continue
            photo=photo_at(matches[0],0)
            if not photo or not photo.get('path'):continue
            path=(project_root/photo['path']).resolve()
            if path.is_relative_to(project_root) and path.is_file():
                e.style['photo_path']=str(path);e.style['photo_stamp']=path.stat().st_mtime_ns
    return seq


def render_filters(project, root, width, height, rate, work, first_input,
                   between=None, cache=None, input_label='base'):
    """FFmpeg inputs and steps drawing the active motion graphics over
    [input_label] -> [mg]. Returns (inputs, steps, count).

    Follows the same contract as person_overlays.render_filters, stickers, etc.
    Each approved sequence is cached as an alpha-preserving video; the final
    render reuses the cached asset unchanged.
    """
    store = cache if cache is not None else {}
    seqs = active_sequences(project)
    if not seqs:
        return [], [], 0
    fps = Fraction(str(rate)); f0, f1 = between or (0, 4 * 3600 * fps)
    mg = project.get('motion_graphics') or {}
    design = mg.get('design') or {}
    inputs, steps, label, n = [], [], input_label, 0
    assets = store.setdefault('assets', {})
    for seq_spec in seqs:
        try:
            template = seq_spec['template']
            content = seq_spec['content']
            duration = float(seq_spec['end_s']) - float(seq_spec['start_s'])
            start_s = float(seq_spec['start_s'])
            end_s = float(seq_spec['end_s'])
        except (KeyError, TypeError, ValueError):
            continue
        if template=='smart_label' and (seq_spec.get('design') or {}).get('label_position','unverified')=='unverified':
            continue
        if not (start_s * fps < f1 and end_s * fps > f0):
            continue
        sequence = build_spec_sequence(seq_spec, project, root)
        # Choose resolution: match the final render.
        seq_design = {**design, **(seq_spec.get("design") or {})}
        sig_key = sequence_signature(sequence, seq_design, fps, width, height)
        if sig_key not in assets:
            # Build the asset into the project cache (not the render temp dir).
            target = cache_path(root, sig_key)
            if not target.is_file():
                try:
                    build_asset(root, sequence, seq_design, fps, width, height)
                except Exception as exc:
                    raise RuntimeError("Motion graphics render failed: " + str(exc)) from exc
            assets[sig_key] = target
        video = assets[sig_key]
        if not video.is_file():
            continue
        index = first_input + inputs.count('-i')
        inputs += ['-i', str(video)]
        fade = min(0.4, duration / 6)
        fade_out = f',fade=t=out:st={max(0, duration - fade):.6f}:d={fade:.6f}:alpha=1' if fade > 0 else ''
        fade_in = f',fade=t=in:st=0:d={fade:.6f}:alpha=1' if fade > 0 else ''
        # Offset the video stream to the sequence's start time on the film clock.
        # The video's own PTS starts at 0; we shift it to start_s on the film clock.
        pts_shift = f'setpts=PTS-STARTPTS+{start_s}/TB'
        steps.append(f'[{index}:v]setpts=PTS-STARTPTS{fade_in}{fade_out},{pts_shift},format=yuva420p[mgv{n}]')
        # Overlay only where the sequence is live.
        enable = f'between(t,{start_s:.6f},{end_s:.6f})'
        out = f'mg{n}'
        steps.append(f"[{label}][mgv{n}]overlay=eof_action=pass:format=yuv420:enable='{enable}'[{out}]")
        label = out; n += 1
    if not steps:
        return [], [], 0
    steps[-1] = steps[-1][:steps[-1].rindex('[')] + '[mg]'
    return inputs, steps, n


# -------------------------------------------------------------- preview frames

def preview_frames(sequence: Sequence, design: dict, fps: float,
                   width: int, height: int, max_frames: int = 300):
    """Yield PNG bytes for a lightweight editor preview (no backdrop audio)."""
    total = min(max_frames, max(1, int(round(float(sequence.duration_s) * float(fps)))))
    for i in range(total):
        t = i / float(fps)
        img = render_frame(sequence, t, width, height, design)
        import io
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        yield buf.getvalue()


def preview_video(sequence: Sequence, design: dict, fps: Fraction,
                  width: int, height: int, out_path: Path) -> Path:
    """Render a standalone MP4 preview of one sequence (no alpha, dark plate)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='mg-preview-', dir=out_path.parent))
    try:
        total = render_sequence_frames(sequence, design, fps, width, height, tmp)
        if sequence.template_id=='smart_label':
            ff=imageio_ffmpeg.get_ffmpeg_exe()
            subprocess.run([ff,'-y','-loglevel','error','-framerate',str(fps),'-i',str(tmp/'%06d.png'),'-c:v','libvpx-vp9','-pix_fmt','yuva420p','-auto-alt-ref','0','-threads','2',str(out_path)],check=True,timeout=180)
            return out_path
        ff = imageio_ffmpeg.get_ffmpeg_exe()
        cmd = [ff,'-hide_banner','-loglevel','error','-y','-framerate',str(fps),'-i',str(tmp/'%06d.png'),'-c:v','libx264','-preset','veryfast','-crf','16','-pix_fmt','yuv420p','-movflags','+faststart',str(out_path)]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=max(120,total//10),check=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out_path


def render_label(sequence,t,width,height,design):
    img=Image.new('RGBA',(width,height),(0,0,0,0)); d=ImageDraw.Draw(img)
    title,kicker,category=[e.text for e in sequence.elements]
    position=design.get('label_position','unverified')
    if position not in ('upper-left','upper-right','lower-left','lower-right'): return img
    scale=max(.5,min(1.8,float(design.get('title_scale',1))))
    font=_load_font('display',max(12,int(height*.075*scale)))
    small=_load_font('body',max(10,int(height*.025*scale)))
    maxw=int(width*.43); full=title.upper()
    while d.textlength(full,font=font)>maxw and font.size>10: font=_load_font('display',font.size-1)
    w=int(max(d.textlength(full,font=font),d.textlength(kicker.upper(),font=small)))+int(height*.05)
    h=int(height*.15*scale); x=int(width*.05) if position.endswith('left') else width-int(width*.05)-w
    y=int(height*.08) if position.startswith('upper') else height-int(height*.10)-h
    accent=_colour('accent',design); text=_colour('text',design)
    progress=min(1,max(0,t/.30)); shown=full[:int(len(full)*progress)] if category in ('Date','Time') else full
    d.rectangle((x,y,x+max(2,height//180),y+int(h*progress)),fill=accent)
    xx=x+int(height*.025)
    d.text((xx,y),kicker.upper(),font=small,fill=text,stroke_width=1,stroke_fill=(0,0,0,180))
    d.text((xx,y+int(height*.04*scale)),shown,font=font,fill=text,stroke_width=max(1,height//360),stroke_fill=(0,0,0,210))
    if category not in ('Date','Time'):
        mask=Image.new('L',img.size,0); ImageDraw.Draw(mask).rectangle((x,y,x+int(w*progress),y+h),fill=255); from PIL import ImageChops; img.putalpha(ImageChops.multiply(img.getchannel('A'),mask))
    return img

@lru_cache(maxsize=32)
def _motion_photo(path,stamp,w,h):
    from PIL import ImageOps
    with Image.open(path) as source:
        return ImageOps.contain(source.convert('RGBA'),(w,h))


