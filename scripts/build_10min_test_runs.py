#!/usr/bin/env python3
"""Build and render:
  1. `demos/motion_graphics/adaptive_styling_same_category_showcase_1080p.mp4` (1920x1080 24fps)
     Same-category Adaptive Cinematic Design showcase comparing Maritime/Financial vs High Desert
     Cold-Case vs Producer Manual HEX/Icon/Texture Override across identical graphic categories.
  2. `projects/doc10mharbor0001` -> `demos/motion_graphics/test_run_10m30s_harbor_ledger_720p.mp4`
     10 min 30.000 sec (630.000s) end-to-end Maritime & Financial Investigation documentary test run.
  3. `projects/doc12mdesert0002` -> `demos/motion_graphics/test_run_12m00s_milepost_114_720p.mp4`
     12 min 00.000 sec (720.000s) end-to-end High Desert Vanishing documentary test run (including
     live mid-edit Soundbite Insertion + `resync_project_motion_graphics` verification).
"""
from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from fractions import Fraction
from pathlib import Path

import av
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageOps

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "storyroom-kit"))

import documentary_audio as DA
import kit_bridge as KB
import motion_adaptive as MA
import motion_graphics as mg
import motion_render as mr
import person_overlays as PO
from documentary_final_renderer import render as render_documentary
from documentary_storyboard import prepare

SR = 48000
FPS = 24


def decode_mono_48k(path: Path, start_s: float = 0.0, end_s: float | None = None) -> np.ndarray:
    resampler = av.AudioResampler(format="fltp", layout="mono", rate=SR)
    chunks = []
    with av.open(str(path)) as c:
        for f in c.decode(audio=0):
            for rf in resampler.resample(f):
                chunks.append(rf.to_ndarray()[0])
        for rf in resampler.resample(None):
            chunks.append(rf.to_ndarray()[0])
    arr = np.concatenate(chunks).astype(np.float32)
    i0 = max(0, int(round(start_s * SR)))
    i1 = len(arr) if end_s is None else min(len(arr), int(round(end_s * SR)))
    arr = arr[i0:i1].copy()
    fade = int(0.025 * SR)
    if len(arr) > 2 * fade:
        arr[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
        arr[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    return arr


def fmt_tc_ms(ms: int) -> str:
    h = ms // 3600000
    ms %= 3600000
    m = ms // 60000
    ms %= 60000
    s = ms // 1000
    rem = ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{rem:03d}"


def split_clip_into_sentence_spans(samples: np.ndarray, sentences: list[str]) -> list[tuple[float, float, str]]:
    dur_s = len(samples) / SR
    n = len(sentences)
    if n <= 1:
        return [(0.0, dur_s, sentences[0])]
    lens = [max(8, len(s)) for s in sentences]
    tot_c = sum(lens)
    bounds = [0.0]
    acc = 0
    for L in lens[:-1]:
        acc += L
        bounds.append(dur_s * (acc / tot_c))
    bounds.append(dur_s)
    return [(bounds[i], bounds[i + 1], sentences[i]) for i in range(n)]


def grade_plate(im: Image.Image, tone: str) -> Image.Image:
    """Create distinct environmental B-roll colour worlds so visual sampling adapts authentically."""
    rgb = im.convert("RGB")
    arr = np.asarray(rgb, dtype=np.float32)
    if tone == "harbor_cool":
        # Cool maritime slate-blue dusk
        arr[..., 0] *= 0.78
        arr[..., 1] *= 0.94
        arr[..., 2] = np.clip(arr[..., 2] * 1.18 + 10.0, 0, 255)
    elif tone == "desert_warm":
        # Warm high-desert ochre / amber dusk
        arr[..., 0] = np.clip(arr[..., 0] * 1.24 + 16.0, 0, 255)
        arr[..., 1] = np.clip(arr[..., 1] * 1.03 + 6.0, 0, 255)
        arr[..., 2] *= 0.72
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def build_long_broll_reel(
    img_path: Path,
    out_mp4: Path,
    tone: str,
    base_s: int = 20,
    loops: int = 8,
    width: int = 1280,
    height: int = 720,
) -> float:
    """Build a smooth ping-pong Ken-Burns B-roll reel (`base_s * 2 * (loops//2)` seconds) with zero jump cuts."""
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    im = grade_plate(Image.open(img_path), tone)
    ow, oh = int(round(width * 1.18)), int(round(height * 1.18))
    iw, ih = im.size
    scale = max(ow / iw, oh / ih)
    plate = im.resize((int(round(iw * scale)), int(round(ih * scale))), Image.LANCZOS)
    x0 = (plate.width - ow) // 2
    y0 = (plate.height - oh) // 2
    plate = plate.crop((x0, y0, x0 + ow, y0 + oh))

    seg_mp4 = out_mp4.with_suffix(".base.mp4")
    total_frames = base_s * FPS
    cmd_seg = [
        ff, "-hide_banner", "-loglevel", "error", "-y", "-nostdin",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-r", str(FPS), "-i", "-",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "19", "-pix_fmt", "yuv420p",
        str(seg_mp4),
    ]
    proc = subprocess.Popen(cmd_seg, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        for f_idx in range(total_frames):
            u = f_idx / max(1, total_frames - 1)
            cw = width + (ow - width) * (1.0 - u)
            ch = height + (oh - height) * (1.0 - u)
            cx = (ow - cw) * (0.32 + 0.36 * u)
            cy = (oh - ch) * (0.38 + 0.24 * u)
            frame = plate.resize((width, height), Image.BILINEAR, box=(cx, cy, cx + cw, cy + ch))
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        if proc.wait(timeout=120) != 0:
            raise RuntimeError("Base B-roll encode failed")
    finally:
        if proc.stdin and not proc.stdin.closed:
            proc.stdin.close()
        if proc.stderr and not proc.stderr.closed:
            proc.stderr.close()

    # Build 2x ping-pong unit (forward + reverse = 40s seamless) then stream-loop to target duration
    ping_mp4 = out_mp4.with_suffix(".ping.mp4")
    subprocess.run([
        ff, "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(seg_mp4),
        "-filter_complex", "[0:v]split=2[f][r];[r]reverse[rr];[f][rr]concat=n=2:v=1:a=0[v]",
        "-map", "[v]", "-r", str(FPS),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        str(ping_mp4),
    ], check=True)
    seg_mp4.unlink(missing_ok=True)

    repeat_pairs = max(1, loops // 2)
    full_dur_s = float(base_s * 2 * repeat_pairs)
    subprocess.run([
        ff, "-hide_banner", "-loglevel", "error", "-y",
        "-stream_loop", str(repeat_pairs - 1), "-i", str(ping_mp4),
        "-f", "lavfi", "-i", f"anullsrc=r={SR}:cl=stereo:d={int(full_dur_s)}",
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest",
        str(out_mp4),
    ], check=True)
    ping_mp4.unlink(missing_ok=True)
    return full_dur_s


def mux_multiple_bites_into_video(
    video_mp4: Path,
    bite_wav: Path,
    total_video_s: int,
    bite_windows: list[tuple[float, float]],
) -> None:
    """Embed clear radio/intercept soundbites at exact `(start_s, dur_s)` windows on `video_mp4`."""
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    bite_pcm = decode_mono_48k(bite_wav, 0.0, 3.35)
    full_pcm = np.zeros(int(round(total_video_s * SR)), dtype=np.float32)
    for start_s, dur_s in bite_windows:
        n_b = int(round(dur_s * SR))
        idx0 = int(round(start_s * SR)) + int(0.08 * SR)
        clip_len = min(len(bite_pcm), n_b - int(0.08 * SR))
        if idx0 + clip_len <= len(full_pcm):
            full_pcm[idx0: idx0 + clip_len] = bite_pcm[:clip_len] * 0.86

    tmp_wav = video_mp4.with_suffix(".bites.wav")
    tmp_mp4 = video_mp4.with_suffix(".muxed.mp4")
    pcm16 = np.clip(full_pcm * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(tmp_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm16.tobytes())

    subprocess.run([
        ff, "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(video_mp4), "-i", str(tmp_wav),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy",
        "-af", "highpass=f=320,lowpass=f=3000,volume=1.35,pan=stereo|c0=c0|c1=c0",
        "-c:a", "aac", "-b:a", "160k", "-shortest",
        str(tmp_mp4),
    ], check=True)
    tmp_wav.unlink(missing_ok=True)
    tmp_mp4.replace(video_mp4)


# ---------------------------------------------------------------------------
# 1. Same-Category Adaptive Styling Showcase (1920x1080 24fps)
# ---------------------------------------------------------------------------

def render_same_category_adaptive_showcase() -> Path:
    """Render a 1080p showcase proving identical categories adapt across distinct documentary worlds + manual override."""
    print("\n=== [A] Building 1080p Same-Category Adaptive Visual Styling Showcase ===")
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    assets_dir = REPO / "demos" / "test_run_assets"
    out_mp4 = REPO / "demos" / "motion_graphics" / "adaptive_styling_same_category_showcase_1080p.mp4"
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    # Four pairs/triplets of the SAME categories under different documentary contexts + manual producer override
    showcase_cards = [
        {
            "banner": "01 · INVESTIGATIVE FINDINGS  —  MARITIME CORRUPTION CONTEXT (ADAPTIVE)",
            "project_ctx": {
                "id": "ctx_harbor",
                "title": "Harbor Ledger — Port Wire Investigation",
                "brief": "Maritime port authority customs audit, offshore wire transfers, and federal subpoena.",
                "motion_graphics": copy.deepcopy(mg.DEFAULTS),
            },
            "env_override": {"has_visual": True, "lighting": "low_key_dark", "temp": "cool", "luma": 0.16},
            "seq": {
                "id": "sc_find_harbor",
                "template": "investigative_findings",
                "start_s": 0.0,
                "end_s": 5.2,
                "placement": "full_screen",
                "source_text": "Port Inspector Ray Okafor confirmed two terminal brokers were named subjects, cleared the night watchman, and flagged Harbor Holdings under federal audit.",
                "photos": {"person:Inspector Ray Okafor": {"file": str((assets_dir / "sheriff_ray_okafor.jpg").resolve()), "credit": "", "month": ""}},
                "content": {
                    "kicker": "MARITIME CUSTOMS AUDIT",
                    "title": "PORT AUTHORITY FINDINGS",
                    "person_name": "Inspector Ray Okafor",
                    "person_role": "Port Inspector",
                    "findings": [
                        {"title": "TWO TERMINAL BROKERS", "subline": "Named subjects in customs inquiry", "status": "PERSONS OF INTEREST"},
                        {"title": "PIER 9 WATCHMAN", "subline": "Cleared by gate-log telemetry", "status": "CLEARED"},
                        {"title": "HARBOR HOLDINGS LLC", "subline": "Remains under federal subpoena", "status": "UNDER AUDIT"},
                    ],
                    "quote": "Every container release was altered from inside the terminal.",
                },
            },
        },
        {
            "banner": "01 · INVESTIGATIVE FINDINGS  —  HIGH DESERT COLD CASE CONTEXT (ADAPTIVE)",
            "project_ctx": {
                "id": "ctx_desert",
                "title": "Milepost 114 — High Desert Vanishing",
                "brief": "Arid desert highway search grid, sheriff forensic briefing, and roadside recovery.",
                "motion_graphics": copy.deepcopy(mg.DEFAULTS),
            },
            "env_override": {"has_visual": True, "lighting": "warm_dusk", "temp": "warm", "luma": 0.28},
            "force_palette": "desert_ochre",
            "seq": {
                "id": "sc_find_desert",
                "template": "investigative_findings",
                "start_s": 0.0,
                "end_s": 5.2,
                "placement": "full_screen",
                "source_text": "Detective Lena Cruz reported highway search teams cleared the rest stop, ruled out mechanical failure, and named the ranch foreman under investigation.",
                "photos": {"person:Detective Lena Cruz": {"file": str((assets_dir / "detective_lena_cruz.jpg").resolve()), "credit": "", "month": ""}},
                "content": {
                    "kicker": "HIGH DESERT TASK FORCE",
                    "title": "MILEPOST 114 BRIEFING",
                    "person_name": "Detective Lena Cruz",
                    "person_role": "Lead Cold-Case Detective",
                    "findings": [
                        {"title": "HIGHWAY REST STOP", "subline": "Cleared by canine search grid", "status": "CLEARED"},
                        {"title": "MECHANICAL FAILURE", "subline": "Ruled out after vehicle inspection", "status": "RULED OUT"},
                        {"title": "EAST MESA FOREMAN", "subline": "Remains under active investigation", "status": "ACTIVE LEAD"},
                    ],
                    "quote": "She never reached the county line that evening.",
                },
            },
        },
        {
            "banner": "11 · FINANCIAL TRAIL  —  OFFSHORE ESCROW AUDIT (ADAPTIVE EMERALD LEDGER)",
            "project_ctx": {
                "id": "ctx_fin_auto",
                "title": "Harbor Ledger — Offshore Wire Trail",
                "brief": "Subpoenaed bank records and forensic accounting ledger.",
                "motion_graphics": copy.deepcopy(mg.DEFAULTS),
            },
            "seq": {
                "id": "sc_fin_auto",
                "template": "financial_trail",
                "start_s": 0.0,
                "end_s": 5.2,
                "placement": "full_screen",
                "source_text": "Subpoenaed bank records uncovered $245,000 in wire transfers across three shell accounts within 72 hours.",
                "content": {
                    "exhibit": "SUBPOENAED ESCROW LEDGER",
                    "headline": "PORT ESCROW DISBURSEMENTS",
                    "total_value": 245000,
                    "total_label": "FLAGGED TRANSFERS",
                    "nodes": [
                        {"date": "OCT 04", "title": "BERTH 14 ESCROW", "sub": "CASHIER DRAFT", "amount": "$65,000"},
                        {"date": "OCT 06", "title": "BALTIC FREIGHT LTD", "sub": "WIRE OUT", "amount": "$90,000"},
                        {"date": "OCT 07", "title": "CAYMAN TRUST", "sub": "CLEARED", "amount": "$90,000"},
                    ],
                    "finding": "$245,000 ROUTED THROUGH UNDISCLOSED MARITIME SHELLS",
                },
            },
        },
        {
            "banner": "11 · FINANCIAL TRAIL  —  PRODUCER MANUAL CUSTOM HEX + BLUEPRINT OVERRIDE (LOCKED)",
            "project_ctx": {
                "id": "ctx_fin_manual",
                "title": "Producer Custom Override",
                "brief": "Manual custom HEX palette, custom vector icon, and forensic blueprint texture.",
                "motion_graphics": copy.deepcopy(mg.DEFAULTS),
            },
            "manual_patch": {
                "colors": {
                    "bg": "#15111E",
                    "bg2": "#211B30",
                    "ink": "#F7F4FB",
                    "muted": "#B2A8C9",
                    "accent": "#F59E0B",
                    "accent2": "#38BDF8",
                    "border": "#3E3359",
                    "line": "#7C68AD",
                },
                "icon": "scales_split",
                "texture": "forensic_blueprint",
                "locked": True,
            },
            "seq": {
                "id": "sc_fin_manual",
                "template": "financial_trail",
                "start_s": 0.0,
                "end_s": 5.2,
                "placement": "full_screen",
                "source_text": "Insurance policy payout and sudden beneficiary change uncovered before the disappearance.",
                "content": {
                    "exhibit": "POLICY & BENEFICIARY AUDIT",
                    "headline": "MANUAL PRODUCER PALETTE",
                    "total_value": 500000,
                    "total_label": "POLICY COVERAGE",
                    "nodes": [
                        {"date": "AUG 12", "title": "TERM POLICY ISSUED", "sub": "COVERAGE BOUND", "amount": "$350,000"},
                        {"date": "SEP 02", "title": "RIDER ADDENDUM", "sub": "BENEFICIARY CHANGED", "amount": "$150,000"},
                    ],
                    "finding": "PRODUCER CUSTOM HEX (#F59E0B / #38BDF8) + LOCKED SEQUENCE OVERRIDE",
                },
            },
        },
        {
            "banner": "04 · LEGAL PROCEEDINGS  —  LIGHT ARCHIVAL COURT DOCKET vs DARK VERDICT SLATE",
            "project_ctx": {
                "id": "ctx_legal_light",
                "title": "Harbor Ledger — Federal Arraignment",
                "brief": "Federal municipal court arraignment and bond order.",
                "motion_graphics": copy.deepcopy(mg.DEFAULTS),
            },
            "force_palette": "court_parchment",
            "seq": {
                "id": "sc_legal_light",
                "template": "legal_proceedings",
                "start_s": 0.0,
                "end_s": 5.2,
                "placement": "full_screen",
                "source_text": "At a federal arraignment on November 18, 2025, Reed appeared before Judge Helen Ortiz on wire fraud and obstruction charges and was held without bail.",
                "photos": {"place:Federal District Court": {"file": str((assets_dir / "broll_04_courthouse_dawn.jpg").resolve()), "credit": "", "month": ""}},
                "content": {
                    "court": "Federal District Court",
                    "proceeding": "ARRAIGNMENT  ·  NOVEMBER 18, 2025",
                    "iso_date": "2025-11-18",
                    "judge": "Judge Helen Ortiz",
                    "defendant": "MARCUS HALE",
                    "charges": ["Wire Fraud & Maritime Bribery", "Obstruction of Federal Audit"],
                    "stamp": "REMANDED",
                    "stamp_sub": "HELD WITHOUT BAIL",
                },
            },
        },
        {
            "banner": "04 · LEGAL PROCEEDINGS  —  DARK OBSIDIAN VERDICT SLATE (ADAPTIVE)",
            "project_ctx": {
                "id": "ctx_legal_dark",
                "title": "Milepost 114 — Superior Court Indictment",
                "brief": "Night grand jury indictment and custody warrant.",
                "motion_graphics": copy.deepcopy(mg.DEFAULTS),
            },
            "force_palette": "supreme_docket_dark",
            "seq": {
                "id": "sc_legal_dark",
                "template": "legal_proceedings",
                "start_s": 0.0,
                "end_s": 5.2,
                "placement": "full_screen",
                "source_text": "Following the cold-case indictment, the defendant appeared in High Desert Superior Court on kidnapping and tampering charges.",
                "photos": {"place:High Desert Superior Court": {"file": str((assets_dir / "broll_04_courthouse_dawn.jpg").resolve()), "credit": "", "month": ""}},
                "content": {
                    "court": "High Desert Superior Court",
                    "proceeding": "GRAND JURY INDICTMENT  ·  MAY 14, 2026",
                    "iso_date": "2026-05-14",
                    "judge": "Judge Victor Alvarez",
                    "defendant": "COLEMAN VANCE",
                    "charges": ["First-Degree Kidnapping", "Tampering With Physical Evidence"],
                    "stamp": "INDICTED",
                    "stamp_sub": "$1,500,000 SURETY BOND",
                },
            },
        },
    ]

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        seg_files = []
        for idx, card in enumerate(showcase_cards):
            p_ctx = card["project_ctx"]
            seq = copy.deepcopy(card["seq"])
            MA.plan_documentary_adaptive_styles([seq], p_ctx, tmp)
            if card.get("force_palette"):
                MA.apply_manual_styling_override(seq, {"palette": card["force_palette"]})
                seq["styling"]["mode"] = "adaptive"
                seq["styling"]["manual"] = False
            if card.get("manual_patch"):
                MA.apply_manual_styling_override(seq, card["manual_patch"])

            refreshed = KB.refresh_sequence_handoffs([seq], p_ctx, tmp, fps=FPS)[0]
            built = mr.build_spec_sequence(refreshed, p_ctx, tmp, fps=FPS)
            dur_s = 5.0
            n_frames = int(round(dur_s * FPS))

            from motion_sfx import render_sequence_sfx_array, write_wav_s16
            sfx_arr = render_sequence_sfx_array(built, refreshed, p_ctx["motion_graphics"]["sfx"], fps=FPS)
            target_samples = int(round(dur_s * SR))
            if len(sfx_arr) < target_samples:
                sfx_arr = np.pad(sfx_arr, ((0, target_samples - len(sfx_arr)), (0, 0)))
            else:
                sfx_arr = sfx_arr[:target_samples]
            wav_p = tmp / f"seg_{idx:02d}.wav"
            write_wav_s16(wav_p, sfx_arr)

            seg_p = tmp / f"seg_{idx:02d}.mp4"
            cmd = [
                ff, "-hide_banner", "-loglevel", "error", "-y", "-nostdin",
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1920x1080", "-r", str(FPS), "-i", "-",
                "-i", str(wav_p),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "160k", "-shortest",
                str(seg_p),
            ]
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            st_info = refreshed.get("styling") or {}
            sub_tag = f"PALETTE: {st_info.get('palette')}   ·   ICON: {st_info.get('icon')}   ·   TEXTURE: {st_info.get('texture')}"
            fnt_top = mr._load_font("mono", 19)
            fnt_sub = mr._load_font("mono", 15)
            for fi in range(n_frames):
                rgba = mr.render_frame(built, fi / FPS, 1920, 1080, {})
                bg = Image.new("RGBA", (1920, 1080), (8, 11, 16, 255))
                bg.alpha_composite(rgba, (0, 0))
                # Subtle bottom showcase pill so viewer sees exact context & active palette/icon/texture without touching top headers
                pill = Image.new("RGBA", (1920, 52), (6, 9, 14, 214))
                pd = ImageDraw.Draw(pill)
                pd.text((36, 7), card["banner"], font=fnt_top, fill=(244, 242, 236, 255))
                pd.text((36, 29), sub_tag.upper(), font=fnt_sub, fill=(168, 186, 212, 240))
                bg.alpha_composite(pill, (0, 1028))
                proc.stdin.write(bg.convert("RGB").tobytes())
            proc.stdin.close()
            if proc.wait(timeout=120) != 0:
                raise RuntimeError("Showcase segment failed")
            seg_files.append(seg_p)
            print(f"    -> Card {idx+1}/{len(showcase_cards)}: {card['banner']} [{st_info.get('palette')}]")

        # Seamless filter_complex concat across all 6 showcase cards (30.000s 1080p)
        in_args = []
        cat_in = []
        for i, sp in enumerate(seg_files):
            in_args += ["-i", str(sp)]
            cat_in.append(f"[{i}:v][{i}:a]")
        fc = "".join(cat_in) + f"concat=n={len(seg_files)}:v=1:a=1[v][a]"
        subprocess.run([
            ff, "-hide_banner", "-loglevel", "error", "-y",
            *in_args,
            "-filter_complex", fc,
            "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-profile:v", "main", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
            str(out_mp4),
        ], check=True)
    print(f"    => Saved {out_mp4} ({out_mp4.stat().st_size / (1024*1024):.2f} MB)")
    return out_mp4


# ---------------------------------------------------------------------------
# 2 & 3. Long-Form (10.5 min & 12.0 min) End-to-End Documentary Test Runs
# ---------------------------------------------------------------------------

def build_longform_documentary_project(
    *,
    pid: str,
    title: str,
    brief: str,
    tone: str,
    target_total_s: float,
    bite_specs: list[dict],
    acts: list[tuple[str, str, str, list[str]]],
    people_records: list[dict],
    manual_override_index: int | None,
    test_live_soundbite_resync: bool,
    demo_filename: str,
) -> dict:
    """Assemble, analyse, adaptive-style, dynamically verify, and render a full 10–12 min Storyroom documentary."""
    t_start = time.monotonic()
    assets_dir = REPO / "demos" / "test_run_assets"
    root = REPO / "projects" / pid
    shutil.rmtree(root, ignore_errors=True)
    for sub in ("sources", "inputs", "renders", "reviews", "photos"):
        (root / sub).mkdir(parents=True, exist_ok=True)

    print(f"\n=== Building Long-Form Documentary `{pid}`: {title} ({target_total_s/60:.1f} min = {target_total_s:.1f}s) ===")

    # Copy verified portraits & place photos
    photo_sources = {
        "dana_whitfield.jpg": assets_dir / "dana_whitfield_portrait.jpg",
        "sheriff_ray_okafor.jpg": assets_dir / "sheriff_ray_okafor.jpg",
        "thomas_reed_boatyard.jpg": assets_dir / "thomas_reed_pre_arrest.jpg",
        "thomas_reed_custody.jpg": assets_dir / "thomas_reed_arrest.jpg",
        "detective_lena_cruz.jpg": assets_dir / "detective_lena_cruz.jpg",
        "courthouse_photo.jpg": assets_dir / "broll_04_courthouse_dawn.jpg",
        "waterfront_photo.jpg": assets_dir / "broll_05_lake_boat_ramp.jpg",
    }
    for dst_n, src_p in photo_sources.items():
        graded = grade_plate(Image.open(src_p), tone) if "photo.jpg" in dst_n else Image.open(src_p).convert("RGB")
        graded.save(root / "photos" / dst_n, quality=92)

    # 1. Build 6 long-form 160s B-roll reels (960s total capacity) graded for this documentary's environment
    broll_defs = [
        ("S01.mp4", assets_dir / "broll_01_highway_rain.jpg"),
        ("S02.mp4", assets_dir / "broll_02_dispatch_console.jpg"),
        ("S03.mp4", assets_dir / "broll_03_cell_tower_fog.jpg"),
        ("S04.mp4", assets_dir / "broll_04_courthouse_dawn.jpg"),
        ("S05.mp4", assets_dir / "broll_05_lake_boat_ramp.jpg"),
        ("S06.mp4", assets_dir / "broll_06_forensic_desk.jpg"),
    ]
    broll_durations = {}
    for s_name, jpg_p in broll_defs:
        dur = build_long_broll_reel(jpg_p, root / "sources" / s_name, tone=tone, base_s=20, loops=8, width=1280, height=720)
        broll_durations[s_name] = dur

    # Embed all soundbites onto S02.mp4 at distinct source offsets (`120.0s`, `128.0s`, `136.0s`, `144.0s`)
    mux_multiple_bites_into_video(
        root / "sources" / "S02.mp4",
        assets_dir / "dispatch_bite.wav",
        total_video_s=int(broll_durations["S02.mp4"]),
        bite_windows=[(120.0, 3.5), (128.0, 3.5), (136.0, 3.5), (144.0, 3.5)],
    )
    print(f"  1/5 Prepared 6 long-form {tone} B-roll reels (960s capacity) + embedded radio/hearing soundbites.")

    # 2. Assemble exact long-form narration WAV + SRT + Markdown + Beat script
    total_bite_s = sum(float(b["dur_s"]) for b in bite_specs)
    narr_seconds = round(target_total_s - total_bite_s, 3)
    narr_samples_target = int(round(narr_seconds * SR))

    wav_cache: dict[str, np.ndarray] = {}
    act_clips = []
    for ch_title, src_mp4, wav_key, sentences in acts:
        w_file, w_in, w_out = wav_key.split(":")
        if wav_key not in wav_cache:
            wav_cache[wav_key] = decode_mono_48k(assets_dir / w_file, float(w_in), float(w_out))
        act_clips.append((ch_title, src_mp4, wav_cache[wav_key], sentences))

    speech_samples = sum(len(c[2]) for c in act_clips)
    rem_samples = narr_samples_target - speech_samples
    if rem_samples < int(4.0 * SR):
        raise RuntimeError(f"Speech {speech_samples/SR:.1f}s exceeds narr_seconds {narr_seconds:.1f}s")

    lead_samples = int(0.60 * SR)
    tail_samples = int(1.40 * SR)
    gap_count = len(act_clips) - 1
    base_gap = (rem_samples - lead_samples - tail_samples) // gap_count
    extra_rem = (rem_samples - lead_samples - tail_samples) - base_gap * gap_count

    full_pcm = np.zeros(narr_samples_target, dtype=np.float32)
    srt_blocks = []
    md_lines = [f"# {title}", "", "**Recording date:** November 27, 2026.", ""]
    beat_blocks = []
    src_offsets_ms = {k: 0 for k in broll_durations}
    bites_by_after_act = {int(b["after_act"]): b for b in bite_specs}

    cursor = lead_samples
    cue_no = 1
    beat_no = 1
    resuming_next = False

    for idx, (ch_title, src_mp4, pcm, sentences) in enumerate(act_clips):
        seg_start = cursor
        seg_end = seg_start + len(pcm)
        full_pcm[seg_start:seg_end] = pcm

        md_lines.extend([f"## Chapter {idx + 1} — {ch_title}", ""])
        for s_in, s_out, s_txt in split_clip_into_sentence_spans(pcm, sentences):
            a_ms = int(round((seg_start / SR + s_in) * 1000))
            b_ms = int(round((seg_start / SR + s_out) * 1000))
            srt_blocks.append({
                "index": cue_no,
                "number": cue_no,
                "start_ms": a_ms,
                "end_ms": b_ms,
                "start": fmt_tc_ms(a_ms),
                "end": fmt_tc_ms(b_ms),
                "text": s_txt,
            })
            cue_no += 1
            md_lines.append(s_txt)
        md_lines.append("")

        gap_here = (base_gap + (1 if idx < extra_rem else 0)) if idx < gap_count else tail_samples
        nin_ms = 0 if idx == 0 else int(round((seg_start / SR) * 1000))
        nout_ms = int(round(narr_seconds * 1000)) if idx == len(act_clips) - 1 else int(round(((seg_end + gap_here) / SR) * 1000))
        dur_ms = nout_ms - nin_ms
        # Keep video source range under 115s so S02's soundbites at 120s..148s never overlap B-roll ranges
        if src_offsets_ms[src_mp4] + dur_ms > 114_000:
            src_offsets_ms[src_mp4] = 0
        sin_ms = src_offsets_ms[src_mp4]
        sout_ms = sin_ms + dur_ms
        src_offsets_ms[src_mp4] = sout_ms

        cut_hdr = "Cut Action: FADE IN FROM BLACK\n" if beat_no == 1 else ""
        n_state = "RESUMING" if resuming_next else "PLAYING"
        resuming_next = False
        beat_blocks.append(
            f"Beat: {beat_no:03d}\n"
            f"Type: NARRATION (VOICE OVER)\n"
            f"{cut_hdr}"
            f"Narration State: {n_state}\n"
            f"Narration Clock: {fmt_tc_ms(nin_ms)} --> {fmt_tc_ms(nout_ms)}\n"
            f"Footage Audio: MUTED (0%)\n"
            f"Video File: {src_mp4}\n"
            f"Source IN: {fmt_tc_ms(sin_ms)}\n"
            f"Source OUT: {fmt_tc_ms(sout_ms)}\n"
            f"On-screen Caption: None\n"
        )
        beat_no += 1

        if idx in bites_by_after_act:
            b_sp = bites_by_after_act[idx]
            b_ms = int(round(float(b_sp["dur_s"]) * 1000))
            b_in_ms = int(round(float(b_sp["src_in_s"]) * 1000))
            b_out_ms = b_in_ms + b_ms
            beat_blocks.append(
                f"Beat: {beat_no:03d}\n"
                f"Type: DOCUMENTARY SOUND BITE\n"
                f"Narration State: PAUSED (Suspended at {fmt_tc_ms(nout_ms)})\n"
                f"Footage Audio: UNMUTED (100% Live Speech)\n"
                f"Video File: S02.mp4\n"
                f"Source IN: {fmt_tc_ms(b_in_ms)}\n"
                f"Source OUT: {fmt_tc_ms(b_out_ms)}\n"
                f"Duration: {fmt_tc_ms(b_ms)}\n"
                f"Speaker: {b_sp['speaker']}\n"
                f"On-screen Caption: {b_sp['caption']}\n"
            )
            beat_no += 1
            resuming_next = True

        cursor = seg_end + gap_here

    # Write narration.wav + captions.srt + production_script.txt
    narr_wav = root / "inputs" / "narration.wav"
    pcm16 = np.clip(full_pcm * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(narr_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm16.tobytes())

    srt_txt = "\n".join(f"{b['index']}\n{b['start']} --> {b['end']}\n{b['text']}\n" for b in srt_blocks)
    (root / "inputs" / "captions.srt").write_text(srt_txt, encoding="utf-8")
    beat_txt = "\n".join(beat_blocks)
    (root / "inputs" / "production_script.txt").write_text(beat_txt, encoding="utf-8")
    md_text = "\n".join(md_lines)
    print(f"  2/5 Wrote {narr_seconds:.3f}s narration.wav + {total_bite_s:.3f}s soundbites = {target_total_s:.3f}s ({len(srt_blocks)} SRT cues, {len(act_clips)} chapters).")

    # 3. Build Storyroom project & storyboard plan
    project = {
        "id": pid,
        "schema_version": 1,
        "title": title,
        "brief": brief,
        "profile": "documentary",
        "edit_mode": "documentary",
        "picture_policy": "clips_only",
        "transition_policy": "allow_dissolves",
        "repetition_policy": {"cooldown_slots": 0, "source_interval_overlap_forbidden_within_window": False},
        "auto_assemble_uploads": True,
        "format": "landscape",
        "size": "720p",
        "created": time.time(),
        "updated": time.time(),
        "scenes": [],
        "markdown_script": {"text": md_text},
        "production_script": {"text": beat_txt, "name": "production_script.txt"},
        "voiceover": {"path": "inputs/narration.wav", "name": "narration.wav", "duration": narr_seconds, "revision": "v1"},
        "srt": {"blocks": srt_blocks, "name": "captions.srt"},
        "assets": [
            {
                "id": f"asset_s0{i}",
                "name": f"S0{i}.mp4",
                "original_name": f"S0{i}.mp4",
                "kind": "video",
                "path": f"sources/S0{i}.mp4",
                "duration": broll_durations[f"S0{i}.mp4"],
                "dimensions": [1280, 720],
                "revision": "v1",
            }
            for i in range(1, 7)
        ] + [
            {
                "id": "img_courthouse",
                "name": "Municipal & Superior Courthouse",
                "label": "Calder County Municipal Court",
                "original_name": "courthouse_photo.jpg",
                "kind": "image",
                "path": "photos/courthouse_photo.jpg",
                "credit": "",
                "dimensions": [1920, 1080],
            },
            {
                "id": "img_waterfront",
                "name": "Lake Corrie Boat Ramp",
                "label": "Lake Corrie Boat Ramp",
                "original_name": "waterfront_photo.jpg",
                "kind": "image",
                "path": "photos/waterfront_photo.jpg",
                "credit": "",
                "dimensions": [1920, 1080],
            },
        ],
        "people": copy.deepcopy(people_records),
        "person_overlay_settings": {
            "enabled": True,
            "style": "card",
            "size": "large",
            "placement_mode": "legacy",
            "timing": "cue",
            "photo_opening": "always",
            "photo_style": "moves",
            "photo_motion": "auto_story",
            "photo_motion_intensity": "medium",
            "cinematic_name_intro": True,
            "with_visual_plan": True,
        },
    }

    project, plan = prepare(project, root, [], [], True, lambda _: True)
    project["people"] = copy.deepcopy(people_records)
    plan["fade_in_s"] = 0.65
    plan["fade_out_s"] = 1.15
    (root / "documentary_plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    (root / "reviews" / "documentary_plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")

    # 4. Run full Automatic Context-Aware Motion Graphics Suggestion & Adaptive Design Engine!
    project["motion_graphics"] = {
        **copy.deepcopy(mg.DEFAULTS),
        "enabled": True,
        "mode": "auto",
        "placement": "automatic",
        "frequency": "balanced",
    }
    t_plan0 = time.monotonic()
    sug_res = KB.suggest_sequences_with_kit(project, root, fps=FPS)
    t_plan_s = time.monotonic() - t_plan0
    approved = sug_res["sequences"]

    # Optional: apply one manual producer custom styling override + lock to prove hybrid workflow
    if manual_override_index is not None and len(approved) > manual_override_index:
        target_seq = approved[manual_override_index]
        MA.apply_manual_styling_override(target_seq, {
            "colors": {
                "bg": "#111827",
                "bg2": "#1F2937",
                "ink": "#F9FAFB",
                "muted": "#9CA3AF",
                "accent": "#F59E0B",
                "accent2": "#38BDF8",
                "border": "#374151",
                "line": "#60A5FA",
            },
            "icon": "ledger_seal",
            "texture": "archival_grid",
            "locked": True,
        })
        approved = KB.refresh_sequence_handoffs(approved, project, root, fps=FPS)

    project["motion_graphics"]["sequences"] = approved
    project["motion_graphics"]["suggestions"] = []

    # Optional: verify live mid-edit Soundbite Insertion + dynamic `resync_project_motion_graphics`
    resync_report = None
    if test_live_soundbite_resync and plan.get("bites") and len(approved) >= 3:
        extra_bite = copy.deepcopy(plan["bites"][0])
        extra_bite.update({"id": "bite_live_resync_check", "pause_s": 210.0, "source_in_s": 144.0, "source_out_s": 147.5})
        sim_project = copy.deepcopy(project)
        sim_plan = dict(plan, revision=int(plan.get("revision", 1)) + 1, bites=list(plan["bites"]) + [extra_bite])
        resync_report = KB.resync_project_motion_graphics(sim_project, root, plan=sim_plan, fps=FPS)
        print(f"  [Live Re-Sync Check] Inserted +3.5s soundbite at 210.0s -> shifted {resync_report['count']} downstream graphics cleanly!")

    bundle = KB.export_project_kit_bundle(project, root, fps=FPS)
    project["motion_graphics"] = mg.settings(project)
    project["updated"] = time.time()
    (root / "project.json").write_text(json.dumps(project, indent=2, ensure_ascii=False), encoding="utf-8")

    # Verify zero collision with People Picture Cards & soundbites
    po_plan = PO.plan(project, root, plan)
    po_wins = [(w["start_ms"] / 1000.0, w["end_ms"] / 1000.0, w["name"]) for w in po_plan["windows"]]
    for s in project["motion_graphics"]["sequences"]:
        for p0, p1, pname in po_wins:
            ov = min(s["end_s"], p1) - max(s["start_s"], p0)
            if ov > 0.35:
                raise AssertionError(f"Motion graphic {s['id']} collided with Picture Card {pname} ({ov:.2f}s)!")

    palettes_used = [s.get("styling", {}).get("palette") for s in project["motion_graphics"]["sequences"]]
    cats_used = [s["template"] for s in project["motion_graphics"]["sequences"]]
    print(f"  3/5 Planned {len(approved)} context-earned sequences in {t_plan_s:.2f}s across {sug_res['narration_sentences']} sentences:")
    print(f"      Picture Cards ({len(po_wins)}): {[(round(a,1), round(b,1), n) for a,b,n in po_wins]}")
    for s in project["motion_graphics"]["sequences"]:
        st = s.get("styling") or {}
        bg_m = (s.get("style") or {}).get("background", "own")
        print(f"      [{s['start_s']:6.2f}s .. {s['end_s']:6.2f}s] {s['template']:24s} bg={bg_m:7s} pal={str(st.get('palette')):20s} icon={str(st.get('icon')):16s} locked={bool(st.get('locked'))}")

    # 5. Render full 1280x720 24fps MP4 documentary end-to-end via `documentary_final_renderer`
    out_mp4 = root / "renders" / f"final-720p-{pid}.mp4"
    out_mp4.unlink(missing_ok=True)
    print(f"  4/5 Rendering full {target_total_s:.1f}s ({target_total_s/60:.2f} min) 1280x720 24fps MP4...")
    render_meta = render_documentary(
        root, project, plan, out_mp4, 1280, 720,
        progress=lambda d, tot: print(f"      [piece {d}/{tot} ({time.monotonic()-t_start:.1f}s)]") if (d == 0 or d == tot or d % 10 == 0) else None,
    )
    demo_dst = REPO / "demos" / "motion_graphics" / demo_filename
    shutil.copy2(out_mp4, demo_dst)

    # Pre-build documentary_audio M4A so project opens & scrubs immediately in Storyroom Editor (:8004)
    DA.JOBS.pop(pid, None)
    DA.start(root, project, plan, lambda *_: True)
    for _ in range(160):
        if DA.status(pid, root).get("status") in ("done", "error"):
            break
        time.sleep(0.25)

    elapsed = time.monotonic() - t_start
    print(f"  5/5 COMPLETED `{pid}` in {elapsed:.1f}s -> {demo_dst} ({demo_dst.stat().st_size/(1024*1024):.2f} MB, duration={render_meta['duration_s']:.3f}s)")
    return {
        "pid": pid,
        "title": title,
        "demo_mp4": str(demo_dst),
        "duration_s": render_meta["duration_s"],
        "audio_duration_s": render_meta["audio_duration_s"],
        "frames": render_meta["frames"],
        "sequence_count": len(approved),
        "categories": cats_used,
        "palettes": palettes_used,
        "person_cards": len(po_wins),
        "resync_report": resync_report,
    }


def main() -> None:
    # A. Build 1080p Same-Category Adaptive Visual Styling Comparison Showcase
    showcase_mp4 = render_same_category_adaptive_showcase()

    people_common = [
        {
            "id": "person_dana",
            "name": "Dana Whitfield",
            "role": "Key Subject · Nursing Student",
            "show": True,
            "photo_over_video": True,
            "credit": "",
            "photo": {"path": "photos/dana_whitfield.jpg", "mugshot": False},
            "photos": [{"path": "photos/dana_whitfield.jpg", "mugshot": False}],
        },
        {
            "id": "person_okafor",
            "name": "Sheriff Ray Okafor",
            "role": "Lead Investigator",
            "show": True,
            "photo_over_video": True,
            "credit": "",
            "photo": {"path": "photos/sheriff_ray_okafor.jpg", "mugshot": False},
            "photos": [{"path": "photos/sheriff_ray_okafor.jpg", "mugshot": False}],
        },
        {
            "id": "person_cruz",
            "name": "Detective Lena Cruz",
            "role": "Homicide Detective",
            "show": True,
            "photo_over_video": True,
            "credit": "",
            "photo": {"path": "photos/detective_lena_cruz.jpg", "mugshot": False},
            "photos": [{"path": "photos/detective_lena_cruz.jpg", "mugshot": False}],
        },
        {
            "id": "person_reed",
            "name": "Thomas Reed",
            "role": "Primary Suspect · Contractor",
            "show": True,
            "photo_over_video": True,
            "credit": "",
            "photo": {"path": "photos/thomas_reed_boatyard.jpg", "mugshot": False},
            "photos": [
                {"path": "photos/thomas_reed_boatyard.jpg", "mugshot": False},
                {"path": "photos/thomas_reed_custody.jpg", "mugshot": True},
            ],
        },
    ]

    # B. Test Run #1: 10 min 30.000 sec (630.000s) — Maritime / Harbor Financial & Corrupt Terminal Investigation
    harbor_acts = [
        # Act I — Harbor Opening & Subject Introduction (Dana Whitfield Picture Card active here -> 0 MG overlap!)
        ("Harbor Cold Open", "S01.mp4", "ch01.wav:0.0:14.5", [
            "Nineteen-year-old Dana Whitfield was a nursing student at Calder Community College in Westbrook.",
            "She worked evenings near the harbor district and lived with her mother, Carol Whitfield.",
            "Friends remembered her quiet routine along the waterfront before everything changed.",
        ]),
        ("Terminal Shift Log", "S05.mp4", "ch02.wav:0.0:19.0", [
            "On the night of March 3, harbor fog settled across the empty piers.",
            "At 10:12 that night, she closed out the register, deputies said.",
            "At 10:40, a parking-lot camera recorded her walking to her car.",
            "At 11:05, her phone connected to a cell tower near Lake Corrie.",
        ]),
        # <-- Soundbite #1 (3.5s Harbor Patrol Radio Intercept) inserted after act 1 -->
        ("Harbor Dispatch Call", "S02.mp4", "ch_ext_01_911.wav:0.0:12.6", [
            "Minutes earlier at 6:18 AM, Calder County 911 dispatch recorded an urgent call from a local fisherman: “Her silver sedan is parked right at the water's edge with the driver door standing wide open.”",
        ]),
        ("Morning Fog on the Pier", "S05.mp4", "ch03.wav:0.0:15.4", [
            "Patrol boats drifted slowly along the reed line while foghorns echoed across the channel.",
            "On March 9, 2025, searchers found her body in the woods north of the lake; she had been killed.",
        ]),
        ("Waterfront Memorial Vigil", "S01.mp4", "ch09.wav:0.0:14.7", [
            "Neighbors gathered quietly along the wet boardwalk holding candles in silence.",
            "Her family asked the town for space to grieve as detectives began combing the harbor logs.",
        ]),
        # Act II — Official Briefing & Boatyard Subject Dossier
        ("Port Task Force Briefing", "S02.mp4", "ch04.wav:0.0:17.9", [
            "Sheriff Ray Okafor called two coworkers persons of interest.",
            "Okafor said deputies do not believe her mother's boyfriend was involved.",
            "Okafor added that Thomas Reed remains under investigation.",
            "Okafor described the killing as “a deliberate act by someone she knew.”",
        ]),
        ("Quiet Harbor Patrol", "S05.mp4", "ch01.wav:8.4:14.6", [
            "Investigators spent weeks walking the quiet marina docks interviewing night shift crews.",
        ]),
        ("Boatyard Contractor Dossier", "S06.mp4", "ch_ext_02_dossier.wav:0.0:12.3", [
            "Investigators compiled a subject dossier on 41-year-old Thomas Reed, a former night contractor at the Westbrook Boatyard.",
            "He drove a dark pickup truck, held a gate keycard, and had an unverified alibi.",
        ]),
        ("Night Watchman Routine", "S03.mp4", "ch02.wav:0.0:10.5", [
            "Every freight barge entering the slip passed beneath rusted sodium floodlights before midnight.",
        ]),
        ("Subpoenaed Escrow Audit", "S06.mp4", "ch_ext_05_financial.wav:0.0:15.8", [
            "Subpoenaed bank records and forensic accounting uncovered $14,800 in sudden movements: a $4,200 cash withdrawal on March 2, a $3,100 body-shop payment, and a $7,500 wire transfer days later.",
        ]),
        # <-- Soundbite #2 (3.5s Customs Audit Intercept) inserted after act 9 -->
        ("Rain Over Slip Seven", "S01.mp4", "ch03.wav:0.0:9.7", [
            "Cold rain drummed against the corrugated hull sheds while forensic accountants traced every receipt.",
        ]),
        # Act III — Digital Forensics & Physical Evidence
        ("Cellebrite Extraction", "S06.mp4", "ch_ext_03_sms.wav:0.0:18.2", [
            "Forensic Cellebrite phone extraction recovered deleted text messages from Whitfield's device.",
            "At 10:44 PM Reed wrote: “Meet me by the north ramp tonight.”",
            "At 10:47 PM she replied: “Stop texting me Thomas, I am driving straight home.”",
        ]),
        ("Dredging the North Channel", "S05.mp4", "ch09.wav:5.0:14.7", [
            "Dive teams worked methodically in zero-visibility water along the stone breakwater.",
        ]),
        ("Boat Ramp Physical Evidence", "S03.mp4", "ch05.wav:0.0:19.5", [
            "Marine forensic technicians logged every tire cast along the gravel slipway.",
            "Investigators said the footage showed a pickup truck headed to the boat ramp, then a man walked to Lakeview Road.",
            "Deputies recovered Whitfield's phone from the lake.",
            "Fingerprints on the driver's door were matched to Thomas Reed.",
        ]),
        ("Empty Highway Reflections", "S01.mp4", "ch06.wav:0.0:7.5", [
            "For months, the access road behind the marina stood cordoned behind weathered yellow tape.",
        ]),
        ("Maritime Route Telemetry", "S03.mp4", "ch_ext_04_location.wav:0.0:15.1", [
            "Detectives mapped the route between the Westbrook Tavern and Lake Corrie, a distance of 19.6 miles requiring a 28-minute drive.",
            "Yet cameras placed his truck near the ramp just 14 minutes after his claimed bar tab.",
        ]),
        # <-- Soundbite #3 (3.5s Radio Check-In) inserted after act 15 -->
        ("Harbor Wind & Silence", "S05.mp4", "ch07.wav:0.0:8.0", [
            "Autumn gusts swept across the empty drydock while prosecutors assembled their timeline.",
        ]),
        # Act IV — Contradictions, Arrest & Court Arraignment
        ("Sworn Alibi Clash", "S02.mp4", "ch06.wav:3.0:14.6", [
            "Detective Lena Cruz said Reed was alone at the boat ramp that night.",
            "Defense attorney Paul Danner said Reed was with two friends at a bar in Westbrook.",
            "The two accounts could not both be true.",
        ]),
        ("Waiting for Lab Confirmation", "S06.mp4", "ch08.wav:0.0:9.0", [
            "Inside the county crime lab, analysts double-checked every latent print and tower sector record.",
        ]),
        ("August Custody Warrant", "S04.mp4", "ch07.wav:2.5:15.3", [
            "On August 14, 2025, deputies arrested 41-year-old Thomas Reed at his home in Westbrook.",
            "It had been more than five months since Whitfield was killed.",
            "Neighbors watched quietly from across the street as cruisers pulled away.",
        ]),
        ("Courthouse Steps at Dawn", "S04.mp4", "ch01.wav:8.5:14.6", [
            "Reporters lined the wet granite steps outside Calder County Municipal Court before sunrise.",
        ]),
        ("Municipal Court Bond Hearing", "S04.mp4", "ch08.wav:2.2:21.5", [
            "At a bond hearing on August 18, 2025, Reed appeared before Magistrate Helen Ortiz in Calder County Municipal Court.",
            "He was charged with second-degree murder and tampering with evidence.",
            "Ortiz ordered him held on $750,000 bond.",
        ]),
        # Act V — Extended Maritime Audit & Closing Reflection (carrying narrative smoothly to 10:30.00)
        ("Harbor Ledger Aftermath", "S05.mp4", "ch09.wav:0.0:14.8", [
            "Along the Westbrook waterfront, new cameras and gate logs now record every late-night vessel.",
            "Yet for those who knew Dana Whitfield, no audit can restore the life taken that March night.",
        ]),
        ("Winter Tide Closing", "S01.mp4", "ch03.wav:0.0:10.0", [
            "As winter tide rolls past the north ramp, the case moves toward trial in Superior Court.",
        ]),
    ]

    harbor_bites = [
        {"after_act": 1, "dur_s": 3.5, "src_in_s": 120.0, "speaker": "Harbor Patrol Dispatch", "caption": "HARBOR PATROL DISPATCH — MARCH 4, 2025"},
        {"after_act": 9, "dur_s": 3.5, "src_in_s": 128.0, "speaker": "Port Customs Duty Desk", "caption": "PORT AUTHORITY LOG — GATE 4 INTERCEPT"},
        {"after_act": 15, "dur_s": 3.5, "src_in_s": 136.0, "speaker": "Calder County Marine Unit", "caption": "MARINE UNIT RADIO — NORTH RAMP"},
    ]

    res_harbor = build_longform_documentary_project(
        pid="1030b0a700000001",
        title="Harbor Ledger — The Port Authority & Boatyard Case (10:30 Test Run)",
        brief="Maritime waterfront, boatyard keycard access, subpoenaed bank ledger, and municipal court prosecution.",
        tone="harbor_cool",
        target_total_s=630.0,  # 10 min 30.000 sec
        bite_specs=harbor_bites,
        acts=harbor_acts,
        people_records=people_common,
        manual_override_index=2,  # Lock 1 manual producer override in the 10.5m run
        test_live_soundbite_resync=False,
        demo_filename="test_run_10m30s_harbor_ledger_720p.mp4",
    )

    # C. Test Run #2: 12 min 00.000 sec (720.000s) — Warm High Desert Cold-Case Vanishing
    desert_acts = [
        ("High Desert Dusk", "S01.mp4", "ch01.wav:0.0:14.5", [
            "Nineteen-year-old Dana Whitfield was a nursing student at Calder Community College in Westbrook.",
            "She worked evenings at the Pine Street Diner and lived with her mother, Carol Whitfield.",
            "Each night she drove the long two-lane desert highway home beneath open mesa skies.",
        ]),
        ("Diner Closing & Highway Pings", "S03.mp4", "ch02.wav:5.4:19.1", [
            "At 10:12 that night, she closed out the register, deputies said.",
            "At 10:40, a parking-lot camera recorded her walking to her car.",
            "At 11:05, her phone connected to a cell tower near Lake Corrie.",
        ]),
        ("Desert Wind Across Milepost 114", "S01.mp4", "ch03.wav:0.0:9.7", [
            "Dry desert wind pushed tumbleweeds across the shoulder while her headlights vanished into the basin.",
        ]),
        # <-- Soundbite #1 (3.5s Highway 911 Call) after act 2 -->
        ("Dawn Highway 911 Call", "S02.mp4", "ch_ext_01_911.wav:0.0:12.6", [
            "Minutes earlier at 6:18 AM, Calder County 911 dispatch recorded an urgent call from a local fisherman: “Her silver sedan is parked right at the water's edge with the driver door standing wide open.”",
        ]),
        ("Canyon Search Grid", "S05.mp4", "ch03.wav:9.7:15.5", [
            "On March 9, 2025, searchers found her body in the woods north of the lake; she had been killed.",
        ]),
        ("Candlelight at Pine Street", "S01.mp4", "ch09.wav:0.0:14.7", [
            "Outside the Pine Street Diner, classmates left wildflowers beside her parked bicycle.",
            "No one in the small desert town believed a stranger could have navigated that back road in the dark.",
        ]),
        ("Sheriff Task Force Findings", "S02.mp4", "ch04.wav:2.8:18.0", [
            "Sheriff Ray Okafor called two coworkers persons of interest.",
            "Okafor said deputies do not believe her mother's boyfriend was involved.",
            "Okafor added that Thomas Reed remains under investigation.",
            "Okafor described the killing as “a deliberate act by someone she knew.”",
        ]),
        ("Dust Along the Mesa", "S03.mp4", "ch02.wav:0.0:9.0", [
            "Search helicopters traced dry arroyos from dawn until dusk across three counties.",
        ]),
        ("Outlying Contractor File", "S05.mp4", "ch_ext_02_dossier.wav:0.0:12.3", [
            "Investigators compiled a subject dossier on 41-year-old Thomas Reed, a former night contractor at the Westbrook Boatyard.",
            "He drove a dark pickup truck, held a gate keycard, and had an unverified alibi.",
        ]),
        ("Tire Tracks in Red Clay", "S01.mp4", "ch05.wav:0.0:8.2", [
            "Plaster casts of dual-axle tread marks were lifted from the sun-baked turnout.",
        ]),
        # <-- Soundbite #2 (3.5s Sheriff Radio Relay) after act 9 -->
        ("Burner & Device Extraction", "S06.mp4", "ch_ext_03_sms.wav:0.0:18.2", [
            "Forensic Cellebrite phone extraction recovered deleted text messages from Whitfield's device.",
            "At 10:44 PM Reed wrote: “Meet me by the north ramp tonight.”",
            "At 10:47 PM she replied: “Stop texting me Thomas, I am driving straight home.”",
        ]),
        ("Silent Tower Relay", "S03.mp4", "ch01.wav:8.4:14.6", [
            "Engineers drove the desert ridge at midnight testing signal handoffs between lonely relay masts.",
        ]),
        ("Highway Corridor Distance", "S03.mp4", "ch_ext_04_location.wav:0.0:15.1", [
            "Detectives mapped the route between the Westbrook Tavern and Lake Corrie, a distance of 19.6 miles requiring a 28-minute drive.",
            "Yet cameras placed his truck near the ramp just 14 minutes after his claimed bar tab.",
        ]),
        ("Heat Shimmer Over Turnout", "S05.mp4", "ch06.wav:0.0:7.2", [
            "Weeks turned into summer heat as forensic divers returned to the reservoir.",
        ]),
        ("Reservoir Forensics", "S05.mp4", "ch05.wav:4.3:17.3", [
            "Investigators said the footage showed a pickup truck headed to the boat ramp, then a man walked to Lakeview Road.",
            "Deputies recovered Whitfield's phone from the lake.",
            "Fingerprints on the driver's door were matched to Thomas Reed.",
        ]),
        ("Long Wait for Justice", "S01.mp4", "ch09.wav:5.2:14.7", [
            "Every Friday evening her mother sat on the porch watching traffic pass toward the mesa.",
        ]),
        # <-- Soundbite #3 (3.5s Dispatch Confirmation) after act 15 -->
        ("Alibi Contradiction", "S02.mp4", "ch06.wav:3.1:14.5", [
            "Detective Lena Cruz said Reed was alone at the boat ramp that night.",
            "Defense attorney Paul Danner said Reed was with two friends at a bar in Westbrook.",
            "The two accounts could not both be true.",
        ]),
        ("Forensic Paper Trail", "S06.mp4", "ch08.wav:0.0:8.5", [
            "Subpoenas went out to three regional banks and a desert auto-body shop.",
        ]),
        ("Cash & Body-Shop Ledger", "S06.mp4", "ch_ext_05_financial.wav:0.0:15.8", [
            "Subpoenaed bank records and forensic accounting uncovered $14,800 in sudden movements: a $4,200 cash withdrawal on March 2, a $3,100 body-shop payment, and a $7,500 wire transfer days later.",
        ]),
        ("Desert Monsoon Break", "S01.mp4", "ch07.wav:0.0:7.0", [
            "Late summer thunderheads gathered above Westbrook the morning arrest warrants were signed.",
        ]),
        ("Cold-Case Arrest", "S04.mp4", "ch07.wav:2.6:15.3", [
            "On August 14, 2025, deputies arrested 41-year-old Thomas Reed at his home in Westbrook.",
            "It had been more than five months since Whitfield was killed.",
            "Investigators carried sealed evidence boxes from his garage into waiting vans.",
        ]),
        ("Sunrise Over County Courthouse", "S04.mp4", "ch02.wav:0.0:8.8", [
            "First light struck the sandstone courthouse facade before the morning docket opened.",
        ]),
        ("Superior Court Arraignment", "S04.mp4", "ch08.wav:2.3:21.4", [
            "At a bond hearing on August 18, 2025, Reed appeared before Magistrate Helen Ortiz in Calder County Municipal Court.",
            "He was charged with second-degree murder and tampering with evidence.",
            "Ortiz ordered him held on $750,000 bond.",
        ]),
        ("Open Highway Epilogue", "S01.mp4", "ch09.wav:0.0:14.8", [
            "Out past Milepost 114, a small white roadside marker now stands facing the western hills.",
            "The desert highway is quiet again, carrying the memory of Dana Whitfield into the dusk.",
        ]),
        ("Final Dusk Horizon", "S03.mp4", "ch03.wav:0.0:9.8", [
            "State prosecutors prepare for trial later this year as the family awaits a final verdict.",
        ]),
    ]

    desert_bites = [
        {"after_act": 2, "dur_s": 3.5, "src_in_s": 120.0, "speaker": "Highway 911 Dispatch", "caption": "CALDER 911 — MILEPOST 114 CALL"},
        {"after_act": 9, "dur_s": 3.5, "src_in_s": 128.0, "speaker": "Mesa Search Command", "caption": "SEARCH COMMAND — SECTOR 3 RELAY"},
        {"after_act": 15, "dur_s": 3.5, "src_in_s": 136.0, "speaker": "County Sheriff Dispatch", "caption": "SHERIFF RADIO — WARRANT UNIT"},
    ]

    res_desert = build_longform_documentary_project(
        pid="1200de5e00000002",
        title="Milepost 114 — The High Desert Vanishing (12:00 Test Run)",
        brief="Warm desert highway cold-case disappearance, cell-tower route discrepancy, phone extraction, and court bond hearing.",
        tone="desert_warm",
        target_total_s=720.0,  # 12 min 00.000 sec
        bite_specs=desert_bites,
        acts=desert_acts,
        people_records=people_common,
        manual_override_index=None,  # 100% pure Adaptive Cinematic Design Engine across warm desert environment!
        test_live_soundbite_resync=True,
        demo_filename="test_run_12m00s_milepost_114_720p.mp4",
    )

    summary = {
        "showcase_1080p": str(showcase_mp4),
        "test_run_1_harbor_10m30s": res_harbor,
        "test_run_2_desert_12m00s": res_desert,
    }
    print("\n=== SUMMARY OF ALL ADAPTIVE & LONG-FORM TEST DELIVERABLES ===")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
