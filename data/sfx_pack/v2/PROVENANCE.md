# Storyroom SFX pack v2 - provenance

115 sounds: 84 engine originals, 0 reference extractions, 31 recovered individuals.

## What was wrong in v1

- 16 files were called "extracted from the original cinematic motion graphics design". They are byte-identical to Storyroom_Clean_SFX_Samples.zip, whose own README says they are synthesized approximations. They are not in v2, and they no longer ship anywhere: `data/cinematic_sfx/` has been rebuilt from the reference videos (see `data/cinematic_sfx/extraction.md`).
- 2 complete 180-second documentary stems were listed as ordinary sounds. They are not in v2; the individual effects that isolate cleanly from them are, under "Recovered from Stems".

## Recovered individuals

- doc_stem-6163513908e3cb8110b91706.wav (sha256 9558c99f3ffefeb2...): 53 runs, 26 kept, 27 excluded.
- doc_stem-dc1b66b3ae4908d657f2b849.wav (sha256 5e09504ea40ba400...): 52 runs, 26 kept, 26 excluded.

Excluded material (never repackaged as short effects):
- 13.69-13.85 s: speech_like_modulation
- 18.45-18.61 s: speech_like_modulation
- 47.16-47.60 s: speech_like_modulation
- 51.77-52.26 s: speech_like_modulation
- 54.58-54.98 s: speech_like_modulation
- 66.00-66.17 s: speech_like_modulation
- 69.17-69.33 s: speech_like_modulation
- 70.60-70.77 s: speech_like_modulation
- 72.12-72.28 s: speech_like_modulation
- 72.52-74.11 s: music_bed_low_frequency
- 91.09-93.24 s: music_bed_low_frequency
- 94.40-95.34 s: speech_like_modulation
- 97.27-97.49 s: speech_like_modulation
- 97.56-98.92 s: music_bed_low_frequency
- 100.68-102.74 s: too_long_for_a_short_effect
- 107.69-107.86 s: speech_like_modulation
- 110.89-111.05 s: speech_like_modulation
- 116.44-120.01 s: music_bed_low_frequency
- 125.35-125.53 s: speech_like_modulation
- 127.01-130.75 s: music_bed_low_frequency
- 145.98-147.41 s: music_bed_low_frequency
- 147.62-152.87 s: music_bed_low_frequency
- 154.31-157.56 s: music_bed_low_frequency
- 165.42-165.66 s: speech_like_modulation
- 170.84-171.07 s: speech_like_modulation
- 171.98-172.21 s: speech_like_modulation
- 178.36-178.85 s: speech_like_modulation
- 13.69-13.85 s: speech_like_modulation
- 18.45-18.61 s: speech_like_modulation
- 47.16-47.60 s: speech_like_modulation
- 51.77-52.22 s: speech_like_modulation
- 54.58-54.98 s: speech_like_modulation
- 66.00-66.17 s: speech_like_modulation
- 69.17-69.33 s: speech_like_modulation
- 70.60-70.77 s: speech_like_modulation
- 72.12-72.28 s: speech_like_modulation
- 72.52-74.11 s: music_bed_low_frequency
- 94.40-95.34 s: speech_like_modulation
- 97.27-97.46 s: speech_like_modulation
- 97.56-98.92 s: music_bed_low_frequency
- 100.68-102.78 s: too_long_for_a_short_effect
- 107.69-107.86 s: speech_like_modulation
- 110.89-111.05 s: speech_like_modulation
- 116.44-120.01 s: music_bed_low_frequency
- 125.35-125.53 s: speech_like_modulation
- 127.01-130.75 s: music_bed_low_frequency
- 145.98-147.41 s: music_bed_low_frequency
- 147.62-152.87 s: music_bed_low_frequency
- 154.31-157.56 s: music_bed_low_frequency
- 165.42-165.66 s: speech_like_modulation
- 170.84-171.07 s: speech_like_modulation
- 171.98-172.21 s: speech_like_modulation
- 178.36-178.85 s: speech_like_modulation

## Checksums

Every entry’s checksum is fixed in `manifest_versions/manifest-v2.json`, which the editor never rewrites. A file that fails its checksum is replaced from the official release asset; it is never accepted by changing the manifest.

## Where the official pack is published today

The release **`sfx-pack-v2`** exists and points at the branch that carries the pack, but
its binary asset is **not yet uploaded**: GitHub's uploads service
(`uploads.github.com`) is unreachable from the environment this pack was built in, so
`https://github.com/Petfadd/storyroom-editor2026/releases/download/sfx-pack-v2/storyroom-sfx-pack-v2.zip`
returns 404 today.

What *is* true:

* the complete archive, `data/storyroom-sfx-pack-v2.zip` (15,191,838 bytes), is committed
  to the repository — not through Git LFS, so every clone carries the bytes;
* `data/sfx_pack/v2/` holds all 115 WAVs and both manifests, so a normal install has the
  full library and its immutable reference before anything is downloaded;
* Restore therefore succeeds offline from the bundle, and a download is only needed on an
  install whose pack folder was damaged or removed without the bundle.

To finish publishing, upload the asset once from a machine that can reach
`uploads.github.com`:

```
gh release upload sfx-pack-v2 data/storyroom-sfx-pack-v2.zip
```

No code change is needed: `SFX_PACK_RELEASE_URL` already points at that exact path, and
`download_repair_pack` verifies whatever it receives against the immutable reference
manifest, so it cannot install altered material even if the URL is wrong.
