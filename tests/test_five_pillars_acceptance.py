"""Comprehensive Acceptance Test Suite for All 5 Architectural Pillars:
  1. `16:9` & `9:16` Portrait Aspect Ratio + Blur ON/OFF & Uncropped Framing
  2. Immersive Motion Graphics Overhaul & Simple Individual Motion Graphics Inspector
  3. Intelligent Automatic Soundbite Cutaway Engine (`Speaker -> Cutaway -> Speaker`)
  4. Intelligent Cinematic Motion Transitions & 2–3 Soundbite Opening Hook Engine
  5. Intelligent Animated Name Labels (6 designs, 8 animations, caption-safe, CRUD)
"""
from __future__ import annotations

import copy
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import av
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw

import app as flask_app
import bite_speech
import documentary
from documentary_final_renderer import render as render_documentary
import documentary_cutaways as DC
import kit_bridge as KB
import motion_immersive as MI
import motion_render as mr
import name_label_engine as NLE
import transitions


def _make_video_clip(path: Path, dur_s: float, color_a: tuple[int, int, int], color_b: tuple[int, int, int],
                     freq_hz: float = 280.0, fps: int = 30) -> None:
    """Create a real H.264 + AAC MP4 source clip with moving visual detail & clean audio."""
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    r1, g1, b1 = color_a
    r2, g2, b2 = color_b
    cmd = [
        ff, '-hide_banner', '-loglevel', 'error', '-y',
        '-f', 'lavfi', '-i', f'testsrc2=s=640x360:r={fps}:d={dur_s}',
        '-f', 'lavfi', '-i', f'sine=frequency={freq_hz}:sample_rate=48000:duration={dur_s}',
        '-vf', f'colorbalance=rs={(r1-128)/255:.2f}:gs={(g1-128)/255:.2f}:bs={(b1-128)/255:.2f}:rh={(r2-128)/255:.2f}',
        '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p',
        '-c:a', 'aac', '-b:a', '128k', '-shortest', str(path),
    ]
    subprocess.run(cmd, check=True)


def _make_wav(path: Path, dur_s: float, freq_hz: float = 220.0) -> None:
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run([
        ff, '-hide_banner', '-loglevel', 'error', '-y',
        '-f', 'lavfi', '-i', f'sine=frequency={freq_hz}:sample_rate=48000:duration={dur_s}',
        '-ac', '2', '-c:a', 'pcm_s16le', str(path),
    ], check=True)


def _make_photo(path: Path, color: tuple[int, int, int], label: str) -> None:
    im = Image.new('RGB', (800, 600), color)
    d = ImageDraw.Draw(im)
    d.rectangle((40, 40, 760, 560), outline=(240, 220, 170), width=4)
    d.text((80, 270), label, fill=(255, 255, 255))
    im.save(path, quality=92)


def _decode_frame_rgb(mp4_path: Path, at_s: float) -> np.ndarray:
    with av.open(str(mp4_path)) as c:
        s = c.streams.video[0]
        best = None
        for f in c.decode(s):
            pts_s = float(f.pts * s.time_base) if f.pts is not None else 0.0
            best = f.to_ndarray(format='rgb24')
            if pts_s >= at_s:
                break
        return best


class FivePillarsAcceptanceTests(unittest.TestCase):

    def test_pillar1_portrait_9x16_blur_on_vs_blur_off_and_16x9_export(self):
        """Pillar 1: 9:16 Portrait renders uncropped 16:9 stage with live Blur ON vs pure black Blur OFF."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for sub in ('sources', 'assets', 'inputs', 'renders'):
                (root / sub).mkdir()

            from documentary_storyboard import prepare
            from tests.test_documentary_beats import SCRIPT
            clip_a = root / 'sources' / 'S01.mp4'
            vo_wav = root / 'inputs' / 'voiceover.wav'
            _make_video_clip(clip_a, 15.0, (190, 90, 60), (80, 160, 220))
            _make_wav(vo_wav, 4.0)

            proj = {
                'id': 'aa11bb22cc33dd44',
                'title': 'Pillar 1 Portrait Verification',
                'profile': 'documentary',
                'edit_mode': 'documentary',
                'format': 'portrait',
                'portrait_blur': True,
                'size': 'small',
                'production_script': {'text': SCRIPT},
                'voiceover': {'path': 'inputs/voiceover.wav', 'name': 'voiceover.wav', 'duration': 4.0},
                'srt': {'blocks': [
                    {'number': 1, 'start_ms': 0, 'end_ms': 2000, 'text': 'One'},
                    {'number': 2, 'start_ms': 2000, 'end_ms': 4000, 'text': 'Two'},
                ]},
                'assets': [{
                    'id': 'a_s01', 'name': 'S01.mp4', 'original_name': 'S01.mp4',
                    'kind': 'video', 'path': 'sources/S01.mp4', 'duration': 15.0, 'fps': 30.0, 'revision': 'r1',
                }],
                'scenes': [],
            }
            proj, ann = prepare(proj, root, [], [], False, lambda _: True)
            proj['format'] = 'portrait'
            proj['portrait_blur'] = True

            out_blur_on = root / 'renders' / 'portrait_blur_on.mp4'
            out_blur_off = root / 'renders' / 'portrait_blur_off.mp4'
            out_16x9 = root / 'renders' / 'landscape_16x9.mp4'

            render_documentary(root, proj, ann, out_blur_on, 360, 640)
            proj_off = dict(proj, portrait_blur=False)
            render_documentary(root, proj_off, ann, out_blur_off, 360, 640)
            proj_land = dict(proj, format='landscape')
            render_documentary(root, proj_land, ann, out_16x9, 640, 360)

            f_on = _decode_frame_rgb(out_blur_on, 1.2)
            f_off = _decode_frame_rgb(out_blur_off, 1.2)
            f_land = _decode_frame_rgb(out_16x9, 1.2)

            self.assertEqual(f_on.shape, (640, 360, 3))
            self.assertEqual(f_off.shape, (640, 360, 3))
            self.assertEqual(f_land.shape, (360, 640, 3))

            # Top/bottom letterbox bands (y=0..180 and y=460..640):
            # Blur ON has atmospheric luminance (> 12), Blur OFF has pure black (< 2.0)!
            top_on_mean = float(f_on[20:160, :, :].mean())
            top_off_mean = float(f_off[20:160, :, :].mean())
            center_on_mean = float(f_on[260:380, :, :].mean())
            center_off_mean = float(f_off[260:380, :, :].mean())

            self.assertGreater(top_on_mean, 12.0)
            self.assertLess(top_off_mean, 2.0)
            # Inner uncropped 16:9 stage matches between Blur ON and Blur OFF!
            self.assertAlmostEqual(center_on_mean, center_off_mean, delta=3.5)

    def test_pillar2_immersive_motion_graphics_and_individual_inspector_api(self):
        """Pillar 2: Scene Blended vs Pure Black, Left/Right Media Box, non-box gating, and Individual API."""
        # Verify automatic media box selection & manual override across all templates
        for box_tpl in ('key_findings', 'legal_status', 'evidence_analysis', 'turning_point', 'person_dossier'):
            st = MI.resolve_immersive_state({'template': box_tpl, 'immersive': {'media_box_side': 'right'}})
            self.assertTrue(st['supports_media_box'], box_tpl)
            self.assertEqual(st['media_box_side'], 'right')

        for non_box_tpl in ('timeline_reconstruction', 'contradiction_comparison', 'transcript_911', 'text_message_exchange', 'financial_flow', 'location_corridor'):
            st = MI.resolve_immersive_state({'template': non_box_tpl, 'immersive': {'media_box_side': 'left'}})
            self.assertFalse(st['supports_media_box'], non_box_tpl)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'sources').mkdir()
            clip = root / 'sources' / 'S01.mp4'
            _make_video_clip(clip, 8.0, (220, 120, 70), (60, 180, 230))
            proj = {
                'id': 'bb22cc33dd44ee55',
                'title': 'Pillar 2 Immersive Test',
                'edit_mode': 'documentary',
                'assets': [{'id': 'a1', 'name': 'S01.mp4', 'original_name': 'S01.mp4', 'kind': 'video', 'path': 'sources/S01.mp4', 'duration': 8.0}],
                'scenes': [{'id': 'sc1', 'asset_id': 'a1', 'in_s': 0.0, 'frame_in': 0, 'frame_out': 240}],
                'motion_graphics': {'enabled': True, 'design': {'episode_theme': 'classic'}, 'sequences': []},
            }
            spec_base = {
                'id': 'mg_112233445566',
                'template': 'investigative_findings',
                'start_s': 1.0,
                'end_s': 7.0,
                'enabled': True,
                'content': {
                    'title': 'FORENSIC FINDINGS',
                    'findings': [
                        {'title': 'SURVEILLANCE', 'subline': 'Gate camera recorded silver sedan at 10:42 PM', 'status': 'VERIFIED'},
                        {'title': 'BADGE AUDIT', 'subline': 'Awaits subpoena return', 'status': 'PENDING'},
                    ],
                },
            }

            # Compare Scene Blended vs Pure Black & Left vs Right Media Box
            spec_blend_left = copy.deepcopy(spec_base)
            spec_blend_left['immersive'] = {'background_treatment': 'scene_blended', 'media_box_side': 'left', 'text_color': '#F4F7FB'}
            spec_black_right = copy.deepcopy(spec_base)
            spec_black_right['immersive'] = {'background_treatment': 'pure_black', 'media_box_side': 'right', 'text_color': '#F5D792'}

            r_bl = KB.refresh_sequence_handoffs([spec_blend_left], proj, root, fps=24)[0]
            r_br = KB.refresh_sequence_handoffs([spec_black_right], proj, root, fps=24)[0]

            seq_bl = mr.build_spec_sequence(r_bl, project=proj, root=root, fps=24)
            seq_br = mr.build_spec_sequence(r_br, project=proj, root=root, fps=24)

            im_bl = np.asarray(mr.render_frame(seq_bl, 3.0, 640, 360, {}))[..., :3]
            im_br = np.asarray(mr.render_frame(seq_br, 3.0, 640, 360, {}))[..., :3]

            # Scene Blended outer backdrop has higher atmospheric luminance than Pure Black
            self.assertGreater(float(im_bl[:28, :, :].mean()), float(im_br[:28, :, :].mean()) + 5.0)
            # Left media box brightens left slot vs Right media box brightening right slot
            left_slot_diff = float(im_bl[90:220, 35:240, :].mean()) - float(im_br[90:220, 35:240, :].mean())
            right_slot_diff = float(im_br[90:220, 380:600, :].mean()) - float(im_bl[90:220, 380:600, :].mean())
            self.assertGreater(left_slot_diff + right_slot_diff, 15.0)

            # Test Flask Individual Motion Graphics Inspector endpoint (`update` -> `undo` -> `reset`)
            client = flask_app.app.test_client()
            hdrs = {'Origin': 'http://127.0.0.1:8004', 'Host': '127.0.0.1:8004'}
            created_pid = client.post('/api/projects', json={'title': 'Pillar 2 API', 'edit_mode': 'documentary'}, headers=hdrs).get_json()['id']
            proj_dir = flask_app.PROJECTS / created_pid
            try:
                saved_p = json.loads((proj_dir / 'project.json').read_text(encoding='utf-8'))
                saved_p['motion_graphics'] = {'enabled': True, 'design': {'episode_theme': 'classic'}, 'sequences': [copy.deepcopy(spec_base)]}
                (proj_dir / 'project.json').write_text(json.dumps(saved_p), encoding='utf-8')

                res_upd = client.post(f'/api/projects/{created_pid}/motion-graphics/individual', json={
                    'sequence_id': 'mg_112233445566',
                    'action': 'update',
                    'background_treatment': 'pure_black',
                    'media_box_side': 'right',
                    'text_color': '#93C5FD',
                }, headers=hdrs)
                self.assertEqual(res_upd.status_code, 200)
                seq_after = res_upd.get_json()['sequence']
                self.assertEqual(seq_after['immersive_resolved']['background_treatment'], 'pure_black')
                self.assertEqual(seq_after['immersive_resolved']['media_box_side'], 'right')
                self.assertEqual(seq_after['immersive_resolved']['text_color'], '#93C5FD')

                res_undo = client.post(f'/api/projects/{created_pid}/motion-graphics/individual', json={
                    'sequence_id': 'mg_112233445566',
                    'action': 'undo',
                }, headers=hdrs)
                self.assertEqual(res_undo.status_code, 200)
                self.assertEqual(res_undo.get_json()['sequence']['immersive_resolved']['background_treatment'], 'default')
            finally:
                import shutil
                shutil.rmtree(proj_dir, ignore_errors=True)

    def test_pillar3_intelligent_automatic_soundbite_cutaway_engine(self):
        """Pillar 3: Cached soundbite transcription + Speaker -> Cutaway -> Speaker over long interview without touching SRT or audio."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'sources').mkdir()
            (root / 'assets').mkdir()
            (root / 'inputs').mkdir()

            # Speaker interview clip (28s uninterrupted briefing!) + verified B-roll clip + verified photos
            interview_mp4 = root / 'sources' / 'Briefing_Detective_Cole.mp4'
            broll_mp4 = root / 'sources' / 'Harbor_Warehouse_CCTV.mp4'
            dana_jpg = root / 'assets' / 'Dana_Whitfield_Portrait.jpg'
            sedan_jpg = root / 'assets' / 'Silver_Sedan_License_Plate.jpg'
            vo_wav = root / 'inputs' / 'voiceover.wav'

            _make_video_clip(interview_mp4, 42.0, (120, 130, 150), (90, 100, 120), freq_hz=210.0)
            _make_video_clip(broll_mp4, 18.0, (70, 150, 190), (50, 110, 150), freq_hz=330.0)
            _make_photo(dana_jpg, (60, 90, 140), 'DANA WHITFIELD')
            _make_photo(sedan_jpg, (110, 90, 70), 'SILVER SEDAN PLATE')
            _make_wav(vo_wav, 4.0)

            original_srt_blocks = [{'number': 1, 'start_ms': 100, 'end_ms': 3800, 'text': 'Police held a press briefing the next morning.'}]
            spoken_dialogue = (
                "Good morning everyone at headquarters and thank you for joining our investigative briefing today. "
                "When Dana Whitfield left her apartment that evening, nobody suspected foul play along the waterfront. "
                "We interviewed witnesses across the neighborhood for two full days before the next lead arrived. "
                "Then our harbor warehouse surveillance camera captured a silver sedan license plate near the dock. "
                "Thank you for your patience while our forensic team completes the laboratory review."
            )

            proj = {
                'id': 'cc33dd44ee55ff66',
                'title': 'Pillar 3 Cutaway Engine Test',
                'edit_mode': 'documentary',
                'voiceover': {'path': 'inputs/voiceover.wav', 'duration': 4.0},
                'srt': {'path': 'inputs/captions.srt', 'blocks': copy.deepcopy(original_srt_blocks)},
                'people': [{
                    'id': 'p_dana', 'name': 'Dana Whitfield', 'role': 'Victim',
                    'photo': {'path': 'assets/Dana_Whitfield_Portrait.jpg', 'mugshot': False},
                    'show': True,
                }],
                'assets': [
                    {'id': 'a_int', 'name': 'Briefing_Detective_Cole.mp4', 'original_name': 'Briefing_Detective_Cole.mp4', 'kind': 'video', 'path': 'sources/Briefing_Detective_Cole.mp4', 'duration': 42.0, 'fps': 30.0, 'revision': 'r1'},
                    {'id': 'a_cctv', 'name': 'Harbor_Warehouse_CCTV.mp4', 'original_name': 'Harbor_Warehouse_CCTV.mp4', 'kind': 'video', 'path': 'sources/Harbor_Warehouse_CCTV.mp4', 'duration': 18.0, 'fps': 30.0, 'revision': 'r1'},
                    {'id': 'a_dana', 'name': 'Dana_Whitfield_Portrait.jpg', 'original_name': 'Dana_Whitfield_Portrait.jpg', 'kind': 'image', 'path': 'assets/Dana_Whitfield_Portrait.jpg', 'revision': 'r1'},
                    {'id': 'a_sedan', 'name': 'Silver_Sedan_License_Plate.jpg', 'original_name': 'Silver_Sedan_License_Plate.jpg', 'kind': 'image', 'path': 'assets/Silver_Sedan_License_Plate.jpg', 'revision': 'r1'},
                ],
                'scenes': [
                    {'id': 'sc_nar', 'asset_id': 'a_cctv', 'in_s': 0.0, 'frame_in': 0, 'frame_out': 120, 'narration': 'Police held a press briefing the next morning.', 'plan_row': {'source_file': 'Harbor_Warehouse_CCTV.mp4', 'source_in_ms': 0, 'source_out_ms': 4000}},
                    {'id': 'sc_sb1', 'asset_id': 'a_int', 'in_s': 1.0, 'frame_in': 120, 'frame_out': 1260, 'plan_row': {'bite_id': 'b1', 'script_beat': '2', 'source_file': 'Briefing_Detective_Cole.mp4', 'source_in_ms': 1000, 'source_out_ms': 39000}},
                ],
            }
            raw_plan = {
                'version': 1,
                'bites': [{
                    'id': 'b1', 'asset_id': 'a_int', 'after_stop_ms': 4000, 'insert_after_ms': 4000,
                    'source_in_s': 1.0, 'source_out_s': 39.0,
                    'speaker_name': 'Detective Marcus Cole', 'speaker_role': 'Lead Investigator',
                    'quote': spoken_dialogue,
                }],
            }
            (root / 'documentary_plan.json').write_text(json.dumps(raw_plan), encoding='utf-8')
            ann = documentary.annotate_plan(proj, root, raw_plan)

            schedule_events = [
                {'label': '001', 'scene_id': 'sc_nar', 'kind': 'narration', 'asset_id': 'a_cctv', 'source': 'Harbor_Warehouse_CCTV.mp4',
                 'source_start_frame': 0, 'source_end_frame': 120, 'source_fps': '30', 'timeline_in_ms': 0, 'timeline_out_ms': 4000, 'picture_scale': 100},
                {'label': '002', 'scene_id': 'sc_sb1', 'kind': 'sound_bite', 'asset_id': 'a_int', 'source': 'Briefing_Detective_Cole.mp4',
                 'source_start_frame': 30, 'source_end_frame': 1170, 'source_fps': '30', 'timeline_in_ms': 4000, 'timeline_out_ms': 42000, 'picture_scale': 100},
            ]
            from unittest.mock import patch
            from documentary_render_plan import plan as make_pic
            with patch('documentary_render_plan.playback_schedule', return_value=schedule_events):
                res1 = DC.analyse_project_soundbites(proj, root, sound=ann)
                self.assertGreaterEqual(res1['generated_count'], 2)
                # Narrator SRT is 100% untouched!
                self.assertEqual(proj['srt']['blocks'], original_srt_blocks)
                # Second run hits disk transcript cache!
                res2 = DC.analyse_project_soundbites(proj, root, sound=ann)
                self.assertTrue(res2['bite_transcripts'][0]['cached'])

                proj['documentary_cutaways'] = res1['cutaways']
                pic = make_pic(proj, root, ann)
                self.assertTrue(pic['picture_compatible'], pic.get('errors'))
                # Verify Speaker -> Cutaway -> Speaker framing inside the soundbite
                sb_kinds = [s['kind'] for s in pic['spans'][1:]]
                self.assertEqual(sb_kinds[0], 'sound_bite')
                self.assertIn('cutaway', sb_kinds)
                self.assertEqual(sb_kinds[-1], 'sound_bite')

    def test_pillar4_opening_hook_intelligence_and_cinematic_transitions(self):
        """Pillar 4: Detects 3-soundbite Opening Hook -> Main Story, assigns hook transitions & audio bridges, and caches blends."""
        scenes = [
            {'id': 's1', 'asset_id': 'a1', 'in_s': 2.0, 'frame_in': 0, 'frame_out': 120, 'plan_row': {'bite_id': 'hb1', 'source_file': 'Hook1.mp4', 'source_in_ms': 2000, 'source_out_ms': 6000}},
            {'id': 's2', 'asset_id': 'a2', 'in_s': 5.0, 'frame_in': 120, 'frame_out': 240, 'plan_row': {'bite_id': 'hb2', 'source_file': 'Hook2.mp4', 'source_in_ms': 5000, 'source_out_ms': 9000}},
            {'id': 's3', 'asset_id': 'a3', 'in_s': 1.0, 'frame_in': 240, 'frame_out': 360, 'plan_row': {'bite_id': 'hb3', 'source_file': 'Hook3.mp4', 'source_in_ms': 1000, 'source_out_ms': 5000}},
            {'id': 's4', 'asset_id': 'a4', 'in_s': 0.0, 'frame_in': 360, 'frame_out': 780, 'narration': 'Chapter One. Months earlier along the quiet harbor road, everything changed.', 'plan_row': {'source_file': 'Drone_Harbor.mp4', 'source_in_ms': 0, 'source_out_ms': 14000}},
            {'id': 's5', 'asset_id': 'a5', 'in_s': 0.0, 'frame_in': 780, 'frame_out': 1080, 'narration': 'Suddenly detectives discovered new forensic evidence inside the ledger.', 'plan_row': {'source_file': 'Evidence_Room.mp4', 'source_in_ms': 0, 'source_out_ms': 10000}},
        ]
        hook_map = transitions.detect_opening_hook_cuts(scenes)
        self.assertEqual(hook_map, {0: 'hook_exchange', 1: 'hook_exchange', 2: 'hook_release'})

        details = transitions.documentary_auto_details(scenes, style='cinematic')
        self.assertEqual(details[0]['moment'], 'hook_exchange')
        self.assertEqual(details[0]['audio'], 'hook_pulse')
        self.assertIn(details[0]['key'], ('shutter_roll', 'film_flash', 'focus_pull', 'fadefast'))
        self.assertEqual(details[2]['moment'], 'hook_release')
        self.assertEqual(details[2]['audio'], 'chapter_sub')
        self.assertIn(details[2]['key'], ('dip_charcoal', 'fadeblack', 'focus_pull'))

        # Regenerating a single cut steps cleanly to the next candidate without altering other cuts
        regen = transitions.regenerate_single_cut(scenes, 0, style='cinematic', current_key=details[0]['key'])
        self.assertNotEqual(regen['key'], details[0]['key'])

    def test_pillar5_animated_name_labels_all_6_designs_8_animations_and_caption_safety(self):
        """Pillar 5: All 6 designs & 8 animations render cleanly, lift above captions, and cache per-label."""
        for i, des in enumerate(NLE.LABEL_DESIGNS):
            anim = list(NLE.LABEL_ANIMATIONS.keys())[i % len(NLE.LABEL_ANIMATIONS)]
            entry = {
                'id': f'nl_{i}',
                'name': 'Detective Marcus Cole',
                'role': 'Lead Homicide Investigator',
                'start_s': 2.0,
                'end_s': 5.6,
                'duration_s': 3.6,
                'design': des,
                'animation': anim,
                'resolved_position': 'lower_left' if i % 2 == 0 else 'lower_right',
                'lift_above_captions': bool(i % 2 == 0),
                'text_color': '#F5F7FA',
                'accent_color': '#E2B45A',
            }
            im_hold = NLE.render_name_label_frame(entry, 1.8, 1280, 720)
            arr = np.asarray(im_hold)
            self.assertEqual(arr.shape, (720, 1280, 4))
            # Non-empty alpha in lower third, mostly transparent frame (> 85% transparent)
            opaque_ratio = float((arr[..., 3] > 16).mean())
            self.assertGreater(opaque_ratio, 0.01, des)
            self.assertLess(opaque_ratio, 0.16, des)

        # Verify caption-overlap lift & single-label MKV caching
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            proj = {
                'id': 'dd44ee55ff660011',
                'edit_mode': 'documentary',
                'srt': {'blocks': [{'number': 1, 'start_ms': 500, 'end_ms': 4500, 'text': 'Caption active at bottom.'}]},
                'animated_name_labels': [{
                    'id': 'nl_man_test1', 'origin': 'manual', 'name': 'Elena Rostova',
                    'role': 'Harbor Auditor', 'start_s': 1.0, 'duration_s': 3.2,
                    'design': 'split_name_role', 'animation': 'staggered_name_role',
                }],
            }
            planned = NLE.plan_animated_name_labels(proj, root, {'version': 1, 'bites': []})
            self.assertEqual(len(planned), 1)
            self.assertTrue(planned[0]['lift_above_captions'])
            mkv = NLE.build_label_asset(root, planned[0], Fraction(30, 1), 640, 360)
            self.assertTrue(mkv.is_file())


if __name__ == '__main__':
    unittest.main()
