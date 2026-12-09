"""Owner-only local preview queue and production inspection."""
from . import production_queue as q, agents, story_compile
from . import production_upgrade as upgrade
from .dashboard_ops import valid_key

def list_preview(s):
    q.queue_table(s)
    rows=[]
    for key, in s.db.execute("SELECT id FROM production_queue ORDER BY rowid DESC LIMIT 100"):
        r=q.queue_status(s,key)
        if r["body"]["operation"]!="preview":continue
        target=valid_key(r["body"]["target"])
        a=agents.status(s,target)
        rows.append({"id":key,"run":target,"project":a["body"]["project"],
                     "state":r["state"],"run_state":a["state"],"reviewer":r["body"]["reviewer"]})
    return {"items":rows,"scope":"local preview queue; latest 100 queue records"}

def motion_guard(s,key):
    b=agents.status(s,key)["body"]
    if b["policy"]=="motion":
        from .release_candidate import project_plan
        if not project_plan(s,b["project"],b["policy"],b["aspect"])["body"]["ready_for_preview"]:
            raise ValueError("reviewed cinematic inputs required")

def post(s,worker,action,b):
    fields={"queue-plan":{"id","reviewer"},"queue-add":{"record","sha256"},
            "queue-start":{"id","sha256"},"queue-cancel":{"id","sha256"},
            "queue-recover-plan":{"id","reviewer"},"queue-recover":{"record","sha256"}}
    if action not in fields or set(b)!=fields[action]:raise ValueError("invalid queue request")
    if action=="queue-plan":
        key=valid_key(b["id"]);motion_guard(s,key)
        return q.queue_plan(s,"preview",key,b["reviewer"])
    if action=="queue-add":
        r=b["record"];key=valid_key(b["sha256"])
        if r["body"]["operation"]!="preview":raise ValueError("preview only")
        motion_guard(s,valid_key(r["body"]["target"]))
        return q.enqueue(s,r,key)
    if action in ("queue-start","queue-cancel","queue-recover-plan"):
        key=valid_key(b["id"]);r=q.queue_status(s,key)
        if r["body"]["operation"]!="preview":raise ValueError("preview only")
        if action=="queue-recover-plan":return q.reconcile_plan(s,key,b["reviewer"])
        if valid_key(b["sha256"])!=key:raise ValueError("queue approval mismatch")
        if action=="queue-cancel":return q.cancel_queued(s,key,key)
        if r["state"]!="queued":raise ValueError("queued item required")
        motion_guard(s,r["body"]["target"])
        if s.db.execute("SELECT 1 FROM production_queue WHERE state IN ('running','needs_review')").fetchone():
            raise ValueError("unresolved queue operation; reconcile first")
        return worker.start("preview-queue",key,lambda studio:q.execute(studio,key,key))
    supplied=b["record"];key=valid_key(b["sha256"])
    if not isinstance(supplied,dict) or set(supplied)!={"body","sha256"}:raise ValueError("invalid recovery record")
    body=supplied["body"];qid=valid_key(body["queue"])
    if q.queue_status(s,qid)["body"]["operation"]!="preview":raise ValueError("preview only")
    expected=q.reconcile_plan(s,qid,body["reviewer"])
    if supplied!=expected or expected["sha256"]!=key:raise ValueError("queue recovery approval mismatch")
    return q.reconcile(s,expected,key)

def chapter_coverage(s,project):
    story_compile.tables(s)
    rows=s.db.execute("SELECT id FROM story_exports WHERE project=?",(project,)).fetchall()
    if not rows:return None
    if len(rows)!=1:raise ValueError("ambiguous story export provenance")
    r=story_compile.status(s,rows[0][0]);timing=q.timing_report(s,project)
    by_number={x["shot"]:x for x in timing["body"]["shots"]}
    chapters=[]
    for link in r["record"]["body"]["chapters"]:
        numbers=list(range(link["first_shot"],link["last_shot"]+1))
        items=[by_number[n] for n in numbers]
        chapters.append({"chapter":link["chapter"],"first_shot":numbers[0],"last_shot":numbers[-1],
                         "frames":sum(x["frames"] for x in items),
                         "timing_ready":all(not x["problems"] for x in items),
                         "unresolved_shots":[x["shot"] for x in items if x["problems"]]})
    return {"export":r["id"],"chapters":chapters,"scope":"compiled chapter timing coverage; no visual quality certification"}

def acceptance(s,project):
    timing=q.timing_report(s,project)["body"]
    readiness=upgrade.project_readiness(s,project)
    return {"timing_ready":timing["timing_ready"],"frames":timing["frames"],
            "shots":[{"number":x["shot"],"problems":x["problems"]} for x in timing["shots"]],
            "reviewed_inputs":readiness["inputs_reviewed"],"chapter_coverage":chapter_coverage(s,project),
            "release_authorized":False,"physical_android_verified":False,
            "scope":"local inspection only; review actual footage and licenses separately"}
