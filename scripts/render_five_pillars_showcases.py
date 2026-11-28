"""Render real MP4 demonstration deliverables for all 5 Architectural Pillars:
  1. `01_portrait_9x16_blur_on_1080x1920.mp4`
  2. `02_portrait_9x16_blur_off_1080x1920.mp4`
  3. `03_immersive_motion_graphics_showcase_1080p.mp4`
  4. `04_soundbite_cutaways_hooks_transitions_labels_1080p.mp4`
"""
from __future__ import annotations

import copy
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

import documentary
from documentary_final_renderer import render as render_documentary
from documentary_storyboard import prepare
import kit_bridge as KB
import motion_render as mr
import name_label_engine as NLE
import transitions

OUT_DIR = ROOT / 'outputs' / 'five_pillars_showcase'


def _make_rich_source_video(path: Path, dur_s: float, title: str, subtitle: str,
                            c1: tuple[int, int, int], c2: tuple[int, int, int], freq: float = 210.0) -> None:
    """Encode a clean 1280x720 30fps documentary footage clip with smooth moving visual detail & speech-band tone."""
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    r1, g1, b1 = c1
    r2, g2, b2 = c2
    cmd = [
        ff, '-hide_banner', '-loglevel', 'error', '-y',
        '-f', 'lavfi', '-i', f'testsrc2=s=1280x720:r=30:d={dur_s}',
        '-f', 'lavfi', '-i', f'sine=frequency={freq}:sample_rate=48000:duration={dur_s}',
        '-vf', (
            f"colorbalance=rs={(r1-128)/255:.2f}:gs={(g1-128)/255:.2f}:bs={(b1-128)/255:.2f}:rh={(r2-128)/255:.2f},"
            f"gblur=sigma=3.5:steps=1,"
            f"drawbox=x=0:y=0:w=1280:h=720:color=black@0.32:t=fill"
        ),
        '-af', 'volume=0.14',
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p',
        '-c:a', 'aac', '-b:a', '160k', '-shortest', str(path),
    ]
    subprocess.run(cmd, check=True)


def _make_case_photo(path: Path, header: str, subject: str, bg: tuple[int, int, int]) -> None:
    im = Image.new('RGB', (1280, 720), bg)
    d = ImageDraw.Draw(im)
    d.rectangle((56, 48, 1224, 672), outline=(226, 180, 90), width=4)
    d.rectangle((86, 78, 1194, 642), fill=(bg[0] + 14, bg[1] + 16, bg[2] + 20))
    f_lg = NLE._font('display', 56)
    f_sm = NLE._font('mono', 26)
    d.text((130, 140), header, font=f_sm, fill=(226, 180, 90))
    d.text((130, 220), subject, font=f_lg, fill=(245, 247, 250))
    im.save(path, quality=94)


def render_pillar1_portrait_pair() -> list[Path]:
    """Render 1080x1920 9:16 Portrait Blur ON vs Blur OFF side-by-side deliverables."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for sub in ('sources', 'assets', 'inputs', 'renders'):
            (root / sub).mkdir()
        ff = imageio_ffmpeg.get_ffmpeg_exe()
        _make_rich_source_video(root / 'sources' / 'S01.mp4', 10.0, 'HARBOR PIER', 'UNIT 04', (60, 130, 190), (200, 140, 80), 205.0)
        subprocess.run([
            ff, '-hide_banner', '-loglevel', 'error', '-y',
            '-f', 'lavfi', '-i', 'sine=frequency=220:sample_rate=48000:duration=6.0',
            '-af', 'volume=0.12', '-ac', '2', '-c:a', 'pcm_s16le', str(root / 'inputs' / 'voice.wav'),
        ], check=True)

        script = (
            "Beat: 001\n"
            "Type: NARRATION (VOICE OVER)\n"
            "Narration State: PLAYING\n"
            "Narration Clock: 00:00:00,000 --> 00:00:06,000\n"
            "Footage Audio: MUTED (0%)\n"
            "Video File: S01.mp4\n"
            "Source IN: 00:00:00,000\n"
            "Source OUT: 00:00:06,000\n"
            "On-screen Caption: None\n"
            "Beat: 002\n"
            "Type: DOCUMENTARY SOUND BITE\n"
            "Narration State: PAUSED (Suspended at 00:00:06,000)\n"
            "Footage Audio: UNMUTED (100% Live Speech)\n"
            "Video File: S01.mp4\n"
            "Source IN: 00:00:06,000\n"
            "Source OUT: 00:00:09,000\n"
            "Duration: 00:00:03,000\n"
            "Speaker: Detective Marcus Cole — Harbor Task Force\n"
            "On-screen Caption: None\n"
        )
        proj = {
            'id': 'aa11000000000001',
            'title': 'Harbor Pier 9:16 Showcase',
            'profile': 'documentary',
            'edit_mode': 'documentary',
            'format': 'portrait',
            'portrait_blur': True,
            'production_script': {'text': script},
            'voiceover': {'path': 'inputs/voice.wav', 'name': 'voice.wav', 'duration': 6.0},
            'srt': {'blocks': [
                {'number': 1, 'start_ms': 100, 'end_ms': 5800, 'text': 'At 10:42 PM, Harbor Pier security cameras recorded the silver sedan.'},
            ]},
            'assets': [{
                'id': 'a_s01', 'name': 'S01.mp4', 'original_name': 'S01.mp4',
                'kind': 'video', 'path': 'sources/S01.mp4', 'duration': 10.0, 'fps': 30.0, 'revision': 'v1',
            }],
            'animated_name_labels': [{
                'id': 'nl_man_p1', 'origin': 'manual', 'name': 'Detective Marcus Cole',
                'role': 'Harbor Task Force', 'start_s': 0.5, 'duration_s': 4.5,
                'design': 'investigative_accent_bar', 'animation': 'accent_bar_draw',
            }],
            'scenes': [],
        }
        proj, plan = prepare(proj, root, [], [], False, lambda _: True)
        proj['format'] = 'portrait'
        proj['portrait_blur'] = True

        p_on = root / 'renders' / 'blur_on.mp4'
        p_off = root / 'renders' / 'blur_off.mp4'
        render_documentary(root, proj, plan, p_on, 720, 1280)
        proj['portrait_blur'] = False
        render_documentary(root, proj, plan, p_off, 720, 1280)

        dst_on = OUT_DIR / '01_portrait_9x16_blur_on_720x1280.mp4'
        dst_off = OUT_DIR / '02_portrait_9x16_blur_off_720x1280.mp4'
        import shutil
        shutil.copy2(p_on, dst_on)
        shutil.copy2(p_off, dst_off)
        return [dst_on, dst_off]


def render_pillar2_immersive_mg_showcase() -> Path:
    """Render 1920x1080 showcase of Immersive Motion Graphics (Scene Blended vs Pure Black, Left vs Right Media Box, Non-Box)."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    dst = OUT_DIR / '03_immersive_motion_graphics_showcase_1080p.mp4'
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / 'sources').mkdir()
        clip = root / 'sources' / 'S01.mp4'
        _make_rich_source_video(clip, 22.0, 'LIVE TIMELINE FOOTAGE', 'CONTINUOUS SCENE', (55, 135, 195), (195, 135, 70), 196.0)
        proj = {
            'id': 'bb22000000000002',
            'title': 'Immersive Motion Graphics Showcase',
            'edit_mode': 'documentary',
            'assets': [{'id': 'a1', 'name': 'S01.mp4', 'original_name': 'S01.mp4', 'kind': 'video', 'path': 'sources/S01.mp4', 'duration': 22.0}],
            'scenes': [{'id': 'sc1', 'asset_id': 'a1', 'in_s': 0.0, 'frame_in': 0, 'frame_out': 660}],
            'motion_graphics': {'enabled': True, 'design': {'episode_theme': 'classic'}},
        }
        demos = [
            {
                'id': 'mg_demo_01',
                'template': 'investigative_findings',
                'start_s': 0.0, 'end_s': 6.0, 'enabled': True,
                'immersive': {'background_treatment': 'scene_blended', 'media_position': 'left', 'text_color': '#F4F1EA'},
                'content': {
                    'title': 'SCENE BLENDED · LEFT LIVE MEDIA BOX',
                    'findings': [
                        {'title': 'HARBOR GATE CAMERA', 'subline': 'Continuous live video shrinks into Left box', 'status': 'VERIFIED'},
                        {'title': 'BADGE AUDIT LOG', 'subline': 'Open-canvas typography over blurred scene', 'status': 'CONFIRMED'},
                    ],
                },
            },
            {
                'id': 'mg_demo_02',
                'template': 'legal_proceedings',
                'start_s': 6.0, 'end_s': 12.0, 'enabled': True,
                'immersive': {'background_treatment': 'pure_black', 'media_position': 'right', 'text_color': '#FDE68A'},
                'content': {
                    'court': 'PURE BLACK · RIGHT LIVE MEDIA BOX',
                    'defendant': 'CUSTOM AMBER TEXT (#FDE68A)',
                    'charges': ['Count I — Harbor Ledger Tampering', 'Count II — Obstruction of Audit'],
                    'stamp': 'ARRAIGNED',
                },
            },
            {
                'id': 'mg_demo_03',
                'template': 'chronological_timeline',
                'start_s': 12.0, 'end_s': 18.0, 'enabled': True,
                'immersive': {'background_treatment': 'scene_blended', 'text_color': '#BAE6FD'},
                'content': {
                    'title': 'NON-BOX CATEGORY · SCENE BLENDED RAIL',
                    'events': [
                        {'date': '10:15 PM', 'event': 'Harbor Pier gate unlocked'},
                        {'date': '10:42 PM', 'event': 'Silver sedan captured on CCTV'},
                        {'date': '11:08 PM', 'event': 'Final cell tower ping along Route 9'},
                    ],
                },
            },
        ]
        fps = 24
        width, height = 1280, 720
        ff = imageio_ffmpeg.get_ffmpeg_exe()
        raw_vid = root / 'raw_mg.mp4'
        cmd = [
            ff, '-hide_banner', '-loglevel', 'error', '-y', '-nostdin',
            '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{width}x{height}', '-r', str(fps), '-i', '-',
            '-f', 'lavfi', '-i', 'sine=frequency=174:sample_rate=48000:duration=18',
            '-af', 'volume=0.06',
            '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '19', '-pix_fmt', 'yuv420p',
            '-c:a', 'aac', '-b:a', '160k', '-shortest', str(dst),
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        try:
            refreshed = KB.refresh_sequence_handoffs(demos, proj, root, fps=fps)
            for spec in refreshed:
                seq_obj = mr.build_spec_sequence(spec, project=proj, root=root, fps=fps)
                frames = int(round(6.0 * fps))
                for i in range(frames):
                    im = mr.render_frame(seq_obj, i / float(fps), width, height, {})
                    proc.stdin.write(im.tobytes())
                imm_b = getattr(seq_obj, '_cached_immersive_bundle', None)
                if imm_b and imm_b[3]:
                    imm_b[3].close()
        finally:
            proc.stdin.close()
            proc.wait(timeout=120)
    return dst


def render_pillars_3_4_5_integrated_showcase() -> Path:
    """Render integrated 720p documentary showcasing Opening Hook, Soundbite Cutaways, Optical Transitions & 6 Name Labels."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    dst = OUT_DIR / '04_cutaways_hooks_transitions_name_labels_720p.mp4'
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for sub in ('sources', 'assets', 'inputs', 'renders'):
            (root / sub).mkdir()
        ff = imageio_ffmpeg.get_ffmpeg_exe()

        # Create 3 Opening Hook speaker clips + 1 long Detective interview + 1 Harbor CCTV B-roll + 2 verified photos
        _make_rich_source_video(root / 'sources' / 'S01.mp4', 12.0, 'HOOK SPEAKER 1', '911 DISPATCH SUPERVISOR', (150, 80, 85), (90, 60, 70), 215.0)
        _make_rich_source_video(root / 'sources' / 'S02.mp4', 12.0, 'HOOK SPEAKER 2', 'HARBOR AUDITOR', (75, 125, 165), (55, 95, 135), 240.0)
        _make_rich_source_video(root / 'sources' / 'S03.mp4', 28.0, 'DETECTIVE INTERVIEW', 'DET. MARCUS COLE', (95, 115, 145), (65, 85, 115), 195.0)
        _make_rich_source_video(root / 'sources' / 'S04.mp4', 20.0, 'HARBOR PIER CCTV', 'WAREHOUSE CAMERA 04', (60, 145, 135), (45, 105, 105), 165.0)
        _make_case_photo(root / 'assets' / 'Dana_Whitfield.jpg', 'VERIFIED PERSON PHOTOGRAPH', 'DANA WHITFIELD · HARBOR CLERK', (34, 48, 72))
        _make_case_photo(root / 'assets' / 'Silver_Sedan_Evidence.jpg', 'FORENSIC EVIDENCE STILL', 'EXHIBIT A-14 · SILVER SEDAN AT PIER 4', (52, 44, 36))

        subprocess.run([
            ff, '-hide_banner', '-loglevel', 'error', '-y',
            '-f', 'lavfi', '-i', 'sine=frequency=190:sample_rate=48000:duration=12.0',
            '-af', 'volume=0.10', '-ac', '2', '-c:a', 'pcm_s16le', str(root / 'inputs' / 'voice.wav'),
        ], check=True)

        script = (
            "Beat: 001\n"
            "Type: DOCUMENTARY SOUND BITE\n"
            "Narration State: PAUSED (Suspended at 00:00:00,000)\n"
            "Footage Audio: UNMUTED (100% Live Speech)\n"
            "Video File: S01.mp4\n"
            "Source IN: 00:00:00,500\n"
            "Source OUT: 00:00:03,500\n"
            "Duration: 00:00:03,000\n"
            "Speaker: Claire Bennett — 911 Shift Supervisor\n"
            "On-screen Caption: None\n"
            "Beat: 002\n"
            "Type: DOCUMENTARY SOUND BITE\n"
            "Narration State: PAUSED (Suspended at 00:00:00,000)\n"
            "Footage Audio: UNMUTED (100% Live Speech)\n"
            "Video File: S02.mp4\n"
            "Source IN: 00:00:04,000\n"
            "Source OUT: 00:00:07,000\n"
            "Duration: 00:00:03,000\n"
            "Speaker: Elena Rostova — Senior Harbor Auditor\n"
            "On-screen Caption: None\n"
            "Beat: 003\n"
            "Type: NARRATION (VOICE OVER)\n"
            "Narration State: PLAYING\n"
            "Narration Clock: 00:00:00,000 --> 00:00:06,000\n"
            "Footage Audio: MUTED (0%)\n"
            "Video File: S04.mp4\n"
            "Source IN: 00:00:00,000\n"
            "Source OUT: 00:00:06,000\n"
            "On-screen Caption: None\n"
            "Beat: 004\n"
            "Type: DOCUMENTARY SOUND BITE\n"
            "Narration State: PAUSED (Suspended at 00:00:06,000)\n"
            "Footage Audio: UNMUTED (100% Live Speech)\n"
            "Video File: S03.mp4\n"
            "Source IN: 00:00:01,000\n"
            "Source OUT: 00:00:19,000\n"
            "Duration: 00:00:18,000\n"
            "Speaker: Detective Marcus Cole — Lead Homicide Investigator\n"
            "On-screen Caption: None\n"
            "Beat: 005\n"
            "Type: NARRATION (VOICE OVER)\n"
            "Narration State: PLAYING\n"
            "Narration Clock: 00:00:06,000 --> 00:00:12,000\n"
            "Footage Audio: MUTED (0%)\n"
            "Video File: S02.mp4\n"
            "Source IN: 00:00:00,000\n"
            "Source OUT: 00:00:06,000\n"
            "On-screen Caption: None\n"
        )
        bites = []

        proj = {
            'id': 'cc33000000000003',
            'title': 'Integrated Pillars 3-4-5 Documentary Showcase',
            'profile': 'documentary',
            'edit_mode': 'documentary',
            'format': 'landscape',
            'production_script': {'text': script},
            'voiceover': {'path': 'inputs/voice.wav', 'name': 'voice.wav', 'duration': 12.0},
            'srt': {'blocks': [
                {'number': 1, 'start_ms': 100, 'end_ms': 5800, 'text': 'Along the quiet waterfront of Harbor Pier, three minutes changed the investigation forever.'},
                {'number': 2, 'start_ms': 6100, 'end_ms': 11800, 'text': 'However, inside the harbor warehouse ledger, detectives uncovered a crucial discrepancy.'},
            ]},
            'people': [{
                'id': 'p_dana', 'name': 'Dana Whitfield', 'role': 'Harbor Clerk',
                'photo': {'path': 'assets/Dana_Whitfield.jpg', 'mugshot': False}, 'show': True,
            }],
            'assets': [
                {'id': 'a_s01', 'name': 'S01.mp4', 'original_name': 'S01.mp4', 'kind': 'video', 'path': 'sources/S01.mp4', 'duration': 12.0, 'fps': 30.0, 'revision': 'r1'},
                {'id': 'a_s02', 'name': 'S02.mp4', 'original_name': 'S02.mp4', 'kind': 'video', 'path': 'sources/S02.mp4', 'duration': 12.0, 'fps': 30.0, 'revision': 'r1'},
                {'id': 'a_s03', 'name': 'S03.mp4', 'original_name': 'S03.mp4', 'kind': 'video', 'path': 'sources/S03.mp4', 'duration': 28.0, 'fps': 30.0, 'revision': 'r1'},
                {'id': 'a_s04', 'name': 'S04.mp4', 'original_name': 'S04.mp4', 'kind': 'video', 'path': 'sources/S04.mp4', 'duration': 20.0, 'fps': 30.0, 'revision': 'r1'},
                {'id': 'a_p1', 'name': 'Dana_Whitfield.jpg', 'original_name': 'Dana_Whitfield.jpg', 'kind': 'image', 'path': 'assets/Dana_Whitfield.jpg', 'revision': 'r1'},
                {'id': 'a_p2', 'name': 'Silver_Sedan_Evidence.jpg', 'original_name': 'Silver_Sedan_Evidence.jpg', 'kind': 'image', 'path': 'assets/Silver_Sedan_Evidence.jpg', 'revision': 'r1'},
            ],
            'person_overlay_settings': {'enabled': False, 'sfx_enabled': True, 'name_labels': {'enabled': True, 'default_design': 'auto_vary', 'default_animation': 'auto_vary', 'show_role': True}},
            'scenes': [],
        }
        proj, plan = prepare(proj, root, [], [], True, lambda _: True, allow_consecutive_bites=True)

        # Apply Pillar 4 Story-Led + Opening Hook Transitions automatically!
        tr_details = transitions.documentary_auto_details(proj['scenes'], style='cinematic')
        cuts = transitions.documentary_cuts(proj['scenes'])
        lengths = transitions.shot_frames(proj['scenes'], cuts)
        for c, det in tr_details.items():
            k, fr = transitions.fit_frames(det['key'], det['frames'], *lengths[c])
            proj['scenes'][c]['transition'] = k
            proj['scenes'][c]['transition_handle_frames'] = fr
            proj['scenes'][c]['transition_audio'] = det.get('audio', 'clean')
            proj['scenes'][c]['transition_source'] = 'auto'

        # Apply Pillar 3 Intelligent Automatic Soundbite Cutaways!
        import documentary_cutaways as DC
        cw_res = DC.analyse_project_soundbites(proj, root, sound=plan)
        proj['documentary_cutaways'] = cw_res['cutaways']

        # Add extra manual name labels so all 6 distinct designs appear across the 36s film!
        proj['animated_name_labels'] = [
            {'id': 'nl_m4', 'origin': 'manual', 'name': 'Harbor Pier · Gate 04', 'role': 'Waterfront Surveillance', 'start_s': 6.4, 'duration_s': 3.4, 'design': 'archival_casefile_tag', 'animation': 'typewriter_tag'},
            {'id': 'nl_m5', 'origin': 'manual', 'name': 'Audit Ledger #409', 'role': 'Forensic Accounting Exhibit', 'start_s': 30.4, 'duration_s': 3.4, 'design': 'floating_glass_badge', 'animation': 'glass_rise'},
        ]

        out_mp4 = root / 'renders' / 'integrated_showcase.mp4'
        render_documentary(root, proj, plan, out_mp4, 1280, 720)
        import shutil
        shutil.copy2(out_mp4, dst)
    return dst


if __name__ == '__main__':
    p1 = render_pillar1_portrait_pair()
    print('Rendered Pillar 1:', [x.name for x in p1])
    p2 = render_pillar2_immersive_mg_showcase()
    print('Rendered Pillar 2:', p2.name)
    p345 = render_pillars_3_4_5_integrated_showcase()
    print('Rendered Pillars 3-4-5:', p345.name)
