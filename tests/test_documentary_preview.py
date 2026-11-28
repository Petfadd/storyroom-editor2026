import unittest
from documentary_preview import picture_plan
class PicturePlanTest(unittest.TestCase):
 def setUp(self):
  self.p={'voiceover':{'duration':4},'assets':[{'id':'a','kind':'video','duration':20}],'scenes':[{'frame_in':0,'frame_out':60,'asset_id':'a','in_s':1},{'frame_in':60,'frame_out':120,'asset_id':'a','in_s':5}]}
  self.b={'id':'b','pause_s':1,'source_in_s':10,'source_out_s':12,'asset_id':'a','asset_name':'a','created':1};self.plan={'bites':[self.b]}
 def test_cut_and_resume_at_original_picture_point(self):
  parts,tail,timeline=picture_plan(self.p,self.plan)
  self.assertEqual([(x['kind'],x['start'],x['frames']) for x in parts],[('base',1,30),('sound_bite',10,60),('base',2,30),('base',5,60)])
  self.assertEqual(timeline['duration_s'],6);self.assertEqual(tail,0)
 def test_tail_requires_explicit_consent(self):
  self.p['voiceover']['duration']=3.9
  with self.assertRaisesRegex(ValueError,'Confirm'):picture_plan(self.p,self.plan)
  self.assertAlmostEqual(picture_plan(self.p,self.plan,True)[1],.1)
 def test_fractional_frame_or_missing_media_blocks(self):
  self.b['pause_s']=1.01
  with self.assertRaisesRegex(ValueError,'align'):picture_plan(self.p,self.plan)
  self.b['pause_s']=1;self.p['scenes'][1]['asset_id']='missing'
  with self.assertRaises(ValueError):picture_plan(self.p,self.plan)

class ActualPreviewTest(unittest.TestCase):
 def test_real_preview_mixes_only_bite_and_resumes_narration(self):
  import tempfile,subprocess,hashlib
  from pathlib import Path
  import imageio_ffmpeg,av,numpy as np
  from documentary_preview import build
  from documentary import validate_bite
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);(root/'sources').mkdir();(root/'inputs').mkdir();(root/'renders').mkdir();ff=imageio_ffmpeg.get_ffmpeg_exe()
   voice=root/'inputs/voice.wav';source=root/'sources/video.mp4'
   subprocess.run([ff,'-v','error','-y','-f','lavfi','-i','sine=frequency=440:duration=2:sample_rate=48000','-f','lavfi','-i','sine=frequency=660:duration=2:sample_rate=48000','-filter_complex','[0:a][1:a]concat=n=2:v=0:a=1[a]','-map','[a]','-c:a','pcm_s16le',str(voice)],check=True)
   subprocess.run([ff,'-v','error','-y','-f','lavfi','-i','testsrc2=s=160x90:r=30:d=6','-f','lavfi','-i','sine=frequency=880:duration=6:sample_rate=48000','-c:v','libx264','-threads','2','-c:a','aac','-shortest',str(source)],check=True)
   p={'voiceover':{'path':'inputs/voice.wav','name':'voice.wav','duration':4},'assets':[{'id':'a','kind':'video','name':'video.mp4','path':'sources/video.mp4','duration':6,'revision':'v'}],'scenes':[{'frame_in':0,'frame_out':120,'asset_id':'a','in_s':0}]}
   b=validate_bite(p,root,{'asset_id':'a','pause_s':1,'source_in_s':3,'source_out_s':4},lambda p:True);plan={'version':1,'revision':1,'bites':[b]};hashes=[hashlib.sha256(x.read_bytes()).hexdigest() for x in (voice,source)];out=root/'renders/out.mp4'
   result=build(root,p,plan,out);self.assertAlmostEqual(result['duration_s'],5)
   with av.open(str(out)) as media:
    self.assertEqual(media.streams.video[0].frames,150);frames=[x.to_ndarray() for x in media.decode(audio=0)]
   # PyAV AAC output uses planar float channels.
   pcm=np.concatenate(frames,axis=1)[0];rate=48000
   def peak(t):
    y=pcm[int(t*rate):int((t+.25)*rate)];return np.fft.rfftfreq(len(y),1/rate)[np.abs(np.fft.rfft(y)).argmax()]
   for t,f in [(0.5,440),(1.3,880),(2.3,440),(3.3,660)]:self.assertAlmostEqual(peak(t),f,delta=6)
   self.assertEqual(hashes,[hashlib.sha256(x.read_bytes()).hexdigest() for x in (voice,source)])


class BuiltBeatStoryboardPreviewRegression(unittest.TestCase):
    """The Beat builder already includes soundbite pictures on the film clock."""

    def setUp(self):
        self.p={
            'voiceover':{'duration':4},
            'script_application':{'mode':'documentary_beat_review'},
            'documentary_beat_review':{'fitted_beats':[{'label':'001'}]},
            'assets':[{'id':'s1','kind':'video','duration':13}],
            'scenes':[
                {'frame_in':0,'frame_out':60,'asset_id':'s1','in_s':0,
                 'plan_row':{'script_beat':'001'}},
                {'frame_in':60,'frame_out':120,'asset_id':'s1','in_s':10,
                 'plan_row':{'script_beat':'002','bite_id':'b1'}},
                {'frame_in':120,'frame_out':180,'asset_id':'s1','in_s':2,
                 'plan_row':{'script_beat':'003'}},
            ],
        }
        self.plan={'bites':[{'id':'b1','created':1,'asset_id':'s1','asset_name':'S01.mp4',
                             'pause_s':2,'source_in_s':10,'source_out_s':12}]}

    def test_master_clock_does_not_double_insert_bite(self):
        parts,tail,timeline=picture_plan(self.p,self.plan)
        self.assertEqual(tail,0)
        self.assertEqual(timeline['duration_s'],6)
        self.assertEqual([(x['kind'],x['start'],x['frames']) for x in parts],
                         [('base',0.,60),('sound_bite',10.,60),('base',2.,60)])
        self.assertEqual(sum(x['frames'] for x in parts),180)

    def test_rejects_unmatched_soundbite_picture(self):
        self.p['scenes'][1]['plan_row'].pop('bite_id')
        with self.assertRaisesRegex(ValueError,'duration differs'):
            picture_plan(self.p,self.plan)

    def test_rejects_wrong_soundbite_source_range(self):
        self.p['scenes'][1]['in_s']=9
        with self.assertRaisesRegex(ValueError,'correct source audio range'):
            picture_plan(self.p,self.plan)

    def test_rejects_wrong_soundbite_asset(self):
        self.p['assets'].append({'id':'s2','kind':'video','duration':13})
        self.p['scenes'][1]['asset_id']='s2'
        with self.assertRaisesRegex(ValueError,'correct source audio range'):
            picture_plan(self.p,self.plan)


class ReviewPreviewDrawsApprovedOverlays(unittest.TestCase):
    """The cut-only review must not be an approximation of the film.

    The legacy preview path used to encode the picture alone: every name label, person
    card, CTA, sticker, motion graphic and the watermark were missing, so a reviewer
    signed off on a cut-only cut of a fully designed film. This runs the real review
    builder and proves the label ink reaches the review file's pixels, and that the
    review reports what it did.
    """

    def test_manual_name_label_is_drawn_in_the_review(self):
        import tempfile, subprocess
        from pathlib import Path
        import imageio_ffmpeg, av, numpy as np
        import name_label_engine as NLE
        from documentary_preview import build

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for sub in ('sources', 'inputs', 'renders'):
                (root / sub).mkdir()
            ff = imageio_ffmpeg.get_ffmpeg_exe()
            # The uploaded source carries its own audio, as a real interview clip does.
            subprocess.run([ff, '-v', 'error', '-y',
                            '-f', 'lavfi', '-i', 'testsrc2=s=160x90:r=30:d=4',
                            '-f', 'lavfi', '-i', 'sine=frequency=880:duration=4:sample_rate=48000',
                            '-c:v', 'libx264', '-threads', '2', '-c:a', 'aac', '-shortest',
                            str(root / 'sources/video.mp4')], check=True)
            subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi',
                            '-i', 'sine=frequency=440:duration=4:sample_rate=48000',
                            '-c:a', 'pcm_s16le', str(root / 'inputs/voice.wav')], check=True)
            project = {
                'voiceover': {'path': 'inputs/voice.wav', 'name': 'voice.wav', 'duration': 4},
                'assets': [{'id': 'a', 'kind': 'video', 'name': 'video.mp4',
                            'path': 'sources/video.mp4', 'duration': 4, 'revision': 'v'}],
                'scenes': [{'frame_in': 0, 'frame_out': 120, 'asset_id': 'a', 'in_s': 0}],
                # One producer-placed label: deterministic, and it does not depend on
                # speaker verification the way an automatic introduction does.
                'animated_name_labels': [{
                    'id': 'nl_manual_test', 'origin': 'manual', 'name': 'Ada Okafor',
                    'role': 'Investigative Reporter', 'start_s': 0.8, 'duration_s': 2.4,
                    'design': 'cinematic_editorial', 'position': 'lower_left'}],
                'person_overlay_settings': {'name_labels': {
                    'enabled': True, 'default_design': 'auto_vary'}},
            }
            # The legacy review path requires one bite (it exists to let a reviewer hear
            # the cut against the narration). The bite is cut from the same upload.
            from documentary import validate_bite
            asset = project['assets'][0]
            scene = {'frame_in': 0, 'frame_out': 120, 'asset_id': 'a', 'in_s': 0}
            bite = validate_bite(project, root, {
                'asset_id': 'a', 'pause_s': 1.0, 'source_in_s': 2.5,
                'source_out_s': 3.5}, lambda _p: True)
            plan = {'version': 1, 'revision': 1, 'bites': [bite]}
            project['scenes'] = [
                {'frame_in': 0, 'frame_out': 30, 'asset_id': 'a', 'in_s': 0},
                {'frame_in': 30, 'frame_out': 60, 'asset_id': 'a', 'in_s': 2.5},
                {'frame_in': 60, 'frame_out': 120, 'asset_id': 'a', 'in_s': 1.0}]
            labels = NLE.plan_animated_name_labels(project, root)
            self.assertEqual([lb['name'] for lb in labels], ['Ada Okafor'],
                             'the planner must carry the manual label into the review')

            out = root / 'renders/review.mp4'
            result = build(root, project, plan, out)
            self.assertTrue(result['overlays_rendered'],
                            'the review must report that it drew the film overlays')

            def frame(path, index):
                with av.open(str(path)) as media:
                    for i, f in enumerate(media.decode(video=0)):
                        if i == index:
                            return f.to_ndarray(format='rgb24').astype(np.int16)
                raise AssertionError(f'frame {index} missing from {path.name}')

            ink = np.asarray(NLE.render_name_label_frame(labels[0], 1.2, 640, 360)
                             .convert('RGBA'))[..., 3] > 8
            self.assertTrue(ink.any(), 'the design must render visible ink')
            # Compare a labelled frame with the same frame from a label-free review.
            project['person_overlay_settings']['name_labels']['enabled'] = False
            plain = root / 'renders/review-labels-off.mp4'
            build(root, project, plan, plain)
            with_labels = frame(out, 60)
            without = frame(plain, 60)
            delta = np.abs(with_labels - without)
            changed = float(delta[ink].mean())
            self.assertGreater(changed, 8.0,
                               f'the review drew no label ink ({changed:.1f} levels)')
            # The change must be real ink, not encoder rounding: a drawn label moves
            # pixels by tens of levels and touches thousands of them.
            self.assertGreater(int((delta > 8).any(axis=2).sum()), 1000,
                               'too few pixels changed for a drawn name label')
