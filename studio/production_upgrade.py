"""Model-bound keyframes, reviewed lip-sync inputs, explicit advisory recovery,
and local operational status. No automatic engine setup or deployment."""
import argparse
import json
from pathlib import Path
from . import cinematic, cinematic_readiness as cr, motion_review, llm_agents, agents
from . import operational_acceptance as op
from .production import ProductionStudio, canonical
from .documentary import sha
from .runtime import verify_manifest, cuda_probe, preflight
from .screenplay import string
from .providers import Ollama

def keyframe_plan(s,project,number,root,manifest,seed):
    if type(seed) is not int or not 0<=seed<2**31:raise ValueError("invalid seed")
    inv=verify_manifest(root,manifest,manifest["sha256"],"flux")
    if "model_index.json" not in inv["files"]:raise ValueError("missing model index")
    index=json.loads((Path(root)/"model_index.json").read_text())
    if index.get("_class_name")!="Flux2KleinPipeline":raise ValueError("FLUX.2 Klein snapshot required")
    p=cinematic.shot_plan(s,project,number)
    refs=p["body"]["references"]
    if len({r["sha256"] for r in refs})!=len(refs):
        raise ValueError("distinct cast reference images required")
    return cr.record({"project":project,"number":number,"shot_plan_sha256":p["sha256"],
                      "references":refs,"model_manifest_sha256":manifest["sha256"],"seed":seed})

def generate_keyframe(s,root,manifest,reviewed,key):
    b=cr.verify(reviewed,key)
    args=(s,b["project"],b["number"],root,manifest,b["seed"])
    if keyframe_plan(*args)!=reviewed:raise ValueError("keyframe plan changed")
    hw=cuda_probe()
    if not (hw.get("available") and hw.get("compute_pass") and hw.get("bf16")):
        raise RuntimeError("actual CUDA BF16 compute required")
    def guard():
        if keyframe_plan(*args)!=reviewed:raise ValueError("keyframe model or shot changed")
        return {"plan_sha256":key,"model_manifest_sha256":b["model_manifest_sha256"]}
    return cinematic.keyframe(s,b["project"],b["number"],root,b["seed"],b["shot_plan_sha256"],model_guard=guard)

def keyframe_review(s,take,reviewer,checks,note):
    t=cinematic.get_take(s,take)
    if t["kind"]!="keyframe" or t["state"]!="pending" or not t["request"].get("model_binding"):
        raise ValueError("pending model-bound keyframe required")
    p=cinematic.review_plan(s,t["project"],t["number"],t["plan_sha"])
    a=s.asset(t["asset"])
    if a["kind"]!="image" or a["sha256"]!=t["receipt"]["sha256"] or t["receipt"].get("model_binding")!=t["request"]["model_binding"]:
        raise ValueError("keyframe integrity mismatch")
    required={r["character"] for r in p["references"]}
    if not isinstance(checks,dict) or set(checks)!=required or any(
        v!={"identity":"pass","wardrobe":"pass","placement":"pass"} for v in checks.values()):
        raise ValueError("every cast member requires explicit identity, wardrobe and placement review")
    return cr.record({"take":take,"asset_sha256":a["sha256"],"reviewer":string(reviewer,"reviewer",100),
                      "checks":checks,"note":string(note,"note",2000),"model_binding":t["request"]["model_binding"]})

def validate_keyframe_review(s,take,review):
    if not isinstance(review,dict) or set(review)!={"body","sha256"}:raise ValueError("explicit keyframe review required")
    b=review["body"]
    if keyframe_review(s,take,b["reviewer"],b["checks"],b["note"])!=review:raise ValueError("keyframe review changed")

def accept_keyframe(s,review,key):
    b=cr.verify(review,key)
    validate_keyframe_review(s,b["take"],review)
    return cinematic.accept(s,b["take"],b["asset_sha256"],operator_review=review)

def voice_binding(s,project,number):
    aid=cinematic.bound_narration(s,project,number)
    if not aid:raise ValueError("reviewed narration required")
    a=s.asset(aid)
    if not s.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='performance_reviews'").fetchone():
        raise ValueError("reviewed performance evidence required")
    matches=[]
    for key,raw in s.db.execute("SELECT id,body FROM performance_reviews"):
        b=json.loads(raw)
        if sha(b)!=key:raise ValueError("voice review integrity mismatch")
        if (b["project"],b["number"],b["asset"])==(project,number,aid):
            if b["asset_sha256"]!=a["sha256"] or b["checks"]!=dict.fromkeys(cr.VOICE_CHECKS,"pass"):
                raise ValueError("voice review mismatch")
            row=s.db.execute("SELECT body FROM performance_drafts WHERE id=?",(b["draft"],)).fetchone()
            if not row:raise ValueError("voice draft evidence missing")
            draft=json.loads(row[0])
            if sha(draft)!=b["draft"] or draft["asset"]!=aid or draft["screenplay_sha256"]!=sha(s.screenplay(project)):
                raise ValueError("voice draft stale")
            matches.append(key)
    if len(matches)!=1:raise ValueError("one reviewed performance required for lip-sync")
    return {"asset":aid,"sha256":a["sha256"],"review_sha256":matches[0]}

def lip_plan(s,motion_record):
    b=cr.verify(motion_record,motion_record["sha256"])
    if not b["runtime"].get("musetalk") or not b["narration"]:raise ValueError("MuseTalk motion plan required")
    t=cinematic.get_take(s,b["keyframe"])
    if not t["request"].get("model_binding") or t["state"]!="accepted" or not t["receipt"].get("operator_review"):
        raise ValueError("reviewed model-bound keyframe required")
    v=voice_binding(s,t["project"],t["number"])
    if b["narration"]!={k:v[k] for k in ("asset","sha256")}:raise ValueError("motion narration differs from reviewed performance")
    return cr.record({"motion":motion_record,"voice":v})

def generate_lip(s,review,key,checkout,checkpoint,wan_manifest,muse,muse_manifest):
    b=cr.verify(review,key)
    if lip_plan(s,b["motion"])!=review:raise ValueError("lip-sync inputs changed")
    # Existing generation checks exact source, models and narration before/after.
    r=motion_review.generate(s,b["motion"],b["motion"]["sha256"],checkout,checkpoint,wan_manifest,muse,muse_manifest)
    if lip_plan(s,b["motion"])!=review:raise ValueError("voice evidence changed; motion remains pending")
    return r

def resume_plan(s,provider,run,reviewer):
    r=llm_agents.status(s,run)
    if r["state"]!="needs_review" or r["result"] is not None:raise ValueError("interrupted advisory run required")
    record=cr.record(r["body"])
    if record["sha256"]!=run:raise ValueError("advisory digest mismatch")
    llm_agents.current(s,provider,record)
    done=[x["role"] for x in r["steps"]]
    if done!=list(agents.ROLES[:len(done)]):raise ValueError("noncontiguous advisory history")
    for step in r["steps"]:
        if step["decision"]["task_id"] not in ["none",*[t["id"] for t in llm_agents.eligible(r["body"],step["role"])]]:
            raise ValueError("saved advisory task outside scope")
    return cr.record({"run":run,"steps_sha256":sha(r["steps"]),"remaining":list(agents.ROLES[len(done):]),
                      "reviewer":string(reviewer,"reviewer",100),"scope":"explicit retry of missing advisory calls only"})

def resume_advice(s,provider,review,key):
    p=cr.verify(review,key);run=p["run"]
    if resume_plan(s,provider,run,p["reviewer"])!=review:raise ValueError("advisory recovery stale")
    with s.db:
        s.db.execute("BEGIN IMMEDIATE")
        if resume_plan(s,provider,run,p["reviewer"])!=review:raise ValueError("advisory recovery changed")
        s.db.execute("CREATE TABLE IF NOT EXISTS advice_recoveries(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        s.db.execute("INSERT INTO advice_recoveries VALUES(?,?)",(key,canonical(p)))
        if s.db.execute("UPDATE llm_advice_runs SET state='running' WHERE id=? AND state='needs_review'",(run,)).rowcount!=1:
            raise ValueError("advisory state conflict")
    r=llm_agents.status(s,run);b=r["body"];record=cr.record(b);steps=r["steps"]
    try:
        for role in p["remaining"]:
            llm_agents.current(s,provider,record)
            step=llm_agents.decision(provider,b,role,steps)
            llm_agents.current(s,provider,record)
            with s.db:s.db.execute("INSERT INTO llm_advice_steps VALUES(?,?,?,?)",(run,role,canonical(step),sha(step)))
            steps.append(step)
        body={"run":run,"steps":steps,"deterministic_ready":b["ready"],
              "blocking_tasks":[t["id"] for t in b["tasks"] if t["blocking"]],
              "selected_feedback":[x["id"] for x in b["memory"]],"model":b["identity"],
              "scope":"advice only; no execution or approval"}
        with s.db:
            if s.db.execute("UPDATE llm_advice_runs SET state='review_required',result=? WHERE id=? AND state='running'",
                            (canonical(cr.record(body)),run)).rowcount!=1:raise ValueError("advisory state conflict")
    except Exception:
        with s.db:s.db.execute("UPDATE llm_advice_runs SET state='needs_review' WHERE id=? AND state='running'",(run,))
        raise
    return llm_agents.status(s,run)

def project_readiness(s,project):
    """Read-only evidence summary, no GPU calls or automatic release."""
    script=s.screenplay(project)
    refs=[];shots=[]
    for c in script["characters"]:
        try:
            data=cr._references(s,project,c["id"])
            refs.append({"character":c["id"],"reviewed_angles":sorted(data["references"]),"state":"reviewed"})
        except ValueError:
            refs.append({"character":c["id"],"reviewed_angles":[],"state":"missing_or_unverified"})
    for shot in script["shots"]:
        n=shot["number"];a=s.shot_assets(project,n)
        visual=a.get("visual",{}).get("kind","missing")
        voice="not_required"
        if shot["dialogue"]:
            try:voice_binding(s,project,n);voice="reviewed"
            except ValueError:voice="missing_or_unverified"
        shots.append({"number":n,"visual":visual,"voice":voice})
    ready=all(x["state"]=="reviewed" for x in refs) and all(x["visual"]=="video" and x["voice"] in ("reviewed","not_required") for x in shots)
    return {"project":project,"references":refs,"shots":shots,"inputs_reviewed":ready,
            "release_authorized":False,"scope":"local asset evidence only; no creative or GPU inference certification"}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("runtime");a=sub.add_parser("readiness");a.add_argument("project")
    a=sub.add_parser("keyframe-plan");a.add_argument("project");a.add_argument("number",type=int);a.add_argument("model");a.add_argument("manifest");a.add_argument("seed",type=int)
    a=sub.add_parser("keyframe-generate");a.add_argument("model");a.add_argument("manifest");a.add_argument("record");a.add_argument("sha256")
    a=sub.add_parser("keyframe-review");a.add_argument("take");a.add_argument("reviewer");a.add_argument("checks");a.add_argument("note")
    a=sub.add_parser("keyframe-accept");a.add_argument("record");a.add_argument("sha256")
    a=sub.add_parser("lip-plan");a.add_argument("record")
    a=sub.add_parser("lip-generate");a.add_argument("record");a.add_argument("sha256");a.add_argument("checkout");a.add_argument("checkpoint");a.add_argument("wan_manifest");a.add_argument("muse");a.add_argument("muse_manifest")
    a=sub.add_parser("advice-resume-plan");a.add_argument("run");a.add_argument("reviewer")
    a=sub.add_parser("advice-resume");a.add_argument("record");a.add_argument("sha256")
    x=p.parse_args();s=ProductionStudio(x.root)
    def read(path):return json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        if x.cmd=="runtime":r=preflight(s.root)
        elif x.cmd=="readiness":r=project_readiness(s,x.project)
        elif x.cmd=="keyframe-plan":r=keyframe_plan(s,x.project,x.number,x.model,read(x.manifest),x.seed)
        elif x.cmd=="keyframe-generate":r=generate_keyframe(s,x.model,read(x.manifest),read(x.record),x.sha256)
        elif x.cmd=="keyframe-review":r=keyframe_review(s,x.take,x.reviewer,read(x.checks),x.note)
        elif x.cmd=="keyframe-accept":r=accept_keyframe(s,read(x.record),x.sha256)
        elif x.cmd=="lip-plan":r=lip_plan(s,read(x.record))
        elif x.cmd=="lip-generate":r=generate_lip(s,read(x.record),x.sha256,x.checkout,x.checkpoint,read(x.wan_manifest),x.muse,read(x.muse_manifest))
        elif x.cmd=="advice-resume-plan":r=resume_plan(s,Ollama(),x.run,x.reviewer)
        else:r=resume_advice(s,Ollama(),read(x.record),x.sha256)
        print(json.dumps(r,ensure_ascii=False,indent=2))
    finally:s.db.close()
if __name__=="__main__":main()
