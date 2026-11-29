"""Reproducible 1080p Demo Renderer for all 6 `storyroom-kit` (`cinegfx` + `sfxlib`) Categories + Combined Reel.

Uses the bundled `storyroom-kit` engine (Casefile Studio v0.4.66 `cinegfx.collections.truecrime` + `sfxlib.py`)
and `examples/sheriff/script.md` (fictional test case covering all 6 categories) with original procedural photos
(never reusing frames, press photos, voiceover, or music from `all-six-demos.mp4`) to render:
  - demos/motion_graphics_renders/render_01_investigative_findings_demo.mp4
  - demos/motion_graphics_renders/render_02_chronological_timeline_demo.mp4
  - demos/motion_graphics_renders/render_03_conflicting_accounts_demo.mp4
  - demos/motion_graphics_renders/render_04_legal_proceedings_demo.mp4
  - demos/motion_graphics_renders/render_05_evidence_analysis_demo.mp4
  - demos/motion_graphics_renders/render_06_case_turning_point_demo.mp4
  - demos/motion_graphics_renders/render_all_six_categories_combined_demo.mp4

These are reproductions and are never written into `motion_graphics_reference_videos/`.
"""
from __future__ import annotations

from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys
import tempfile

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import kit_bridge as KB
import motion_render as mr


DEMO_FILE_NAMES = {
    "investigative_findings": "01_investigative_findings_demo.mp4",
    "chronological_timeline": "02_chronological_timeline_demo.mp4",
    "conflicting_accounts":   "03_conflicting_accounts_demo.mp4",
    "legal_proceedings":      "04_legal_proceedings_demo.mp4",
    "evidence_analysis":      "05_evidence_analysis_demo.mp4",
    "case_turning_point":     "06_case_turning_point_demo.mp4",
}


def _create_synthetic_sheriff_photos(photo_dir: Path) -> Path:
    """Create original procedural photographs + `sources.json` for the fictional Sheriff Whitfield case."""
    photo_dir.mkdir(parents=True, exist_ok=True)

    # 1. Sheriff Ray Okafor briefing portrait
    w, h = 720, 920
    yy, xx = np.mgrid[0:h, 0:w]
    bg = np.zeros((h, w, 3), dtype=np.uint8)
    glow = np.exp(-((xx - w * 0.54) ** 2 + (yy - h * 0.34) ** 2) / (2 * 210 ** 2))
    bg[..., 0] = np.clip(22 + 24 * glow, 0, 255).astype(np.uint8)
    bg[..., 1] = np.clip(32 + 28 * glow, 0, 255).astype(np.uint8)
    bg[..., 2] = np.clip(52 + 34 * glow, 0, 255).astype(np.uint8)
    im1 = Image.fromarray(bg, "RGB")
    d1 = ImageDraw.Draw(im1)
    for x in range(0, w, 40):
        d1.line([(x, 0), (x, h)], fill=(17, 26, 44), width=3)
    d1.polygon([(80, h), (185, 560), (w - 185, 560), (w - 80, h)], fill=(24, 32, 46))
    d1.polygon([(295, 560), (360, 710), (425, 560)], fill=(232, 236, 242))
    d1.polygon([(346, 585), (374, 585), (382, 760), (360, 790), (338, 760)], fill=(146, 42, 42))
    d1.rounded_rectangle([318, 470, 402, 585], radius=26, fill=(138, 98, 74))
    d1.ellipse([248, 200, 472, 505], fill=(150, 108, 82))
    d1.pieslice([244, 182, 476, 355], start=180, end=360, fill=(38, 36, 38))
    im1 = im1.filter(ImageFilter.GaussianBlur(radius=1.0))
    p_okafor = photo_dir / "okafor.png"
    im1.save(p_okafor)

    # 2. Dana Whitfield portrait (rendered B&W by TurningGraphic)
    im2 = Image.new("RGB", (720, 920), (34, 38, 44))
    d2 = ImageDraw.Draw(im2)
    d2.ellipse([120, 90, 600, 620], fill=(56, 62, 70))
    d2.polygon([(110, 920), (210, 590), (510, 590), (610, 920)], fill=(68, 74, 84))
    d2.rounded_rectangle([316, 480, 404, 605], radius=26, fill=(196, 168, 152))
    d2.ellipse([246, 205, 474, 510], fill=(212, 184, 168))
    d2.pieslice([230, 175, 490, 420], start=170, end=370, fill=(48, 42, 40))
    im2 = im2.filter(ImageFilter.GaussianBlur(radius=1.0))
    p_dana = photo_dir / "whitfield.png"
    im2.save(p_dana)

    # 3. Calder County Municipal Court architectural exterior
    cw, ch = 720, 720
    im3 = Image.new("RGB", (cw, ch), (188, 198, 212))
    d3 = ImageDraw.Draw(im3)
    d3.rectangle([0, 0, cw, 220], fill=(146, 166, 194))
    d3.polygon([(60, 230), (cw // 2, 95), (cw - 60, 230)], fill=(214, 208, 196))
    d3.rectangle([75, 230, cw - 75, 590], fill=(202, 196, 184))
    for cx in range(125, cw - 115, 95):
        d3.rectangle([cx, 255, cx + 38, 565], fill=(226, 221, 210))
    d3.rectangle([40, 590, cw - 40, ch], fill=(142, 138, 132))
    im3 = im3.filter(ImageFilter.GaussianBlur(radius=0.6))
    p_court = photo_dir / "courthouse.png"
    im3.save(p_court)

    sources = {
        "okafor": {
            "file": str(p_okafor.resolve()),
            "subject": "Sheriff Ray Okafor",
            "credit": "",
            "month": "2025-03",
            "people": ["Ray Okafor"],
            "places": [],
            "tags": [],
        },
        "whitfield": {
            "file": str(p_dana.resolve()),
            "subject": "Dana Whitfield",
            "credit": "",
            "month": "2025-02",
            "people": ["Dana Whitfield"],
            "places": [],
            "tags": [],
        },
        "courthouse": {
            "file": str(p_court.resolve()),
            "subject": "Calder County Municipal Court",
            "credit": "",
            "month": "2025-08",
            "people": [],
            "places": ["Calder County Municipal Court"],
            "tags": [],
        },
    }
    (photo_dir / "sources.json").write_text(json.dumps(sources, indent=1) + "\n", encoding="utf-8")
    return photo_dir


def render_all_demos(width: int = 1920, height: int = 1080) -> list[Path]:
    kit = KB.load_kit()
    # These renders are *reproductions* of the approved designs, never the references.
    # They used to be written with the reference filenames into a sibling directory,
    # so a stray copy could silently stand in for the locked original. They are now
    # written as render_*.mp4 into a clearly separate folder.
    out_dir = BASE / "demos" / "motion_graphics_renders"
    out_dir.mkdir(parents=True, exist_ok=True)
    fps = Fraction(24, 1)

    sheriff_md = (BASE / "storyroom-kit" / "examples" / "sheriff" / "script.md").read_text(encoding="utf-8")

    with tempfile.TemporaryDirectory(prefix="storyroom-kit-demos-") as tmp:
        photo_dir = _create_synthetic_sheriff_photos(Path(tmp) / "photos")
        plan = kit.PL.make(sheriff_md, photos=str(photo_dir), fps=24)

        # Map by editor template and order 01..06
        by_editor = {}
        for it in plan["graphics"]:
            seq = KB.kit_item_to_sequence(it, project={}, root=None, fps=24)
            # Attach the synthetic demo photo folder so G.build resolves portraits & courthouse
            seq_obj = mr.build_spec_sequence(seq, project={}, root=None, fps=24)
            seq_obj.meta["kit_folder"] = str(photo_dir)
            seq_obj._cached_kit_graphic = None
            by_editor[seq["template"]] = (seq, seq_obj)

        ordered_outputs = []
        for ed_cat in (
            "investigative_findings",
            "chronological_timeline",
            "conflicting_accounts",
            "legal_proceedings",
            "evidence_analysis",
            "case_turning_point",
        ):
            seq, seq_obj = by_editor[ed_cat]
            fname = "render_" + DEMO_FILE_NAMES[ed_cat]
            target = out_dir / fname
            print(f"Rendering {fname} ({seq_obj.duration_s:.2f}s, {len(seq['sfx_events'])} sfxlib cues)...")
            mr.preview_video(
                seq_obj, {}, fps, width, height, target,
                seq_spec=seq, global_sfx={"enabled": True, "global_gain_db": -18.0, "speech_aware": True},
            )
            ordered_outputs.append(target)

        # Concatenate all 6 demos into `all_six_categories_combined_demo.mp4`
        combined = out_dir / "all_six_categories_combined_demo.mp4"
        concat_list = Path(tmp) / "concat.txt"
        concat_list.write_text(
            "".join(f"file '{p.resolve().as_posix()}'\n" for p in ordered_outputs),
            encoding="utf-8",
        )
        ff = imageio_ffmpeg.get_ffmpeg_exe()
        subprocess.run([
            ff, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-c", "copy", "-movflags", "+faststart",
            str(combined),
        ], check=True)
        ordered_outputs.append(combined)
        print(f"Combined 6-category reel written to {combined}")
        return ordered_outputs


if __name__ == "__main__":
    render_all_demos()
