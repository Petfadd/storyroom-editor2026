"""Render an actual documentary storyboard MP4 (`demos/name_labels_storyboard_showcase.mp4`)
showcasing all 6 distinct animated documentary name-label designs over real documentary
footage & portraits with independent entrance/exit animations and subtle `-23.5 dB` SFX.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import motion_render as mr
import motion_sfx as MSFX
import name_label_engine as NLE


SHOWCASE_SPECS = [
    {
        'id': 'nl_demo_01',
        'name': 'Detective Sarah Vance',
        'role': 'Lead Homicide Investigator · NYPD',
        'design': 'cinematic_editorial',
        'entrance_animation': 'line_reveal_slide',
        'exit_animation': 'crisp_dissolve',
        'accent_color': '#E2B45A',
        'background_opacity': 84,
        'sfx_enabled': True,
    },
    {
        'id': 'nl_demo_02',
        'name': 'Dr. Marcus Holloway',
        'role': 'Chief Digital Forensics Examiner',
        'design': 'investigative_glass_panel',
        'entrance_animation': 'glass_rise',
        'exit_animation': 'line_reveal_slide',
        'accent_color': '#5BA4E6',
        'background_opacity': 82,
        'sfx_enabled': True,
    },
    {
        'id': 'nl_demo_03',
        'name': 'Elena Rostova',
        'role': 'Key Eyewitness · Neighbor',
        'design': 'archival_paper_reveal',
        'entrance_animation': 'staggered_name_role',
        'exit_animation': 'crisp_dissolve',
        'accent_color': '#C84B4B',
        'background_opacity': 92,
        'sfx_enabled': True,
    },
    {
        'id': 'nl_demo_04',
        'name': 'Julian Mercer, Esq.',
        'role': 'Assistant District Attorney',
        'design': 'premium_kinetic_typography',
        'entrance_animation': 'line_reveal_slide',
        'exit_animation': 'staggered_name_role',
        'accent_color': '#4FB8A6',
        'background_opacity': 86,
        'sfx_enabled': True,
    },
    {
        'id': 'nl_demo_05',
        'name': 'Capt. Raymond Ortiz',
        'role': 'Transit Bureau Commander',
        'design': 'minimal_cinematic_frame',
        'entrance_animation': 'letter_settle',
        'exit_animation': 'crisp_dissolve',
        'accent_color': '#D97757',
        'background_opacity': 78,
        'sfx_enabled': True,
    },
    {
        'id': 'nl_demo_06',
        'name': 'Claire Sterling',
        'role': 'Investigative Journalist',
        'design': 'dual_layer_cinematic_reveal',
        'entrance_animation': 'staggered_name_role',
        'exit_animation': 'glass_rise',
        'accent_color': '#9B87F5',
        'background_opacity': 88,
        'sfx_enabled': True,
    },
]


def main():
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    prod_sources = ROOT / 'projects' / 'ca5ef11e00000001' / 'sources'
    vids = sorted(prod_sources.glob('*.mp4'))
    out_dir = ROOT / 'demos'
    out_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = out_dir / 'name_labels_storyboard_showcase.mp4'

    fps = 24
    seg_dur = 4.0
    w, h = 1280, 720

    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        seg_files = []
        sheet_tiles = []

        for idx, spec_base in enumerate(SHOWCASE_SPECS):
            src_vid = vids[idx % len(vids)]
            seek_s = 2.0 + (idx * 3.5)
            bg_mp4 = td_p / f'bg_{idx:02d}.mp4'
            subprocess.run([
                ff, '-y', '-hide_banner', '-loglevel', 'error',
                '-ss', f'{seek_s:.2f}', '-i', str(src_vid),
                '-t', f'{seg_dur:.2f}',
                '-vf', f'scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={fps},format=rgb24',
                '-an', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '18',
                str(bg_mp4),
            ], check=True)

            # Decode background RGB frames
            raw_proc = subprocess.run([
                ff, '-hide_banner', '-loglevel', 'error',
                '-i', str(bg_mp4),
                '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-',
            ], capture_output=True, check=True)
            n_frames = int(seg_dur * fps)
            frame_bytes = w * h * 3
            bg_buf = np.frombuffer(raw_proc.stdout[:n_frames * frame_bytes], dtype=np.uint8)
            actual_frames = len(bg_buf) // frame_bytes
            bg_frames = bg_buf[:actual_frames * frame_bytes].reshape((actual_frames, h, w, 3))

            spec = {
                **spec_base,
                'start_s': 0.25,
                'end_s': seg_dur - 0.20,
                'duration_s': seg_dur - 0.45,
            }

            # Synthesize subtle entrance SFX + soft room tone
            sr = MSFX.SAMPLE_RATE
            total_samples = int(round(seg_dur * sr))
            audio_stereo = np.zeros((total_samples, 2), dtype=np.float32)
            acc = MSFX._synth_editorial_accent('name_label_in', dur_s=0.38, gain_db=-23.5)
            st_i = int(round(0.25 * sr))
            end_i = min(total_samples, st_i + len(acc))
            if end_i > st_i:
                audio_stereo[st_i:end_i] += acc[:end_i - st_i]
            wav_p = td_p / f'sfx_{idx:02d}.wav'
            MSFX.write_wav_s16(wav_p, audio_stereo)

            seg_out = td_p / f'seg_{idx:02d}.mp4'
            enc = subprocess.Popen([
                ff, '-y', '-hide_banner', '-loglevel', 'error',
                '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{w}x{h}', '-r', str(fps), '-i', '-',
                '-i', str(wav_p),
                '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p',
                '-c:a', 'aac', '-b:a', '160k', '-shortest',
                str(seg_out),
            ], stdin=subprocess.PIPE)

            design_title = NLE.LABEL_DESIGNS[NLE.canonical_design(spec['design'])][0]
            badge_font = NLE._font('mono', 15)

            for f_i in range(actual_frames):
                t_now = f_i / float(fps)
                base_im = Image.fromarray(bg_frames[f_i], 'RGB').convert('RGBA')
                if spec['start_s'] <= t_now <= spec['end_s']:
                    lbl_rgba = NLE.render_name_label_frame(spec, t_now - spec['start_s'], w, h)
                    base_im = Image.alpha_composite(base_im, lbl_rgba)

                # Subtle top-right reference tag naming the active design style & animations
                d_tag = ImageDraw.Draw(base_im)
                tag_txt = f"0{idx+1}/06 · {design_title.upper()}  (IN: {spec['entrance_animation']} | OUT: {spec['exit_animation']})"
                tw = int(d_tag.textlength(tag_txt, font=badge_font))
                d_tag.rounded_rectangle((w - tw - 38, 20, w - 18, 48), radius=6, fill=(10, 14, 22, 195), outline=(255, 255, 255, 45))
                d_tag.text((w - tw - 28, 25), tag_txt, font=badge_font, fill=(235, 242, 252, 240))

                rgb_out = base_im.convert('RGB')
                enc.stdin.write(rgb_out.tobytes())
                if f_i == int(actual_frames * 0.48):
                    sheet_tiles.append(rgb_out.resize((640, 360), Image.Resampling.LANCZOS))

            enc.stdin.close()
            enc.wait()
            seg_files.append(seg_out)

        concat_txt = td_p / 'concat.txt'
        concat_txt.write_text(''.join(f"file '{p.resolve()}'\n" for p in seg_files), encoding='utf-8')
        subprocess.run([
            ff, '-y', '-hide_banner', '-loglevel', 'error',
            '-f', 'concat', '-safe', '0', '-i', str(concat_txt),
            '-c', 'copy', '-movflags', '+faststart',
            str(out_mp4),
        ], check=True)

        # Save 2x3 visual verification sheet of all 6 designs over real documentary footage
        verify_dir = Path('/tmp/verify_sheets')
        verify_dir.mkdir(parents=True, exist_ok=True)
        nl_sheet = Image.new('RGB', (1280, 1080), (8, 11, 16))
        for i, tile in enumerate(sheet_tiles):
            col, row = i % 2, i // 2
            nl_sheet.paste(tile, (col * 640, row * 360))
        nl_sheet.save(verify_dir / 'all_6_animated_name_labels_sheet.jpg', quality=92)

        # Also save 3x4 visual verification sheet of all 11 restored `storyroom-kit` motion graphics
        import json, kit_bridge as KB
        proj_root = ROOT / 'projects' / 'ca5ef11e00000001'
        proj = json.loads((proj_root / 'project.json').read_text(encoding='utf-8'))
        refreshed = KB.refresh_sequence_handoffs(proj['motion_graphics']['sequences'], proj, proj_root, fps=24)
        mg_sheet = Image.new('RGB', (1920, 1080), (8, 11, 16))
        for idx, s in enumerate(refreshed[:11]):
            seq = mr.build_spec_sequence(s, project=proj, root=proj_root, fps=24)
            mid_t = min(3.2, max(1.2, seq.duration_s * 0.52))
            fr = mr.render_frame(seq, mid_t, 1920, 1080, {}).convert('RGB').resize((640, 270), Image.Resampling.LANCZOS)
            col, row = idx % 3, idx // 3
            mg_sheet.paste(fr, (col * 640, row * 270))
        mg_sheet.save(verify_dir / 'all_11_restored_motion_graphics_sheet.jpg', quality=92)

    print(f"Rendered showcase MP4: {out_mp4} ({out_mp4.stat().st_size} bytes)")


if __name__ == '__main__':
    main()
