# Storyroom Motion Graphics Engine (`storyroom-kit` · Casefile Studio v0.4.66)

## Overview

Storyroom Editor integrates the **`storyroom-kit` (`storyroom_kit.cinegfx` + `storyroom_kit.sfxlib`)** Casefile Studio v0.4.66 true-crime motion graphics and procedural sound engine natively into both the **Motion Graphics Studio UI** and the **final documentary renderer (`documentary_final_renderer.py`)**.

Every graphic renders 100% locally and offline (Windows 11 / Intel Core i7 / 16 GB RAM / AMD GPU compatible via bundled `imageio_ffmpeg` when system `ffmpeg`/`ffprobe` is absent), preserves all spoken narration, soundbites, cuts, and scene durations non-destructively, and restores the baseline timeline identically when Motion Graphics is toggled off.

---

## Architecture & Module Map

| Module | Role |
|---|---|
| `storyroom-kit/storyroom_kit/cinegfx/` | Byte-identical Casefile Studio v0.4.66 visual composition engine (`findings`, `timeline`, `contradiction`, `legal`, `digital`, `turning`, `draw`, `looks`, `anim`, `core`) + bundled archival typography (`fonts/`). |
| `storyroom-kit/storyroom_kit/sfxlib.py` | Byte-identical Casefile Studio procedural stereo 48 kHz sound engine (78 physical/mechanical sound recipes: mechanical clicks, paper handling, court gavel/stamps, telemetry ticks, ink/underline strokes, atmospheric rooms). |
| `storyroom-kit/storyroom_kit/{media,export,timings}.py` | Offline FFmpeg/WAV/alpha export & SRT/word-timing alignment adapted to fall back automatically to `imageio_ffmpeg` without requiring system `ffprobe`. |
| `kit_bridge.py` | Bidirectional bridge between Storyroom Editor projects and `storyroom-kit`: maps the 6 editor categories `<->` `cinegfx` categories, converts structured content `<->` `kit_item` payloads (`fields` / `fields_edited`), maps `offset_x`/`offset_y`/`scale` to `look.place`, stages verified People/project photos into `sources.json` slots without inventing credits or stock images, computes back-to-back handoffs (`cut` / `cut_fade`), and exports `plan.json`, `placements.csv`, and `timeline.edl`. |
| `motion_sync.py` | Builds piecewise narration-clock `<->` master-timeline-clock mappings around inserted `ORIGINAL_AUDIO` soundbites so word/sentence reveals land on the exact master film frame and never bridge across soundbites. |
| `motion_sfx.py` | Unified 94-cue sound library (`78` procedural `sfxlib:<id>` recipes + `16` `data/cinematic_sfx/*.wav` samples), frame-exact cue scheduling (`G.cues`), speech-aware ducking under active narration, `-1.5 dBFS` true-peak safety ceiling, and complete silence inside protected soundbite windows. |
| `motion_render.py` | Renders `storyroom-kit` `cinegfx` RGBA frames (`G.build` + `G.frame`), caches lossless `yuva420p` FFV1 `.mkv` overlay assets (`motion-graphics-kit-v8`), generates fast 854×480 proxy previews with synced SFX, builds FFmpeg overlay filtergraphs, and reports `hidden_caption_spans`. |
| `motion_graphics.py` | Script/SRT analysis (`suggest_sequences` & `regenerate_sequence` backed by `kit_bridge`), factual/legal guardrails, sensitive-passage & CTA exclusions, and sequence schema validation (`mg_<12hex>` and `cg<10hex>` IDs). |
| `documentary_final_renderer.py` | Composites active motion graphics over the master documentary timeline, suppresses burned-in captions/ASS subtitles while `hide_captions` graphics are on screen (without mutating stored SRT files), and mixes synced SFX into the master audio track. |
| `kit_extensions.py` | Registers extended True-Crime categories `07..11` (`person_dossier`, `audio_transcript`, `message_thread`, `location_distance`, `financial_trail`) + Episode Theme presets with strict narrative detectors and adaptive `border`/`line` colour-role support. |
| `motion_adaptive.py` | Context-Aware Adaptive Cinematic Design Engine + Hybrid Producer Manual Styling system: 16 WCAG-verified 8-role editorial palettes, real B-roll/photo environmental luminance & colour-temperature sampler, 13 supersampled vector icons, 7 procedural archival/forensic textures, 5 photo grading treatments, anti-repetition episode planner, deterministic shuffle, manual HEX/role overrides, sequence lock, styling undo stack, and single-sequence cache invalidation. |
| `static/motion_graphics.js` | Interactive Motion Graphics Studio UI with Episode Adaptive Styling controls, sequence swatch/icon/lock chips + quick `↻ Shuffle Palette`, Sequence Studio 8-role colour pickers + `#RRGGBB` HEX inputs, icon/texture/photo-grade selectors, Apply One / Apply All / Reset / Undo actions, and `sfxlib:<id>` audio auditioning. |

---

## All 11 True-Crime Categories (`01..11`)

| Code | Editor Template ID | `storyroom-kit` Key | Editorial Purpose |
|---|---|---|---|
| `01` | `investigative_findings` | `findings` | Multi-point official findings, investigator portrait slot, status pills, and attributed quote. |
| `02` | `chronological_timeline` | `timeline` | Chronological dated/timestamped sequence of events along a progressive axis. |
| `03` | `conflicting_accounts` | `contradiction` | Side-by-side comparison of two incompatible sworn accounts or alibis. |
| `04` | `legal_proceedings` | `legal` | Courtroom docket, formal charges, presiding judge/magistrate, and bond/ruling stamp. |
| `05` | `evidence_analysis` | `digital` | Physical/digital forensic exhibits, location scan slot, and linked evidence chain. |
| `06` | `case_turning_point` | `turning` | Major investigative pivot date, elapsed time counter, and custody/breakthrough headline. |
| `07` | `person_dossier` | `dossier` | Named subject/witness profile card with verified portrait slot and structured attribute rows. |
| `08` | `audio_transcript` | `transcript` | 911 / dispatch / wiretap verbatim callout with reactive waveform and word-by-word highlight. |
| `09` | `message_thread` | `messages` | Forensic phone extraction / SMS exchange with device metadata and timestamped bubbles. |
| `10` | `location_distance` | `location` | Tactical route corridor, mileage/drive-time counter, and alibi travel-window discrepancy. |
| `11` | `financial_trail` | `financial` | Subpoenaed ledger flow nodes, rolling dollar total, and forensic audit finding banner. |

---

## API Endpoints

- `GET /api/projects/<pid>/motion-graphics` — Current motion graphics state, `kit_catalog`, `adaptive_catalog` (16 palettes, 13 icons, 7 textures, 5 photo treatments, strategies, variation intensities), `undo_available`, verified photo choices, and 94-item SFX catalogue.
- `PATCH /api/projects/<pid>/motion-graphics` — Non-destructive update of global settings, adaptive design config, suggestions, or active timeline sequences (with targeted per-sequence cache invalidation).
- `POST /api/projects/<pid>/motion-graphics/styling` — Hybrid Producer Styling actions (`shuffle`, `reset_auto`, `sequence_override`, `apply_palette_all`, `lock`, `undo`) preserving exact narration/word/SFX sync and invalidating only affected sequence caches.
- `POST /api/projects/<pid>/motion-graphics/analyse` — Scalable multi-act narrative analysis avoiding active People Picture Cards, Channel CTAs, soundbites, cold opens, and sensitive grief/memorial passages.
- `POST /api/projects/<pid>/motion-graphics/regenerate` — Rebuilds a sequence's `storyroom-kit` payload, timings, handoffs, and SFX cues.
- `POST /api/projects/<pid>/motion-graphics/preview` & `GET .../preview/<stream_id>/stream` — Cancellable proxy preview MP4/WebM renderer with synced narration + `sfxlib` cues (pixel-identical to final FFV1 export).
- `POST /api/projects/<pid>/motion-graphics/export-plan` — Exports `plan.json`, `placements.csv`, and `timeline.edl` to `projects/<pid>/exports/motion-graphics/`.
- `GET /api/motion-graphics/sfx/<path:filename>` — Streams any `sfxlib:<id>` procedural cue or `.wav` sample on demand.

---

## Rebuilding Demo Reels & Running Tests

```bash
# Render all 6 standalone 1080p 24fps category demos + combined showcase reel
.venv/bin/python scripts/render_motion_graphics_demos.py

# Build Same-Category Adaptive Showcase (1080p) + 10:30 & 12:00 Long-Form Documentary Test Runs
.venv/bin/python scripts/build_10min_test_runs.py

# Run Storyroom Motion Graphics + Adaptive Design + Pixel-Parity & Sync Suite (19 tests)
.venv/bin/python -m unittest discover -s tests -p "test_motion_graphics_engine.py" -v
```
