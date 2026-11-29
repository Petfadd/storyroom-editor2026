"""The motion-graphics sounds must be the ones the reference videos actually play.

An earlier version shipped sixteen files named after the demo scenes but synthesized
from scratch: they were never in the videos, and their durations did not match what
the videos play. These tests hold the library to the reference.

The strongest test does not read the manifest at all. It re-extracts a cue straight
from the demo video and requires the shipped file to be the same audio, so a manifest
that merely *claims* extraction cannot pass.
"""
from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
CINEMATIC = ROOT / 'data' / 'cinematic_sfx'
MANIFEST = CINEMATIC / 'manifest.json'
VIDEOS = ROOT / 'motion_graphics_reference_videos'


def _read(path: Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        channels = w.getnchannels()
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    return raw.reshape(-1, channels)


def _manifest() -> list[dict]:
    return json.loads(MANIFEST.read_text(encoding='utf-8'))


def _reference_video(name: str) -> Path:
    for candidate in (VIDEOS / name, ROOT / 'motion_graphics_reference_videos' / name):
        if candidate.is_file():
            return candidate
    pytest.skip(f'reference video {name} is not present in this checkout')


def test_every_cue_declares_where_it_came_from():
    entries = _manifest()
    assert len(entries) >= 40, 'the reference library is missing'
    for entry in entries:
        assert entry.get('source_video', '').endswith('.mp4'), entry
        assert 'reference videos' in entry.get('origin', ''), entry
        assert entry['source_end_s'] > entry['source_start_s'] >= 0
        assert (CINEMATIC / entry['file']).is_file(), entry['file']


def test_no_synthesized_leftovers_survive():
    """Every WAV on disk is either a manifest cue or a generated slot file."""
    cues = {e['file'] for e in _manifest()}
    stray = [p.name for p in CINEMATIC.glob('*.wav')
             if p.name not in cues and not p.name.startswith('slot_')]
    assert stray == [], f'files with no provenance: {stray}'


def test_the_generated_slot_files_match_their_sources():
    slots = json.loads((CINEMATIC / 'slots.json').read_text(encoding='utf-8'))
    assert len(slots) >= 17
    for slot, info in slots.items():
        stem = info['from']
        assert (CINEMATIC / stem).is_file(), f'{slot} cites a missing source {stem}'
        produced = _read(CINEMATIC / f'slot_{slot}.wav').mean(axis=1)
        source = _read(CINEMATIC / stem).mean(axis=1)
        n = min(len(produced), len(source))
        assert n > 480, slot
        corr = float(np.corrcoef(produced[:n], source[:n])[0, 1])
        assert corr > 0.999, f'{slot} is not a copy of {stem} (NCC {corr:.4f})'


def test_the_shipped_audio_is_really_in_the_reference_video():
    """Re-extract a cue from the video and require the shipped file to match it.

    This is what makes the provenance checkable rather than asserted: the manifest
    could claim anything, but the samples have to be in the video at that timecode.
    """
    entry = next((e for e in _manifest()
                  if e['source_video'].startswith('01_investigative_findings_demo')), None)
    if entry is None:
        pytest.skip('reference library has no investigative-findings cue')
    video = _reference_video(entry['source_video'])
    import imageio_ffmpeg
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    tmp = Path('/tmp/_refcheck.wav')
    subprocess.run([ff, '-v', 'error', '-y', '-i', str(video), '-ar', '48000',
                    '-c:a', 'pcm_s16le', str(tmp)], check=True)
    video_audio = _read(tmp)
    shipped = _read(CINEMATIC / entry['file'])
    mono = shipped.mean(axis=1)
    mono = mono - mono.mean()
    n = len(mono)

    # search the whole video, not just the claimed offset
    source = video_audio.mean(axis=1)
    size = 1 << int(np.ceil(np.log2(len(source) + n)))
    cross = np.fft.irfft(np.fft.rfft(source, size) * np.fft.rfft(mono[::-1], size), size)[n - 1:len(source)]
    energy = np.convolve(source ** 2, np.ones(n), mode='valid')
    ncc = cross[:len(energy)] / np.sqrt(np.maximum(energy, 1e-12) * (mono ** 2).sum())
    best = int(np.argmax(ncc))
    assert float(ncc[best]) > 0.95, f'shipped audio is not in the video (best NCC {float(ncc[best]):.3f})'
    assert abs(best / 48000 - entry['source_start_s']) < 0.20, \
        f"shipped audio sits at {best / 48000:.3f}s, manifest says {entry['source_start_s']}s"


def test_the_extraction_rejects_a_video_that_is_all_music(tmp_path):
    """A continuous soundtrack has no silent bed, so nothing there may be cut out."""
    import imageio_ffmpeg
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    bed = tmp_path / 'music_bed.mp4'
    subprocess.run([ff, '-v', 'error', '-y',
                    '-f', 'lavfi', '-i', 'color=c=black:s=320x180:r=24:d=6',
                    '-f', 'lavfi', '-i', 'sine=frequency=220:duration=6:sample_rate=48000',
                    '-c:v', 'libx264', '-threads', '2', '-c:a', 'aac', '-shortest', str(bed)], check=True)
    out = tmp_path / 'out'
    out.mkdir()
    report = tmp_path / 'report.json'
    import sys
    script = ROOT / 'scripts' / 'extract_reference_sfx.py'
    subprocess.run([sys.executable, str(script),
                    '--videos', str(tmp_path), '--out', str(out),
                    '--ffmpeg', ff, '--json', str(report)], check=True,
                   capture_output=True)
    data = json.loads(report.read_text(encoding='utf-8'))
    assert data['sound_count'] == 0, 'a continuous tone was cut into cues'
    assert any('bed too loud' in r['reason'] for r in data['rejected'])
