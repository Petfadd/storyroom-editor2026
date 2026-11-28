"""Verification suite for CapCut-style 4-tab Left Browser, Header reorganization,
Universal Direct PC Import, Context-Driven Right Inspector (Default Audio + Noise Reduction +
Loudness Normalization), and Instant Real-Time Motion Graphics Frame seeking.
"""
from __future__ import annotations

import json
from pathlib import Path
import time
import unittest
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
BASE = 'http://127.0.0.1:8004'
HDR = {'Origin': BASE, 'Host': '127.0.0.1:8004', 'Content-Type': 'application/json'}


class CapCutWorkspaceAndRealtimeTests(unittest.TestCase):

    def test_01_header_reorganization_removes_performance_and_moves_motion_graphics(self):
        html = (ROOT / 'templates' / 'index.html').read_text(encoding='utf-8')
        header = html[html.index('<header class="topbar">'):html.index('</header>') + 9]
        self.assertNotIn('id="performance-button"', header)
        self.assertIn('id="motion-graphics-button"', header)
        top_actions = header[header.index('<div class="top-actions">'):]
        self.assertIn('id="setup-button"', top_actions)
        self.assertIn('id="motion-graphics-button"', top_actions)
        self.assertIn('id="documentary-button"', top_actions)
        self.assertIn('id="render-button"', top_actions)

    def test_02_left_panel_has_4_capcut_tabs_and_direct_pc_file_folder_pickers(self):
        html = (ROOT / 'templates' / 'index.html').read_text(encoding='utf-8')
        left = html[html.index('id="left-browser-panel"'):html.index('</aside>')]
        # Exact 4-tab order: Media, Sticker, Caption, Transition
        i_media = left.index('data-left-tab="media"')
        i_sticker = left.index('data-left-tab="sticker"')
        i_caption = left.index('data-left-tab="caption"')
        i_trans = left.index('data-left-tab="transition"')
        self.assertTrue(i_media < i_sticker < i_caption < i_trans)

        # Inline panes for all 4 tabs inside the same left panel (no modal requirement)
        for pane_id in ('left-pane-media', 'left-pane-sticker', 'left-pane-caption', 'left-pane-transition'):
            self.assertIn(f'id="{pane_id}"', left)

        # Direct PC file picker via + Import (Folder button, left .panel-title headers & script hint row removed)
        self.assertIn('pickUniversalMediaFiles(false)', left)
        self.assertNotIn('pool-folder-button', left)
        self.assertNotIn('class="panel-title"', left)
        self.assertNotIn('manage(\'assets\')', left)
        self.assertIn('id="universal-file-picker"', html)

        # Media filter chips cover All, Video, Photos, Audio, SRT
        for chip in ('all', 'video', 'photo', 'audio', 'srt'):
            self.assertIn(f'data-pool-filter="{chip}"', left)

    def test_03_instant_realtime_mg_frame_endpoint_on_mg05(self):
        # Warm cache on MG05 (the exact 18.5s sequence from screenshot) then verify warm scrub latency
        url1 = f'{BASE}/api/projects/ca5ef11e00000001/motion-graphics/frame?id=mg_301000000005&t=1.20'
        req1 = urllib.request.Request(url1, headers=HDR)
        with urllib.request.urlopen(req1, timeout=15) as r1:
            jpg1 = r1.read()
            self.assertEqual(r1.status, 200)
            self.assertEqual(r1.headers.get_content_type(), 'image/jpeg')
            self.assertTrue(jpg1.startswith(b'\xff\xd8'))

        t0 = time.perf_counter()
        url2 = f'{BASE}/api/projects/ca5ef11e00000001/motion-graphics/frame?id=mg_301000000005&t=4.50'
        req2 = urllib.request.Request(url2, headers=HDR)
        with urllib.request.urlopen(req2, timeout=15) as r2:
            jpg2 = r2.read()
            dt_jump_ms = (time.perf_counter() - t0) * 1000.0
            self.assertEqual(r2.status, 200)
            self.assertTrue(jpg2.startswith(b'\xff\xd8'))
            self.assertLess(dt_jump_ms, 450.0, f'Expected fast random-jump frame, got {dt_jump_ms:.1f}ms')

        t1 = time.perf_counter()
        url3 = f'{BASE}/api/projects/ca5ef11e00000001/motion-graphics/frame?id=mg_301000000005&t=4.62'
        req3 = urllib.request.Request(url3, headers=HDR)
        with urllib.request.urlopen(req3, timeout=15) as r3:
            jpg3 = r3.read()
            dt_step_ms = (time.perf_counter() - t1) * 1000.0
            self.assertEqual(r3.status, 200)
            self.assertTrue(jpg3.startswith(b'\xff\xd8'))
            self.assertLess(dt_step_ms, 180.0, f'Expected sub-180ms sequential scrub frame, got {dt_step_ms:.1f}ms')

    def test_04_default_audio_inspector_noise_reduction_and_normalize_loudness(self):
        # Enable both flags, verify persistence, then restore false
        body_on = json.dumps({'noise_reduction': True, 'normalize_loudness': True}).encode()
        req = urllib.request.Request(
            f'{BASE}/api/projects/ca5ef11e00000001/documentary-audio-levels',
            data=body_on, headers=HDR, method='PATCH',
        )
        with urllib.request.urlopen(req, timeout=15) as r:
            state = json.loads(r.read())
            self.assertEqual(r.status, 200)
            self.assertTrue(state['noise_reduction'])
            self.assertTrue(state['normalize_loudness'])

        body_off = json.dumps({'noise_reduction': False, 'normalize_loudness': False}).encode()
        req2 = urllib.request.Request(
            f'{BASE}/api/projects/ca5ef11e00000001/documentary-audio-levels',
            data=body_off, headers=HDR, method='PATCH',
        )
        with urllib.request.urlopen(req2, timeout=15) as r2:
            state2 = json.loads(r2.read())
            self.assertFalse(state2['noise_reduction'])
            self.assertFalse(state2['normalize_loudness'])


if __name__ == '__main__':
    unittest.main()
