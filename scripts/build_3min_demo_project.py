#!/usr/bin/env python3
"""Build and render the complete 3-minute (180.000s) 1080p 24fps True-Crime Demo Documentary
in `projects/ca5ef11e00000001` ("The Last Timeline — Dana Whitfield"), showcasing:
  - Storyroom Editor Picture Cards (`person_overlays`) introducing Dana Whitfield over opening B-roll
  - Embedded archival photography slots inside Investigative Findings, Subject Dossier, Evidence Analysis,
    Conflicting Accounts, Case Turning Point, and Legal Proceedings
  - Authentic 3.5s Calder County Radio Dispatch Documentary Sound Bite
  - ALL 11 True-Crime Motion Graphics Categories (01..11) smoothly word-synced to spoken narration
  - Subtle Casefile Episode Theme & palette/backdrop variation (opaque plates + transparent footage overlays)
"""
from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
import time
import wave
from fractions import Fraction
from pathlib import Path

import av
import imageio_ffmpeg
import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "storyroom-kit"))

import kit_bridge as KB
import motion_graphics as mg
import motion_render as mr
from documentary_final_renderer import render as render_documentary
from documentary_storyboard import prepare

SR = 48000
FPS = 24
BITE_SECONDS = 3.5
NARR_SECONDS = 176.5
TOTAL_SECONDS = NARR_SECONDS + BITE_SECONDS  # 180.000s (3:00.00)
NARR_SAMPLES = int(round(NARR_SECONDS * SR))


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
    fade = int(0.022 * SR)
    if len(arr) > 2 * fade:
        arr[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
        arr[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    return arr


def split_clip_into_sentence_spans(samples: np.ndarray, sentences: list[str]) -> list[tuple[float, float, str]]:
    dur_s = len(samples) / SR
    n = len(sentences)
    if n <= 1:
        return [(0.0, dur_s, sentences[0])]

    hop = 480  # 10ms
    rms = np.array([
        float(np.sqrt(np.mean(samples[i:i + hop] ** 2)))
        for i in range(0, max(hop, len(samples) - hop), hop)
    ])
    valleys = []
    in_q, q0 = False, 0
    for idx, val in enumerate(rms):
        if val < 0.007 and not in_q:
            in_q, q0 = True, idx
        elif val >= 0.007 and in_q:
            if idx - q0 >= 12:
                mid_s = (q0 + idx) * 0.005
                if 0.4 < mid_s < dur_s - 0.4:
                    valleys.append((mid_s, idx - q0))
            in_q = False

    lens = [max(8, len(s)) for s in sentences]
    tot_c = sum(lens)
    expected = []
    acc = 0
    for L in lens[:-1]:
        acc += L
        expected.append(dur_s * (acc / tot_c))

    cuts = []
    used = set()
    for exp_t in expected:
        best_i, best_score = None, 1e9
        for vi, (vt, vlen) in enumerate(valleys):
            if vi in used:
                continue
            dist = abs(vt - exp_t)
            if dist < 2.5 and dist - 0.01 * vlen < best_score:
                best_score = dist - 0.01 * vlen
                best_i = vi
        if best_i is not None:
            used.add(best_i)
            cuts.append(valleys[best_i][0])
        else:
            cuts.append(exp_t)
    cuts = sorted(cuts)
    bounds = [0.0] + cuts + [dur_s]
    return [(bounds[i], bounds[i + 1], sentences[i]) for i in range(n)]


def build_broll_clip(img_path: Path, out_mp4: Path, duration_s: int = 44, zoom_dir: int = 1) -> None:
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    im = Image.open(img_path).convert("RGB")
    ow, oh = 2240, 1260
    iw, ih = im.size
    scale = max(ow / iw, oh / ih)
    resized = im.resize((int(round(iw * scale)), int(round(ih * scale))), Image.LANCZOS)
    x0 = (resized.width - ow) // 2
    y0 = (resized.height - oh) // 2
    plate = resized.crop((x0, y0, x0 + ow, y0 + oh))

    total_frames = duration_s * FPS
    cmd = [
        ff, "-hide_banner", "-loglevel", "error", "-y", "-nostdin",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1920x1080", "-r", str(FPS), "-i", "-",
        "-f", "lavfi", "-i", f"anullsrc=r={SR}:cl=stereo:d={duration_s}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-shortest",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        for f_idx in range(total_frames):
            u = f_idx / max(1, total_frames - 1)
            if zoom_dir < 0:
                u = 1.0 - u
            cw = 1920.0 + (ow - 1920.0) * (1.0 - u)
            ch = 1080.0 + (oh - 1080.0) * (1.0 - u)
            cx = (ow - cw) * (0.35 + 0.30 * u)
            cy = (oh - ch) * (0.40 + 0.20 * u)
            frame = plate.resize((1920, 1080), Image.BILINEAR, box=(cx, cy, cx + cw, cy + ch))
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        err = proc.stderr.read()
        if proc.wait(timeout=180) != 0:
            raise RuntimeError(f"B-roll encode failed: {err.decode(errors='replace')[-300:]}")
    finally:
        if proc.stdin and not proc.stdin.closed:
            proc.stdin.close()
        if proc.stderr and not proc.stderr.closed:
            proc.stderr.close()


def mux_dispatch_bite_into_s02(s02_mp4: Path, bite_wav: Path, total_s02_s: int = 44,
                                bite_start_s: float = 36.0, bite_dur_s: float = 3.5) -> None:
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    bite_pcm = decode_mono_48k(bite_wav, 0.0, 3.35)
    n_bite = int(round(bite_dur_s * SR))
    full_s02 = np.zeros(total_s02_s * SR, dtype=np.float32)
    idx0 = int(round(bite_start_s * SR)) + int(0.08 * SR)
    full_s02[idx0: idx0 + min(len(bite_pcm), n_bite - int(0.08 * SR))] = bite_pcm[: n_bite - int(0.08 * SR)] * 0.85

    tmp_wav = s02_mp4.with_suffix(".bite_raw.wav")
    tmp_mp4 = s02_mp4.with_suffix(".mux.mp4")
    pcm16 = np.clip(full_s02 * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(tmp_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm16.tobytes())

    subprocess.run([
        ff, "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(s02_mp4), "-i", str(tmp_wav),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy",
        "-af", "highpass=f=340,lowpass=f=2900,volume=1.35,pan=stereo|c0=c0|c1=c0",
        "-c:a", "aac", "-b:a", "160k", "-shortest",
        str(tmp_mp4),
    ], check=True)
    tmp_wav.unlink(missing_ok=True)
    tmp_mp4.replace(s02_mp4)


def fmt_tc_ms(ms: int) -> str:
    h = ms // 3600000
    ms %= 3600000
    m = ms // 60000
    ms %= 60000
    s = ms // 1000
    rem = ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{rem:03d}"


def main() -> None:
    t_begin = time.monotonic()
    assets_dir = REPO / "demos" / "test_run_assets"
    pid = "ca5ef11e00000001"
    root = REPO / "projects" / pid
    for sub in ("sources", "inputs", "renders", "reviews", "photos"):
        (root / sub).mkdir(parents=True, exist_ok=True)

    # Clear preview & person-card caches so updated 3-min timeline builds fresh
    shutil.rmtree(root / ".cache" / "motion-graphics-previews", ignore_errors=True)
    shutil.rmtree(root / ".cache" / "kit-photos", ignore_errors=True)
    shutil.rmtree(root / "cache", ignore_errors=True)

    # Stage verified portraits & location photographs inside project folder
    photo_files = {
        "dana_whitfield.jpg": assets_dir / "dana_whitfield_portrait.jpg",
        "sheriff_ray_okafor.jpg": assets_dir / "sheriff_ray_okafor.jpg",
        "thomas_reed_boatyard.jpg": assets_dir / "thomas_reed_pre_arrest.jpg",
        "thomas_reed_custody.jpg": assets_dir / "thomas_reed_arrest.jpg",
        "detective_lena_cruz.jpg": assets_dir / "detective_lena_cruz.jpg",
        "calder_courthouse.jpg": assets_dir / "broll_04_courthouse_dawn.jpg",
        "lake_corrie_ramp.jpg": assets_dir / "broll_05_lake_boat_ramp.jpg",
    }
    for dst_name, src_fp in photo_files.items():
        if dst_name == "sheriff_ray_okafor.jpg":
            # Shift crop window left so `focus=(0.77, 0.42)` in FindingsGraphic lands dead-center on Sheriff Okafor
            im_ok = Image.open(src_fp).convert("RGB")
            iw, ih = im_ok.size
            # Sheriff Okafor's face is at x = 0.50 * iw; we want 0.50 * iw = x0 + 0.72 * tw
            tw = int(round(iw * 0.68))
            x0 = max(0, min(iw - tw, int(round(0.50 * iw - 0.72 * tw))))
            im_ok.crop((x0, 0, x0 + tw, ih)).save(root / "photos" / dst_name, quality=94)
        else:
            shutil.copy2(src_fp, root / "photos" / dst_name)

    print("1/6 Preparing 6 cinematic 1080p 24fps B-roll reels + embedded dispatch soundbite...")
    broll_specs = [
        ("S01.mp4", assets_dir / "broll_01_highway_rain.jpg", 32, 1),
        ("S02.mp4", assets_dir / "broll_02_dispatch_console.jpg", 44, -1),
        ("S03.mp4", assets_dir / "broll_03_cell_tower_fog.jpg", 48, 1),
        ("S04.mp4", assets_dir / "broll_04_courthouse_dawn.jpg", 36, -1),
        ("S05.mp4", assets_dir / "broll_05_lake_boat_ramp.jpg", 28, 1),
        ("S06.mp4", assets_dir / "broll_06_forensic_desk.jpg", 42, -1),
    ]
    for name, jpg, dur_s, zdir in broll_specs:
        dst = root / "sources" / name
        if not dst.is_file() or dst.stat().st_size < 100_000:
            build_broll_clip(jpg, dst, duration_s=dur_s, zoom_dir=zdir)
        print(f"    -> {name} ({dur_s}s) ready")
    mux_dispatch_bite_into_s02(root / "sources" / "S02.mp4", assets_dir / "dispatch_bite.wav",
                               total_s02_s=44, bite_start_s=36.0, bite_dur_s=BITE_SECONDS)
    print("    -> Embedded 3.500s archival police-radio dispatch soundbite onto S02.mp4 [00:00:36,000 --> 00:00:39,500]")

    print("2/6 Assembling 176.500s narration.wav + 3.500s soundbite = exact 180.000s (3:00.00) documentary...")
    sections = [
        # 0: Opening human introduction -> Dana Whitfield Picture Card (`person_overlays`) over S01 B-roll
        ("Chapter 1 — Dana", "S01.mp4", decode_mono_48k(assets_dir / "ch01.wav", 0.0, 8.46), [
            "Nineteen-year-old Dana Whitfield was a nursing student at Calder Community College in Westbrook.",
            "She worked evenings at the Pine Street Diner and lived with her mother, Carol Whitfield.",
        ]),
        # 1: Motion Graphic #1 -> 02 · Chronological Timeline (transparent footage overlay)
        ("Chapter 2 — The last night", "S01.mp4", decode_mono_48k(assets_dir / "ch02.wav", 5.50, 19.05), [
            "At 10:12 that night, she closed out the register, deputies said.",
            "At 10:40, a parking-lot camera recorded her walking to her car.",
            "At 11:05, her phone connected to a cell tower near Lake Corrie.",
        ]),
        # <-- 3.500s DOCUMENTARY SOUND BITE (Calder County Radio Dispatch) inserted right after sec_idx == 1 -->
        # 2: Motion Graphic #2 -> 08 · 911 / Wiretap Verbatim Callout (transparent footage overlay)
        ("Chapter 3 — The 911 call", "S02.mp4", decode_mono_48k(assets_dir / "ch_ext_01_911.wav", 0.0, 12.60), [
            "Minutes earlier at 6:18 AM, Calder County 911 dispatch recorded an urgent call from a local fisherman: “Her silver sedan is parked right at the water's edge with the driver door standing wide open.”",
        ]),
        # 3: Somber crime-scene discovery beat -> pure Lake Corrie B-roll (no analytical graphic over grief beat)
        ("Chapter 4 — The search", "S05.mp4", decode_mono_48k(assets_dir / "ch03.wav", 9.78, 15.48), [
            "On March 9, 2025, searchers found her body in the woods north of the lake; she had been killed.",
        ]),
        # 4: Motion Graphic #3 -> 01 · Investigative Findings (+ Sheriff Ray Okafor picture slot)
        ("Chapter 5 — The investigation", "S02.mp4", decode_mono_48k(assets_dir / "ch04.wav", 2.83, 17.95), [
            "Sheriff Ray Okafor called two coworkers persons of interest.",
            "Okafor said deputies do not believe her mother's boyfriend was involved.",
            "Okafor added that Thomas Reed remains under investigation.",
            "Okafor described the killing as “a deliberate act by someone she knew.”",
        ]),
        # 5: Motion Graphic #4 -> 07 · Person / Suspect Dossier (+ Thomas Reed boatyard portrait slot)
        ("Chapter 6 — Subject dossier", "S05.mp4", decode_mono_48k(assets_dir / "ch_ext_02_dossier.wav", 0.0, 12.25), [
            "Investigators compiled a subject dossier on 41-year-old Thomas Reed, a former night contractor at the Westbrook Boatyard.",
            "He drove a dark pickup truck, held a gate keycard, and had an unverified alibi.",
        ]),
        # 6: Motion Graphic #5 -> 09 · Forensic SMS / Phone Extraction
        ("Chapter 7 — Phone extraction", "S06.mp4", decode_mono_48k(assets_dir / "ch_ext_03_sms.wav", 0.0, 18.20), [
            "Forensic Cellebrite phone extraction recovered deleted text messages from Whitfield's device.",
            "At 10:44 PM Reed wrote: “Meet me by the north ramp tonight.”",
            "At 10:47 PM she replied: “Stop texting me Thomas, I am driving straight home.”",
        ]),
        # 7: Motion Graphic #6 -> 05 · Evidence Analysis (+ Lake Corrie Boat Ramp location scan photo)
        ("Chapter 8 — Physical evidence", "S03.mp4", decode_mono_48k(assets_dir / "ch05.wav", 4.34, 17.27), [
            "Investigators said the footage showed a pickup truck headed to the boat ramp, then a man walked to Lakeview Road.",
            "Deputies recovered Whitfield's phone from the lake.",
            "Fingerprints on the driver's door were matched to Thomas Reed.",
        ]),
        # 8: Motion Graphic #7 -> 10 · Location & Travel Window (transparent footage overlay)
        ("Chapter 9 — Travel window", "S03.mp4", decode_mono_48k(assets_dir / "ch_ext_04_location.wav", 0.0, 15.10), [
            "Detectives mapped the route between the Westbrook Tavern and Lake Corrie, a distance of 19.6 miles requiring a 28-minute drive.",
            "Yet cameras placed his truck near the ramp just 14 minutes after his claimed bar tab.",
        ]),
        # 9: Motion Graphic #8 -> 03 · Conflicting Accounts (+ Detective Lena Cruz avatar portrait)
        ("Chapter 10 — Two accounts", "S03.mp4", decode_mono_48k(assets_dir / "ch06.wav", 3.13, 14.50), [
            "Detective Lena Cruz said Reed was alone at the boat ramp that night.",
            "Defense attorney Paul Danner said Reed was with two friends at a bar in Westbrook.",
            "The two accounts could not both be true.",
        ]),
        # 10: Motion Graphic #9 -> 11 · Financial / Policy Money Trail
        ("Chapter 11 — Financial trail", "S06.mp4", decode_mono_48k(assets_dir / "ch_ext_05_financial.wav", 0.0, 15.80), [
            "Subpoenaed bank records and forensic accounting uncovered $14,800 in sudden movements: a $4,200 cash withdrawal on March 2, a $3,100 body-shop payment, and a $7,500 wire transfer days later.",
        ]),
        # 11: Motion Graphic #10 -> 06 · Case Turning Point (+ Thomas Reed custody photo)
        ("Chapter 12 — The arrest", "S04.mp4", decode_mono_48k(assets_dir / "ch07.wav", 2.62, 13.08), [
            "On August 14, 2025, deputies arrested 41-year-old Thomas Reed at his home in Westbrook.",
            "It had been more than five months since Whitfield was killed.",
        ]),
        # 12: Motion Graphic #11 -> 04 · Legal Proceedings (+ Calder County Courthouse photo + $750,000 BOND stamp)
        ("Chapter 13 — In court", "S04.mp4", decode_mono_48k(assets_dir / "ch08.wav", 2.37, 21.40), [
            "At a bond hearing on August 18, 2025, Reed appeared before Magistrate Helen Ortiz in Calder County Municipal Court.",
            "He was charged with second-degree murder and tampering with evidence.",
            "Ortiz ordered him held on $750,000 bond.",
        ]),
    ]

    speech_samples = sum(len(sec[2]) for sec in sections)
    remaining_samples = NARR_SAMPLES - speech_samples
    if remaining_samples < int(2.0 * SR):
        raise RuntimeError(f"Speech ({speech_samples / SR:.3f}s) leaves insufficient breathing room in {NARR_SECONDS}s!")

    lead_in_samples = int(0.42 * SR)
    tail_samples = int(1.05 * SR)
    gap_count = len(sections) - 1
    gap_samples = (remaining_samples - lead_in_samples - tail_samples) // gap_count
    print(f"    -> Speech={speech_samples / SR:.2f}s | Inter-chapter breath={gap_samples / SR:.2f}s | Closing tail={tail_samples / SR:.2f}s")

    rng = np.random.default_rng(2026)
    master_vo = rng.normal(0.0, 0.0005, size=NARR_SAMPLES).astype(np.float32)

    cursor = lead_in_samples
    srt_blocks = []
    md_lines = [
        "# The Last Timeline — Dana Whitfield",
        "",
        "**Recording date:** November 27, 2026.",
        "",
    ]
    narr_beats = []       # (sec_idx, src_name, narr_in_ms, narr_out_ms, text)
    sec_speech_ms = {}    # sec_idx -> (speech_start_ms, speech_end_ms)

    cue_num = 1
    for sec_idx, (heading, src_name, clip_pcm, sents) in enumerate(sections):
        md_lines.append(f"## {heading}")
        md_lines.append("")
        md_lines.append(" ".join(sents))
        md_lines.append("")

        beat_in_sample = 0 if sec_idx == 0 else cursor
        peak = float(np.max(np.abs(clip_pcm))) or 1.0
        norm_pcm = clip_pcm * min(1.35, 0.72 / peak)
        master_vo[cursor: cursor + len(norm_pcm)] += norm_pcm

        sp_start_ms = int(round((cursor / SR) * 1000))
        sp_end_ms = int(round(((cursor + len(norm_pcm)) / SR) * 1000))
        sec_speech_ms[sec_idx] = (sp_start_ms, sp_end_ms)

        spans = split_clip_into_sentence_spans(norm_pcm, sents)
        for rel_a, rel_b, s_txt in spans:
            st_ms = int(round((cursor / SR + rel_a) * 1000))
            en_ms = int(round((cursor / SR + rel_b) * 1000))
            srt_blocks.append({
                "number": cue_num,
                "start_ms": st_ms,
                "end_ms": max(st_ms + 300, en_ms),
                "text": s_txt,
            })
            cue_num += 1

        cursor += len(norm_pcm)
        if sec_idx < gap_count:
            if sec_idx == 1:
                cursor = int(round((cursor + gap_samples // 2) / (SR // FPS))) * (SR // FPS)
                beat_out_sample = cursor
            else:
                cursor += gap_samples
                beat_out_sample = cursor
        else:
            beat_out_sample = NARR_SAMPLES

        narr_beats.append((
            sec_idx,
            src_name,
            int(round(beat_in_sample * 1000 / SR)),
            int(round(beat_out_sample * 1000 / SR)),
            " ".join(sents),
        ))

    vo_path = root / "inputs" / "narration.wav"
    pcm16 = np.clip(master_vo * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(vo_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm16.tobytes())
    print(f"    -> narration.wav: {len(pcm16) / SR:.3f}s ({len(srt_blocks)} SRT cues)")

    # Build production_script with Beat 003 as the 3.500s DOCUMENTARY SOUND BITE
    src_offsets_ms = {f"S0{i}.mp4": 0 for i in range(1, 7)}
    beat_blocks = []
    beat_no = 1
    resuming_next = False
    bite_insert_after_narr_ms = None

    for sec_idx, src_name, nin_ms, nout_ms, spoken_txt in narr_beats:
        dur_ms = nout_ms - nin_ms
        sin_ms = src_offsets_ms[src_name]
        sout_ms = sin_ms + dur_ms
        src_offsets_ms[src_name] = sout_ms
        cut_action = "Cut Action: FADE IN FROM BLACK\n" if beat_no == 1 else ""
        n_state = "RESUMING" if resuming_next else "PLAYING"
        resuming_next = False
        beat_blocks.append(
            f"Beat: {beat_no:03d}\n"
            f"Type: NARRATION (VOICE OVER)\n"
            f"{cut_action}"
            f"Narration State: {n_state}\n"
            f"Narration Clock: {fmt_tc_ms(nin_ms)} --> {fmt_tc_ms(nout_ms)}\n"
            f"Footage Audio: MUTED (0%)\n"
            f"Video File: {src_name}\n"
            f"Source IN: {fmt_tc_ms(sin_ms)}\n"
            f"Source OUT: {fmt_tc_ms(sout_ms)}\n"
            f"On-screen Caption: None\n"
        )
        beat_no += 1

        if sec_idx == 1:
            bite_insert_after_narr_ms = nout_ms
            bite_ms = int(round(BITE_SECONDS * 1000))
            beat_blocks.append(
                f"Beat: {beat_no:03d}\n"
                f"Type: DOCUMENTARY SOUND BITE\n"
                f"Narration State: PAUSED (Suspended at {fmt_tc_ms(nout_ms)})\n"
                f"Footage Audio: UNMUTED (100% Live Speech)\n"
                f"Video File: S02.mp4\n"
                f"Source IN: 00:00:36,000\n"
                f"Source OUT: 00:00:39,500\n"
                f"Duration: {fmt_tc_ms(bite_ms)}\n"
                f"Speaker: Calder County Radio Dispatch\n"
                f"On-screen Caption: CALDER COUNTY DISPATCH — MARCH 5, 2025\n"
            )
            beat_no += 1
            resuming_next = True

    def narr_ms_to_master_s(ms: int) -> float:
        offset = int(round(BITE_SECONDS * 1000)) if (bite_insert_after_narr_ms is not None and ms >= bite_insert_after_narr_ms) else 0
        return round((ms + offset) / 1000.0, 3)

    markdown_script = "\n".join(md_lines)
    broll_durations = {"S01.mp4": 32.0, "S02.mp4": 44.0, "S03.mp4": 48.0, "S04.mp4": 36.0, "S05.mp4": 28.0, "S06.mp4": 42.0}
    project = {
        "id": pid,
        "schema_version": 1,
        "title": "The Last Timeline — Dana Whitfield (3-Min Full Showcase)",
        "brief": "Calder County investigation into the disappearance and murder of 19-year-old nursing student Dana Whitfield — featuring Picture Cards, live dispatch soundbite, and all 11 Storyroom Motion Graphics.",
        "profile": "documentary",
        "edit_mode": "documentary",
        "picture_policy": "clips_only",
        "transition_policy": "allow_dissolves",
        "repetition_policy": {"cooldown_slots": 0, "source_interval_overlap_forbidden_within_window": False},
        "auto_assemble_uploads": True,
        "format": "landscape",
        "size": "1080p",
        "created": time.time(),
        "updated": time.time(),
        "scenes": [],
        "markdown_script": {"text": markdown_script},
        "production_script": {"text": "\n".join(beat_blocks), "name": "production_script.txt"},
        "voiceover": {"path": "inputs/narration.wav", "name": "narration.wav", "duration": NARR_SECONDS, "revision": "v4"},
        "srt": {"blocks": srt_blocks, "name": "narration.srt"},
        "assets": [
            {
                "id": f"asset_s0{i}",
                "name": f"S0{i}.mp4",
                "original_name": f"S0{i}.mp4",
                "kind": "video",
                "path": f"sources/S0{i}.mp4",
                "duration": broll_durations[f"S0{i}.mp4"],
                "dimensions": [1920, 1080],
                "revision": "v4",
            }
            for i in range(1, 7)
        ] + [
            {
                "id": "img_courthouse",
                "name": "Calder County Municipal Court",
                "label": "Calder County Municipal Court",
                "original_name": "calder_courthouse.jpg",
                "kind": "image",
                "path": "photos/calder_courthouse.jpg",
                "credit": "",
                "dimensions": [1920, 1080],
            },
            {
                "id": "img_lake_ramp",
                "name": "Lake Corrie Boat Ramp",
                "label": "Lake Corrie Boat Ramp",
                "original_name": "lake_corrie_ramp.jpg",
                "kind": "image",
                "path": "photos/lake_corrie_ramp.jpg",
                "credit": "",
                "dimensions": [1920, 1080],
            },
        ],
    }
    people_records = [
        {
            "id": "person_dana",
            "name": "Dana Whitfield",
            "role": "Victim · Nursing Student",
            "show": True,
            "photo_over_video": True,
            "credit": "",
            "photo": {"path": "photos/dana_whitfield.jpg", "mugshot": False},
            "photos": [{"path": "photos/dana_whitfield.jpg", "mugshot": False}],
        },
        {
            "id": "person_okafor",
            "name": "Sheriff Ray Okafor",
            "role": "Calder County Sheriff",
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
            "role": "Defendant · Boatyard Contractor",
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
    project["people"] = copy.deepcopy(people_records)
    project["person_overlay_settings"] = {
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
    }

    print("3/6 Preparing Storyroom documentary storyboard & Picture Card schedule...")
    project, plan = prepare(project, root, [], [], True, lambda _: True)
    # Restore verified People cards after `prepare()` auto-extraction so all 4 verified portraits remain active
    project["people"] = copy.deepcopy(people_records)
    plan["fade_in_s"] = 0.65
    plan["fade_out_s"] = 1.15
    (root / "documentary_plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    (root / "reviews" / "documentary_plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")

    # Stage verified photos so storyroom-kit resolves portraits & places cleanly
    photo_folder, photo_lookup = KB.stage_verified_photos(project, root)

    def win_s(sec_idx: int, pad_in: float = -0.10, pad_out: float = 0.15) -> tuple[float, float, str]:
        a_ms, b_ms = sec_speech_ms[sec_idx]
        st = max(0.2, narr_ms_to_master_s(a_ms) + pad_in)
        en = min(TOTAL_SECONDS - 1.25, narr_ms_to_master_s(b_ms) + pad_out)
        txt = " ".join(sections[sec_idx][3])
        return round(st, 3), round(en, 3), txt

    print("4/6 Authoring & word-syncing ALL 11 Motion Graphics categories (01..11) to spoken narration...")
    # Map each of the 11 Motion Graphics onto its exact chapter narration window
    raw_specs = [
        # 1. Chapter 2 -> 02 · Chronological Timeline (transparent footage overlay over S01.mp4)
        {
            "id": "mg_301000000001",
            "title": "The Last Night",
            "sec_idx": 1,
            "template": "chronological_timeline",
            "placement": "overlay",
            "look": {"palette": "A", "background": "footage", "dim": 0.62},
            "content": {
                "kicker": "MARCH 3, 2025",
                "title": "DANA WHITFIELD — THE LAST NIGHT",
                "events": [
                    {"date": "10:12 PM", "iso_date": "2025-03-03", "event": "Closed out the register", "phrase_date": "10:12", "phrase_clause": "At 10:12"},
                    {"date": "10:40 PM", "iso_date": "2025-03-03", "event": "Parking-lot camera recorded her walking to her car", "phrase_date": "10:40", "phrase_clause": "At 10:40"},
                    {"date": "11:05 PM", "iso_date": "2025-03-03", "event": "Phone connected to cell tower near Lake Corrie", "phrase_date": "11:05", "phrase_clause": "At 11:05"},
                ],
            },
        },
        # 2. Chapter 3 -> 08 · 911 / Wiretap Verbatim Callout (transparent footage overlay over S02.mp4)
        {
            "id": "mg_301000000002",
            "title": "911 Dispatch Call",
            "sec_idx": 2,
            "template": "audio_transcript",
            "placement": "overlay",
            "look": {"palette": "A", "background": "footage", "dim": 0.66},
            "content": {
                "header": "CALDER COUNTY 911 DISPATCH",
                "timestamp": "6:18 AM",
                "speaker": "LOCAL FISHERMAN",
                "quote": "Her silver sedan is parked right at the water's edge with the driver door standing wide open.",
            },
        },
        # 3. Chapter 5 -> 01 · Investigative Findings (+ Sheriff Ray Okafor picture panel)
        {
            "id": "mg_301000000003",
            "title": "What Okafor Said",
            "sec_idx": 4,
            "template": "investigative_findings",
            "placement": "full_screen",
            "look": {"palette": "A"},
            "photos": {
                "person:Sheriff Ray Okafor": {
                    "file": str((root / "photos" / "sheriff_ray_okafor.jpg").resolve()),
                    "credit": "",
                    "month": "",
                }
            },
            "content": {
                "kicker": "CALDER COUNTY SHERIFF",
                "title": "WHAT SHERIFF OKAFOR SAID",
                "person_name": "Sheriff Ray Okafor",
                "person_role": "Calder County Sheriff",
                "photo_rev": "v3",
                "findings": [
                    {"title": "TWO COWORKERS", "subline": "Named persons of interest", "status": "PERSONS OF INTEREST", "phrase": "two coworkers"},
                    {"title": "MOTHER'S BOYFRIEND", "subline": "Deputies do not believe he was involved", "status": "NOT INVOLVED", "phrase": "mother's boyfriend"},
                    {"title": "THOMAS REED", "subline": "Remains under investigation", "status": "UNDER INVESTIGATION", "phrase": "Thomas Reed"},
                ],
                "quote": "A deliberate act by someone she knew.",
            },
        },
        # 4. Chapter 6 -> 07 · Person / Suspect Dossier (+ Thomas Reed boatyard portrait panel)
        {
            "id": "mg_301000000004",
            "title": "Thomas Reed",
            "sec_idx": 5,
            "template": "person_dossier",
            "placement": "full_screen",
            "look": {"palette": "A"},
            "photos": {
                "person:Thomas Reed": {
                    "file": str((root / "photos" / "thomas_reed_boatyard.jpg").resolve()),
                    "credit": "",
                    "month": "",
                }
            },
            "content": {
                "subject": "Thomas Reed",
                "person_name": "Thomas Reed",
                "subtitle": "FORMER NIGHT CONTRACTOR  ·  AGE 41",
                "file_code": "",
                "badge": "UNVERIFIED ALIBI",
                "badge_phrase": "alibi",
                "rows": [
                    {"label": "WORKPLACE", "value": "FORMER NIGHT CONTRACTOR — WESTBROOK BOATYARD", "phrase": "night contractor"},
                    {"label": "VEHICLE", "value": "DARK PICKUP TRUCK", "phrase": "dark pickup truck"},
                    {"label": "ACCESS", "value": "HELD A BOATYARD GATE KEYCARD", "phrase": "gate keycard"},
                    {"label": "ALIBI", "value": "UNVERIFIED ALIBI", "phrase": "unverified alibi"},
                ],
            },
        },
        # 5. Chapter 7 -> 09 · Forensic SMS / Phone Extraction
        {
            "id": "mg_301000000005",
            "title": "Cellebrite Phone Extraction",
            "sec_idx": 6,
            "template": "message_thread",
            "placement": "full_screen",
            "look": {"palette": "A"},
            "content": {
                "exhibit": "",
                "title_top": "CELLEBRITE",
                "title_bottom": "EXTRACTION",
                "thread_header": "RECOVERED TEXT MESSAGES",
                "lead_status": "RECOVERING DELETED TEXT MESSAGES",
                "tool": "FORENSIC CELLEBRITE PHONE EXTRACTION",
                "tool_phrase": "Cellebrite",
                "device": "DANA WHITFIELD'S DEVICE",
                "device_phrase": "Whitfield's device",
                "messages": [
                    {"side": "in", "sender": "THOMAS REED", "time": "10:44 PM", "body": "Meet me by the north ramp tonight.", "phrase": "10:44"},
                    {"side": "out", "sender": "DANA WHITFIELD", "time": "10:47 PM", "body": "Stop texting me Thomas, I am driving straight home.", "phrase": "10:47"},
                ],
                "alert": "",
            },
        },
        # 6. Chapter 8 -> 05 · Evidence Analysis (+ Lake Corrie Boat Ramp side-scan photo)
        {
            "id": "mg_301000000006",
            "title": "Boat Ramp Evidence",
            "sec_idx": 7,
            "template": "evidence_analysis",
            "placement": "full_screen",
            "look": {"palette": "A"},
            "photos": {
                "place:Lake Corrie Boat Ramp": {
                    "file": str((root / "photos" / "lake_corrie_ramp.jpg").resolve()),
                    "credit": "",
                    "month": "",
                }
            },
            "content": {
                "kicker": "EVIDENCE ANALYSIS",
                "title": "BOAT RAMP & LAKEVIEW ROAD",
                "place": "Lake Corrie Boat Ramp",
                "evidence": [
                    {"code": "E01", "title": "SURVEILLANCE FOOTAGE", "description": "Pickup truck headed to the boat ramp", "status": "", "phrase": "pickup truck", "status_phrase": "boat ramp"},
                    {"code": "E02", "title": "WHITFIELD'S PHONE", "description": "Recovered from the lake by deputies", "status": "RECOVERED", "phrase": "recovered", "status_phrase": "from the lake"},
                    {"code": "E03", "title": "DRIVER'S DOOR FINGERPRINTS", "description": "Matched to Thomas Reed", "status": "MATCHED TO REED", "phrase": "Fingerprints", "status_phrase": "matched to Thomas Reed"},
                ],
                "connections": [
                    {"title": "BOAT RAMP", "detail": "Pickup truck headed to ramp", "phrase": "headed to the boat ramp"},
                    {"title": "LAKEVIEW ROAD", "detail": "Man walked from ramp", "terminal": True, "phrase": "walked to Lakeview Road"},
                ],
            },
        },
        # 7. Chapter 9 -> 10 · Location & Travel Window (transparent footage overlay over S03.mp4)
        {
            "id": "mg_301000000007",
            "title": "Westbrook to Lake Corrie",
            "sec_idx": 8,
            "template": "location_distance",
            "placement": "overlay",
            "look": {"palette": "A", "background": "footage", "dim": 0.64},
            "content": {
                "corridor": "WESTBROOK TAVERN TO LAKE CORRIE",
                "miles": 19.6,
                "minutes": 28,
                "stops": [
                    {"title": "WESTBROOK TAVERN", "sub": "CLAIMED BAR TAB", "phrase": "Westbrook Tavern"},
                    {"title": "19.6-MILE ROUTE", "sub": "28-MINUTE DRIVE", "phrase": "19.6 miles"},
                    {"title": "LAKE CORRIE RAMP", "sub": "TRUCK ON CAMERA · 14 MIN LATER", "phrase": "near the ramp"},
                ],
                "route_end_phrase": "28-minute drive",
                "discrepancy": "28-MINUTE DRIVE REQUIRED  ·  TRUCK ON CAMERA 14 MINUTES AFTER BAR TAB",
                "discrepancy_phrase": "14 minutes",
            },
        },
        # 8. Chapter 10 -> 03 · Conflicting Accounts
        {
            "id": "mg_301000000008",
            "title": "Conflicting Accounts",
            "sec_idx": 9,
            "template": "conflicting_accounts",
            "placement": "full_screen",
            "look": {"palette": "A"},
            "content": {
                "kicker": "",
                "title": "CONFLICTING ACCOUNTS",
                "verified_label": "DEFENSE ACCOUNT",
                "first_speaker": "Paul Danner · Defense Attorney",
                "first_account": "Reed was with two friends at a bar in Westbrook.",
                "left_phrase": "Reed was with two friends",
                "conflicting_label": "HOMICIDE INVESTIGATION",
                "second_speaker": "Detective Lena Cruz",
                "second_account": "Reed was alone at the boat ramp that night.",
                "right_phrase": "Reed was alone at the",
                "highlights": ["alone at the boat ramp", "bar in Westbrook"],
            },
        },
        # 9. Chapter 11 -> 11 · Financial / Policy Money Trail
        {
            "id": "mg_301000000009",
            "title": "$14,800 Bank Movements",
            "sec_idx": 10,
            "template": "financial_trail",
            "placement": "full_screen",
            "look": {"palette": "B"},
            "content": {
                "exhibit": "SUBPOENAED BANK RECORDS",
                "headline": "FORENSIC ACCOUNTING",
                "total_value": 14800,
                "total_label": "SUDDEN MOVEMENTS",
                "total_phrase": "14,800",
                "nodes": [
                    {"date": "MARCH 2", "title": "CASH WITHDRAWAL", "sub": "", "amount": "$4,200", "phrase": "4,200"},
                    {"date": "", "title": "BODY-SHOP PAYMENT", "sub": "", "amount": "$3,100", "phrase": "3,100"},
                    {"date": "DAYS LATER", "title": "WIRE TRANSFER", "sub": "", "amount": "$7,500", "phrase": "7,500"},
                ],
                "finding": "$14,800 IN SUDDEN MOVEMENTS UNCOVERED BY FORENSIC ACCOUNTING",
                "finding_phrase": "days later",
            },
        },
        # 10. Chapter 12 -> 06 · Case Turning Point (+ Thomas Reed high-contrast custody photograph)
        {
            "id": "mg_301000000010",
            "title": "August 14 Arrest",
            "sec_idx": 11,
            "template": "case_turning_point",
            "placement": "full_screen",
            "look": {"palette": "A"},
            "photos": {
                "person:Thomas Reed": {
                    "file": str((root / "photos" / "thomas_reed_custody.jpg").resolve()),
                    "credit": "",
                    "month": "",
                }
            },
            "content": {
                "question": "",
                "pivot_date": "AUG 14",
                "year": "2025",
                "iso_date": "2025-08-14",
                "date_phrase": "August 14",
                "days": 164,
                "elapsed": "MORE THAN FIVE MONTHS",
                "incident": "KILLING",
                "who": "THOMAS REED",
                "event": "ARRESTED",
                "event_phrase": "arrested",
                "headline": "THOMAS REED ARRESTED",
                "status": "AT HIS HOME IN WESTBROOK",
                "person_name": "Thomas Reed",
                "subject_age": "41",
            },
        },
        # 11. Chapter 13 -> 04 · Legal Proceedings (+ Calder County Municipal Court photograph + $750,000 BOND stamp)
        {
            "id": "mg_301000000011",
            "title": "August 18 Bond Hearing",
            "sec_idx": 12,
            "template": "legal_proceedings",
            "placement": "full_screen",
            "look": {"palette": "A"},
            "photos": {
                "place:Calder County Municipal Court": {
                    "file": str((root / "photos" / "calder_courthouse.jpg").resolve()),
                    "credit": "",
                    "month": "",
                }
            },
            "content": {
                "court": "Calder County Municipal Court",
                "proceeding": "BOND HEARING  ·  AUGUST 18, 2025",
                "iso_date": "2025-08-18",
                "date_phrase": "August 18",
                "judge": "Magistrate Helen Ortiz",
                "defendant": "THOMAS REED",
                "charges": [
                    "Second-Degree Murder",
                    "Tampering With Evidence",
                ],
                "stamp": "HELD",
                "stamp_sub": "ON $750,000 BOND",
            },
        },
    ]

    seqs = []
    for sp in raw_specs:
        st_s, en_s, src_txt = win_s(sp["sec_idx"])
        seqs.append({
            "id": sp["id"],
            "title": sp["title"],
            "template": sp["template"],
            "start_s": st_s,
            "end_s": en_s,
            "enabled": True,
            "approved": True,
            "placement": sp["placement"],
            "look": sp["look"],
            "photos": sp.get("photos") or {},
            "source_text": src_txt,
            "narration_passage": src_txt,
            "content": sp["content"],
            "sfx_enabled": True,
            "sfx_gain_db": 0.0,
        })

    project["motion_graphics"] = {
        "enabled": True,
        "mode": "auto",
        "placement": "automatic",
        "frequency": "detailed",
        "design": {
            **copy.deepcopy(mg.DEFAULTS["design"]),
            "episode_theme": "classic",
            "vary": True,
        },
        "sequences": seqs,
        "suggestions": [],
    }
    # Build full storyroom-kit items, word-synced element reveals, photo bindings, and procedural sfxlib cues
    refreshed = KB.refresh_sequence_handoffs(seqs, project, root, fps=FPS)
    photos_by_id = {sp["id"]: sp.get("photos") or {} for sp in raw_specs}
    titles_by_id = {sp["id"]: sp["title"] for sp in raw_specs}
    for s in refreshed:
        if s["id"] in titles_by_id:
            s["title"] = titles_by_id[s["id"]]
        explicit_ph = photos_by_id.get(s["id"]) or {}
        if explicit_ph:
            s["photos"] = explicit_ph
            if isinstance(s.get("kit_item"), dict):
                s["kit_item"]["photos"] = {**(s["kit_item"].get("photos") or {}), **explicit_ph}

    refreshed = KB.refresh_sequence_handoffs(refreshed, project, root, fps=FPS)
    for s in refreshed:
        if s["id"] in titles_by_id:
            s["title"] = titles_by_id[s["id"]]
    project["motion_graphics"]["sequences"] = refreshed
    bundle = KB.export_project_kit_bundle(project, root, fps=FPS)
    project["motion_graphics"] = mg.settings(project)
    project["updated"] = time.time()
    (root / "project.json").write_text(json.dumps(project, indent=2, ensure_ascii=False), encoding="utf-8")

    # Verify Picture Cards (`person_overlays`) + all 11 Motion Graphics
    import person_overlays as PO
    po_plan = PO.plan(project, root, plan)
    print(f"    -> Picture Cards scheduled ({len(po_plan['windows'])}):")
    for w in po_plan["windows"]:
        print(f"       [{w['start_ms']/1000:6.2f}s .. {w['end_ms']/1000:6.2f}s] Picture Card: {w['name']}")

    print(f"    -> Motion Graphics scheduled ({len(project['motion_graphics']['sequences'])} / 11 categories):")
    for s in project["motion_graphics"]["sequences"]:
        bg_mode = (s.get("style") or {}).get("background", "own")
        ph_keys = list((s.get("kit_item") or {}).get("photos", {}).keys())
        print(f"       [{s['start_s']:6.2f}s .. {s['end_s']:6.2f}s] {s['template']:24s} bg={bg_mode:8s} photos={ph_keys} sfx={len(s.get('sfx_events') or [])}")

    print("5/6 Rendering full 3:00.00 (180.000s) 1920x1080 24fps documentary via documentary_final_renderer...")
    final_proj_mp4 = root / "renders" / "final-1080p-3min-full-showcase.mp4"
    final_proj_mp4.unlink(missing_ok=True)
    result = render_documentary(
        root, project, plan, final_proj_mp4, 1920, 1080,
        progress=lambda done, tot: print(f"    [render piece {done}/{tot}]"),
    )
    demo_out = REPO / "demos" / "motion_graphics" / "test_run_3min_dana_whitfield_1080p.mp4"
    shutil.copy2(final_proj_mp4, demo_out)

    print("6/6 Pre-warming documentary audio preview + Studio MP4 & Program Monitor WebM/MP4 streams...")
    import documentary_audio as DA
    p_disk = json.loads((root / "project.json").read_text(encoding="utf-8"))
    plan_disk = json.loads((root / "documentary_plan.json").read_text(encoding="utf-8"))
    DA.JOBS.pop(pid, None)
    DA.start(root, p_disk, plan_disk, lambda *_: True)
    for _ in range(120):
        st_da = DA.status(pid, root)
        if st_da.get("status") in ("done", "error"):
            print(f"    -> documentary_audio status: {st_da.get('status')} ({st_da.get('output', st_da.get('detail', ''))})")
            break
        time.sleep(0.25)

    out_dir = root / ".cache" / "motion-graphics-previews"
    shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    settings_disk = mg.settings(p_disk)
    for seq in (p_disk.get("motion_graphics") or {}).get("sequences") or []:
        design = {
            **settings_disk["design"], **(seq.get("design") or {}),
            "offset_x": seq.get("offset_x", 0.0),
            "offset_y": seq.get("offset_y", 0.0),
            "box_scale": seq.get("scale", 1.0),
        }
        sequence = mr.build_spec_sequence(seq, p_disk, root)
        sfx_tag = json.dumps({
            "g": settings_disk.get("sfx"),
            "e": seq.get("sfx_enabled", True),
            "db": seq.get("sfx_gain_db", 0.0),
            "ev": seq.get("sfx_events"),
        }, sort_keys=True, default=str)
        for for_mon in (False, True):
            cur_sig = mr.sequence_signature(sequence, design, Fraction(15, 1), 854, 480,
                                            sfx_tag=sfx_tag + ("|mon" if for_mon else ""))
            ext = "webm" if (for_mon and sequence.meta.get("transparent")) else "mp4"
            out_file = out_dir / f"{seq['id']}-{cur_sig}.{ext}"
            sig_file = out_file.with_suffix(".sig")
            if not out_file.is_file():
                mr.preview_video(sequence, design, Fraction(15, 1), 854, 480, out_file,
                                 seq_spec=seq, global_sfx=settings_disk.get("sfx"),
                                 project=p_disk, root=root, for_monitor=for_mon)
                sig_file.write_text(cur_sig, encoding="utf-8")

    elapsed = time.monotonic() - t_begin
    print(f"\n[DONE in {elapsed:.1f}s]")
    print(f"  Output MP4 : {demo_out} ({demo_out.stat().st_size / (1024 * 1024):.2f} MB)")
    print(f"  Render Meta: frames={result['frames']}, fps={result['fps']}, duration_s={result['duration_s']:.3f}s, audio_s={result['audio_duration_s']:.3f}s, person_overlays={result['person_overlays']}")
    print(f"  Kit Export : {bundle['edl_path']}")


if __name__ == "__main__":
    main()
