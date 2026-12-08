"""Five bounded creative roles with persistent, review-gated production handoffs.

Rule-based coordinators, not five trained language models. No dynamic tool calls,
shell commands, network requests, self-modification, or automatic release.
"""
import argparse
import json
import math
from pathlib import Path

from .documentary import sha
from .production import ProductionStudio, canonical, probe
from .movie import production_plan, export_movie, load_preview, approve_movie, verify_movie
from .screenplay import subtitles
from .visual_quality import inspect_video

ROLES=("director","research","creative","production","quality")
ASPECTS={"vertical":(720,1280),"landscape":(1280,720),"square":(720,720)}

def report(studio,project,policy="motion",aspect="vertical"):
    if aspect not in ASPECTS:raise ValueError("invalid export aspect")
    script=studio.screenplay(project)
    plan=production_plan(studio,project,policy)
    body=plan["body"]
    refs={}
    for c in script["characters"]:
        m=studio.character_manifest(project,c["id"])
        refs[c["id"]]={k:v["sha256"] for k,v in sorted(m["references"].items())}
    tasks=[]
    def add(role,code,number=None,tool=None,blocking=True):
        tasks.append({"role":role,"code":code,"shot":number,"tool":tool,"blocking":blocking})
    for c in script["characters"]:
        if "front" not in refs[c["id"]]:
            tasks.append({"role":"creative","code":"review_front_reference","character":c["id"],
                          "shot":None,"tool":"studio.creative_attach","blocking":False})
    for s in body["shots"]:
        n=s["number"];assets=s["assets"]
        if "visual" not in assets:
            add("creative","prepare_visual",n,"studio.cinematic")
        elif policy=="motion" and assets["visual"]["kind"]!="video":
            add("creative","prepare_motion_visual",n,"studio.cinematic")
        if s["dialogue"] and "narration" not in assets:
            add("creative","prepare_dialogue",n,"studio.voice")
        if "music" not in assets:
            add("creative","optional_soundtrack",n,"studio.soundtrack",False)
    if body["mode"]=="documentary" and not body["documentary_review"]:
        add("research","review_evidence_and_rights",tool="studio.documentary")
    for issue in body["blockers"]:
        # Keep every original blocker, including integrity and screenplay mismatches.
        tasks.append({"role":"quality","code":"resolve_production_blocker","shot":issue.get("shot"),
                      "tool":"studio.movie","blocking":True,"evidence":issue})
    blocked=any(t["blocking"] for t in tasks)
    add("production","render_reviewed_preview",tool="studio.movie",blocking=False)
    add("quality","inspect_preview_and_request_operator_review",tool="studio.agents",blocking=False)
    states={
        "director":{"state":"planned","evidence":{"title":script["title"],"frames":body["frames"],"shots":len(body["shots"]),"screenplay_sha256":body["screenplay_sha256"]}},
        "research":{"state":"blocked" if body["mode"]=="documentary" and not body["documentary_review"] else ("review_record_present" if body["mode"]=="documentary" else "not_required"),"evidence":{"documentary_review":body["documentary_review"],"independent_fact_check":False}},
        "creative":{"state":"blocked" if any(t["blocking"] and t["role"]=="creative" for t in tasks) else "assets_present","evidence":{"references":refs,"identity_and_acting":"not measured"}},
        "production":{"state":"blocked" if blocked else "awaiting_operator_approval","evidence":{"movie_plan_sha256":plan["sha256"]}},
        "quality":{"state":"veto" if blocked else "preflight_pass","evidence":{"blockers":body["blockers"],"creative_quality":"not measured"}},
    }
    result={"version":1,"project":project,"policy":policy,"aspect":aspect,"movie_plan_sha256":plan["sha256"],
            "roles":states,"tasks":tasks,"ready":not blocked and body["ready"]}
    return {"body":result,"sha256":sha(result)}

def tables(studio):
    studio.db.execute("""CREATE TABLE IF NOT EXISTS agent_runs(
        id TEXT PRIMARY KEY, report TEXT NOT NULL, state TEXT NOT NULL,
        quality TEXT, result TEXT)""")
    studio.db.execute("""CREATE TABLE IF NOT EXISTS agent_events(
        seq INTEGER PRIMARY KEY AUTOINCREMENT, run TEXT NOT NULL REFERENCES agent_runs(id),
        role TEXT NOT NULL, event TEXT NOT NULL, detail TEXT NOT NULL)""")

def event(studio,key,role,name,detail):
    if role not in ROLES:raise ValueError("unknown agent role")
    studio.db.execute("INSERT INTO agent_events(run,role,event,detail) VALUES(?,?,?,?)",(key,role,name,canonical(detail)))

def register(studio,project,policy="motion",aspect="vertical"):
    p=report(studio,project,policy,aspect);key=p["sha256"]
    with studio.db:
        tables(studio)
        created=studio.db.execute("INSERT OR IGNORE INTO agent_runs VALUES(?,?,?,NULL,NULL)",
            (key,canonical(p["body"]),"awaiting_approval" if p["body"]["ready"] else "blocked")).rowcount
        if created:
            for role in ROLES:event(studio,key,role,"handoff",p["body"]["roles"][role])
    return status(studio,key)

def status(studio,key):
    tables(studio)
    row=studio.db.execute("SELECT report,state,quality,result FROM agent_runs WHERE id=?",(key,)).fetchone()
    if not row:raise ValueError("unknown agent run")
    b=json.loads(row[0])
    if sha(b)!=key:raise ValueError("agent report integrity mismatch")
    q=json.loads(row[2]) if row[2] else None
    if q is not None and sha(q["body"])!=q["sha256"]:raise ValueError("quality report integrity mismatch")
    return {"id":key,"body":b,"state":row[1],"quality":q,"result":json.loads(row[3]) if row[3] else None}

def history(studio,key):
    status(studio,key)
    return [{"sequence":i,"role":r,"event":e,"detail":json.loads(d)} for i,r,e,d in studio.db.execute(
        "SELECT seq,role,event,detail FROM agent_events WHERE run=? ORDER BY seq",(key,))]

def current(studio,key):
    s=status(studio,key);b=s["body"]
    if report(studio,b["project"],b["policy"],b["aspect"])["sha256"]!=key:raise ValueError("agent handoff stale; register current plan")
    if not b["ready"]:raise ValueError("quality veto: unresolved production blockers")
    return s

def package_path(studio,key):
    # Workspace-local output; no agent-supplied arbitrary paths.
    root=studio.root/"agent_exports"
    if root.is_symlink():raise ValueError("invalid agent export root")
    root.mkdir(exist_ok=True)
    if not root.is_dir():raise ValueError("invalid agent export root")
    return root/key

def technical_review(studio,key):
    s=current(studio,key);b=s["body"];dest=package_path(studio,key)
    data=load_preview(studio,dest)
    if data["project"]!=b["project"] or data["plan_sha256"]!=b["movie_plan_sha256"] or data["aspect"]!=b["aspect"] or data["visual_policy"]!=b["policy"]:
        raise ValueError("preview not bound to reviewed handoff")
    script=studio.screenplay(b["project"])
    expected=sum(round(x["duration"]*25) for x in script["shots"])/25
    meta=probe(dest/"movie.mp4")
    streams={x["codec_type"]:x for x in meta["streams"]}
    v=streams.get("video",{});a=streams.get("audio",{})
    w,h=ASPECTS[b["aspect"]]
    actual=float(meta["format"]["duration"])
    if not math.isfinite(actual) or abs(actual-expected)>max(.15,len(script["shots"])*.05):
        raise ValueError("quality veto: duration mismatch")
    if (v.get("width"),v.get("height"),v.get("codec_name"))!=(w,h,"h264") or a.get("codec_name")!="aac":
        raise ValueError("quality veto: media stream mismatch")
    if (dest/"subtitles.srt").read_text(encoding="utf-8")!=subtitles(script["shots"]):
        raise ValueError("quality veto: subtitles differ from screenplay")
    diagnostics=inspect_video(dest/"movie.mp4",8)
    q={"run":key,"preview_sha256":sha(data),"seconds":actual,"width":w,"height":h,
       "diagnostics":diagnostics,"state":"technical_pass","release":"operator_review_required",
       "creative_quality":"not measured"}
    return {"body":q,"sha256":sha(q)}

def store_review(studio,key,q,allowed):
    with studio.db:
        changed=studio.db.execute("UPDATE agent_runs SET state='preview_review',quality=? WHERE id=? AND state=?",
                                  (canonical(q),key,allowed)).rowcount
        if changed!=1:raise ValueError("agent state conflict")
        event(studio,key,"quality","technical_pass",{"sha256":q["sha256"],"release":"operator_review_required"})
    return status(studio,key)

def produce(studio,key,reviewed_sha):
    if key!=reviewed_sha:raise ValueError("agent approval digest mismatch")
    s=current(studio,key);b=s["body"]
    if s["state"]!="awaiting_approval":raise ValueError("run already started or blocked; inspect status")
    dest=package_path(studio,key)
    with studio.db:
        if studio.db.execute("UPDATE agent_runs SET state='rendering' WHERE id=? AND state='awaiting_approval'",(key,)).rowcount!=1:raise ValueError("agent state conflict")
        event(studio,key,"production","render_started",{"plan":b["movie_plan_sha256"]})
    try:
        export_movie(studio,b["project"],dest,b["movie_plan_sha256"],b["policy"],b["aspect"])
        q=technical_review(studio,key)
        return store_review(studio,key,q,"rendering")
    except Exception as exc:
        with studio.db:
            studio.db.execute("UPDATE agent_runs SET state='needs_review' WHERE id=? AND state='rendering'",(key,))
            event(studio,key,"quality","review_required",{"error":type(exc).__name__})
        raise

def recover_preview(studio,key):
    s=current(studio,key)
    if s["state"] not in ("rendering","needs_review"):raise ValueError("interrupted run required")
    # Never silently rerun engines. Recover only a complete, independently checked preview.
    q=technical_review(studio,key)
    return store_review(studio,key,q,s["state"])

def release(studio,key,reviewed_quality_sha,reviewer):
    s=current(studio,key)
    if s["state"]!="preview_review":raise ValueError("reviewed preview required")
    q=technical_review(studio,key)
    if q["sha256"]!=reviewed_quality_sha or q!=s["quality"]:raise ValueError("quality approval mismatch")
    dest=package_path(studio,key)
    # Explicit operator identity, never an agent self-approval.
    if not isinstance(reviewer,str) or not reviewer.strip() or len(reviewer)>100:raise ValueError("operator reviewer required")
    if not (dest/"approval.json").exists():
        approve_movie(studio,dest,q["body"]["preview_sha256"],reviewer)
    verified=verify_movie(studio,dest)
    if verified["approval"]["reviewer"]!=reviewer.strip():raise ValueError("existing operator review differs")
    result={"preview_sha256":q["body"]["preview_sha256"],"reviewer":reviewer.strip(),"state":"approved_package_verified"}
    with studio.db:
        if studio.db.execute("UPDATE agent_runs SET state='released',result=? WHERE id=? AND state='preview_review'",(canonical(result),key)).rowcount!=1:raise ValueError("agent state conflict")
        event(studio,key,"quality","operator_release_recorded",result)
    return status(studio,key)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("register");a.add_argument("project");a.add_argument("--policy",choices=["motion","mixed"],default="motion");a.add_argument("--aspect",choices=ASPECTS,default="vertical")
    for cmd in ("status","history","produce","recover","release"):
        a=sub.add_parser(cmd);a.add_argument("id")
        if cmd in ("produce","release"):a.add_argument("sha256")
        if cmd=="release":a.add_argument("reviewer")
    x=p.parse_args();s=ProductionStudio(x.root)
    try:
        if x.cmd=="register":r=register(s,x.project,x.policy,x.aspect)
        elif x.cmd=="status":r=status(s,x.id)
        elif x.cmd=="history":r=history(s,x.id)
        elif x.cmd=="produce":r=produce(s,x.id,x.sha256)
        elif x.cmd=="recover":r=recover_preview(s,x.id)
        else:r=release(s,x.id,x.sha256,x.reviewer)
        print(json.dumps(r,ensure_ascii=False,indent=2))
    finally:s.db.close()
if __name__=="__main__":main()
