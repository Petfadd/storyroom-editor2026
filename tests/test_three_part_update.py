"""Comprehensive acceptance tests for the Three-Part Storyroom Editor Update:
  - Part 1: Header & Timeline Toolbar cleanup, Undo/Redo stack, dynamic full-timeline zoom,
            multi-track selection hooks, single-scene monitor click selection, and 50%-250%
            scale + vertical/middle frame positioning (strictly isolated to selected clips).
  - Part 2: 100% pixel-exact restoration of all 11 original `storyroom-kit` motion graphics
            when untouched (`max_pixel_diff == 0.0`), plus scoped non-destructive Individual
            Motion Inspector adjustments (`default` / `scene_blended` / `pure_black`, blur,
            opacity, `show_media_box` gating, `media_position` gating, 4 colour roles, Reset).
  - Part 3: 6 distinct animated documentary name-label designs replacing static red-underline
            portrait labels, independent entrance & exit animations, background opacity,
            subtle `-23.5 dB` entrance SFX, and real storyboard rendering.
"""
from __future__ import annotations

import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

import app as flask_app
import kit_bridge as KB
import motion_immersive as MI
import motion_render as mr
import motion_sfx as MSFX
import name_label_engine as NLE
import person_overlays as PO

ROOT_DIR = Path(__file__).resolve().parent.parent


class ThreePartUpdateAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.client = flask_app.app.test_client()
        self.hdrs = {'Origin': 'http://127.0.0.1:8004', 'Host': '127.0.0.1:8004'}

    def test_part1_header_toolbar_zoom_selection_and_css_no_overlap(self):
        """Part 1 UI: Header buttons (Edit, Motion graphics, Tools, Export), Undo/Redo, Rebuild, no Select-all-MP4."""
        res = self.client.get('/', headers=self.hdrs)
        self.assertEqual(res.status_code, 200)
        html = res.get_data(as_text=True)

        # Exact top-right button order: Edit -> Motion graphics -> Tools -> Export
        idx_edit = html.index('id="setup-button"')
        idx_mg = html.index('id="motion-graphics-button"')
        idx_tools = html.index('id="documentary-button"')
        idx_export = html.index('id="render-button"')
        self.assertLess(idx_edit, idx_mg)
        self.assertLess(idx_mg, idx_tools)
        self.assertLess(idx_tools, idx_export)

        # Select all MP4 / Deselect all MP4 removed from timeline toolbar; Undo/Redo + Rebuild + Labels track present
        self.assertNotIn('id="select-all-video"', html)
        self.assertIn('id="timeline-undo-btn"', html)
        self.assertIn('id="timeline-redo-btn"', html)
        self.assertIn('id="nl-timeline-track"', html)
        self.assertIn('min="0.2"', html)

        # Verify 3-column non-overlapping topbar grid in editor.css
        css = (ROOT_DIR / 'static' / 'editor.css').read_text(encoding='utf-8')
        self.assertIn('grid-template-columns:auto minmax(0,1fr) auto', css)
        self.assertIn('.topbar>.top-actions{grid-column:3;', css)

        # Verify dynamic full-timeline zoom & multi-track / monitor selection wiring in JS
        ed_js = (ROOT_DIR / 'static' / 'editor.js').read_text(encoding='utf-8')
        cc_js = (ROOT_DIR / 'static' / 'capcut_workspace.js').read_text(encoding='utf-8')
        self.assertIn('function minTimelineZoom(', ed_js)
        self.assertIn('window.editorUndoRedo=async function', ed_js)
        self.assertIn('initMonitorFrameSelectionAndPan', cc_js)
        self.assertIn('initAudioTrackMarqueeSelection', cc_js)
        self.assertIn('window.balanceSelectedFrameMiddle', ed_js)

    def test_part1_scale_50_to_250_pan_isolation_and_undo_redo(self):
        """Part 1 Framing & Undo/Redo: 50%-250% scale + pan_y/pan_x isolated to selected clips + Undo/Redo."""
        created = self.client.post(
            '/api/projects',
            json={'title': 'Part 1 Framing & Undo Test', 'edit_mode': 'documentary'},
            headers=self.hdrs,
        ).get_json()
        pid = created['id']
        proj_dir = flask_app.PROJECTS / pid
        try:
            p = json.loads((proj_dir / 'project.json').read_text(encoding='utf-8'))
            p['scenes'] = [
                {'id': 'sc_a', 'asset_id': None, 'frame_in': 0, 'frame_out': 90, 'in_s': 0.0, 'out_s': 3.0, 'approved': False, 'emotion': 'neutral', 'purpose': 'coverage', 'focus': 'center'},
                {'id': 'sc_b', 'asset_id': None, 'frame_in': 90, 'frame_out': 180, 'in_s': 0.0, 'out_s': 3.0, 'approved': False, 'emotion': 'neutral', 'purpose': 'coverage', 'focus': 'center'},
                {'id': 'sc_c', 'asset_id': None, 'frame_in': 180, 'frame_out': 270, 'in_s': 0.0, 'out_s': 3.0, 'approved': False, 'emotion': 'neutral', 'purpose': 'coverage', 'focus': 'center'},
            ]
            (proj_dir / 'project.json').write_text(json.dumps(p), encoding='utf-8')

            # 1. Zoom OUT (<100%: 65%) and pan UP (-40) on ONLY sc_a
            r1 = self.client.patch(
                f'/api/projects/{pid}/scenes/picture-scale?compact=1',
                json={'scene_ids': ['sc_a'], 'picture_scale': 65, 'picture_pan_y': -40},
                headers=self.hdrs,
            )
            self.assertEqual(r1.status_code, 200)

            # 2. Zoom IN (>200%: 235%) and pan DOWN (+55) on sc_b only; sc_c stays untouched!
            r2 = self.client.patch(
                f'/api/projects/{pid}/scenes/picture-scale?compact=1',
                json={'scene_ids': ['sc_b'], 'picture_scale': 235, 'picture_pan_y': 55},
                headers=self.hdrs,
            )
            self.assertEqual(r2.status_code, 200)

            cur = self.client.get(f'/api/projects/{pid}', headers=self.hdrs).get_json()
            by_id = {s['id']: s for s in cur['scenes']}
            self.assertEqual(by_id['sc_a'].get('picture_scale'), 65)
            self.assertEqual(by_id['sc_a'].get('picture_pan_y'), -40)
            self.assertEqual(by_id['sc_b'].get('picture_scale'), 235)
            self.assertEqual(by_id['sc_b'].get('picture_pan_y'), 55)
            self.assertIsNone(by_id['sc_c'].get('picture_scale'))
            self.assertIsNone(by_id['sc_c'].get('picture_pan_y'))
            self.assertTrue(cur['history']['can_undo'])

            # 3. Undo reverts sc_b back to default while keeping sc_a at 65% / -40!
            u_res = self.client.post(f'/api/projects/{pid}/undo-redo', json={'direction': 'undo'}, headers=self.hdrs)
            self.assertEqual(u_res.status_code, 200)
            u_proj = u_res.get_json()['project']
            by_id_u = {s['id']: s for s in u_proj['scenes']}
            self.assertEqual(by_id_u['sc_a'].get('picture_scale'), 65)
            self.assertIsNone(by_id_u['sc_b'].get('picture_scale'))
            self.assertTrue(u_proj['history']['can_redo'])

            # 4. Redo restores sc_b to 235% / +55!
            rd_res = self.client.post(f'/api/projects/{pid}/undo-redo', json={'direction': 'redo'}, headers=self.hdrs)
            self.assertEqual(rd_res.status_code, 200)
            rd_proj = rd_res.get_json()['project']
            by_id_rd = {s['id']: s for s in rd_proj['scenes']}
            self.assertEqual(by_id_rd['sc_b'].get('picture_scale'), 235)
            self.assertEqual(by_id_rd['sc_b'].get('picture_pan_y'), 55)
        finally:
            shutil.rmtree(proj_dir, ignore_errors=True)

    def test_part2_all_11_motion_graphics_pixel_exact_and_non_destructive_adjustments(self):
        """Part 2: All 11 `storyroom-kit` sequences match pure kit (`max_pixel_diff == 0.0`) + scoped adjustments & reset."""
        prod_root = ROOT_DIR / 'projects' / 'ca5ef11e00000001'
        self.assertTrue((prod_root / 'project.json').is_file())
        proj = json.loads((prod_root / 'project.json').read_text(encoding='utf-8'))
        seqs = copy.deepcopy(proj['motion_graphics']['sequences'])
        self.assertEqual(len(seqs), 11)

        # Ensure untouched sequences have zero adjustments
        for s in seqs:
            s.pop('immersive', None)
            s.pop('look', None)
            s.pop('styling', None)
            if isinstance(s.get('kit_item'), dict):
                s['kit_item'].pop('look', None)
                s['kit_item'].pop('style', None)

        refreshed = KB.refresh_sequence_handoffs(seqs, proj, prod_root, fps=24)
        kit = KB.load_kit()
        kit.G.set_fps(24)

        for s in refreshed:
            built_seq = mr.build_spec_sequence(s, project=proj, root=prod_root, fps=24)
            self.assertNotIn('immersive_state', built_seq.meta, s['id'])
            # Compare Storyroom Editor's rendered frame directly against pure `storyroom-kit` G.frame!
            mid_t = min(2.5, max(0.8, built_seq.duration_s * 0.45))
            frame_idx = max(0, int(round(mid_t * 24)))
            ed_arr = np.asarray(mr.render_frame(built_seq, frame_idx / 24.0, 1920, 1080, {}))
            g_pure = kit.G.build(
                built_seq.meta['kit_item'],
                files=built_seq.meta['kit_files'],
                folder=str(built_seq.meta['kit_folder']) if built_seq.meta.get('kit_folder') else None,
            )
            pure_arr = np.asarray(kit.G.frame(g_pure, built_seq.meta['kit_item'], frame_idx, 1920, 1080))
            max_diff = float(np.abs(ed_arr.astype(np.float32) - pure_arr.astype(np.float32)).max())
            self.assertEqual(max_diff, 0.0, f"Sequence {s['id']} ({s['template']}) diverged from pure storyroom-kit!")

        # Verify compatibility gating: non-box category rejects show_media_box; box category applies color + hide + reset
        s_fin = copy.deepcopy(next(s for s in refreshed if s['template'] == 'financial_trail'))
        self.assertFalse(MI.supports_media_box_toggle(s_fin['template']))
        self.assertFalse(MI.supports_left_right_positioning(s_fin['template']))

        s_dos = copy.deepcopy(next(s for s in refreshed if s['template'] == 'person_dossier'))
        self.assertTrue(MI.supports_media_box_toggle(s_dos['template']))
        self.assertTrue(MI.supports_left_right_positioning(s_dos['template']))

        # Toggle show_media_box=False & custom heading_color on person_dossier, verify non-destructive change, then reset -> 0.0 diff!
        base_dos_arr = np.asarray(mr.render_frame(mr.build_spec_sequence(s_dos, project=proj, root=prod_root, fps=24), 2.0, 960, 540, {}))
        s_dos_adj = copy.deepcopy(s_dos)
        s_dos_adj['immersive'] = {'show_media_box': False, 'heading_color': '#60A5FA', 'background_treatment': 'pure_black'}
        adj_dos_arr = np.asarray(mr.render_frame(mr.build_spec_sequence(s_dos_adj, project=proj, root=prod_root, fps=24), 2.0, 960, 540, {}))
        self.assertGreater(float(np.abs(base_dos_arr.astype(np.float32) - adj_dos_arr.astype(np.float32)).mean()), 2.0)

        # Resetting `immersive` restores 100.0% pixel identity with untouched original!
        s_dos_adj.pop('immersive', None)
        reset_dos_arr = np.asarray(mr.render_frame(mr.build_spec_sequence(s_dos_adj, project=proj, root=prod_root, fps=24), 2.0, 960, 540, {}))
        self.assertEqual(float(np.abs(base_dos_arr.astype(np.float32) - reset_dos_arr.astype(np.float32)).max()), 0.0)

    def test_part3_six_distinct_name_label_designs_separate_animations_and_portrait_replacement(self):
        """Part 3: Static red-underline portrait labels suppressed; 6 designs pairwise distinct; separate entrance/exit + SFX."""
        # 1. Verify all 6 designs exist and are pairwise visually distinct
        self.assertEqual(len(NLE.LABEL_DESIGNS), 6)
        rendered_cards = {}
        for key in NLE.LABEL_DESIGNS:
            spec = {
                'id': f'nl_{key}',
                'name': 'Detective Sarah Vance',
                'role': 'Lead Homicide Investigator',
                'design': key,
                'entrance_animation': 'slide_left',
                'exit_animation': 'fade_out',
                'background_opacity': 86,
                'start_s': 0.0,
                'end_s': 4.0,
                'duration_s': 4.0,
            }
            im = NLE.render_name_label_frame(spec, t_s=1.8, width=960, height=540)
            arr = np.asarray(im)
            # Non-empty crisp RGBA lower third in lower-left region
            self.assertGreater(int((arr[..., 3] > 20).sum()), 1200, key)
            rendered_cards[key] = arr

        keys = list(rendered_cards.keys())
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                diff = float(np.abs(rendered_cards[keys[i]].astype(np.float32) - rendered_cards[keys[j]].astype(np.float32)).mean())
                self.assertGreater(diff, 0.35, f"{keys[i]} vs {keys[j]} must be visually distinct!")

        # 2. Verify independent entrance vs exit animations produce distinct entry/exit frames
        spec_anim = {
            'id': 'nl_anim',
            'name': 'Marcus Holloway',
            'role': 'Forensic Analyst',
            'design': 'investigative_glass_panel',
            'entrance_animation': 'wipe_reveal',
            'exit_animation': 'slide_down_out',
            'start_s': 0.0,
            'end_s': 4.0,
            'duration_s': 4.0,
        }
        f_enter = np.asarray(NLE.render_name_label_frame(spec_anim, t_s=0.18, width=960, height=540))
        f_hold = np.asarray(NLE.render_name_label_frame(spec_anim, t_s=1.80, width=960, height=540))
        f_exit = np.asarray(NLE.render_name_label_frame(spec_anim, t_s=3.88, width=960, height=540))
        self.assertGreater(float(np.abs(f_enter.astype(np.float32) - f_hold.astype(np.float32)).mean()), 0.15)
        self.assertGreater(float(np.abs(f_exit.astype(np.float32) - f_hold.astype(np.float32)).mean()), 0.15)

        # 3. Verify static red-underline portrait label is suppressed when replace_portrait_labels=True
        fake_proj = {
            'person_overlays': {'settings': {'enabled': True}, 'people': [{'id': 'p1', 'name': 'John Doe', 'asset_ids': ['a1']}]},
            'animated_name_labels': {'enabled': True, 'replace_portrait_labels': True, 'labels': []},
            'scenes': [{'id': 's1', 'asset_id': 'a1', 'frame_in': 0, 'frame_out': 90}],
            'assets': [{'id': 'a1', 'kind': 'image', 'name': 'john.jpg'}],
        }
        with tempfile.TemporaryDirectory() as td:
            ins, steps, cnt = PO.render_filters(fake_proj, Path(td), {}, 1920, 1080, '24', Path(td), 1)
            self.assertEqual(cnt, 0)
            self.assertEqual(ins, [])
            self.assertEqual(steps, [])

        # 4. Verify subtle entrance SFX synthesis at -23.5 dB
        with tempfile.TemporaryDirectory() as td:
            wav_p = Path(td) / 'nl_sfx.wav'
            stereo = MSFX._synth_editorial_accent('name_label_in', dur_s=0.38, gain_db=-23.5)
            MSFX.write_wav_s16(wav_p, stereo)
            self.assertTrue(wav_p.is_file())
            self.assertGreater(wav_p.stat().st_size, 10000)


if __name__ == '__main__':
    unittest.main()
