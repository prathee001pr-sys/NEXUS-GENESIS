"""Native local engines; no automatic remote fallback or paid API."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path


def file_input(value):
    p = Path(value).resolve(strict=True)
    if not p.is_file() or p.stat().st_size == 0:
        raise ValueError('nonempty local file required')
    return p


def new_output(value, suffix):
    p = Path(value).absolute()
    if p.suffix.lower() != suffix or p.exists() or p.is_symlink() or not p.parent.is_dir():
        raise ValueError('new output with expected extension in existing directory required')
    return p


def run(args, timeout=600, cwd=None):
    subprocess.run([str(a) for a in args], cwd=cwd, check=True, timeout=timeout,
                   stdin=subprocess.DEVNULL, shell=False)


def probe(path, kind):
    p = file_input(path)
    r = subprocess.run(['ffprobe', '-v', 'error', '-protocol_whitelist','file,pipe', '-show_streams', '-show_format', '-of', 'json', str(p)],
                       capture_output=True, check=True, timeout=30)
    data = json.loads(r.stdout)
    if not any(s.get('codec_type') == kind for s in data.get('streams', [])):
        raise ValueError('expected media stream missing')
    with p.open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    return {'path':str(p), 'bytes':p.stat().st_size, 'sha256':digest, 'kind':kind, 'creative_quality':'not evaluated'}


def publish(tmp, dest):
    with Path(tmp).open('rb') as src, Path(dest).open('xb') as dst:
        shutil.copyfileobj(src, dst)


def normalize_audio(source, output):
    src, dest = file_input(source), new_output(output, '.wav')
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)/'normalized.wav'
        run(['ffmpeg','-nostdin','-v','error','-protocol_whitelist','file,pipe','-i',src,'-map','0:a:0',
             '-af','loudnorm=I=-16:TP=-1.5:LRA=11','-ar','48000','-ac','2','-c:a','pcm_s16le',tmp])
        probe(tmp,'audio'); publish(tmp,dest)
    return probe(dest,'audio')


def whisper_subtitles(source, model, output, language='hi', python=sys.executable):
    src, weights = file_input(source), file_input(model)
    dest = new_output(output,'.srt')
    if language not in {'hi','en','pa','ur'}: raise ValueError('unsupported language')
    with tempfile.TemporaryDirectory() as work:
        wav=Path(work)/'speech.wav'
        run(['ffmpeg','-nostdin','-v','error','-protocol_whitelist','file,pipe','-i',src,'-map','0:a:0','-ar','16000','-ac','1',wav])
        run([python,'-m','whisper',wav,'--model',weights,'--language',language,'--task','transcribe','--device','cpu','--fp16','False','--output_dir',work,'--output_format','srt'],timeout=7200)
        srt=file_input(Path(work)/'speech.srt')
        if not re.search(r'\d\d:\d\d:\d\d,\d{3} --> \d\d:\d\d:\d\d,\d{3}',srt.read_text(encoding='utf-8')): raise ValueError('missing timed subtitles')
        publish(srt,dest)
    return {'path':str(dest),'engine':'Whisper','accuracy':'not evaluated'}


def wan_command(checkout,checkpoint,image,prompt,output,seed,python=sys.executable):
    script=file_input(Path(checkout).resolve(strict=True)/'generate.py')
    weights=Path(checkpoint).resolve(strict=True)
    if not weights.is_dir() or not any(weights.iterdir()): raise ValueError('local checkpoint directory required')
    image=file_input(image)
    if not isinstance(prompt,str) or not prompt.strip() or len(prompt)>8000: raise ValueError('bounded shot prompt required')
    if type(seed) is not int or not 0<=seed<2**31: raise ValueError('explicit nonnegative seed required')
    return [python,str(script),'--task','ti2v-5B','--size','704*1280','--ckpt_dir',str(weights),'--offload_model','True','--convert_model_dtype','--t5_cpu','--image',str(image),'--prompt',prompt,'--base_seed',str(seed),'--save_file',str(output)]


def wan_video(checkout,checkpoint,image,prompt,output,seed,python=sys.executable):
    dest=new_output(output,'.mp4')
    with tempfile.TemporaryDirectory() as work:
        tmp=Path(work)/'shot.mp4'
        run(wan_command(checkout,checkpoint,image,prompt,tmp,seed,python),timeout=14400,cwd=Path(checkout).resolve())
        probe(tmp,'video'); publish(tmp,dest)
    return probe(dest,'video')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None


class AceStep:
    """Local ACE-Step contract; never automatically retry submission."""
    def __init__(self,port=8001):
        if type(port) is not int or not 1<=port<=65535: raise ValueError('invalid port')
        self.base='http://127.0.0.1:'+str(port)
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def request(self,path,payload):
        headers={'Content-Type':'application/json'}
        token=os.getenv('ACESTEP_API_KEY')
        if token: headers['Authorization']='Bearer '+token
        req=urllib.request.Request(self.base+path,data=json.dumps(payload).encode(),headers=headers)
        with self.opener.open(req,timeout=60) as response: raw=response.read(2**20+1)
        if len(raw)>2**20: raise ValueError('response exceeds limit')
        result=json.loads(raw)
        if result.get('code')!=200 or result.get('error'): raise ValueError('ACE-Step rejected request')
        return result['data']
    def submit(self,prompt,lyrics,duration,language='hi'):
        if not isinstance(prompt,str) or not prompt.strip() or len(prompt)>4000: raise ValueError('invalid music prompt')
        if not isinstance(lyrics,str) or len(lyrics)>12000: raise ValueError('invalid lyrics')
        if type(duration) is not int or not 10<=duration<=600: raise ValueError('duration must be 10-600 seconds')
        if language not in {'hi','en','pa','ur'}: raise ValueError('unsupported language')
        data=self.request('/release_task',{'prompt':prompt,'lyrics':lyrics,'audio_duration':duration,'audio_format':'wav','vocal_language':language})
        task=data.get('task_id')
        if not isinstance(task,str) or not task or len(task)>200: raise ValueError('no confirmed task id; reconcile before resubmitting')
        return task
    def poll(self,task):
        if not isinstance(task,str) or not task or len(task)>200: raise ValueError('invalid task id')
        rows=self.request('/query_result',{'task_id_list':[task]})
        if not isinstance(rows,list) or len(rows)!=1 or rows[0].get('task_id')!=task: raise ValueError('unexpected task response')
        row=rows[0]; status=row.get('status')
        if type(status) is not int or status not in (0,1,2): raise ValueError('unexpected task status')
        if status!=1: return {'task_id':task,'status':status,'files':[]}
        items=json.loads(row['result'])
        if not isinstance(items,list) or not items: raise ValueError('empty completed result')
        paths=[]
        for item in items:
            url=urllib.parse.urlsplit(item['file'])
            if url.scheme or url.netloc or url.fragment or url.path!='/v1/audio' or not url.query: raise ValueError('unexpected nonlocal audio URL')
            paths.append(url.path+'?'+url.query)
        return {'task_id':task,'status':status,'files':paths}
    def receive(self,task,index,output):
        dest=new_output(output,'.wav'); result=self.poll(task)
        if result['status']!=1 or type(index) is not int or not 0<=index<len(result['files']): raise ValueError('completed output selection required')
        headers={}
        if os.getenv('ACESTEP_API_KEY'): headers['Authorization']='Bearer '+os.environ['ACESTEP_API_KEY']
        req=urllib.request.Request(self.base+result['files'][index],headers=headers)
        with tempfile.TemporaryDirectory() as work:
            tmp=Path(work)/'music.wav'; count=0
            with self.opener.open(req,timeout=120) as response,tmp.open('xb') as f:
                while chunk:=response.read(1024*1024):
                    count+=len(chunk)
                    if count>256*1024*1024: raise ValueError('audio exceeds byte limit')
                    f.write(chunk)
            probe(tmp,'audio'); publish(tmp,dest)
        return {**probe(dest,'audio'),'task_id':task,'index':index}


def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='cmd',required=True)
    a=sub.add_parser('normalize'); a.add_argument('source'); a.add_argument('output')
    a=sub.add_parser('subtitles'); a.add_argument('source'); a.add_argument('model'); a.add_argument('output'); a.add_argument('--language',default='hi')
    a=sub.add_parser('wan'); a.add_argument('checkout'); a.add_argument('checkpoint'); a.add_argument('image'); a.add_argument('prompt'); a.add_argument('output'); a.add_argument('--seed',type=int,required=True)
    a=sub.add_parser('song-submit'); a.add_argument('prompt'); a.add_argument('lyrics'); a.add_argument('duration',type=int); a.add_argument('--language',default='hi')
    a=sub.add_parser('song-poll'); a.add_argument('task')
    a=sub.add_parser('song-receive'); a.add_argument('task'); a.add_argument('index',type=int); a.add_argument('output')
    x=p.parse_args()
    if x.cmd=='normalize': r=normalize_audio(x.source,x.output)
    elif x.cmd=='subtitles': r=whisper_subtitles(x.source,x.model,x.output,x.language)
    elif x.cmd=='wan': r=wan_video(x.checkout,x.checkpoint,x.image,x.prompt,x.output,x.seed)
    elif x.cmd=='song-submit': r={'task_id':AceStep().submit(x.prompt,x.lyrics,x.duration,x.language)}
    elif x.cmd=='song-poll': r=AceStep().poll(x.task)
    else: r=AceStep().receive(x.task,x.index,x.output)
    print(json.dumps(r,ensure_ascii=False,indent=2))

if __name__=='__main__': main()
