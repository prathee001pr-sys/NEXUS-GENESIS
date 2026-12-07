import argparse,json
from pathlib import Path
from .core import Studio
from .providers import Ollama,ComfyUI
p=argparse.ArgumentParser();p.add_argument('--root',default='workspace'); sub=p.add_subparsers(dest='cmd',required=True)
a=sub.add_parser('create');a.add_argument('title');a.add_argument('--mode',default='drama')
a=sub.add_parser('scene');a.add_argument('project');a.add_argument('number',type=int);a.add_argument('duration',type=float);a.add_argument('prompt')
a=sub.add_parser('character');a.add_argument('project');a.add_argument('name');a.add_argument('profile_json')
a=sub.add_parser('attach');a.add_argument('project');a.add_argument('number',type=int);a.add_argument('image')
a=sub.add_parser('plan');a.add_argument('project')
a=sub.add_parser('render');a.add_argument('project');a.add_argument('output')
a=sub.add_parser('draft');a.add_argument('model');a.add_argument('idea')
a=sub.add_parser('submit');a.add_argument('reviewed_workflow_json')
x=p.parse_args()
if x.cmd=='draft': print(Ollama().draft(x.model,x.idea))
elif x.cmd=='submit': print(ComfyUI().submit(json.loads(Path(x.reviewed_workflow_json).read_text())))
else:
 s=Studio(x.root)
 if x.cmd=='create': print(s.create(x.title,x.mode))
 elif x.cmd=='scene': s.add_scene(x.project,x.number,x.prompt,x.duration)
 elif x.cmd=='character': s.character(x.project,x.name,json.loads(Path(x.profile_json).read_text()))
 elif x.cmd=='attach': s.attach(x.project,x.number,x.image)
 elif x.cmd=='plan': print(json.dumps(s.plan(x.project),ensure_ascii=False,indent=2))
 elif x.cmd=='render': print(s.render(x.project,x.output))
