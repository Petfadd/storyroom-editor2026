"""Build the shipped motion-graphics SFX library from the reference videos.

Run once by hand; the output is committed so a clean install needs no ffmpeg step at
startup. It writes `data/cinematic_sfx/` and its `manifest.json` with the real
extraction provenance for every file.

    python build_reference_sfx_library.py --videos <dir>
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

BASE = Path(__file__).resolve().parent
TARGET = BASE / 'data' / 'cinematic_sfx'
MANIFEST = TARGET / 'manifest.json'


def _read(path: Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        ch = w.getnchannels()
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    return raw.reshape(-1, ch)


def _write(path: Path, audio: np.ndarray) -> None:
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(audio.shape[1] if audio.ndim > 1 else 1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(pcm.tobytes())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--videos', required=True, help='directory holding the 11 reference MP4s')
    ap.add_argument('--keep-extracted', action='store_true')
    args = ap.parse_args()

    import imageio_ffmpeg
    ff = imageio_ffmpeg.get_ffmpeg_exe()

    from reference_sfx_roles import ROLES, SLOT_SOURCE

    work = BASE / '.cache' / 'reference-sfx'
    work.mkdir(parents=True, exist_ok=True)
    extracted_dir = work / 'extracted'
    report_json = work / 'extracted.json'

    cmd = [sys.executable, str(BASE / 'scripts' / 'extract_reference_sfx.py'),
           '--videos', args.videos, '--out', str(extracted_dir),
           '--ffmpeg', ff, '--json', str(report_json)]
    subprocess.run(cmd, check=True)

    report = json.loads(report_json.read_text(encoding='utf-8'))
    rejected = {(r.get('video'), round(r.get('start_s', -1), 2)): r['reason']
                for r in report.get('rejected', [])}

    TARGET.mkdir(parents=True, exist_ok=True)
    kept = []
    for entry in report['sounds']:
        src = extracted_dir / entry['file']
        dest = TARGET / entry['file']
        shutil.copy2(src, dest)
        stem, index = entry['file'].rsplit('__', 1)
        index = int(index.split('.')[0])
        role, description = ROLES.get(stem, {}).get(index, ('cue', 'reference cue'))
        kept.append({
            'file': entry['file'],
            'category': 'Motion Graphics · Reference',
            'event': description,
            'role': role,
            'duration_seconds': entry['duration_s'],
            'origin': ('extracted from the motion-graphics reference videos; '
                       'isolated from the demo audio, not synthesised'),
            'source_video': entry['source_video'],
            'source_start_s': entry['source_start_s'],
            'source_end_s': entry['source_end_s'],
            'bed_dbfs': entry['bed_dbfs'],
            'centroid_hz': entry['centroid_hz'],
            'flatness': entry['flatness'],
            'attack_ms': entry['attack_ms'],
            'peak_dbfs': entry['peak_dbfs'],
            'trigger': 'animation keyframe',
            'default_gain_db': -18,
        })

    MANIFEST.write_text(json.dumps(kept, indent=1), encoding='utf-8')

    # Drop the old synthesized approximations first: they were never the reference
    # sound, and nothing may survive that is not in this build's manifest.
    by_file = {k['file']: k for k in kept}
    stale = [p for p in TARGET.glob('*.wav') if p.name not in by_file]
    for p in stale:
        p.unlink()

    # One deterministic file per slot the app's defaults table asks for.
    
    slots = {}
    missing = []
    for slot, filename in sorted(SLOT_SOURCE.items()):
        if filename not in by_file:
            missing.append((slot, filename))
            continue
        audio = _read(TARGET / filename)
        slot_path = TARGET / f'slot_{slot}.wav'
        _write(slot_path, audio)
        slots[slot] = {'file': f'slot_{slot}.wav', 'from': filename,
                       'duration_seconds': round(len(audio) / 48000, 3)}
    (TARGET / 'slots.json').write_text(json.dumps(slots, indent=1), encoding='utf-8')

    print(f'library: {len(kept)} cues in {TARGET}')
    print(f'slots:   {len(slots)} slot_*.wav in {TARGET}')
    if missing:
        print(f'MISSING SLOT SOURCES: {missing}')
    print(f'removed {len(stale)} stale wav files from {TARGET}')
    # slot_ files are generated after the sweep, never swept
    return 0 if not missing else 1


if __name__ == '__main__':
    raise SystemExit(main())
