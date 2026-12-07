"""Opt-in CLI for actual provider integration. No automatic model installation."""
import argparse,json
from pathlib import Path
from .integration import EngineComfy,IntegratedStudio,inspect_workflow,instantiate,structured_draft,sha
from .providers import Ollama

def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def main():
    p=argparse.ArgumentParser();p.add_argument('--root',default='workspace');p.add_argument('--comfy',default='http://127.0.0.1:8188');p.add_argument('--ollama',default='http://127.0.0.1:11434');sub=p.add_subparsers(dest='cmd',required=True)
    def cmd(n,*args):
        s=sub.add_parser(n)
        for a in args:s.add_argument(a,type=int if a in ('index','number') else str)
        return s
    cmd('visual-diagnostics','file');cmd('inventory');cmd('stats');cmd('preflight','workflow','approved_classes');cmd('instantiate','template','bindings','output');cmd('stage-reference','project','character','angle');cmd('checked-submit','job','approved_classes');cmd('receive','job','node','index','kind').add_argument('--field',default='images');cmd('structured-draft','model','idea','output');cmd('shot-context','project','number')
    a=p.parse_args();c=EngineComfy(a.comfy);s=IntegratedStudio(a.root)
    try:
        if a.cmd=='visual-diagnostics':
            from .visual_quality import inspect_video
            r=inspect_video(a.file)
        elif a.cmd=='inventory':r=c.inventory()
        elif a.cmd=='stats':r=c.stats()
        elif a.cmd=='preflight':r=inspect_workflow(read(a.workflow),c.inventory(),read(a.approved_classes))
        elif a.cmd=='instantiate':
            w=instantiate(read(a.template),read(a.bindings));
            with open(a.output,'x',encoding='utf-8') as f:json.dump(w,f,ensure_ascii=False,indent=2)
            r={'workflow_sha':sha(w),'path':a.output,'review_required':True}
        elif a.cmd=='stage-reference':r=s.stage_reference(a.project,a.character,a.angle,c)
        elif a.cmd=='checked-submit':r=s.checked_submit(a.job,c,read(a.approved_classes))
        elif a.cmd=='receive':r=s.receive(a.job,c,a.node,a.index,a.kind,a.field)
        elif a.cmd=='structured-draft':
            draft=structured_draft(Ollama(a.ollama),a.model,a.idea)
            with open(a.output,'x',encoding='utf-8') as f:json.dump(draft,f,ensure_ascii=False,indent=2)
            r={'path':a.output,'sha':sha(draft)}
        elif a.cmd=='shot-context':
            script=s.screenplay(a.project);shot=next((x for x in script['shots'] if x['number']==a.number),None)
            if not shot:raise ValueError('unknown shot')
            r={'shot':shot,'prompt':s.plan(a.project)['scenes'][a.number-1]['prompt'],'characters':[s.character_manifest(a.project,cid) for cid in shot['characters']]}
        print(json.dumps(r,ensure_ascii=False,indent=2))
    finally:s.db.close()
if __name__=='__main__':main()
