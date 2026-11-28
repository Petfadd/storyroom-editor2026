#!/usr/bin/env python3
"""Standalone Prototype Demo Renderer for Proposed Storyroom Motion-Graphics Expansion.

NOTE: Does NOT modify Storyroom Editor or `storyroom-kit` core files.
Uses `storyroom-kit`'s native `cinegfx.draw`, `cinegfx.anim`, `cinegfx.sfx`, and `sfxlib`
to render broadcast-grade 1080p 24fps demo videos into `demos/motion_graphics/proposed_expansion/`:

  00_style_variation_showcase.mp4  — Existing categories across new Episode Themes / Looks
  01_person_dossier_demo.mp4       — Proposed Category: Person / Suspect Dossier
  02_audio_transcript_911_demo.mp4 — Proposed Category: 911 / Audio Verbatim Callout
  03_message_thread_demo.mp4       — Proposed Category: Forensic SMS / Message Exchange
  04_location_distance_demo.mp4    — Proposed Category: Location & Travel Window Callout
  05_financial_trail_demo.mp4      — Proposed Category: Financial / Money Trail
  proposed_new_motions_and_variations_demo.mp4 — Combined master reel with synced sfxlib audio
"""
from __future__ import annotations

import copy
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "storyroom-kit"))

import kit_bridge as KB
from motion_sfx import write_wav_s16

KIT = KB.load_kit()
A = KIT.pkg  # unused alias guard
from storyroom_kit import graphics as G
from storyroom_kit import plan as PL
from storyroom_kit import sfxlib
from storyroom_kit.cinegfx import anim as AN
from storyroom_kit.cinegfx import core as C
from storyroom_kit.cinegfx import draw as D
from storyroom_kit.cinegfx import sfx as CSFX

W, H = 1920, 1080
FPS = 24
SR = sfxlib.SR


def encode_clip(frame_fn, duration_s: float, cues: list[C.Cue], out_path: Path, bus_db: float = -8.0) -> Path:
    """Encode a 1080p 24fps MP4 with frame-accurate `sfxlib` sound design."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    total_frames = int(round(duration_s * FPS))
    dur_exact = total_frames / float(FPS)
    n_samples = int(round(dur_exact * SR))

    # Synthesize synced sfxlib audio bus + subtle low room tone so speakers stay engaged
    bus = CSFX.place(cues, n_samples, offset=0.0, bus_db=bus_db)  # shape (2, N)
    stereo = np.clip(bus.T, -0.92, 0.92).astype(np.float32)

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    with tempfile.TemporaryDirectory(prefix="prop-demo-") as tmp:
        wav_path = Path(tmp) / "audio.wav"
        write_wav_s16(wav_path, stereo)
        cmd = [
            ff, "-hide_banner", "-loglevel", "error", "-y", "-nostdin",
            "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
            "-r", str(FPS), "-i", "-",
            "-i", str(wav_path),
            "-c:v", "libx264", "-preset", "fast", "-crf", "17",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-shortest",
            "-movflags", "+faststart",
            str(out_path),
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        for i in range(total_frames):
            t = i / float(FPS)
            im = frame_fn(t, dur_exact)
            if im.mode != "RGBA":
                im = im.convert("RGBA")
            proc.stdin.write(im.tobytes())
        proc.stdin.close()
        err = proc.stderr.read()
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"FFmpeg failed ({rc}): {err.decode('utf-8', 'ignore')}")
    return out_path


def _draw_slate_tag(canvas: Image.Image, tag_left: str, tag_right: str, t: float, dur: float):
    """Subtle top-right demo label pill so the viewer always knows which variation/category they are watching."""
    a = AN.window(t, 0.08, dur - 0.35, din=0.25, dout=0.25)
    if a <= 0.01:
        return
    label = f"{tag_left}  ·  {tag_right}"
    tw, _ = D.measure(label, "mono", 16, tracking=0.06)
    pw, ph = tw + 36, 34
    px, py = W - pw - 48, 36
    pill = D.rounded(pw, ph, 6, (10, 13, 18, 215), (255, 255, 255, 48), 1)
    D.blit(canvas, pill, px, py, alpha=a)
    D.text(canvas, label, "mono", 16, (230, 234, 240, 235), px + 18, py + 8, alpha=a, tracking=0.06)


def _draw_backdrop_photo(canvas: Image.Image, path: Path, t: float, dur: float, dim: float = 0.72, sat: float = 0.65):
    zoom = AN.drift(t, dur, amount=0.045)
    ph = D.photo(str(path), W, H, focus=(0.5, 0.5), zoom=zoom, headroom=1.10, sat=sat, contrast=1.06, bright=0.92)
    canvas.alpha_composite(ph, (0, 0))
    D.rect(canvas, 0, 0, W, H, (7, 10, 15, int(255 * dim)))
    # Top/bottom vignette scrims
    top_scrim = D.gradient(W, 240, (5, 7, 11, 180), (5, 7, 11, 0), vertical=True)
    bot_scrim = D.gradient(W, 280, (5, 7, 11, 0), (5, 7, 11, 210), vertical=True)
    D.blit(canvas, top_scrim, 0, 0)
    D.blit(canvas, bot_scrim, 0, H - 280)


# ============================================================================
# DEMO 00: Cross-Episode Style & Palette Variation Showcase (Previous Version)
# ============================================================================

def build_style_variation_demo(assets_dir: Path, out_path: Path) -> Path:
    """Render 3 distinct Episode Looks of existing storyroom-kit graphics back-to-back (~13.8s)."""
    sheriff_md = (REPO / "storyroom-kit" / "examples" / "sheriff" / "script.md").read_text(encoding="utf-8")
    from scripts.render_motion_graphics_demos import _create_synthetic_sheriff_photos

    tmp_dir = tempfile.mkdtemp(prefix="var-demo-")
    photo_dir = _create_synthetic_sheriff_photos(Path(tmp_dir) / "photos")
    plan = PL.make(sheriff_md, photos=str(photo_dir), fps=FPS)
    by_cat = {it["category"]: copy.deepcopy(it) for it in plan["graphics"]}

    # Variant 1: Investigative Findings -> Light Archival Paper ("L"), Serif font, Mirrored
    it1 = by_cat["findings"]
    it1["look"] = {"palette": "L", "font": "serif", "mirror": True, "background": "own"}
    it1["style"] = G.style_of(it1, {})
    g1 = G.build(it1, folder=str(photo_dir))

    # Variant 2: Digital Evidence -> Green Phosphor ("C") over Atmospheric Fog Photo Push-In
    it2 = by_cat["digital"]
    fog_file = str((assets_dir / "broll_03_cell_tower_fog.jpg").resolve())
    it2["look"] = {"palette": "C", "font": "condensed", "background": "photo", "photo": fog_file, "dim": 0.70}
    it2["style"] = G.style_of(it2, {})
    g2 = G.build(it2, files={G.BACKDROP: {"file": fog_file}}, folder=str(photo_dir))

    # Variant 3: Legal Outcome -> Dark Obsidian Docket ("D") + Mono Type + Mirrored
    it3 = by_cat["legal"]
    it3["look"] = {"palette": "D", "font": "mono", "mirror": True, "background": "own"}
    it3["style"] = G.style_of(it3, {})
    g3 = G.build(it3, folder=str(photo_dir))

    seg_dur = 4.6
    total_dur = seg_dur * 3
    variants = [
        (it1, g1, "EPISODE THEME 01", "LIGHT ARCHIVAL PAPER · SERIF · MIRRORED"),
        (it2, g2, "EPISODE THEME 02", "GREEN PHOSPHOR · PHOTO PUSH-IN BACKDROP"),
        (it3, g3, "EPISODE THEME 03", "DARK OBSIDIAN DOCKET · MONO · MIRRORED"),
    ]

    cues = [
        C.Cue(0.08, "paper-1", -2.0, "v1 in"),
        C.Cue(0.55, "doc-1", -3.0, "v1 card"),
        C.Cue(1.35, "tick-1", -4.0, "v1 item"),
        C.Cue(seg_dur + 0.08, "whoosh-short-1", -2.0, "v2 transition"),
        C.Cue(seg_dur + 0.45, "scan-1", -3.0, "v2 terminal"),
        C.Cue(seg_dur + 1.30, "tick-seq-1", -4.0, "v2 log"),
        C.Cue(seg_dur * 2 + 0.08, "whoosh-short-2", -2.0, "v3 transition"),
        C.Cue(seg_dur * 2 + 0.50, "doc-2", -2.5, "v3 docket"),
        C.Cue(seg_dur * 2 + 1.80, "impact-tr-1", -1.5, "v3 stamp"),
    ]

    def frame_fn(t: float, dur: float) -> Image.Image:
        idx = min(2, int(t // seg_dur))
        lt = t - idx * seg_dur
        it, gr, tag_l, tag_r = variants[idx]
        gt = min(it["dur"] - 0.4, lt * 1.65 if lt < 2.8 else 2.8 * 1.65 + (lt - 2.8) * 0.7)
        gn = max(0, int(round(gt * FPS)))
        im = G.frame(gr, it, gn, W, H).convert("RGBA")
        if lt > seg_dur - 0.32:
            fade = max(0.0, (seg_dur - lt) / 0.32)
            D.rect(im, 0, 0, W, H, (8, 10, 14, int(255 * (1.0 - fade))))
        elif lt < 0.25 and idx > 0:
            fade = lt / 0.25
            D.rect(im, 0, 0, W, H, (8, 10, 14, int(255 * (1.0 - fade))))
        _draw_slate_tag(im, tag_l, tag_r, lt, seg_dur)
        return im

    return encode_clip(frame_fn, total_dur, cues, out_path)


# ============================================================================
# DEMO 01: Person / Suspect Dossier
# ============================================================================

def build_person_dossier_demo(assets_dir: Path, out_path: Path) -> Path:
    dur = 6.5
    portrait_path = assets_dir / "suspect_evan_mercer.jpg"
    bg_path = assets_dir / "broll_01_highway_rain.jpg"

    rows = [
        ("RELATIONSHIP", "FORMER OPERATIONS PARTNER · HARBOR LOGISTICS", 1.15),
        ("LAST SIGHTING", "PIER 9 NORTH GATE · OCT 14, 2024 AT 8:19 PM", 1.85),
        ("VEHICLE", "2021 DARK CHARCOAL SEDAN · WASH. PLATE LOGGED", 2.55),
        ("ALIBI STATUS", "CLAIMED HOME BY 8:30 PM — CONTRADICTED BY KEYCARD", 3.25),
    ]

    cues = [
        C.Cue(0.12, "rwhoosh-1", -2.0, "card entrance"),
        C.Cue(0.35, "doc-1", -2.0, "portrait lock"),
        C.Cue(1.15, "tick-1", -3.0, "row 1"),
        C.Cue(1.85, "tick-2", -3.0, "row 2"),
        C.Cue(2.55, "tick-1", -3.0, "row 3"),
        C.Cue(3.25, "tick-2", -3.0, "row 4"),
        C.Cue(4.15, "impact-tr-1", -1.0, "status stamp"),
    ]

    def frame_fn(t: float, total: float) -> Image.Image:
        canvas = Image.new("RGBA", (W, H), (10, 13, 19, 255))
        _draw_backdrop_photo(canvas, bg_path, t, total, dim=0.78, sat=0.45)

        out_a = 1.0 - AN.out_cubic(AN.prog(t, total - 0.38, 0.35))

        # Main dossier plate
        p_in = AN.ease(t, 0.08, 0.34)
        cy_off = int(round((1.0 - p_in) * 28))
        plate = D.rounded(1560, 780, 14, (14, 19, 29, 242), (242, 179, 61, 80), 2)
        D.blit(canvas, plate, 180, 150 + cy_off, alpha=p_in * out_a)

        # Top dossier accent bar + classification header
        D.rect(canvas, 180, 150 + cy_off, 180 + int(1560 * p_in), 155 + cy_off, (242, 179, 61, 255), alpha=out_a)
        D.text(canvas, "CASEFILE SUBJECT DOSSIER  //  FILE NO. 24-0819-DW", "mono", 18,
               (242, 179, 61, 255), 236, 186 + cy_off, alpha=p_in * out_a, tracking=0.08)

        # Left column: Archival Portrait with slow Ken Burns push-in
        ph_in = AN.ease(t, 0.25, 0.36)
        if ph_in > 0.01:
            pw, ph = 460, 580
            px, py = 236, 238 + cy_off
            frame_bg = D.rounded(pw + 16, ph + 16, 10, (24, 31, 46, 255), (255, 255, 255, 45), 1)
            D.blit(canvas, frame_bg, px - 8, py - 8, alpha=ph_in * out_a)
            p_img = D.photo(str(portrait_path), pw, ph, focus=(0.5, 0.38),
                            zoom=AN.drift(t, total, 0.05), sat=0.78, contrast=1.08)
            D.blit(canvas, p_img, px, py, alpha=ph_in * out_a)
            # Subtle bottom caption strip on portrait
            D.rect(canvas, px, py + ph - 46, px + pw, py + ph, (10, 13, 20, 215), alpha=ph_in * out_a)
            D.text(canvas, "HARBOR TERMINAL ARCHIVE · OCT 2024", "mono", 15,
                   (185, 195, 212, 240), px + 18, py + ph - 32, alpha=ph_in * out_a, tracking=0.05)

        # Right column: Subject Name + Role
        nm_in = AN.ease(t, 0.45, 0.32)
        rx = 760
        D.text(canvas, "EVAN MERCER", "oswald", 74, (245, 242, 235, 255),
               rx + int((1 - nm_in) * 24), 228 + cy_off, alpha=nm_in * out_a, tracking=0.02)
        D.text(canvas, "PERSON OF INTEREST  ·  AGE 38  ·  SEATTLE, WA", "inter-bold", 22,
               (142, 154, 179, 255), rx, 322 + cy_off, alpha=nm_in * out_a, tracking=0.06)
        D.rect(canvas, rx, 368 + cy_off, rx + int(910 * nm_in), 370 + cy_off, (255, 255, 255, 38), alpha=out_a)

        # 4 Timed Fact Rows
        ry = 398 + cy_off
        for label, val, t0 in rows:
            ra = AN.ease(t, t0, 0.28)
            if ra > 0.01:
                ox = int((1.0 - ra) * 26)
                row_card = D.rounded(910, 82, 8, (21, 28, 42, 230), (255, 255, 255, 26), 1)
                D.blit(canvas, row_card, rx + ox, ry, alpha=ra * out_a)
                D.rect(canvas, rx + ox, ry + 14, rx + ox + 4, ry + 68, (242, 179, 61, 255), alpha=ra * out_a)
                D.text(canvas, label, "mono", 16, (242, 179, 61, 240), rx + ox + 22, ry + 14, alpha=ra * out_a, tracking=0.07)
                D.text(canvas, val, "inter-bold", 23, (240, 242, 246, 255), rx + ox + 22, ry + 41, alpha=ra * out_a)
            ry += 96

        # Decisive Overshoot Stamp Badge at t = 4.15s
        if t >= 4.15:
            sp = AN.prog(t, 4.15, 0.22)
            sb = min(1.12, max(0.8, AN.out_back(sp, 1.4)))
            sa = min(1.0, sp * 2.2) * out_a
            badge = D.rounded(420, 56, 8, (185, 38, 42, 245), (255, 130, 125, 220), 2)
            bw, bh = max(1, int(badge.width * sb)), max(1, int(badge.height * sb))
            badge_s = badge.resize((bw, bh), Image.BICUBIC)
            bx, by = 1670 - bw, 238 + cy_off
            D.blit(canvas, badge_s, bx, by, alpha=sa)
            if sp >= 0.5:
                D.text(canvas, "KEYCARD LOGGED · 11:14 PM", "oswald", 24, (255, 248, 245, 255),
                       1670 - 210, 250 + cy_off, alpha=sa, anchor="c", tracking=0.05)

        _draw_slate_tag(canvas, "PROPOSED MOTION 01", "PERSON / SUSPECT DOSSIER", t, total)
        return canvas

    return encode_clip(frame_fn, dur, cues, out_path)


# ============================================================================
# DEMO 02: 911 / Wiretap Verbatim Audio Callout
# ============================================================================

def build_audio_transcript_demo(assets_dir: Path, out_path: Path) -> Path:
    dur = 7.0
    bg_path = assets_dir / "broll_02_dispatch_console.jpg"

    words = [
        ("THE", 0.90), ("SEDAN", 1.12), ("WAS", 1.42), ("ALREADY", 1.65),
        ("IDLING", 2.02), ("AT", 2.38), ("GATE", 2.55), ("FOUR", 2.82),
        ("WHEN", 3.30), ("THE", 3.55), ("HARBOR", 3.76), ("FLOODLIGHTS", 4.15),
        ("CUT", 4.72), ("OUT.", 5.00),
    ]
    highlight_set = {"SEDAN", "IDLING", "GATE", "FOUR", "FLOODLIGHTS", "CUT", "OUT."}

    cues = [
        C.Cue(0.10, "scan-1", -2.5, "dispatch header"),
        C.Cue(0.55, "click-mech-1", -2.0, "tape engage"),
        C.Cue(0.90, "pulse-low-2", -4.0, "waveform bed"),
        C.Cue(2.55, "tick-1", -4.0, "gate four highlight"),
        C.Cue(4.15, "tick-2", -3.5, "floodlights highlight"),
        C.Cue(5.25, "click-mech-2", -2.0, "tape stop"),
    ]

    def frame_fn(t: float, total: float) -> Image.Image:
        canvas = Image.new("RGBA", (W, H), (8, 11, 16, 255))
        _draw_backdrop_photo(canvas, bg_path, t, total, dim=0.74, sat=0.50)
        out_a = 1.0 - AN.out_cubic(AN.prog(t, total - 0.38, 0.35))
        cin = AN.ease(t, 0.08, 0.32)

        # Center glass callout card
        card = D.rounded(1480, 650, 16, (10, 15, 22, 232), (229, 72, 77, 95), 2)
        D.blit(canvas, card, 220, 215 + int((1 - cin) * 24), alpha=cin * out_a)

        # Recording indicator dot + metadata header
        pulse_a = 0.45 + 0.55 * AN.pulse(t, 0.2, period=1.1) if t < 5.25 else 0.3
        rec_dot = D.disc(18, (229, 72, 77, 255))
        D.blit(canvas, rec_dot, 282, 272, alpha=cin * pulse_a * out_a)
        D.text(canvas, "VERIFIED DISPATCH AUDIO  ·  CH-04 EMERGENCY LOG", "mono", 19,
               (229, 72, 77, 255), 314, 268, alpha=cin * out_a, tracking=0.07)
        tc_sec = min(14, int(t * 2.2))
        D.text(canvas, f"OCT 14, 2024  ·  08:51:{22 + tc_sec:02d} PM", "mono", 19,
               (154, 166, 184, 240), 1638, 268, alpha=cin * out_a, anchor="r", tracking=0.05)

        # Speaker attribution
        D.text(canvas, "CALLER: NIGHT WATCHMAN (PIER 9 SOUTH TOWER)", "oswald", 34,
               (242, 240, 234, 255), 282, 316, alpha=cin * out_a, tracking=0.03)

        # Live 52-bar reactive audio spectrum waveform
        wf_y = 435
        speaking_active = 0.82 <= t <= 5.25
        for bi in range(52):
            bx = 282 + bi * 26
            # Deterministic organic multi-sine voice envelope
            env = (
                0.45 * abs(math.sin(bi * 0.43 + t * 9.5))
                + 0.35 * abs(math.cos(bi * 0.91 - t * 13.2))
                + 0.20 * abs(math.sin(bi * 0.21 + t * 5.1))
            )
            center_weight = 1.0 - 0.55 * abs((bi - 25.5) / 26.0)
            amp = (env * center_weight) if speaking_active else (0.07 + 0.03 * math.sin(bi * 0.5 + t * 2.0))
            bh = max(8, int(round(92 * amp)))
            played = (bi / 52.0) <= AN.clamp((t - 0.82) / 4.43)
            bcol = (229, 72, 77, 245) if played else (120, 134, 155, 110)
            bar = D.rounded(14, bh, 4, bcol)
            D.blit(canvas, bar, bx, wf_y - bh // 2, alpha=cin * out_a)

        D.rect(canvas, 282, 512, 1638, 514, (255, 255, 255, 32), alpha=cin * out_a)

        # Word-by-word highlighted verbatim transcript (2 balanced lines)
        lines = [words[:8], words[8:]]
        ly = 552
        for line_words in lines:
            # Measure centered line
            total_w = sum(D.measure(w, "inter-black", 46)[0] for w, _ in line_words) + 18 * (len(line_words) - 1)
            wx = (W - total_w) // 2
            for w_txt, wt in line_words:
                ww, _ = D.measure(w_txt, "inter-black", 46)
                active_p = AN.ease(t, wt, 0.18)
                if active_p > 0.01 and w_txt in highlight_set:
                    hl = D.rounded(ww + 18, 60, 7, (229, 72, 77, int(68 * active_p)), (229, 72, 77, int(170 * active_p)), 1)
                    D.blit(canvas, hl, wx - 9, ly - 4, alpha=out_a)
                    col_txt = (255, 214, 138, 255) if w_txt in {"GATE", "FOUR", "CUT", "OUT."} else (255, 248, 244, 255)
                elif active_p > 0.01:
                    col_txt = (245, 244, 240, 255)
                else:
                    col_txt = (118, 128, 145, 135)
                D.text(canvas, w_txt, "inter-black", 46, col_txt, wx, ly, alpha=cin * out_a)
                wx += ww + 18
            ly += 78

        _draw_slate_tag(canvas, "PROPOSED MOTION 02", "911 / WIRETAP VERBATIM CALLOUT", t, total)
        return canvas

    return encode_clip(frame_fn, dur, cues, out_path)


# ============================================================================
# DEMO 03: Forensic SMS / Phone Extraction Thread
# ============================================================================

def build_message_thread_demo(assets_dir: Path, out_path: Path) -> Path:
    dur = 7.0
    bg_path = assets_dir / "broll_03_cell_tower_fog.jpg"

    msgs = [
        ("in", "EVAN MERCER", "8:04 PM", "Stay by the north loading bay. I need the signed manifest before the auditor arrives.", 0.95),
        ("out", "DANA WHITFIELD", "8:09 PM", "Those container numbers were altered yesterday, Evan. I already photographed the ledger.", 2.25),
        ("in", "EVAN MERCER", "8:24 PM", "Don't send anything yet. Wait in your car — I'm pulling up to Gate 4 right now.", 3.60),
    ]

    cues = [
        C.Cue(0.10, "rwhoosh-2", -2.5, "panel open"),
        C.Cue(0.95, "notify-1", -2.5, "msg 1"),
        C.Cue(2.25, "click-muted-1", -1.5, "msg 2"),
        C.Cue(3.60, "notify-1", -2.0, "msg 3"),
        C.Cue(4.95, "bass-hit-1", -2.0, "device powered off alert"),
    ]

    def frame_fn(t: float, total: float) -> Image.Image:
        canvas = Image.new("RGBA", (W, H), (7, 11, 15, 255))
        _draw_backdrop_photo(canvas, bg_path, t, total, dim=0.80, sat=0.40)
        out_a = 1.0 - AN.out_cubic(AN.prog(t, total - 0.38, 0.35))
        pin = AN.ease(t, 0.08, 0.32)

        # Left forensic metadata panel
        lp = D.rounded(520, 790, 14, (11, 18, 24, 240), (46, 230, 214, 70), 2)
        D.blit(canvas, lp, 150, 145, alpha=pin * out_a)
        D.text(canvas, "DIGITAL EXTRACTION", "mono", 18, (46, 230, 214, 255), 192, 190, alpha=pin * out_a, tracking=0.08)
        D.text(canvas, "EXHIBIT 14-B", "oswald", 54, (240, 248, 246, 255), 192, 230, alpha=pin * out_a)
        D.text(canvas, "SMS THREAD", "oswald", 54, (46, 230, 214, 255), 192, 300, alpha=pin * out_a)
        D.rect(canvas, 192, 386, 628, 388, (46, 230, 214, 60), alpha=pin * out_a)

        meta_items = [
            ("SOURCE DEVICE", "IPHONE 14 PRO (D. WHITFIELD)"),
            ("EXTRACTION TOOL", "CELLEBRITE UFED · HASH VERIFIED"),
            ("DATE OF EXCHANGE", "OCTOBER 14, 2024"),
            ("CELL SECTOR", "HARBOR TOWER #09 (PIER 9)"),
        ]
        my = 418
        for mk, mv in meta_items:
            D.text(canvas, mk, "mono", 15, (132, 168, 164, 230), 192, my, alpha=pin * out_a, tracking=0.06)
            D.text(canvas, mv, "inter-bold", 20, (232, 242, 240, 255), 192, my + 24, alpha=pin * out_a)
            my += 84

        # Right conversation frame
        rp = D.rounded(1040, 790, 16, (13, 19, 27, 244), (255, 255, 255, 36), 2)
        D.blit(canvas, rp, 730, 145, alpha=pin * out_a)
        D.rect(canvas, 730, 224, 1770, 226, (255, 255, 255, 28), alpha=pin * out_a)
        D.text(canvas, "RECOVERED iMESSAGE / SMS LOG  ·  +1 (206) 555-0148", "mono", 18,
               (178, 192, 208, 240), 776, 178, alpha=pin * out_a, tracking=0.05)

        by = 258
        for side, sender, ts, body, t0 in msgs:
            ma = AN.ease(t, t0, 0.28)
            if ma > 0.01:
                oy = int((1.0 - ma) * 22)
                bw = 740
                bx = 778 if side == "in" else (1722 - bw)
                fill = (24, 34, 48, 245) if side == "in" else (18, 56, 62, 245)
                bdr = (108, 166, 255, 95) if side == "in" else (46, 230, 214, 130)
                bub = D.rounded(bw, 142, 14, fill, bdr, 2)
                D.blit(canvas, bub, bx, by + oy, alpha=ma * out_a)
                D.text(canvas, f"{sender}  ·  {ts}", "mono", 15,
                       (150, 190, 235, 240) if side == "in" else (96, 235, 220, 240),
                       bx + 24, by + oy + 16, alpha=ma * out_a, tracking=0.05)
                wrapped = D.wrap(body, "inter-bold", 24, bw - 48)
                ty = by + oy + 48
                for ln in wrapped[:2]:
                    D.text(canvas, ln, "inter-bold", 24, (244, 246, 248, 255), bx + 24, ty, alpha=ma * out_a)
                    ty += 34
            by += 166

        # Final forensic cutoff banner at t = 4.95s
        fa = AN.ease(t, 4.95, 0.28)
        if fa > 0.01:
            al = D.rounded(944, 96, 10, (56, 16, 22, 245), (255, 77, 94, 210), 2)
            D.blit(canvas, al, 778, 786 + int((1 - fa) * 18), alpha=fa * out_a)
            D.text(canvas, "8:47:12 PM  —  HANDSET ABRUPTLY LOST CELLULAR SIGNAL", "oswald", 28,
                   (255, 118, 128, 255), 808, 800 + int((1 - fa) * 18), alpha=fa * out_a, tracking=0.03)
            D.text(canvas, "NO FURTHER OUTGOING CALLS, TEXTS, OR GPS HANDSHAKES RECORDED", "mono", 16,
                   (242, 218, 222, 235), 808, 844 + int((1 - fa) * 18), alpha=fa * out_a, tracking=0.05)

        _draw_slate_tag(canvas, "PROPOSED MOTION 03", "FORENSIC SMS / PHONE EXTRACTION", t, total)
        return canvas

    return encode_clip(frame_fn, dur, cues, out_path)


# ============================================================================
# DEMO 04: Location & Travel Window Callout
# ============================================================================

def build_location_distance_demo(assets_dir: Path, out_path: Path) -> Path:
    dur = 6.5
    bg_path = assets_dir / "broll_01_highway_rain.jpg"

    route_pts = [
        (340, 650), (490, 595), (670, 615), (860, 505),
        (1060, 470), (1240, 415), (1460, 385),
    ]
    stops = [
        (340, 650, "PIER 9 TERMINAL", "8:19 PM · KEYCARD EXIT", 0.55),
        (860, 505, "SR-99 TOLL GANTRY", "8:34 PM · PLATE READ", 1.95),
        (1460, 385, "MILEPOST 41 OVERLOOK", "8:47 PM · LAST CELL PING", 3.25),
    ]

    cues = [
        C.Cue(0.10, "whoosh-mid-1", -2.5, "map grid open"),
        C.Cue(0.55, "tick-1", -2.5, "stop 1"),
        C.Cue(1.95, "tick-2", -2.5, "stop 2"),
        C.Cue(3.25, "impact-tr-2", -2.0, "stop 3 lock"),
        C.Cue(4.20, "thump-deep-1", -1.5, "alibi discrepancy bar"),
    ]

    def frame_fn(t: float, total: float) -> Image.Image:
        canvas = Image.new("RGBA", (W, H), (8, 12, 18, 255))
        _draw_backdrop_photo(canvas, bg_path, t, total, dim=0.76, sat=0.45)
        out_a = 1.0 - AN.out_cubic(AN.prog(t, total - 0.38, 0.35))
        gin = AN.ease(t, 0.08, 0.32)

        # Tactical cartographic card + coordinate grid
        card = D.rounded(1560, 790, 14, (11, 16, 25, 236), (232, 176, 75, 80), 2)
        D.blit(canvas, card, 180, 145, alpha=gin * out_a)
        for gx in range(260, 1700, 120):
            D.rect(canvas, gx, 230, gx + 1, 760, (255, 255, 255, 16), alpha=gin * out_a)
        for gy in range(260, 760, 100):
            D.rect(canvas, 220, gy, 1700, gy + 1, (255, 255, 255, 16), alpha=gin * out_a)

        D.text(canvas, "ROUTE & TRAVEL WINDOW RECONSTRUCTION  ·  KING -> SNOHOMISH CORRIDOR", "mono", 18,
               (232, 176, 75, 255), 232, 182, alpha=gin * out_a, tracking=0.07)

        # Animated distance counter top-right inside card
        rp = AN.in_out_cubic(AN.prog(t, 0.55, 2.70))
        miles = 18.4 * rp
        mins = int(round(28 * rp))
        D.text(canvas, f"{miles:04.1f} MI  /  {mins:02d} MIN", "oswald", 52,
               (245, 242, 234, 255), 1688, 172, alpha=gin * out_a, anchor="r")

        # Ghost baseline route + animated live route
        D.polyline(canvas, route_pts, (120, 136, 162, 70), width=5, alpha=gin * out_a)
        if rp > 0.01:
            head_pt, sub_pts = D.path_point(route_pts, rp)
            D.polyline(canvas, sub_pts, (232, 176, 75, 255), width=7, alpha=out_a)
            glow = D.disc(28, (232, 176, 75, 90))
            dot = D.disc(14, (255, 240, 200, 255))
            D.blit(canvas, glow, head_pt[0] - 14, head_pt[1] - 14, alpha=out_a)
            D.blit(canvas, dot, head_pt[0] - 7, head_pt[1] - 7, alpha=out_a)

        # Waypoint pins & labels
        for idx, (sx, sy, title, sub, t0) in enumerate(stops):
            sa = AN.ease(t, t0, 0.26)
            if sa > 0.01:
                ring_col = (229, 72, 77, 255) if idx == 2 else (232, 176, 75, 255)
                pin_disc = D.disc(24, (14, 19, 29, 255), ring_col, 4)
                D.blit(canvas, pin_disc, sx - 12, sy - 12, alpha=sa * out_a)
                ly = (sy - 108) if idx == 0 else (sy + 26)
                lbl_box = D.rounded(310, 82, 8, (18, 25, 38, 242), ring_col[:3] + (140,), 1)
                bx = min(max(220, sx - 155), 1370)
                D.blit(canvas, lbl_box, bx, ly, alpha=sa * out_a)
                D.text(canvas, title, "oswald", 24, (246, 244, 238, 255), bx + 18, ly + 10, alpha=sa * out_a)
                D.text(canvas, sub, "mono", 15, ring_col, bx + 18, ly + 47, alpha=sa * out_a, tracking=0.04)

        # Bottom Alibi vs Physics comparison bar
        ba = AN.ease(t, 4.20, 0.28)
        if ba > 0.01:
            bar = D.rounded(1476, 108, 10, (22, 18, 24, 245), (229, 72, 77, 190), 2)
            D.blit(canvas, bar, 222, 792 + int((1 - ba) * 18), alpha=ba * out_a)
            D.text(canvas, "STATED ALIBI:  \"ARRIVED HOME IN BALLARD BY 8:30 PM\"", "inter-bold", 23,
                   (210, 214, 222, 245), 254, 810 + int((1 - ba) * 18), alpha=ba * out_a)
            D.text(canvas, "VERIFIED TRANSIT:  VEHICLE MOVING NORTHBOUND 18.4 MILES AWAY UNTIL 8:47 PM", "inter-bold", 23,
                   (255, 118, 124, 255), 254, 850 + int((1 - ba) * 18), alpha=ba * out_a)

        _draw_slate_tag(canvas, "PROPOSED MOTION 04", "LOCATION & TRAVEL WINDOW", t, total)
        return canvas

    return encode_clip(frame_fn, dur, cues, out_path)


# ============================================================================
# DEMO 05: Financial / Policy Money Trail
# ============================================================================

def build_financial_trail_demo(assets_dir: Path, out_path: Path) -> Path:
    dur = 6.5
    bg_path = assets_dir / "broll_04_courthouse_dawn.jpg"

    nodes = [
        ("OCT 02, 2024", "HARBOR LOGISTICS OPERATING ACCT", "WIRE AUTHORIZATION #4419", "$185,000", 0.75),
        ("OCT 09, 2024", "KEY-PERSON INDEMNITY RIDER", "BENEFICIARY AMENDED", "$300,000", 1.85),
        ("OCT 12, 2024", "CAYMAN HOLDING ESCROW LLC", "COMBINED EXPOSURE", "$485,000", 2.95),
    ]

    cues = [
        C.Cue(0.10, "paper-2", -2.0, "audit open"),
        C.Cue(0.75, "doc-1", -2.5, "node 1"),
        C.Cue(1.85, "doc-2", -2.5, "node 2"),
        C.Cue(2.95, "thump-deep-2", -2.0, "node 3 total"),
        C.Cue(4.15, "impact-tr-1", -1.5, "12 days before flag"),
    ]

    def frame_fn(t: float, total: float) -> Image.Image:
        canvas = Image.new("RGBA", (W, H), (10, 14, 13, 255))
        _draw_backdrop_photo(canvas, bg_path, t, total, dim=0.80, sat=0.38)
        out_a = 1.0 - AN.out_cubic(AN.prog(t, total - 0.38, 0.35))
        fin = AN.ease(t, 0.08, 0.32)

        # Forest & Brass forensic audit board
        board = D.rounded(1580, 790, 14, (12, 20, 18, 242), (217, 180, 91, 90), 2)
        D.blit(canvas, board, 170, 145, alpha=fin * out_a)

        D.text(canvas, "FORENSIC ACCOUNTING SUBPOENA  ·  EXHIBIT 22-C", "mono", 18,
               (217, 180, 91, 255), 226, 186, alpha=fin * out_a, tracking=0.08)
        D.text(canvas, "PRE-INCIDENT FINANCIAL TRAIL", "oswald", 56,
               (239, 243, 238, 255), 226, 224, alpha=fin * out_a, tracking=0.02)

        # Rolling cumulative dollar figure top-right
        amt_p = AN.out_cubic(AN.prog(t, 0.75, 2.55))
        amt_val = int(round(485000 * amt_p))
        D.text(canvas, f"${amt_val:,.0f}", "oswald", 64, (217, 180, 91, 255),
               1694, 188, alpha=fin * out_a, anchor="r")
        D.text(canvas, "TOTAL FLAGGED VALUE", "mono", 15, (142, 166, 156, 240),
               1694, 286, alpha=fin * out_a, anchor="r", tracking=0.07)

        D.rect(canvas, 226, 332, 1694, 334, (217, 180, 91, 55), alpha=fin * out_a)

        # 3 Connected Ledger Cards across the center
        card_w, card_h = 446, 340
        xs = [226, 737, 1248]
        cy = 378
        for i, (dt_s, title, sub, val, t0) in enumerate(nodes):
            na = AN.ease(t, t0, 0.30)
            if i > 0:
                # Connector arrow between previous card and current card
                cp = AN.ease(t, t0 - 0.18, 0.24)
                if cp > 0.01:
                    ax0 = xs[i - 1] + card_w + 8
                    ax1 = ax0 + int(49 * cp)
                    D.polyline(canvas, [(ax0, cy + card_h // 2), (ax1, cy + card_h // 2)],
                               (217, 180, 91, 235), width=5, alpha=out_a)
            if na > 0.01:
                oy = int((1.0 - na) * 24)
                is_last = i == 2
                fill = (20, 33, 29, 245) if not is_last else (34, 26, 20, 248)
                bdr = (217, 180, 91, 110) if not is_last else (224, 122, 95, 210)
                nc = D.rounded(card_w, card_h, 12, fill, bdr, 2)
                D.blit(canvas, nc, xs[i], cy + oy, alpha=na * out_a)
                D.text(canvas, dt_s, "mono", 17, (217, 180, 91, 245), xs[i] + 26, cy + oy + 24, alpha=na * out_a, tracking=0.06)
                wrapped = D.wrap(title, "oswald", 30, card_w - 52)
                ty = cy + oy + 64
                for ln in wrapped[:2]:
                    D.text(canvas, ln, "oswald", 30, (242, 245, 241, 255), xs[i] + 26, ty, alpha=na * out_a)
                    ty += 38
                D.text(canvas, sub, "mono", 15, (150, 172, 163, 235), xs[i] + 26, cy + oy + 168, alpha=na * out_a, tracking=0.04)
                D.rect(canvas, xs[i] + 26, cy + oy + 212, xs[i] + card_w - 26, cy + oy + 214, (255, 255, 255, 28), alpha=na * out_a)
                D.text(canvas, val, "oswald", 54,
                       (245, 242, 232, 255) if not is_last else (255, 168, 122, 255),
                       xs[i] + 26, cy + oy + 236, alpha=na * out_a)

        # Bottom Investigative Anomaly Callout
        fa = AN.ease(t, 4.15, 0.28)
        if fa > 0.01:
            fb = D.rounded(1468, 92, 10, (44, 22, 20, 245), (224, 122, 95, 210), 2)
            D.blit(canvas, fb, 226, 774 + int((1 - fa) * 16), alpha=fa * out_a)
            D.text(canvas, "AUDIT FINDING:  FINAL TRANSFER COMPLETED 48 HOURS BEFORE DANA WHITFIELD DISAPPEARED",
                   "oswald", 29, (255, 228, 214, 255), 960, 800 + int((1 - fa) * 16), alpha=fa * out_a, anchor="c", tracking=0.03)

        _draw_slate_tag(canvas, "PROPOSED MOTION 05", "FINANCIAL / POLICY MONEY TRAIL", t, total)
        return canvas

    return encode_clip(frame_fn, dur, cues, out_path)


def main() -> Path:
    assets_dir = REPO / "demos" / "test_run_assets"
    out_dir = REPO / "demos" / "motion_graphics" / "proposed_expansion"
    out_dir.mkdir(parents=True, exist_ok=True)

    builders = [
        ("00_style_variation_showcase.mp4", build_style_variation_demo),
        ("01_person_dossier_demo.mp4", build_person_dossier_demo),
        ("02_audio_transcript_911_demo.mp4", build_audio_transcript_demo),
        ("03_message_thread_demo.mp4", build_message_thread_demo),
        ("04_location_distance_demo.mp4", build_location_distance_demo),
        ("05_financial_trail_demo.mp4", build_financial_trail_demo),
    ]

    rendered: list[Path] = []
    for fname, fn in builders:
        target = out_dir / fname
        print(f"Rendering {fname}...")
        fn(assets_dir, target)
        print(f"  -> {target.name} ({target.stat().st_size / 1024:.0f} KB)")
        rendered.append(target)

    combined = out_dir / "proposed_new_motions_and_variations_demo.mp4"
    with tempfile.TemporaryDirectory(prefix="prop-concat-") as tmp:
        concat_txt = Path(tmp) / "concat.txt"
        concat_txt.write_text(
            "".join(f"file '{p.resolve().as_posix()}'\n" for p in rendered),
            encoding="utf-8",
        )
        ff = imageio_ffmpeg.get_ffmpeg_exe()
        subprocess.run([
            ff, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_txt),
            "-c", "copy", "-movflags", "+faststart",
            str(combined),
        ], check=True)
    print(f"\nMaster showcase reel ready: {combined} ({combined.stat().st_size / (1024 * 1024):.2f} MB)")
    return combined


if __name__ == "__main__":
    main()
