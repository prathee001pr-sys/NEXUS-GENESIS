"""Local release candidate acceptance, using existing production and review engines.

No automatic model download, public hosting, approval, or neural-quality claim.
Run in an exclusively owned local workspace, with all other writers stopped.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path
from . import agents, cinematic_readiness as cr, production_queue as q
from . import engine_acceptance as engines, production_upgrade as upgrade
from . import backup, movie, runtime
from .production import ProductionStudio
from .documentary import sha

def setup_check(root):
    r=runtime.preflight(root)
    missing=[x for x in ("ffmpeg","ffprobe","git") if not r["binaries"].get(x)]
    if not any(r["binaries"].get(x) for x in ("espeak","espeak-ng")):missing.append("espeak-ng or espeak")
    if sys.version_info[:2] not in ((3,11),(3,12),(3,13)):missing.append("supported Python 3.11–3.13")
    for name in ("Pillow","numpy","opencv-python-headless"):
        if runtime.version(name) is None:missing.append(name)
    return {"core_ready":not missing,"missing":missing,"runtime":r,
            "neural_ready":False,"scope":"local detection only; run actual acceptance demo"}

def project_plan(s,project,policy="mixed",aspect="vertical"):
    h=agents.report(s,project,policy,aspect)
    t=q.timing_report(s,project)
    u=upgrade.project_readiness(s,project)
    blockers=[]
    if not h["body"]["ready"]:blockers.append("agent_handoff_blocked")
    if not t["body"]["timing_ready"]:blockers.append("shot_timing_blocked")
    if policy=="motion" and not u["inputs_reviewed"]:blockers.append("reviewed_cinematic_inputs_required")
    return cr.record({"project":project,"policy":policy,"aspect":aspect,
                      "handoff":h["sha256"],"timing":t["sha256"],"reviewed_inputs":u,
                      "blockers":blockers,"ready_for_preview":not blockers,
                      "scope":"preview only; no authority to release"})

def register_preview(s,review,key,reviewer):
    b=cr.verify(review,key)
    if project_plan(s,b["project"],b["policy"],b["aspect"])!=review:raise ValueError("production plan changed")
    if not b["ready_for_preview"]:raise ValueError("production blockers remain")
    r=agents.register(s,b["project"],b["policy"],b["aspect"])
    if r["id"]!=b["handoff"]:raise ValueError("handoff changed")
    p=q.queue_plan(s,"preview",r["id"],reviewer)
    return q.enqueue(s,p,p["sha256"])

def final_audit(s,run,backup_root,backup_sha):
    """Bind current released media to an actual independently restored copy."""
    e=q.release_evidence(s,run,backup_root,backup_sha)
    r=agents.status(s,run)
    p=r["body"]["project"]
    result={"release":e,"policy":r["body"]["policy"],"project":p,
            "engine_evaluation":engines.evaluation_groups(s),
            "strict_cinematic_review":False,"restore_verified":False}
    if r["body"]["policy"]=="motion":
        if not s.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cinematic_final_reviews'").fetchone():
            raise ValueError("strict cinematic review required")
        rows=s.db.execute("SELECT id,record FROM cinematic_final_reviews WHERE run=?",(run,)).fetchall()
        matching=[]
        for key,raw in rows:
            record=json.loads(raw);b=cr.verify(record,key)
            if (b["run"]==run and b["quality_sha256"]==r["quality"]["sha256"]
                    and b["snapshot_sha256"]==cr.snapshot(s,p)["sha256"]):
                matching.append(key)
        if len(matching)!=1:raise ValueError("one current cinematic review required")
        result["strict_cinematic_review"]=True
        result["cinematic_review_sha256"]=matching[0]
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        dest=Path(d)/"restored"
        backup.restore(backup_root,dest,backup_sha)
        other=ProductionStudio(dest)
        try:
            rr=agents.status(other,run)
            if rr["state"]!="released" or rr["quality"]!=r["quality"]:
                raise ValueError("restored release state mismatch")
            if movie.verify_movie(other,agents.package_path(other,run))["status"]!="approved_package_verified":
                raise ValueError("restored movie verification failed")
            if result["strict_cinematic_review"]:
                row=other.db.execute("SELECT record FROM cinematic_final_reviews WHERE id=?",(result["cinematic_review_sha256"],)).fetchone()
                if not row:raise ValueError("restored cinematic review missing")
                rb=cr.verify(json.loads(row[0]),result["cinematic_review_sha256"])
                if rb["snapshot_sha256"]!=cr.snapshot(other,p)["sha256"]:raise ValueError("restored cinematic snapshot mismatch")
            result["restore_verified"]=True
        finally:other.db.close()
    result["physical_android_verified"]=False
    result["neural_generation_verified"]=False
    result["scope"]="local technical release and backup restore; not creative quality or deployment certification"
    return cr.record(result)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("setup-check");a.add_argument("--path",default=".")
    a=sub.add_parser("plan");a.add_argument("project");a.add_argument("--policy",choices=["mixed","motion"],default="mixed");a.add_argument("--aspect",choices=["vertical","landscape","square"],default="vertical")
    a=sub.add_parser("queue");a.add_argument("record");a.add_argument("sha256");a.add_argument("reviewer")
    a=sub.add_parser("final-audit");a.add_argument("run");a.add_argument("backup");a.add_argument("sha256")
    x=p.parse_args()
    if x.cmd=="setup-check":r=setup_check(x.path)
    else:
        s=ProductionStudio(x.root)
        try:
            if x.cmd=="plan":r=project_plan(s,x.project,x.policy,x.aspect)
            elif x.cmd=="queue":r=register_preview(s,json.loads(Path(x.record).read_text(encoding="utf-8")),x.sha256,x.reviewer)
            else:r=final_audit(s,x.run,x.backup,x.sha256)
        finally:s.db.close()
    print(json.dumps(r,ensure_ascii=False,indent=2))
    if x.cmd=="setup-check" and not r["core_ready"]:raise SystemExit(1)
if __name__=="__main__":main()
