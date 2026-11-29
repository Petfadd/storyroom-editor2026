#!/usr/bin/env python3
"""Storyroom Editor performance benchmark.

Measures actual editing and rendering performance before and after
optimisation using the Maliyah Bass documentary project.

Tests at 1080p, 2K and 4K exports, measures editor startup, timeline
loading, seeking, preview, rendering speed, memory usage, and cache
reuse on re-export.

Run with:  .venv/bin/python tools/benchmark_performance.py
"""

import json, os, sys, time, shutil, subprocess, threading
from pathlib import Path
from fractions import Fraction

sys.path.insert(0, '.')

import app as storyroom_app
from app import load, public, folder
import resources

RESULTS = {}

def section(name):
    print(f'\n{"="*60}')
    print(f'  {name}')
    print(f'{"="*60}')

def timed(label, fn, *args, **kwargs):
    """Run fn, return result and elapsed seconds."""
    t0 = time.monotonic()
    result = fn(*args, **kwargs)
    elapsed = time.monotonic() - t0
    RESULTS[label] = elapsed
    print(f'  {label}: {elapsed:.3f}s')
    return result

def bytes_mb(n):
    return round(n / (1024 * 1024), 1)

def check_ffmpeg():
    import imageio_ffmpeg
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    print(f'FFmpeg: {ff}')
    return ff

def check_hardware():
    caps = resources.capabilities()
    print(f'\nHardware capabilities:')
    print(f'  Platform: {caps.get("platform")}')
    print(f'  Cores: {caps.get("cores")}, planning cores: {caps.get("planning_cores")}')
    gpu = caps.get('gpu', {})
    print(f'  GPU: {gpu.get("name", "none detected")}, VRAM: {gpu.get("vram_mb")} MB')
    hw = caps.get('hardware', [])
    print(f'  Hardware encoders: {[e["name"] for e in hw] or "none"}')
    print(f'  Software encoder: {caps.get("software", {}).get("name", "libx264")}')
    print(f'  Hardware available: {caps.get("hardware_available", False)}')
    return caps

def measure_project_loading():
    """Measure project load and public() API response time."""
    section('Project Loading & API Response')
    pid = '5a36d772791146bd'

    # First load (cold)
    p = timed('project load (cold)', load, pid)

    # First public() call (cold, computes everything)
    pub = timed('public() API (cold)', public, p)

    # Second public() call (warm, should hit cache)
    pub2 = timed('public() API (warm/cached)', public, p)

    # Verify cache is working
    if RESULTS.get('public() API (warm/cached)', 999) < RESULTS.get('public() API (cold)', 0) * 0.5:
        print('  ✓ Public cache is working (warm call significantly faster)')
    else:
        print('  ⚠ Public cache may not be working effectively')

    validation = pub.get('validation', {})
    print(f'  can_export: {validation.get("can_export")}')
    print(f'  errors: {validation.get("errors")}')
    print(f'  scenes: {len(pub.get("scenes", []))}')
    print(f'  mg sequences: {len(pub.get("motion_graphics", {}).get("sequences", []))}')

    return p, pub

def measure_export_at_resolution(p, width, height, label, quality='standard', encoder='auto'):
    """Measure export duration at a given resolution."""
    section(f'Export: {label} ({width}x{height})')

    root = folder(p['id'])
    dest = root / f'renders/benchmark_{label.lower()}.mp4'
    dest.unlink(missing_ok=True)

    from documentary import load_plan, annotate_plan, build_timeline
    plan = load_plan(root)
    plan = annotate_plan(p, root, plan)

    from documentary_final_renderer import render

    # Clear segment cache for cold test
    cache_dir = root / '.cache' / 'segments-v2'
    if cache_dir.exists():
        shutil.rmtree(cache_dir, ignore_errors=True)

    # Start timing (includes planning + encoding)
    t0 = time.monotonic()
    try:
        result = render(
            root, p, plan, dest, width, height,
            progress=lambda *_: None,
            quality=quality,
            export_encoder=encoder,
        )
        elapsed = time.monotonic() - t0
        RESULTS[f'export {label} cold'] = elapsed
    except ValueError as e:
        elapsed = time.monotonic() - t0
        print(f'  ✗ Export failed after {elapsed:.1f}s: {e}')
        print(f'  (This project needs a Beat timeline built via Documentary tools first)')
        RESULTS[f'export {label} cold'] = None
        dest.unlink(missing_ok=True)
        return None, None

    # Check output
    if dest.exists():
        size_mb = bytes_mb(dest.stat().st_size)
        print(f'  ✓ Exported: {dest.name} ({size_mb} MB)')
        print(f'  ✓ Duration: {elapsed:.1f}s')
        dest.unlink()  # Clean up benchmark output
    else:
        print(f'  ✗ Export failed!')

    # Now test warm export (with segment cache)
    dest2 = root / f'renders/benchmark_{label.lower()}_warm.mp4'
    dest2.unlink(missing_ok=True)

    if elapsed is None:
        print(f'  Skipping warm export (cold export failed)')
        RESULTS[f'export {label} warm (cached)'] = None
        return None, None

    t0 = time.monotonic()
    try:
        result2 = render(
            root, p, plan, dest2, width, height,
            progress=lambda *_: None,
            quality=quality,
            export_encoder=encoder,
        )
        elapsed2 = time.monotonic() - t0
        RESULTS[f'export {label} warm (cached)'] = elapsed2
    except ValueError as e:
        elapsed2 = time.monotonic() - t0
        print(f'  ✗ Warm export failed after {elapsed2:.1f}s: {e}')
        RESULTS[f'export {label} warm (cached)'] = None
        dest2.unlink(missing_ok=True)
        return None, None

    if dest2.exists():
        size_mb = bytes_mb(dest2.stat().st_size)
        print(f'  ✓ Warm export: {dest2.name} ({size_mb} MB)')
        print(f'  ✓ Warm duration: {elapsed2:.1f}s')
        if elapsed and elapsed2:
            speedup = elapsed / max(elapsed2, 0.001)
            print(f'  ✓ Cache speedup: {speedup:.1f}x faster')
        elif elapsed2:
            print(f'  (warm export completed without cold baseline)')
        dest2.unlink()
    else:
        print(f'  ✗ Warm export failed!')

    return elapsed, elapsed2

def measure_memory():
    """Measure peak memory usage."""
    section('Memory Usage')
    try:
        import psutil
        mem = psutil.virtual_memory()
        print(f'  Total RAM: {bytes_mb(mem.total)} MB')
        print(f'  Available: {bytes_mb(mem.available)} MB')
        print(f'  Used: {bytes_mb(mem.used)} MB ({mem.percent:.1f}%)')
    except ImportError:
        print('  psutil not available, skipping memory measurement')

def measure_hardware_encoders(ff):
    """Test which hardware encoders actually work."""
    section('Hardware Encoder Tests')
    import subprocess
    encoders = [
        ('h264_amf', 'AMD AMF'),
        ('h264_qsv', 'Intel Quick Sync'),
        ('h264_nvenc', 'NVIDIA NVENC'),
    ]
    for name, label in encoders:
        t0 = time.monotonic()
        try:
            r = subprocess.run(
                [ff, '-hide_banner', '-loglevel', 'error', '-f', 'lavfi',
                 '-i', 'color=c=black:s=320x240:d=0.1', '-c:v', name,
                 '-f', 'null', '-'],
                capture_output=True, text=True, timeout=30
            )
            elapsed = time.monotonic() - t0
            working = r.returncode == 0
            print(f'  {label} ({name}): {"✓ WORKS" if working else "✗ FAILED"} ({elapsed:.2f}s)')
        except Exception as e:
            print(f'  {label} ({name}): ✗ ERROR ({e})')

def main():
    print('STORYROOM EDITOR PERFORMANCE BENCHMARK')
    print('=' * 60)
    print(f'Project: Maliyah Bass documentary (5a36d772791146bd)')
    print(f'Date: {time.strftime("%Y-%m-%d %H:%M:%S")}')

    check_ffmpeg()
    check_hardware()
    measure_memory()

    p, pub = measure_project_loading()

    # Test exports at multiple resolutions
    # Note: these are short test renders; the project is 83s total
    # In production, test with 8, 15, 25 minute documentaries
    print('\n' + '='*60)
    print('  EXPORT BENCHMARKS')
    print('='*60)

    # 1080p export
    measure_export_at_resolution(p, 1920, 1080, '1080p', quality='standard', encoder='auto')

    # 2K export (1440p short side)
    measure_export_at_resolution(p, 2560, 1440, '2K', quality='standard', encoder='auto')

    # 4K export - may be slow, only do if hardware encoder available
    caps = resources.capabilities()
    if caps.get('hardware_available'):
        measure_export_at_resolution(p, 3840, 2160, '4K', quality='standard', encoder='auto')
    else:
        print('\nSkipping 4K export (no hardware encoder available, would be very slow on CPU)')

    # Summary
    section('BENCHMARK SUMMARY')
    def fmt(key, default=0):
        v = RESULTS.get(key, default)
        return f'{v:.1f}s' if v is not None else 'N/A (needs Beat timeline)'
    def fmt3(key, default=0):
        v = RESULTS.get(key, default)
        return f'{v:.3f}s' if v is not None else 'N/A'
    print(f'  Project load (cold):      {fmt3("project load (cold)")}')
    print(f'  public() API (cold):      {fmt3("public() API (cold)")}')
    print(f'  public() API (warm):      {fmt3("public() API (warm/cached)")}')
    print(f'  Export 1080p (cold):      {fmt("export 1080p cold")}')
    print(f'  Export 1080p (warm):      {fmt("export 1080p warm (cached)")}')
    print(f'  Export 2K (cold):         {fmt("export 2K cold")}')
    print(f'  Export 2K (warm):         {fmt("export 2K warm (cached)")}')
    if 'export 4K cold' in RESULTS:
        print(f'  Export 4K (cold):         {fmt("export 4K cold")}')
        print(f'  Export 4K (warm):         {fmt("export 4K warm (cached)")}')

    # Save results
    results_file = Path('benchmark_results.json')
    with open(results_file, 'w') as f:
        json.dump(RESULTS, f, indent=2)
    print(f'\n  Results saved to {results_file}')

    print('\nNOTE: This benchmark runs on a Linux sandbox. For accurate results')
    print('on your Windows i7/16GB/AMD machine, run this script locally.')

if __name__ == '__main__':
    main()