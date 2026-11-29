# Motion graphics reference lock

The eleven MP4 videos in `motion_graphics_reference_videos/` are the **approved design
standard** for Storyroom's motion graphics. They are locked.

## What is locked

| Video | Defines | Size |
|---|---|---|
| `01_investigative_findings_demo.mp4` | `investigative_findings` | 2.69 MB |
| `02_chronological_timeline_demo.mp4` | `chronological_timeline` | 0.63 MB |
| `03_conflicting_accounts_demo.mp4` | `conflicting_accounts` | 0.71 MB |
| `04_legal_proceedings_demo.mp4` | `legal_proceedings` | 1.57 MB |
| `05_evidence_analysis_demo.mp4` | `evidence_analysis` | 1.09 MB |
| `06_case_turning_point_demo.mp4` | `case_turning_point` | 1.24 MB |
| `01_person_dossier_demo.mp4` | `person_dossier` | 2.52 MB |
| `02_audio_transcript_911_demo.mp4` | `audio_transcript` | 1.47 MB |
| `03_message_thread_demo.mp4` | `message_thread` | 1.18 MB |
| `04_location_distance_demo.mp4` | `location_distance` | 1.30 MB |
| `00_style_variation_showcase.mp4` | the six primary designs in alternate episode themes | 1.68 MB |

Each is registered in `reference_registry.json` with its category, version, SHA-256,
size, frame size, rate, duration and audio layout.

**`financial_trail` has no approved reference design.** The app can build it, but no
video defines it, so its appearance is not covered by this lock and must not be
described as approved.

## What the lock guarantees

- **The bytes do not change.** `reference_lock.verify()` compares every file with the
  SHA-256 recorded at lock time. Any edit, truncation or substitution is reported.
- **Nothing renders over them.** `reference_guard` refuses any write whose destination
  sits inside the locked folder, at the top of every public render entry point
  (`motion_render.preview_video`, `documentary_final_renderer.render`,
  `documentary_preview.build`) and in the ffmpeg helpers behind them.
- **They can always be put back.** `reference_restore.restore()` copies the original
  bytes from `data/reference_media/motion_graphics_reference_videos.zip` (shipped) or
  the repository-root archive, and **refuses any file that does not match the lock**, so
  a substituted archive cannot become the design standard.

```
GET  /api/motion-graphics/references          status, read-only
POST /api/motion-graphics/references/restore  put back what is missing
python reference_lock.py --lock               re-lock after an approved design change
python scripts/verify_reference_lock.py       check, exit 1 if anything moved
```

## What may change, and what may not

Approved to adapt to each documentary: names and designations, headings, dates, figures,
photographs and footage, contextual colours, narration sync and reveal timing.

Not permitted without explicit approval: animation movements and sequences, composition
and layout, text placement and hierarchy, picture and video placement, typography and
graphical elements, entrance and exit animations, camera movement, animation speed and
pacing, sound effects and their synchronisation.

## Proposal workflow

`scripts/compare_motion_reference.py` is the gate:

```
python scripts/compare_motion_reference.py --category evidence_analysis --render my.mp4
```

It reports four things separately, because they fail for different reasons:

| Check | Passing means |
|---|---|
| **layout** | the same grid cells carry content (element blocks, not wording) |
| **pacing** | the design animates on the same schedule, as a fraction of its own length |
| **sound sync** | cues land at the same instants relative to the animation |
| **duration** | reported, not failed — a different edit is legitimately a different length |

Run at equivalent settings: same template, same duration, same sound settings.

Different names, dates and photographs **pass** — that is the template doing its job. A
moved composition, a re-timed animation, or a stripped soundtrack **fail**.

### Known limitation

A uniform speed change (the whole design played 1.4× faster) is invisible when both
timelines are normalised. When the run time differs and the layout still matches, the
comparator says so in a note rather than passing silently, and instructs a visual check.

## Manual Motion Inspector adjustments

Inspector changes are stored per sequence in the project (`sequence['styling']`); the
template definition and the reference files are never modified. `reset_auto` clears the
override for the selected sequence and regenerates from the approved design, restoring
its original appearance.

## Rendering performance

Optimise caching, encoding and resource management only. The reference render is the
floor, not a target to trade against: if a change lets an export get faster by drawing
something simpler, it fails the gate above.
