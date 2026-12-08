"""Local engine inventory and explicit, digest-reviewed operation dispatch."""
import argparse
import json
import shutil
import sqlite3
import importlib.util
from pathlib import Path
from .production import ProductionStudio
from .documentary import sha
from .native_attach import normalize_shot, wan_shot
from .creative_attach import lip_shot, render_shot, generate_reference
from .assembly import render
from .voice import attach_voice

def voice_operation(studio,project,number,voices_json,reviewed_sha):
    return attach_voice(studio,project,number,json.loads(voices_json),reviewed_sha)

# No dynamic import of provider names from user input or arbitrary command execution.
OPERATIONS={
    'voice':(voice_operation,('project','number','voices_json','reviewed_sha')),
    'normalize':(normalize_shot,('project','number','role','source')),
    'wan-shot':(wan_shot,('project','number','checkout','checkpoint','reference','seed')),
    'lip-shot':(lip_shot,('project','number','checkout','video_asset','audio_asset')),
    'composition':(render_shot,('project','number','composition')),
    'reference':(generate_reference,('project','character','angle','model','seed')),
    'assemble':(render,('p','out','aspect')),
}

def inventory():
    def module(n): return importlib.util.find_spec(n) is not None
    def cli(n): return shutil.which(n) is not None
    return {'engines':{
        'FFmpeg':{'binary_detected':cli('ffmpeg') and cli('ffprobe'),'integration':'real execution tested'},
        'OpenCV':{'module_detected':module('cv2'),'integration':'real execution tested'},
        'ComfyUI':{'integration':'loopback API fixture tested'},
        'Ollama':{'integration':'loopback API fixture tested'},
        'Wan2.2':{'integration':'native interface tested'},
        'Whisper':{'module_detected':module('whisper'),'integration':'native interface tested'},
        'ACE-Step':{'integration':'loopback API fixture tested'},
        'FLUX2':{'module_detected':module('diffusers'),'integration':'native interface tested'},
        'MuseTalk':{'integration':'native interface tested'},
        'HyperFrames':{'binary_detected':cli('hyperframes'),'integration':'native interface tested'},
        'PaddleOCR':{'module_detected':module('paddleocr'),'integration':'native interface tested'},
        'OpenMontage':{'integration':'reviewed architecture reference only; no execution'}},
        'readiness':'detection is not model readiness; no automatic install or external fallback',
        'voice_engines':{'eSpeak':{'binary_detected':cli('espeak-ng') or cli('espeak'),'integration':'real Hindi speech execution tested'},'Piper':{'binary_detected':cli('piper'),'integration':'local-model profile validation; inference unverified'}},
        'operations':{k:list(v[1]) for k,v in OPERATIONS.items()}}


def validate(request):
    if not isinstance(request,dict) or set(request)!={'operation','arguments'} or request['operation'] not in OPERATIONS:
        raise ValueError('unknown operation')
    args=request['arguments']; op=request['operation']; fields=OPERATIONS[op][1]
    if not isinstance(args,dict) or set(args)!=set(fields): raise ValueError('operation arguments mismatch')
    for k,v in args.items():
        if k in ('seed','number'):
            if type(v) is not int or v<0 or (k=='number' and v==0): raise ValueError('invalid numeric argument')
        elif not isinstance(v,str) or not v.strip() or len(v)>4096: raise ValueError('invalid text argument')
    return sha(request)


def execute(studio,request,reviewed_sha):
    digest=validate(request)
    if reviewed_sha!=digest: raise ValueError('operation approval digest mismatch')
    with studio.db:
        studio.db.execute('CREATE TABLE IF NOT EXISTS engine_requests(digest TEXT PRIMARY KEY, request TEXT NOT NULL, status TEXT NOT NULL, result TEXT)')
        try:
            studio.db.execute('INSERT INTO engine_requests VALUES(?,?,?,NULL)',(digest,json.dumps(request,sort_keys=True),'running'))
        except sqlite3.IntegrityError as exc:
            raise ValueError('operation already recorded; inspect status before any new request') from exc
    try:
        handler=OPERATIONS[request['operation']][0]
        result=handler(studio,**request['arguments'])
        serialized=json.dumps(result,ensure_ascii=False,default=str,sort_keys=True)
    except Exception as exc:
        with studio.db: studio.db.execute('UPDATE engine_requests SET status=?,result=? WHERE digest=?',('needs_review',type(exc).__name__,digest))
        raise
    with studio.db: studio.db.execute('UPDATE engine_requests SET status=?,result=? WHERE digest=?',('completed',serialized,digest))
    return result


def status(studio):
    studio.db.execute('CREATE TABLE IF NOT EXISTS engine_requests(digest TEXT PRIMARY KEY, request TEXT NOT NULL, status TEXT NOT NULL, result TEXT)')
    return [{'digest':d,'operation':json.loads(r)['operation'],'status':s} for d,r,s in studio.db.execute('SELECT digest,request,status FROM engine_requests ORDER BY rowid')]


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',default='workspace'); sub=p.add_subparsers(dest='cmd',required=True)
    sub.add_parser('inventory'); sub.add_parser('status')
    a=sub.add_parser('digest'); a.add_argument('request')
    a=sub.add_parser('execute'); a.add_argument('request'); a.add_argument('sha256')
    x=p.parse_args()
    if x.cmd=='inventory': r=inventory()
    elif x.cmd=='digest': r={'sha256':validate(json.loads(Path(x.request).read_text()))}
    else:
        s=ProductionStudio(x.root)
        try: r=status(s) if x.cmd=='status' else execute(s,json.loads(Path(x.request).read_text()),x.sha256)
        finally: s.db.close()
    print(json.dumps(r,ensure_ascii=False,indent=2,default=str))

if __name__=='__main__': main()
