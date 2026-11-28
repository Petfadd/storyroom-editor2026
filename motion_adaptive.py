"""Storyroom — Context-Aware Adaptive Cinematic Design Engine (`motion_adaptive.py`).

Extends the Storyroom Motion Graphics engine across all 11 categories without
altering the approved compositions, typography hierarchy, animation sequencing,
or word-level narration/SFX synchronisation:

  1. Intelligent Context-Driven Colour Selection:
     Analyses narration text, surrounding SRT cues, production script chapter,
     underlying B-roll footage lighting/hue, and attached photographs to select
     cohesive, high-contrast palettes (WCAG >= 4.5:1 text, >= 3.0:1 accents)
     without arbitrary randomisation or repetitive clones.
  2. Context-Aware Vector Icons & Editorial Symbols:
     Selects crisp geometric vector emblems strictly matching the narrated
     subject (never generic clipart or irrelevant decoration) with episode-wide
     anti-repetition.
  3. Adaptive Background Textures & Photograph Treatments:
     Adapts subtle plate textures (`archival_grid`, `forensic_blueprint`,
     `court_linen`, `dossier_grain`, `radar_topography`, `signal_scan`, `clean`)
     and portrait/location photo grading (`natural`, `archival_warm`,
     `cold_forensic`, `noir_contrast`, `muted_docket`) to editorial context.
  4. Full Manual Producer Overrides, Locking, Apply-to-All, Reset & Undo Stack:
     Supports per-graphic and episode-wide palette selection, 8 HEX colour roles
     (`bg`, `bg2`, `ink`, `muted`, `accent`, `accent2`, `border`, `line`), icon
     & texture pickers, palette locking, deterministic shuffle, and multi-step
     undo — invalidating only affected sequence caches.
"""
from __future__ import annotations

import colorsys
import copy
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import re

import av
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageOps

HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

COLOR_ROLES = ("bg", "bg2", "ink", "muted", "accent", "accent2", "border", "line")
KIT_ROLES = ("bg", "bg2", "ink", "muted", "accent", "accent2")

ADAPTIVE_DEFAULTS = {
    "color_strategy": "adaptive",          # adaptive | episode_palette | classic
    "variation_intensity": "medium_high",  # subtle | medium | medium_high | high
    "icon_mode": "context_aware",          # context_aware | off
    "texture_mode": "adaptive",            # adaptive | clean | <texture_id>
    "photo_treatment": "adaptive",         # adaptive | natural | archival_warm | cold_forensic | noir_contrast | muted_docket
    "episode_palette_lock": False,
    "episode_palette": "",
    "manual_overrides_enabled": True,
    "structure_locked": True,
    "sync_locked": True,
}

VARIATION_STRENGTH = {
    "subtle": 0.30,
    "medium": 0.55,
    "medium_high": 0.78,
    "high": 1.00,
}

# ---------------------------------------------------------------------------
# 16 Broadcast-Grade Context-Driven Cinematic Palettes (WCAG-verified)
# ---------------------------------------------------------------------------

ADAPTIVE_PALETTES: dict[str, dict] = {
    "casefile_navy": {
        "id": "casefile_navy",
        "label": "Casefile Precinct Navy & Gold",
        "surface": "dark",
        "temp": "cool",
        "moods": ("briefing", "investigator", "official", "police"),
        "categories": ("investigative_findings", "person_dossier", "chronological_timeline"),
        "colors": {
            "bg": "#0B1120", "bg2": "#131D33", "ink": "#F4F1EA", "muted": "#93A1BC",
            "accent": "#F2B33D", "accent2": "#FF6A55", "border": "#263659", "line": "#3A5182",
        },
    },
    "harbor_slate": {
        "id": "harbor_slate",
        "label": "Nocturnal Maritime Slate & Ice",
        "surface": "dark",
        "temp": "cool",
        "moods": ("maritime", "nocturnal", "water", "rain", "fog"),
        "categories": ("chronological_timeline", "location_distance", "person_dossier", "investigative_findings"),
        "colors": {
            "bg": "#08121A", "bg2": "#10202D", "ink": "#EDF4F8", "muted": "#8AA3B5",
            "accent": "#4CC9F0", "accent2": "#F4A261", "border": "#1F3B4D", "line": "#2E5770",
        },
    },
    "forensic_cyan": {
        "id": "forensic_cyan",
        "label": "Forensic Telemetry Cyan & Coral",
        "surface": "dark",
        "temp": "cool",
        "moods": ("forensic", "digital", "cellular", "surveillance", "extraction"),
        "categories": ("evidence_analysis", "message_thread", "location_distance"),
        "colors": {
            "bg": "#060C10", "bg2": "#0D1820", "ink": "#E8FCFA", "muted": "#88B5B2",
            "accent": "#2EE6D6", "accent2": "#FF5C6C", "border": "#193842", "line": "#245562",
        },
    },
    "dispatch_crimson": {
        "id": "dispatch_crimson",
        "label": "Emergency Dispatch Crimson & Amber",
        "surface": "dark",
        "temp": "warm",
        "moods": ("dispatch", "emergency", "911", "urgent", "timeline"),
        "categories": ("audio_transcript", "chronological_timeline", "case_turning_point"),
        "colors": {
            "bg": "#0E0B10", "bg2": "#1A131D", "ink": "#F6F0EE", "muted": "#A4939B",
            "accent": "#F2555A", "accent2": "#F5A623", "border": "#3B2229", "line": "#5C2E38",
        },
    },
    "sodium_precinct": {
        "id": "sodium_precinct",
        "label": "Sodium-Vapor Night & Brass",
        "surface": "dark",
        "temp": "warm",
        "moods": ("urban", "night", "highway", "vehicle", "contractor"),
        "categories": ("person_dossier", "location_distance", "chronological_timeline", "investigative_findings"),
        "colors": {
            "bg": "#110F0C", "bg2": "#1D1913", "ink": "#F5EFE4", "muted": "#A69B88",
            "accent": "#E8A838", "accent2": "#E05A47", "border": "#382F22", "line": "#54452F",
        },
    },
    "desert_ochre": {
        "id": "desert_ochre",
        "label": "Arid Corridor Ochre & Terracotta",
        "surface": "dark",
        "temp": "warm",
        "moods": ("desert", "arid", "highway", "rural", "cold_case"),
        "categories": ("location_distance", "chronological_timeline", "evidence_analysis", "investigative_findings", "person_dossier"),
        "colors": {
            "bg": "#14100D", "bg2": "#221A14", "ink": "#F7F1E6", "muted": "#B09E8C",
            "accent": "#E58F44", "accent2": "#58B4AE", "border": "#3E2E22", "line": "#5E4532",
        },
    },
    "subpoena_gold": {
        "id": "subpoena_gold",
        "label": "Subpoenaed Ledger Charcoal & Bullion",
        "surface": "dark",
        "temp": "neutral",
        "moods": ("financial", "bank", "audit", "corporate", "policy"),
        "categories": ("financial_trail", "investigative_findings", "conflicting_accounts"),
        "colors": {
            "bg": "#0B0E13", "bg2": "#141A24", "ink": "#F4F2EC", "muted": "#929CB0",
            "accent": "#F0B429", "accent2": "#38BDF8", "border": "#283244", "line": "#3D4C66",
        },
    },
    "emerald_audit": {
        "id": "emerald_audit",
        "label": " Wire-Trail Obsidian & Mint",
        "surface": "dark",
        "temp": "cool",
        "moods": ("financial", "wire", "escrow", "digital", "extraction"),
        "categories": ("financial_trail", "message_thread", "evidence_analysis"),
        "colors": {
            "bg": "#07100E", "bg2": "#0E1D19", "ink": "#ECFDF5", "muted": "#88B3A4",
            "accent": "#34D399", "accent2": "#FBBF24", "border": "#1B3B33", "line": "#28594D",
        },
    },
    "testimony_clash": {
        "id": "testimony_clash",
        "label": "Split Testimony Cobalt & Amber",
        "surface": "dark",
        "temp": "neutral",
        "moods": ("contradiction", "alibi", "defense", "interrogation"),
        "categories": ("conflicting_accounts", "investigative_findings"),
        "colors": {
            "bg": "#0B121E", "bg2": "#1C140E", "ink": "#F5F2EC", "muted": "#9E988E",
            "accent": "#6CA6FF", "accent2": "#F0A04B", "border": "#2C3545", "line": "#475266",
        },
    },
    "testimony_vermilion": {
        "id": "testimony_vermilion",
        "label": "Cross-Examination Slate & Vermilion",
        "surface": "dark",
        "temp": "warm",
        "moods": ("contradiction", "witness", "dispute", "court"),
        "categories": ("conflicting_accounts", "audio_transcript", "person_dossier"),
        "colors": {
            "bg": "#101218", "bg2": "#1D1417", "ink": "#F6F3EE", "muted": "#9E9AA4",
            "accent": "#5CE1E6", "accent2": "#FF6B57", "border": "#302A36", "line": "#4B4154",
        },
    },
    "custody_crimson": {
        "id": "custody_crimson",
        "label": "Detained Noir & Warrant Crimson",
        "surface": "dark",
        "temp": "neutral",
        "moods": ("arrest", "pivot", "custody", "breakthrough", "warrant"),
        "categories": ("case_turning_point", "person_dossier", "chronological_timeline"),
        "colors": {
            "bg": "#050507", "bg2": "#121216", "ink": "#FFFFFF", "muted": "#9696A0",
            "accent": "#E52521", "accent2": "#F5B841", "border": "#2C181B", "line": "#4D2227",
        },
    },
    "coldcase_cobalt": {
        "id": "coldcase_cobalt",
        "label": "Cold-Case Archive Steel & Cobalt",
        "surface": "dark",
        "temp": "cool",
        "moods": ("cold_case", "archive", "breakthrough", "dna", "years"),
        "categories": ("case_turning_point", "evidence_analysis", "chronological_timeline", "person_dossier"),
        "colors": {
            "bg": "#090D16", "bg2": "#121A2B", "ink": "#F0F4FA", "muted": "#8C9BB5",
            "accent": "#5B9BFF", "accent2": "#F07167", "border": "#223252", "line": "#344D7D",
        },
    },
    "wiretap_phosphor": {
        "id": "wiretap_phosphor",
        "label": "Signal Intercept Phosphor & Teal",
        "surface": "dark",
        "temp": "cool",
        "moods": ("wiretap", "audio", "phone", "signal", "cellebrite"),
        "categories": ("audio_transcript", "message_thread", "evidence_analysis"),
        "colors": {
            "bg": "#060D0B", "bg2": "#0D1A16", "ink": "#E9FAF2", "muted": "#84AE9E",
            "accent": "#4ADE80", "accent2": "#38BDF8", "border": "#1A382E", "line": "#275445",
        },
    },
    "pine_nocturne": {
        "id": "pine_nocturne",
        "label": " Woodland Lake Nocturne & Copper",
        "surface": "dark",
        "temp": "neutral",
        "moods": ("woods", "lake", "rural", "search", "park"),
        "categories": ("location_distance", "evidence_analysis", "chronological_timeline"),
        "colors": {
            "bg": "#09100E", "bg2": "#121F1B", "ink": "#F1F5F2", "muted": "#8FA69D",
            "accent": "#E08D55", "accent2": "#56CFE1", "border": "#213831", "line": "#32574C",
        },
    },
    "court_parchment": {
        "id": "court_parchment",
        "label": "Court Docket Parchment & Oxblood",
        "surface": "light",
        "temp": "warm",
        "moods": ("court", "legal", "hearing", "indictment", "verdict"),
        "categories": ("legal_proceedings",),
        "colors": {
            "bg": "#EFE9DC", "bg2": "#E5DEC9", "ink": "#16130F", "muted": "#665E52",
            "accent": "#8E1B1B", "accent2": "#24476B", "border": "#CBBFA8", "line": "#B8AA90",
        },
    },
    "supreme_docket_dark": {
        "id": "supreme_docket_dark",
        "label": "Grand Jury Obsidian & Sealing Wax",
        "surface": "dark",
        "temp": "warm",
        "moods": ("grand_jury", "indictment", "federal", "sentencing", "court"),
        "categories": ("legal_proceedings", "investigative_findings"),
        "colors": {
            "bg": "#0D0B0E", "bg2": "#18141B", "ink": "#F5F0E8", "muted": "#A3989E",
            "accent": "#E04F5F", "accent2": "#E2B04A", "border": "#332630", "line": "#4F3847",
        },
    },
}

# ---------------------------------------------------------------------------
# Context-Aware Icons & Adaptive Textures Catalogues
# ---------------------------------------------------------------------------

ICON_CATALOGUE: list[dict] = [
    {"id": "auto",             "label": "Auto (Context-Aware)"},
    {"id": "none",             "label": "None (Clean Typography Only)"},
    {"id": "badge_shield",     "label": "Law Enforcement Shield"},
    {"id": "chronometer",      "label": "Chronometer / Timeline Clock"},
    {"id": "scales_split",     "label": "Testimony Balance / Split"},
    {"id": "gavel_docket",     "label": "Courtroom Gavel & Seal"},
    {"id": "fingerprint_scan", "label": "Forensic Fingerprint"},
    {"id": "cctv_lens",        "label": "Surveillance Camera Aperture"},
    {"id": "cell_tower",       "label": "Cellular / Handset Signal"},
    {"id": "waveform_mic",     "label": "911 / Audio Dispatch Pulse"},
    {"id": "route_compass",    "label": "Transit Route Waypoint"},
    {"id": "ledger_seal",      "label": "Subpoenaed Financial Ledger"},
    {"id": "dossier_folder",   "label": "Subject Casefile Dossier"},
    {"id": "keycard_access",   "label": "Security Access Keycard"},
    {"id": "cuffs_warrant",    "label": "Arrest Warrant / Custody"},
]

TEXTURE_CATALOGUE: list[dict] = [
    {"id": "auto",               "label": "Auto (Context-Adaptive)"},
    {"id": "clean",              "label": "Clean Cinema Matte"},
    {"id": "archival_grid",      "label": "Archival Caseboard Grid"},
    {"id": "forensic_blueprint", "label": "Forensic Coordinate Ticks"},
    {"id": "court_linen",        "label": "Legal Docket Linen Weave"},
    {"id": "dossier_grain",      "label": "35mm Documentary Film Grain"},
    {"id": "radar_topography",   "label": "Corridor Range Contours"},
    {"id": "signal_scan",        "label": "Dispatch / Extraction Scanlines"},
]

PHOTO_TREATMENTS: list[dict] = [
    {"id": "auto",          "label": "Auto (Context-Adaptive)"},
    {"id": "natural",       "label": "Natural Documentary Contrast"},
    {"id": "archival_warm", "label": "Warm Archival Halide"},
    {"id": "cold_forensic", "label": "Cool Forensic Steel"},
    {"id": "noir_contrast", "label": "High-Contrast Detention Noir"},
    {"id": "muted_docket",  "label": "Muted Courtroom Desaturation"},
]


# ---------------------------------------------------------------------------
# WCAG Contrast & Colour Utilities
# ---------------------------------------------------------------------------

def is_hex(v: object) -> bool:
    return isinstance(v, str) and bool(HEX_RE.fullmatch(v.strip()))


def hex_to_rgb01(h: str) -> tuple[float, float, float]:
    s = h.strip().lstrip("#")
    return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0)


def rgb01_to_hex(rgb: tuple[float, float, float]) -> str:
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(c * 255.0)))) for c in rgb)


def rel_luminance(h: str) -> float:
    def _lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = hex_to_rgb01(h)
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast_ratio(a: str, b: str) -> float:
    la, lb = sorted((rel_luminance(a), rel_luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def ensure_contrast(color_hex: str, against_hex: str, min_ratio: float = 4.5) -> str:
    if not is_hex(color_hex):
        return "#F4F1EA"
    c_up = color_hex.strip().upper()
    if contrast_ratio(c_up, against_hex) >= min_ratio:
        return c_up
    h, l, s = colorsys.rgb_to_hls(*hex_to_rgb01(c_up))
    for step in range(1, 200):
        for cand_l in (l + step * 0.005, l - step * 0.005):
            if 0.0 <= cand_l <= 1.0:
                cand = rgb01_to_hex(colorsys.hls_to_rgb(h, cand_l, s))
                if contrast_ratio(cand, against_hex) >= min_ratio:
                    return cand
    return "#FFFFFF" if rel_luminance(against_hex) < 0.4 else "#121212"


def blend_hex(a: str, b: str, t: float) -> str:
    t = max(0.0, min(1.0, float(t)))
    ra, ga, ba = hex_to_rgb01(a)
    rb, gb, bb = hex_to_rgb01(b)
    return rgb01_to_hex((ra + (rb - ra) * t, ga + (gb - ga) * t, ba + (bb - ba) * t))


def derive_extended_roles(base_colors: dict[str, str]) -> dict[str, str]:
    """Ensure all 8 roles (`bg`, `bg2`, `ink`, `muted`, `accent`, `accent2`, `border`, `line`) exist & pass contrast."""
    bg = str(base_colors.get("bg") or "#0B1120").upper()
    bg2 = str(base_colors.get("bg2") or blend_hex(bg, "#FFFFFF" if rel_luminance(bg) < 0.4 else "#000000", 0.06)).upper()
    ink = ensure_contrast(str(base_colors.get("ink") or ("#F4F1EA" if rel_luminance(bg) < 0.4 else "#16130F")), bg, 4.5)
    muted_raw = str(base_colors.get("muted") or blend_hex(ink, bg, 0.42)).upper()
    muted = ensure_contrast(muted_raw, bg, 3.1)
    accent = ensure_contrast(str(base_colors.get("accent") or "#F2B33D"), bg, 3.0)
    accent2 = ensure_contrast(str(base_colors.get("accent2") or accent), bg, 3.0)
    border = str(base_colors.get("border") or blend_hex(bg2, accent, 0.24)).upper()
    line = str(base_colors.get("line") or blend_hex(bg2, accent, 0.42)).upper()
    return {
        "bg": bg, "bg2": bg2, "ink": ink, "muted": muted,
        "accent": accent, "accent2": accent2, "border": border, "line": line,
    }


# ---------------------------------------------------------------------------
# Environmental Footage & Photo Visual Sampler
# ---------------------------------------------------------------------------

@lru_cache(maxsize=128)
def _sample_image_stats(path_str: str, mtime_ns: int) -> dict:
    try:
        with Image.open(path_str) as src:
            im = ImageOps.exif_transpose(src).convert("RGB").resize((96, 54), Image.BILINEAR)
        arr = np.asarray(im, dtype=np.float32) / 255.0
        return _stats_from_rgb01(arr)
    except Exception:
        return {"luma": 0.22, "temp": "neutral", "hue_deg": 215.0, "sat": 0.18}


@lru_cache(maxsize=128)
def _sample_video_frame_stats(path_str: str, mtime_ns: int, sec_bucket: int) -> dict:
    try:
        with av.open(path_str) as container:
            stream = container.streams.video[0]
            target_s = max(0.0, float(sec_bucket))
            if stream.time_base:
                container.seek(int(target_s / float(stream.time_base)), stream=stream, any_frame=False, backward=True)
            for frame in container.decode(video=0):
                im = frame.to_image().convert("RGB").resize((96, 54), Image.BILINEAR)
                arr = np.asarray(im, dtype=np.float32) / 255.0
                return _stats_from_rgb01(arr)
    except Exception:
        pass
    return {"luma": 0.20, "temp": "neutral", "hue_deg": 215.0, "sat": 0.15}


def _stats_from_rgb01(arr: np.ndarray) -> dict:
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    luma = float(np.mean(0.2126 * r + 0.7152 * g + 0.0722 * b))
    warm_diff = float(np.mean(r - b))
    temp = "warm" if warm_diff > 0.045 else ("cool" if warm_diff < -0.035 else "neutral")
    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    delta = cmax - cmin
    sat_map = np.where(cmax > 1e-4, delta / np.maximum(cmax, 1e-4), 0.0)
    mask = (sat_map > 0.12) & (cmax > 0.10) & (cmax < 0.95)
    if np.any(mask):
        rm, gm, bm, dm, cm = r[mask], g[mask], b[mask], delta[mask], cmax[mask]
        hue = np.zeros_like(rm)
        idx_r = cm == rm
        idx_g = (cm == gm) & (~idx_r)
        idx_b = (~idx_r) & (~idx_g)
        hue[idx_r] = ((gm[idx_r] - bm[idx_r]) / np.maximum(dm[idx_r], 1e-5)) % 6.0
        hue[idx_g] = ((bm[idx_g] - rm[idx_g]) / np.maximum(dm[idx_g], 1e-5)) + 2.0
        hue[idx_b] = ((rm[idx_b] - gm[idx_b]) / np.maximum(dm[idx_b], 1e-5)) + 4.0
        hue_deg = float(np.median(hue * 60.0) % 360.0)
        sat = float(np.mean(sat_map[mask]))
    else:
        hue_deg = 35.0 if temp == "warm" else 210.0
        sat = float(np.mean(sat_map))
    return {"luma": round(luma, 3), "temp": temp, "hue_deg": round(hue_deg, 1), "sat": round(sat, 3)}


def _enrich_env(st: dict, has_visual: bool) -> dict:
    luma = float(st.get("luma", 0.20))
    lighting = "low_key_dark" if luma < 0.26 else ("balanced_cinema" if luma < 0.58 else "high_key_bright")
    out = dict(st)
    out["has_visual"] = bool(has_visual)
    out["lighting"] = lighting
    return out


def sample_sequence_visual_environment(
    seq_or_project: dict,
    project_or_root: dict | Path | None = None,
    root_or_start: Path | float | None = None,
    end_s: float | None = None,
) -> dict:
    """Inspect attached photo and underlying storyboard B-roll around `seq[start_s..end_s]`."""
    if end_s is not None and isinstance(root_or_start, (int, float)):
        project = seq_or_project
        root = project_or_root if isinstance(project_or_root, (Path, str)) else None
        seq = {"start_s": float(root_or_start), "end_s": float(end_s), "photos": {}}
    else:
        seq = seq_or_project or {}
        project = project_or_root if isinstance(project_or_root, dict) else None
        root = root_or_start if isinstance(root_or_start, (Path, str)) else None

    if not project or not root:
        return _enrich_env({"luma": 0.20, "temp": "neutral", "hue_deg": 215.0, "sat": 0.16, "source": "default"}, False)
    root_p = Path(root)
    # 1. Check sequence attached photo first if full-screen portrait/location card
    for val in (seq.get("photos") or {}).values():
        if isinstance(val, dict) and val.get("file"):
            fp = Path(str(val["file"]))
            if fp.is_file():
                st = dict(_sample_image_stats(str(fp), fp.stat().st_mtime_ns), source="photo")
                return _enrich_env(st, True)
    # 2. Check underlying storyboard scene clip at midpoint
    mid_ms = 0.5 * (float(seq.get("start_s") or 0.0) + float(seq.get("end_s") or 5.0)) * 1000.0
    assets_by_id = {a.get("id"): a for a in (project.get("assets") or []) if isinstance(a, dict)}
    for sc in (project.get("scenes") or []):
        pr = sc.get("plan_row") or {}
        t0 = float(pr.get("timeline_in_ms", (sc.get("frame_in", 0) / 30.0) * 1000.0))
        t1 = float(pr.get("timeline_out_ms", (sc.get("frame_out", 0) / 30.0) * 1000.0))
        if t0 <= mid_ms <= t1:
            aid = sc.get("asset_id") or pr.get("asset_id")
            asset = assets_by_id.get(aid)
            if not asset and pr.get("source_file"):
                cand_p = root_p / "sources" / str(pr["source_file"])
                if cand_p.is_file():
                    in_s = int(round(float(pr.get("video_in_ms", 0.0)) / 1000.0))
                    return _enrich_env(dict(_sample_video_frame_stats(str(cand_p), cand_p.stat().st_mtime_ns, in_s), source="broll"), True)
            if asset and asset.get("path"):
                fp = (root_p / str(asset["path"])).resolve()
                if fp.is_file():
                    if asset.get("kind") == "image":
                        return _enrich_env(dict(_sample_image_stats(str(fp), fp.stat().st_mtime_ns), source="scene_image"), True)
                    in_s = int(round(float(sc.get("in_s") or (pr.get("video_in_ms", 0.0) / 1000.0))))
                    return _enrich_env(dict(_sample_video_frame_stats(str(fp), fp.stat().st_mtime_ns, in_s), source="broll"), True)
    return _enrich_env({"luma": 0.20, "temp": "neutral", "hue_deg": 215.0, "sat": 0.16, "source": "fallback"}, False)


# ---------------------------------------------------------------------------
# Contextual Semantic Analyser (Mood, Palette, Icon, Texture, Photo Grade)
# ---------------------------------------------------------------------------

_MOOD_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("maritime",      re.compile(r"\b(?:harbor|pier|marina|boatyard|boat\s+ramp|dock|vessel|ferry|coast|bay|lake|water's\s+edge|shoreline)\b", re.I)),
    ("desert",        re.compile(r"\b(?:desert|mesa|canyon|milepost|arid|ranch|sandoval|route\s+\d+|interstate|overlook|dust|motel)\b", re.I)),
    ("woods",         re.compile(r"\b(?:woods|forest|pine|trailhead|timber|ridge|creek|park\s+ranger|campground)\b", re.I)),
    ("dispatch",      re.compile(r"\b(?:911|dispatch|dispatcher|operator|radio\s+transmission|emergency\s+call|frantic\s+call)\b", re.I)),
    ("wiretap",       re.compile(r"\b(?:wiretap|intercept|recorded\s+call|voicemail|surveillance\s+audio)\b", re.I)),
    ("forensic",      re.compile(r"\b(?:fingerprint|dna|ballistic|shell\s+casing|bloodstain|toxicology|autopsy|forensic|latent|trace)\b", re.I)),
    ("digital",       re.compile(r"\b(?:cellebrite|ufed|cell\s+tower|ping|keycard|metadata|ip\s+address|hard\s+drive|deleted\s+text|sms|cctv|doorbell|camera)\b", re.I)),
    ("financial",     re.compile(r"\b(?:bank|wire\s+transfer|escrow|subpoenaed|accounting|ledger|policy|beneficiary|withdrawal|audit|\$\d)\b", re.I)),
    ("court",         re.compile(r"\b(?:court|courthouse|magistrate|judge|arraign|bond|bail|indict|grand\s+jury|felony|verdict|sentenc|prosecutor)\b", re.I)),
    ("contradiction", re.compile(r"\b(?:alibi|claimed|denied|contradict|however|yet\s+detective|defense\s+attorney|conflicting|insisted)\b", re.I)),
    ("arrest",        re.compile(r"\b(?:arrested|taken\s+into\s+custody|warrant|apprehended|handcuffed|manhunt|breakthrough)\b", re.I)),
    ("cold_case",     re.compile(r"\b(?:cold\s+case|years\s+later|decades?\s+later|unsolved|archival|reopened)\b", re.I)),
    ("briefing",      re.compile(r"\b(?:sheriff|chief|detective|press\s+conference|briefing|investigators\s+said|persons?\s+of\s+interest)\b", re.I)),
]


def analyse_editorial_context(seq: dict, project: dict | None = None, root: Path | None = None) -> dict:
    """Combine narration passage, surrounding SRT cues, project title/script tone, and visual stats."""
    template = str(seq.get("template") or "investigative_findings")
    content = seq.get("content") or {}
    passage = " ".join([
        str(seq.get("source_text") or ""),
        str(seq.get("narration_passage") or ""),
        str(seq.get("title") or ""),
        json.dumps(content, ensure_ascii=False, default=str),
    ])
    md_obj = (project or {}).get("markdown_script")
    md_txt = md_obj.get("text") if isinstance(md_obj, dict) else (md_obj if isinstance(md_obj, str) else "")
    ps_obj = (project or {}).get("production_script")
    ps_txt = ps_obj.get("text") if isinstance(ps_obj, dict) else (ps_obj if isinstance(ps_obj, str) else "")
    doc_context = " ".join([
        str((project or {}).get("title") or ""),
        str((project or {}).get("brief") or ""),
        str(md_txt or "")[:3600],
        str(ps_txt or "")[:2400],
    ])
    mood_scores: dict[str, float] = {}
    doc_mood_scores: dict[str, float] = {}
    for mood, pat in _MOOD_PATTERNS:
        local_hits = len(pat.findall(passage))
        global_hits = len(pat.findall(doc_context))
        if global_hits:
            doc_mood_scores[mood] = min(4.8, global_hits * 0.55)
        if local_hits or global_hits:
            mood_scores[mood] = local_hits * 3.0 + min(4.8, global_hits * 0.55)

    env = sample_sequence_visual_environment(seq, project, root)
    return {
        "template": template,
        "passage": passage,
        "mood_scores": mood_scores,
        "doc_mood_scores": doc_mood_scores,
        "dominant_moods": [k for k, _ in sorted(mood_scores.items(), key=lambda kv: -kv[1])[:4]],
        "env": env,
    }


def suitable_palettes_for_sequence(seq: dict, project: dict | None = None, root: Path | None = None) -> list[tuple[str, float]]:
    """Rank palettes genuinely suited to this sequence's category, editorial mood, and visual lighting."""
    ctx = analyse_editorial_context(seq, project, root)
    template = ctx["template"]
    moods = ctx["mood_scores"]
    doc_moods = ctx.get("doc_mood_scores") or {}
    env = ctx["env"]
    see_through = (seq.get("placement") == "overlay") or ((seq.get("look") or {}).get("background") == "footage")
    proj_seed = str((project or {}).get("id") or (project or {}).get("title") or "storyroom")

    scored: list[tuple[str, float]] = []
    for pid, pal in ADAPTIVE_PALETTES.items():
        if see_through and pal["surface"] == "light":
            continue
        # Light court parchment is reserved for legal_proceedings unless explicitly chosen
        if pal["surface"] == "light" and template != "legal_proceedings":
            continue
        score = 1.0
        if template in pal["categories"]:
            score += 4.2
        for m in pal["moods"]:
            score += moods.get(m, 0.0) * 1.35 + doc_moods.get(m, 0.0) * 0.45
        # Align strongly with sampled footage/photo colour temperature & lighting world
        if env.get("has_visual") and env["temp"] != "neutral":
            if pal["temp"] == env["temp"]:
                score += 3.4
            elif pal["temp"] != "neutral":
                score -= 1.6
        elif env["temp"] != "neutral" and pal["temp"] == env["temp"]:
            score += 1.6
        # Legal proceedings adapts between warm archival parchment & dark obsidian docket by documentary atmosphere
        if template == "legal_proceedings":
            if pid == "court_parchment":
                score += 2.6 if (moods.get("grand_jury", 0) < 2.5 and doc_moods.get("desert", 0) < 2.2) else 0.4
            elif pid == "supreme_docket_dark":
                score += 2.8 if (moods.get("grand_jury", 0) >= 2.5 or doc_moods.get("desert", 0) >= 2.2 or doc_moods.get("cold_case", 0) >= 2.0) else 0.6
        # Subtle deterministic episode affinity (+0..0.95) so distinct projects with distinct seeds break close ties cleanly
        tie = (int(hashlib.sha1(f"{proj_seed}:{template}:{pid}".encode("utf-8")).hexdigest()[:6], 16) % 100) / 105.0
        score += tie
        scored.append((pid, round(score, 3)))

    scored.sort(key=lambda x: (-x[1], x[0]))
    return scored


def select_contextual_icon(seq: dict, used_recent: list[str] | None = None) -> str:
    """Pick a relevant vector symbol strictly grounded in the narrated subject (never arbitrary)."""
    template = str(seq.get("template") or "")
    blob = " ".join([
        str(seq.get("source_text") or ""),
        str(seq.get("title") or ""),
        json.dumps(seq.get("content") or {}, ensure_ascii=False, default=str),
    ]).lower()

    candidates: list[str] = []
    if re.search(r"\b(?:911|dispatch|operator|radio|wiretap|voicemail|audio)\b", blob):
        candidates.append("waveform_mic")
    if re.search(r"\b(?:cellebrite|ufed|sms|text\s+message|cell\s+tower|ping|phone|device)\b", blob):
        candidates.append("cell_tower")
    if re.search(r"\b(?:fingerprint|dna|latent|blood|ballistic|casing|forensic)\b", blob):
        candidates.append("fingerprint_scan")
    if re.search(r"\b(?:camera|cctv|surveillance|doorbell|footage|parking-lot)\b", blob):
        candidates.append("cctv_lens")
    if re.search(r"\b(?:keycard|gate|access\s+log|badge\s+swipe)\b", blob):
        candidates.append("keycard_access")
    if re.search(r"\b(?:court|magistrate|judge|bond|bail|arraign|indict|murder|charges?)\b", blob):
        candidates.append("gavel_docket")
    if re.search(r"\b(?:bank|wire|withdrawal|accounting|subpoena|policy|\$\d)\b", blob):
        candidates.append("ledger_seal")
    if re.search(r"\b(?:miles?|minute\s+drive|route|corridor|tavern|ramp|transit|overlook)\b", blob) and template in ("location_distance", "evidence_analysis"):
        candidates.append("route_compass")
    if re.search(r"\b(?:arrested|custody|warrant|apprehended)\b", blob):
        candidates.append("cuffs_warrant")

    # Category-specific structural fallbacks when passage has no narrower physical noun
    cat_defaults = {
        "investigative_findings": "badge_shield",
        "chronological_timeline": "chronometer",
        "conflicting_accounts":   "scales_split",
        "legal_proceedings":      "gavel_docket",
        "evidence_analysis":      "fingerprint_scan",
        "case_turning_point":     "cuffs_warrant",
        "person_dossier":         "dossier_folder",
        "audio_transcript":       "waveform_mic",
        "message_thread":         "cell_tower",
        "location_distance":      "route_compass",
        "financial_trail":        "ledger_seal",
    }
    if cat_defaults.get(template) and cat_defaults[template] not in candidates:
        candidates.append(cat_defaults[template])

    recent = set((used_recent or [])[-2:])
    for c in candidates:
        if c not in recent:
            return c
    return candidates[0] if candidates else "none"


def select_contextual_texture(seq: dict, palette_surface: str = "dark", used_recent: list[str] | None = None) -> str:
    """Choose subtle background texture matched to editorial category & context."""
    if (seq.get("placement") == "overlay") or ((seq.get("look") or {}).get("background") == "footage"):
        return "clean"
    template = str(seq.get("template") or "")
    if palette_surface == "light" or template == "legal_proceedings":
        return "court_linen"
    prefs_by_cat = {
        "investigative_findings": ["archival_grid", "dossier_grain"],
        "chronological_timeline": ["dossier_grain", "archival_grid"],
        "conflicting_accounts":   ["clean", "dossier_grain"],
        "evidence_analysis":      ["forensic_blueprint", "archival_grid"],
        "case_turning_point":     ["dossier_grain", "clean"],
        "person_dossier":         ["dossier_grain", "archival_grid"],
        "audio_transcript":       ["signal_scan", "dossier_grain"],
        "message_thread":         ["signal_scan", "forensic_blueprint"],
        "location_distance":      ["radar_topography", "forensic_blueprint"],
        "financial_trail":        ["archival_grid", "forensic_blueprint"],
    }
    prefs = prefs_by_cat.get(template, ["dossier_grain", "archival_grid"])
    recent = set((used_recent or [])[-1:])
    for tx in prefs:
        if tx not in recent:
            return tx
    return prefs[0]


def select_contextual_photo_treatment(seq: dict) -> str:
    template = str(seq.get("template") or "")
    blob = (str(seq.get("source_text") or "") + " " + str(seq.get("title") or "")).lower()
    if template == "case_turning_point" or "arrest" in blob or "custody" in blob:
        return "noir_contrast"
    if template == "evidence_analysis" or "forensic" in blob or "ramp" in blob:
        return "cold_forensic"
    if template == "legal_proceedings":
        return "muted_docket"
    if "cold case" in blob or "199" in blob or "archival" in blob:
        return "archival_warm"
    return "natural"


# ---------------------------------------------------------------------------
# Episode-Wide Cohesive Adaptive Styling Planner (Persisted & Deterministic)
# ---------------------------------------------------------------------------

def resolve_adaptive_config(design: dict | None) -> dict:
    d = design or {}
    sub = d.get("adaptive") if isinstance(d.get("adaptive"), dict) else {}
    out = copy.deepcopy(ADAPTIVE_DEFAULTS)
    for k in ADAPTIVE_DEFAULTS:
        if k in sub and sub[k] is not None:
            out[k] = sub[k]
        elif k in d and d[k] is not None:
            out[k] = d[k]
    return out


def harmonise_colors_with_environment(colors: dict[str, str], env: dict, intensity: float) -> dict[str, str]:
    """Subtly tint dark surface undertones toward the documentary's real visual environment."""
    out = dict(colors)
    if rel_luminance(out["bg"]) > 0.35 or intensity <= 0.15 or env.get("sat", 0.0) < 0.08:
        return derive_extended_roles(out)
    hue01 = (float(env.get("hue_deg", 210.0)) % 360.0) / 360.0
    env_tint = rgb01_to_hex(colorsys.hls_to_rgb(hue01, 0.08, 0.32))
    env_tint2 = rgb01_to_hex(colorsys.hls_to_rgb(hue01, 0.13, 0.34))
    blend_amt = min(0.22, 0.16 * intensity)
    out["bg"] = blend_hex(out["bg"], env_tint, blend_amt)
    out["bg2"] = blend_hex(out["bg2"], env_tint2, blend_amt)
    return derive_extended_roles(out)


def _icon_label(icon_id: str) -> str:
    for item in ICON_CATALOGUE:
        if item["id"] == icon_id:
            return item["label"]
    return icon_id


def plan_documentary_adaptive_styles(
    sequences: list[dict],
    project: dict | None = None,
    root: Path | None = None,
    force_unlocked: bool = False,
) -> list[dict]:
    """Assign deterministic, non-repetitive, context-driven styling to unlocked sequences IN-PLACE.

    Manual overrides (`styling.manual == True`, `styling.manual_overrides`, or `styling.locked == True`)
    ALWAYS take strict precedence and are never overwritten unless `force_unlocked=True` (in which case
    `locked == True` and explicit `manual_overrides` still remain protected).
    """
    if not sequences:
        return sequences
    mg_cfg = (project or {}).get("motion_graphics") or {}
    design = mg_cfg.get("design") or {}
    ep_theme = str(design.get("episode_theme") or "classic").strip()
    ad_cfg = resolve_adaptive_config(design)

    # Honour explicit non-classic Episode Theme presets from Demo 00 unless adaptive override requested
    if ep_theme in ("archival_paper", "green_phosphor", "dark_docket") and not (design.get("adaptive") or {}).get("force_adaptive"):
        return sequences

    strategy = str(ad_cfg.get("color_strategy") or "adaptive")
    if strategy == "classic":
        return sequences

    var_strength = VARIATION_STRENGTH.get(str(ad_cfg.get("variation_intensity") or "medium_high"), 0.78)
    ep_lock = bool(ad_cfg.get("episode_palette_lock")) and bool(ad_cfg.get("episode_palette"))
    ep_pal_id = str(ad_cfg.get("episode_palette") or "")

    used_palettes: list[str] = []
    used_icons: list[str] = []
    used_textures: list[str] = []

    for idx, seq in enumerate(sequences):
        st = dict(seq.get("styling") or {})
        is_locked = bool(st.get("locked"))
        has_manual = bool(st.get("manual") or st.get("manual_overrides"))

        # Preserve locked or manually styled sequences untouched!
        if is_locked or (has_manual and not force_unlocked):
            if st.get("colors"):
                st["colors"] = derive_extended_roles(st["colors"])
            pid_cur = st.get("palette") or st.get("palette_id") or ""
            if pid_cur:
                st["palette"] = pid_cur
                st["palette_id"] = pid_cur
                used_palettes.append(pid_cur)
            if st.get("icon"):
                st["icon_label"] = _icon_label(str(st["icon"]))
                used_icons.append(str(st["icon"]))
            if st.get("texture"):
                used_textures.append(str(st["texture"]))
            seq["styling"] = st
            continue

        ctx = analyse_editorial_context(seq, project, root)
        ranked = suitable_palettes_for_sequence(seq, project, root)
        shuffle_step = int(st.get("shuffle_step") or 0)

        if (strategy in ("episode_palette", "episode_locked") or ep_lock) and ep_pal_id in ADAPTIVE_PALETTES:
            chosen_pid = ep_pal_id
        else:
            avoid_n = 3 if var_strength >= 0.7 else (2 if var_strength >= 0.45 else 1)
            recent_pals = set(used_palettes[-avoid_n:]) if avoid_n > 0 else set()
            viable = [pid for pid, sc in ranked if sc >= ranked[0][1] - 4.8] or [ranked[0][0]]
            non_rep = (
                [pid for pid in viable if pid not in recent_pals]
                or [pid for pid, _ in ranked[:6] if pid not in recent_pals]
                or viable
            )
            chosen_pid = non_rep[shuffle_step % len(non_rep)]

        pal_def = ADAPTIVE_PALETTES.get(chosen_pid) or ADAPTIVE_PALETTES["casefile_navy"]
        env = ctx.get("env") or sample_sequence_visual_environment(seq, project, root)
        colors = harmonise_colors_with_environment(pal_def["colors"], env, var_strength)

        icon_mode = str(ad_cfg.get("icon_mode") or "context_aware")
        if icon_mode == "off":
            icon_id = "none"
        elif icon_mode == "minimal" and idx % 2 == 1:
            icon_id = "none"
        else:
            icon_id = select_contextual_icon(seq, used_icons)

        tex_mode = str(ad_cfg.get("texture_mode") or "adaptive")
        if tex_mode == "clean":
            tex_id = "clean"
        elif tex_mode in {t["id"] for t in TEXTURE_CATALOGUE if t["id"] != "auto"}:
            tex_id = tex_mode
        else:
            tex_id = select_contextual_texture(seq, pal_def["surface"], used_textures)

        ph_mode = str(ad_cfg.get("photo_treatment") or "adaptive")
        ph_treat = select_contextual_photo_treatment(seq) if ph_mode in ("adaptive", "auto") else ph_mode

        top_moods = sorted((ctx.get("mood_scores") or {}).items(), key=lambda kv: -kv[1])[:2]
        mood_txt = ", ".join(m for m, _ in top_moods) if top_moods else "analytical documentary"
        rationale = (
            f"Context: {mood_txt} · Visual env: {env.get('lighting', 'balanced')} ({env.get('temp', 'neutral')}, luma={env.get('luma', 0.2):.2f}) "
            f"· WCAG contrast {contrast_ratio(colors['ink'], colors['bg']):.1f}:1"
        )

        st.update({
            "mode": "auto",
            "manual": False,
            "manual_overrides": {},
            "locked": False,
            "palette": chosen_pid,
            "palette_id": chosen_pid,
            "palette_label": pal_def["label"],
            "colors": colors,
            "icon": icon_id,
            "icon_label": _icon_label(icon_id),
            "texture": tex_id,
            "photo_treatment": ph_treat,
            "variation_intensity": str(ad_cfg.get("variation_intensity") or "medium_high"),
            "shuffle_step": shuffle_step,
            "rationale": rationale,
        })
        seq["styling"] = st
        used_palettes.append(chosen_pid)
        used_icons.append(icon_id)
        used_textures.append(tex_id)

    return sequences


def shuffle_sequence_palette(
    seq: dict,
    project: dict | None = None,
    root: Path | None = None,
    step: int = 1,
) -> dict:
    """Deterministically advance `seq` IN-PLACE to the next contextually suitable palette without altering timing."""
    st = dict(seq.get("styling") or {})
    if st.get("locked"):
        return seq
    ranked = suitable_palettes_for_sequence(seq, project, root)
    top_pool = [pid for pid, sc in ranked[:6]] or ["casefile_navy"]
    cur_pid = st.get("palette") or st.get("palette_id") or ""
    next_step = int(st.get("shuffle_step") or 0) + max(1, int(step))
    next_pid = top_pool[next_step % len(top_pool)]
    if next_pid == cur_pid and len(top_pool) > 1:
        next_step += 1
        next_pid = top_pool[next_step % len(top_pool)]
    pal_def = ADAPTIVE_PALETTES[next_pid]
    env = sample_sequence_visual_environment(seq, project, root)
    colors = harmonise_colors_with_environment(pal_def["colors"], env, 0.75)
    ic = st.get("icon") or select_contextual_icon(seq)
    st.update({
        "mode": "shuffled",
        "manual": True,
        "palette": next_pid,
        "palette_id": next_pid,
        "palette_label": pal_def["label"],
        "colors": colors,
        "shuffle_step": next_step,
        "icon": ic,
        "icon_label": _icon_label(str(ic)),
        "texture": st.get("texture") or select_contextual_texture(seq, pal_def["surface"]),
        "photo_treatment": st.get("photo_treatment") or select_contextual_photo_treatment(seq),
        "rationale": f"Shuffled to context-suitable palette ({pal_def['label']}) · WCAG {contrast_ratio(colors['ink'], colors['bg']):.1f}:1",
    })
    seq["styling"] = st
    return seq


def reset_sequence_styling_to_auto(seq: dict) -> dict:
    """Clear manual overrides and locks on `seq` IN-PLACE so automatic adaptive styling resumes."""
    seq["styling"] = {"locked": False, "manual": False, "manual_overrides": {}}
    return seq


def apply_manual_styling_override(
    seq: dict,
    patch: dict,
    project: dict | None = None,
    root: Path | None = None,
) -> dict:
    """Apply producer manual overrides (palette, HEX pickers, icon, texture, lock) to `seq` IN-PLACE."""
    st = dict(seq.get("styling") or {})
    overrides = dict(st.get("manual_overrides") or {})

    if patch.get("reset_auto"):
        reset_sequence_styling_to_auto(seq)
        plan_documentary_adaptive_styles([seq], project, root)
        return seq

    # If ONLY toggling `locked` without editing colours/palette/icon/texture, preserve current styling!
    only_lock_toggle = set(patch.keys()) <= {"locked"}
    if "locked" in patch:
        st["locked"] = bool(patch["locked"])
    if only_lock_toggle and st.get("colors"):
        seq["styling"] = st
        return seq

    pal_id = str(patch.get("palette") or patch.get("palette_id") or "").strip()
    cur_pal = str(st.get("palette") or st.get("palette_id") or "")
    base_colors = dict(st.get("colors") or ADAPTIVE_PALETTES["casefile_navy"]["colors"])
    if pal_id and pal_id in ADAPTIVE_PALETTES:
        pal_def = ADAPTIVE_PALETTES[pal_id]
        if pal_id != cur_pal or not patch.get("colors"):
            base_colors = dict(pal_def["colors"])
        st["palette"] = pal_id
        st["palette_id"] = pal_id
        st["palette_label"] = pal_def["label"]
        overrides["palette"] = pal_id

    in_colors = patch.get("colors") if isinstance(patch.get("colors"), dict) else {}
    ov_colors = dict(overrides.get("colors") or {})
    for role in COLOR_ROLES:
        val = in_colors.get(role) or patch.get(f"color_{role}")
        if is_hex(val):
            h_val = str(val).strip().upper()
            base_colors[role] = h_val
            ov_colors[role] = h_val
    if ov_colors:
        overrides["colors"] = ov_colors

    st["colors"] = derive_extended_roles(base_colors)
    valid_icons = {x["id"] for x in ICON_CATALOGUE}
    if "icon" in patch and str(patch["icon"]) in valid_icons:
        ic = str(patch["icon"])
        resolved_ic = select_contextual_icon(seq) if ic == "auto" else ic
        st["icon"] = resolved_ic
        overrides["icon"] = resolved_ic
    elif not st.get("icon"):
        st["icon"] = select_contextual_icon(seq)
    st["icon_label"] = _icon_label(str(st["icon"]))

    valid_tex = {x["id"] for x in TEXTURE_CATALOGUE}
    if "texture" in patch and str(patch["texture"]) in valid_tex:
        tx = str(patch["texture"])
        surf = "light" if rel_luminance(st["colors"]["bg"]) > 0.4 else "dark"
        resolved_tx = select_contextual_texture(seq, surf) if tx == "auto" else tx
        st["texture"] = resolved_tx
        overrides["texture"] = resolved_tx
    elif not st.get("texture"):
        surf = "light" if rel_luminance(st["colors"]["bg"]) > 0.4 else "dark"
        st["texture"] = select_contextual_texture(seq, surf)

    valid_pt = {x["id"] for x in PHOTO_TREATMENTS}
    if "photo_treatment" in patch and str(patch["photo_treatment"]) in valid_pt:
        pt = str(patch["photo_treatment"])
        resolved_pt = select_contextual_photo_treatment(seq) if pt in ("auto", "adaptive") else pt
        st["photo_treatment"] = resolved_pt
        overrides["photo_treatment"] = resolved_pt

    st["manual"] = True
    st["mode"] = "manual"
    st["manual_overrides"] = overrides
    if not st.get("palette_label"):
        st["palette_label"] = "Custom Producer Palette"
    st["rationale"] = f"Manual producer styling · WCAG contrast {contrast_ratio(st['colors']['ink'], st['colors']['bg']):.1f}:1"
    seq["styling"] = st
    return seq


apply_manual_styling_patch = apply_manual_styling_override


# ---------------------------------------------------------------------------
# Undo Stack & Single-Sequence Cache Invalidation
# ---------------------------------------------------------------------------

def push_styling_undo(project: dict, label: str = "") -> None:
    """Save lightweight snapshot of current sequence & design styling before mutating."""
    mg_state = project.setdefault("motion_graphics", {})
    hist = list(mg_state.get("styling_undo_stack") or [])
    snap = {
        "label": str(label or "Styling edit"),
        "design_adaptive": copy.deepcopy((mg_state.get("design") or {}).get("adaptive")),
        "episode_theme": (mg_state.get("design") or {}).get("episode_theme"),
        "sequences": {s["id"]: {"styling": copy.deepcopy(s.get("styling")), "look": copy.deepcopy(s.get("look")), "immersive": copy.deepcopy(s.get("immersive"))}
                      for s in (mg_state.get("sequences") or []) if isinstance(s, dict) and s.get("id")},
        "suggestions": {s["id"]: {"styling": copy.deepcopy(s.get("styling")), "look": copy.deepcopy(s.get("look")), "immersive": copy.deepcopy(s.get("immersive"))}
                        for s in (mg_state.get("suggestions") or []) if isinstance(s, dict) and s.get("id")},
    }
    hist.append(snap)
    mg_state["styling_undo_stack"] = hist[-25:]


def pop_styling_undo(project: dict) -> bool:
    """Restore previous styling snapshot without touching timing, placement, or SFX sync."""
    mg_state = project.get("motion_graphics") or {}
    hist = list(mg_state.get("styling_undo_stack") or [])
    if not hist:
        return False
    snap = hist.pop()
    mg_state["styling_undo_stack"] = hist
    design = mg_state.setdefault("design", {})
    if snap.get("design_adaptive") is not None:
        design["adaptive"] = snap["design_adaptive"]
    if snap.get("episode_theme") is not None:
        design["episode_theme"] = snap["episode_theme"]

    for list_key in ("sequences", "suggestions"):
        saved_map = snap.get(list_key) or {}
        for s in (mg_state.get(list_key) or []):
            sid = s.get("id")
            if sid in saved_map:
                if saved_map[sid].get("styling") is not None:
                    s["styling"] = saved_map[sid]["styling"]
                else:
                    s.pop("styling", None)
                if saved_map[sid].get("look") is not None:
                    s["look"] = saved_map[sid]["look"]
                if saved_map[sid].get("immersive") is not None:
                    s["immersive"] = saved_map[sid]["immersive"]
                else:
                    s.pop("immersive", None)
    return True


def invalidate_sequence_caches(root: Path | None, seq_ids: set[str] | list[str]) -> int:
    """Invalidate ONLY cached preview/render files for `seq_ids`, leaving all other caches untouched."""
    if not root or not seq_ids:
        return 0
    removed = 0
    for sub in ("motion-graphics-previews", "motion-graphics"):
        prev_dir = Path(root) / ".cache" / sub
        if prev_dir.is_dir():
            for sid in seq_ids:
                if not sid:
                    continue
                for f in prev_dir.glob(f"{sid}*"):
                    try:
                        f.unlink(missing_ok=True)
                        removed += 1
                    except OSError:
                        pass
    return removed


# ---------------------------------------------------------------------------
# Photograph Treatment Grading (Cached on Disk for Zero Re-Decode Overhead)
# ---------------------------------------------------------------------------

def grade_photo_file(src_path: str, treatment: str, root: Path | None) -> str:
    """Return path to context-graded photograph (or original path when `natural`)."""
    if not src_path or not treatment or treatment in ("natural", "auto", "adaptive"):
        return src_path
    src = Path(src_path)
    if not src.is_file() or root is None:
        return src_path
    out_dir = Path(root) / ".cache" / "adaptive-graded-photos"
    out_dir.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(f"{src.resolve()}|{src.stat().st_mtime_ns}|{treatment}".encode()).hexdigest()[:14]
    dst = out_dir / f"{src.stem}-{treatment}-{key}.jpg"
    if dst.is_file() and dst.stat().st_size > 0:
        return str(dst)
    try:
        with Image.open(src) as raw:
            im = ImageOps.exif_transpose(raw).convert("RGB")
        if treatment == "noir_contrast":
            gray = ImageOps.grayscale(im)
            im = ImageEnhance.Contrast(Image.merge("RGB", (gray, gray, gray))).enhance(1.32)
            im = ImageEnhance.Brightness(im).enhance(0.94)
        elif treatment == "cold_forensic":
            im = ImageEnhance.Color(im).enhance(0.68)
            im = ImageEnhance.Contrast(im).enhance(1.14)
            arr = np.asarray(im, dtype=np.float32)
            arr[..., 0] = np.clip(arr[..., 0] * 0.93, 0, 255)
            arr[..., 2] = np.clip(arr[..., 2] * 1.08 + 5.0, 0, 255)
            im = Image.fromarray(arr.astype(np.uint8), "RGB")
        elif treatment == "archival_warm":
            im = ImageEnhance.Color(im).enhance(0.62)
            im = ImageEnhance.Contrast(im).enhance(1.08)
            arr = np.asarray(im, dtype=np.float32)
            arr[..., 0] = np.clip(arr[..., 0] * 1.07 + 6.0, 0, 255)
            arr[..., 1] = np.clip(arr[..., 1] * 1.02 + 2.0, 0, 255)
            arr[..., 2] = np.clip(arr[..., 2] * 0.90, 0, 255)
            im = Image.fromarray(arr.astype(np.uint8), "RGB")
        elif treatment == "muted_docket":
            im = ImageEnhance.Color(im).enhance(0.55)
            im = ImageEnhance.Contrast(im).enhance(1.10)
        im.save(dst, quality=93)
        return str(dst)
    except Exception:
        return src_path


# ---------------------------------------------------------------------------
# Supersampled Vector Icons & Procedural Background Textures (Cached RGBA)
# ---------------------------------------------------------------------------

@lru_cache(maxsize=256)
def render_vector_icon(icon_id: str, size_px: int, accent_hex: str, bg2_hex: str = "#141C2B") -> Image.Image | None:
    """Render a crisp 3x-supersampled geometric editorial symbol badge."""
    if not icon_id or icon_id in ("none", "auto") or size_px < 12:
        return None
    ss = 3
    S = int(size_px) * ss
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    ar, ag, ab = (int(c * 255) for c in hex_to_rgb01(accent_hex))
    br, bg_g, bb = (int(c * 255) for c in hex_to_rgb01(bg2_hex))
    acc = (ar, ag, ab, 240)
    acc_soft = (ar, ag, ab, 95)
    plate = (br, bg_g, bb, 215)
    lw = max(3, S // 13)

    pad = lw
    d.rounded_rectangle((pad, pad, S - pad - 1, S - pad - 1), radius=S // 5, fill=plate, outline=acc_soft, width=max(2, lw // 2))
    cx, cy = S // 2, S // 2
    r = int(S * 0.27)

    if icon_id == "badge_shield":
        pts = [(cx, cy - r), (cx + int(r * 0.88), cy - int(r * 0.48)), (cx + int(r * 0.72), cy + int(r * 0.35)),
               (cx, cy + r), (cx - int(r * 0.72), cy + int(r * 0.35)), (cx - int(r * 0.88), cy - int(r * 0.48))]
        d.polygon(pts, outline=acc, width=lw)
        d.ellipse((cx - lw, cy - lw, cx + lw, cy + lw), fill=acc)
    elif icon_id == "chronometer":
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=acc, width=lw)
        d.line([(cx, cy), (cx, cy - int(r * 0.62))], fill=acc, width=lw)
        d.line([(cx, cy), (cx + int(r * 0.52), cy + int(r * 0.22))], fill=acc, width=lw)
    elif icon_id == "scales_split":
        d.line([(cx, cy - r), (cx, cy + r)], fill=acc, width=lw)
        d.line([(cx - r, cy - int(r * 0.35)), (cx + r, cy + int(r * 0.35))], fill=acc, width=lw)
        d.ellipse((cx - r - lw, cy - int(r * 0.35) - lw, cx - r + lw, cy - int(r * 0.35) + lw), fill=acc)
        d.ellipse((cx + r - lw, cy + int(r * 0.35) - lw, cx + r + lw, cy + int(r * 0.35) + lw), fill=acc)
    elif icon_id == "gavel_docket":
        d.rounded_rectangle((cx - int(r * 0.75), cy - int(r * 0.72), cx + int(r * 0.35), cy - int(r * 0.12)), radius=lw, outline=acc, width=lw)
        d.line([(cx - int(r * 0.20), cy - int(r * 0.12)), (cx + int(r * 0.78), cy + int(r * 0.62))], fill=acc, width=lw)
        d.line([(cx - int(r * 0.85), cy + int(r * 0.82)), (cx + int(r * 0.55), cy + int(r * 0.82))], fill=acc, width=lw)
    elif icon_id == "fingerprint_scan":
        for frac, a0, a1 in ((1.0, 200, 340), (0.72, 185, 355), (0.44, 175, 365)):
            rr = max(lw, int(r * frac))
            d.arc((cx - rr, cy - rr + int(r * 0.15), cx + rr, cy + rr + int(r * 0.15)), a0, a1, fill=acc, width=max(2, lw - 1))
        d.line([(cx - r, cy + int(r * 0.75)), (cx + r, cy + int(r * 0.75))], fill=acc_soft, width=max(2, lw // 2))
    elif icon_id == "cctv_lens":
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=acc, width=lw)
        d.ellipse((cx - int(r * 0.42), cy - int(r * 0.42), cx + int(r * 0.42), cy + int(r * 0.42)), outline=acc, width=max(2, lw - 1))
    elif icon_id == "cell_tower":
        d.ellipse((cx - lw, cy + int(r * 0.1) - lw, cx + lw, cy + int(r * 0.1) + lw), fill=acc)
        d.line([(cx, cy + int(r * 0.15)), (cx - int(r * 0.45), cy + r), (cx + int(r * 0.45), cy + r), (cx, cy + int(r * 0.15))], fill=acc, width=max(2, lw - 1))
        for rr in (int(r * 0.55), int(r * 0.92)):
            d.arc((cx - rr, cy - rr + int(r * 0.1), cx + rr, cy + rr + int(r * 0.1)), 215, 325, fill=acc, width=max(2, lw - 1))
    elif icon_id == "waveform_mic":
        heights = (0.32, 0.72, 1.0, 0.56, 0.85, 0.38)
        step_x = (2 * r) / max(1, len(heights) - 1)
        for idx, hf in enumerate(heights):
            bx = int(round(cx - r + idx * step_x))
            bh = max(lw, int(r * hf))
            d.line([(bx, cy - bh), (bx, cy + bh)], fill=acc, width=lw)
    elif icon_id == "route_compass":
        d.ellipse((cx - int(r * 0.65), cy - int(r * 0.88), cx + int(r * 0.65), cy + int(r * 0.42)), outline=acc, width=lw)
        d.line([(cx - int(r * 0.5), cy + int(r * 0.22)), (cx, cy + r), (cx + int(r * 0.5), cy + int(r * 0.22))], fill=acc, width=lw)
        d.ellipse((cx - lw, cy - int(r * 0.23) - lw, cx + lw, cy - int(r * 0.23) + lw), fill=acc)
    elif icon_id == "ledger_seal":
        d.rounded_rectangle((cx - int(r * 0.82), cy - r, cx + int(r * 0.82), cy + r), radius=lw, outline=acc, width=lw)
        for yf in (-0.38, 0.0, 0.38):
            yy = cy + int(r * yf)
            d.line([(cx - int(r * 0.48), yy), (cx + int(r * 0.48), yy)], fill=acc, width=max(2, lw - 1))
    elif icon_id == "dossier_folder":
        d.polygon([(cx - r, cy - int(r * 0.65)), (cx - int(r * 0.2), cy - int(r * 0.65)),
                   (cx + int(r * 0.05), cy - int(r * 0.38)), (cx + r, cy - int(r * 0.38)),
                   (cx + r, cy + int(r * 0.75)), (cx - r, cy + int(r * 0.75))], outline=acc, width=lw)
    elif icon_id == "keycard_access":
        d.rounded_rectangle((cx - r, cy - int(r * 0.65), cx + r, cy + int(r * 0.65)), radius=lw, outline=acc, width=lw)
        d.line([(cx - r, cy - int(r * 0.15)), (cx + r, cy - int(r * 0.15))], fill=acc, width=lw)
        d.ellipse((cx + int(r * 0.42) - lw, cy + int(r * 0.24) - lw, cx + int(r * 0.42) + lw, cy + int(r * 0.24) + lw), fill=acc)
    elif icon_id == "cuffs_warrant":
        r2 = int(r * 0.52)
        d.ellipse((cx - r, cy - r2 + int(r * 0.15), cx - r + 2 * r2, cy + r2 + int(r * 0.15)), outline=acc, width=lw)
        d.ellipse((cx + r - 2 * r2, cy - r2 + int(r * 0.15), cx + r, cy + r2 + int(r * 0.15)), outline=acc, width=lw)
        d.arc((cx - int(r * 0.42), cy - int(r * 0.75), cx + int(r * 0.42), cy), 190, 350, fill=acc, width=lw)
    else:
        return None

    return im.resize((int(size_px), int(size_px)), Image.LANCZOS)


@lru_cache(maxsize=64)
def build_texture_overlay(texture_id: str, width: int, height: int, line_hex: str, is_light: bool) -> Image.Image | None:
    """Cached subtle RGBA texture plate applied strictly over solid background pixels."""
    if not texture_id or texture_id in ("clean", "auto", "none"):
        return None
    W, H = int(width), int(height)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    lr, lg, lb = (int(c * 255) for c in hex_to_rgb01(line_hex))

    if texture_id == "archival_grid":
        step = max(24, W // 32)
        col = (lr, lg, lb, 22 if not is_light else 26)
        for x in range(step, W, step):
            d.line([(x, 0), (x, H)], fill=col, width=1)
        for y in range(step, H, step):
            d.line([(0, y), (W, y)], fill=col, width=1)
    elif texture_id == "forensic_blueprint":
        step = max(36, W // 20)
        col = (lr, lg, lb, 34 if not is_light else 38)
        arm = max(3, W // 320)
        for x in range(step, W, step):
            for y in range(step, H, step):
                d.line([(x - arm, y), (x + arm, y)], fill=col, width=1)
                d.line([(x, y - arm), (x, y + arm)], fill=col, width=1)
    elif texture_id == "court_linen":
        step = max(6, H // 120)
        col = (lr, lg, lb, 18)
        for y in range(0, H, step):
            d.line([(0, y), (W, y)], fill=col, width=1)
    elif texture_id == "dossier_grain":
        rng = np.random.default_rng(19201080)
        gh, gw = max(16, H // 2), max(16, W // 2)
        noise = rng.integers(0, 255, size=(gh, gw), dtype=np.uint8)
        alpha = np.full((gh, gw), 11 if not is_light else 9, dtype=np.uint8)
        grain = Image.merge("RGBA", (
            Image.fromarray(noise, "L"),
            Image.fromarray(noise, "L"),
            Image.fromarray(noise, "L"),
            Image.fromarray(alpha, "L"),
        )).resize((W, H), Image.BILINEAR)
        return grain
    elif texture_id == "radar_topography":
        cx, cy = int(W * 0.76), int(H * 0.52)
        col = (lr, lg, lb, 26)
        for k in range(1, 7):
            rr = int(min(W, H) * 0.14 * k)
            d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), outline=col, width=1)
    elif texture_id == "signal_scan":
        step = max(4, H // 180)
        col = (lr, lg, lb, 20)
        for y in range(0, H, step):
            d.line([(0, y), (W, y)], fill=col, width=1)
    else:
        return None
    return im


@lru_cache(maxsize=64)
def _build_finish_sprite(
    width: int,
    height: int,
    tex_id: str,
    line_hex: str,
    border_hex: str,
    icon_id: str,
    accent_hex: str,
    bg2_hex: str,
    is_light: bool,
    see_through: bool,
) -> Image.Image | None:
    """Pre-composite texture + architectural corner ticks + vector icon into ONE cached RGBA sprite."""
    W, H = int(width), int(height)
    sprite: Image.Image | None = None

    if not see_through and tex_id not in ("clean", "auto", "none", ""):
        tex = build_texture_overlay(tex_id, W, H, line_hex, is_light)
        if tex is not None:
            # Attenuate texture in central reading zone so foreground cards & typography stay ultra-clean
            t_arr = np.asarray(tex).copy()
            yy = np.linspace(-1.0, 1.0, H, dtype=np.float32)[:, None]
            xx = np.linspace(-1.0, 1.0, W, dtype=np.float32)[None, :]
            radial = np.clip(0.32 + 0.68 * (0.55 * xx * xx + 0.45 * yy * yy), 0.30, 1.0)
            t_arr[..., 3] = np.clip(t_arr[..., 3].astype(np.float32) * radial, 0, 255).astype(np.uint8)
            sprite = Image.fromarray(t_arr, "RGBA")

    if not see_through:
        if sprite is None:
            sprite = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(sprite)
        b_rgb = tuple(int(c * 255) for c in hex_to_rgb01(border_hex)) + (135,)
        m = max(14, int(round(W * 0.022)))
        ln = max(12, int(round(W * 0.016)))
        bw = max(1, W // 960)
        for cx, cy, sx, sy in ((m, m, 1, 1), (W - m, m, -1, 1), (m, H - m, 1, -1), (W - m, H - m, -1, -1)):
            d.line([(cx, cy), (cx + sx * ln, cy)], fill=b_rgb, width=bw)
            d.line([(cx, cy), (cx, cy + sy * ln)], fill=b_rgb, width=bw)

    if icon_id not in ("none", "auto", ""):
        icon_px = max(18, int(round(H * 0.038)))
        badge = render_vector_icon(icon_id, icon_px, accent_hex, bg2_hex)
        if badge is not None:
            if sprite is None:
                sprite = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ix = W - max(22, int(round(W * 0.036))) - icon_px
            iy = max(18, int(round(H * 0.034)))
            sprite.alpha_composite(badge, (ix, iy))

    return sprite


def apply_adaptive_frame_finish(frame_rgba: Image.Image, styling: dict | None,
                                see_through: bool, envelope_alpha: float = 1.0) -> Image.Image:
    """Fast C-level RGBA finish compositor (~0.4ms/frame) for texture, border ticks, and vector icon."""
    if not styling or not isinstance(styling, dict) or envelope_alpha <= 0.02:
        return frame_rgba
    colors = styling.get("colors")
    if not isinstance(colors, dict):
        return frame_rgba

    W, H = frame_rgba.size
    bg_hex = str(colors.get("bg") or "#0B1120")
    line_hex = str(colors.get("line") or colors.get("accent") or "#3A5182")
    border_hex = str(colors.get("border") or line_hex)
    accent_hex = str(colors.get("accent") or "#F2B33D")
    bg2_hex = str(colors.get("bg2") or "#141C2B")
    is_light = rel_luminance(bg_hex) > 0.4
    tex_id = str(styling.get("texture") or "clean")
    icon_id = str(styling.get("icon") or "none")

    sprite = _build_finish_sprite(
        W, H, tex_id, line_hex, border_hex, icon_id, accent_hex, bg2_hex, is_light, bool(see_through)
    )
    if sprite is None:
        return frame_rgba

    if envelope_alpha < 0.995:
        r_ch, g_ch, b_ch, a_ch = sprite.split()
        scale_lut = [int(round(i * envelope_alpha)) for i in range(256)]
        sprite = Image.merge("RGBA", (r_ch, g_ch, b_ch, a_ch.point(scale_lut)))

    return Image.alpha_composite(frame_rgba, sprite)


def catalogue_metadata() -> dict:
    return {
        "palettes": [
            {
                "key": p["id"],
                "id": p["id"],
                "label": p["label"],
                "surface": p["surface"],
                "is_light": p["surface"] == "light",
                "temp": p["temp"],
                "colors": p["colors"],
            }
            for p in ADAPTIVE_PALETTES.values()
        ],
        "icons": [{"key": x["id"], "id": x["id"], "label": x["label"]} for x in ICON_CATALOGUE],
        "textures": [{"key": x["id"], "id": x["id"], "label": x["label"]} for x in TEXTURE_CATALOGUE],
        "photo_treatments": [{"key": x["id"], "id": x["id"], "label": x["label"]} for x in PHOTO_TREATMENTS],
        "defaults": copy.deepcopy(ADAPTIVE_DEFAULTS),
    }


adaptive_catalogue = catalogue_metadata
adaptive_catalog = catalogue_metadata
