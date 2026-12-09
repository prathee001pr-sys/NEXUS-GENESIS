"""Explicit local engine acceptance: model-bound voice smoke, reviewed songs,
and isolated advisory evaluation. No model download or automatic promotion."""
import argparse
import json
import shutil
import tempfile
from pathlib import Path
from . import runtime, voice, audio_review, soundtrack, advice_evaluation, llm_agents
from . import cinematic_readiness as cr, dashboard_queue, production_queue, engine_control
from .production import ProductionStudio, digest_file
from .documentary import sha
from .native_media import new_output, publish

def piper_plan(root,manifest,model,config,language):
    b=runtime.verify_manifest(root,manifest,manifest["sha256"],"piper")
    m=runtime.model_file(root,b,model);c=runtime.model_file(root,b,config)
    if m.suffix!=".onnx" or c.resolve()!=Path(str(m)+".json").resolve():raise ValueError("adjacent ONNX config required")
    if language not in ("hi","en"):raise ValueError("Hindi or English required")
    data=json.loads(c.read_text(encoding="utf-8"))
    code=data.get("language",{}).get("code","")
    if not isinstance(code,str) or code.split("_")[0].split("-")[0]!=language:
        raise ValueError("voice configuration language mismatch")
    return cr.record({"manifest_sha256":manifest["sha256"],"model":model,"config":config,
                      "language":language,"text":"नमस्ते। आज मौसम साफ है।" if language=="hi" else "Hello. The weather is clear today."})

def piper_smoke(root,manifest,review,key,output):
    b=cr.verify(review,key)
    args=(root,manifest,b["model"],b["config"],b["language"])
    if piper_plan(*args)!=review:raise ValueError("voice smoke plan changed")
    if not shutil.which("piper"):raise RuntimeError("local Piper CLI required")
    dest=new_output(output,".wav")
    with tempfile.TemporaryDirectory() as d:
        tmp=Path(d)/"voice.wav"
        r=audio_review.voice_sample(Path(root)/b["model"],Path(root)/b["config"],tmp,b["text"])
        if r["audio_sha256"]!=digest_file(tmp):raise ValueError("voice output mismatch")
        if piper_plan(*args)!=review:raise ValueError("voice smoke plan changed")
        publish(tmp,dest)
    return cr.record({"engine":"piper","plan_sha256":key,"manifest_sha256":b["manifest_sha256"],
                      "language":b["language"],"audio_sha256":digest_file(dest),"metrics":r["metrics"],
                      "scope":"adapter execution and technical sample; listening and licensing review still required"})

def song_binding(s,asset):
    a=s.asset(asset)
    soundtrack.song_table(s)
    jobs=[k for k, in s.db.execute("SELECT id FROM soundtrack_jobs WHERE asset=?",(asset,))]
    if not jobs:return None
    if not s.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='audio_reviews'").fetchone():
        raise ValueError("generated song requires operator review evidence")
    reviewed=[]
    for job in jobs:
        j=soundtrack.song_status(s,job);soundtrack.verify_song(s,j["body"])
        if j["state"]!="accepted":continue
        for key,raw in s.db.execute("SELECT id,record FROM audio_reviews WHERE job=?",(job,)):
            r=json.loads(raw);b=cr.verify(r,key)
            if b["job"]!=job or b["asset_sha256"]!=a["sha256"] or b["checks"]!=dict.fromkeys(("lyrics","pronunciation","music","originality","rights"),"pass"):
                raise ValueError("song review evidence mismatch")
            if audio_review.measure(a["path"])!=b["metrics"]:raise ValueError("song metrics changed")
            reviewed.append({"job":job,"review_sha256":key,"asset_sha256":a["sha256"]})
    if len(reviewed)!=1:raise ValueError("one verified song review required")
    return reviewed[0]

def soundtrack_plan(s,project,number,cues):
    plan=soundtrack.cue_plan(s,project,number,cues)
    songs={}
    for c in cues:
        evidence=song_binding(s,c["asset"])
        if evidence:songs[c["asset"]]=evidence
    return cr.record({"cue_plan":plan,"songs":songs,"scope":"reviewed generated song inputs; external media rights remain operator responsibility"})

def attach_soundtrack(s,review,key):
    b=cr.verify(review,key);p=b["cue_plan"]["body"]
    cues=[{k:v for k,v in c.items() if k!="sha256"} for c in p["cues"]]
    if soundtrack_plan(s,p["project"],p["number"],cues)!=review:raise ValueError("soundtrack review changed")
    return soundtrack.attach_mix(s,p["project"],p["number"],cues,b["cue_plan"]["sha256"])

def evaluation_groups(s):
    advice_evaluation.summary(s)
    groups={}
    for raw, in s.db.execute("SELECT body FROM advice_evaluations"):
        b=json.loads(raw)
        identity=llm_agents.status(s,b["baseline"])["body"]["identity"]
        key=sha(identity)
        group=groups.setdefault(key,{"identity":identity,"projects":{}})
        group["projects"].setdefault(b["project"],[]).append(b["scores"])
    result=[]
    for key,g in sorted(groups.items()):
        projects=g["projects"];roles={};passed=[]
        for role in advice_evaluation.ROLES:
            means=[sum(x[role]["candidate"]-x[role]["baseline"] for x in scores)/len(scores) for scores in projects.values()]
            mean=sum(means)/len(means)
            passed.append(mean>=5 and min(means)>=0)
            roles[role]={"mean_project_gain":round(mean,3),"worst_project_gain":round(min(means),3)}
        result.append({"identity_sha256":key,"identity":g["identity"],"projects":len(projects),
                       "roles":roles,"eligible_for_manual_review":len(projects)>=3 and all(passed)})
    return {"groups":result,"promotion":False,"scope":"same reported model identity only; paired human ratings, not held-out learning"}

def audit(s):
    inv=engine_control.inventory()
    return {"runtime_detection":inv,"workspace_projects":s.db.execute("SELECT COUNT(*) FROM projects").fetchone()[0],
            "evaluation":evaluation_groups(s),"actual_neural_video_verified":False,
            "actual_neural_music_verified":False,"physical_android_verified":False,
            "release_authorized":False,"scope":"adapter inventory and local evidence; run actual smoke tests on target hardware"}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("piper-plan");a.add_argument("model_root");a.add_argument("manifest");a.add_argument("model");a.add_argument("config");a.add_argument("language",choices=["hi","en"])
    a=sub.add_parser("piper-smoke");a.add_argument("model_root");a.add_argument("manifest");a.add_argument("record");a.add_argument("sha256");a.add_argument("output")
    a=sub.add_parser("soundtrack-plan");a.add_argument("project");a.add_argument("number",type=int);a.add_argument("cues")
    a=sub.add_parser("soundtrack-attach");a.add_argument("record");a.add_argument("sha256")
    sub.add_parser("audit");sub.add_parser("evaluation")
    x=p.parse_args()
    def read(path):return json.loads(Path(path).read_text(encoding="utf-8"))
    if x.cmd=="piper-plan":r=piper_plan(x.model_root,read(x.manifest),x.model,x.config,x.language)
    elif x.cmd=="piper-smoke":r=piper_smoke(x.model_root,read(x.manifest),read(x.record),x.sha256,x.output)
    else:
        s=ProductionStudio(x.root)
        try:
            if x.cmd=="soundtrack-plan":r=soundtrack_plan(s,x.project,x.number,read(x.cues))
            elif x.cmd=="soundtrack-attach":r=attach_soundtrack(s,read(x.record),x.sha256)
            elif x.cmd=="evaluation":r=evaluation_groups(s)
            else:r=audit(s)
        finally:s.db.close()
    print(json.dumps(r,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
