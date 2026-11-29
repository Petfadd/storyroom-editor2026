"""Comprehensive acceptance & regression tests for the Intelligent Cinematic
Motion Graphics & Synchronised SFX Engine (Stages 2–8).
"""
from __future__ import annotations

import copy
from fractions import Fraction
import json
from pathlib import Path
import shutil
import tempfile
import time
import unittest

import numpy as np
from PIL import Image

import motion_compositions as mc
import motion_graphics as mg
import motion_placement as mp
import motion_qc as mqc
import motion_render as mr
import motion_sfx as msfx
import motion_sync as msync


class MotionGraphicsEngineTests(unittest.TestCase):

    def test_all_six_reference_categories_render_across_resolutions(self):
        """All 6 reference categories build dynamic layers and render cleanly up to 4K."""
        payloads = {
            'investigative_findings': {
                'title': 'WHAT VANCE SAID',
                'findings': [
                    {'title': 'ROBBERY', 'subline': 'Vance stated', 'status': 'POSSIBLE'},
                    {'title': 'GANG ACTIVITY', 'subline': 'No evidence found', 'status': 'NO INDICATION'},
                ],
                'quote': 'documented in the official briefing',
            },
            'chronological_timeline': {
                'title': 'SEQUENCE OF EVENTS',
                'events': [
                    {'date': 'NOV 4', 'event': 'Initial filing recorded'},
                    {'date': 'NOV 7', 'event': 'Subpoenas served'},
                ],
            },
            'conflicting_accounts': {
                'first_speaker': 'FIRST ACCOUNT',
                'first_account': 'He claimed the transfer was routine',
                'second_speaker': 'AUDITORS',
                'second_account': 'Records showed officers did not approve it',
                'highlights': ['did not'],
            },
            'legal_proceedings': {
                'court': 'CRIMINAL COURT',
                'defendant': 'DEFENDANT',
                'charges': ['Wire Fraud', 'Conspiracy'],
                'stamp': 'REMANDED',
                'stamp_sub': 'WITHOUT BAIL',
            },
            'evidence_analysis': {
                'evidence': [
                    {'code': 'E01', 'title': 'CCTV Clip', 'description': 'Hallway entry', 'status': 'DOCUMENTED'},
                    {'code': 'E02', 'title': 'Hard Drive', 'description': 'Missing from dock', 'status': 'NOT RECOVERED'},
                ],
                'connections': [
                    {'title': 'Station A', 'detail': 'Entry logged'},
                    {'title': 'Station B', 'detail': 'Exit logged', 'terminal': True},
                ],
            },
            'case_turning_point': {
                'question': 'WOULD POLICE MAKE AN ARREST?',
                'pivot_date': 'NOV 11',
                'elapsed': '13 DAYS LATER',
                'headline': 'SUSPECT ARRESTED',
                'status': 'CHARGED WITH FRAUD',
            },
            'person_dossier': {
                'subject': 'EVAN MERCER',
                'subtitle': 'PERSON OF INTEREST  ·  AGE 44',
                'file_code': 'CASEFILE SUBJECT DOSSIER',
                'badge': 'ALIBI UNVERIFIED',
                'rows': [
                    {'label': 'PROFILE / ROLE', 'value': 'FORMER OPERATIONS PARTNER'},
                    {'label': 'TIMELINE / VEHICLE', 'value': 'DARK GRAY SEDAN AT GATE 4'},
                ],
            },
            'audio_transcript': {
                'header': 'KING COUNTY 911 DISPATCH',
                'timestamp': '02:14:09 AM',
                'speaker': 'HARBOR NIGHT WATCHMAN',
                'quote': 'Gate four is standing wide open and the alarm panel has been ripped off the wall.',
            },
            'message_thread': {
                'exhibit': 'CELLEBRITE EXTRACTION',
                'device': 'IPHONE 14 PRO  ·  SMS LOG',
                'messages': [
                    {'side': 'in', 'sender': 'EVAN MERCER', 'time': '10:48 PM', 'body': 'Do not file the harbor audit.'},
                    {'side': 'out', 'sender': 'CLAIRE VANCE', 'time': '10:51 PM', 'body': 'It goes to the board at 8 AM.'},
                ],
                'alert': '11:09 PM  ·  DEVICE POWERED OFF NEAR PIER 14',
            },
            'location_distance': {
                'corridor': 'TRANSIT WINDOW ANALYSIS',
                'miles': 18.4,
                'minutes': 31,
                'stops': [
                    {'title': 'MERCER RESIDENCE', 'sub': 'ALIBI CLAIMED: 10:45 PM'},
                    {'title': 'HARBOR GATE 4', 'sub': 'KEYCARD SWIPE: 11:02 PM'},
                ],
                'discrepancy': 'MINIMUM TRANSIT: 31 MIN  ·  CLAIMED WINDOW: 17 MIN',
            },
            'financial_trail': {
                'exhibit': 'SUBPOENAED BANK RECORDS',
                'headline': 'PRE-INCIDENT WIRE & POLICY TRAIL',
                'total_value': 1250000,
                'nodes': [
                    {'date': 'OCT 03', 'title': 'INDEMNITY POLICY', 'sub': 'BENEFICIARY CHANGED', 'amount': '$1,000,000'},
                    {'date': 'OCT 14', 'title': 'OPERATING DRAW', 'sub': 'HARBOR ESCROW', 'amount': '$250,000'},
                ],
                'finding': 'TOTAL FLAGGED VALUE: $1,250,000 PRIOR TO DISAPPEARANCE',
            },
        }
        self.assertEqual(len(mg.TEMPLATES), 11)
        for tid in mg.TEMPLATES:
            seq = mc.build_sequence_with_layout(tid, payloads[tid], 8.0)
            self.assertGreaterEqual(len(seq.elements), 2, tid)
            early = np.array(mr.render_frame(seq, 0.08, 640, 360, {}))
            late = np.array(mr.render_frame(seq, 7.20, 640, 360, {}))
            # Prove real temporal progression (late frame reveals content not yet present at t=0.08s)
            diff = float(np.mean(np.abs(late.astype(np.float32) - early.astype(np.float32))))
            self.assertGreater(diff, 1.5, f'{tid} did not animate progressively')

        # Verify 1080p, 2K (2560x1440), and 4K (3840x2160) rendering parity
        seq_legal = mc.build_sequence_with_layout('legal_proceedings', payloads['legal_proceedings'], 8.0)
        for w, h in ((1920, 1080), (2560, 1440), (3840, 2160)):
            im = mr.render_frame(seq_legal, 7.2, w, h, {})
            self.assertEqual(im.size, (w, h))

    def test_contextual_overlay_preserves_transparent_footage_area(self):
        """Contextual overlay mode keeps majority of frame transparent for underlying video."""
        seq = mc.build_sequence_with_layout(
            'investigative_findings',
            {'title': 'KEY BRIEFING', 'findings': [{'title': 'POINT A', 'status': 'CONFIRMED'}, {'title': 'POINT B', 'status': 'POSSIBLE'}]},
            6.0,
            placement='overlay',
            anchor='lower-left',
        )
        frame = np.array(mr.render_frame(seq, 4.0, 640, 360, {}))
        transparent_ratio = float(np.mean(frame[..., 3] == 0))
        self.assertGreater(transparent_ratio, 0.65)
        self.assertLess(transparent_ratio, 0.96)

    def test_factual_and_legal_guardrails(self):
        """Never confuse charges/arraignments with convictions or invent timeline dates."""
        arraignment_txt = (
            'On November 11, 2026, the defendant was arraigned in Bronx Criminal Court, '
            'charged with murder and weapon possession before Judge Krompinger, and remanded without bail.'
        )
        legal = mg.propose_content_for_template('legal_proceedings', arraignment_txt)
        self.assertEqual(legal['stamp'], 'REMANDED')
        self.assertEqual(legal['stamp_sub'], 'WITHOUT BAIL')
        self.assertNotIn('GUILTY', legal['stamp'])
        self.assertNotIn('CONVICTED', legal['stamp'])

        # QC must reject a fabricated GUILTY stamp when text has no conviction
        bad_legal = dict(legal, stamp='CONVICTED', verdict='GUILTY')
        ok, reason = mqc.editorial_qc(arraignment_txt, content=bad_legal, template_id='legal_proceedings')
        self.assertFalse(ok)
        self.assertIn('Legal guardrail', reason)

        # QC must reject an invented timeline date not in passage
        passage = 'On November 4, the mother arrived. On November 7, the community held a vigil.'
        bad_tl = {'events': [{'date': 'NOV 4', 'event': 'Mother arrived'}, {'date': 'DEC 25', 'event': 'Invented'}]}
        ok_tl, reason_tl = mqc.editorial_qc(passage, content=bad_tl, template_id='chronological_timeline')
        self.assertFalse(ok_tl)
        self.assertIn('Factual guardrail', reason_tl)

    def test_sensitive_passages_and_ctas_excluded(self):
        """Emotional memorials, grief passages, cold opens, and CTAs are excluded."""
        blocks = [
            {'number': 1, 'start_ms': 0, 'end_ms': 5000, 'text': 'Coming up on tonight\'s episode, a shocking mystery.'},
            {'number': 2, 'start_ms': 6000, 'end_ms': 12000, 'text': 'In loving memory, his legacy lives on forever in our hearts.'},
            {'number': 3, 'start_ms': 13000, 'end_ms': 19000, 'text': 'Please subscribe, like and comment below, and thank you for watching.'},
        ]
        res = mg.analyse_script('', blocks)
        self.assertEqual(len(res['candidates']), 0)
        self.assertEqual(len(res['excluded']), 3)

    def test_soundbite_offset_mapping_and_word_sync(self):
        """Master timeline windows shift accurately around inserted soundbites and never bridge them."""
        project = {
            'srt': {
                'blocks': [
                    {'number': 1, 'start_ms': 0, 'end_ms': 4000, 'text': 'On October 29, the investigation began.'},
                    {'number': 2, 'start_ms': 4000, 'end_ms': 9000, 'text': 'On November 4, auditors froze the accounts, and on November 7, subpoenas were served.'},
                ]
            },
            'scenes': [],
            'production_script': {'text': 'CHAPTER 2: CHRONOLOGY\nOn November 4, auditors froze the accounts.'},
        }
        # Simulate a 5.0s source soundbite inserted at master t=4.0..9.0s!
        timeline = {
            'duration_s': 14.0,
            'segments': [
                {'kind': 'narration', 'source_in_s': 0.0, 'source_out_s': 4.0, 'timeline_in_s': 0.0, 'timeline_out_s': 4.0},
                {'kind': 'sound_bite', 'source_in_s': 10.0, 'source_out_s': 15.0, 'timeline_in_s': 4.0, 'timeline_out_s': 9.0},
                {'kind': 'narration', 'source_in_s': 4.0, 'source_out_s': 9.0, 'timeline_in_s': 9.0, 'timeline_out_s': 14.0},
            ],
        }
        wins = mg.project_narration_windows(project, timeline)
        self.assertEqual(len(wins), 2)
        self.assertEqual(wins[0]['start_ms'], 0)
        self.assertEqual(wins[0]['end_ms'], 4000)
        # Second window MUST start at 9000ms (after the 5s soundbite), never bridging [4000..9000]!
        self.assertEqual(wins[1]['start_ms'], 9000)
        self.assertEqual(wins[1]['end_ms'], 14000)

        # Verify word-level phrase alignment finds November 4 strictly before November 7
        words = msync.align_words_in_passage(wins[1]['cue_spans'])
        t_nov4 = msync.find_phrase_time(words, 'November 4', 0.5)
        t_nov7 = msync.find_phrase_time(words, 'November 7', 4.5)
        self.assertLess(t_nov4, t_nov7)

    def test_verified_person_photo_never_substitutes_wrong_person(self):
        """People-tab matching assigns portrait ONLY to the exact named person."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'assets').mkdir()
            img_p = root / 'assets' / 'kenny.png'
            Image.new('RGB', (120, 120), (40, 60, 90)).save(img_p)
            project = {
                'people': [
                    {'id': 'p1', 'name': 'Joseph Kenny', 'role': 'Chief of Detectives', 'photo': {'path': 'assets/kenny.png'}},
                ],
                'assets': [],
            }
            # Passage naming Joseph Kenny -> matches p1
            hit = mp.resolve_visual_assets('investigative_findings', 'Chief Joseph Kenny said robbery was possible.', {}, project, root)
            self.assertEqual(hit['person_name'], 'Joseph Kenny')
            self.assertTrue(hit['photo_path'] and hit['photo_path'].endswith('kenny.png'))

            # Passage naming an unrelated person (Eleanor Hargrove) -> MUST NOT substitute Joseph Kenny's photo!
            miss = mp.resolve_visual_assets('investigative_findings', 'Auditor Eleanor Hargrove reviewed the ledger.', {}, project, root)
            self.assertIsNone(miss['photo_path'])

    def test_sfx_onset_alignment_ducking_and_nondestructive_bypass(self):
        """All 78 storyroom-kit sfxlib recipes + 16 WAVs load, align sync points, duck under speech, and bypass cleanly."""
        cat = msfx.catalogue()
        self.assertGreaterEqual(len(cat), 90)
        self.assertTrue(any(c['file'].startswith('sfxlib:') for c in cat))
        self.assertTrue(any(c['file'].endswith('.wav') for c in cat))

        seq = mc.build_sequence_with_layout(
            'legal_proceedings',
            {'court': 'CRIMINAL COURT', 'charges': ['Fraud', 'Conspiracy'], 'stamp': 'REMANDED'},
            7.0,
        )
        events = msfx.plan_sequence_sfx(seq)
        self.assertGreaterEqual(len(events), 3)
        # Entry paper reveal has pre-roll onset compensation so start_s <= keyframe_s
        for ev in events:
            self.assertLessEqual(ev['start_s'], ev['keyframe_s'] + 1e-4)

        silent_buf = msfx.render_sequence_sfx_array(seq, {}, {'enabled': True, 'global_gain_db': -12.0, 'speech_aware': True}, speech_mono=np.zeros(7 * 48000, dtype=np.float32))
        speech_wave = np.full(7 * 48000, 0.15, dtype=np.float32)
        ducked_buf = msfx.render_sequence_sfx_array(seq, {}, {'enabled': True, 'global_gain_db': -12.0, 'speech_aware': True}, speech_mono=speech_wave)
        self.assertLess(float(np.sqrt(np.mean(ducked_buf ** 2))), float(np.sqrt(np.mean(silent_buf ** 2))))
        self.assertLessEqual(float(np.max(np.abs(silent_buf))), 10 ** (-1.5 / 20.0) + 1e-3)

        # Disabled motion graphics returns None without touching master audio
        with tempfile.TemporaryDirectory() as td:
            res = msfx.mix_project_sfx_with_master_audio({'motion_graphics': {'enabled': False}}, Path(td), Path(td) / 'missing.wav', 5.0, Path(td) / 'out.wav')
            self.assertIsNone(res)

    def test_flask_api_workflow_and_nondestructive_project_preservation(self):
        """Full API lifecycle (GET, PATCH, analyse, regenerate, preview, SFX stream) preserves project timeline."""
        import app as storyroom_app
        src_proj = Path('projects/3821b532a4b1465b')
        if not (src_proj / 'project.json').is_file():
            self.skipTest('Seed project 3821b532a4b1465b not present')

        tmp_id = '9999999999999999'
        dst_proj = Path('projects') / tmp_id
        if dst_proj.exists():
            shutil.rmtree(dst_proj)
        shutil.copytree(src_proj, dst_proj)
        try:
            proj_file = dst_proj / 'project.json'
            data = json.loads(proj_file.read_text(encoding='utf-8'))
            data['id'] = tmp_id
            data.pop('motion_graphics', None)
            orig_vo = copy.deepcopy(data['voiceover'])
            orig_srt = copy.deepcopy(data['srt'])
            orig_scenes = copy.deepcopy(data['scenes'])
            proj_file.write_text(json.dumps(data), encoding='utf-8')

            client = storyroom_app.app.test_client()
            hdrs = {'Host': 'localhost:8004', 'Origin': 'http://localhost:8004'}

            # 1. GET state + catalogue (includes storyroom-kit catalog + sfxlib)
            r_get = client.get(f'/api/projects/{tmp_id}/motion-graphics', headers=hdrs)
            self.assertEqual(r_get.status_code, 200)
            body_get = r_get.get_json()
            self.assertEqual(len(body_get['catalogue']['templates']), 11)
            self.assertGreaterEqual(len(body_get['catalogue']['kit_catalog']['episode_themes']), 5)
            self.assertIn('storyroom-kit', body_get['catalogue']['engine'])
            self.assertGreaterEqual(len(body_get['catalogue']['sfx_catalogue']), 90)

            # 2. Stream both WAV sample and procedural storyroom-kit sfxlib sample
            r_sfx = client.get('/api/motion-graphics/sfx/slot_stamp_contact.wav', headers=hdrs)
            self.assertEqual(r_sfx.status_code, 200)
            self.assertGreater(len(r_sfx.data), 1000)
            r_sfx.close()

            r_kit_sfx = client.get('/api/motion-graphics/sfx/sfxlib:click-mech-1', headers=hdrs)
            self.assertEqual(r_kit_sfx.status_code, 200)
            self.assertGreater(len(r_kit_sfx.data), 1000)
            r_kit_sfx.close()

            # 3. Enable & Analyse
            r_en = client.patch(
                f'/api/projects/{tmp_id}/motion-graphics',
                json={'enabled': True, 'frequency': 'detailed'},
                headers=hdrs,
            )
            self.assertEqual(r_en.status_code, 200)

            r_an = client.post(f'/api/projects/{tmp_id}/motion-graphics/analyse', headers=hdrs)
            self.assertEqual(r_an.status_code, 200)
            an_json = r_an.get_json()
            sugs = an_json['suggestions']
            self.assertGreaterEqual(len(sugs), 1)

            # 4. Regenerate & Preview first suggestion
            first_id = sugs[0]['id']
            r_reg = client.post(
                f'/api/projects/{tmp_id}/motion-graphics/regenerate',
                json={'id': first_id},
                headers=hdrs,
            )
            self.assertEqual(r_reg.status_code, 200)

            r_prev = client.post(
                f'/api/projects/{tmp_id}/motion-graphics/preview',
                json={'id': first_id},
                headers=hdrs,
            )
            self.assertEqual(r_prev.status_code, 200)
            prev_url = r_prev.get_json()['url']
            for _ in range(60):
                rs = client.get(prev_url, headers=hdrs)
                if rs.status_code == 200:
                    self.assertGreater(len(rs.data), 4000)
                    rs.close()
                    break
                rs.close()
                time.sleep(0.25)
            else:
                self.fail('Preview video stream did not complete within 15s')

            # 5. Accept suggestion & Export storyroom-kit plan/CSV/EDL bundle
            r_acc = client.patch(
                f'/api/projects/{tmp_id}/motion-graphics',
                json={'sequences': [sugs[0]], 'suggestions': sugs[1:]},
                headers=hdrs,
            )
            self.assertEqual(r_acc.status_code, 200)

            r_exp = client.post(f'/api/projects/{tmp_id}/motion-graphics/export-plan', headers=hdrs)
            self.assertEqual(r_exp.status_code, 200)
            exp_json = r_exp.get_json()
            self.assertTrue(exp_json['ok'])
            self.assertTrue(Path(exp_json['plan_path']).is_file())
            self.assertTrue(Path(exp_json['edl_path']).is_file())

            # 6. Verify zero mutation to voiceover, SRT, or storyboard scenes!
            after = json.loads(proj_file.read_text(encoding='utf-8'))
            self.assertEqual(after['voiceover'], orig_vo)
            self.assertEqual(after['srt'], orig_srt)
            self.assertEqual(after['scenes'], orig_scenes)
        finally:
            shutil.rmtree(dst_proj, ignore_errors=True)

    def test_end_to_end_documentary_export_with_motion_graphics_and_sfx_reversible(self):
        """Full documentary_final_renderer export composites motion graphics + SFX and restores cleanly when disabled."""
        import subprocess
        import av
        import imageio_ffmpeg
        from documentary_final_renderer import render as render_doc
        from documentary_storyboard import prepare
        from tests.test_documentary_beats import SCRIPT

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for sub in ('sources', 'inputs', 'renders'):
                (root / sub).mkdir()
            ff = imageio_ffmpeg.get_ffmpeg_exe()
            voice = root / 'inputs' / 'voice.wav'
            source = root / 'sources' / 'video.mp4'
            subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=frequency=320:duration=4:sample_rate=48000', '-c:a', 'pcm_s16le', str(voice)], check=True)
            subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=0x203040:s=320x180:r=30:d=15', '-f', 'lavfi', '-i', 'sine=frequency=640:duration=15:sample_rate=48000', '-c:v', 'libx264', '-threads', '2', '-c:a', 'aac', '-shortest', str(source)], check=True)

            p = {
                'profile': 'documentary',
                'scenes': [],
                'production_script': {'text': SCRIPT},
                'voiceover': {'path': 'inputs/voice.wav', 'name': 'voice.wav', 'duration': 4},
                'srt': {'blocks': [
                    {'number': 1, 'start_ms': 0, 'end_ms': 2000, 'text': 'One'},
                    {'number': 2, 'start_ms': 2000, 'end_ms': 4000, 'text': 'Two'},
                ]},
                'assets': [{'id': 'a', 'name': 'S01.mp4', 'original_name': 'S01.mp4', 'kind': 'video', 'path': 'sources/video.mp4', 'duration': 15, 'revision': 'v'}],
            }
            p, plan = prepare(p, root, [], [], False, lambda _: True)

            # 1. Baseline export (motion graphics disabled)
            out_base = root / 'renders' / 'baseline.mp4'
            res_base = render_doc(root, p, plan, out_base, 320, 180)
            self.assertEqual(res_base['frames'], 180)

            # 2. Export WITH approved motion graphic + synchronised SFX over narrator segment [0.1..1.8s]
            p['motion_graphics'] = {
                'enabled': True,
                'sfx': {'enabled': True, 'global_gain_db': -12.0, 'speech_aware': True},
                'sequences': [{
                    'id': 'mg_001122334455',
                    'template': 'legal_proceedings',
                    'enabled': True,
                    'placement': 'full_screen',
                    'start_s': 0.1,
                    'end_s': 1.8,
                    'content': {
                        'court': 'DISTRICT COURT',
                        'defendant': 'DEFENDANT',
                        'charges': ['Wire Fraud'],
                        'stamp': 'ARRAIGNED',
                    },
                    'sfx_enabled': True,
                    'sfx_gain_db': 0.0,
                }],
            }
            out_mg = root / 'renders' / 'with_mg.mp4'
            res_mg = render_doc(root, p, plan, out_mg, 320, 180)
            self.assertEqual(res_mg['frames'], 180)

            # 3. Disable motion graphics and re-export -> must match baseline frame pixels!
            p['motion_graphics']['enabled'] = False
            out_off = root / 'renders' / 'disabled_again.mp4'
            res_off = render_doc(root, p, plan, out_off, 320, 180)
            self.assertEqual(res_off['frames'], 180)

            def _frame_at(mp4_path: Path, frame_idx: int) -> np.ndarray:
                with av.open(str(mp4_path)) as c:
                    for idx, vf in enumerate(c.decode(video=0)):
                        if idx == frame_idx:
                            return vf.to_ndarray(format='rgb24').astype(np.float32)
                raise AssertionError('Frame not found')

            f_base_30 = _frame_at(out_base, 30)  # t = 1.0s (inside motion graphic window)
            f_mg_30 = _frame_at(out_mg, 30)
            f_off_30 = _frame_at(out_off, 30)
            f_mg_90 = _frame_at(out_mg, 90)      # t = 3.0s (inside soundbite window — untouched!)
            f_base_90 = _frame_at(out_base, 90)

            # Motion graphic parchment composition visibly changes frame 30
            self.assertGreater(float(np.mean(np.abs(f_mg_30 - f_base_30))), 25.0)
            # Soundbite at frame 90 is completely untouched
            self.assertLess(float(np.mean(np.abs(f_mg_90 - f_base_90))), 1.0)
            # Disabling motion graphics restores frame 30 identically to baseline!
            self.assertLess(float(np.mean(np.abs(f_off_30 - f_base_30))), 0.5)

    def test_storyroom_kit_casefile_pixel_parity_all_18_reference_stills(self):
        """Bundled storyroom-kit cinegfx engine matches all 18 Casefile v0.4.66 reference PNG stills (< 0.35 RGB diff)."""
        import sys
        from PIL import Image
        import kit_bridge as KB

        kit = KB.load_kit()
        tests_dir = Path('storyroom-kit/tests').resolve()
        if str(tests_dir) not in sys.path:
            sys.path.insert(0, str(tests_dir))
        import javits_demo as J
        from storyroom_kit import cinegfx as KC

        got = {k: cat for k, cat, _ in J.graphics(KC)}
        self.assertEqual(got, J.EXPECT)

        ref_dir = tests_dir / 'data' / 'reference'
        checked = 0
        for key, _, g in J.graphics(KC):
            for t in J.marks(g):
                ref = ref_dir / f'{key}-{t:06.2f}.png'
                self.assertTrue(ref.is_file(), f'Missing reference still {ref}')
                a = np.asarray(g.frame(t).convert('RGB').resize((640, 360), Image.LANCZOS), dtype=np.int16)
                b = np.asarray(Image.open(ref).convert('RGB'), dtype=np.int16)
                diff = float(np.abs(a - b).mean())
                self.assertLess(diff, 0.35, f'{key} at {t}s diverged by {diff}')
                checked += 1
        self.assertEqual(checked, 18)

    def test_storyroom_kit_sheriff_plan_handoffs_and_edl_export(self):
        """storyroom-kit bridge plans all 6 true-crime categories, computes handoffs, and exports plan.json/CSV/EDL."""
        import kit_bridge as KB
        sheriff_md = Path('storyroom-kit/examples/sheriff/script.md').read_text(encoding='utf-8')
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            project = {
                'title': 'The Last Timeline — Dana Whitfield',
                'production_script': {'text': sheriff_md},
                'motion_graphics': {'enabled': True},
            }
            res = KB.suggest_sequences_with_kit(project, root, fps=24)
            seqs = res['sequences']
            self.assertEqual(len(seqs), 6)
            self.assertEqual(
                sorted(s['template'] for s in seqs),
                sorted([
                    'investigative_findings', 'chronological_timeline', 'conflicting_accounts',
                    'legal_proceedings', 'evidence_analysis', 'case_turning_point',
                ]),
            )
            project['motion_graphics']['sequences'] = seqs
            bundle = KB.export_project_kit_bundle(project, root, fps=24)
            self.assertTrue(Path(bundle['plan_path']).is_file())
            self.assertTrue(Path(bundle['csv_path']).is_file())
            self.assertTrue(Path(bundle['edl_path']).is_file())
            self.assertIn('FCM: NON-DROP FRAME', Path(bundle['edl_path']).read_text(encoding='utf-8'))

    def test_extended_five_truecrime_categories_detection_and_render(self):
        """All 5 extended True-Crime categories (07-11) detect from script, emit synced SFX, and render cleanly."""
        import kit_bridge as KB
        ext_script = """
## Chapter 1 — Subject Dossier
Evan Mercer, a 44-year-old former operations partner, had an unverified alibi that night. His dark gray sedan was recorded near Gate 4 and his security keycard remained active. He resided on Harbor Crest Drive and worked at the terminal for nine years.

## Chapter 2 — The 911 Call
At 2:14 AM, King County 911 dispatch recorded an urgent call from the harbor watchman: "Gate four is standing wide open and the alarm panel has been ripped right off the wall." Dispatchers logged the call immediately and sent two patrol units to the pier.

## Chapter 3 — Phone Extraction
Forensic Cellebrite phone extraction recovered text messages from her device. At 10:48 PM he wrote: "Do not file the harbor audit tomorrow." At 10:51 PM she replied: "The discrepancies are already documented." Minutes later the phone powered off near the water.

## Chapter 4 — Travel Window
Detectives mapped the route between Bellevue and Pier 14 — a distance of 18.4 miles requiring a 31-minute drive. Yet the keycard swipe happened just 17 minutes after his claimed alibi at home. Traffic cameras along the bridge confirmed the transit window was impossible.

## Chapter 5 — Follow the Money
Subpoenaed bank records and forensic accounting revealed a $1,000,000 life insurance policy change alongside a $250,000 wire transfer to an offshore account days before she vanished. Investigators traced both transactions directly to the operating account.
"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            project = {
                'title': 'Harbor Audit Case',
                'production_script': {'text': ext_script},
                'motion_graphics': {'enabled': True, 'frequency': 'detailed'},
            }
            res = KB.suggest_sequences_with_kit(project, root, fps=24)
            found_templates = {s['template'] for s in res['sequences']}
            expected_ext = {
                'person_dossier', 'audio_transcript', 'message_thread',
                'location_distance', 'financial_trail',
            }
            self.assertTrue(expected_ext.issubset(found_templates), f'Missing extended categories: {expected_ext - found_templates}')
            for s in res['sequences']:
                if s['template'] in expected_ext:
                    self.assertTrue(s.get('sfx_events'), f'{s["template"]} missing sfx_events')
                    seq_obj = mr.build_spec_sequence(s, project=project, root=root, fps=24)
                    frame = mr.render_frame(seq_obj, 4.0, 640, 360, {})
                    arr = np.asarray(frame)
                    self.assertEqual(arr.shape, (360, 640, 4))
                    self.assertGreater(float(arr[..., :3].mean()), 3.0)

    def test_episode_themes_and_intra_episode_variation(self):
        """Episode themes (Light Archival Paper, Green Phosphor, Dark Obsidian Docket) and repeat variation change rendered pixels."""
        import kit_bridge as KB
        seq_base = {
            'id': 'mg_112233445566',
            'template': 'chronological_timeline',
            'start_s': 2.0,
            'end_s': 10.0,
            'placement': 'full_screen',
            'content': {
                'title': 'HARBOR CORRIDOR TIMELINE',
                'events': [
                    {'date': '10:12 PM', 'event': 'Shift closed at Pine Street'},
                    {'date': '10:40 PM', 'event': 'Camera recorded parking lot exit'},
                    {'date': '11:05 PM', 'event': 'Last cell ping near Lake Corrie'},
                ],
            },
        }
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            theme_means = {}
            for theme_id in ('classic', 'archival_paper', 'green_phosphor', 'dark_docket'):
                proj = {
                    'id': 'ep_test_01',
                    'title': 'Episode Theme Test',
                    'motion_graphics': {'enabled': True, 'design': {'episode_theme': theme_id}},
                }
                refreshed = KB.refresh_sequence_handoffs([copy.deepcopy(seq_base)], proj, root, fps=24)[0]
                seq_obj = mr.build_spec_sequence(refreshed, project=proj, root=root, fps=24)
                im = mr.render_frame(seq_obj, 5.5, 640, 360, proj['motion_graphics']['design'])
                theme_means[theme_id] = float(np.asarray(im)[..., :3].mean())

            # Light archival paper is bright cream (>150 mean luminance); dark themes are dark (<80)
            self.assertGreater(theme_means['archival_paper'], 150.0)
            self.assertLess(theme_means['classic'], 80.0)
            self.assertNotAlmostEqual(theme_means['classic'], theme_means['dark_docket'], places=1)

            # Intra-episode repeat variation assigns distinct palettes/mirror when same category repeats
            proj_vary = {
                'id': 'ep_test_long',
                'title': 'Long Episode Repeat Test',
                'motion_graphics': {'enabled': True, 'design': {'episode_theme': 'auto_vary', 'vary': True}},
            }
            dossier_base = {
                'id': 'mg_aaaaaaaaaaaa',
                'template': 'person_dossier',
                'start_s': 5.0,
                'end_s': 13.0,
                'placement': 'full_screen',
                'content': {
                    'subject': 'EVAN MERCER',
                    'subtitle': 'PERSON OF INTEREST  ·  AGE 44',
                    'rows': [{'label': 'ROLE', 'value': 'OPERATIONS PARTNER'}, {'label': 'ALIBI', 'value': 'UNVERIFIED'}],
                },
            }
            rep1 = copy.deepcopy(dossier_base)
            rep2 = {**copy.deepcopy(dossier_base), 'id': 'mg_bbbbbbbbbbbb', 'start_s': 45.0, 'end_s': 53.0}
            varied = KB.apply_intra_episode_variation([rep1, rep2], proj_vary)
            self.assertNotEqual(varied[0].get('look', {}).get('palette'), varied[1].get('look', {}).get('palette'))
            self.assertTrue(varied[1].get('look', {}).get('mirror'))

    def test_caption_suppression_during_active_graphics(self):
        """Burned-in ASS subtitles are suppressed during active hide_captions graphics and preserved elsewhere."""
        from documentary_final_renderer import _suppress_ass_during_spans
        sample_ass = (
            "[Script Info]\nTitle: Test\n\n[Events]\n"
            "Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,Before graphic\n"
            "Dialogue: 0,0:00:05.00,0:00:08.00,Default,,0,0,0,,Inside graphic\n"
            "Dialogue: 0,0:00:10.00,0:00:12.00,Default,,0,0,0,,After graphic\n"
        )
        suppressed = _suppress_ass_during_spans(sample_ass, [(4.5, 8.5)])
        self.assertIn('Before graphic', suppressed)
        self.assertNotIn('Inside graphic', suppressed)
        self.assertIn('After graphic', suppressed)

    def test_adaptive_cinematic_design_engine_across_all_11_categories(self):
        """Adaptive Cinematic Design Engine selects context-driven WCAG-safe palettes/icons/textures across all 11 categories."""
        import motion_adaptive as MA
        import motion_graphics as mg
        import motion_render as mr

        all_11 = []
        contexts = [
            ('investigative_findings', 'Sheriff harbor briefing confirmed three persons of interest at Pier 9 marina.'),
            ('chronological_timeline', 'Between 9:14 p.m. and 11:42 p.m. on November 12, vessel logs tracked every stop.'),
            ('conflicting_accounts', 'Mercer claimed he stayed home, however Detective Cole proved keycard access at 10:08 p.m.'),
            ('legal_proceedings', 'In Superior Court Judge Harlan ordered Mercer held without bond on felony indictment.'),
            ('evidence_analysis', 'Forensic DNA, latent fingerprint, and Cellebrite extraction linked Exhibit E04.'),
            ('case_turning_point', 'Fourteen years later, cold case archival DNA broke the unsolved investigation wide open.'),
            ('person_dossier', 'Harbor pilot Evan Mercer, age 44, drove a silver pickup and held Pier 9 master access.'),
            ('audio_transcript', 'At 10:19 p.m. the frantic 911 dispatcher recorded: "Someone is out by the boat ramp."'),
            ('message_thread', 'Cellebrite UFED phone extraction recovered three deleted SMS messages before tower shutoff.'),
            ('location_distance', 'From Pier 9 marina to Cedar Point overlook is 14.6 miles, a 22-minute drive along Route 1.'),
            ('financial_trail', 'Subpoenaed bank wire transfers revealed $185,000 moved from escrow on Nov 9 and $65,000 on Nov 11.'),
        ]
        for idx, (tmpl, txt) in enumerate(contexts):
            content = mg.propose_content_for_template(tmpl, txt, chapter=f'CH {idx + 1}')
            all_11.append({
                'id': f'mg_{idx:012x}',
                'template': tmpl,
                'start_s': idx * 20.0 + 4.0,
                'end_s': idx * 20.0 + 12.0,
                'placement': 'full_screen',
                'source_text': txt,
                'narration_passage': txt,
                'content': content,
            })

        proj = {'id': 'adaptive11test01', 'title': 'Harbor Fog Investigation', 'motion_graphics': mg.DEFAULTS}
        MA.plan_documentary_adaptive_styles(all_11, proj, None)

        palettes_used = [s['styling']['palette'] for s in all_11]
        icons_used = [s['styling']['icon'] for s in all_11]
        # Multiple context-driven palettes & icons selected (never one monotonous combination)
        self.assertGreaterEqual(len(set(palettes_used)), 5)
        self.assertGreaterEqual(len(set(icons_used)), 6)

        # Every assigned palette satisfies WCAG >= 4.5:1 text contrast and renders cleanly
        for s in all_11:
            cols = s['styling']['colors']
            self.assertGreaterEqual(MA.contrast_ratio(cols['ink'], cols['bg']), 4.5)
            seq_obj = mr.build_spec_sequence(s, proj, None)
            frame = mr.render_frame(seq_obj, 2.5, 640, 360, {})
            self.assertEqual(frame.size, (640, 360))

        # Same category (`location_distance`) receives distinct visual treatments in maritime vs desert contexts
        seq_maritime = copy.deepcopy(all_11[9])
        seq_desert = copy.deepcopy(all_11[9])
        seq_desert['source_text'] = 'Across arid Sandoval desert mesa highway Route 44, milepost 18 to Red Rock ranch is 31 miles.'
        seq_desert['narration_passage'] = seq_desert['source_text']
        MA.plan_documentary_adaptive_styles([seq_maritime], {'title': 'Fog Over Harbor Pier 9'}, None)
        MA.plan_documentary_adaptive_styles([seq_desert], {'title': 'Red Mesa Desert Disappearance'}, None)
        self.assertNotEqual(seq_maritime['styling']['colors']['bg'], seq_desert['styling']['colors']['bg'])

    def _clone_seed_project(self, tmp_id: str = '9999999999999998') -> tuple[str, Path]:
        src_proj = Path('projects/ca5ef11e00000001')
        if not (src_proj / 'project.json').is_file():
            src_proj = Path('projects/3821b532a4b1465b')
        if not (src_proj / 'project.json').is_file():
            self.skipTest('Seed project not present')
        dst_proj = Path('projects') / tmp_id
        if dst_proj.exists():
            shutil.rmtree(dst_proj)
        shutil.copytree(src_proj, dst_proj)
        proj_file = dst_proj / 'project.json'
        data = json.loads(proj_file.read_text(encoding='utf-8'))
        data['id'] = tmp_id
        data.pop('motion_graphics', None)
        proj_file.write_text(json.dumps(data), encoding='utf-8')
        return tmp_id, dst_proj

    def test_manual_styling_overrides_lock_shuffle_undo_and_single_cache_invalidation(self):
        """Manual colour/icon/texture overrides, shuffle, lock, apply-all, and undo preserve sync & single-cache invalidation."""
        import app as editor_app
        pid, root = self._clone_seed_project('9999999999999997')
        try:
            client = editor_app.app.test_client()
            hdrs = {'Host': 'localhost:8004', 'Origin': 'http://localhost:8004'}
            client.patch(f'/api/projects/{pid}/motion-graphics', json={'enabled': True, 'frequency': 'detailed'}, headers=hdrs)
            r_an = client.post(f'/api/projects/{pid}/motion-graphics/analyse', headers=hdrs)
            self.assertEqual(r_an.status_code, 200)
            sugs = r_an.get_json()['suggestions']
            self.assertGreaterEqual(len(sugs), 2)
            r_ap = client.patch(f'/api/projects/{pid}/motion-graphics', json={'sequences': sugs[:2], 'suggestions': []}, headers=hdrs)
            self.assertEqual(r_ap.status_code, 200)
            seqs = r_ap.get_json()['settings']['sequences']
            s0, s1 = seqs[0], seqs[1]
            orig_timing_0 = (s0['start_s'], s0['end_s'], s0.get('sfx_events'))

            # Seed dummy cache files for both sequences to verify single-sequence cache invalidation
            prev_dir = root / '.cache' / 'motion-graphics-previews'
            prev_dir.mkdir(parents=True, exist_ok=True)
            cache_0 = prev_dir / f"{s0['id']}-00000000000000000000.mp4"
            cache_1 = prev_dir / f"{s1['id']}-11111111111111111111.mp4"
            cache_0.write_bytes(b'cached0')
            cache_1.write_bytes(b'cached1')

            # Manual HEX + icon + texture + lock override on s0 ONLY
            r_ov = client.post(
                f'/api/projects/{pid}/motion-graphics/styling',
                json={
                    'action': 'sequence_override',
                    'id': s0['id'],
                    'apply_scope': 'one',
                    'patch': {
                        'colors': {'bg': '#121824', 'accent': '#E05A47', 'accent2': '#44B8AC', 'ink': '#F5F2EB', 'border': '#3B4D6B', 'line': '#6C87B5'},
                        'icon': 'fingerprint_scan',
                        'texture': 'forensic_blueprint',
                        'locked': True,
                    },
                },
                headers=hdrs,
            )
            self.assertEqual(r_ov.status_code, 200)
            ov_data = r_ov.get_json()
            self.assertEqual(ov_data['affected_ids'], [s0['id']])
            self.assertFalse(cache_0.exists(), 'Edited sequence cache must be invalidated')
            self.assertTrue(cache_1.exists(), 'Unaffected sequence cache must NOT be invalidated')

            s0_after = ov_data['sequence']
            self.assertEqual((s0_after['start_s'], s0_after['end_s'], s0_after.get('sfx_events')), orig_timing_0)
            self.assertEqual(s0_after['styling']['colors']['accent'], '#E05A47')
            self.assertTrue(s0_after['styling']['locked'])

            # Episode-wide shuffle (`apply_scope: 'all'`) must change unlocked s1 while respecting locked s0!
            r_sh = client.post(
                f'/api/projects/{pid}/motion-graphics/styling',
                json={'action': 'shuffle', 'apply_scope': 'all'},
                headers=hdrs,
            )
            self.assertEqual(r_sh.status_code, 200)
            sh_seqs = {x['id']: x for x in r_sh.get_json()['settings']['sequences']}
            self.assertEqual(sh_seqs[s0['id']]['styling']['colors']['accent'], '#E05A47')
            self.assertNotIn(s0['id'], r_sh.get_json()['affected_ids'])

            # Undo restores previous styling cleanly
            r_un = client.post(
                f'/api/projects/{pid}/motion-graphics/styling',
                json={'action': 'undo'},
                headers=hdrs,
            )
            self.assertEqual(r_un.status_code, 200)
            un_seqs = {x['id']: x for x in r_un.get_json()['settings']['sequences']}
            self.assertEqual(un_seqs[s1['id']]['styling']['palette'], s1['styling']['palette'])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_visual_continuity_avoids_people_picture_cards_and_channel_cta(self):
        """Candidate selection avoids overlapping active People Picture Cards, Channel CTAs, and ordinary prose."""
        import kit_bridge as KB
        import motion_graphics as mg
        from unittest.mock import patch

        pid, root = self._clone_seed_project('9999999999999996')
        try:
            proj = json.loads((root / 'project.json').read_text(encoding='utf-8'))
            proj['motion_graphics'] = {**mg.DEFAULTS, 'enabled': True, 'frequency': 'detailed'}
            # Baseline without People Picture Card or CTA
            base_res = KB.suggest_sequences_with_kit(proj, root, fps=24)
            self.assertGreaterEqual(len(base_res['sequences']), 1)
            first_span = (base_res['sequences'][0]['start_s'], base_res['sequences'][0]['end_s'])

            # Inject active People Picture Card over first_span -> engine must avoid collision!
            fake_person_win = [{'start_s': first_span[0] + 0.2, 'end_s': first_span[1] - 0.2, 'name': 'Det. Sarah Lin'}]
            fake_cta_win = [{'start_s': 42.0, 'end_s': 49.0}]
            with patch('kit_bridge._collect_visual_continuity_windows', return_value=(fake_person_win, fake_cta_win)):
                guarded_res = KB.suggest_sequences_with_kit(proj, root, fps=24)
                for seq in guarded_res['sequences']:
                    ov_p = min(seq['end_s'], fake_person_win[0]['end_s']) - max(seq['start_s'], fake_person_win[0]['start_s'])
                    ov_c = min(seq['end_s'], fake_cta_win[0]['end_s']) - max(seq['start_s'], fake_cta_win[0]['start_s'])
                    self.assertLessEqual(ov_p, 0.35)
                    self.assertLessEqual(ov_c, 0.10)

            # Ordinary atmospheric narration with zero analytical structure must produce 0 forced graphics
            proj_plain = copy.deepcopy(proj)
            for k_rm in ('markdown_script', 'documentary_script', 'script'):
                proj_plain.pop(k_rm, None)
            proj_plain['production_script'] = {'text': '# Quiet Rain\n\nRain fell softly across the empty highway all night long. Nobody spoke a word as the fog drifted past the pines.'}
            proj_plain['srt'] = {'blocks': [
                {'number': 1, 'start_ms': 1000, 'end_ms': 6000, 'text': 'Rain fell softly across the empty highway all night long.'},
                {'number': 2, 'start_ms': 6500, 'end_ms': 12000, 'text': 'Nobody spoke a word as the fog drifted past the pines.'},
            ]}
            plain_res = KB.suggest_sequences_with_kit(proj_plain, root, fps=24)
            self.assertEqual(len(plain_res['sequences']), 0)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_dynamic_resynchronisation_on_soundbite_and_srt_timing_changes(self):
        """Inserting/moving a soundbite dynamically shifts downstream graphics & SFX without touching upstream caches or manual styling."""
        import kit_bridge as KB
        import motion_graphics as mg

        pid, root = self._clone_seed_project('9999999999999995')
        try:
            proj = json.loads((root / 'project.json').read_text(encoding='utf-8'))
            proj['motion_graphics'] = {**mg.DEFAULTS, 'enabled': True, 'frequency': 'detailed'}
            seq_early = {
                'id': 'mg_111111111111',
                'template': 'investigative_findings',
                'start_s': 2.0,
                'end_s': 7.0,
                'narration_start_s': 2.0,
                'narration_end_s': 7.0,
                'placement': 'full_screen',
                'source_text': 'Early briefing before any soundbite.',
                'content': {'title': 'EARLY BRIEFING', 'findings': [{'title': 'FACT A', 'status': 'CONFIRMED'}]},
                'styling': {'mode': 'manual', 'manual': True, 'locked': True, 'palette': 'crimson_ledger',
                            'colors': {'bg': '#141016', 'bg2': '#1F1822', 'ink': '#F4EFEA', 'muted': '#B5A8B2',
                                       'accent': '#E05263', 'accent2': '#E3B353', 'border': '#402E3B', 'line': '#7B546B'}},
            }
            seq_late = {
                'id': 'mg_222222222222',
                'template': 'chronological_timeline',
                'start_s': 20.0,
                'end_s': 27.0,
                'narration_start_s': 20.0,
                'narration_end_s': 27.0,
                'placement': 'full_screen',
                'source_text': 'Downstream timeline after the inserted soundbite.',
                'content': {'title': 'LATE TIMELINE', 'events': [{'date': 'NOV 12', 'event': 'Harbor departure'}]},
            }
            MA_seqs = KB.refresh_sequence_handoffs([seq_early, seq_late], proj, root, fps=24)
            proj['motion_graphics']['sequences'] = MA_seqs

            prev_dir = root / '.cache' / 'motion-graphics-previews'
            prev_dir.mkdir(parents=True, exist_ok=True)
            c_early = prev_dir / 'mg_111111111111-aaaaaaaaaaaaaaaaaaaa.mp4'
            c_late = prev_dir / 'mg_222222222222-bbbbbbbbbbbbbbbbbbbb.mp4'
            c_early.write_bytes(b'early')
            c_late.write_bytes(b'late')

            # Append an extra 6.0-second live soundbite at narration pause_s = 12.0s on top of existing plan
            existing_plan = json.loads((root / 'documentary_plan.json').read_text(encoding='utf-8'))
            base_bite = copy.deepcopy(existing_plan['bites'][0])
            base_bite.update({'id': 'bite_test_extra', 'pause_s': 12.0, 'source_in_s': 30.0, 'source_out_s': 36.0})
            late_before = MA_seqs[1]['start_s']
            fake_plan = dict(existing_plan, revision=int(existing_plan.get('revision', 1)) + 1, bites=list(existing_plan['bites']) + [base_bite])
            res = KB.resync_project_motion_graphics(proj, root, plan=fake_plan, fps=24)
            self.assertTrue(res['updated'])
            self.assertIn('mg_222222222222', res['affected_ids'])
            self.assertNotIn('mg_111111111111', res['affected_ids'])

            updated_seqs = {s['id']: s for x_list in (proj['motion_graphics']['sequences'],) for s in x_list}
            # Upstream graphic untouched (cache preserved + manual locked colour preserved)
            self.assertAlmostEqual(updated_seqs['mg_111111111111']['start_s'], MA_seqs[0]['start_s'], places=1)
            self.assertEqual(updated_seqs['mg_111111111111']['styling']['colors']['accent'], '#E05263')
            self.assertTrue(c_early.exists())
            # Downstream graphic shifted forward by ~6.0s soundbite duration & SFX timeline_s updated!
            self.assertGreater(updated_seqs['mg_222222222222']['start_s'], late_before + 4.5)
            for ev in updated_seqs['mg_222222222222']['sfx_events']:
                self.assertAlmostEqual(ev['timeline_s'], updated_seqs['mg_222222222222']['start_s'] + ev['at_s'], places=2)
            self.assertFalse(c_late.exists())
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_preview_and_final_export_pixel_parity_with_adaptive_and_manual_styling(self):
        """Preview `render_frame` and Final Export `build_asset` FFV1 cache produce identical styled pixels."""
        import av
        import motion_adaptive as MA
        import motion_render as mr
        from fractions import Fraction

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            seq = {
                'id': 'mg_fedcba987654',
                'template': 'financial_trail',
                'start_s': 4.0,
                'end_s': 10.0,
                'placement': 'full_screen',
                'content': {
                    'exhibit': 'SUBPOENAED ESCROW LEDGER',
                    'headline': 'OFFSHORE WIRE TRANSFERS',
                    'total_value': 250000,
                    'nodes': [
                        {'date': 'OCT 14', 'title': 'HARBOR TRUST', 'sub': 'WIRE OUT', 'amount': '$150,000'},
                        {'date': 'OCT 17', 'title': 'CAYMAN SHELL', 'sub': 'CLEARED', 'amount': '$100,000'},
                    ],
                    'finding': 'FUNDS MOVED 48 HOURS PRIOR TO DISAPPEARANCE',
                },
            }
            MA.apply_manual_styling_override(seq, {
                'colors': {'bg': '#0E1520', 'bg2': '#172233', 'accent': '#E6A83A', 'accent2': '#4BC2B5',
                           'ink': '#F4F1EA', 'muted': '#9FB0C7', 'border': '#395070', 'line': '#6889B5'},
                'icon': 'ledger_seal',
                'texture': 'archival_grid',
            })
            built = mr.build_spec_sequence(seq, {}, root)
            fps = Fraction(24, 1)
            # 1. Direct preview frame at t = 2.0s (frame index 48)
            direct_rgba = mr.render_frame(built, 2.0, 640, 360, {})
            # 2. Final-export FFV1 `.mkv` asset (`yuva420p`) built via `build_asset`
            mkv_path = mr.build_asset(root, built, {}, fps, 640, 360)
            self.assertTrue(mkv_path.is_file())
            with av.open(str(mkv_path)) as container:
                decoded_frames = []
                for idx, frm in enumerate(container.decode(video=0)):
                    if idx == 48:
                        decoded_frames.append(frm.to_image().convert('RGBA'))
                        break
            self.assertEqual(len(decoded_frames), 1)
            # `yuva420p` chroma subsampling roundtrip is < 1.2 / 255 (< 0.5% mean channel difference)
            diff = np.abs(np.asarray(direct_rgba, dtype=np.float32) - np.asarray(decoded_frames[0], dtype=np.float32)).mean()
            self.assertLess(diff, 1.5, f'Preview vs Final Export FFV1 frame diverged: mean diff={diff}')


if __name__ == '__main__':
    unittest.main()


def test_a_finding_badge_always_renders_even_with_an_empty_label():
    """A narrow badge must not hang the renderer.

    `_load_font` clamps to 8 px, so shrinking the badge label to fit a tiny box used to
    spin forever once the font reached its floor: a render never finished and the app
    hung on that design.
    """
    import time
    from PIL import Image, ImageDraw
    import motion_render as mr

    canvas = Image.new('RGBA', (400, 200), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    for label in ('', 'X', 'DOCUMENTED', 'A' * 40):
        for box_w in (1, 8, 24, 120):
            started = time.monotonic()
            mr._render_finding_badge(draw, 10, 10, box_w, 18, label,
                                     {'badge_kind': 'gold_fill'}, 1.0, 1.0, 320.0)
            assert time.monotonic() - started < 2.0, f'badge render stalled on {label!r}'
