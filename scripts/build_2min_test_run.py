#!/usr/bin/env python3
"""Build and render a complete 2-minute (120.000s) 1080p 24fps true-crime test documentary
through Storyroom Editor's full pipeline (`documentary_final_renderer` + `storyroom-kit` cinegfx + `sfxlib`),
including a real `DOCUMENTARY SOUND BITE` handoff + all 6 Casefile motion graphics categories.
"""
from __future__ import annotations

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
NARR_SECONDS = 116.5
TOTAL_SECONDS = NARR_SECONDS + BITE_SECONDS  # 120.000s (2:00.00)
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
    fade = int(0.018 * SR)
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
            if idx - q0 >= 14:
                mid_s = (q0 + idx) * 0.005
                if 0.5 < mid_s < dur_s - 0.5:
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
            if dist < 2.4 and dist - 0.01 * vlen < best_score:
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


def mux_dispatch_bite_into_s02(s02_mp4: Path, bite_wav: Path, bite_start_s: float = 35.0, bite_dur_s: float = 3.5) -> None:
    """Embed an authentic police-radio filtered dispatch soundbite onto S02.mp4 [35.0s..38.5s] using -c:v copy."""
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    bite_pcm = decode_mono_48k(bite_wav, 0.0, 3.35)
    n_bite = int(round(bite_dur_s * SR))
    full_s02 = np.zeros(42 * SR, dtype=np.float32)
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

    # Apply subtle police-dispatch radio bandpass EQ onto the embedded source audio track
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
    for sub in ("sources", "inputs", "renders", "reviews"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    # Clear stale preview/audio caches while preserving any identical FFV1 overlay cache
    shutil.rmtree(root / ".cache" / "motion-graphics-previews", ignore_errors=True)
    shutil.rmtree(root / "cache", ignore_errors=True)

    print("1/5 Preparing 4 cinematic 1080p 24fps documentary B-roll reels + embedded dispatch soundbite...")
    broll_specs = [
        ("S01.mp4", assets_dir / "broll_01_highway_rain.jpg", 42, 1),
        ("S02.mp4", assets_dir / "broll_02_dispatch_console.jpg", 42, -1),
        ("S03.mp4", assets_dir / "broll_03_cell_tower_fog.jpg", 42, 1),
        ("S04.mp4", assets_dir / "broll_04_courthouse_dawn.jpg", 42, -1),
    ]
    for name, jpg, dur_s, zdir in broll_specs:
        dst = root / "sources" / name
        if not dst.is_file() or dst.stat().st_size < 100_000:
            build_broll_clip(jpg, dst, duration_s=dur_s, zoom_dir=zdir)
        print(f"    -> {name} ready")
    mux_dispatch_bite_into_s02(root / "sources" / "S02.mp4", assets_dir / "dispatch_bite.wav", 35.0, BITE_SECONDS)
    print("    -> Embedded 4.000s archival dispatch soundbite onto S02.mp4 [00:00:35,000 --> 00:00:39,000]")

    print("2/5 Assembling 116.000s narration.wav + 4.000s soundbite = exact 120.000s (2:00) film...")
    sections = [
        ("Chapter 1 — Dana", "S01.mp4", decode_mono_48k(assets_dir / "ch01.wav", 0.0, 5.55), [
            "Nineteen-year-old Dana Whitfield was a nursing student at Calder Community College in Westbrook.",
        ]),
        ("Chapter 2 — The last night", "S01.mp4", decode_mono_48k(assets_dir / "ch02.wav"), [
            "On March 3, 2025, Dana Whitfield worked her last shift at the Pine Street Diner.",
            "At 10:12 that night, she closed out the register, deputies said.",
            "At 10:40, a parking-lot camera recorded her walking to her car.",
            "At 11:05, her phone connected to a cell tower near Lake Corrie.",
        ]),
        # <-- 4.000s DOCUMENTARY SOUND BITE (Calder County Dispatch) inserted right here! -->
        ("Chapter 3 — The search", "S02.mp4", decode_mono_48k(assets_dir / "ch03.wav", 9.78, None), [
            "On March 9, 2025, searchers found her body in the woods north of the lake; she had been killed.",
        ]),
        ("Chapter 4 — The investigation", "S02.mp4", decode_mono_48k(assets_dir / "ch04.wav"), [
            "The Calder County Sheriff's Office led the investigation.",
            "Sheriff Ray Okafor called two coworkers persons of interest.",
            "Okafor said deputies do not believe her mother's boyfriend was involved.",
            "Okafor added that Thomas Reed remains under investigation.",
            "Okafor described the killing as “a deliberate act by someone she knew.”",
        ]),
        ("Chapter 5 — The evidence", "S03.mp4", decode_mono_48k(assets_dir / "ch05.wav", 0.0, 17.28), [
            "Investigators obtained doorbell video from homes along Lakeview Road.",
            "Investigators said the footage showed a pickup truck headed to the boat ramp, then a man walked to Lakeview Road.",
            "Deputies recovered Whitfield's phone from the lake.",
            "Fingerprints on the driver's door were matched to Thomas Reed.",
        ]),
        ("Chapter 6 — Two accounts", "S03.mp4", decode_mono_48k(assets_dir / "ch06.wav"), [
            "Where Reed spent that night became the center of the case.",
            "Detective Lena Cruz said Reed was alone at the boat ramp that night.",
            "Defense attorney Paul Danner said Reed was with two friends at a bar in Westbrook.",
            "The two accounts could not both be true.",
        ]),
        ("Chapter 7 — The arrest", "S04.mp4", decode_mono_48k(assets_dir / "ch07.wav", 0.0, 13.08), [
            "The summer passed without an answer for the family.",
            "On August 14, 2025, deputies arrested 41-year-old Thomas Reed at his home in Westbrook.",
            "It had been more than five months since Whitfield was killed.",
        ]),
        ("Chapter 8 — In court", "S04.mp4", decode_mono_48k(assets_dir / "ch08.wav", 2.37, None), [
            "At a bond hearing on August 18, 2025, Reed appeared before Magistrate Helen Ortiz in Calder County Municipal Court.",
            "He was charged with second-degree murder and tampering with evidence.",
            "Ortiz ordered him held on $750,000 bond.",
        ]),
    ]

    speech_samples = sum(len(sec[2]) for sec in sections)
    remaining_samples = NARR_SAMPLES - speech_samples
    if remaining_samples < int(1.0 * SR):
        raise RuntimeError(f"Speech ({speech_samples / SR:.3f}s) exceeds {NARR_SECONDS}s narration budget!")

    lead_in_samples = int(0.35 * SR)
    tail_samples = int(0.65 * SR)
    gap_count = len(sections) - 1
    gap_samples = (remaining_samples - lead_in_samples - tail_samples) // gap_count

    rng = np.random.default_rng(2026)
    master_vo = rng.normal(0.0, 0.0006, size=NARR_SAMPLES).astype(np.float32)

    cursor = lead_in_samples
    srt_blocks = []
    md_lines = [
        "# The Last Timeline — Dana Whitfield",
        "",
        "**Recording date:** November 24, 2026.",
        "",
    ]
    narr_beats = []  # (sec_idx, src_name, narr_in_ms, narr_out_ms, text)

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
            # Snap pause boundary right after Chapter 2 (sec_idx == 1) to exact frame/ms grid for the soundbite!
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

    # Build production_script with Beat 003 as the 4.000s DOCUMENTARY SOUND BITE!
    src_offsets_ms = {"S01.mp4": 0, "S02.mp4": 0, "S03.mp4": 0, "S04.mp4": 0}
    beat_blocks = []
    beat_no = 1
    resuming_next = False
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
            # Insert the 4.000s archival radio dispatch soundbite at Lake Corrie boat ramp!
            bite_ms = int(round(BITE_SECONDS * 1000))
            beat_blocks.append(
                f"Beat: {beat_no:03d}\n"
                f"Type: DOCUMENTARY SOUND BITE\n"
                f"Narration State: PAUSED (Suspended at {fmt_tc_ms(nout_ms)})\n"
                f"Footage Audio: UNMUTED (100% Live Speech)\n"
                f"Video File: S02.mp4\n"
                f"Source IN: 00:00:35,000\n"
                f"Source OUT: 00:00:38,500\n"
                f"Duration: {fmt_tc_ms(bite_ms)}\n"
                f"Speaker: Calder County Radio Dispatch\n"
                f"On-screen Caption: CALDER COUNTY DISPATCH — MARCH 5, 2025\n"
            )
            beat_no += 1
            resuming_next = True

    markdown_script = "\n".join(md_lines)
    project = {
        "id": pid,
        "schema_version": 1,
        "title": "The Last Timeline — Dana Whitfield (2-Min Full Test Run)",
        "brief": "Calder County investigation into the disappearance and murder of 19-year-old nursing student Dana Whitfield.",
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
        "voiceover": {"path": "inputs/narration.wav", "name": "narration.wav", "duration": NARR_SECONDS, "revision": "v3"},
        "srt": {"blocks": srt_blocks, "name": "narration.srt"},
        "assets": [
            {
                "id": f"asset_s0{i}",
                "name": f"S0{i}.mp4",
                "original_name": f"S0{i}.mp4",
                "kind": "video",
                "path": f"sources/S0{i}.mp4",
                "duration": 42.0,
                "dimensions": [1920, 1080],
                "revision": "v3",
            }
            for i in range(1, 5)
        ],
        "people": [],
    }

    print("3/5 Preparing Storyroom documentary storyboard & planning all 6 storyroom-kit graphics...")
    project, plan = prepare(project, root, [], [], True, lambda _: True)
    plan["fade_out_s"] = 1.0
    (root / "documentary_plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    (root / "reviews" / "documentary_plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")

    project["motion_graphics"] = {"enabled": True, "frequency": "detailed"}
    kit_res = KB.suggest_sequences_with_kit(project, root, fps=FPS)
    seqs = kit_res["sequences"]

    for seq in seqs:
        # Clamp end_s cleanly inside the 120.0s film so the closing fade-out finishes smoothly
        if seq["end_s"] > TOTAL_SECONDS - 0.8:
            seq["end_s"] = round(TOTAL_SECONDS - 0.8, 3)
        # Showcase BOTH see-through ('footage') over moving B-roll AND opaque ('own') Casefile plates
        if seq["template"] in ("chronological_timeline", "case_turning_point"):
            seq["placement"] = "overlay"
            seq["look"] = {**(seq.get("look") or {}), "background": "footage", "dim": 0.64}
        seq["_kit_content_hash"] = ""

    seqs = KB.refresh_sequence_handoffs(seqs, project, root, fps=FPS)
    project["motion_graphics"]["sequences"] = seqs
    project["motion_graphics"]["suggestions"] = []
    project["motion_graphics"] = mg.settings(project)
    (root / "project.json").write_text(json.dumps(project, indent=2, ensure_ascii=False), encoding="utf-8")
    bundle = KB.export_project_kit_bundle(project, root, fps=FPS)

    cats = [s["template"] for s in project["motion_graphics"]["sequences"]]
    print(f"    -> {len(cats)} active storyroom-kit sequences: {cats}")
    for s in project["motion_graphics"]["sequences"]:
        bg_mode = (s.get("style") or {}).get("background", "own")
        print(f"       [{s['start_s']:6.2f}s .. {s['end_s']:6.2f}s] {s['template']:24s} bg={bg_mode:8s} cues={len(s.get('sfx_events') or [])}")

    print("4/5 Rendering full 2:00 (120.000s) 1920x1080 24fps documentary via documentary_final_renderer...")
    final_proj_mp4 = root / "renders" / "final-1080p-2min-test-run.mp4"
    final_proj_mp4.unlink(missing_ok=True)
    result = render_documentary(
        root, project, plan, final_proj_mp4, 1920, 1080,
        progress=lambda done, tot: print(f"    [render piece {done}/{tot}]"),
    )
    demo_out = REPO / "demos" / "motion_graphics" / "test_run_2min_dana_whitfield_1080p.mp4"
    shutil.copy2(final_proj_mp4, demo_out)

    print("5/5 Pre-warming Studio UI proxy previews...")
    out_dir = root / ".cache" / "motion-graphics-previews"
    out_dir.mkdir(parents=True, exist_ok=True)
    settings = project["motion_graphics"]
    for seq in settings["sequences"]:
        design = {
            **settings["design"], **(seq.get("design") or {}),
            "offset_x": seq.get("offset_x", 0.0),
            "offset_y": seq.get("offset_y", 0.0),
            "box_scale": seq.get("scale", 1.0),
        }
        sequence = mr.build_spec_sequence(seq, project, root)
        sfx_tag = json.dumps({
            "g": settings.get("sfx"),
            "e": seq.get("sfx_enabled", True),
            "db": seq.get("sfx_gain_db", 0.0),
            "ev": seq.get("sfx_events"),
        }, sort_keys=True, default=str)
        sig = mr.sequence_signature(sequence, design, Fraction(15, 1), 854, 480, sfx_tag=sfx_tag)
        out_mp4 = out_dir / f"{seq['id']}-{sig}.mp4"
        sig_path = out_mp4.with_suffix(".sig")
        mr.preview_video(sequence, design, Fraction(15, 1), 854, 480, out_mp4,
                         seq_spec=seq, global_sfx=settings.get("sfx"), project=project, root=root)
        sig_path.write_text(sig, encoding="utf-8")

    elapsed = time.monotonic() - t_begin
    print(f"\n[DONE in {elapsed:.1f}s]")
    print(f"  Output MP4 : {demo_out} ({demo_out.stat().st_size / (1024 * 1024):.2f} MB)")
    print(f"  Render Meta: frames={result['frames']}, fps={result['fps']}, duration_s={result['duration_s']:.3f}s, audio_s={result['audio_duration_s']:.3f}s")
    print(f"  Kit Export : {bundle['edl_path']}")


if __name__ == "__main__":
    main()
