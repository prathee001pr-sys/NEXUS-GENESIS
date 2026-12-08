"""Bounded, per-shot FFmpeg assembly; imported media, not AI generation."""
import json, os, subprocess, tempfile, uuid
from pathlib import Path
from .production import probe, digest_file

def run(args,timeout=600):
    return subprocess.run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-threads','2',*args],check=True,capture_output=True,timeout=timeout)

def render(studio,p,out,aspect='vertical'):
    sizes={'vertical':(720,1280),'landscape':(1280,720),'square':(720,720)}
    if aspect not in sizes: raise ValueError('invalid aspect')
    w,h=sizes[aspect]; out=Path(out).resolve()
    if out.suffix.lower()!='.mp4' or out.exists(): raise ValueError('new MP4 output required')
    report=studio.quality(p)
    if not report['ready_to_assemble']: raise ValueError('quality blockers: '+json.dumps(report['findings'],ensure_ascii=False))
    out.parent.mkdir(parents=True,exist_ok=True)
    plan=studio.plan(p); documentary_review=None
    if plan['mode']=='documentary':
        from .documentary import require_review
        documentary_review=require_review(studio,p)['digest']
    total=sum(round(s['duration']*25) for s in plan['scenes'])/25
    with tempfile.TemporaryDirectory(prefix='studio-render-',dir=out.parent) as directory:
        work=Path(directory); files=[]
        for index,shot in enumerate(plan['scenes']):
            d=round(shot['duration']*25)/25; assets=studio.shot_assets(p,shot['number']); v=assets['visual']; path=str(v['path']); args=['-filter_complex_threads','1']
            if v['kind']=='image': args+=['-loop','1','-framerate','25']
            args+=['-i',path]; audio=[]; filters=[]
            filters.append(f'[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=25,tpad=stop_mode=clone:stop_duration={d},trim=duration={d},setpts=PTS-STARTPTS,format=yuv420p[v]')
            k=1
            # Imported video source audio is intentionally ignored to prevent accidental unlicensed audio.
            for role,gain in [('narration',1.0),('music',0.22)]:
                if role in assets:
                    args+=['-i',str(assets[role]['path'])]
                    label=f'a{k}'; filters.append(f'[{k}:a]aresample=48000,aformat=channel_layouts=stereo,volume={gain},apad,atrim=duration={d},asetpts=PTS-STARTPTS[{label}]');audio.append(label);k+=1
            if not audio:
                args+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo'];filters.append(f'[{k}:a]atrim=duration={d},asetpts=PTS-STARTPTS[a]')
            elif len(audio)==1: filters.append(f'[{audio[0]}]alimiter=limit=0.95[a]')
            else: filters.append(''.join(f'[{a}]' for a in audio)+f'amix=inputs={len(audio)}:duration=longest:normalize=0,alimiter=limit=0.95[a]')
            dest=work/f'shot_{index:05}.mp4'
            run(args+['-filter_complex',';'.join(filters),'-map','[v]','-map','[a]','-t',str(d),'-c:v','libx264','-threads','2','-preset','veryfast','-crf','20','-c:a','aac','-ar','48000','-ac','2','-video_track_timescale','25000',str(dest)])
            files.append(dest.name)
        listing=work/'concat.txt';listing.write_text(''.join(f"file '{f}'\n" for f in files))
        tmp=work/'final.mp4';run(['-f','concat','-safe','1','-i',str(listing),'-c','copy','-movflags','+faststart',str(tmp)],timeout=900)
        meta=probe(tmp);duration=float(meta['format']['duration'])
        # Allow cumulative AAC packet padding, not large timing drift.
        if abs(duration-total)>max(.15,len(files)*.05): raise ValueError(f'export duration mismatch: {duration} vs {total}')
        streams={s['codec_type']:s for s in meta['streams']}
        if streams.get('video',{}).get('width')!=w or streams['video'].get('height')!=h or 'audio' not in streams: raise ValueError('export media validation failed')
        sha=digest_file(tmp)
        if documentary_review is not None and require_review(studio,p)['digest']!=documentary_review:
            raise ValueError('documentary review changed during assembly')
        os.link(tmp,out)
    return {'path':str(out),'sha256':sha,'duration':duration,'planned_duration':total,'width':w,'height':h,'shots':len(files),'documentary_review_sha256':documentary_review,'quality':'technical assembly verified; creative quality not verified'}
