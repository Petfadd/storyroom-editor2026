"""Storyroom Editor <-> `storyroom-kit` (`cinegfx` + `sfxlib`) Native Bridge.

Loads the bundled `storyroom-kit` package without colliding with the legacy
root `storyroom_kit.py` CLI script, adapts Storyroom projects (Beat-block
production scripts, Markdown scripts, scenes, narrator SRTs, word timings,
verified People/project photos, and soundbite-aware master timelines) into
`storyroom-kit` plans, and converts both automatic and producer-edited/manual
sequences into `storyroom_kit` items rendered pixel-for-pixel by `cinegfx` and
scored by `sfxlib`.
"""
from __future__ import annotations

import copy
import datetime as dt
from functools import lru_cache
import hashlib
import importlib
import json
import math
import os
from pathlib import Path
import re
import sys

BASE = Path(__file__).resolve().parent
KIT_ROOT = BASE / "storyroom-kit"

CORE_KIT_TO_EDITOR = {
    "findings": "investigative_findings",
    "timeline": "chronological_timeline",
    "contradiction": "conflicting_accounts",
    "legal": "legal_proceedings",
    "digital": "evidence_analysis",
    "turning": "case_turning_point",
}
EXT_KIT_TO_EDITOR = {
    "dossier": "person_dossier",
    "transcript": "audio_transcript",
    "messages": "message_thread",
    "location": "location_distance",
    "financial": "financial_trail",
}
KIT_TO_EDITOR = {**CORE_KIT_TO_EDITOR, **EXT_KIT_TO_EDITOR}
EDITOR_TO_KIT = {v: k for k, v in KIT_TO_EDITOR.items()}


def collection_for_kit_cat(kit_cat: str) -> str:
    return "truecrime_ext" if kit_cat in EXT_KIT_TO_EDITOR else "truecrime"

_EXCLUSION_RE = re.compile(
    r"\b(?:cold\s+open|coming\s+up\s+on|in\s+tonight's\s+episode|"
    r"subscribe|hit\s+the\s+bell|like\s+and\s+(?:share|comment)|leave\s+a\s+comment|"
    r"thank\s+you\s+(?:so\s+much\s+)?for\s+watch|patreon|link\s+in\s+the\s+description|"
    r"viewer\s+discretion\s+is\s+advised|"
    r"in\s+loving\s+memory|rest\s+in\s+peace|forever\s+in\s+our\s+hearts)\b",
    re.I,
)

_MONTH_NUM = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}


class _KitNamespace:
    def __init__(self, pkg, G, PL, SC, TM, P, X, sfxlib, cg_sfx, cg_core, cg_story, cg_text, cg_timing, media):
        self.pkg = pkg
        self.G = G
        self.PL = PL
        self.SC = SC
        self.TM = TM
        self.P = P
        self.X = X
        self.sfxlib = sfxlib
        self.cg_sfx = cg_sfx
        self.cg_core = cg_core
        self.cg_story = cg_story
        self.cg_text = cg_text
        self.cg_timing = cg_timing
        self.media = media


_KIT_NS: _KitNamespace | None = None


def load_kit() -> _KitNamespace:
    """Import `storyroom-kit/storyroom_kit` cleanly even when `storyroom_kit.py` exists in repo root."""
    global _KIT_NS
    if _KIT_NS is not None:
        return _KIT_NS
    if not (KIT_ROOT / "storyroom_kit" / "__init__.py").is_file():
        raise RuntimeError(f"storyroom-kit package not found at {KIT_ROOT / 'storyroom_kit'}")

    kit_str = str(KIT_ROOT.resolve())
    if sys.path[:1] != [kit_str]:
        while kit_str in sys.path:
            sys.path.remove(kit_str)
        sys.path.insert(0, kit_str)

    cur_pp = os.environ.get("PYTHONPATH", "")
    parts = [p for p in cur_pp.split(os.pathsep) if p]
    if not parts or parts[0] != kit_str:
        parts = [kit_str] + [p for p in parts if p != kit_str]
        os.environ["PYTHONPATH"] = os.pathsep.join(parts)

    existing = sys.modules.get("storyroom_kit")
    if existing is not None and not hasattr(existing, "__path__"):
        for k in [m for m in list(sys.modules) if m == "storyroom_kit" or m.startswith("storyroom_kit.")]:
            sys.modules.pop(k, None)

    pkg = importlib.import_module("storyroom_kit")
    media = importlib.import_module("storyroom_kit.media")
    try:
        media.ensure_ffmpeg()
    except Exception:
        pass
    G = importlib.import_module("storyroom_kit.graphics")
    PL = importlib.import_module("storyroom_kit.plan")
    SC = importlib.import_module("storyroom_kit.script")
    TM = importlib.import_module("storyroom_kit.timings")
    P = importlib.import_module("storyroom_kit.photos")
    X = importlib.import_module("storyroom_kit.export")
    sfxlib = importlib.import_module("storyroom_kit.sfxlib")
    cg_sfx = importlib.import_module("storyroom_kit.cinegfx.sfx")
    cg_core = importlib.import_module("storyroom_kit.cinegfx.core")
    cg_story = importlib.import_module("storyroom_kit.cinegfx.story")
    cg_text = importlib.import_module("storyroom_kit.cinegfx.text")
    cg_timing = importlib.import_module("storyroom_kit.cinegfx.timing")
    _KIT_NS = _KitNamespace(pkg, G, PL, SC, TM, P, X, sfxlib, cg_sfx, cg_core, cg_story, cg_text, cg_timing, media)
    G.registry()  # load built-in collections first
    import kit_extensions
    kit_extensions.register_truecrime_extensions(_KIT_NS)
    return _KIT_NS


def snap_fps(fps: float | int | str | None) -> int:
    """Nearest frame rate supported by `storyroom_kit.graphics.RATES` (24, 25, 30, 48, 50, 60)."""
    kit = load_kit()
    try:
        if isinstance(fps, str) and "/" in fps:
            num, den = fps.split("/", 1)
            val = float(num) / max(1.0, float(den))
        else:
            val = float(fps or 24)
    except (TypeError, ValueError):
        val = 24.0
    return min(kit.G.RATES, key=lambda r: abs(r - val))


@lru_cache(maxsize=1)
def kit_catalog() -> dict:
    """Full `storyroom_kit.graphics.catalog()` keyed by both kit category and Storyroom template ID."""
    import kit_extensions
    kit = load_kit()
    raw = kit.G.catalog()
    by_editor = {}
    by_kit = {}
    for coll in raw:
        for cat in coll.get("categories") or []:
            ed = KIT_TO_EDITOR.get(cat["key"])
            entry = dict(cat, collection=coll["key"], editor_template=ed or cat["key"])
            by_kit[cat["key"]] = entry
            if ed:
                by_editor[ed] = entry
    ep_themes = [{"id": k, "label": v["label"]} for k, v in kit_extensions.EPISODE_THEMES.items()]
    return {"collections": raw, "by_editor": by_editor, "by_kit": by_kit, "episode_themes": ep_themes, "engine": kit.pkg.ENGINE_FROM, "version": kit.pkg.__version__}


@lru_cache(maxsize=1)
def sfxlib_catalogue() -> list[dict]:
    """List every procedural sound recipe in `storyroom_kit.sfxlib` alongside its label & category."""
    kit = load_kit()
    out = []
    for item in kit.sfxlib.catalog():
        sid = item["id"]
        c_tup = kit.sfxlib.BY_ID.get(sid)
        peak_db = float(c_tup[5]) if c_tup else -12.0
        out.append({
            "file": f"sfxlib:{sid}",
            "sfx_id": sid,
            "category": f"sfxlib · {item['category']}",
            "event": item["label"],
            "intensity": item["intensity"],
            "default_gain_db": peak_db,
            "origin": "storyroom-kit procedural sfxlib",
        })
    return out


# ------------------------------------------------------------------ script & timings

def _ms_to_srt_tc(ms: float) -> str:
    ms_i = max(0, int(round(ms)))
    h, rem = divmod(ms_i, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, f = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{f:03d}"


def project_srt_text(project: dict) -> str | None:
    """Reconstruct standard SRT text from `project['srt']`."""
    srt = project.get("srt")
    if isinstance(srt, str) and "-->" in srt:
        return srt
    blocks = (srt or {}).get("blocks") if isinstance(srt, dict) else None
    if not blocks:
        return None
    lines = []
    idx = 0
    for b in blocks:
        txt = re.sub(r"\s+", " ", str(b.get("text") or "")).strip()
        if not txt:
            continue
        idx += 1
        s_ms = float(b.get("start_ms") or 0)
        e_ms = max(s_ms + 80.0, float(b.get("end_ms") or (s_ms + 1500.0)))
        lines.append(f"{idx}\n{_ms_to_srt_tc(s_ms)} --> {_ms_to_srt_tc(e_ms)}\n{txt}\n")
    return "\n".join(lines) if lines else None


def _parse_beat_script_to_markdown(raw_text: str, title: str) -> str | None:
    """Convert Storyroom Beat-block `production_script` into `storyroom-kit` Markdown narration."""
    if "Beat:" not in raw_text or "Spoken Narration:" not in raw_text:
        return None
    blocks = re.split(r"(?=^Beat:\s*\S+)", raw_text.replace("\r\n", "\n"), flags=re.M)
    md_lines = [f"# {title or 'Documentary'}", ""]
    rec_m = re.search(r"Recording\s+date\s*:\s*([^\n]+)", raw_text, re.I)
    if rec_m:
        md_lines.append(f"**Recording date:** {rec_m.group(1).strip()}")
        md_lines.append("")
    cur_chap = None
    chap_idx = 0
    kept = 0
    for blk in blocks:
        if not blk.strip():
            continue
        btype_m = re.search(r"^Type:\s*(.+)$", blk, re.M | re.I)
        btype = (btype_m.group(1).strip().upper() if btype_m else "VOICE OVER")
        if "SOUND BITE" in btype or "SOUNDBITE" in btype or "BITE" == btype:
            continue
        chap_m = re.search(r"^(?:Chapter|Section):\s*(.+)$", blk, re.M | re.I)
        if chap_m:
            ch_name = chap_m.group(1).strip()
            if ch_name and ch_name != cur_chap:
                cur_chap = ch_name
                chap_idx += 1
                if ch_name.lower().startswith("chapter"):
                    md_lines.extend([f"## {ch_name}", ""])
                else:
                    md_lines.extend([f"## Chapter {chap_idx} — {ch_name}", ""])
        narr_m = re.search(r"^Spoken Narration:\s*(.+)$", blk, re.M | re.I)
        if not narr_m:
            continue
        spoken = narr_m.group(1).strip()
        if not spoken or spoken.lower() in ("none", "(none)", "[silence]", "n/a"):
            continue
        md_lines.extend([spoken, ""])
        kept += 1
    return "\n".join(md_lines).strip() + "\n" if kept else None


def _srt_to_chaptered_markdown(project: dict, title: str, ps_text: str = "") -> str | None:
    """Reconstruct chaptered Markdown narration from SRT cues when `production_script` is a timing-only Beat table."""
    srt_blocks = ((project.get("srt") or {}).get("blocks") or []) if isinstance(project.get("srt"), dict) else []
    if not srt_blocks:
        return None
    bite_pauses_s: list[float] = []
    for m in re.finditer(r"Suspended\s+at\s+(\d{2}):(\d{2}):(\d{2})[,.](\d{3})", ps_text or "", re.I):
        h, mn, s, ms = (int(x) for x in m.groups())
        bite_pauses_s.append(h * 3600 + mn * 60 + s + ms / 1000.0)

    md_lines = [f"# {title}", ""]
    rec_m = re.search(r"Recording\s+date\s*:\s*([^\n]+)", ps_text or "", re.I)
    if rec_m:
        md_lines.append(f"**Recording date:** {rec_m.group(1).strip()}")
        md_lines.append("")

    chap_idx = 1
    md_lines.extend([f"## Chapter {chap_idx} — Act {chap_idx}", ""])
    last_chap_start_s = 0.0
    para_buf: list[str] = []
    used_pauses: set[int] = set()

    for b in srt_blocks:
        txt = re.sub(r"\s+", " ", str(b.get("text") or "")).strip()
        if not txt:
            continue
        t0_s = float(b.get("start_ms") or 0) / 1000.0
        crossed_bite = False
        for pidx, bp in enumerate(bite_pauses_s):
            if pidx not in used_pauses and t0_s >= bp - 0.15 and (t0_s - last_chap_start_s) >= 18.0:
                used_pauses.add(pidx)
                crossed_bite = True
                break
        if crossed_bite or ((t0_s - last_chap_start_s) >= 52.0 and para_buf and para_buf[-1].endswith((".", "?", "!"))):
            if para_buf:
                md_lines.extend([" ".join(para_buf), ""])
                para_buf = []
            chap_idx += 1
            md_lines.extend([f"## Chapter {chap_idx} — Act {chap_idx}", ""])
            last_chap_start_s = t0_s
        para_buf.append(txt)
        if len(para_buf) >= 3 and txt.endswith((".", "?", "!")):
            md_lines.extend([" ".join(para_buf), ""])
            para_buf = []

    if para_buf:
        md_lines.extend([" ".join(para_buf), ""])
    return "\n".join(md_lines).strip() + "\n" if chap_idx >= 1 else None


def project_markdown_script(project: dict) -> str:
    """Extract a `storyroom-kit`-compatible Markdown narration script from a Storyroom project."""
    title = str(project.get("title") or project.get("name") or "Untitled Documentary").strip()
    ps = project.get("production_script")
    ps_text = ps.get("text") if isinstance(ps, dict) else (ps if isinstance(ps, str) else "")
    is_timing_only_beat_table = bool(
        ps_text
        and re.search(r"^Beat:\s*\S+", ps_text, re.M)
        and "Spoken Narration:" not in ps_text
    )

    if ps_text and ps_text.strip() and not is_timing_only_beat_table:
        if ps_text.lstrip().startswith("#") or "## Chapter" in ps_text or "## " in ps_text:
            return ps_text
        converted = _parse_beat_script_to_markdown(ps_text, title)
        if converted:
            return converted
        lines = [ln.strip() for ln in ps_text.replace("\r\n", "\n").split("\n") if ln.strip()]
        body = [ln for ln in lines if not re.match(r"^\[(?:CLIP|BITE|CTA|SFX|MUSIC)\b", ln, re.I)]
        if body:
            return f"# {title}\n\n## Chapter 1 — Case Overview\n\n" + "\n\n".join(body) + "\n"

    for key in ("markdown_script", "documentary_script", "script"):
        val = project.get(key)
        txt = val.get("text") if isinstance(val, dict) else val
        if isinstance(txt, str) and txt.strip():
            if txt.lstrip().startswith("#") or "## " in txt:
                return txt

    if is_timing_only_beat_table:
        rebuilt = _srt_to_chaptered_markdown(project, title, ps_text)
        if rebuilt:
            return rebuilt

    # Fallback to non-soundbite scenes
    scenes = project.get("scenes") or []
    paras = []
    for sc in scenes:
        pr = sc.get("plan_row") or {}
        if pr.get("exact_dialogue") or sc.get("kind") == "bite":
            continue
        txt = str(sc.get("narration") or "").strip()
        if txt:
            paras.append(txt)
    if paras:
        return f"# {title}\n\n## Chapter 1 — Case Overview\n\n" + "\n\n".join(paras) + "\n"

    # Last fallback: SRT blocks
    srt_blocks = ((project.get("srt") or {}).get("blocks") or []) if isinstance(project.get("srt"), dict) else []
    if srt_blocks:
        joined = " ".join(str(b.get("text") or "").strip() for b in srt_blocks if str(b.get("text") or "").strip())
        if joined:
            return f"# {title}\n\n## Chapter 1 — Case Overview\n\n{joined}\n"
    return f"# {title}\n"


# ------------------------------------------------------------------ verified photos

def stage_verified_photos(project: dict, root: Path | None) -> tuple[str | None, dict[str, dict]]:
    """Build a verified `sources.json` photo directory in `.cache/kit-photos` from People & approved assets.

    Returns `(folder_path_or_None, asset_lookup_by_id)`. Never invents credits or substitutes wrong people.
    """
    if root is None or not root.is_dir():
        return None, {}
    assets_by_id = {str(a.get("id")): a for a in (project.get("assets") or []) if isinstance(a, dict) and a.get("id")}
    sources_entries: dict[str, dict] = {}
    resolved_lookup: dict[str, dict] = {}

    # 1. Verified People tab entries (skip duplicate file assignments shared across two different people)
    person_files: dict[str, list[str]] = {}
    people_list = [p for p in (project.get("people") or []) if isinstance(p, dict)]
    for p in people_list:
        name = str(p.get("name") or "").strip()
        if not name:
            continue
        candidates = []
        ph0 = p.get("photo")
        if isinstance(ph0, dict) and ph0.get("path"):
            candidates.append(str(ph0["path"]))
        elif isinstance(ph0, str) and ph0:
            candidates.append(ph0)
        for ph in (p.get("photos") or []):
            if isinstance(ph, dict) and ph.get("path"):
                candidates.append(str(ph["path"]))
            elif isinstance(ph, str):
                candidates.append(ph)
        if p.get("asset_id") and str(p["asset_id"]) in assets_by_id:
            ap = assets_by_id[str(p["asset_id"])].get("path")
            if ap:
                candidates.append(str(ap))
        for rel in candidates:
            fp = (root / rel).resolve() if not Path(rel).is_absolute() else Path(rel).resolve()
            if fp.is_file():
                person_files.setdefault(str(fp), []).append(name)
                break

    for p in people_list:
        name = str(p.get("name") or "").strip()
        if not name or p.get("unverified") is True:
            continue
        chosen_fp = None
        for fp_str, owners in person_files.items():
            if name in owners and len(set(owners)) == 1:
                chosen_fp = Path(fp_str)
                break
        if chosen_fp is None:
            continue
        key = f"person_{hashlib.sha1(name.encode('utf-8')).hexdigest()[:10]}"
        credit = str(p.get("credit") or p.get("source_credit") or "").strip()
        month = str(p.get("month") or p.get("date") or "").strip()
        entry = {
            "file": str(chosen_fp),
            "subject": name,
            "credit": credit,
            "month": month,
            "people": [name],
            "places": [],
            "tags": [],
        }
        sources_entries[key] = entry
        resolved_lookup[f"person:{name}"] = entry
        if p.get("id"):
            resolved_lookup[str(p["id"])] = entry

    # 2. Project image assets (cutaways / places / evidence stills)
    for aid, a in assets_by_id.items():
        if a.get("kind") != "image" or not a.get("path"):
            continue
        fp = (root / str(a["path"])).resolve()
        if not fp.is_file():
            continue
        label = str(a.get("label") or a.get("name") or fp.stem).strip()
        credit = str(a.get("credit") or "").strip()
        places = [label] if any(w in label.lower() for w in ("court", "station", "street", "park", "hospital", "school", "road", "lake", "building")) else []
        tags = []
        low = label.lower()
        if any(w in low for w in ("vigil", "candle", "memorial")):
            tags.append("vigil")
        if "funeral" in low:
            tags.append("funeral")
        entry = {
            "file": str(fp),
            "subject": label,
            "credit": credit,
            "month": str(a.get("month") or "").strip(),
            "people": [],
            "places": places,
            "tags": tags,
        }
        resolved_lookup[aid] = entry
        if places or tags:
            sources_entries[f"asset_{aid}"] = entry

    if not sources_entries:
        return None, resolved_lookup

    cache_dir = root / ".cache" / "kit-photos"
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / "sources.json").write_text(
            json.dumps(sources_entries, indent=1, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return str(cache_dir), resolved_lookup
    except OSError:
        return None, resolved_lookup


# ------------------------------------------------------------------ look & style mapping

def build_project_kit_look(design: dict | None, placement: str = "automatic", project_seed: str = "") -> dict:
    """Translate Storyroom's global `design` + `placement` + `episode_theme` into `storyroom_kit`'s `look` dict."""
    import kit_extensions
    kit = load_kit()
    d = design or {}
    look: dict = {}

    # Apply Episode Theme Preset (from Demo 00: Archival Paper, Green Phosphor, Dark Docket, Auto-Vary, Classic)
    ep_theme = str(d.get("episode_theme") or "").strip()
    preset = kit_extensions.EPISODE_THEMES.get(ep_theme) if ep_theme else None
    merged_pals: dict = {}
    if preset:
        if preset.get("palettes"):
            merged_pals.update(preset["palettes"])
        if preset.get("vary"):
            look["vary"] = True
            look["seed"] = str(d.get("seed") or project_seed or "storyroom")
        if preset.get("font"):
            look["font"] = preset["font"]
        if preset.get("mirror"):
            look["mirror"] = True
        if preset.get("background") and placement == "automatic":
            look["background"] = preset["background"]
            if preset.get("dim") is not None:
                look["dim"] = float(preset["dim"])

    if isinstance(d.get("palettes"), dict) and d["palettes"]:
        for k, v in d["palettes"].items():
            kit_k = EDITOR_TO_KIT.get(k, k)
            if isinstance(v, str) and v.strip():
                merged_pals[kit_k] = v.strip()
    if merged_pals:
        look["palettes"] = merged_pals

    if d.get("vary") is True:
        look["vary"] = True
        look["seed"] = str(d.get("seed") or project_seed or "storyroom")
    if placement == "overlay" or d.get("background") in ("footage", "transparent"):
        look["background"] = "footage"
        if d.get("dim") is not None:
            look["dim"] = float(d["dim"])
    elif d.get("background") == "photo" and d.get("photo"):
        look["background"] = "photo"
        look["photo"] = str(d["photo"])
    # Only override design palette colours when explicitly customized away from factory default
    acc = str(d.get("accent_color") or "").strip()
    if acc and acc.upper() not in ("#DC656C", "OWN", "DESIGN") and d.get("custom_colors") is True:
        look["accent"] = acc
    txt_c = str(d.get("text_color") or "").strip()
    if txt_c and txt_c.upper() not in ("#F1F1EF", "OWN", "DESIGN") and d.get("custom_colors") is True:
        look["text"] = txt_c
    font_choice = str(d.get("kit_font") or "").strip()
    if font_choice in ("condensed", "sans", "serif", "geometric", "mono"):
        look["font"] = font_choice
    ts = d.get("title_scale")
    if ts is not None:
        try:
            f_ts = float(ts)
            if abs(f_ts - 1.0) >= 0.02:
                look["size"] = max(0.85, min(1.15, f_ts))
        except (TypeError, ValueError):
            pass
    if isinstance(d.get("mirror"), bool) and d["mirror"]:
        look["mirror"] = True
    return kit.G.normalise_look(look, project=True)


def apply_intra_episode_variation(items: list[dict], proj_look_or_project: dict | None = None, seed: str = "storyroom") -> list[dict]:
    """Prevent repetitive clones when the same category appears multiple times in a long documentary.

    Works on both raw storyroom-kit items (`category`) and Storyroom Editor sequences (`template`),
    and accepts either a normalized `proj_look` dict or a full `project` dict.
    """
    kit = load_kit()
    from storyroom_kit.cinegfx import look as L
    proj_look_or_project = proj_look_or_project or {}
    if "motion_graphics" in proj_look_or_project or "production_script" in proj_look_or_project or "title" in proj_look_or_project:
        mg = proj_look_or_project.get("motion_graphics") or {}
        design = mg.get("design") or {}
        seed = str(proj_look_or_project.get("id") or proj_look_or_project.get("title") or seed)
        proj_look = build_project_kit_look(design, str(mg.get("placement") or "automatic"), project_seed=seed)
    else:
        proj_look = proj_look_or_project

    if proj_look.get("vary") is False:
        return items

    seen_counts: dict[str, int] = {}
    for it in items:
        cat_key = it.get("category") or EDITOR_TO_KIT.get(str(it.get("template") or ""), "")
        if not cat_key:
            continue
        occ = seen_counts.get(cat_key, 0)
        seen_counts[cat_key] = occ + 1
        if occ == 0:
            continue
        probe = it if "collection" in it else {"collection": collection_for_kit_cat(cat_key), "category": cat_key}
        cat_obj = kit.G.category_of(probe)
        if not cat_obj:
            continue
        it_look = dict(it.get("look") or {})
        changed = False
        pals = [k for k, _, _ in L.palettes(cat_obj)]
        if len(pals) > 1 and "palette" not in it_look:
            base_pal = (proj_look.get("palettes") or {}).get(cat_key) or (L.varied(cat_obj, seed) if proj_look.get("vary") else pals[0])
            b_idx = pals.index(base_pal) if base_pal in pals else 0
            it_look["palette"] = pals[(b_idx + occ) % len(pals)]
            changed = True
        if (cat_obj.looks or {}).get("mirror") and "mirror" not in it_look:
            base_m = bool(proj_look.get("mirror"))
            if occ % 2 == 1:
                it_look["mirror"] = not base_m
                changed = True
        if "footage" in L.backdrops(cat_obj) and "background" not in it_look and not proj_look.get("background"):
            if occ % 2 == 1 and "collection" in it:
                it_look["background"] = "footage"
                changed = True
        norm_look = kit.G.normalise_look(it_look, project=False)
        if changed:
            norm_look["_auto_varied"] = True
        it["look"] = norm_look
        if isinstance(it.get("kit_item"), dict):
            it["kit_item"]["look"] = {k: v for k, v in norm_look.items() if k != "_auto_varied"}
    return items


# ------------------------------------------------------------------ date & phrase helpers

def _coerce_iso_date(raw, fallback: str = "2025-11-01") -> str:
    """Guarantee a valid ISO YYYY-MM-DD date string for `cinegfx` `dt.date.fromisoformat`."""
    if isinstance(raw, dt.date):
        return raw.isoformat()
    s = str(raw or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        try:
            dt.date.fromisoformat(s)
            return s
        except ValueError:
            pass
    m = re.search(r"\b(January|February|March|April|May|June|July|August|September|October|November|December|"
                  r"Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?\s+(\d{1,2})(?:,\s*(\d{4}))?", s, re.I)
    if m:
        mon = _MONTH_NUM.get(m.group(1).lower().rstrip("."), 1)
        day = max(1, min(28 if mon == 2 else 30 if mon in (4, 6, 9, 11) else 31, int(m.group(2))))
        yr = int(m.group(3)) if m.group(3) else 2025
        return f"{yr:04d}-{mon:02d}-{day:02d}"
    m_yr = re.search(r"\b(19\d\d|20\d\d)\b", s)
    if m_yr:
        return f"{int(m_yr.group(1)):04d}-01-15"
    return fallback


def _synthetic_words_for_text(text: str, dur: float) -> tuple[list, list]:
    """Build `kit_item['words']` (`[[token, t0, t1, char_a, char_b], ...]`) and `pauses` across `dur`."""
    kit = load_kit()
    T = kit.cg_text
    text = str(text or "").strip() or "Case analysis."
    dur = max(2.5, float(dur or 6.0))
    usable = max(1.2, dur - 1.1)
    raw_spans = [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]
    if not raw_spans:
        return [["Case", 0.45, 0.95, 0, 4]], []
    weights = []
    expanded = []
    for ca, cb in raw_spans:
        subs = [(x, ca + p, ca + q) for x, p, q in T.token_spans(text[ca:cb])]
        if not subs:
            continue
        w_val = max(0.4, float(kit.TM.weight(text[ca:cb])))
        if re.search(r"[.?!][\"'”’)]*$", text[ca:cb]):
            pause_after = 0.28
        elif re.search(r"[,;:—–][\"'”’)]*$", text[ca:cb]):
            pause_after = 0.14
        else:
            pause_after = 0.0
        expanded.append((subs, w_val, pause_after))
        weights.append(w_val)
    if not expanded:
        return [["Case", 0.45, 0.95, 0, min(4, len(text))]], []
    total_pause = sum(p for _, _, p in expanded[:-1])
    speak_budget = max(0.8, usable - min(usable * 0.35, total_pause))
    pause_scale = min(1.0, (usable - speak_budget) / max(1e-6, total_pause)) if total_pause > 0 else 0.0
    total_w = sum(weights) or 1.0
    t = 0.45
    words_out = []
    pauses = []
    for idx, (subs, w_val, p_after) in enumerate(expanded):
        span_d = speak_budget * (w_val / total_w)
        for j, (tok, a, b) in enumerate(subs):
            t0 = round(t + span_d * j / len(subs), 3)
            t1 = round(t + span_d * (j + 1) / len(subs), 3)
            words_out.append([tok, t0, max(t0 + 0.04, t1), int(a), int(b)])
        t += span_d
        if idx < len(expanded) - 1 and p_after * pause_scale >= 0.12:
            p0 = round(t, 3)
            t += p_after * pause_scale
            pauses.append([p0, round(t, 3)])
    return words_out, pauses


_SPAN_WORDS_CACHE: dict[str, tuple[str, list, list]] = {}


def _project_words_for_span(project: dict | None, root: Path | None, start_s: float, end_s: float) -> tuple[str, list, list] | None:
    """Align actual spoken SRT cues + `narration.wav` acoustic speech bursts & breath pauses to `[start_s .. end_s]`."""
    if not project or not ((project.get("srt") or {}).get("blocks")):
        return None
    try:
        import numpy as np
        import motion_sync as ms
    except Exception:
        return None

    wins = ms.map_srt_to_master_windows(project, root=root)
    ov = [w for w in wins if w["end_ms"] / 1000.0 > start_s + 0.05 and w["start_ms"] / 1000.0 < end_s - 0.05 and w.get("text")]
    if not ov:
        return None

    vo_info = project.get("voiceover") or {}
    vo_file = None
    if root is not None and vo_info.get("path"):
        cand = (Path(root) / vo_info["path"]).resolve()
        if cand.is_file():
            vo_file = cand

    cache_sig = hashlib.sha1(json.dumps({
        "vo": str(vo_file or ""),
        "rev": str(vo_info.get("revision") or ""),
        "s": round(start_s, 3),
        "e": round(end_s, 3),
        "cues": [(w["start_ms"], w["end_ms"], w["vo_in_s"], w["vo_out_s"], w["text"]) for w in ov],
    }, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:20]
    if cache_sig in _SPAN_WORDS_CACHE:
        txt_c, w_c, p_c = _SPAN_WORDS_CACHE[cache_sig]
        return txt_c, copy.deepcopy(w_c), copy.deepcopy(p_c)

    kit = load_kit()
    T = kit.cg_text
    span_dur = max(0.5, end_s - start_s)

    joined_parts: list[str] = []
    words_out: list[list] = []
    char_offset = 0

    for cue in ov:
        raw_txt = re.sub(r"\s+", " ", str(cue["text"] or "").strip())
        if not raw_txt:
            continue
        if joined_parts:
            char_offset += 1  # single space separator in joined_text
        joined_parts.append(raw_txt)

        c_rel_in = max(0.02, cue["start_ms"] / 1000.0 - start_s)
        c_rel_out = min(span_dur - 0.02, cue["end_ms"] / 1000.0 - start_s)
        vo_in = float(cue["vo_in_s"])
        vo_dur = max(0.12, float(cue["vo_out_s"]) - vo_in)
        cue_dur = max(0.12, c_rel_out - c_rel_in)

        on_s, off_s = 0.0, cue_dur
        breaths: list[tuple[float, float]] = []
        if vo_file is not None and vo_dur >= 0.35:
            try:
                from motion_sfx import decode_audio_slice_mono, SAMPLE_RATE
                mono = decode_audio_slice_mono(vo_file, vo_in, min(vo_dur, 45.0))
                hop = max(1, int(0.010 * SAMPLE_RATE))  # 10ms acoustic frames
                nf = len(mono) // hop
                if nf >= 8:
                    rms = np.sqrt(np.mean(mono[:nf * hop].reshape(nf, hop) ** 2, axis=1))
                    pk = float(np.max(rms))
                    if pk > 1e-4:
                        scale_t = cue_dur / max(0.12, nf * 0.010)
                        act = np.where(rms >= pk * 0.08)[0]
                        if len(act) > 0:
                            on_s = min(cue_dur * 0.35, float(act[0]) * 0.010 * scale_t)
                            off_s = min(cue_dur, max(on_s + 0.18, float(act[-1] + 1) * 0.010 * scale_t))
                        quiet = rms < pk * 0.085
                        qi = int(act[0]) if len(act) else 0
                        q_end = int(act[-1]) if len(act) else nf
                        while qi < q_end:
                            if quiet[qi]:
                                qj = qi
                                while qj < q_end and quiet[qj]:
                                    qj += 1
                                if (qj - qi) >= 15 and qi > (act[0] + 12) and qj < (q_end - 12):
                                    b0 = float(qi) * 0.010 * scale_t
                                    b1 = float(qj) * 0.010 * scale_t
                                    breaths.append((b0, b1))
                                qi = qj
                            else:
                                qi += 1
            except Exception:
                pass

        # Group whitespace tokens into punctuation-bounded clauses so commas/colons snap to real breath pauses
        ws_spans = [(m.start(), m.end()) for m in re.finditer(r"\S+", raw_txt)]
        clauses: list[list[tuple[list, float]]] = [[]]
        for wi, (ca, cb) in enumerate(ws_spans):
            tok_raw = raw_txt[ca:cb]
            subs = [(x, char_offset + ca + p, char_offset + ca + q) for x, p, q in T.token_spans(tok_raw)]
            if not subs:
                continue
            w_val = max(0.35, float(kit.TM.weight(tok_raw)))
            clauses[-1].append((subs, w_val))
            if wi < len(ws_spans) - 1 and re.search(r"[,;:—–.?!][\"'”’)]*$", tok_raw):
                clauses.append([])
        clauses = [cl for cl in clauses if cl]
        if not clauses:
            char_offset += len(raw_txt)
            continue

        cl_weights = [sum(w for _, w in cl) for cl in clauses]
        tot_cl_w = sum(cl_weights) or 1.0
        # Match internal clause boundaries to detected acoustic breath valleys in order
        used_b = -1
        bounds: list[tuple[float, float]] = []
        cum_w = 0.0
        for ci in range(len(clauses) - 1):
            cum_w += cl_weights[ci]
            exp_t = on_s + (off_s - on_s) * (cum_w / tot_cl_w)
            best_idx = None
            best_dist = 1.45
            for bi in range(used_b + 1, len(breaths)):
                b_mid = 0.5 * (breaths[bi][0] + breaths[bi][1])
                dist = abs(b_mid - exp_t)
                if dist < best_dist:
                    best_dist = dist
                    best_idx = bi
            if best_idx is not None:
                used_b = best_idx
                bounds.append(breaths[best_idx])
            else:
                bounds.append((max(on_s + 0.08, exp_t - 0.05), min(off_s - 0.08, exp_t + 0.05)))

        seg_cursor = on_s
        for ci, cl in enumerate(clauses):
            seg_end = bounds[ci][0] if ci < len(bounds) else off_s
            if seg_end <= seg_cursor + 0.06:
                seg_end = min(off_s, seg_cursor + max(0.08, (off_s - on_s) * (cl_weights[ci] / tot_cl_w)))
            seg_span = max(0.06, seg_end - seg_cursor)
            cw = cl_weights[ci] or 1.0
            t_local = c_rel_in + seg_cursor
            for subs, w_val in cl:
                wd = seg_span * (w_val / cw)
                for j, (sub_tok, pa, pb) in enumerate(subs):
                    t0 = round(t_local + wd * j / len(subs), 3)
                    t1 = round(t_local + wd * (j + 1) / len(subs), 3)
                    words_out.append([sub_tok, t0, max(round(t0 + 0.04, 3), t1), int(pa), int(pb)])
                t_local += wd
            if ci < len(bounds):
                seg_cursor = max(seg_end, bounds[ci][1])

        char_offset += len(raw_txt)

    joined_text = " ".join(joined_parts)
    if not words_out or not joined_text:
        return None

    pauses = [
        [round(words_out[i][2], 3), round(words_out[i + 1][1], 3)]
        for i in range(len(words_out) - 1)
        if words_out[i + 1][1] - words_out[i][2] >= 0.12
    ]
    _SPAN_WORDS_CACHE[cache_sig] = (joined_text, copy.deepcopy(words_out), copy.deepcopy(pauses))
    return joined_text, words_out, pauses


_STOP_MATCH_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "was", "were", "said",
    "into", "near", "over", "under", "after", "before", "about", "their", "his", "her",
}


def _best_matching_subphrase(tl, raw_phrase: str, start_idx: int = 0) -> str | None:
    """Return `raw_phrase` if `tl.phrase` finds it, or the best distinctive 3/2/1-word subphrase in `tl`."""
    s = str(raw_phrase or "").strip()
    if not s:
        return None
    if tl.phrase(s, start_idx) is not None:
        return s
    if tl.phrase(s, 0) is not None:
        return s
    # Strip currency/punctuation symbols (e.g. "$4,200" -> "4,200" / "4200")
    s_clean = re.sub(r"[$#]", "", s).strip()
    if s_clean and tl.phrase(s_clean, start_idx) is not None:
        return s_clean
    toks = [re.sub(r"^[^\w']+|[^\w']+$", "", w) for w in s_clean.split()]
    toks = [w for w in toks if w]
    for n in (3, 2):
        for i in range(max(0, len(toks) - n + 1)):
            cand = " ".join(toks[i:i + n])
            if tl.phrase(cand, start_idx) is not None or tl.phrase(cand, 0) is not None:
                return cand
    for w in toks:
        wl = w.lower()
        if (len(wl) >= 4 or any(c.isdigit() for c in wl)) and wl not in _STOP_MATCH_WORDS:
            if tl.phrase(w, start_idx) is not None or tl.phrase(w, 0) is not None:
                return w
    return None


def _reconcile_payload_phrases_with_real_timeline(cat: str, payload: dict, real_text: str, words: list, pauses: list, dur: float) -> bool:
    """Ensure payload trigger phrases match `real_text` so `cinegfx` never skips an item; return False if unrelated."""
    kit = load_kit()
    WCls = kit.G.Word
    TLCls = kit.G.Timeline
    tl = TLCls(real_text, [WCls(w[0], float(w[1]), float(w[2]), int(w[3]), int(w[4])) for w in words], float(dur), [tuple(p) for p in pauses])

    matched = 0
    needed = 0
    if cat == "findings":
        cur = 0
        for it in (payload.get("items") or []):
            needed += 1
            m = _best_matching_subphrase(tl, it.get("phrase") or it.get("label") or "", cur)
            if m:
                it["phrase"] = m
                hit = tl.phrase(m, cur)
                if hit:
                    cur = hit[3]
                matched += 1
        q = payload.get("quote")
        if isinstance(q, dict) and q.get("quote"):
            if tl.phrase(q["quote"], 0) is None:
                mq = _best_matching_subphrase(tl, q["quote"], cur)
                if mq:
                    # Keep display quote intact if span matches ignoring case/smart quotes
                    pass
    elif cat == "timeline":
        cur = 0
        for ev in (payload.get("events") or []):
            needed += 1
            md = _best_matching_subphrase(tl, ev.get("phrase_date") or ev.get("clock") or ev.get("date") or "", cur)
            mc = _best_matching_subphrase(tl, ev.get("phrase_clause") or ev.get("label") or "", cur)
            if md:
                ev["phrase_date"] = md
            if mc:
                ev["phrase_clause"] = mc
            if md or mc:
                matched += 1
                hit = tl.phrase(md or mc, cur)
                if hit:
                    cur = hit[3]
    elif cat == "contradiction":
        for side in ("official", "family"):
            for k in (payload.get(side) or []):
                needed += 1
                m = _best_matching_subphrase(tl, k.get("phrase") or k.get("text") or "", 0)
                if m:
                    k["phrase"] = m
                    matched += 1
    elif cat == "legal":
        cur = 0
        for ch in (payload.get("charges") or []):
            needed += 1
            if tl.phrase(ch, cur) is not None:
                hit = tl.phrase(ch, cur)
                cur = hit[3]
                matched += 1
        if payload.get("date"):
            try:
                d_obj = dt.date.fromisoformat(payload["date"])
                long_d = f"{d_obj.strftime('%B')} {d_obj.day}, {d_obj.year}"
                short_d = f"{d_obj.strftime('%B')} {d_obj.day}"
                for dc in (payload.get("date_phrase"), long_d, short_d):
                    if dc and tl.phrase(str(dc), 0) is not None:
                        payload["date_phrase"] = str(dc)
                        break
            except ValueError:
                pass
    elif cat == "digital":
        for it in (payload.get("items") or []):
            needed += 1
            m = _best_matching_subphrase(tl, it.get("phrase") or it.get("label") or "", 0)
            if m:
                it["phrase"] = m
                matched += 1
            ms_p = _best_matching_subphrase(tl, it.get("status_phrase") or it.get("status") or "", 0)
            if ms_p:
                it["status_phrase"] = ms_p
        for r in (payload.get("route") or []):
            mr = _best_matching_subphrase(tl, r.get("phrase") or r.get("what") or "", 0)
            if mr:
                r["phrase"] = mr
    elif cat == "dossier":
        cur = 0
        for r in (payload.get("rows") or []):
            m = _best_matching_subphrase(tl, r.get("phrase") or r.get("value") or "", cur)
            if m:
                r["phrase"] = m
                hit = tl.phrase(m, cur)
                if hit:
                    cur = hit[3]
    elif cat == "messages":
        cur = 0
        for msg in (payload.get("messages") or []):
            m = _best_matching_subphrase(tl, msg.get("phrase") or msg.get("time") or msg.get("body") or "", cur)
            if m:
                msg["phrase"] = m
                hit = tl.phrase(m, cur)
                if hit:
                    cur = hit[3]
    elif cat == "location":
        cur = 0
        for st in (payload.get("stops") or []):
            m = _best_matching_subphrase(tl, st.get("phrase") or st.get("title") or "", cur)
            if m:
                st["phrase"] = m
                hit = tl.phrase(m, cur)
                if hit:
                    cur = hit[3]
    elif cat == "financial":
        cur = 0
        for nd in (payload.get("nodes") or []):
            m = _best_matching_subphrase(tl, nd.get("phrase") or nd.get("amount") or nd.get("title") or "", cur)
            if m:
                nd["phrase"] = m
                hit = tl.phrase(m, cur)
                if hit:
                    cur = hit[3]
    elif cat == "turning":
        if payload.get("date"):
            try:
                d_obj = dt.date.fromisoformat(payload["date"])
                for dc in (payload.get("date_phrase"), f"{d_obj.strftime('%B')} {d_obj.day}, {d_obj.year}", f"{d_obj.strftime('%B')} {d_obj.day}"):
                    if dc and tl.phrase(str(dc), 0) is not None:
                        payload["date_phrase"] = str(dc)
                        break
            except ValueError:
                pass
        for key in ("event_phrase", "event", "charge"):
            if payload.get(key) and tl.phrase(str(payload[key]), 0) is None:
                mk = _best_matching_subphrase(tl, str(payload[key]), 0)
                if mk and key == "event_phrase":
                    payload[key] = mk

    if needed > 0 and matched < needed:
        return False
    return True


# ------------------------------------------------------------------ kit_item <-> Storyroom Sequence

def _content_hash(content: dict | None) -> str:
    return hashlib.sha1(json.dumps(content or {}, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:12]


def kit_item_to_content(kit_item: dict) -> dict:
    """Populate `seq['content']` matching the exact schema used by `static/motion_graphics.js`."""
    cat = kit_item.get("category")
    p = kit_item.get("payload") or {}
    if cat == "findings":
        q = p.get("quote") or {}
        src = str(p.get("source") or "Investigators")
        surname = src.split()[-1].upper() if src.split() else "INVESTIGATORS"
        kicker = f"CHAPTER {p['chapter_no']} · {p['chapter']}" if p.get("chapter_no") and p.get("chapter") else (p.get("chapter") or "INVESTIGATIVE FINDINGS")
        subkicker = f"{p.get('agency') or 'POLICE'} BRIEFING · {p['briefing']}" if p.get("briefing") else (p.get("agency") or "")
        return {
            "kicker": kicker,
            "title": f"WHAT {surname} SAID",
            "person_name": src,
            "person_role": p.get("role") or "",
            "subkicker": subkicker,
            "findings": [
                {
                    "title": it.get("label") or "",
                    "subline": it.get("evidence") or it.get("note") or "",
                    "status": it.get("status") or "DOCUMENTED",
                    "kind": it.get("kind") or "open",
                    "phrase": it.get("phrase") or "",
                }
                for it in (p.get("items") or [])
            ],
            "quote": q.get("quote") or "",
            "quote_attribution": q.get("by") or "",
        }
    if cat == "timeline":
        evs = p.get("events") or []
        d0 = evs[0].get("date", "") if evs else ""
        d1 = evs[-1].get("date", "") if evs else ""
        return {
            "kicker": f"CHAPTER {p['chapter_no']}" if p.get("chapter_no") else "CHRONOLOGY",
            "date_span": f"{d0} — {d1}".strip(" —"),
            "title": p.get("chapter") or kit_item.get("label") or "Chronological Timeline",
            "clock_mode": bool(p.get("clock")),
            "events": [
                {
                    "date": (f"{e['clock']} {e.get('ampm', '')}".strip() if e.get("clock") else e.get("date") or ""),
                    "iso_date": e.get("date") or "",
                    "event": e.get("label") or "",
                    "detail": e.get("sub") or "",
                }
                for e in evs
            ],
        }
    if cat == "contradiction":
        fam = (p.get("family") or [{}])[0] if (p.get("family") or []) else {}
        off = (p.get("official") or [{}])[0] if (p.get("official") or []) else {}
        labels = p.get("labels") or {}
        return {
            "verified_label": labels.get("family") or fam.get("who") or "FIRST ACCOUNT",
            "conflicting_label": labels.get("official") or off.get("who") or "OFFICIAL ACCOUNTS",
            "first_speaker": fam.get("who") or "FIRST ACCOUNT",
            "second_speaker": off.get("who") or "OFFICIAL ACCOUNT",
            "first_account": fam.get("text") or "",
            "verified": fam.get("text") or "",
            "first_quote": (p.get("context") or {}).get("quote") or "",
            "second_account": off.get("text") or "",
            "conflicting": off.get("text") or "",
            "highlights": list(p.get("topic") or []),
        }
    if cat == "legal":
        outcome = str(p.get("outcome") or "").upper()
        parts = outcome.split(None, 1)
        return {
            "court": p.get("court") or "Court Record",
            "proceeding": f"{p.get('hearing') or 'Hearing'} · {p.get('date') or ''}".strip(" ·"),
            "date": p.get("date") or "",
            "defendant": p.get("defendant") or "",
            "judge": f"{p.get('judge_title') or 'Judge'} {p['judge']}".strip() if p.get("judge") else "",
            "charges": list(p.get("charges") or []),
            "stamp": parts[0] if parts else outcome,
            "stamp_sub": parts[1] if len(parts) > 1 else "",
            "verdict": outcome,
        }
    if cat == "digital":
        return {
            "kicker": "EVIDENCE ANALYSIS",
            "source_label": p.get("by") or "INVESTIGATORS",
            "evidence": [
                {
                    "code": f"E{i + 1:02d}",
                    "title": it.get("label") or "",
                    "description": it.get("detail") or "",
                    "status": it.get("status") or "",
                }
                for i, it in enumerate(p.get("items") or [])
            ],
            "connections": [
                {
                    "title": r.get("what") or "",
                    "detail": r.get("verb") or "tracked to",
                    "terminal": i == len(p.get("route") or []) - 1,
                }
                for i, r in enumerate(p.get("route") or [])
            ],
        }
    if cat == "dossier":
        return {
            "subject": p.get("subject") or "",
            "person_name": p.get("subject") or "",
            "subtitle": p.get("subtitle") or "",
            "file_code": p.get("file_code") or "",
            "badge": p.get("badge") or "",
            "rows": [
                {"label": r.get("label") or "", "value": r.get("value") or "", "phrase": r.get("phrase") or ""}
                for r in (p.get("rows") or [])
            ],
        }
    if cat == "transcript":
        return {
            "header": p.get("header") or "",
            "timestamp": p.get("timestamp") or "",
            "speaker": p.get("speaker") or "",
            "quote": p.get("quote") or "",
        }
    if cat == "messages":
        return {
            "exhibit": p.get("exhibit") or "",
            "title_top": p.get("title_top") or "PHONE",
            "title_bottom": p.get("title_bottom") or "EXTRACTION",
            "thread_header": p.get("thread_header") or "RECOVERED TEXT MESSAGES",
            "lead_status": p.get("lead_status") or "",
            "device": p.get("device") or "",
            "tool": p.get("tool") or "",
            "messages": [
                {
                    "side": m.get("side") or "in",
                    "sender": m.get("sender") or "",
                    "time": m.get("time") or "",
                    "body": m.get("body") or "",
                }
                for m in (p.get("messages") or [])
            ],
            "alert": p.get("alert") or "",
        }
    if cat == "location":
        return {
            "corridor": p.get("corridor") or "",
            "miles": float(p.get("miles") or 12.0),
            "minutes": int(p.get("minutes") or 20),
            "stops": [
                {"title": s.get("title") or "", "sub": s.get("sub") or ""}
                for s in (p.get("stops") or [])
            ],
            "discrepancy": p.get("discrepancy") or "",
        }
    if cat == "financial":
        return {
            "exhibit": p.get("exhibit") or "",
            "headline": p.get("headline") or "",
            "total_value": int(p.get("total_value") or 0),
            "total_label": p.get("total_label") or "",
            "nodes": [
                {"date": n.get("date") or "", "title": n.get("title") or "", "sub": n.get("sub") or "", "amount": n.get("amount") or "$0"}
                for n in (p.get("nodes") or [])
            ],
            "finding": p.get("finding") or "",
        }
    # turning
    iso_d = str(p.get("date") or "")
    yr = iso_d[:4] if len(iso_d) >= 4 else ""
    return {
        "question": p.get("question") or "",
        "pivot_date": iso_d,
        "year": yr,
        "elapsed": p.get("span_label") or (f"{p['days']} DAYS" if p.get("days") else ""),
        "headline": f"{p.get('who') or ''} {p.get('event') or ''}".strip(),
        "status": p.get("charge") or "",
        "person_name": p.get("subject") or "",
        "days": p.get("days") or 0,
        "incident": p.get("incident") or "incident",
    }


def content_to_fields(template_id: str, content: dict) -> dict:
    """Normalize Studio UI `seq['content']` into the structured `fields` dict consumed by `fields_to_kit_payload_and_text`."""
    c = content or {}
    if template_id == "investigative_findings":
        rows = []
        for item in (c.get("findings") or []):
            if isinstance(item, dict):
                rows.append({
                    "label": item.get("title") or item.get("label") or "",
                    "detail": item.get("subline") or item.get("detail") or item.get("description") or "",
                    "status": item.get("status") or "",
                    "kind": item.get("kind") or ("ruled" if "NOT" in str(item.get("status") or "").upper() or "RULED" in str(item.get("status") or "").upper() else "open"),
                    "phrase": item.get("phrase") or item.get("title") or item.get("label") or "",
                })
            elif isinstance(item, str) and item.strip():
                rows.append({"label": item.strip(), "detail": "", "status": "", "kind": "open", "phrase": item.strip()})
        return {
            "chapter_kicker": c.get("kicker") or "",
            "title": c.get("title") or "",
            "source_name": c.get("person_name") or c.get("source_name") or "Investigators",
            "source_role": c.get("person_role") or c.get("source_role") or "",
            "agency": c.get("subkicker") or "",
            "findings": rows,
            "quote": c.get("quote") or "",
            "quote_attribution": c.get("quote_attribution") or c.get("person_name") or "",
        }
    if template_id == "chronological_timeline":
        evs = []
        for e in (c.get("events") or []):
            if isinstance(e, dict):
                evs.append({
                    "date": e.get("date") or "",
                    "iso_date": e.get("iso_date") or e.get("date") or "",
                    "label": e.get("event") or e.get("label") or e.get("title") or "",
                    "sub": e.get("detail") or e.get("sub") or "",
                    "phrase_date": e.get("phrase_date") or "",
                    "phrase_clause": e.get("phrase_clause") or "",
                })
        return {
            "chapter_kicker": c.get("kicker") or "",
            "title": c.get("title") or "Case Timeline",
            "clock_mode": bool(c.get("clock_mode")),
            "events": evs,
        }
    if template_id == "conflicting_accounts":
        return {
            "left_header": c.get("verified_label") or "FIRST ACCOUNT",
            "left_speaker": c.get("first_speaker") or c.get("verified_label") or "SPEAKER A",
            "left_via": c.get("first_via") or "",
            "left_statement": c.get("first_account") or c.get("verified") or "",
            "left_phrase": c.get("left_phrase") or "",
            "right_header": c.get("conflicting_label") or "OFFICIAL ACCOUNT",
            "right_speaker": c.get("second_speaker") or c.get("conflicting_label") or "SPEAKER B",
            "right_via": c.get("second_via") or "",
            "right_statement": c.get("second_account") or c.get("conflicting") or "",
            "right_phrase": c.get("right_phrase") or "",
        }
    if template_id == "legal_proceedings":
        proc = str(c.get("proceeding") or "")
        hearing = proc.split("·")[0].strip() if "·" in proc else (proc or "Hearing")
        date_part = proc.split("·", 1)[1].strip() if "·" in proc else (c.get("date") or "")
        judge_raw = str(c.get("judge") or "").strip()
        j_title = "Judge"
        j_name = judge_raw
        for pref in ("Magistrate ", "Circuit Judge ", "District Judge ", "Justice ", "Judge "):
            if judge_raw.startswith(pref):
                j_title = pref.strip()
                j_name = judge_raw[len(pref):].strip()
                break
        stamp_full = str(c.get("verdict") or f"{c.get('stamp') or ''} {c.get('stamp_sub') or ''}").strip()
        return {
            "court": c.get("court") or "Court Record",
            "hearing_header": hearing,
            "date": date_part,
            "date_phrase": c.get("date_phrase") or date_part,
            "defendant": c.get("defendant") or "",
            "charges": list(c.get("charges") or []),
            "judge": j_name,
            "judge_title": j_title,
            "status_stamp": stamp_full,
        }
    if template_id == "evidence_analysis":
        return {
            "header": c.get("kicker") or "EVIDENCE ANALYSIS",
            "source_header": c.get("source_label") or "INVESTIGATORS",
            "evidence_items": [
                {
                    "code": e.get("code") or f"E{i + 1:02d}",
                    "title": e.get("title") or e.get("label") or "",
                    "detail": e.get("description") or e.get("text") or e.get("detail") or "",
                    "status": e.get("status") or "",
                    "phrase": e.get("phrase") or "",
                    "status_phrase": e.get("status_phrase") or "",
                }
                for i, e in enumerate(c.get("evidence") or [])
                if isinstance(e, dict)
            ],
            "route_nodes": [
                {
                    "verb": n.get("detail") or "tracked to",
                    "label": n.get("title") or n.get("label") or "",
                    "phrase": n.get("phrase") or "",
                }
                for n in (c.get("connections") or [])
                if isinstance(n, dict) and (n.get("title") or n.get("label"))
            ],
            "place": c.get("place") or "",
        }
    if template_id == "person_dossier":
        return {
            "subject": c.get("subject") or c.get("person_name") or "",
            "subtitle": c.get("subtitle") or "",
            "file_code": c.get("file_code") or "",
            "badge": c.get("badge") or "",
            "badge_phrase": c.get("badge_phrase") or "",
            "rows": list(c.get("rows") or []),
        }
    if template_id == "audio_transcript":
        return {
            "header": c.get("header") or "",
            "timestamp": c.get("timestamp") or "",
            "speaker": c.get("speaker") or "",
            "quote": c.get("quote") or "",
        }
    if template_id == "message_thread":
        return {
            "exhibit": c.get("exhibit") or "",
            "title_top": c.get("title_top") or "PHONE",
            "title_bottom": c.get("title_bottom") or "EXTRACTION",
            "thread_header": c.get("thread_header") or "RECOVERED TEXT MESSAGES",
            "lead_status": c.get("lead_status") or "",
            "device": c.get("device") or "",
            "device_phrase": c.get("device_phrase") or "",
            "tool": c.get("tool") or "",
            "tool_phrase": c.get("tool_phrase") or "",
            "messages": list(c.get("messages") or []),
            "alert": c.get("alert") or "",
            "alert_phrase": c.get("alert_phrase") or "",
        }
    if template_id == "location_distance":
        return {
            "corridor": c.get("corridor") or "",
            "miles": float(c.get("miles") or 12.0),
            "minutes": int(c.get("minutes") or 20),
            "stops": list(c.get("stops") or []),
            "route_end_phrase": c.get("route_end_phrase") or "",
            "discrepancy": c.get("discrepancy") or "",
            "discrepancy_phrase": c.get("discrepancy_phrase") or "",
        }
    if template_id == "financial_trail":
        return {
            "exhibit": c.get("exhibit") or "",
            "headline": c.get("headline") or "",
            "total_value": int(c.get("total_value") or 0),
            "total_label": c.get("total_label") or "",
            "total_phrase": c.get("total_phrase") or "",
            "nodes": list(c.get("nodes") or []),
            "finding": c.get("finding") or "",
            "finding_phrase": c.get("finding_phrase") or "",
        }
    # case_turning_point
    p_date = str(c.get("pivot_date") or "").strip()
    yr = str(c.get("year") or "").strip()
    if p_date and yr and yr not in p_date and not re.match(r"^\d{4}-\d{2}-\d{2}$", p_date):
        p_date = f"{p_date}, {yr}"
    el_str = str(c.get("elapsed") or "")
    m_days = re.search(r"(\d+)\s*day", el_str, re.I)
    days_val = int(m_days.group(1)) if m_days else int(c.get("days") or 14)
    return {
        "question": c.get("question") or "",
        "pivot_date": p_date,
        "date_phrase": c.get("date_phrase") or p_date,
        "days_elapsed": days_val,
        "elapsed_label": el_str,
        "incident": c.get("incident") or "incident",
        "who": c.get("who") or "",
        "event": c.get("event") or c.get("headline") or "Case Turning Point",
        "event_phrase": c.get("event_phrase") or "",
        "headline": c.get("headline") or "Case Turning Point",
        "subheadline": c.get("status") or "",
        "subject_name": c.get("person_name") or "",
        "subject_age": c.get("subject_age") or "",
    }


def kit_item_to_fields(kit_item: dict) -> dict:
    """Extract editable Studio UI `fields` from a `storyroom_kit` item's `payload`."""
    cat = kit_item.get("category")
    p = kit_item.get("payload") or {}
    if cat == "findings":
        q = p.get("quote") or {}
        return {
            "chapter_kicker": f"CHAPTER {p['chapter_no']} · {p['chapter']}" if p.get("chapter_no") and p.get("chapter") else (p.get("chapter") or ""),
            "title": f"WHAT {str(p.get('source') or 'INVESTIGATORS').split()[-1].upper()} SAID",
            "source_name": p.get("source") or "Investigators",
            "source_role": p.get("role") or "",
            "agency": p.get("agency") or "",
            "briefing_date": p.get("briefing") or "",
            "findings": [
                {
                    "label": it.get("label") or "",
                    "detail": it.get("evidence") or it.get("note") or "",
                    "status": it.get("status") or "UNDER REVIEW",
                    "kind": it.get("kind") or "open",
                    "phrase": it.get("phrase") or it.get("label") or "",
                }
                for it in (p.get("items") or [])
            ],
            "quote": q.get("quote") or "",
            "quote_attribution": q.get("by") or "",
        }
    if cat == "timeline":
        return {
            "chapter_kicker": f"CHAPTER {p['chapter_no']}" if p.get("chapter_no") else "CHRONOLOGY",
            "title": p.get("chapter") or kit_item.get("label") or "Case Timeline",
            "clock_mode": bool(p.get("clock")),
            "incident_date": p.get("incident") or "",
            "events": [
                {
                    "date": ev.get("clock") or ev.get("date") or "",
                    "iso_date": ev.get("date") or "",
                    "clock": ev.get("clock") or "",
                    "ampm": ev.get("ampm") or "",
                    "label": ev.get("label") or "",
                    "sub": ev.get("sub") or "",
                    "phrase_date": ev.get("phrase_date") or "",
                    "phrase_clause": ev.get("phrase_clause") or "",
                }
                for ev in (p.get("events") or [])
            ],
        }
    if cat == "contradiction":
        fam = (p.get("family") or [{}])[0] if (p.get("family") or []) else {}
        off = (p.get("official") or [{}])[0] if (p.get("official") or []) else {}
        labels = p.get("labels") or {}
        return {
            "left_header": labels.get("family") or "ACCOUNT A",
            "left_speaker": fam.get("who") or "SPEAKER A",
            "left_statement": fam.get("text") or "",
            "right_header": labels.get("official") or "OFFICIAL ACCOUNTS",
            "right_speaker": off.get("who") or "SPEAKER B",
            "right_statement": off.get("text") or "",
            "family_cards": copy.deepcopy(p.get("family") or []),
            "official_cards": copy.deepcopy(p.get("official") or []),
        }
    if cat == "legal":
        return {
            "court": p.get("court") or "Criminal Court",
            "hearing_header": p.get("hearing") or "Hearing",
            "date": p.get("date") or "",
            "defendant": p.get("defendant") or "",
            "charges": list(p.get("charges") or []),
            "judge": p.get("judge") or "",
            "judge_title": p.get("judge_title") or "Judge",
            "status_stamp": (p.get("outcome") or "").upper(),
            "attribution": p.get("attrib") or "",
        }
    if cat == "digital":
        return {
            "header": "EVIDENCE ANALYSIS",
            "source_header": p.get("by") or "INVESTIGATORS",
            "briefing_date": p.get("briefing") or "",
            "evidence_items": [
                {
                    "code": f"E{i + 1:02d}",
                    "title": it.get("label") or "",
                    "detail": it.get("detail") or "",
                    "status": it.get("status") or "",
                    "phrase": it.get("phrase") or "",
                }
                for i, it in enumerate(p.get("items") or [])
            ],
            "route_nodes": [
                {
                    "verb": r.get("verb") or "tracked to",
                    "label": r.get("what") or "",
                    "phrase": r.get("phrase") or "",
                }
                for r in (p.get("route") or [])
            ],
        }
    if cat in EXT_KIT_TO_EDITOR:
        return copy.deepcopy(p)
    if cat == "turning":
        return {
            "question": p.get("question") or "",
            "pivot_date": p.get("date") or "",
            "days_elapsed": p.get("days") or 0,
            "elapsed_label": p.get("span_label") or (f"{p['days']} DAYS" if p.get("days") else ""),
            "incident": p.get("incident") or "incident",
            "who": p.get("who") or "",
            "headline": f"{p.get('who') or ''} {p.get('event') or ''}".strip() or "CASE TURNING POINT",
            "event": p.get("event") or "arrested",
            "subheadline": p.get("charge") or "",
            "subject_name": p.get("subject") or "",
            "subject_age": p.get("age") or "",
        }
    return {}


def fields_to_kit_payload_and_text(template_id: str, fields: dict, base_text: str = "", base_payload: dict | None = None) -> tuple[str, dict, str]:
    """Build `(kit_category, valid_payload, valid_narration_text)` from Studio `fields` so `cinegfx` renders every item."""
    cat = EDITOR_TO_KIT.get(template_id, template_id)
    f = fields or {}
    bp = copy.deepcopy(base_payload or {})
    sentences: list[str] = []

    if cat == "findings":
        source = str(f.get("source_name") or bp.get("source") or "Lead Investigator").strip()
        role = str(f.get("source_role") or bp.get("role") or "Investigator").strip()
        chap_raw = str(f.get("chapter_kicker") or bp.get("chapter") or "Investigative Findings").strip()
        chap_clean = re.sub(r"^CHAPTER\s+\d+\s*[·—-]\s*", "", chap_raw, flags=re.I).strip() or "Investigative Findings"
        items_in = f.get("findings") if isinstance(f.get("findings"), list) else []
        items_out = []
        for idx, row in enumerate(items_in[:5]):
            if not isinstance(row, dict):
                continue
            lbl = str(row.get("label") or f"Finding {idx + 1}").strip().upper()
            status = str(row.get("status") or "UNDER REVIEW").strip().upper()
            detail = str(row.get("detail") or "").strip()
            kind = str(row.get("kind") or ("ruled" if "NOT" in status or "RULED" in status else "open"))
            phrase = str(row.get("phrase") or lbl).strip()
            sentences.append(f"{source} noted {phrase}: {detail or status.lower()}.")
            items_out.append({
                "label": lbl,
                "status": status,
                "kind": kind,
                "phrase": phrase,
                "source": source,
                "evidence": detail or f"{source} reported {lbl.lower()}",
                "note": detail,
            })
        if not items_out:
            phrase = "key investigative finding"
            sentences.append(f"{source} outlined the {phrase}.")
            items_out.append({"label": "KEY FINDING", "status": "UNDER REVIEW", "kind": "open", "phrase": phrase, "source": source, "evidence": ""})
        quote_txt = str(f.get("quote") or "").strip()
        quote_obj = None
        if quote_txt:
            sentences.append(f"\"{quote_txt}\"")
            quote_obj = {"quote": quote_txt, "by": str(f.get("quote_attribution") or source).strip(), "via": ""}
        briefing = _coerce_iso_date(f.get("briefing_date"), "") if f.get("briefing_date") else (bp.get("briefing") or None)
        payload = {
            "source": source,
            "role": role,
            "items": items_out,
            "quote": quote_obj,
            "briefing": briefing if briefing else None,
            "agency": str(f.get("agency") or bp.get("agency") or "").strip() or None,
            "chapter": chap_clean,
            "chapter_no": bp.get("chapter_no"),
        }

    elif cat == "timeline":
        evs_in = f.get("events") if isinstance(f.get("events"), list) else []
        evs_out = []
        clock_mode = bool(f.get("clock_mode"))
        for idx, ev in enumerate(evs_in[:6]):
            if not isinstance(ev, dict):
                continue
            disp_d = str(ev.get("date") or "").strip()
            raw_d = str(ev.get("iso_date") or disp_d).strip()
            clk_m = re.match(r"^(\d{1,2}:\d{2})(?:\s*(AM|PM))?$", disp_d or raw_d, re.I)
            clock_val = str(ev.get("clock") or (clk_m.group(1) if clk_m else "")).strip()
            ampm_val = str(ev.get("ampm") or (clk_m.group(2).upper() if clk_m and clk_m.group(2) else "")).strip()
            if clock_val:
                clock_mode = True
            iso_d = _coerce_iso_date(ev.get("iso_date") or raw_d, f"2025-03-{min(28, 3 + idx):02d}")
            lbl = str(ev.get("label") or f" Chronological event {idx + 1}").strip()
            sub = str(ev.get("sub") or "").strip()
            p_date = str(ev.get("phrase_date") or clock_val or raw_d or iso_d).strip()
            clause = f"On {p_date}, {lbl}."
            p_clause = str(ev.get("phrase_clause") or clause[:40]).strip()
            sentences.append(clause)
            evs_out.append({
                "date": iso_d,
                "clock": clock_val,
                "ampm": ampm_val,
                "label": lbl,
                "sub": sub,
                "phrase_date": p_date,
                "phrase_clause": p_clause,
                "rel": ev.get("rel") if isinstance(ev.get("rel"), dict) else None,
                "sent": idx + 1,
                "people": list(ev.get("people") or []),
                "tag": str(ev.get("tag") or ""),
            })
        if not evs_out:
            for idx, (d_iso, lbl) in enumerate([("2025-03-03", "Initial report filed"), ("2025-03-05", "Key evidence recovered"), ("2025-03-09", "Investigation expanded")]):
                clause = f"On {d_iso}, {lbl}."
                sentences.append(clause)
                evs_out.append({"date": d_iso, "clock": "", "ampm": "", "label": lbl, "sub": "", "phrase_date": d_iso, "phrase_clause": clause[:40], "rel": None, "sent": idx + 1, "people": [], "tag": ""})
        payload = {
            "events": evs_out,
            "chapter": str(f.get("title") or bp.get("chapter") or "Chronological Timeline").strip(),
            "chapter_no": bp.get("chapter_no"),
            "incident": _coerce_iso_date(f.get("incident_date"), evs_out[0]["date"]) if f.get("incident_date") else bp.get("incident"),
            "clock": clock_mode,
        }

    elif cat == "contradiction":
        l_who_raw = str(f.get("left_speaker") or "ACCOUNT A").strip()
        r_who_raw = str(f.get("right_speaker") or "OFFICIAL ACCOUNT").strip()
        l_who = l_who_raw.upper()
        r_who = r_who_raw.upper()
        l_via = str(f.get("left_via") or "").strip()
        r_via = str(f.get("right_via") or "").strip()
        l_txt = str(f.get("left_statement") or "Stated the first version of events.").strip()
        r_txt = str(f.get("right_statement") or "Reported an opposing version of events.").strip()
        l_phrase = str(f.get("left_phrase") or " ".join(l_txt.split()[:5])).strip()
        r_phrase = str(f.get("right_phrase") or " ".join(r_txt.split()[:5])).strip()
        sentences.append(f"{l_who} said {l_txt}.")
        sentences.append(f"{r_who} said {r_txt}.")
        payload = {
            "official": [{"who": r_who, "via": r_via, "cite": "", "text": r_txt, "negated": False, "phrase": r_phrase}],
            "family": [{"who": l_who, "via": l_via, "cite": "", "text": l_txt, "negated": False, "phrase": l_phrase}],
            "topic": bp.get("topic") or ["opposed"],
            "context": bp.get("context"),
            "chapter": bp.get("chapter") or "Conflicting Accounts",
            "labels": {
                "family": str(f.get("left_header") or (bp.get("labels") or {}).get("family") or "FIRST ACCOUNT").strip().upper(),
                "official": str(f.get("right_header") or (bp.get("labels") or {}).get("official") or "OFFICIAL ACCOUNT").strip().upper(),
            },
        }

    elif cat == "legal":
        court = str(f.get("court") or bp.get("court") or "Criminal Court").strip()
        hearing = str(f.get("hearing_header") or bp.get("hearing") or "Court Proceeding").strip()
        iso_d = _coerce_iso_date(f.get("date") or bp.get("date"), "2025-11-11") if (f.get("date") or bp.get("date")) else ""
        defendant = str(f.get("defendant") or bp.get("defendant") or "defendant").strip()
        charges_in = f.get("charges") if isinstance(f.get("charges"), list) else []
        charges = [str(c).strip() for c in charges_in if str(c).strip()][:5] or ["felony count"]
        judge = str(f.get("judge") or bp.get("judge") or "").strip()
        judge_title = str(f.get("judge_title") or bp.get("judge_title") or "Judge").strip()
        outcome = str(f.get("status_stamp") or bp.get("outcome") or "").strip().lower()
        attrib = str(f.get("attribution") or bp.get("attrib") or "").strip() or None
        sentences.append(f"In {court}, {defendant} faced charges of {', '.join(charges)}.")
        if judge:
            sentences.append(f"Before {judge_title} {judge}, the outcome was {outcome or 'recorded'}.")
        elif outcome:
            sentences.append(f"The court ordered {outcome}.")
        payload = {
            "charges": charges,
            "court": court,
            "judge": judge,
            "outcome": outcome,
            "date": iso_d,
            "date_phrase": str(f.get("date_phrase") or iso_d or court).strip(),
            "hearing": hearing,
            "attrib": attrib,
            "defendant": defendant,
            "judge_title": judge_title,
        }

    elif cat == "digital":
        evs_in = f.get("evidence_items") if isinstance(f.get("evidence_items"), list) else []
        items_out = []
        for idx, it in enumerate(evs_in[:6]):
            if not isinstance(it, dict):
                continue
            lbl = str(it.get("title") or it.get("label") or f"EVIDENCE {idx + 1}").strip().upper()
            detail = str(it.get("detail") or "").strip()
            status = str(it.get("status") or "").strip().upper()
            phrase = str(it.get("phrase") or lbl).strip()
            s_phrase = str(it.get("status_phrase") or (status.lower() if status else "")).strip()
            sentences.append(f"Investigators logged {phrase} {('— ' + s_phrase) if s_phrase else ''}.")
            items_out.append({
                "label": lbl,
                "phrase": phrase,
                "sent": idx + 1,
                "status": status,
                "status_phrase": s_phrase,
                "detail": detail,
            })
        if not items_out:
            items_out.append({"label": "SURVEILLANCE VIDEO", "phrase": "surveillance video", "sent": 1, "status": "VERIFIED", "status_phrase": "verified", "detail": ""})
            sentences.append("Investigators logged surveillance video — verified.")
        routes_in = f.get("route_nodes") if isinstance(f.get("route_nodes"), list) else []
        route_out = []
        for r in routes_in[:5]:
            if not isinstance(r, dict):
                continue
            what = str(r.get("label") or r.get("what") or "").strip()
            if not what:
                continue
            verb = str(r.get("verb") or "tracked to").strip()
            phrase = str(r.get("phrase") or f"{verb} {what}").strip()
            sentences.append(f"Suspect {phrase}.")
            route_out.append({"verb": verb, "what": what, "phrase": phrase})
        briefing = _coerce_iso_date(f.get("briefing_date"), "") if f.get("briefing_date") else (bp.get("briefing") or None)
        payload = {
            "items": items_out,
            "route": route_out,
            "origin": bp.get("origin"),
            "origin_loc": bp.get("origin_loc"),
            "time": bp.get("time"),
            "date": bp.get("date"),
            "briefing": briefing or None,
            "place": str(f.get("place") or bp.get("place") or "").strip() or None,
            "nyc": bool(bp.get("nyc", False)),
            "by": str(f.get("source_header") or bp.get("by") or "INVESTIGATORS").strip().upper(),
            "incident": bp.get("incident") or "incident",
        }

    elif cat == "dossier":
        subj = str(f.get("subject") or bp.get("subject") or "").strip()
        rows_in = f.get("rows") if isinstance(f.get("rows"), list) else (bp.get("rows") or [])
        rows_out = []
        for idx, r in enumerate(rows_in[:4]):
            if not isinstance(r, dict):
                continue
            lbl = str(r.get("label") or "").strip().upper()
            val = str(r.get("value") or "").strip().upper()
            if not val:
                continue
            phrase = str(r.get("phrase") or " ".join(val.split()[:4])).strip()
            sentences.append(f"{subj} — {lbl}: {val}.")
            rows_out.append({"label": lbl, "value": val, "phrase": phrase})
        if not rows_out:
            rows_out = [
                {"label": "ROLE", "value": "NAMED SUBJECT", "phrase": "named subject"},
                {"label": "STATUS", "value": "UNDER INVESTIGATION", "phrase": "under investigation"},
            ]
            sentences.append(f"{subj} is a named subject under investigation.")
        payload = {
            "subject": subj,
            "subtitle": str(f.get("subtitle") or bp.get("subtitle") or "").strip(),
            "file_code": str(f.get("file_code") or bp.get("file_code") or "").strip(),
            "badge": str(f.get("badge") or bp.get("badge") or "").strip(),
            "badge_phrase": str(f.get("badge_phrase") or bp.get("badge_phrase") or "").strip(),
            "rows": rows_out,
        }

    elif cat == "transcript":
        quote = str(f.get("quote") or bp.get("quote") or "").strip()
        if quote:
            sentences.append(f"\"{quote}\"")
        payload = {
            "header": str(f.get("header") or bp.get("header") or "").strip(),
            "timestamp": str(f.get("timestamp") or bp.get("timestamp") or "").strip(),
            "speaker": str(f.get("speaker") or bp.get("speaker") or "").strip(),
            "quote": quote,
            "phrase": " ".join(quote.split()[:4]),
        }

    elif cat == "messages":
        msgs_in = f.get("messages") if isinstance(f.get("messages"), list) else (bp.get("messages") or [])
        msgs_out = []
        for idx, m in enumerate(msgs_in[:3]):
            if not isinstance(m, dict):
                continue
            body = str(m.get("body") or "").strip()
            if not body:
                continue
            sender = str(m.get("sender") or "").strip()
            side = "out" if str(m.get("side") or "").lower() == "out" else ("out" if idx % 2 == 1 else "in")
            phrase = str(m.get("phrase") or " ".join(body.split()[:4])).strip()
            sentences.append(f"{sender}: \"{body}\"")
            msgs_out.append({"side": side, "sender": sender, "time": str(m.get("time") or "").strip(), "body": body, "phrase": phrase})
        if not msgs_out:
            msgs_out = [
                {"side": "in", "sender": "", "time": "8:04 PM", "body": "Incoming message.", "phrase": "Incoming message"},
                {"side": "out", "sender": "", "time": "8:09 PM", "body": "Reply message.", "phrase": "Reply message"},
            ]
            sentences.append("Incoming message. Reply message.")
        payload = {
            "exhibit": str(f.get("exhibit") or bp.get("exhibit") or "").strip(),
            "title_top": str(f.get("title_top") or bp.get("title_top") or "PHONE").strip(),
            "title_bottom": str(f.get("title_bottom") or bp.get("title_bottom") or "EXTRACTION").strip(),
            "thread_header": str(f.get("thread_header") or bp.get("thread_header") or "RECOVERED TEXT MESSAGES").strip(),
            "lead_status": str(f.get("lead_status") or bp.get("lead_status") or "").strip(),
            "device": str(f.get("device") or bp.get("device") or "").strip(),
            "device_phrase": str(f.get("device_phrase") or bp.get("device_phrase") or "").strip(),
            "tool": str(f.get("tool") or bp.get("tool") or "").strip(),
            "tool_phrase": str(f.get("tool_phrase") or bp.get("tool_phrase") or "").strip(),
            "messages": msgs_out,
            "alert": str(f.get("alert") or bp.get("alert") or "").strip(),
            "alert_phrase": str(f.get("alert_phrase") or bp.get("alert_phrase") or "").strip(),
        }

    elif cat == "location":
        stops_in = f.get("stops") if isinstance(f.get("stops"), list) else (bp.get("stops") or [])
        stops_out = []
        for idx, st in enumerate(stops_in[:3]):
            if not isinstance(st, dict):
                continue
            title = str(st.get("title") or "").strip()
            sub = str(st.get("sub") or "").strip()
            phrase = str(st.get("phrase") or (title.split()[0] if title.split() else title)).strip()
            sentences.append(f"Tracked past {title} ({sub}).")
            stops_out.append({"title": title, "sub": sub, "phrase": phrase})
        while len(stops_out) < 2:
            stops_out.append({"title": f"STOP {len(stops_out) + 1}", "sub": "", "phrase": "STOP"})
            sentences.append("Tracked past STOP.")
        miles = float(f.get("miles") or bp.get("miles") or 12.0)
        mins = int(f.get("minutes") or bp.get("minutes") or 20)
        disc = str(f.get("discrepancy") or bp.get("discrepancy") or "").strip()
        if disc:
            sentences.append(disc)
        payload = {
            "corridor": str(f.get("corridor") or bp.get("corridor") or "").strip(),
            "miles": miles,
            "minutes": mins,
            "stops": stops_out,
            "route_end_phrase": str(f.get("route_end_phrase") or bp.get("route_end_phrase") or "").strip(),
            "discrepancy": disc,
            "discrepancy_phrase": str(f.get("discrepancy_phrase") or bp.get("discrepancy_phrase") or "").strip(),
        }

    elif cat == "financial":
        nodes_in = f.get("nodes") if isinstance(f.get("nodes"), list) else (bp.get("nodes") or [])
        nodes_out = []
        calc_tot = 0
        for idx, nd in enumerate(nodes_in[:3]):
            if not isinstance(nd, dict):
                continue
            amt = str(nd.get("amount") or "$0").strip()
            digits = re.sub(r"[^\d.]", "", amt)
            if digits:
                calc_tot += int(round(float(digits)))
            title = str(nd.get("title") or "").strip()
            phrase = str(nd.get("phrase") or amt).strip()
            sentences.append(f"{title}: {amt}.")
            nodes_out.append({
                "date": str(nd.get("date") or "").strip(),
                "title": title,
                "sub": str(nd.get("sub") or "").strip(),
                "amount": amt,
                "phrase": phrase,
            })
        while len(nodes_out) < 2:
            nodes_out.append({"date": "", "title": "BANK TRANSFER", "sub": "", "amount": "$50,000", "phrase": "$50,000"})
            calc_tot += 50000
            sentences.append("BANK TRANSFER: $50,000.")
        tot_v = int(f.get("total_value") or bp.get("total_value") or calc_tot or 100000)
        finding = str(f.get("finding") or bp.get("finding") or "").strip()
        if finding:
            sentences.append(finding)
        payload = {
            "exhibit": str(f.get("exhibit") or bp.get("exhibit") or "").strip(),
            "headline": str(f.get("headline") or bp.get("headline") or "").strip(),
            "total_value": tot_v,
            "total_label": str(f.get("total_label") or bp.get("total_label") or "").strip(),
            "total_phrase": str(f.get("total_phrase") or bp.get("total_phrase") or "").strip(),
            "nodes": nodes_out,
            "finding": finding,
            "finding_phrase": str(f.get("finding_phrase") or bp.get("finding_phrase") or "").strip(),
        }

    else:  # turning
        question = str(f.get("question") or bp.get("question") or "").strip()
        iso_d = _coerce_iso_date(f.get("pivot_date") or bp.get("date"), "2025-11-11")
        days = int(f.get("days_elapsed") or bp.get("days") or 14)
        span_lbl = str(f.get("elapsed_label") or bp.get("span_label") or (f"{days} days" if days else "")).strip()
        who = str(f.get("who") or bp.get("who") or "").strip()
        event = str(f.get("event") or bp.get("event") or str(f.get("headline") or "arrested")).strip()
        if who and event.lower().startswith(who.lower()):
            event = event[len(who):].strip() or event
        charge = str(f.get("subheadline") or bp.get("charge") or "").strip()
        subject = str(f.get("subject_name") or bp.get("subject") or "").strip()
        age_raw = f.get("subject_age") if f.get("subject_age") not in (None, "") else bp.get("age")
        try:
            age = int(age_raw) if age_raw not in (None, "") else None
        except (TypeError, ValueError):
            age = None
        if question:
            sentences.append(question if question.endswith("?") else question + "?")
        sentences.append(f"On {iso_d}, {who} {event} {('and charged with ' + charge) if charge else ''}.")
        payload = {
            "subject": subject,
            "age": age,
            "question": question,
            "incident": str(f.get("incident") or bp.get("incident") or "incident").strip(),
            "date": iso_d,
            "date_phrase": str(f.get("date_phrase") or bp.get("date_phrase") or iso_d).strip(),
            "days": max(0, days),
            "who": who,
            "event": event,
            "charge": charge,
            "event_phrase": str(f.get("event_phrase") or bp.get("event_phrase") or event).strip(),
            "elapsed_phrase": span_lbl,
            "span_label": span_lbl,
        }

    synth_text = " ".join(s.strip() for s in sentences if s.strip()) or base_text or "Case analysis."
    return cat, payload, synth_text


def sequence_to_kit_item(seq: dict, project: dict | None = None, root: Path | None = None, fps: int = 24) -> dict:
    """Return a ready-to-build `storyroom_kit` item for any Storyroom sequence (auto or manual/edited)."""
    kit = load_kit()
    fps = snap_fps(fps)
    kit.G.set_fps(fps)

    settings_mg = ((project or {}).get("motion_graphics") or {})
    design = settings_mg.get("design") or {}
    seq_placement = seq.get("placement") or settings_mg.get("placement") or "full_screen"
    p_seed = str((project or {}).get("id") or (project or {}).get("title") or "storyroom")
    proj_look = build_project_kit_look(design, "overlay" if seq_placement == "overlay" else "full_screen", project_seed=p_seed)

    start_s = max(0.0, float(seq.get("start_s") or 0.0))
    end_s = max(start_s + 0.8, float(seq.get("end_s") or (start_s + 6.5)))
    target_total_s = end_s - start_s
    # In storyroom_kit, full_frames = round((dur + 0.6) * FPS)
    target_dur = max(0.3, round(target_total_s - 0.6, 3))

    raw_kit = copy.deepcopy(seq.get("kit_item")) if isinstance(seq.get("kit_item"), dict) else None
    cur_content = seq.get("content") if isinstance(seq.get("content"), dict) else None
    saved_hash = seq.get("_kit_content_hash")
    content_changed = bool(cur_content and saved_hash and _content_hash(cur_content) != saved_hash)
    template_changed = bool(raw_kit and KIT_TO_EDITOR.get(raw_kit.get("category")) != seq.get("template"))
    fields_dirty = bool(seq.get("fields_edited")) or content_changed or template_changed or raw_kit is None

    if raw_kit is not None and not fields_dirty:
        item = raw_kit
        item["start"] = round(start_s, 3)
        # Scale word timings proportionally only if user resized the sequence duration substantially
        old_dur = float(item.get("dur") or target_dur)
        if old_dur > 0.2 and abs(target_dur - old_dur) > 0.25 and not item.get("cut"):
            ratio = target_dur / old_dur
            item["words"] = [[w[0], round(float(w[1]) * ratio, 3), round(float(w[2]) * ratio, 3), int(w[3]), int(w[4])] for w in (item.get("words") or [])]
            item["pauses"] = [[round(float(p[0]) * ratio, 3), round(float(p[1]) * ratio, 3)] for p in (item.get("pauses") or [])]
            item["dur"] = target_dur
    else:
        eff_fields = seq.get("fields") if (seq.get("fields") and seq.get("fields_edited")) else (
            content_to_fields(seq.get("template") or "investigative_findings", cur_content) if cur_content else (seq.get("fields") or {})
        )
        cat_key, payload, synth_text = fields_to_kit_payload_and_text(
            seq.get("template") or "investigative_findings",
            eff_fields,
            base_text=str(seq.get("source_text") or ""),
            base_payload=(raw_kit or {}).get("payload") if not template_changed else None,
        )
        # Prefer real acoustic-aligned project SRT + voiceover word timings over synthetic uniform spacing
        real_aligned = _project_words_for_span(project, root, start_s, end_s)
        use_text = synth_text
        if real_aligned is not None:
            r_text, r_words, r_pauses = real_aligned
            cand_payload = copy.deepcopy(payload)
            if _reconcile_payload_phrases_with_real_timeline(cat_key, cand_payload, r_text, r_words, r_pauses, target_dur):
                payload = cand_payload
                use_text = r_text
                words, pauses = r_words, r_pauses
            else:
                words, pauses = _synthetic_words_for_text(synth_text, target_dur)
        else:
            words, pauses = _synthetic_words_for_text(synth_text, target_dur)
        coll_key = collection_for_kit_cat(cat_key)
        cat_obj = kit.G.registry()[coll_key].categories[cat_key]
        item = {
            "id": str(seq.get("id") or ("cg-" + hashlib.sha1(use_text.encode("utf-8")).hexdigest()[:10])),
            "template": "cinematic",
            "status": "approved",
            "start": round(start_s, 3),
            "end": round(end_s, 3),
            "reason": str(seq.get("reason") or "Producer sequence"),
            "collection": coll_key,
            "category": cat_key,
            "score": float(seq.get("score") or 80.0),
            "window": list((raw_kit or {}).get("window") or [0, 1]),
            "text": use_text,
            "payload": payload,
            "words": words,
            "dur": target_dur,
            "pauses": pauses,
            "label": str(seq.get("title") or kit.G.label(cat_obj, payload))[:120],
        }

    # Apply per-sequence `look` overrides (palette, background, dim, font, size, mirror, place)
    seq_look = dict(item.get("look") or {})
    if isinstance(seq.get("look"), dict):
        seq_look.update(seq["look"])
    if seq_placement == "overlay" and "background" not in (seq.get("look") or {}):
        seq_look["background"] = "footage"
    elif seq_placement == "full_screen" and seq_look.get("background") == "footage" and "background" not in (seq.get("look") or {}):
        seq_look.pop("background", None)
    # Map Studio UI scale / offset_x / offset_y into `storyroom-kit` `place`
    ox = float(seq.get("offset_x") or 0.0)
    oy = float(seq.get("offset_y") or 0.0)
    sc = float(seq.get("scale") or 1.0)
    if (abs(ox) > 0.005 or abs(oy) > 0.005 or abs(sc - 1.0) > 0.01) and "place" not in (seq.get("look") or {}):
        seq_look["place"] = {"scale": sc, "x": max(-1.0, min(1.0, ox * 2.0)), "y": max(-1.0, min(1.0, oy * 2.0))}
    item["look"] = kit.G.normalise_look(seq_look, project=False)

    # Apply photo slot overrides
    item["slots"] = kit.G.slots(item)
    photos_map = dict(item.get("photos") or {})
    if isinstance(seq.get("photos"), dict):
        for sl_key, val in seq["photos"].items():
            if isinstance(val, dict) and val.get("file"):
                photos_map[sl_key] = {
                    "file": str(val["file"]),
                    "credit": str(val.get("credit") or ""),
                    "month": str(val.get("month") or ""),
                }
            elif val is None or val == "":
                photos_map.pop(sl_key, None)
    # Also honour Studio UI `asset_ref` / `photo_asset_id` if sequence has a primary slot
    explicit_asset = seq.get("asset_ref") or seq.get("photo_asset_id")
    if explicit_asset == "none":
        photos_map.clear()
    elif explicit_asset and root is not None and item["slots"]:
        _, lookup = stage_verified_photos(project or {}, root)
        hit = lookup.get(str(explicit_asset))
        if hit and hit.get("file"):
            first_slot = item["slots"][0]["key"]
            photos_map[first_slot] = {"file": hit["file"], "credit": hit.get("credit", ""), "month": hit.get("month", "")}
    item["photos"] = photos_map
    item["style"] = kit.G.style_of(item, proj_look)

    # Apply explicit manual styling overrides ONLY when explicitly requested (`has_manual == True`).
    # Untouched / automatic sequences MUST preserve 100% of their authoritative `storyroom-kit` Theme & photos!
    styling = seq.get("styling")
    if isinstance(styling, dict):
        import motion_adaptive as MA
        has_manual = bool(
            styling.get("manual_overrides")
            or styling.get("locked")
            or styling.get("mode") in ("manual", "episode_palette", "shuffled")
        )
        if has_manual:
            s_colors = styling.get("colors")
            if isinstance(s_colors, dict):
                kit_cols = dict((item["style"] or {}).get("colors") or {})
                for role in MA.KIT_ROLES:
                    if s_colors.get(role):
                        kit_cols[role] = str(s_colors[role]).upper()
                item["style"]["colors"] = kit_cols
            treatment = str(styling.get("photo_treatment") or "natural")
            if treatment and treatment != "natural" and item.get("photos"):
                graded_photos = {}
                for sl_key, ph_obj in item["photos"].items():
                    if isinstance(ph_obj, dict) and ph_obj.get("file"):
                        raw_f = Path(str(ph_obj["file"]))
                        if not raw_f.is_absolute() and root is not None:
                            raw_f = (root / raw_f).resolve()
                        graded_path = MA.grade_photo_file(str(raw_f), treatment, root=root)
                        graded_photos[sl_key] = dict(ph_obj, file=graded_path)
                    else:
                        graded_photos[sl_key] = ph_obj
                item["photos"] = graded_photos
            styling_copy = copy.deepcopy(styling)
            item["_styling"] = styling_copy
            if isinstance(item.get("payload"), dict):
                item["payload"]["_styling"] = styling_copy

    if seq.get("cut"):
        item["cut"] = int(seq["cut"])
    if seq.get("cut_fade"):
        item["cut_fade"] = True
    item["end"] = round(item["start"] + kit.G.frames_of(item) / fps, 3)
    return item


def build_kit_graphic_and_cues(seq: dict, project: dict | None = None, root: Path | None = None, fps: int = 24):
    """Build `(kit_item, cinegfx_graphic, cues_list, files_map, photos_folder)` ready to draw frames or mix SFX."""
    kit = load_kit()
    fps = snap_fps(fps)
    kit.G.set_fps(fps)
    folder, _ = stage_verified_photos(project or {}, root)
    item = sequence_to_kit_item(seq, project, root, fps=fps)
    base_dir = root if (root is not None and root.is_dir()) else Path.cwd()
    files = kit.P.files_for(item, base_dir)
    # Apply photo treatment to auto-discovered `sources.json` folder photos if needed
    styling = item.get("_styling")
    treatment = str((styling or {}).get("photo_treatment") or "natural")
    if folder and not files and treatment and treatment != "natural":
        try:
            import motion_adaptive as MA
            src_assets = kit.cg_core.Assets(folder=folder)
            resolved_files = {}
            for sl in (item.get("slots") or []):
                sl_k = sl["key"]
                q = sl.get("query") or {}
                hit_k, _ = src_assets.find(person=q.get("person", ""), place=q.get("place", ""), tag=q.get("tag", ""))
                if hit_k:
                    resolved_files[sl_k] = MA.grade_photo_file(src_assets.path(hit_k), treatment, root=root)
            if resolved_files:
                files = resolved_files
        except Exception:
            pass
    # Only pass `sources.json` folder when explicit slot overrides weren't manually supplied
    use_folder = folder if (folder and not files) else None
    g = kit.G.build(item, files=files, folder=use_folder)
    cues = kit.G.cues(item, g)
    return item, g, cues, files, use_folder


def kit_item_to_sequence(kit_item: dict, project: dict | None = None, root: Path | None = None, fps: int = 24) -> dict:
    """Wrap a native `storyroom_kit` plan item into Storyroom Editor's sequence dict."""
    kit = load_kit()
    fps = snap_fps(fps)
    kit.G.set_fps(fps)
    folder, _ = stage_verified_photos(project or {}, root)
    base_dir = root if (root is not None and root.is_dir()) else Path.cwd()
    files = kit.P.files_for(kit_item, base_dir)
    use_folder = folder if (folder and not files) else None
    g = kit.G.build(kit_item, files=files, folder=use_folder)
    raw_cues = kit.G.cues(kit_item, g)

    ed_template = KIT_TO_EDITOR.get(kit_item["category"], "investigative_findings")
    start_s = round(float(kit_item["start"]), 3)
    end_s = round(float(kit_item["end"]), 3)
    see_through = kit.G.see_through(kit_item)

    sfx_events = []
    for idx, c in enumerate(raw_cues):
        rel_s = round(float(c["t"]), 3)
        sfx_events.append({
            "id": f"{kit_item['id']}-sfx-{idx:02d}",
            "element_id": c.get("why") or "cue",
            "role": c.get("why") or c["sfx"],
            "label": f"{c.get('why') or c['sfx']} ({c['sfx']})",
            "event": c.get("why") or c["sfx"],
            "file": f"sfxlib:{c['sfx']}",
            "sfx_id": c["sfx"],
            "align": "sync",
            "at_s": rel_s,
            "keyframe_s": rel_s,
            "start_s": rel_s,
            "relative_s": rel_s,
            "timeline_s": round(start_s + rel_s, 3),
            "gain_db": float(c.get("gain_db", -6.0)),
            "enabled": True,
        })

    content_obj = kit_item_to_content(kit_item)
    narr_start_s = kit_item.get("narration_start")
    narr_end_s = kit_item.get("narration_end")
    out_seq = {
        "id": kit_item["id"],
        "template": ed_template,
        "kit_category": kit_item["category"],
        "engine": "storyroom-kit",
        "enabled": kit_item.get("status") != "skipped",
        "title": kit_item.get("label") or ed_template.replace("_", " ").title(),
        "start_s": start_s,
        "end_s": end_s,
        "placement": "overlay" if see_through else "full_screen",
        "anchor": "lower-left",
        "placement_reason": kit_item.get("placement_reason") or ("See-through footage backdrop (storyroom-kit)" if see_through else "Full-screen Casefile cinegfx composition"),
        "score": round(min(99.0, max(58.0, float(kit_item.get("score") or 4.5) * 15.0)), 1),
        "confidence": 0.96,
        "needs_review": False,
        "review_reasons": list((kit_item.get("style") or {}).get("notes") or []),
        "reason": kit_item.get("reason") or "Selected by storyroom-kit narrative analysis",
        "editorial_reason": kit_item.get("reason") or "Selected by storyroom-kit narrative analysis",
        "narration_passage": kit_item.get("text") or "",
        "source_text": kit_item.get("text") or "",
        "sentences": kit_item.get("sentences") or [kit_item["window"][0] + 1, kit_item["window"][1]],
        "content": content_obj,
        "_kit_content_hash": _content_hash(content_obj),
        "fields": kit_item_to_fields(kit_item),
        "fields_edited": False,
        "slots": kit_item.get("slots") or [],
        "photos": kit_item.get("photos") or {},
        "look": kit_item.get("look") or {},
        "style": kit_item.get("style") or {},
        "hide_captions": True,
        "see_through": see_through,
        "covered_by_next": bool(kit_item.get("cut")),
        "fades_under_next": bool(kit_item.get("cut_fade")),
        "cut": kit_item.get("cut"),
        "cut_fade": kit_item.get("cut_fade"),
        "sfx_enabled": True,
        "sfx_gain_db": 0.0,
        "sfx_events": sfx_events,
        "reveal_timings": {
            "elements": [
                {"id": f"cue_{i}", "kind": c.get("why") or "cue", "label": f"{c.get('why') or 'reveal'} · {c['sfx']}", "at_s": round(float(c["t"]), 3), "dur_s": 0.3}
                for i, c in enumerate(raw_cues)
            ]
        },
        "kit_item": copy.deepcopy(kit_item),
    }
    if narr_start_s is not None:
        out_seq["narration_start_s"] = round(float(narr_start_s), 3)
    if narr_end_s is not None:
        out_seq["narration_end_s"] = round(float(narr_end_s), 3)
    return out_seq


# ------------------------------------------------------------------ full project planning

def _collect_visual_continuity_windows(project: dict, root: Path | None) -> tuple[list[dict], list[dict]]:
    """Collect active People Picture Card windows and Channel CTA windows on the master timeline."""
    person_windows: list[dict] = []
    cta_windows: list[dict] = []
    sound_plan = None
    if root is not None:
        try:
            import documentary as _doc
            sound_plan = _doc.load_plan(root)
        except Exception:
            sound_plan = None
    try:
        import person_overlays as _po
        p_plan = _po.plan(project, root, sound_plan) if root is not None else {"windows": []}
        person_windows = [w for w in (p_plan.get("windows") or []) if float(w.get("end_s", 0)) > float(w.get("start_s", 0))]
    except Exception:
        person_windows = []
    try:
        import channel_cta as _cta
        c_plan = _cta.plan(project, root, sound_plan) if root is not None else {"windows": []}
        cta_windows = [w for w in (c_plan.get("windows") or []) if float(w.get("end_s", 0)) > float(w.get("start_s", 0))]
    except Exception:
        cta_windows = []
    return person_windows, cta_windows


def _select_beats_scalable(kit, story, coll, cands: list, allowed, freq: str = "balanced") -> list:
    """Run native `kit.cg_core.select` cleanly across both short (2 min) and long (10-30 min) documentaries."""
    if not cands:
        return []
    freq_params = {
        "selective": {"threshold": 0.68, "min_gap": 3, "max_per_chapter": 1, "repeat_decay": 0.66, "cost": 0.58},
        "balanced": {"threshold": 0.60, "min_gap": 2, "max_per_chapter": 2, "repeat_decay": 0.78, "cost": 0.52},
        "detailed": {"threshold": 0.55, "min_gap": 1, "max_per_chapter": 3, "repeat_decay": 0.85, "cost": 0.45},
    }.get(freq, {"threshold": 0.60, "min_gap": 2, "max_per_chapter": 2, "repeat_decay": 0.78, "cost": 0.52})

    n_sent = len(story.sentences)
    if n_sent <= 42:
        return kit.cg_core.select(story, coll, cands=cands, allowed=allowed, **freq_params)

    # Long-form documentary (10-30+ minutes): solve chapter-aligned acts of ~30 sentences
    # while enforcing inter-act gap_ok and global category diversity across acts.
    acts: list[tuple[int, int]] = []
    act_start = 0
    cur_ch = story.sentences[0].chapter if n_sent else ""
    for idx, sent in enumerate(story.sentences):
        if sent.chapter != cur_ch and (idx - act_start) >= 24:
            acts.append((act_start, idx))
            act_start = idx
        cur_ch = sent.chapter
    if act_start < n_sent:
        if acts and (n_sent - act_start) < 12:
            acts[-1] = (acts[-1][0], n_sent)
        else:
            acts.append((act_start, n_sent))

    chosen_all = []
    cat_counts: dict[str, int] = {}
    BeatCls = type(cands[0])
    min_gap = freq_params["min_gap"]
    for a0, a1 in acts:
        min_sentence = max(a0, (chosen_all[-1].b + min_gap) if chosen_all else a0)
        act_cands = []
        for c in cands:
            if c.a < min_sentence or c.b > a1:
                continue
            used_k = cat_counts.get(c.category, 0)
            adj_score = round(float(c.score) * (0.90 ** used_k), 3)
            act_cands.append((c, BeatCls(c.collection, c.category, c.a, c.b, adj_score, c.payload, c.reasons)))
        if not act_cands:
            continue
        orig_by_key = {(adj.category, adj.a, adj.b): orig for orig, adj in act_cands}
        picked = kit.cg_core.select(
            story, coll,
            cands=[adj for _, adj in act_cands],
            allowed=allowed,
            **freq_params,
        )
        for p_beat in picked:
            orig = orig_by_key.get((p_beat.category, p_beat.a, p_beat.b), p_beat)
            chosen_all.append(orig)
            cat_counts[orig.category] = cat_counts.get(orig.category, 0) + 1
    return sorted(chosen_all, key=lambda b: b.a)


def suggest_sequences_with_kit(project: dict, root: Path | None = None, fps: int = 24) -> dict:
    """Run `storyroom-kit` (`cinegfx`) over the Storyroom project, honouring soundbite, Picture Card, and CTA continuity."""
    from motion_sync import build_narration_to_timeline_map
    import motion_adaptive as MA

    kit = load_kit()
    fps = snap_fps(fps)
    kit.G.set_fps(fps)

    mg = project.get("motion_graphics") or {}
    cats_cfg = mg.get("categories") or {}
    freq = str(mg.get("frequency") or "balanced")
    placement_pref = str(mg.get("placement") or "automatic")
    enabled_kit_cats = [
        kit_cat for ed_cat, kit_cat in EDITOR_TO_KIT.items()
        if cats_cfg.get(ed_cat, True) is not False
    ]
    if not enabled_kit_cats:
        return {"plan": None, "sequences": [], "exclusions": []}

    raw_md = project_markdown_script(project)
    srt_text = project_srt_text(project)
    words_json = (project.get("voiceover") or {}).get("words")
    vo_rel = (project.get("voiceover") or {}).get("path")
    vo_path = str((root / vo_rel).resolve()) if (root and vo_rel and (root / vo_rel).is_file()) else None

    narr = kit.SC.narration(
        raw_md,
        srt=srt_text if not words_json else None,
        words_json=words_json,
        audio=(vo_path if (not srt_text and not words_json and vo_path) else None),
        offset=0.0,
    )

    clock_map = build_narration_to_timeline_map(project, root)
    bite_points = clock_map.get("bite_narration_points") or []
    person_windows, cta_windows = _collect_visual_continuity_windows(project, root)
    exclusions = []

    def _allowed(beat) -> bool:
        if beat.a >= len(narr.times) or narr.times[beat.a][0] is None:
            return False
        win_txt = narr.story.window_text(beat.a, beat.b)
        m_ex = _EXCLUSION_RE.search(win_txt)
        if m_ex:
            exclusions.append({"text": win_txt[:140], "reason": f"Excluded editorial zone ({m_ex.group(0)})"})
            return False
        n_start = narr.times[beat.a][0]
        n_end = narr.times[min(len(narr.times) - 1, beat.b - 1)][1]
        if n_start is not None and n_end is not None:
            for bp in bite_points:
                if n_start + 0.05 < bp < n_end - 0.05:
                    exclusions.append({"text": win_txt[:140], "reason": "Straddles live soundbite splice"})
                    return False
            p_start = float(clock_map["narr_to_prog"](float(n_start)))
            p_end = float(clock_map["narr_to_prog"](float(n_end))) + 0.25
            for cw in cta_windows:
                if min(p_end, float(cw["end_s"])) - max(p_start, float(cw["start_s"])) > 0.10:
                    exclusions.append({"text": win_txt[:140], "reason": "Conflicts with active Channel CTA animation"})
                    return False
            for pw in person_windows:
                # Only allow person_dossier if no People Picture Card is simultaneously occupying the screen,
                # and never stack full-screen/overlay motion graphics on top of an active People Picture Card!
                if min(p_end, float(pw["end_s"])) - max(p_start, float(pw["start_s"])) > 0.35:
                    exclusions.append({"text": win_txt[:140], "reason": f"Avoids simultaneous People Picture Card ({pw.get('name', 'Subject')})"})
                    return False
        return True

    coll = kit.G.registry()["truecrime"]
    enabled_core = [c for c in enabled_kit_cats if c in CORE_KIT_TO_EDITOR]
    enabled_ext = [c for c in enabled_kit_cats if c in EXT_KIT_TO_EDITOR]
    cands = kit.cg_core.candidates(narr.story, coll, enabled_core) if enabled_core else []
    if enabled_ext and "truecrime_ext" in kit.G.registry():
        coll_ext = kit.G.registry()["truecrime_ext"]
        cands.extend(kit.cg_core.candidates(narr.story, coll_ext, enabled_ext))
    selected_beats = _select_beats_scalable(kit, narr.story, coll, cands=cands, allowed=_allowed, freq=freq)

    items = []
    for beat in selected_beats:
        it = kit.G.make_item(narr, beat)
        if not it:
            continue
        narr_start = float(it["start"])
        narr_end = float(it["end"])
        prog_start = clock_map["narr_to_prog"](narr_start)
        prog_start = math.floor(prog_start * fps + 1e-6) / fps
        it["narration_start"] = round(narr_start, 3)
        it["narration_end"] = round(narr_end, 3)
        it["start"] = round(prog_start, 3)
        it["end"] = round(prog_start + kit.G.frames_of(it) / fps, 3)
        prev = items[-1] if items else None
        if prev and it["start"] < prev["end"]:
            last = prev["start"] + prev["words"][-1][1]
            first = it["start"] + it["words"][0][1]
            lead = min(kit.G.LEAD, max(kit.G.MIN_LEAD, first - (last + kit.G.HOLD)))
            rebuilt = kit.G.make_item(narr, beat, lead=lead)
            if rebuilt:
                n_s = float(rebuilt["start"])
                n_e = float(rebuilt["end"])
                p_s = math.floor(clock_map["narr_to_prog"](n_s) * fps + 1e-6) / fps
                rebuilt["narration_start"] = round(n_s, 3)
                rebuilt["narration_end"] = round(n_e, 3)
                rebuilt["start"] = round(p_s, 3)
                rebuilt["end"] = round(p_s + kit.G.frames_of(rebuilt) / fps, 3)
                it = rebuilt
        items.append(it)

    folder, _ = stage_verified_photos(project, root)
    has_src = kit.P.has_sources(folder) if folder else False
    p_seed = str(project.get("id") or project.get("title") or "storyroom")
    proj_look = build_project_kit_look(mg.get("design") or {}, placement_pref, project_seed=p_seed)

    for it in items:
        it["slots"] = kit.G.slots(it)
        it["photos"] = {} if has_src else (kit.P.auto(narr.story, it, folder) if folder else {})
        it["sentences"] = [it["window"][0] + 1, it["window"][1]]

    # Preserve authoritative approved `storyroom-kit` default palette & background (`own`) unless producer explicitly sets `vary`
    if proj_look.get("vary"):
        apply_intra_episode_variation(items, proj_look, seed=p_seed)
    for it in items:
        it["style"] = kit.G.style_of(it, proj_look)
    kit.G.handoffs(items)

    plan_dict = {
        "kit": "storyroom-kit",
        "version": kit.pkg.__version__,
        "fps": fps,
        "width": kit.G.D.W,
        "height": kit.G.D.H,
        "collection": "truecrime",
        "script": {
            "title": narr.story.title,
            "subject": narr.story.subject,
            "sentences": len(narr.story.sentences),
            "reference_date": narr.story.reference.isoformat(),
        },
        "timing": dict(narr.timing, offset=0.0),
        "photos": {"folder": folder, "sources": has_src},
        "look": proj_look,
        "graphics": items,
    }
    sequences = [kit_item_to_sequence(it, project, root, fps=fps) for it in items]
    MA.plan_documentary_adaptive_styles(sequences, project, root)
    sequences = refresh_sequence_handoffs(sequences, project, root, fps=fps)
    return {"plan": plan_dict, "sequences": sequences, "exclusions": exclusions, "narration_sentences": len(narr.story.sentences)}


def refresh_sequence_handoffs(sequences: list[dict], project: dict | None = None, root: Path | None = None, fps: int = 24) -> list[dict]:
    """Recompute `storyroom-kit` `style`, `cut` (`covered_by_next`), and `cut_fade` across approved sequences."""
    if not sequences:
        return sequences
    if project is not None and any(not isinstance(s.get("styling"), dict) or not s["styling"].get("palette") for s in sequences):
        import motion_adaptive as MA
        MA.plan_documentary_adaptive_styles(sequences, project, root)
    kit = load_kit()
    fps = snap_fps(fps)
    kit.G.set_fps(fps)
    kit_items = []
    for seq in sequences:
        seq.pop("cut", None)
        seq.pop("cut_fade", None)
        it = sequence_to_kit_item(seq, project, root, fps=fps)
        kit_items.append(it)
    kit.G.handoffs(kit_items)
    import motion_immersive as MI
    out = []
    for seq_idx, (seq, it) in enumerate(zip(sequences, kit_items)):
        s_copy = copy.deepcopy(seq)
        s_copy["_seq_index"] = seq_idx
        s_copy["kit_item"] = it
        s_copy["style"] = it.get("style") or {}
        s_copy["slots"] = it.get("slots") or []
        s_copy["end_s"] = round(float(it["end"]), 3)
        imm_state = MI.resolve_immersive_state(s_copy, index=seq_idx)
        s_copy["immersive_resolved"] = imm_state
        s_copy["supports_media_box"] = bool(imm_state["supports_media_box"])
        s_copy["see_through"] = kit.G.see_through(it)
        s_copy["covered_by_next"] = bool(it.get("cut"))
        s_copy["fades_under_next"] = bool(it.get("cut_fade"))
        if it.get("cut"):
            s_copy["cut"] = it["cut"]
        if it.get("cut_fade"):
            s_copy["cut_fade"] = True
        # Rebuild SFX cue list so cues cut cleanly if covered by next graphic
        _, _, raw_cues, _, _ = build_kit_graphic_and_cues(s_copy, project, root, fps=fps)
        old_by_idx = {i: e for i, e in enumerate(s_copy.get("sfx_events") or [])}
        refreshed_sfx = []
        for idx, c in enumerate(raw_cues):
            prev = old_by_idx.get(idx) or {}
            rel_s = round(float(c["t"]), 3)
            custom_file = prev.get("file") if (prev.get("file") and not str(prev.get("file")).startswith("sfxlib:")) else f"sfxlib:{c['sfx']}"
            refreshed_sfx.append({
                "id": prev.get("id") or f"{s_copy['id']}-sfx-{idx:02d}",
                "element_id": c.get("why") or "cue",
                "role": c.get("why") or c["sfx"],
                "label": f"{c.get('why') or c['sfx']} ({c['sfx']})",
                "event": c.get("why") or c["sfx"],
                "file": custom_file,
                "sfx_id": c["sfx"],
                "align": "sync",
                "at_s": rel_s,
                "keyframe_s": rel_s,
                "start_s": rel_s,
                "relative_s": rel_s,
                "timeline_s": round(float(s_copy["start_s"]) + rel_s, 3),
                "gain_db": float(prev.get("gain_db", c.get("gain_db", -6.0))),
                "enabled": bool(prev.get("enabled", True)),
            })
        s_copy["sfx_events"] = refreshed_sfx
        out.append(s_copy)
    return out


def _match_narration_span_from_srt(passage: str, srt_blocks: list[dict]) -> tuple[float, float] | None:
    """Locate `[narr_start_s, narr_end_s]` in updated SRT cues by token overlap when SRT timings change."""
    if not passage or not srt_blocks:
        return None
    p_toks = [w.lower() for w in re.findall(r"[A-Za-z0-9']+", passage) if len(w) >= 2]
    if len(p_toks) < 3:
        return None
    p_set = set(p_toks)
    first_toks = set(p_toks[:5])
    last_toks = set(p_toks[-5:])

    best_score = 0.0
    best_span: tuple[float, float] | None = None
    n = len(srt_blocks)
    for i in range(n):
        acc_toks: list[str] = []
        t0 = float(srt_blocks[i].get("start_ms", 0)) / 1000.0
        for j in range(i, min(n, i + 10)):
            b_toks = [w.lower() for w in re.findall(r"[A-Za-z0-9']+", str(srt_blocks[j].get("text") or "")) if len(w) >= 2]
            acc_toks.extend(b_toks)
            if not acc_toks:
                continue
            acc_set = set(acc_toks)
            recall = len(p_set & acc_set) / max(1, len(p_set))
            prec = len(p_set & acc_set) / max(1, len(acc_set))
            boundary_bonus = 0.08 * (1 if (first_toks & set(acc_toks[:6])) else 0) + 0.08 * (1 if (last_toks & set(acc_toks[-6:])) else 0)
            f1 = (2 * recall * prec / max(1e-6, recall + prec)) + boundary_bonus
            if recall >= 0.62 and f1 > best_score:
                best_score = f1
                t1 = float(srt_blocks[j].get("end_ms", 0)) / 1000.0
                best_span = (max(0.0, t0 - 0.25), t1 + 0.35)
    return best_span


def resync_project_motion_graphics(
    project: dict,
    root: Path | None = None,
    plan: dict | None = None,
    fps: int = 24,
) -> dict:
    """Dynamically re-synchronise motion graphics & SFX when narration, SRT, storyboard, or soundbites change.

    Updates ONLY the affected graphics and invalidates ONLY their cached renders — never rebuilds
    unaffected graphics or alters manual styling/colour/icon overrides.
    """
    from motion_sync import build_narration_to_timeline_map
    import motion_adaptive as MA

    mg = project.get("motion_graphics")
    if not isinstance(mg, dict):
        return {"updated": False, "affected_ids": [], "count": 0}
    if not (mg.get("sequences") or mg.get("suggestions")):
        return {"updated": False, "affected_ids": [], "count": 0}

    fps = snap_fps(fps)
    clock_map = build_narration_to_timeline_map(project, root, plan=plan)
    bite_points = clock_map.get("bite_narration_points") or []
    srt_blocks = (project.get("srt") or {}).get("blocks") or []

    affected_ids: set[str] = set()

    for list_key in ("sequences", "suggestions"):
        seq_list = mg.get(list_key) or []
        if not seq_list:
            continue
        list_changed = False
        for seq in seq_list:
            if not isinstance(seq, dict):
                continue
            old_start = float(seq.get("start_s", 0.0))
            old_end = float(seq.get("end_s", old_start + 4.0))
            old_dur = max(3.0, old_end - old_start)

            # 1. Recover narration-clock anchor (re-matching SRT if cue timestamps shifted)
            passage = str(seq.get("source_text") or seq.get("narration_passage") or "")
            srt_span = _match_narration_span_from_srt(passage, srt_blocks) if srt_blocks else None
            if seq.get("narration_start_s") is not None:
                n_start = float(seq["narration_start_s"])
                n_end = float(seq.get("narration_end_s") or (n_start + old_dur))
                if srt_span is not None and abs(srt_span[0] - n_start) > 0.20:
                    n_start = srt_span[0]
                    n_end = max(n_start + 3.0, srt_span[1])
            elif srt_span is not None:
                n_start, n_end = srt_span[0], max(srt_span[0] + 3.0, srt_span[1])
            else:
                n_start = float(clock_map["prog_to_narr"](old_start))
                n_end = n_start + old_dur

            # 2. Prevent newly inserted soundbite splices from splitting an active graphic
            for bp in bite_points:
                if n_start + 0.08 < bp < n_end - 0.08:
                    left_len = bp - n_start - 0.08
                    right_len = n_end - bp - 0.08
                    if left_len >= 3.0 and left_len >= right_len:
                        n_end = bp - 0.08
                    elif right_len >= 3.0:
                        n_start = bp + 0.08

            # 3. Map Narration Clock -> Master Programme Clock across current soundbites
            new_start = math.floor(float(clock_map["narr_to_prog"](n_start)) * fps + 1e-6) / fps
            mapped_end = float(clock_map["narr_to_prog"](n_end))
            new_dur = max(3.0, min(20.0, mapped_end - new_start if mapped_end - new_start >= 3.0 else old_dur))
            new_end = round(new_start + new_dur, 3)
            new_start = round(new_start, 3)

            seq["narration_start_s"] = round(n_start, 3)
            seq["narration_end_s"] = round(n_end, 3)

            aligned = _project_words_for_span(project, root, new_start, new_end)
            r_text, r_words, r_pauses = aligned if aligned is not None else ("", [], [])
            kit_it = seq.get("kit_item") if isinstance(seq.get("kit_item"), dict) else None
            old_words = (kit_it or {}).get("words") or []
            words_shifted = False
            if r_words and old_words and len(r_words) == len(old_words):
                words_shifted = any(abs(float(nw[1]) - float(ow[1])) > 0.04 for nw, ow in zip(r_words, old_words))
            elif bool(r_words) != bool(old_words) and r_words:
                words_shifted = True

            if abs(new_start - old_start) > 0.02 or abs(new_end - old_end) > 0.04 or words_shifted:
                seq["start_s"] = new_start
                seq["end_s"] = new_end
                if kit_it is not None:
                    kit_it["start"] = new_start
                    kit_it["end"] = new_end
                    kit_it["narration_start"] = round(n_start, 3)
                    kit_it["narration_end"] = round(n_end, 3)
                    if r_words:
                        cand_payload = copy.deepcopy(kit_it.get("payload") or {})
                        target_dur = max(0.3, round((new_end - new_start) - 0.6, 3))
                        if _reconcile_payload_phrases_with_real_timeline(
                            str(kit_it.get("category") or ""),
                            cand_payload,
                            r_text,
                            r_words,
                            r_pauses,
                            target_dur,
                        ):
                            kit_it["payload"] = cand_payload
                            kit_it["text"] = r_text
                            kit_it["words"] = r_words
                            kit_it["pauses"] = r_pauses
                            kit_it["dur"] = target_dur
                affected_ids.add(str(seq.get("id") or ""))
                list_changed = True

        if list_changed:
            seq_list.sort(key=lambda s: float(s.get("start_s", 0.0)))
            mg[list_key] = refresh_sequence_handoffs(seq_list, project, root, fps=fps)

    if affected_ids:
        MA.invalidate_sequence_caches(root, affected_ids)

    return {
        "updated": bool(affected_ids),
        "affected_ids": sorted(x for x in affected_ids if x),
        "count": len(affected_ids),
    }


def export_project_kit_bundle(project: dict, root: Path, fps: int = 24) -> dict:
    """Write `plan.json`, `placements.csv`, and `timeline.edl` into `<project>/exports/motion-graphics/`."""
    kit = load_kit()
    fps = snap_fps(fps)
    kit.G.set_fps(fps)
    mg = project.get("motion_graphics") or {}
    seqs = refresh_sequence_handoffs(mg.get("sequences") or [], project, root, fps=fps)
    kit_items = [s["kit_item"] for s in seqs if isinstance(s.get("kit_item"), dict)]
    folder, _ = stage_verified_photos(project, root)
    plan_dict = {
        "kit": "storyroom-kit",
        "version": kit.pkg.__version__,
        "fps": fps,
        "width": 1920,
        "height": 1080,
        "collection": "truecrime",
        "script": {"title": project.get("title") or "Untitled", "subject": "", "sentences": 0, "reference_date": dt.date.today().isoformat()},
        "timing": {"source": "srt", "matched": 1.0, "notes": [], "offset": 0.0},
        "photos": {"folder": folder, "sources": bool(folder)},
        "look": build_project_kit_look(mg.get("design") or {}, mg.get("placement") or "automatic"),
        "graphics": kit_items,
    }
    out_dir = root / "exports" / "motion-graphics"
    out_dir.mkdir(parents=True, exist_ok=True)
    plan_path = kit.PL.save(plan_dict, out_dir / "plan.json")
    report = {
        "kit": "storyroom-kit",
        "version": kit.pkg.__version__,
        "fps": fps,
        "width": 1920,
        "height": 1080,
        "title": project.get("title") or "Storyroom Documentary",
        "graphics": [
            {
                "n": i + 1,
                "id": it["id"],
                "category": it["category"],
                "label": it["label"],
                "start": it["start"],
                "end": it["end"],
                "frames": kit.G.frames_of(it),
                "files": {"video": f"{i + 1:02d}-{it['category']}.mov", "sound": f"{i + 1:02d}-{it['category']}.wav", "preview": f"{i + 1:02d}-{it['category']}-preview.mp4"},
                "background": (it.get("style") or {}).get("background", "own"),
                "covered_by_next": bool(it.get("cut")),
                "text": it.get("text", ""),
            }
            for i, it in enumerate(kit_items)
        ],
    }
    csv_path = out_dir / "placements.csv"
    edl_path = out_dir / "timeline.edl"
    kit.X.write_csv(report, csv_path)
    kit.X.write_edl(report, edl_path, fps)
    return {
        "plan_path": str(plan_path),
        "csv_path": str(csv_path),
        "edl_path": str(edl_path),
        "plan": plan_dict,
    }
