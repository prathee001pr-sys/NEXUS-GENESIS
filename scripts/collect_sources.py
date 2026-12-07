"""Fetch exact verified upstream source revisions; no package install or weights."""
import argparse,json,subprocess,os,re,tempfile
from pathlib import Path

def collect(item,dest):
    n=item['name'];url=item['url'];pin=item['commit'];dest=Path(dest).resolve()
    if not re.fullmatch(r'[A-Za-z0-9_.-]+',n) or n in ('.','..') or not re.fullmatch('[a-f0-9]{40}',pin):raise ValueError('invalid source pin')
    env={**os.environ,'GIT_LFS_SKIP_SMUDGE':'1','GIT_TERMINAL_PROMPT':'0'}
    def git(path,*args):return subprocess.check_output(['git','-C',str(path),*args],text=True,timeout=600,env=env).strip()
    def verify(path):
        if path.is_symlink() or not (path/'.git').is_dir():raise ValueError('not a standalone checkout')
        if git(path,'remote','get-url','origin')!=url or git(path,'rev-parse','HEAD')!=pin or git(path,'status','--porcelain'):raise ValueError('origin, pin or clean checkout mismatch')
    dest.mkdir(parents=True,exist_ok=True);target=dest/n
    if target.exists() or target.is_symlink():verify(target)
    else:
        with tempfile.TemporaryDirectory(prefix='.collect-',dir=dest) as temp:
            work=Path(temp)/'checkout';work.mkdir();git(work,'init','-q');git(work,'remote','add','origin',url);git(work,'fetch','--depth','1','origin',pin);git(work,'checkout','--detach','FETCH_HEAD');verify(work);work.rename(target)
    return {'url':url,'sha':pin,'status':'downloaded','license_review':'pending'}

def main():
    p=argparse.ArgumentParser();p.add_argument('--dest',default='upstreams');p.add_argument('--all',action='store_true');p.add_argument('--names',nargs='+',default=['ComfyUI','FLUX2','Wan2.2','Ollama']);a=p.parse_args()
    manifest=json.loads((Path(__file__).resolve().parents[1]/'docs/upstreams.json').read_text());dest=Path(a.dest).resolve();dest.mkdir(parents=True,exist_ok=True)
    lock=dest/'source-lock.json';results=json.loads(lock.read_text()) if lock.exists() else {};failed=False
    unknown=set(a.names)-{x['name'] for x in manifest}
    if unknown:raise ValueError('unknown source names: '+str(sorted(unknown)))
    for item in manifest:
        if not a.all and item['name'] not in a.names:continue
        try:
            if item['name'] in results and results[item['name']].get('sha')!=item['commit']:raise ValueError('existing lock differs from manifest')
            results[item['name']]=collect(item,dest)
            with tempfile.NamedTemporaryFile(mode='w',dir=dest,delete=False,encoding='utf-8') as f:json.dump(results,f,indent=2);tmp=Path(f.name)
            tmp.replace(lock)
        except (subprocess.SubprocessError,OSError,ValueError) as e:failed=True;print(item['name'],'FAILED:',str(e))
    print(json.dumps(results,indent=2));return int(failed)
if __name__=='__main__':raise SystemExit(main())
