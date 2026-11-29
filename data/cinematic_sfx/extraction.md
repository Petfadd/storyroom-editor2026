# Motion-graphics SFX: where these files come from

These files are **extracted from the reference demo videos**, not synthesized.

## Source

`motion_graphics_reference_videos/` — the 11 MP4 demos, tracked in this repository so the
provenance stays checkable (`motion_graphics_reference_videos.zip` is the same set).

Each demo lays its cues out as discrete events over a near-silent bed. Measured bed
level between events: **-55 to -67 dBFS**. That separation is what makes an exact cut
possible: there is no music or narration bed to filter out.

## Method

`scripts/extract_reference_sfx.py`:

1. decodes each video at 48 kHz,
2. finds events above a threshold derived from the file's own envelope,
3. **refuses a whole video** whose bed is louder than -50 dBFS, because a continuous
   soundtrack cannot be cut apart honestly,
4. drops a cue that repeats an earlier one (waveform NCC > 0.80),
5. rejects the voice in the 911 transcript demo by measurement — sustained, slow
   attack, noise-flat, syllable-rate modulation — not by name.

59 events were found; **49 unique cues** are shipped; 10 were rejected (9 duplicates,
1 voice). The rejected list with reasons is in `extraction.json`.

## Verified, not asserted

Every shipped file is re-checked against its source video by normalised cross-
correlation over the whole video, and must land within 0.20 s of the timecode in
`manifest.json`. `tests/test_reference_sfx_extraction.py` re-extracts a cue from the
video at test time and requires the shipped bytes to match, so a manifest that only
*claims* extraction cannot pass.

## Roles

`reference_sfx_roles.py` maps each cue to the role it plays in its demo (panel entry,
tick, card pop, sweep, impact, …), from where it sits in the animation and what it
sounds like. `slots.json` records which cue fills each slot the editor's event table
plays.

## Rebuilding

    python build_reference_sfx_library.py --videos motion_graphics_reference_videos

The command is run by hand and its output committed, so a clean install needs no
ffmpeg step at startup.
