"""Low-resolution, temporary playback proxy; never an export or an editorial change."""
import json, shutil, subprocess, threading, uuid
from pathlib import Path

import cv2
import imageio_ffmpeg
from color_filters import resolve_scene_filter, ffmpeg_lut_filter_expr

JOBS={}
GUARD=threading.Lock()


def status(root, pid, updated):
    with GUARD:
        job=JOBS.get(pid)
        if job and job['updated']==updated:
            result=dict(job)
        else:
            path=Path(root)/'.cache/continuous_preview/status.json'
            try:result=json.loads(path.read_text())
            except (OSError,ValueError):return {'status':'idle'}
    if result.get('updated')!=updated:return {'status':'stale'}
    if result.get('status')=='done' and not (Path(root)/'.cache/continuous_preview/preview.mp4').is_file():return {'status':'idle'}
    return result


_PREVIEW_RESOLUTIONS={'full':1.0,'half':0.5,'quarter':0.25}

def start(root, project, on_complete, resolution='half'):
    root=Path(root);pid=project['id'];updated=project['updated']
    res=float(_PREVIEW_RESOLUTIONS.get(resolution,0.5))
    with GUARD:
        existing=JOBS.get(pid)
        if existing and existing['status'] in ('queued','running'):
            raise ValueError('A smooth preview is already being prepared. Please wait.')
        job={'status':'queued','progress':0,'updated':updated,'detail':'Preparing a temporary preview.',
             'resolution':resolution};JOBS[pid]=job
    threading.Thread(target=_run,args=(root,project,job,on_complete,res),daemon=True,name='preview-'+pid).start()
    return dict(job)


def _run(root,p,job,on_complete,resolution=0.5):
    ff=imageio_ffmpeg.get_ffmpeg_exe();base=root/'.cache/continuous_preview';base.mkdir(parents=True,exist_ok=True)
    work=base/('work-'+uuid.uuid4().hex);work.mkdir();segments=[]
    def update(**kw):
        with GUARD:job.update(kw)
    try:
        assets={a['id']:a for a in p['assets']};scenes=p['scenes'];last=0
        if not scenes:raise ValueError('Build a storyboard before preparing a preview.')
        for i,s in enumerate(scenes):
            a=assets.get(s.get('asset_id'));frames=s['frame_out']-s['frame_in']
            if not a or frames<=0 or s['frame_in']!=last:raise ValueError(f'Scene {i+1} has missing media or a timeline gap.')
            if s.get('transition')!='cut':raise ValueError('This temporary preview currently supports clean cuts only.')
            path=(root/a['path']).resolve()
            if not path.is_relative_to(root.resolve()) or not path.is_file():raise ValueError(f'Scene {i+1} media is missing.')
            if a['kind']=='video' and (s['in_s']<0 or s['in_s']+frames/30>a['duration']+.001):raise ValueError(f'Scene {i+1} footage is too short.')
            if a['kind'] not in ('video','image'):raise ValueError(f'Scene {i+1} has unsupported media.')
            last=s['frame_out']
        # Fixed light-weight geometry preserves project aspect without changing export settings.
        # resolution: 1.0=full (640p), 0.5=half (320p), 0.25=quarter (160p)
        aspects={'landscape':(16,9),'portrait':(9,16),'square':(1,1),'vertical_4_5':(4,5),'cinema':(239,100)}
        aw,ah=aspects.get(p.get('format'),(16,9))
        base_w=max(2,int(640*aw/max(aw,ah))//2*2);base_h=max(2,int(640*ah/max(aw,ah))//2*2)
        w=max(2,int(base_w*resolution)//2*2);h=max(2,int(base_h*resolution)//2*2)
        is_portrait_9_16 = p.get('format') == 'portrait'
        portrait_blur = bool(p.get('portrait_blur', True))
        cw = w
        ch = max(2, int(round(w * 9.0 / 16.0)) // 2 * 2) if is_portrait_9_16 else h
        update(status='running')
        for i,s in enumerate(scenes):
            a=assets[s['asset_id']];path=root/a['path'];frames=s['frame_out']-s['frame_in'];out=work/f'{i:05}.mp4'
            update(progress=round(90*i/len(scenes),1),detail=f'Preparing scene {i+1} of {len(scenes)}')
            cmd=[ff,'-nostdin','-y','-v','error','-threads','2']
            if a['kind']=='image':
                # v17: the same clean, centred still the export uses.
                from clean_photo_framing import framed_still_file
                derived=work/(f'still-{i:05}.jpg')
                framed_still_file(path,derived,cw,ch,a.get('crop'))
                cmd+=['-i',str(derived)]
            else:cmd+=['-ss',str(s['in_s']),'-i',str(path)]
            scale=s.get('picture_scale',p.get('picture_scale',100))
            pan_y=float(s.get('picture_pan_y') or 0.0)
            pan_x=float(s.get('picture_pan_x') or 0.0)
            if isinstance(scale,bool) or not isinstance(scale,int) or not 50<=scale<=250:raise ValueError('Invalid picture scale.')
            sw=max(2,(round(cw*scale/100)//2)*2);sh=max(2,(round(ch*scale/100)//2)*2)
            # Per-scene colour filter (footage-only scope): grade after scale/crop,
            # before the time-base reset. `apply_to_overlays` full-composition grading
            # is not used in this low-res preview proxy.
            scene_filter = resolve_scene_filter(s, p)
            # A still is decoded once and repeated (v19), not re-read for every frame.
            vf=('loop=loop=-1:size=1,settb=1/30,setpts=N,' if a['kind']=='image' else '')+f'scale={cw}:{ch}:force_original_aspect_ratio=decrease,pad={cw}:{ch}:(ow-iw)/2:(oh-ih)/2'
            if scale!=100 or abs(pan_y)>0.01 or abs(pan_x)>0.01:
                dx=int(round(cw*(pan_x*0.0045)));dy=int(round(ch*(pan_y*0.0045)))
                left=int(round((cw-sw)/2.0+dx));top=int(round((ch-sh)/2.0+dy))
                cx=max(0,-left);cy=max(0,-top);px=max(0,left);py=max(0,top)
                cwc=max(2,min(sw-cx,cw-px));chc=max(2,min(sh-cy,ch-py))
                cwc=(cwc//2)*2 or 2;chc=(chc//2)*2 or 2
                vf+=f',scale={sw}:{sh},crop={cwc}:{chc}:{cx}:{cy},pad={cw}:{ch}:{px}:{py}:black'
            if scene_filter:
                cf_expr = ffmpeg_lut_filter_expr(scene_filter, tag=f'prev{i}')
                if cf_expr:
                    vf+=',' + cf_expr + ',format=yuv420p'
            vf+=',fps=30,setsar=1'
            if is_portrait_9_16:
                if portrait_blur:
                    fc=(f'[0:v]{vf},split=2[_pfg][_pbg];'
                        f'[_pbg]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=20:3,eq=brightness=-0.06:saturation=0.92[_pbgb];'
                        f'[_pbgb][_pfg]overlay=0:(H-h)/2:format=auto,setsar=1,format=yuv420p[pout]')
                else:
                    fc=f'[0:v]{vf},pad={w}:{h}:0:(oh-ih)/2:black,setsar=1,format=yuv420p[pout]'
                cmd+=['-filter_complex',fc,'-map','[pout]','-frames:v',str(frames),'-an','-c:v','libx264','-preset','ultrafast','-crf','27','-threads','2','-video_track_timescale','90000',str(out)]
            else:
                vf+=',format=yuv420p'
                cmd+=['-vf',vf,'-frames:v',str(frames),'-an','-c:v','libx264','-preset','ultrafast','-crf','27','-threads','2','-video_track_timescale','90000',str(out)]
            result=subprocess.run(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=max(120,frames/30*20))
            if result.returncode:raise ValueError(f'Scene {i+1} could not be decoded: '+result.stderr.decode(errors='replace')[-400:])
            cap=cv2.VideoCapture(str(out));count=int(cap.get(cv2.CAP_PROP_FRAME_COUNT));cap.release()
            if count!=frames:raise ValueError(f'Scene {i+1} produced {count} of {frames} frames; preview stopped rather than freezing or shortening it.')
            segments.append(out)
        listing=work/'files.txt';listing.write_text(''.join("file '"+str(x.resolve()).replace("'", "'\\''")+"'\n" for x in segments))
        update(progress=92,detail='Joining clips and continuous narration')
        cmd=[ff,'-nostdin','-y','-v','error','-f','concat','-safe','0','-i',str(listing)]
        voice=p.get('voiceover')
        if voice:
            audio=(root/voice['path']).resolve()
            if not audio.is_relative_to(root.resolve()) or not audio.is_file():raise ValueError('Narration file is missing.')
            cmd+=['-i',str(audio),'-map','0:v:0','-map','1:a:0','-c:a','aac','-b:a','96k']
        else:cmd+=['-map','0:v:0','-an']
        temp=work/'preview.mp4';cmd+=['-t',str(last/30),'-c:v','copy','-movflags','+faststart',str(temp)]
        result=subprocess.run(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=max(120,last/30*4))
        if result.returncode:raise ValueError('Could not join preview: '+result.stderr.decode(errors='replace')[-400:])
        cap=cv2.VideoCapture(str(temp));count=int(cap.get(cv2.CAP_PROP_FRAME_COUNT));cap.release()
        if count!=last:raise ValueError(f'Preview has {count} frames instead of {last}.')
        # The caller checks the version and publishes under the project lock.
        if not on_complete(p['updated'],temp,base):update(status='stale',detail='The project changed; prepare a new preview.')
        else:update(status='done',progress=100,detail='Temporary smooth preview ready.')
    except Exception as e:update(status='error',detail=str(e)[:600])
    finally:shutil.rmtree(work,ignore_errors=True)
