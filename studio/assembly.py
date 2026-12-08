"""Bounded, per-shot FFmpeg assembly; imported media, not AI generation."""
import json, os, subprocess, tempfile, uuid, hashlib, shutil, math
from pathlib import Path
from .production import probe, digest_file

def run(args,timeout=600):
    return subprocess.run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-threads','2',*args],check=True,capture_output=True,timeout=timeout)

def render(studio,p,out,aspect='vertical',*,cache=None):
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
    def asset_snapshot():
        return {shot['number']:{role:{'sha256':asset['sha256'],'kind':asset['kind']} for role,asset in studio.shot_assets(p,shot['number']).items()} for shot in plan['scenes']}
    initial_assets=asset_snapshot()
    total=sum(round(s['duration']*25) for s in plan['scenes'])/25
    cache_hits=0
    if cache is not None:
        cache=Path(cache)
        cache.mkdir(parents=True,exist_ok=True)
        if cache.is_symlink() or not cache.is_dir(): raise ValueError('invalid shot cache')
        ffmpeg_version=subprocess.run(['ffmpeg','-version'],check=True,capture_output=True,timeout=15).stdout.decode('utf-8',errors='replace').splitlines()[0]
    with tempfile.TemporaryDirectory(prefix='studio-render-',dir=out.parent) as directory:
        work=Path(directory); files=[]
        for index,shot in enumerate(plan['scenes']):
            d=round(shot['duration']*25)/25; assets=studio.shot_assets(p,shot['number']); v=assets['visual']; path=str(v['path']); args=['-filter_complex_threads','1']
            if {role:{'sha256':asset['sha256'],'kind':asset['kind']} for role,asset in assets.items()}!=initial_assets[shot['number']]:raise ValueError('shot inputs changed during assembly')
            dest=work/f'shot_{index:05}.mp4'
            if cache is not None:
                inputs={'schema':2,'ffmpeg':ffmpeg_version,'width':w,'height':h,'frames':round(d*25),'assets':{r:{'sha256':a['sha256'],'kind':a['kind']} for r,a in sorted(assets.items())}}
                key=hashlib.sha256(json.dumps(inputs,sort_keys=True,separators=(',',':')).encode()).hexdigest()
                entry=cache/key
                if entry.exists() or entry.is_symlink():
                    read_cache(entry,inputs,dest,w,h,d)
                    files.append(dest.name);cache_hits+=1;continue
            if v['kind']=='image': args+=['-loop','1','-framerate','25']
            args+=['-protocol_whitelist','file,pipe','-i',path]; audio=[]; filters=[]
            filters.append(f'[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=25,tpad=stop_mode=clone:stop_duration={d},trim=duration={d},setpts=PTS-STARTPTS,format=yuv420p[v]')
            k=1
            # Imported video source audio is intentionally ignored to prevent accidental unlicensed audio.
            for role,gain in [('narration',1.0),('music',0.22)]:
                if role in assets:
                    args+=['-protocol_whitelist','file,pipe','-i',str(assets[role]['path'])]
                    label=f'a{k}'; filters.append(f'[{k}:a]aresample=48000,aformat=channel_layouts=stereo,volume={gain},apad,atrim=duration={d},asetpts=PTS-STARTPTS[{label}]');audio.append(label);k+=1
            if not audio:
                args+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo'];filters.append(f'[{k}:a]atrim=duration={d},asetpts=PTS-STARTPTS[a]')
            elif len(audio)==1: filters.append(f'[{audio[0]}]alimiter=limit=0.95[a]')
            else:
                # Keep the dialogue foreground and duck the music bed using its speech signal.
                filters.append(f'[{audio[0]}]asplit=2[voice][side]')
                filters.append(f'[{audio[1]}][side]sidechaincompress=threshold=0.025:ratio=6:attack=15:release=250[ducked]')
                filters.append('[voice][ducked]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.95:level=0:latency=1[a]')
            run(args+['-filter_complex',';'.join(filters),'-map','[v]','-map','[a]','-t',str(d),'-c:v','libx264','-threads','2','-preset','veryfast','-crf','20','-c:a','aac','-ar','48000','-ac','2','-video_track_timescale','25000',str(dest)])
            if cache is not None:
                if {r:a['sha256'] for r,a in studio.shot_assets(p,shot['number']).items()}!={r:a['sha256'] for r,a in assets.items()}: raise ValueError('shot inputs changed during render')
                write_cache(cache,entry,inputs,dest,w,h,d)
            files.append(dest.name)
        listing=work/'concat.txt';listing.write_text(''.join(f"file '{f}'\n" for f in files))
        tmp=work/'final.mp4';run(['-f','concat','-safe','1','-protocol_whitelist','file,pipe','-i',str(listing),'-c','copy','-movflags','+faststart',str(tmp)],timeout=900)
        meta=probe(tmp);duration=float(meta['format']['duration'])
        # Allow cumulative AAC packet padding, not large timing drift.
        if not math.isfinite(duration) or abs(duration-total)>max(.15,len(files)*.05): raise ValueError(f'export duration mismatch: {duration} vs {total}')
        streams={s['codec_type']:s for s in meta['streams']}
        if streams.get('video',{}).get('width')!=w or streams['video'].get('height')!=h or 'audio' not in streams: raise ValueError('export media validation failed')
        sha=digest_file(tmp)
        if documentary_review is not None and require_review(studio,p)['digest']!=documentary_review:
            raise ValueError('documentary review changed during assembly')
        if studio.plan(p)!=plan or asset_snapshot()!=initial_assets:
            raise ValueError('production inputs changed during assembly')
        os.link(tmp,out)
    return {'path':str(out),'sha256':sha,'duration':duration,'planned_duration':total,'width':w,'height':h,'shots':len(files),'cache_hits':cache_hits,'documentary_review_sha256':documentary_review,'quality':'technical assembly verified; creative quality not verified'}


def validate_segment(path,w,h,d):
    if path.is_symlink() or not path.is_file(): raise ValueError('invalid cached segment')
    meta=probe(path); streams={x['codec_type']:x for x in meta['streams']}
    v=streams.get('video',{}); a=streams.get('audio',{})
    if (v.get('width'),v.get('height'),v.get('codec_name'),v.get('avg_frame_rate'))!=(w,h,'h264','25/1') or a.get('codec_name')!='aac' or not math.isfinite(float(meta['format']['duration'])) or abs(float(meta['format']['duration'])-d)>.15:
        raise ValueError('cached segment media mismatch')

def read_cache(entry,inputs,dest,w,h,d):
    if entry.is_symlink() or not entry.is_dir(): raise ValueError('invalid cache entry')
    receipt=entry/'receipt.json'; media=entry/'segment.mp4'
    if receipt.is_symlink() or not receipt.is_file() or receipt.stat().st_size>65536:
        raise ValueError('invalid cache receipt')
    info=json.loads(receipt.read_text())
    if info.get('inputs')!=inputs: raise ValueError('cached inputs mismatch')
    validate_segment(media,w,h,d)
    # Copy, rather than link, to isolate the final assembly from cache mutation.
    shutil.copyfile(media,dest)
    if digest_file(dest)!=info.get('sha256'): raise ValueError('cached segment digest mismatch')

def write_cache(cache,entry,inputs,source,w,h,d):
    validate_segment(source,w,h,d)
    with tempfile.TemporaryDirectory(prefix='.pending-',dir=cache) as temp:
        stage=Path(temp)/'entry';stage.mkdir()
        shutil.copyfile(source,stage/'segment.mp4')
        (stage/'receipt.json').write_text(json.dumps({'inputs':inputs,'sha256':digest_file(stage/'segment.mp4')},sort_keys=True))
        try: os.rename(stage,entry)
        except OSError:
            # A competing renderer may have published the same key. Validate it.
            check=Path(temp)/'check.mp4'
            read_cache(entry,inputs,check,w,h,d)
