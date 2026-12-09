"""Durable local production queue and evidence-bound acceptance.

Only existing reviewed preview and edit operations. No unattended engine
execution, automatic release, arbitrary paths or deployment.
"""
import argparse
import json
import math
from pathlib import Path
from . import agents, editing, cinematic_readiness as cr, production_upgrade as upgrade
from . import story_memory, story_compile, backup, movie
from .production import ProductionStudio, canonical, digest_file
from .documentary import sha
from .screenplay import string

def story_report(s,book):
    rows=story_memory.history(s,book)
    chapters=[]
    offset=0
    for row in rows:
        shots=row["result"]["body"]["draft"]["shots"]
        frames=sum(round(x["duration"]*25) for x in shots)
        chapters.append({"id":row["id"],"ordinal":row["plan"]["body"]["ordinal"],
                         "first_frame":offset,"end_frame":offset+frames,
                         "review_sha256":row["review"]["sha256"]})
        offset+=frames
    return cr.record({"book":book,"chapters":chapters,"frames":offset,"seconds":offset/25,
                      "scope":"accepted chapter chain and timeline only; not rendered footage"})

def queue_table(s):
    s.db.execute("""CREATE TABLE IF NOT EXISTS production_queue(
        id TEXT PRIMARY KEY,body TEXT NOT NULL,state TEXT NOT NULL,result TEXT)""")

def queue_plan(s,operation,target,reviewer):
    if operation=="preview":
        r=agents.current(s,target)
        if r["state"]!="awaiting_approval":raise ValueError("fresh approved preview handoff required")
        evidence={"handoff":target}
    elif operation=="edit":
        if not isinstance(target,dict) or set(target)!={"body","sha256"}:raise ValueError("reviewed edit plan required")
        b=cr.verify(target,target["sha256"])
        if editing.edit_plan(s,b["source"],b["operation"],b["options"])!=target:raise ValueError("edit plan stale")
        editing.table(s)
        if s.db.execute("SELECT 1 FROM edit_variants WHERE id=?",(target["sha256"],)).fetchone():raise ValueError("edit already recorded")
        evidence=target
    else:raise ValueError("unsupported queue operation")
    return cr.record({"operation":operation,"target":target,"evidence":evidence,
                      "reviewer":string(reviewer,"reviewer",100),"scope":"one explicit local operation; no release"})

def queue_status(s,key):
    queue_table(s)
    row=s.db.execute("SELECT body,state,result FROM production_queue WHERE id=?",(key,)).fetchone()
    if not row:raise ValueError("unknown queue item")
    b=json.loads(row[0])
    if sha(b)!=key:raise ValueError("queue plan integrity mismatch")
    result=json.loads(row[2]) if row[2] else None
    if result is not None:cr.verify(result,result["sha256"])
    return {"id":key,"body":b,"state":row[1],"result":result}

def enqueue(s,reviewed,key):
    b=cr.verify(reviewed,key)
    with s.db:
        s.db.execute("BEGIN IMMEDIATE")
        queue_table(s)
        if queue_plan(s,b["operation"],b["target"],b["reviewer"])!=reviewed:raise ValueError("queue plan changed")
        for raw, in s.db.execute("SELECT body FROM production_queue WHERE state IN ('queued','running','needs_review','completed')"):
            other=json.loads(raw)
            if (other["operation"],other["target"])==(b["operation"],b["target"]):raise ValueError("operation already queued or recorded")
        s.db.execute("INSERT INTO production_queue VALUES(?,?,'queued',NULL)",(key,canonical(b)))
    return queue_status(s,key)

def cancel_queued(s,key,approved_sha):
    if key!=approved_sha:raise ValueError("queue approval mismatch")
    with s.db:
        s.db.execute("BEGIN IMMEDIATE")
        r=queue_status(s,key)
        if r["state"]!="queued":raise ValueError("only queued items can be cancelled")
        if s.db.execute("UPDATE production_queue SET state='cancelled' WHERE id=? AND state='queued'",(key,)).rowcount!=1:
            raise ValueError("queue state conflict")
    return queue_status(s,key)

def execute(s,key,approved_sha):
    if key!=approved_sha:raise ValueError("queue approval mismatch")
    with s.db:
        s.db.execute("BEGIN IMMEDIATE")
        r=queue_status(s,key);b=r["body"]
        if r["state"]!="queued":raise ValueError("queued item required; inspect existing result")
        if s.db.execute("SELECT 1 FROM production_queue WHERE state IN ('running','needs_review')").fetchone():
            raise ValueError("unresolved queue operation; reconcile first")
        if queue_plan(s,b["operation"],b["target"],b["reviewer"])["sha256"]!=key:raise ValueError("stale queued operation")
        if s.db.execute("UPDATE production_queue SET state='running' WHERE id=? AND state='queued'",(key,)).rowcount!=1:raise ValueError("queue state conflict")
    try:
        if b["operation"]=="preview":
            result=agents.produce(s,b["target"],b["target"])
        else:
            t=b["target"];p=t["body"]
            result=editing.execute_edit(s,p["source"],p["operation"],p["options"],t["sha256"])
        evidence=cr.record({"queue":key,"output":result})
        with s.db:
            if s.db.execute("UPDATE production_queue SET state='completed',result=? WHERE id=? AND state='running'",(canonical(evidence),key)).rowcount!=1:raise ValueError("queue completion conflict")
    except Exception:
        with s.db:s.db.execute("UPDATE production_queue SET state='needs_review' WHERE id=? AND state='running'",(key,))
        raise
    return queue_status(s,key)

def reconcile_plan(s,key,reviewer):
    r=queue_status(s,key)
    if r["state"] not in ("running","needs_review"):raise ValueError("interrupted queue item required")
    b=r["body"]
    if b["operation"]=="preview":
        output=agents.current(s,b["target"])
        if output["state"]!="preview_review" or agents.technical_review(s,b["target"])!=output["quality"]:
            raise ValueError("complete verified preview required; use preview recovery first")
    else:
        output=editing.variant(s,b["target"]["sha256"])
        if output["state"] not in ("pending","accepted") or not output["asset"]:raise ValueError("complete edit required")
        a=s.asset(output["asset"])
        output={**output,"asset_sha256":a["sha256"]}
    return cr.record({"queue":key,"state":r["state"],"output":output,
                      "reviewer":string(reviewer,"reviewer",100),"scope":"record existing result only; never rerender"})

def reconcile(s,review,key):
    b=cr.verify(review,key)
    with s.db:
        s.db.execute("BEGIN IMMEDIATE")
        if reconcile_plan(s,b["queue"],b["reviewer"])!=review:raise ValueError("queue recovery changed")
        if s.db.execute("UPDATE production_queue SET state='completed',result=? WHERE id=? AND state=?",
                        (canonical(review),b["queue"],b["state"])).rowcount!=1:raise ValueError("queue recovery conflict")
    return queue_status(s,b["queue"])

def timing_report(s,project):
    script=s.screenplay(project);rows=[];offset=0
    for x in script["shots"]:
        frames=round(x["duration"]*25)
        a=s.shot_assets(project,x["number"])
        visual=a.get("visual")
        vsec=None if not visual or visual["kind"]!="video" else float(visual["metadata"]["format"]["duration"])
        voice=a.get("narration")
        asec=None if not voice else float(voice["metadata"]["format"]["duration"])
        problems=[]
        if not visual:problems.append("missing_visual")
        if vsec is not None and (not math.isfinite(vsec) or vsec+.04<x["duration"]):problems.append("short_motion")
        if x["dialogue"] and (asec is None or not math.isfinite(asec) or abs(asec-x["duration"])>.041):problems.append("dialogue_duration_mismatch")
        rows.append({"shot":x["number"],"start_frame":offset,"frames":frames,
                     "visual_seconds":vsec,"narration_seconds":asec,
                     "assets":{k:v["sha256"] for k,v in sorted(a.items())},"problems":problems})
        offset+=frames
    return cr.record({"project":project,"screenplay_sha256":sha(script),"shots":rows,"frames":offset,
                      "timing_ready":not any(r["problems"] for r in rows),
                      "scope":"duration and timeline checks only; lip-sync and artistic quality not measured"})

def release_evidence(s,run,backup_root,backup_sha):
    r=agents.current(s,run)
    if r["state"]!="released":raise ValueError("released package required")
    p=agents.package_path(s,run)
    verified=movie.verify_movie(s,p)
    if agents.technical_review(s,run)!=r["quality"]:raise ValueError("release quality evidence changed")
    backed=backup.verify(backup_root,backup_sha)
    names=["movie.mp4","subtitles.srt","receipt.json","approval.json"]
    if (p/"credits.md").exists():names.append("credits.md")
    files={}
    for name in names:
        path=p/name
        rel=path.relative_to(s.root).as_posix()
        digest=digest_file(path)
        if backed["body"]["files"].get(rel,{}).get("sha256")!=digest:raise ValueError("backup missing matching release file")
        files[name]=digest
    return cr.record({"run":run,"project":r["body"]["project"],"backup_sha256":backup_sha,
                      "files":files,"package_status":verified["status"],"private_backup":True,
                      "physical_android_verified":False,"neural_generation_verified":False,
                      "scope":"verified local release and matching backup files; not deployment certification"})

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("story");a.add_argument("book")
    a=sub.add_parser("timing");a.add_argument("project")
    a=sub.add_parser("queue-plan");a.add_argument("operation",choices=["preview","edit"]);a.add_argument("target");a.add_argument("reviewer")
    a=sub.add_parser("enqueue");a.add_argument("record");a.add_argument("sha256")
    a=sub.add_parser("execute");a.add_argument("id");a.add_argument("sha256")
    a=sub.add_parser("status");a.add_argument("id")
    a=sub.add_parser("reconcile-plan");a.add_argument("id");a.add_argument("reviewer")
    a=sub.add_parser("reconcile");a.add_argument("record");a.add_argument("sha256")
    a=sub.add_parser("release-evidence");a.add_argument("run");a.add_argument("backup");a.add_argument("sha256")
    x=p.parse_args();s=ProductionStudio(x.root)
    def read(path):return json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        if x.cmd=="story":r=story_report(s,x.book)
        elif x.cmd=="timing":r=timing_report(s,x.project)
        elif x.cmd=="queue-plan":r=queue_plan(s,x.operation,read(x.target) if x.operation=="edit" else x.target,x.reviewer)
        elif x.cmd=="enqueue":r=enqueue(s,read(x.record),x.sha256)
        elif x.cmd=="execute":r=execute(s,x.id,x.sha256)
        elif x.cmd=="status":r=queue_status(s,x.id)
        elif x.cmd=="reconcile-plan":r=reconcile_plan(s,x.id,x.reviewer)
        elif x.cmd=="reconcile":r=reconcile(s,read(x.record),x.sha256)
        else:r=release_evidence(s,x.run,x.backup,x.sha256)
        print(json.dumps(r,ensure_ascii=False,indent=2))
    finally:s.db.close()
if __name__=="__main__":main()
