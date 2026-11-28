"""Professional Cinematic Colour Grading & 3D `.cube` LUT Engine for Storyroom.

Implements genuine colour-science grading (33x33x33 3D `.cube` LUTs, filmic toe/shoulder
tone curves, 3-way Lift/Gamma/Gain split-toning, 3x3 print cross-talk matrices, selective
saturation, silver-retention luminance blending, and human skin-tone hue protection) —
never cheap flat coloured overlays.

Key capabilities:
  * 15 distinct built-in documentary & cinema presets cached as standard `.cube` 3D LUTs
  * Custom `.cube` 3D LUT import, validation, persistent cross-project storage, & preview
  * Vectorized trilinear 3D LUT evaluation in NumPy for instant live thumbnails & previews
  * Exact FFmpeg `lut3d` + linear intensity blend (`0%..100%`) for lossless MP4 export
  * Real-time browser SVG `<filter>` parameters (`feColorMatrix` + 17-point RGB curves)
    derived directly from each 3D LUT so 60fps Program Monitor playback matches export
  * Master Editorial Intelligence integration: analyses actual frame lighting/colour +
    editorial context (interview, courtroom, evidence, archival, night, B-roll) with
    strict documentary authenticity guardrails
"""
from __future__ import annotations

from functools import lru_cache
import hashlib
import io
import json
import math
import re
import subprocess
import threading
import uuid
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image

BASE = Path(__file__).resolve().parent
BUILTIN_LUT_DIR = BASE / 'data' / 'color_luts'
CUSTOM_LUT_DIR = BASE / 'data' / 'custom_luts'
CUSTOM_MANIFEST = CUSTOM_LUT_DIR / 'manifest.json'
LUT_SIZE = 33
_LUT_LOCK = threading.Lock()

# ==============================================================================
# 15 DISTINCT PROFESSIONAL COLOUR GRADING PRESETS
# ==============================================================================
# Parameters drive true 3D colour-space math:
#   - contrast, pivot, toe, shoulder: filmic S-curve preserving shadow & highlight detail
#   - lift (R,G,B), gamma (R,G,B), gain (R,G,B): 3-way colour wheels
#   - shadow_tint (R,G,B), highlight_tint (R,G,B): luminance-weighted split toning
#   - sat: global saturation, luma_mix: silver-retention bleach-bypass blend (0..1)
#   - skin_protect: 0..1 protection of natural human skin hues (~18°..44° in RGB/HSV)
#   - matrix: 3x3 cross-channel film-print matrix (row-major, row sums = 1.0)
#   - black_floor: subtle matte black lift (e.g. archival film stock)

PRESET_SPECS: list[dict] = [
    {
        'id': 'cinema_2383',
        'name': 'Cinema 2383',
        'category': 'Cinema',
        'description': 'Kodak 2383-inspired print stock: rich S-curve, deep Prussian-cyan shadows, warm creamy highlights, protected skin tones.',
        'contrast': 1.18, 'pivot': 0.43, 'toe': 0.14, 'shoulder': 0.18, 'black_floor': 0.008,
        'lift': (-0.012, 0.004, 0.018),
        'gamma': (1.01, 1.00, 0.985),
        'gain': (1.035, 1.010, 0.955),
        'shadow_tint': (-0.028, 0.008, 0.036),
        'highlight_tint': (0.032, 0.014, -0.028),
        'sat': 1.06, 'luma_mix': 0.0, 'skin_protect': 0.82,
        'matrix': ((0.965, 0.025, 0.010), (0.012, 0.976, 0.012), (0.008, 0.032, 0.960)),
    },
    {
        'id': 'natural_documentary',
        'name': 'Natural Documentary',
        'category': 'Documentary',
        'description': 'Broadcast-true documentary grade: balanced micro-contrast, gentle highlight roll-off, faithful skin and evidence tones.',
        'contrast': 1.07, 'pivot': 0.45, 'toe': 0.08, 'shoulder': 0.12, 'black_floor': 0.0,
        'lift': (0.0, 0.0, 0.003),
        'gamma': (1.0, 1.005, 1.0),
        'gain': (1.012, 1.008, 0.995),
        'shadow_tint': (-0.006, 0.002, 0.008),
        'highlight_tint': (0.008, 0.004, -0.006),
        'sat': 1.04, 'luma_mix': 0.0, 'skin_protect': 0.95,
        'matrix': ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    },
    {
        'id': 'cold_case',
        'name': 'Cold Case',
        'category': 'Investigative',
        'description': 'Clinical steel-slate shadows and restrained desaturation for forensic & investigative sequences.',
        'contrast': 1.14, 'pivot': 0.44, 'toe': 0.10, 'shoulder': 0.14, 'black_floor': 0.006,
        'lift': (-0.014, -0.002, 0.018),
        'gamma': (0.965, 0.995, 1.035),
        'gain': (0.945, 0.988, 1.045),
        'shadow_tint': (-0.026, 0.004, 0.034),
        'highlight_tint': (-0.014, 0.006, 0.022),
        'sat': 0.74, 'luma_mix': 0.08, 'skin_protect': 0.68,
        'matrix': ((0.950, 0.030, 0.020), (0.010, 0.975, 0.015), (0.010, 0.025, 0.965)),
    },
    {
        'id': 'bleach_bypass',
        'name': 'Bleach Bypass',
        'category': 'Cinema',
        'description': 'Silver-retention lab process: high metallic midtone contrast, muted chroma, controlled shadow floor.',
        'contrast': 1.24, 'pivot': 0.46, 'toe': 0.16, 'shoulder': 0.22, 'black_floor': 0.010,
        'lift': (-0.006, -0.004, 0.004),
        'gamma': (0.98, 0.985, 0.99),
        'gain': (1.02, 1.015, 1.00),
        'shadow_tint': (-0.010, -0.004, 0.012),
        'highlight_tint': (0.014, 0.010, -0.008),
        'sat': 0.48, 'luma_mix': 0.36, 'skin_protect': 0.52,
        'matrix': ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    },
    {
        'id': 'warm_cinema',
        'name': 'Warm Cinema',
        'category': 'Cinema',
        'description': 'Golden-hour tungsten warmth, amber midtones, and smooth velvet shadow rolloff.',
        'contrast': 1.11, 'pivot': 0.44, 'toe': 0.12, 'shoulder': 0.16, 'black_floor': 0.008,
        'lift': (0.010, 0.002, -0.010),
        'gamma': (1.038, 1.008, 0.952),
        'gain': (1.048, 1.012, 0.935),
        'shadow_tint': (0.016, 0.004, -0.014),
        'highlight_tint': (0.034, 0.016, -0.026),
        'sat': 1.08, 'luma_mix': 0.0, 'skin_protect': 0.78,
        'matrix': ((0.985, 0.015, 0.0), (0.008, 0.984, 0.008), (0.0, 0.018, 0.982)),
    },
    {
        'id': 'noir',
        'name': 'Noir',
        'category': 'Archival',
        'description': 'Classic monochrome silver-halide curve with rich midtone separation and subtle selenium shadow density.',
        'contrast': 1.26, 'pivot': 0.44, 'toe': 0.15, 'shoulder': 0.18, 'black_floor': 0.006,
        'lift': (-0.004, -0.002, 0.005),
        'gamma': (0.985, 0.990, 1.005),
        'gain': (1.015, 1.012, 1.005),
        'shadow_tint': (-0.006, -0.002, 0.010),
        'highlight_tint': (0.010, 0.008, 0.002),
        'sat': 0.0, 'luma_mix': 0.18, 'skin_protect': 0.0,
        'matrix': ((0.299, 0.587, 0.114), (0.299, 0.587, 0.114), (0.299, 0.587, 0.114)),
    },
    {
        'id': 'moody_teal',
        'name': 'Moody Teal',
        'category': 'Investigative',
        'description': 'Deep atmospheric ocean-teal shadows with subdued highlights and natural skin-tone protection.',
        'contrast': 1.15, 'pivot': 0.45, 'toe': 0.13, 'shoulder': 0.17, 'black_floor': 0.009,
        'lift': (-0.022, 0.008, 0.020),
        'gamma': (0.968, 1.008, 1.022),
        'gain': (0.975, 1.005, 1.010),
        'shadow_tint': (-0.036, 0.014, 0.030),
        'highlight_tint': (0.012, 0.010, -0.008),
        'sat': 0.88, 'luma_mix': 0.0, 'skin_protect': 0.86,
        'matrix': ((0.960, 0.025, 0.015), (0.008, 0.980, 0.012), (0.006, 0.034, 0.960)),
    },
    {
        'id': 'teal_orange',
        'name': 'Teal & Orange',
        'category': 'Cinema',
        'description': 'Modern theatrical complementary colour separation with skin-tone hue lock so faces stay lifelike.',
        'contrast': 1.17, 'pivot': 0.44, 'toe': 0.12, 'shoulder': 0.16, 'black_floor': 0.005,
        'lift': (-0.024, 0.006, 0.026),
        'gamma': (1.015, 0.998, 0.985),
        'gain': (1.045, 1.008, 0.945),
        'shadow_tint': (-0.042, 0.012, 0.042),
        'highlight_tint': (0.040, 0.014, -0.034),
        'sat': 1.10, 'luma_mix': 0.0, 'skin_protect': 0.88,
        'matrix': ((0.975, 0.020, 0.005), (0.010, 0.978, 0.012), (0.005, 0.035, 0.960)),
    },
    {
        'id': 'archival_film',
        'name': 'Archival Film',
        'category': 'Archival',
        'description': 'Aged 16mm/35mm reversal stock: lifted matte blacks, warm faded highlights, nostalgic chroma roll-off.',
        'contrast': 0.96, 'pivot': 0.46, 'toe': 0.18, 'shoulder': 0.22, 'black_floor': 0.038,
        'lift': (0.018, 0.012, 0.002),
        'gamma': (1.025, 1.005, 0.955),
        'gain': (0.985, 0.968, 0.912),
        'shadow_tint': (0.018, 0.010, -0.006),
        'highlight_tint': (0.028, 0.018, -0.024),
        'sat': 0.78, 'luma_mix': 0.04, 'skin_protect': 0.72,
        'matrix': ((0.960, 0.032, 0.008), (0.018, 0.966, 0.016), (0.012, 0.028, 0.960)),
    },
    {
        'id': 'night_investigation',
        'name': 'Night Investigation',
        'category': 'Investigative',
        'description': 'Nocturnal low-light balance: clean shadow visibility lift without noise bloom, cool midnight midtones.',
        'contrast': 1.08, 'pivot': 0.38, 'toe': 0.06, 'shoulder': 0.20, 'black_floor': 0.012,
        'lift': (-0.008, 0.006, 0.022),
        'gamma': (0.985, 1.025, 1.055),
        'gain': (0.965, 0.995, 1.030),
        'shadow_tint': (-0.018, 0.008, 0.028),
        'highlight_tint': (0.008, 0.012, 0.010),
        'sat': 0.84, 'luma_mix': 0.0, 'skin_protect': 0.76,
        'matrix': ((0.965, 0.020, 0.015), (0.010, 0.980, 0.010), (0.008, 0.022, 0.970)),
    },
    {
        'id': 'soft_cinema',
        'name': 'Soft Cinema',
        'category': 'Cinema',
        'description': 'Gentle low-contrast filmic roll-off with airy highlights, smooth midtones, and refined pastel saturation.',
        'contrast': 0.95, 'pivot': 0.45, 'toe': 0.16, 'shoulder': 0.24, 'black_floor': 0.020,
        'lift': (0.008, 0.006, 0.010),
        'gamma': (1.018, 1.012, 1.008),
        'gain': (0.992, 0.988, 0.980),
        'shadow_tint': (0.006, 0.004, 0.010),
        'highlight_tint': (0.018, 0.012, -0.006),
        'sat': 0.90, 'luma_mix': 0.0, 'skin_protect': 0.88,
        'matrix': ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    },
    {
        'id': 'silver_screen',
        'name': 'Silver Screen',
        'category': 'Archival',
        'description': 'Luminous platinum-toned cinema monochrome with crisp highlights and open shadow detail.',
        'contrast': 1.14, 'pivot': 0.43, 'toe': 0.10, 'shoulder': 0.15, 'black_floor': 0.014,
        'lift': (0.002, 0.004, 0.008),
        'gamma': (1.015, 1.018, 1.025),
        'gain': (1.020, 1.022, 1.030),
        'shadow_tint': (-0.004, 0.002, 0.008),
        'highlight_tint': (0.006, 0.008, 0.012),
        'sat': 0.06, 'luma_mix': 0.10, 'skin_protect': 0.0,
        'matrix': ((0.33, 0.56, 0.11), (0.31, 0.58, 0.11), (0.29, 0.58, 0.13)),
    },
    {
        'id': 'deep_contrast',
        'name': 'Deep Contrast',
        'category': 'Documentary',
        'description': 'Authoritative editorial S-curve with deep anchored shadows, crisp midtones, and controlled saturation.',
        'contrast': 1.25, 'pivot': 0.45, 'toe': 0.14, 'shoulder': 0.18, 'black_floor': 0.003,
        'lift': (-0.006, -0.005, -0.003),
        'gamma': (0.992, 0.995, 0.998),
        'gain': (1.022, 1.018, 1.012),
        'shadow_tint': (-0.008, -0.002, 0.008),
        'highlight_tint': (0.010, 0.006, -0.004),
        'sat': 0.96, 'luma_mix': 0.06, 'skin_protect': 0.85,
        'matrix': ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    },
    {
        'id': 'muted_earth',
        'name': 'Muted Earth',
        'category': 'Documentary',
        'description': 'Organic documentary earth palette: olive-umber shadows, tamed sky blues, warm sandstone highlights.',
        'contrast': 1.09, 'pivot': 0.44, 'toe': 0.12, 'shoulder': 0.16, 'black_floor': 0.012,
        'lift': (0.004, 0.006, -0.008),
        'gamma': (1.012, 1.006, 0.958),
        'gain': (1.018, 1.002, 0.942),
        'shadow_tint': (0.006, 0.010, -0.012),
        'highlight_tint': (0.022, 0.014, -0.018),
        'sat': 0.79, 'luma_mix': 0.0, 'skin_protect': 0.84,
        'matrix': ((0.970, 0.024, 0.006), (0.014, 0.976, 0.010), (0.010, 0.030, 0.960)),
    },
    {
        'id': 'clean_neutral',
        'name': 'Clean Neutral',
        'category': 'Documentary',
        'description': 'Pure Rec.709 broadcast polish: subtle tonal clarity and white-balance refinement with zero colour cast.',
        'contrast': 1.04, 'pivot': 0.45, 'toe': 0.05, 'shoulder': 0.08, 'black_floor': 0.0,
        'lift': (0.0, 0.0, 0.0),
        'gamma': (1.004, 1.004, 1.004),
        'gain': (1.008, 1.008, 1.008),
        'shadow_tint': (0.0, 0.0, 0.0),
        'highlight_tint': (0.0, 0.0, 0.0),
        'sat': 1.02, 'luma_mix': 0.0, 'skin_protect': 0.98,
        'matrix': ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    },
]

PRESETS_BY_ID: dict[str, dict] = {p['id']: p for p in PRESET_SPECS}
FILTER_CATEGORIES = ['All', 'Recommended', 'Documentary', 'Cinema', 'Investigative', 'Archival', 'Custom LUTs']


# ==============================================================================
# GENUINE 3D COLOUR SCIENCE & `.cube` GENERATION
# ==============================================================================

def _filmic_curve(x: np.ndarray, contrast: float, pivot: float, toe: float, shoulder: float, black_floor: float) -> np.ndarray:
    """Smooth filmic S-curve with toe & shoulder rolloff that never crushes blacks or clips highlights."""
    eps = 1e-6
    xc = np.clip(x, 0.0, 1.0)
    # Anchored contrast curve around pivot
    low = np.where(
        xc <= pivot,
        pivot * np.power(np.maximum(xc / max(eps, pivot), 0.0), contrast),
        1.0 - (1.0 - pivot) * np.power(np.maximum((1.0 - xc) / max(eps, 1.0 - pivot), 0.0), contrast),
    )
    # Soft toe recovery (protects shadow detail) & soft shoulder roll-off (protects highlight detail)
    if toe > 0.001:
        toe_lift = toe * 0.14 * np.exp(-xc * 6.5) * (1.0 - xc)
        low = low + toe_lift
    if shoulder > 0.001:
        hi_mask = np.clip((xc - 0.65) / 0.35, 0.0, 1.0)
        low = low - shoulder * 0.10 * (hi_mask ** 2)
    if black_floor > 0.0005:
        low = black_floor + low * (1.0 - black_floor)
    return np.clip(low, 0.0, 1.0)


def _skin_mask(rgb: np.ndarray) -> np.ndarray:
    """Smooth [0..1] weight isolating natural human skin chromaticity (hue ~15°..46°, moderate chroma)."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    chroma = mx - mn
    # Skin sits where R > G > B with warm orange-peach hue
    eps = 1e-6
    hue_deg = np.where(
        chroma > 0.02,
        np.mod(60.0 * ((g - b) / np.maximum(chroma, eps)), 360.0),
        -100.0,
    )
    # Gaussian bell centered at ~27 deg (natural skin vector across light to dark skin tones!)
    hue_w = np.exp(-0.5 * ((hue_deg - 27.0) / 14.0) ** 2)
    sat_v = chroma / np.maximum(mx, 0.05)
    sat_w = np.clip((sat_v - 0.06) / 0.12, 0.0, 1.0) * np.clip((0.78 - sat_v) / 0.22, 0.0, 1.0)
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    luma_w = np.clip((luma - 0.05) / 0.10, 0.0, 1.0) * np.clip((0.95 - luma) / 0.12, 0.0, 1.0)
    return np.clip(hue_w * sat_w * luma_w, 0.0, 1.0)


def _evaluate_preset_math(rgb: np.ndarray, spec: dict) -> np.ndarray:
    """Apply genuine multi-stage colour grading math to an array of sRGB [0..1] triplets."""
    orig = np.clip(rgb.astype(np.float32), 0.0, 1.0)
    skin_w = _skin_mask(orig) * float(spec.get('skin_protect', 0.0))

    # Stage 1: 3x3 Print/Film Cross-Talk Matrix
    mat = np.asarray(spec['matrix'], dtype=np.float32)
    x = np.tensordot(orig, mat.T, axes=([-1], [0]))
    x = np.clip(x, 0.0, 1.0)

    # Stage 2: 3-Way Lift / Gamma / Gain
    lift = np.asarray(spec['lift'], dtype=np.float32)
    gamma = np.asarray(spec['gamma'], dtype=np.float32)
    gain = np.asarray(spec['gain'], dtype=np.float32)
    x = np.clip(x * gain + lift * (1.0 - x), 0.0, 1.0)
    x = np.power(np.maximum(x, 0.0), 1.0 / np.maximum(gamma, 0.2))

    # Stage 3: Filmic S-Curve (Toe & Shoulder)
    x = _filmic_curve(
        x,
        contrast=float(spec['contrast']),
        pivot=float(spec['pivot']),
        toe=float(spec['toe']),
        shoulder=float(spec['shoulder']),
        black_floor=float(spec.get('black_floor', 0.0)),
    )

    # Stage 4: Luminance-Weighted Shadow / Highlight Split Toning
    luma = (0.2126 * x[..., 0] + 0.7152 * x[..., 1] + 0.0722 * x[..., 2])[..., None]
    sh_w = np.power(1.0 - luma, 1.8) * (1.0 - 0.4 * luma)
    hi_w = np.power(luma, 1.7)
    sh_tint = np.asarray(spec['shadow_tint'], dtype=np.float32)
    hi_tint = np.asarray(spec['highlight_tint'], dtype=np.float32)
    x = np.clip(x + sh_w * sh_tint + hi_w * hi_tint, 0.0, 1.0)

    # Stage 5: Selective Saturation (vibrance-weighted so near-clipped colours never blow out)
    sat = float(spec['sat'])
    luma2 = (0.2126 * x[..., 0] + 0.7152 * x[..., 1] + 0.0722 * x[..., 2])[..., None]
    if abs(sat - 1.0) > 1e-4:
        chroma_cur = np.max(x, axis=-1, keepdims=True) - np.min(x, axis=-1, keepdims=True)
        eff_sat = sat if sat <= 1.0 else (1.0 + (sat - 1.0) * (1.0 - 0.55 * chroma_cur))
        x = np.clip(luma2 + (x - luma2) * eff_sat, 0.0, 1.0)

    # Stage 6: Silver-Retention Bleach-Bypass Luminance Blend
    luma_mix = float(spec.get('luma_mix', 0.0))
    if luma_mix > 0.001:
        silver = _filmic_curve(luma2, 1.22, 0.45, 0.08, 0.14, 0.0)
        # Overlay-like silver retention blend
        over = np.where(luma2 < 0.5, 2.0 * x * silver, 1.0 - 2.0 * (1.0 - x) * (1.0 - silver))
        x = np.clip(x * (1.0 - luma_mix) + over * luma_mix, 0.0, 1.0)

    # Stage 7: Natural Skin-Tone Hue & Saturation Protection
    if np.any(skin_w > 0.01):
        # Preserve natural skin chromaticity while keeping 65% of tonal luminance curve
        orig_curved = _filmic_curve(orig, min(1.10, float(spec['contrast'])), 0.45, 0.06, 0.10, float(spec.get('black_floor', 0.0)) * 0.5)
        sw = (skin_w * 0.68)[..., None]
        x = np.clip(x * (1.0 - sw) + orig_curved * sw, 0.0, 1.0)

    return np.clip(x, 0.0, 1.0).astype(np.float32)


def _write_cube_file(path: Path, title: str, table: np.ndarray):
    """Write a standard Adobe/Resolve `.cube` 3D LUT (`table` shape `(N, N, N, 3)` with R fastest)."""
    n = table.shape[0]
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f'TITLE "{title}"',
        f'LUT_3D_SIZE {n}',
        'DOMAIN_MIN 0.0 0.0 0.0',
        'DOMAIN_MAX 1.0 1.0 1.0',
        '',
    ]
    # Standard `.cube` order: Red changes fastest, then Green, then Blue!
    # So table[b, g, r] iterates b in 0..N-1, g in 0..N-1, r in 0..N-1.
    flat = table.reshape(-1, 3)
    lines.extend(f'{rgb[0]:.6f} {rgb[1]:.6f} {rgb[2]:.6f}' for rgb in flat)
    tmp = path.with_suffix(f'.{threading.get_ident()}.tmp')
    tmp.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    tmp.replace(path)


def parse_cube_text(text: str) -> tuple[np.ndarray, str]:
    """Parse & validate a `.cube` 3D LUT string -> `(table[B, G, R, 3] float32 in 0..1, title)`."""
    size = None
    title = 'Custom LUT'
    domain_min = np.array([0.0, 0.0, 0.0], dtype=np.float32)
    domain_max = np.array([1.0, 1.0, 1.0], dtype=np.float32)
    rows: list[tuple[float, float, float]] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#'):
            continue
        up = line.upper()
        if up.startswith('TITLE'):
            m = re.search(r'"([^"]+)"', line)
            title = m.group(1).strip() if m else line[5:].strip()
            continue
        if up.startswith('LUT_1D_SIZE'):
            raise ValueError('1D LUTs are not supported; please import a 3D .cube LUT (LUT_3D_SIZE).')
        if up.startswith('LUT_3D_SIZE'):
            parts = line.split()
            if len(parts) < 2:
                raise ValueError('Invalid LUT_3D_SIZE header in .cube file.')
            size = int(parts[1])
            if not 4 <= size <= 66:
                raise ValueError(f'LUT_3D_SIZE {size} is outside the supported 4..65 range.')
            continue
        if up.startswith('DOMAIN_MIN'):
            vals = [float(v) for v in line.split()[1:4]]
            if len(vals) == 3:
                domain_min = np.array(vals, dtype=np.float32)
            continue
        if up.startswith('DOMAIN_MAX'):
            vals = [float(v) for v in line.split()[1:4]]
            if len(vals) == 3:
                domain_max = np.array(vals, dtype=np.float32)
            continue
        if up[0].isalpha():
            continue
        parts = line.split()
        if len(parts) >= 3:
            rows.append((float(parts[0]), float(parts[1]), float(parts[2])))

    if size is None:
        raise ValueError('Missing LUT_3D_SIZE header in .cube file.')
    expected = size * size * size
    if len(rows) != expected:
        raise ValueError(f'.cube LUT declared {size}^3 = {expected} entries, but found {len(rows)}.')

    arr = np.asarray(rows, dtype=np.float32)
    span = np.maximum(domain_max - domain_min, 1e-6)
    arr = np.clip((arr - domain_min) / span, 0.0, 1.0)
    # Reshape to [B, G, R, 3] because R varies fastest in `.cube`!
    return arr.reshape((size, size, size, 3)), title


@lru_cache(maxsize=64)
def _builtin_lut_table(preset_id: str) -> np.ndarray:
    """Build or load `(33, 33, 33, 3)` `[B, G, R, 3]` LUT table and ensure `.cube` file exists on disk."""
    spec = PRESETS_BY_ID[preset_id]
    BUILTIN_LUT_DIR.mkdir(parents=True, exist_ok=True)
    cube_path = BUILTIN_LUT_DIR / f'{preset_id}.cube'
    axis = np.linspace(0.0, 1.0, LUT_SIZE, dtype=np.float32)
    # Grid where index [b, g, r] holds RGB = (axis[r], axis[g], axis[b])
    bb, gg, rr = np.meshgrid(axis, axis, axis, indexing='ij')
    grid_rgb = np.stack([rr, gg, bb], axis=-1)
    table = _evaluate_preset_math(grid_rgb, spec)
    if not cube_path.is_file():
        with _LUT_LOCK:
            if not cube_path.is_file():
                _write_cube_file(cube_path, spec['name'], table)
    return table


def _load_custom_manifest() -> list[dict]:
    CUSTOM_LUT_DIR.mkdir(parents=True, exist_ok=True)
    if not CUSTOM_MANIFEST.is_file():
        return []
    try:
        data = json.loads(CUSTOM_MANIFEST.read_text(encoding='utf-8'))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_custom_manifest(items: list[dict]):
    CUSTOM_LUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CUSTOM_MANIFEST.with_suffix('.tmp')
    tmp.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding='utf-8')
    tmp.replace(CUSTOM_MANIFEST)


@lru_cache(maxsize=32)
def _custom_lut_table_cached(path_str: str, mtime_ns: int) -> np.ndarray:
    txt = Path(path_str).read_text(encoding='utf-8', errors='replace')
    table, _ = parse_cube_text(txt)
    return table


def get_lut_path_and_table(filter_id: str) -> tuple[Path, np.ndarray] | None:
    """Return `(cube_file_path, table[B, G, R, 3])` for a built-in preset or imported custom `.cube` LUT."""
    fid = str(filter_id or '').strip()
    if not fid or fid == 'none':
        return None
    if fid in PRESETS_BY_ID:
        tbl = _builtin_lut_table(fid)
        return (BUILTIN_LUT_DIR / f'{fid}.cube', tbl)
    for item in _load_custom_manifest():
        if item.get('id') == fid:
            p = CUSTOM_LUT_DIR / str(item.get('filename') or '')
            if p.is_file():
                st = p.stat()
                return (p, _custom_lut_table_cached(str(p), st.st_mtime_ns))
    return None


def import_custom_cube_lut(filename: str, raw_bytes: bytes) -> dict:
    """Validate and store a custom `.cube` LUT in the reusable cross-project LUT library."""
    if not filename.lower().endswith('.cube'):
        raise ValueError('Please choose a .cube 3D LUT file.')
    if len(raw_bytes) > 25 * 1024 * 1024:
        raise ValueError('.cube file exceeds 25 MB limit.')
    text = raw_bytes.decode('utf-8', errors='replace')
    table, parsed_title = parse_cube_text(text)

    lut_id = 'lut_' + uuid.uuid4().hex[:10]
    safe_stem = re.sub(r'[^a-zA-Z0-9_-]+', '_', Path(filename).stem).strip('_')[:40] or 'custom_lut'
    stored_name = f'{lut_id}_{safe_stem}.cube'
    CUSTOM_LUT_DIR.mkdir(parents=True, exist_ok=True)
    target = CUSTOM_LUT_DIR / stored_name
    _write_cube_file(target, parsed_title or Path(filename).stem, table)

    display_name = (parsed_title if parsed_title and parsed_title != 'Custom LUT' else Path(filename).stem).strip()[:60]
    entry = {
        'id': lut_id,
        'name': display_name or 'Custom LUT',
        'category': 'Custom LUTs',
        'description': f'Imported {table.shape[0]}×{table.shape[0]}×{table.shape[0]} 3D .cube LUT ({filename})',
        'filename': stored_name,
        'original_filename': filename,
        'lut_size': int(table.shape[0]),
        'custom': True,
    }
    with _LUT_LOCK:
        items = _load_custom_manifest()
        items.append(entry)
        _save_custom_manifest(items)
    return {**entry, 'svg_preview': svg_preview_spec(lut_id)}


def delete_custom_cube_lut(lut_id: str) -> bool:
    with _LUT_LOCK:
        items = _load_custom_manifest()
        kept = []
        removed = None
        for it in items:
            if it.get('id') == lut_id:
                removed = it
            else:
                kept.append(it)
        if not removed:
            return False
        _save_custom_manifest(kept)
        p = CUSTOM_LUT_DIR / str(removed.get('filename') or '')
        if p.is_file():
            try:
                p.unlink()
            except OSError:
                pass
        return True


# ==============================================================================
# VECTORIZED TRILINEAR 3D LUT EVALUATION & LIVE BROWSER SVG PREVIEW EXTRACTION
# ==============================================================================

def apply_lut_to_rgb_array(rgb_uint8: np.ndarray, filter_id: str, intensity_pct: float = 100.0) -> np.ndarray:
    """Apply exact trilinear 3D LUT interpolation + intensity (`0..100%`) to an `uint8` RGB image."""
    pct = max(0.0, min(100.0, float(intensity_pct)))
    if not filter_id or filter_id == 'none' or pct <= 0.05:
        return rgb_uint8
    pair = get_lut_path_and_table(filter_id)
    if pair is None:
        return rgb_uint8
    _, table = pair
    n = table.shape[0]
    scale = float(n - 1)

    img = rgb_uint8.astype(np.float32) * (1.0 / 255.0)
    r = np.clip(img[..., 0] * scale, 0.0, scale)
    g = np.clip(img[..., 1] * scale, 0.0, scale)
    b = np.clip(img[..., 2] * scale, 0.0, scale)

    r0 = np.floor(r).astype(np.int32)
    g0 = np.floor(g).astype(np.int32)
    b0 = np.floor(b).astype(np.int32)
    r1 = np.minimum(r0 + 1, n - 1)
    g1 = np.minimum(g0 + 1, n - 1)
    b1 = np.minimum(b0 + 1, n - 1)

    fr = (r - r0)[..., None]
    fg = (g - g0)[..., None]
    fb = (b - b0)[..., None]

    # Table is indexed [B, G, R, 3]
    c000 = table[b0, g0, r0]
    c001 = table[b0, g0, r1]
    c010 = table[b0, g1, r0]
    c011 = table[b0, g1, r1]
    c100 = table[b1, g0, r0]
    c101 = table[b1, g0, r1]
    c110 = table[b1, g1, r0]
    c111 = table[b1, g1, r1]

    c00 = c000 + fr * (c001 - c000)
    c01 = c010 + fr * (c011 - c010)
    c10 = c100 + fr * (c101 - c100)
    c11 = c110 + fr * (c111 - c110)

    c0 = c00 + fg * (c01 - c00)
    c1 = c10 + fg * (c11 - c10)
    graded = c0 + fb * (c1 - c0)

    if pct < 99.95:
        alpha = pct * 0.01
        graded = img * (1.0 - alpha) + graded * alpha

    return np.clip(np.rint(graded * 255.0), 0, 255).astype(np.uint8)


@lru_cache(maxsize=64)
def svg_preview_spec(filter_id: str) -> dict:
    """Derive a faithful real-time browser `<svg><filter>` (`feColorMatrix` + 17-stop `feComponentTransfer`)
    directly from the 3D LUT table so 60fps HTML5 `<video>` preview matches FFmpeg `lut3d` export!
    """
    pair = get_lut_path_and_table(filter_id)
    if pair is None:
        return {
            'matrix': [1, 0, 0, 0, 0,  0, 1, 0, 0, 0,  0, 0, 1, 0, 0,  0, 0, 0, 1, 0],
            'r_table': [round(i / 16.0, 4) for i in range(17)],
            'g_table': [round(i / 16.0, 4) for i in range(17)],
            'b_table': [round(i / 16.0, 4) for i in range(17)],
        }
    _, table = pair
    n = table.shape[0]
    # 1. Sample neutral ramp (R=G=B = 0..1 across 17 stops) for exact tonal curve + split-toning!
    stops = np.linspace(0.0, 1.0, 17, dtype=np.float32)
    neutral_img = np.stack([stops, stops, stops], axis=-1)[None, :, :]
    neutral_u8 = np.clip(np.rint(neutral_img * 255.0), 0, 255).astype(np.uint8)
    graded_neutral = apply_lut_to_rgb_array(neutral_u8, filter_id, 100.0)[0].astype(np.float32) / 255.0

    # 2. Estimate cross-channel saturation / monochrome matrix around mid-grey (0.5, 0.5, 0.5)
    mid = n // 2
    hi = min(n - 1, int(round(n * 0.75)))
    lo = max(0, int(round(n * 0.25)))
    step_in = (hi - lo) / float(n - 1)
    # Partial derivatives wrt R, G, B around midtone
    dr = (table[mid, mid, hi] - table[mid, mid, lo]) / max(step_in, 1e-4)
    dg = (table[mid, hi, mid] - table[mid, lo, mid]) / max(step_in, 1e-4)
    db = (table[hi, mid, mid] - table[lo, mid, mid]) / max(step_in, 1e-4)
    # Normalize each output channel's row sum to 1.0 so neutral ramp stays controlled by feComponentTransfer!
    J = np.stack([dr, dg, db], axis=1)  # shape (3_out, 3_in)
    row_sums = J.sum(axis=1, keepdims=True)
    J_norm = np.where(np.abs(row_sums) > 0.05, J / np.maximum(row_sums, 0.05), np.eye(3))
    J_norm = np.clip(J_norm, -0.5, 1.5)
    # Re-normalize row sums strictly to 1.0 so greys map to greys before the RGB curves apply split-toning!
    for r_i in range(3):
        s_row = float(J_norm[r_i].sum())
        if abs(s_row) > 1e-4:
            J_norm[r_i] /= s_row
        else:
            J_norm[r_i] = np.eye(3)[r_i]

    mat20 = [
        round(float(J_norm[0, 0]), 4), round(float(J_norm[0, 1]), 4), round(float(J_norm[0, 2]), 4), 0, 0,
        round(float(J_norm[1, 0]), 4), round(float(J_norm[1, 1]), 4), round(float(J_norm[1, 2]), 4), 0, 0,
        round(float(J_norm[2, 0]), 4), round(float(J_norm[2, 1]), 4), round(float(J_norm[2, 2]), 4), 0, 0,
        0, 0, 0, 1, 0,
    ]
    return {
        'matrix': mat20,
        'r_table': [round(float(v), 4) for v in graded_neutral[:, 0]],
        'g_table': [round(float(v), 4) for v in graded_neutral[:, 1]],
        'b_table': [round(float(v), 4) for v in graded_neutral[:, 2]],
    }


def list_all_filters() -> list[dict]:
    """Return all built-in professional presets + imported custom `.cube` LUTs with live SVG preview data."""
    # Ensure all 15 built-in `.cube` LUT files exist
    out = []
    for spec in PRESET_SPECS:
        _builtin_lut_table(spec['id'])
        out.append({
            'id': spec['id'],
            'name': spec['name'],
            'category': spec['category'],
            'description': spec['description'],
            'custom': False,
            'svg_preview': svg_preview_spec(spec['id']),
        })
    for c_it in _load_custom_manifest():
        fid = c_it.get('id')
        if fid and get_lut_path_and_table(fid) is not None:
            out.append({
                **c_it,
                'custom': True,
                'svg_preview': svg_preview_spec(fid),
            })
    return out


# ==============================================================================
# FFMPEG FILTER GRAPH BUILDER & SCENE RESOLUTION
# ==============================================================================

def normalize_filter_spec(raw: dict | None) -> dict | None:
    if not isinstance(raw, dict):
        return None
    fid = str(raw.get('id') or '').strip()
    if not fid or fid == 'none':
        return None
    if get_lut_path_and_table(fid) is None:
        return None
    try:
        intensity = max(0, min(100, int(round(float(raw.get('intensity', 100))))))
    except (TypeError, ValueError):
        intensity = 100
    if intensity <= 0:
        return None
    return {
        'id': fid,
        'intensity': intensity,
        'manual': bool(raw.get('manual', True)),
    }


def resolve_scene_filter(scene: dict | None, project: dict | None) -> dict | None:
    """Resolve effective colour filter for a single scene (per-scene overrides project-wide footage filter)."""
    if isinstance(scene, dict) and 'color_filter' in scene:
        # Explicit `None` or `{'id': 'none'}` on a scene disables any project-wide filter on that scene!
        if scene['color_filter'] is None or (isinstance(scene['color_filter'], dict) and str(scene['color_filter'].get('id') or 'none') == 'none'):
            return None
        sc_f = normalize_filter_spec(scene.get('color_filter'))
        if sc_f:
            return sc_f
    glob = (project or {}).get('global_color_filter')
    if isinstance(glob, dict) and not glob.get('apply_to_overlays', False):
        return normalize_filter_spec(glob)
    return None


def resolve_composition_filter(project: dict | None) -> dict | None:
    """Return full-composition filter ONLY when the user explicitly requested `apply_to_overlays: True`."""
    glob = (project or {}).get('global_color_filter')
    if isinstance(glob, dict) and glob.get('apply_to_overlays') is True:
        return normalize_filter_spec(glob)
    return None


def _ff_lut_path(path: Path) -> str:
    p = str(path.resolve()).replace('\\', '/')
    return p.replace(':', '\\:').replace("'", "\\'")


def ffmpeg_lut_filter_expr(filter_spec: dict | None, tag: str = '0') -> str:
    """Return an inline FFmpeg linear filter chain fragment applying `lut3d` + exact `0..100%` intensity."""
    norm = normalize_filter_spec(filter_spec)
    if not norm:
        return ''
    pair = get_lut_path_and_table(norm['id'])
    if pair is None:
        return ''
    cube_path, _ = pair
    esc = _ff_lut_path(cube_path)
    pct = norm['intensity']
    safe_tag = re.sub(r'[^a-zA-Z0-9_]+', '_', str(tag or '0'))
    if pct >= 100:
        return f"format=rgb24,lut3d=file='{esc}':interp=tetrahedral"
    op = pct / 100.0
    # Single-input/single-output inline filter expression using split + lut3d + blend!
    return (
        f"format=rgb24,split[_cf_orig_{safe_tag}][_cf_in_{safe_tag}];"
        f"[_cf_in_{safe_tag}]lut3d=file='{esc}':interp=tetrahedral[_cf_grd_{safe_tag}];"
        f"[_cf_orig_{safe_tag}][_cf_grd_{safe_tag}]blend=all_mode=normal:all_opacity={op:.4f}"
    )


# ==============================================================================
# CACHED THUMBNAIL GENERATION FROM SELECTED CLIP OR PHOTOGRAPH
# ==============================================================================

def _extract_source_sample_rgb(project: dict | None, root: Path | None, asset_id: str | None = None, at_s: float = 0.5, width: int = 224, height: int = 126) -> tuple[np.ndarray, str]:
    """Decode one representative `width x height` RGB thumbnail from the selected clip/photo (or fallback card)."""
    if project and root:
        assets = project.get('assets') or []
        chosen = None
        if asset_id:
            chosen = next((a for a in assets if a.get('id') == asset_id), None)
        if chosen is None and project.get('scenes'):
            first_aid = project['scenes'][0].get('asset_id')
            chosen = next((a for a in assets if a.get('id') == first_aid), None)
        if chosen is None and assets:
            chosen = assets[0]
        if chosen and chosen.get('path'):
            src = (Path(root) / chosen['path']).resolve()
            if src.is_file():
                sig = f"{chosen.get('id')}_{src.stat().st_mtime_ns}_{round(float(at_s), 1)}_{width}x{height}"
                cache_dir = Path(root) / '.cache' / 'filter-thumbs-v1'
                cache_dir.mkdir(parents=True, exist_ok=True)
                base_jpg = cache_dir / f'base_{hashlib.sha1(sig.encode()).hexdigest()[:16]}.jpg'
                if base_jpg.is_file():
                    with Image.open(base_jpg) as im:
                        return np.asarray(im.convert('RGB')), sig
                try:
                    if chosen.get('kind') == 'image' or src.suffix.lower() in {'.jpg', '.jpeg', '.png', '.webp', '.bmp'}:
                        with Image.open(src) as im:
                            rgb = im.convert('RGB')
                            iw, ih = rgb.size
                            scale = max(width / max(1, iw), height / max(1, ih))
                            nw, nh = max(width, round(iw * scale)), max(height, round(ih * scale))
                            rgb = rgb.resize((nw, nh), Image.Resampling.BILINEAR)
                            x0, y0 = (nw - width) // 2, (nh - height) // 2
                            rgb = rgb.crop((x0, y0, x0 + width, y0 + height))
                            rgb.save(base_jpg, format='JPEG', quality=88)
                            return np.asarray(rgb), sig
                    else:
                        ff = imageio_ffmpeg.get_ffmpeg_exe()
                        dur = float(chosen.get('duration') or 4.0)
                        seek = max(0.0, min(max(0.0, dur - 0.1), float(at_s)))
                        raw = subprocess.run([
                            ff, '-hide_banner', '-loglevel', 'error', '-nostdin',
                            '-ss', f'{seek:.3f}', '-i', str(src), '-frames:v', '1',
                            '-vf', f'scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}',
                            '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-',
                        ], capture_output=True, timeout=15)
                        if raw.returncode == 0 and len(raw.stdout) >= width * height * 3:
                            arr = np.frombuffer(raw.stdout[:width * height * 3], dtype=np.uint8).reshape((height, width, 3))
                            Image.fromarray(arr, 'RGB').save(base_jpg, format='JPEG', quality=88)
                            return arr, sig
                except Exception:
                    pass

    # Fallback synthetic cinematic test chart (warm portrait tone + cool sky/shadow gradient)
    yy, xx = np.meshgrid(np.linspace(0, 1, height, dtype=np.float32), np.linspace(0, 1, width, dtype=np.float32), indexing='ij')
    r = np.clip(0.18 + 0.55 * xx + 0.22 * (1.0 - yy), 0, 1)
    g = np.clip(0.20 + 0.42 * xx + 0.20 * (1.0 - yy), 0, 1)
    b = np.clip(0.26 + 0.28 * (1.0 - xx) + 0.34 * (1.0 - yy), 0, 1)
    arr = np.clip(np.stack([r, g, b], axis=-1) * 255.0, 0, 255).astype(np.uint8)
    return arr, f'fallback_{width}x{height}'


def render_filter_thumbnail_jpeg(
    filter_id: str,
    project: dict | None = None,
    root: Path | None = None,
    asset_id: str | None = None,
    at_s: float = 0.5,
    intensity: float = 100.0,
    width: int = 224,
    height: int = 126,
) -> bytes:
    """Render & disk-cache a crisp JPEG thumbnail showing `filter_id` on the selected clip/photo."""
    base_rgb, base_sig = _extract_source_sample_rgb(project, root, asset_id=asset_id, at_s=at_s, width=width, height=height)
    cache_dir = (Path(root) / '.cache' / 'filter-thumbs-v1') if root else (BUILTIN_LUT_DIR / '.thumb_cache')
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(f'{base_sig}|{filter_id}|{int(round(intensity))}'.encode()).hexdigest()[:20]
    jpg_path = cache_dir / f'th_{key}.jpg'
    if jpg_path.is_file():
        return jpg_path.read_bytes()

    graded = apply_lut_to_rgb_array(base_rgb, filter_id, intensity_pct=intensity)
    buf = io.BytesIO()
    Image.fromarray(graded, 'RGB').save(buf, format='JPEG', quality=86)
    data = buf.getvalue()
    try:
        jpg_path.write_bytes(data)
    except OSError:
        pass
    return data


# ==============================================================================
# MASTER EDITORIAL INTELLIGENCE — CONTEXT-AWARE FILTER RECOMMENDATIONS
# ==============================================================================

_AUTHENTICITY_SENSITIVE_RE = re.compile(
    r'\b(?:interview|sound[_\s-]?bite|testimony|deposition|courtroom|hearing|arraignment|'
    r'bodycam|cctv|surveillance|911|evidence|exhibit|autopsy|forensic\s+photo|mugshot|sworn)\b',
    re.I,
)
_ARCHIVAL_RE = re.compile(r'\b(?:19\d\d|200\d|archival|archive|newspaper|clipping|historical|yearbook|vintage|old\s+photo)\b', re.I)
_NIGHT_RE = re.compile(r'\b(?:night|midnight|2\s*a\.?m|3\s*a\.?m|dark|streetlight|headlight|parking\s+lot|alley|late\s+evening)\b', re.I)
_TENSION_RE = re.compile(r'\b(?:vanished|disappeared|murder|killed|blood|suspect|contradict|lied|secret|turning\s+point|alibi)\b', re.I)
_WARM_HUMAN_RE = re.compile(r'\b(?:family|mother|father|home|childhood|community|remembered|loved|friend|morning)\b', re.I)


def inspect_frame_characteristics(rgb: np.ndarray) -> dict:
    """Measure real lighting & colour metrics from an RGB frame array."""
    f = rgb.astype(np.float32) / 255.0
    luma = 0.2126 * f[..., 0] + 0.7152 * f[..., 1] + 0.0722 * f[..., 2]
    mean_luma = float(luma.mean())
    p05, p95 = float(np.percentile(luma, 5)), float(np.percentile(luma, 95))
    dyn_range = p95 - p05
    shadow_frac = float((luma < 0.22).mean())
    chroma = np.max(f, axis=-1) - np.min(f, axis=-1)
    mean_sat = float((chroma / np.maximum(np.max(f, axis=-1), 0.04)).mean())
    # Positive = warm (red/amber > blue), negative = cool
    warmth = float((f[..., 0] - f[..., 2]).mean())
    skin_frac = float((_skin_mask(f) > 0.25).mean())
    return {
        'mean_luma': round(mean_luma, 3),
        'dynamic_range': round(dyn_range, 3),
        'shadow_fraction': round(shadow_frac, 3),
        'mean_saturation': round(mean_sat, 3),
        'warmth': round(warmth, 3),
        'skin_fraction': round(skin_frac, 3),
        'lighting': 'low_light' if mean_luma < 0.27 or shadow_frac > 0.55 else ('bright' if mean_luma > 0.68 else 'balanced'),
    }


def recommend_filters_for_project(project: dict, root: Path | None) -> dict:
    """Analyse scenes + narration + pixel characteristics to produce context-aware recommendations.

    Rules:
      * Never forces filters onto every visual.
      * Preserves authenticity of interviews, soundbites, courtroom footage, & forensic evidence.
      * Keeps colour grading consistent across related scenes sharing the same source/environment.
      * Manual selections (`scene['color_filter']['manual'] == True`) always take priority!
    """
    scenes = project.get('scenes') or []
    assets_by_id = {a.get('id'): a for a in (project.get('assets') or []) if a.get('id')}
    srt_blocks = ((project.get('srt') or {}).get('blocks') or [])

    scene_recs: list[dict] = []
    env_memory: dict[str, tuple[str, int, str]] = {}

    for idx, sc in enumerate(scenes):
        sid = sc.get('id') or f'scene_{idx}'
        aid = sc.get('asset_id')
        asset = assets_by_id.get(aid) or {}
        plan_row = sc.get('plan_row') or {}

        # Gather editorial text context for this shot
        cue_nums = set(plan_row.get('srt_blocks') or sc.get('srt_blocks') or [])
        cue_text = ' '.join(b.get('text', '') for b in srt_blocks if b.get('number') in cue_nums)
        meta_text = ' '.join(str(x or '') for x in (
            asset.get('original_name'), asset.get('name'),
            plan_row.get('continuity'), plan_row.get('shot_id'),
            plan_row.get('notes'), sc.get('emotion'), sc.get('purpose'),
            cue_text,
        ))

        is_bite = bool(plan_row.get('bite_id') or 'sound-bite' in str(plan_row.get('continuity') or '').lower())
        is_sensitive = is_bite or bool(_AUTHENTICITY_SENSITIVE_RE.search(meta_text))

        sample_rgb, _ = _extract_source_sample_rgb(project, root, asset_id=aid, at_s=float(sc.get('in_s') or 0.5), width=160, height=90)
        metrics = inspect_frame_characteristics(sample_rgb)

        existing = sc.get('color_filter')
        is_manual = isinstance(existing, dict) and bool(existing.get('manual', True))

        if is_sensitive:
            # Authenticity guardrail: keep original or ultra-gentle broadcast clarity only!
            if metrics['dynamic_range'] < 0.42:
                rec_id, rec_int = 'clean_neutral', 45
                reason = 'Authenticity protected (interview / evidence / courtroom): subtle Rec.709 clarity only; original colours preserved.'
            else:
                rec_id, rec_int = 'none', 0
                reason = 'Authenticity protected (interview / evidence / courtroom): kept ungraded so original source material is unaltered.'
            protected = True
        elif aid and aid in env_memory:
            # Maintain visual consistency across cuts from the same source environment!
            rec_id, rec_int, base_reason = env_memory[aid]
            reason = f'Matched to related {asset.get("original_name") or "environment"} footage ({base_reason})'
            protected = False
        else:
            protected = False
            if _ARCHIVAL_RE.search(meta_text) or (asset.get('kind') == 'image' and metrics['mean_saturation'] < 0.16):
                rec_id, rec_int = ('silver_screen', 72) if metrics['mean_saturation'] < 0.10 else ('archival_film', 68)
                reason = 'Archival / historical still context detected — gentle reversal-stock tone without obscuring detail.'
            elif metrics['lighting'] == 'low_light' or _NIGHT_RE.search(meta_text):
                rec_id, rec_int = 'night_investigation', 74
                reason = f"Low-light nocturnal scene (luma {metrics['mean_luma']:.2f}) — lifts shadow visibility cleanly without noise bloom."
            elif _TENSION_RE.search(meta_text):
                rec_id, rec_int = ('moody_teal', 66) if metrics['warmth'] >= 0 else ('cold_case', 64)
                reason = 'Investigative tension beat — restrained atmospheric shadow separation with protected midtones.'
            elif _WARM_HUMAN_RE.search(meta_text) and metrics['skin_fraction'] > 0.04:
                rec_id, rec_int = 'warm_cinema', 62
                reason = 'Human / biographical beat with warm skin presence — soft tungsten cinema roll-off.'
            elif metrics['dynamic_range'] > 0.62 and metrics['mean_saturation'] > 0.22:
                rec_id, rec_int = 'cinema_2383', 65
                reason = 'Wide-latitude exterior / B-roll — filmic 2383 S-curve balances highlights and shadow depth.'
            else:
                rec_id, rec_int = 'natural_documentary', 60
                reason = 'Balanced documentary coverage — natural broadcast micro-contrast and faithful colour.'

            if aid:
                env_memory[aid] = (rec_id, rec_int, PRESETS_BY_ID.get(rec_id, {}).get('name', rec_id))

        scene_recs.append({
            'scene_id': sid,
            'scene_index': idx,
            'shot_label': plan_row.get('shot_id') or f'Shot {idx + 1}',
            'asset_id': aid,
            'recommended_filter': rec_id,
            'recommended_name': 'Original (Ungraded)' if rec_id == 'none' else PRESETS_BY_ID.get(rec_id, {}).get('name', rec_id),
            'recommended_intensity': rec_int,
            'authenticity_protected': protected,
            'manual_override_active': is_manual,
            'current_filter': existing.get('id') if isinstance(existing, dict) else 'none',
            'reason': reason,
            'metrics': metrics,
        })

    # Compute top 4 recommended presets for the currently active/overall project
    counts: dict[str, int] = {}
    for r in scene_recs:
        fid = r['recommended_filter']
        if fid and fid != 'none':
            counts[fid] = counts.get(fid, 0) + 1
    top_ids = [k for k, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:4]]
    if 'natural_documentary' not in top_ids:
        top_ids.insert(0, 'natural_documentary')

    return {
        'top_preset_ids': top_ids[:4],
        'protected_scene_count': sum(1 for r in scene_recs if r['authenticity_protected']),
        'scenes': scene_recs,
    }
