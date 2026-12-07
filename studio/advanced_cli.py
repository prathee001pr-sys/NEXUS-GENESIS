"""Batch 02 CLI, no auto downloads or remote paid API calls."""
import argparse, hashlib,json
from pathlib import Path
from .production import ProductionStudio,canonical
from .screenplay import parse
from .providers import ComfyUI,Ollama
from .assembly import render

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',default='workspace');subs=p.add_subparsers(dest='cmd',required=True)
    def cmd(name,*args):
        sub=subs.add_parser(name)
        for x in args: sub.add_argument(x,type=int if x=='number' else str)
        return sub
    cmd('import-script','file').add_argument('--mode',choices=['drama','documentary','music'],default='drama')
    cmd('draft-script','model','idea','output')
    cmd('character-manifest','project','character');cmd('script','project');cmd('srt','project','output');cmd('asset','kind','file');cmd('reference','project','character','angle','asset');cmd('bind','project','number','role','asset');cmd('quality','project');cmd('assemble','project','output').add_argument('--aspect',choices=['vertical','landscape','square'],default='vertical')
    cmd('workflow-digest','file');cmd('queue','project','number','file','approved_sha');cmd('job','job');cmd('submit','job');cmd('poll','job');cmd('reconcile','job','remote_id');cmd('accept','job','kind','file')
    x=p.parse_args();s=ProductionStudio(x.root)
    try:
        if x.cmd=='import-script': result=s.import_screenplay(parse(Path(x.file).read_text(encoding='utf-8')),x.mode)
        elif x.cmd=='draft-script':
            draft=Ollama().draft(x.model,'Return only JSON matching the screenplay version 1 schema, no markdown. Example: '+Path(__file__).with_name('example_screenplay.json').read_text(encoding='utf-8')+'\nOriginal project idea: '+x.idea)
            plan=parse(draft)
            with open(x.output,'x',encoding='utf-8') as f: json.dump(plan,f,ensure_ascii=False,indent=2)
            result=x.output
        elif x.cmd=='character-manifest': result=s.character_manifest(x.project,x.character)
        elif x.cmd=='script': result=s.screenplay(x.project)
        elif x.cmd=='srt':
            with open(x.output,'x',encoding='utf-8') as f: f.write(s.export_srt(x.project))
            result=x.output
        elif x.cmd=='asset': result=s.import_media(x.file,x.kind)
        elif x.cmd=='reference': result=s.reference(x.project,x.character,x.angle,x.asset)
        elif x.cmd=='bind': result=s.bind(x.project,x.number,x.role,x.asset)
        elif x.cmd=='quality': result=s.quality(x.project)
        elif x.cmd=='assemble': result=render(s,x.project,x.output,x.aspect)
        elif x.cmd=='workflow-digest': result=hashlib.sha256(canonical(json.loads(Path(x.file).read_text())).encode()).hexdigest()
        elif x.cmd=='queue': result=s.queue(x.project,x.number,json.loads(Path(x.file).read_text()),x.approved_sha)
        elif x.cmd=='job': result=s.job(x.job)
        elif x.cmd=='submit': result=s.submit_job(x.job,ComfyUI())
        elif x.cmd=='poll': result=s.poll_job(x.job,ComfyUI())
        elif x.cmd=='reconcile': result=s.recover_submission(x.job,x.remote_id)
        elif x.cmd=='accept': result=s.accept_output(x.job,ComfyUI(),x.file,x.kind)
        print(result if isinstance(result,str) else json.dumps(result,ensure_ascii=False,indent=2))
    finally: s.db.close()

if __name__=='__main__': main()
