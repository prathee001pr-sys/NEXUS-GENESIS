"""Offline dialogue synthesis, reviewed voice assignments and sample-accurate shot timing.
Only trusted installed executables and licensed local models; no hosted fallback.
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from .production import ProductionStudio, canonical, digest_file
from .native_attach import existing_slot
from .native_media import probe

RATE = 48000
DIRECTIONS = {'neutral': (155, 50), 'calm': (135, 43), 'urgent': (180, 58), 'somber': (125, 38)}


def profile(value):
    if not isinstance(value, dict):
        raise ValueError('voice profile must be an object')
    engine = value.get('engine')
    if engine == 'espeak':
        if set(value) != {'engine','voice','direction'} or value['direction'] not in DIRECTIONS or not isinstance(value['voice'],str) or not re.fullmatch(r'(hi|en)(\+[mf][1-4])?', value['voice']):
            raise ValueError('invalid local eSpeak voice profile')
    elif engine == 'piper':
        if set(value) != {'engine','model','config','model_sha256','config_sha256','speaker','length_scale'}:
            raise ValueError('invalid Piper profile fields')
        for key in ('model','config'):
            p = Path(value[key])
            if not p.is_absolute() or not p.is_file() or p.is_symlink() or p.suffix != ('.onnx' if key=='model' else '.json'):
                raise ValueError('explicit local Piper model/config required')
            if digest_file(p) != value[key+'_sha256']:
                raise ValueError('Piper model/config digest mismatch')
        if type(value['speaker']) is not int or not 0 <= value['speaker'] <= 10000 or type(value['length_scale']) not in (int,float) or not .7 <= value['length_scale'] <= 1.4:
            raise ValueError('invalid Piper voice controls')
    else:
        raise ValueError('unknown offline voice engine')
    return dict(value)


def plan(studio, project, number, voices):
    if type(number) is not int or number < 1:
        raise ValueError('invalid shot number')
    script = studio.screenplay(project)
    if number > len(script['shots']):
        raise ValueError('unknown shot')
    shot = script['shots'][number-1]
    if not shot['dialogue']:
        raise ValueError('shot contains no dialogue')
    required = {line['speaker'] for line in shot['dialogue']}
    if not isinstance(voices,dict) or set(voices) != required:
        raise ValueError('explicit profile required for each dialogue speaker')
    p = {'project':project,'number':number,'screenplay_sha256':hashlib.sha256(canonical(script).encode()).hexdigest(),
         'duration':shot['duration'],'lines':shot['dialogue'],'voices':{s:profile(voices[s]) for s in sorted(required)}}
    return p


def plan_sha(p):
    return hashlib.sha256(canonical(p).encode()).hexdigest()


def synthesize(text, voice, output):
    v = profile(voice)
    if not isinstance(text,str) or not text.strip() or len(text)>1000 or '\x00' in text:
        raise ValueError('invalid dialogue text')
    output = Path(output)
    if output.exists() or output.is_symlink():
        raise ValueError('output already exists')
    if v['engine']=='espeak':
        exe = shutil.which('espeak-ng') or shutil.which('espeak')
        if not exe: raise RuntimeError('install eSpeak NG or eSpeak')
        speed,pitch=DIRECTIONS[v['direction']]
        cmd=[exe,'-b','1','-v',v['voice'],'-s',str(speed),'-p',str(pitch),'-w',str(output),'--stdin']
    else:
        # Some Piper releases parse --config but load the adjacent config instead.
        if Path(v['config']).resolve()!=Path(v['model']+'.json').resolve():
            raise ValueError('Piper synthesis requires reviewed adjacent .onnx.json config')
        exe=shutil.which('piper')
        if not exe: raise RuntimeError('install a compatible Piper CLI in a separate environment')
        cmd=[exe,'--model',v['model'],'--config',v['config'],'--speaker',str(v['speaker']),'--length_scale',str(v['length_scale']),'--volume','0.9','--output_file',str(output)]
    subprocess.run(cmd,input=text+'\n',encoding='utf-8',check=True,timeout=120,shell=False)
    profile(v)  # Recheck reviewed weights/config after synthesis.
    probe(output,'audio')


def pcm(source, target, tempo=1):
    cmd=['ffmpeg','-nostdin','-v','error','-protocol_whitelist','file,pipe','-i',str(source),'-map','0:a:0']
    if tempo != 1: cmd += ['-af',f'atempo={tempo:.8f}']
    cmd+=['-ar',str(RATE),'-ac','1','-c:a','pcm_s16le',str(target)]
    subprocess.run(cmd,check=True,timeout=60,stdin=subprocess.DEVNULL)
    with wave.open(str(target),'rb') as f:
        if f.getnchannels()!=1 or f.getsampwidth()!=2 or f.getframerate()!=RATE: raise ValueError('unexpected PCM format')
        return f.readframes(f.getnframes())


def render_plan(p, output, *, engine=synthesize):
    output=Path(output)
    if output.suffix!='.wav' or output.exists() or output.is_symlink(): raise ValueError('new WAV required')
    total=round(p['duration']*RATE)
    if not 0<total<=120*RATE: raise ValueError('invalid shot duration')
    timeline=bytearray(total*2); receipts=[]; prev=0
    with tempfile.TemporaryDirectory() as work:
        work=Path(work)
        for i,line in enumerate(p['lines']):
            a,b=round(line['start']*RATE),round(line['end']*RATE)
            if not prev<=a<b<=total: raise ValueError('invalid sample timing')
            prev=b
            raw=work/f'{i}-raw.wav'; norm=work/f'{i}-pcm.wav'
            engine(line['text'],p['voices'][line['speaker']],raw)
            data=pcm(raw,norm); original=len(data)//2; tempo=1.0
            if not original or not any(data): raise ValueError('empty or silent synthesized speech')
            capacity=b-a
            if original>capacity:
                tempo=original/capacity*1.03
                if tempo>1.25: raise ValueError('dialogue too long for slot; revise screenplay timing or voice speed')
                data=pcm(raw,work/f'{i}-fit.wav',tempo)
            frames=len(data)//2
            if not frames or frames>capacity: raise ValueError('dialogue exceeds slot after bounded tempo adjustment')
            timeline[a*2:(a+frames)*2]=data
            receipts.append({'speaker':line['speaker'],'start_sample':a,'end_sample':a+frames,'slot_end_sample':b,'tempo':round(tempo,6),'engine':p['voices'][line['speaker']]['engine']})
        with output.open('xb') as dst:
            with wave.open(dst,'wb') as f:
                f.setparams((1,2,RATE,0,'NONE','not compressed')); f.writeframes(timeline)
    return {'sha256':digest_file(output),'samples':total,'sample_rate':RATE,'lines':receipts,'voice_quality':'not evaluated','emotion_quality':'not evaluated'}


def attach_voice(studio, project, number, voices, reviewed_sha):
    existing_slot(studio,project,number,'narration')
    p=plan(studio,project,number,voices); digest=plan_sha(p)
    if digest!=reviewed_sha: raise ValueError('voice plan approval digest mismatch')
    with tempfile.TemporaryDirectory() as work:
        out=Path(work)/'dialogue.wav'; receipt=render_plan(p,out)
        aid=studio.import_media(out,'audio')
        if studio.asset(aid)['sha256']!=receipt['sha256']: raise ValueError('voice asset hash mismatch')
        if plan_sha(plan(studio,project,number,voices))!=digest: raise ValueError('voice plan changed during synthesis')
        with studio.db:
            studio.db.execute('CREATE TABLE IF NOT EXISTS voice_receipts(project TEXT, number INTEGER, asset TEXT NOT NULL REFERENCES media_assets(id), plan_sha TEXT NOT NULL, receipt TEXT NOT NULL, PRIMARY KEY(project,number))')
            studio.db.execute('INSERT INTO shot_media VALUES(?,?,?,?)',(project,number,'narration',aid))
            studio.db.execute('INSERT INTO voice_receipts VALUES(?,?,?,?,?)',(project,number,aid,digest,canonical(receipt)))
    return {'asset':aid,'plan_sha256':digest,**receipt}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',default='workspace');p.add_argument('action',choices=['digest','render']);p.add_argument('project');p.add_argument('shot',type=int);p.add_argument('voices');p.add_argument('--sha256')
    x=p.parse_args(); s=ProductionStudio(x.root)
    try:
        voices=json.loads(Path(x.voices).read_text(encoding='utf-8'))
        result={'sha256':plan_sha(plan(s,x.project,x.shot,voices))} if x.action=='digest' else attach_voice(s,x.project,x.shot,voices,x.sha256)
        print(json.dumps(result,ensure_ascii=False,indent=2))
    finally:s.db.close()

if __name__=='__main__':main()
