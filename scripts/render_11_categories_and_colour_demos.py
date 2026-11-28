"""Render visual verification sheets & MP4 showcase for all 11 Motion Graphics categories,
Left/Right/No-Box responsive layouts, Background Blur & Opacity controls, and 4-Role
Semantic Colour Hierarchy isolation.
"""
from __future__ import annotations

import copy
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import imageio_ffmpeg
from PIL import Image, ImageDraw

import motion_render as MR
import name_label_engine as NLE

PID = "ca5ef11e00000001"
PROJ_ROOT = ROOT / "projects" / PID
OUT_DIR = PROJ_ROOT / "renders"
MP4_OUT = ROOT / "renders" / "motion_graphics_11_categories_showcase.mp4"


def _label_tile(im: Image.Image, badge: str, subtitle: str = "") -> Image.Image:
    out = im.convert("RGBA").copy()
    w, h = out.size
    bar = Image.new("RGBA", (w, 36), (6, 9, 14, 212))
    out.alpha_composite(bar, (0, h - 36))
    d = ImageDraw.Draw(out)
    f_b = NLE._font("mono", 14)
    f_s = NLE._font("sans", 13)
    d.text((12, h - 27), badge, font=f_b, fill=(244, 205, 122, 255))
    if subtitle:
        bw = d.textbbox((0, 0), badge, font=f_b)[2]
        d.text((12 + bw + 14, h - 26), subtitle, font=f_s, fill=(214, 223, 236, 255))
    d.rectangle([0, 0, w - 1, h - 1], outline=(52, 64, 82, 255), width=1)
    return out.convert("RGB")


def _render_seq_frame(project: dict, base_seq: dict, imm_override: dict | None, t: float, w: int, h: int, idx: int = 0) -> Image.Image:
    spec = copy.deepcopy(base_seq)
    spec["_seq_index"] = idx
    if imm_override is not None:
        spec["immersive"] = imm_override
    built = MR.build_spec_sequence(spec, project, PROJ_ROOT, fps=24.0)
    return MR.render_frame(built, t, w, h)


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    MP4_OUT.parent.mkdir(parents=True, exist_ok=True)
    project = json.loads((PROJ_ROOT / "project.json").read_text(encoding="utf-8"))
    seqs = project["motion_graphics"]["sequences"]
    by_tpl = {s["template"]: s for s in seqs}

    # 1. Sheet 1: All 11 Categories Visual Verification Grid (3 cols x 4 rows)
    tw, th, pad = 640, 360, 18
    cols, rows = 3, 4
    sheet1 = Image.new("RGB", (cols * tw + (cols + 1) * pad, rows * th + (rows + 1) * pad + 64), (10, 13, 19))
    d1 = ImageDraw.Draw(sheet1)
    d1.text((pad, 20), "ALL 11 MOTION GRAPHICS CATEGORIES — COLLISION-FREE IMMERSIVE COMPOSITIONS", font=NLE._font("sans_bold", 24), fill=(248, 250, 252))

    ordered_11 = [
        ("chronological_timeline", "01 · CHRONOLOGICAL TIMELINE", "Auto Full-Width · Scene Blended"),
        ("audio_transcript", "02 · AUDIO TRANSCRIPT", "Auto Full-Width · Live Waveform"),
        ("investigative_findings", "03 · INVESTIGATIVE FINDINGS", "Media Box Left · Verified Portrait + Caption Below"),
        ("person_dossier", "04 · PERSON DOSSIER", "Media Box Right · Verified Subject Profile"),
        ("message_thread", "05 · MESSAGE THREAD", "Auto Full-Width · Forensic Phone Extraction"),
        ("evidence_analysis", "06 · EVIDENCE ANALYSIS", "Media Box Right · Live Scene Exhibit"),
        ("location_distance", "07 · LOCATION & DISTANCE", "Auto Full-Width · Route Schematic"),
        ("conflicting_accounts", "08 · CONFLICTING ACCOUNTS", "Symmetric 2-Column Comparison (L/R Disabled)"),
        ("financial_trail", "09 · FINANCIAL TRAIL", "Auto Full-Width · Transaction Flow"),
        ("case_turning_point", "10 · CASE TURNING POINT", "Pure Black #000000 · Media Box Left"),
        ("legal_proceedings", "11 · LEGAL PROCEEDINGS", "Clean Docket Typography (Zero Solid Header Bar)"),
    ]
    for i, (tpl, code, note) in enumerate(ordered_11):
        s = by_tpl[tpl]
        dur = float(s["end_s"]) - float(s["start_s"])
        sample_t = max(1.8, dur - 1.05)
        fr = _render_seq_frame(project, s, None, sample_t, tw, th, idx=i)
        tile = _label_tile(fr, code, note)
        c_idx, r_idx = i % cols, i // cols
        sheet1.paste(tile, (pad + c_idx * (tw + pad), 64 + pad + r_idx * (th + pad)))

    # 12th slot: 9:16 Portrait adaptation verification
    s_port = copy.deepcopy(by_tpl["investigative_findings"])
    port_dur = float(s_port["end_s"]) - float(s_port["start_s"])
    fr_inner = _render_seq_frame(project, s_port, {"background_treatment": "scene_blended", "show_media_box": True, "media_position": "left"}, port_dur - 1.05, 480, 270, idx=2)
    port_canvas = Image.new("RGB", (tw, th), (14, 18, 25))
    # Render two 9:16 cards side-by-side (Blur ON vs Blur OFF) inside tile 12
    for pi, blur_on in enumerate((True, False)):
        pw, ph = 202, 360
        if blur_on:
            import motion_immersive as MI
            from PIL import ImageOps
            pbg = MI.apply_scene_blended_background(ImageOps.fit(fr_inner.convert("RGB"), (pw, ph)), blur_pct=76, opacity_pct=34)
        else:
            pbg = Image.new("RGB", (pw, ph), (0, 0, 0))
        scaled_16x9 = fr_inner.convert("RGB").resize((pw, 114), Image.Resampling.LANCZOS)
        pbg.paste(scaled_16x9, (0, (ph - 114) // 2))
        port_canvas.paste(pbg, (92 + pi * 254, 0))
    tile12 = _label_tile(port_canvas, "12 · 9:16 PORTRAIT PARITY", "Left: Blur ON  |  Right: Blur OFF (#000000)")
    sheet1.paste(tile12, (pad + 2 * (tw + pad), 64 + pad + 3 * (th + pad)))

    p1 = OUT_DIR / "demo_01_all_11_categories_showcase.png"
    sheet1.save(p1, optimize=True)

    # 2. Sheet 2: Left vs Right vs Show Picture/Video OFF + Background Blur & Opacity (3x2 grid)
    sheet2 = Image.new("RGB", (3 * tw + 4 * pad, 2 * th + 3 * pad + 64), (10, 13, 19))
    d2 = ImageDraw.Draw(sheet2)
    d2.text((pad, 20), "RESPONSIVE MEDIA BOX (LEFT / RIGHT / OFF) & BACKGROUND BLUR / OPACITY (0–100%)", font=NLE._font("sans_bold", 22), fill=(248, 250, 252))

    s_ev = by_tpl["evidence_analysis"]
    row1_configs = [
        ({"background_treatment": "scene_blended", "background_blur": 70, "background_opacity": 38, "show_media_box": True, "media_position": "left"}, "MEDIA BOX: LEFT", "Text recalculated cleanly on Right"),
        ({"background_treatment": "scene_blended", "background_blur": 70, "background_opacity": 38, "show_media_box": True, "media_position": "right"}, "MEDIA BOX: RIGHT", "Text recalculated cleanly on Left"),
        ({"background_treatment": "scene_blended", "background_blur": 70, "background_opacity": 38, "show_media_box": False}, "SHOW PICTURE / VIDEO: OFF", "Full-width layout · Zero empty space · Live BG active"),
    ]
    ev_t = float(s_ev["end_s"]) - float(s_ev["start_s"]) - 1.05
    for ci, (cfg, b, sub) in enumerate(row1_configs):
        fr = _render_seq_frame(project, s_ev, cfg, ev_t, tw, th, idx=5)
        sheet2.paste(_label_tile(fr, b, sub), (pad + ci * (tw + pad), 64 + pad))

    s_tl = by_tpl["chronological_timeline"]
    tl_t = float(s_tl["end_s"]) - float(s_tl["start_s"]) - 1.05
    row2_configs = [
        ({"background_treatment": "scene_blended", "background_blur": 15, "background_opacity": 78, "show_media_box": False}, "BLUR 15% · OPACITY 78%", "Crisper visible scene background · Sharp foreground"),
        ({"background_treatment": "scene_blended", "background_blur": 88, "background_opacity": 32, "show_media_box": False}, "BLUR 88% · OPACITY 32%", "Deep atmospheric blur over #000000 base"),
        ({"background_treatment": "pure_black", "background_blur": 88, "background_opacity": 32, "show_media_box": False}, "PURE BLACK (#000000)", "Sliders disabled (values retained) · Zero grey panels"),
    ]
    for ci, (cfg, b, sub) in enumerate(row2_configs):
        fr = _render_seq_frame(project, s_tl, cfg, tl_t, tw, th, idx=0)
        sheet2.paste(_label_tile(fr, b, sub), (pad + ci * (tw + pad), 64 + pad + th + pad))

    p2 = OUT_DIR / "demo_02_left_right_nobox_and_blur_opacity.png"
    sheet2.save(p2, optimize=True)

    # 3. Sheet 3: Before (Broken Monochrome) vs After (4 Independent Semantic Colour Roles)
    sheet3 = Image.new("RGB", (3 * tw + 4 * pad, 2 * th + 3 * pad + 64), (10, 13, 19))
    d3 = ImageDraw.Draw(sheet3)
    d3.text((pad, 20), "BEFORE vs AFTER — 4 INDEPENDENT SEMANTIC COLOUR ROLES (ZERO MONOCHROME OVERRIDE)", font=NLE._font("sans_bold", 22), fill=(248, 250, 252))

    s_if = by_tpl["investigative_findings"]
    if_t = float(s_if["end_s"]) - float(s_if["start_s"]) - 1.05
    # Simulate old broken monochrome behaviour on Tile 1 for unmistakable Before/After contrast:
    broken_mono = _render_seq_frame(project, s_if, {
        "background_treatment": "pure_black",
        "show_media_box": False,
        "heading_color": "#FDE68A",
        "accent_color": "#FDE68A",
        "body_color": "#FDE68A",
        "secondary_color": "#FDE68A",
    }, if_t, tw, th, idx=2)
    sheet3.paste(_label_tile(broken_mono, "BEFORE (REJECTED MONOCHROME)", "Single global colour painted every element yellow"), (pad, 64 + pad))

    colour_demos = [
        (
            {"background_treatment": "pure_black", "show_media_box": False},
            "AFTER · AUTO COMPLEMENTARY",
            "Distinct Heading, Gold Accent, Body & Muted Secondary",
        ),
        (
            {"background_treatment": "pure_black", "show_media_box": False, "heading_color": "#7DD3FC"},
            "ROLE 1 · HEADING CHANGED ONLY (#7DD3FC)",
            "Body, Gold indices, Sublines & Status Badges untouched!",
        ),
        (
            {"background_treatment": "pure_black", "show_media_box": False, "accent_color": "#FB7185"},
            "ROLE 2 · ACCENT CHANGED ONLY (#FB7185)",
            "Only 01/02/03 & accent bar change; Heading & Body untouched!",
        ),
        (
            {"background_treatment": "pure_black", "show_media_box": False, "body_color": "#FEF3C7"},
            "ROLE 3 · BODY TEXT CHANGED ONLY (#FEF3C7)",
            "Only finding headlines & quote change; Heading & Sublines untouched!",
        ),
        (
            {"background_treatment": "pure_black", "show_media_box": False, "secondary_color": "#A7F3D0"},
            "ROLE 4 · SECONDARY CHANGED ONLY (#A7F3D0)",
            "Only kicker & sublines change; Amber/Emerald Status Pills preserved!",
        ),
    ]
    slots = [(1, 0), (2, 0), (0, 1), (1, 1), (2, 1)]
    for (cx, cy), (cfg, b, sub) in zip(slots, colour_demos):
        fr = _render_seq_frame(project, s_if, cfg, if_t, tw, th, idx=2)
        sheet3.paste(_label_tile(fr, b, sub), (pad + cx * (tw + pad), 64 + pad + cy * (th + pad)))

    p3 = OUT_DIR / "demo_03_semantic_colour_hierarchy_isolation.png"
    sheet3.save(p3, optimize=True)

    # 4. Render live animated H.264+AAC MP4 showcase stitching 3 distinct sequences (Left, Right, Full-Width)
    clips = []
    showcase_specs = [
        (copy.deepcopy(by_tpl["investigative_findings"]), {"background_treatment": "scene_blended", "background_blur": 68, "background_opacity": 40, "show_media_box": True, "media_position": "left"}),
        (copy.deepcopy(by_tpl["evidence_analysis"]), {"background_treatment": "scene_blended", "background_blur": 72, "background_opacity": 38, "show_media_box": True, "media_position": "right"}),
        (copy.deepcopy(by_tpl["chronological_timeline"]), {"background_treatment": "pure_black", "show_media_box": False}),
    ]
    for i, (sp, icfg) in enumerate(showcase_specs):
        sp["immersive"] = icfg
        # Trim to crisp 4.5s window so entrance -> narration reveal -> exit plays smoothly
        sp["end_s"] = round(float(sp["start_s"]) + 4.5, 2)
        seq_obj = MR.build_spec_sequence(sp, project, PROJ_ROOT, fps=24.0)
        clip_p = OUT_DIR / f"_tmp_clip_{i}.mp4"
        MR.preview_video(
            seq_obj, {}, Fraction(24, 1), 1280, 720, clip_p,
            seq_spec=sp, global_sfx=project["motion_graphics"].get("sfx"),
            project=project, root=PROJ_ROOT, for_monitor=False,
        )
        clips.append(clip_p)

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ff, "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(clips[0]), "-i", str(clips[1]), "-i", str(clips[2]),
        "-filter_complex", "[0:v][0:a][1:v][1:a][2:v][2:a]concat=n=3:v=1:a=1[v][a]",
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
        str(MP4_OUT),
    ]
    subprocess.run(cmd, check=True)
    for cp in clips:
        cp.unlink(missing_ok=True)

    print("GENERATED:", p1, p2, p3, MP4_OUT)


if __name__ == "__main__":
    main()
