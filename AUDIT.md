# Full audit — Storyroom V31, branch `arena/313a74d8-storyroom-editor2026`

Audited at HEAD `4a0c6a8` (then two fixes added: `72b0737`, `27723f6`).
Every finding below was produced by running the code, not by reading it.

## Verdict in one line

The pack, its provenance and its restore path are sound and now provably so. Two
real SFX defects were found and fixed in this audit. One requirement — publishing a
downloadable release asset — cannot be completed from this sandbox. Everything else
that fails was already failing before this branch started.

---

## Requirement-by-requirement verdict

| # | Requirement | Verdict | Evidence |
|---|---|---|---|
| 1 | Sounds recovered from the reference sources, exact and provable | **PASS** | 31/31 documentary stem recoveries verify at their cited offset (NCC > 0.9); 49/49 motion-graphics cues verify against their source video (NCC > 0.95), and a test re-extracts one at test time. |
| 2 | No duplicated or leftover files shipped | **PASS** | The 16 synthesized files are deleted and `data/cinematic_sfx/` is rebuilt from the reference videos (49 cues, 9 duplicates rejected). `Storyroom_Clean_SFX_Samples.zip` remains at the repo root as an artifact, unreferenced by the app. |
| 3 | Supplier library usable in the editor | **PASS** | 115 sounds, every one `verify_state 'ok'`; one flat searchable list, category filter, preview, drag and "+" placement all round-trip through the live API. |
| 4 | Published pack downloadable | **BLOCKED** | Release `sfx-pack-v2` exists (id 461948021) with **0 assets**. Uploads are impossible from this sandbox; the zip is fully in git (15 191 838 B, no LFS) as the fallback. |
| 5 | Six approved animated name-label designs | **PASS** | `scripts/verify_name_labels_in_documentary.py --keep` PASSED: 630 export frames, all six designs land in their own window, own-ink 13.3–28.6 vs next-best 55.3–80.0, **0 stray-ink frames**. Contact sheet committed. |
| 6 | Claims proven by a real render / test | **PASS (now)** | Two claims that were only true by accident were found here and are now measured by tests that fail when the fix is reverted (F1, F2). |
| 7 | Review matches the export | **PASS** | When `fitted_beats` exists the review *is* the export renderer at low resolution; the app marks the cut-only review stale in that case. Label parity and SFX placement are measured, not assumed. |
| 8 | No regressions | **PASS** | 41 failing lines vs 51 at baseline `dc035bd`; `comm -13` is empty — no test fails here that passed before. **10** baseline failures now pass. |

---

## Defects found in this audit, with fixes

### F1 — Placed timeline sounds vanished from the export *(fixed)*

**Severity: high.** The export called the SFX mixer only when motion graphics,
transition audio or name-label sound was on:

```python
if has_mg_sfx or has_tr_sfx or has_po_sfx:   # mixer only ran inside this
```

With all three off, a clip placed on the SFX timeline disappeared from the exported
film with no warning. Measured on a real export: clip/control high-band energy ratio
**0.99** (nothing there). After the fix: **12.54**.

It looked fine in testing because `name_label_engine` defaults `sfx_enabled` to
`True`, so the gate was open by accident — and closed the moment an editor turned
that off. A placed clip is an explicit choice, so the gate now opens for it directly
(`27723f6`, `tests/test_documentary_preview.py::ExportMixesPlacedClips…`).

### F2 — Adding one sound un-muted every silenced cue *(fixed)*

**Severity: high.** The SFX pane writes the whole timeline back on every edit, never
loaded `auto_overrides`, and sent `auto_overrides: {}` each time. Adding a single
clip therefore re-enabled every automatic cue the editor had deliberately muted.
Verified on the live server: storing two overrides, then doing what the pane did,
returned `auto_overrides: {}`.

The server and `set_project_sfx_timeline` were both correct — the damage was entirely
in the pane. It now loads the map and sends back what it read (`72b0737`).

### F3 — The synthesized approximations were live in the UI *(fixed)*

**Severity was: medium.** `motion_sfx.SFX_DIR` pointed at `data/cinematic_sfx/`, so the
sixteen synthesized approximations were what the app *played* for motion-graphics
accents. They were excluded from pack v2 and honestly labelled in their manifest, but
they were still the working sound.

**Fixed when the reference videos arrived.** All sixteen were measured against the
real events in the demos: **none of them matches any event** (waveform NCC −0.07 to
0.02), and several declared durations were wrong by more than an order of magnitude —
`06_turning_point_impact.wav` claims 0.46 s against a real 3.53 s impact.

`data/cinematic_sfx/` is now rebuilt from the videos: **49 unique cues** extracted from
**59 events**, every one re-verified against its source video at the recorded timecode.
The sixteen synthesized files are deleted, and a test fails if any untracked WAV
reappears in that directory. See `data/cinematic_sfx/extraction.md`.

---

## Pre-existing failures — not caused by this branch, not fixed here

41 failing lines. None of them pass at baseline. Three are worth someone's attention
because they are behavioural, not stale strings:

- **`test_final_readiness_integrity` (2)** — `person_overlays.plan()` returns a
  `(0, 5000)` portrait window over footage that the script says is on screen, and
  renders it. Confirmed with real pixels: a green portrait completely covers a red
  scripted video at 0.5–2.5 s. The default `contextual` mode protects this case, so
  it is not a live hole in the default path — but the test asserts a protection that
  this code path does not implement.
- **`test_multi_person_photo_sets` (1)** — 11 mention cues produce 11 separate
  windows instead of being merged, so a repeated name re-animates the card every
  0.5 s.
- **`test_cinematic`, `test_srt_voice_end`, `test_narration_end_tolerance_v15`** —
  these fail on stale expectations (assert 2 ffmpeg inputs, exact float equality),
  not on wrong output.

The remaining 35 are the same clusters as baseline: `test_timeline_sizing` (14,
`noise_reduction`/`normalize_loudness` keys the tests do not expect),
`test_immersive_11_categories_and_inspector` (6 errors), plus assorted
single-test source-text assertions.

---

## What is genuinely good and verified

- **Recovery provenance is real.** 31/31 recovered sounds match their stem at their
  cited offset. My earlier "19 suspect" list was a measurement artifact of a 5 ms
  search grid — with proper FFT normalised cross-correlation every one verifies.
- **The reference manifest is immutable.** `_verify_archive` checks the archive's own
  manifest *and* the approved reference checksums; a doctored archive is refused and
  `checksums_rewritten` is always 0.
- **Failure is honest.** A restore that cannot get the pack writes nothing and says
  so, listing each URL it tried.
- **The review and the export match** where it matters, and the app refuses to
  present a cut-only review as if it were the export renderer.
- **The reference video is not usable for extraction** and nothing pretends
  otherwise: `all-six-demos.mp4` has one stereo track whose channels correlate
  **0.998791** — the effects and narration are already mixed, so there is nothing to
  isolate. No code records a `reference_extraction` provenance.

---

## Recommended fix order

1. **Decide F3** — label or retire the 16 approximations. Only you can choose; it is
   the last known honesty gap in what the product plays.
2. **Publish the release asset** from a machine with normal internet access. The tag,
   the release and the code are all ready; only the binary upload is blocked here.
3. **Fix the two portrait-over-video behaviours** if portrait-over-footage is meant
   to be a supported mode — the code and its own tests disagree.

Everything else is either already fixed, blocked on the environment, or older than
this branch.
