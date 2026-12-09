"""Production acceptance helpers: reviewed dialogue attachment, song recovery,
and project-balanced EVOLVE evidence. Local-only, no automatic promotion."""
import argparse
import json
import tempfile
import wave
from pathlib import Path

from . import cinematic_readiness as cr, soundtrack, advice_evaluation, agents
from .production import ProductionStudio, canonical, digest_file
from .documentary import sha
from .native_attach import existing_slot
from .native_media import AceStep, new_output, publish
from .screenplay import string
from .voice import RATE

def voice_draft(studio, plan, approved_sha, output):
    """Publish a completed draft and persist provenance; never attach it yet."""
    b=cr.verify(plan,approved_sha)
    p=b["base"]
    existing_slot(studio,p["project"],p["number"],"narration")
    dest=new_output(output,".wav")
    with tempfile.TemporaryDirectory() as d:
        tmp=Path(d)/"draft.wav"
        result=cr.render_performance(studio,plan,approved_sha,tmp)
        if digest_file(tmp)!=result["sha256"]:raise ValueError("voice draft digest mismatch")
        with wave.open(str(tmp),"rb") as w:
            if (w.getnchannels(),w.getsampwidth(),w.getframerate(),w.getnframes())!=(1,2,RATE,round(p["duration"]*RATE)):
                raise ValueError("voice draft PCM timing mismatch")
        asset=studio.import_media(tmp,"audio")
        a=studio.asset(asset)
        if a["sha256"]!=result["sha256"]:raise ValueError("voice asset digest mismatch")
        body={"project":p["project"],"number":p["number"],"screenplay_sha256":p["screenplay_sha256"],
              "plan_sha256":approved_sha,"asset":asset,"asset_sha256":a["sha256"],
              "lines":result["lines"],"samples":result["samples"],"scope":"rendered draft, human listening required"}
        receipt=cr.record(body)
        with studio.db:
            studio.db.execute("CREATE TABLE IF NOT EXISTS performance_drafts(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
            studio.db.execute("INSERT OR IGNORE INTO performance_drafts VALUES(?,?)",(receipt["sha256"],canonical(body)))
        publish(tmp,dest)
    return receipt

def voice_review(studio,draft,reviewer,checks,note):
    row=studio.db.execute("SELECT body FROM performance_drafts WHERE id=?",(draft,)).fetchone()
    if not row:raise ValueError("unknown performance draft")
    b=json.loads(row[0])
    if sha(b)!=draft:raise ValueError("draft integrity mismatch")
    script=studio.screenplay(b["project"])
    if sha(script)!=b["screenplay_sha256"]:raise ValueError("screenplay changed")
    existing_slot(studio,b["project"],b["number"],"narration")
    a=studio.asset(b["asset"])
    if a["kind"]!="audio" or a["sha256"]!=b["asset_sha256"]:raise ValueError("draft asset changed")
    if checks!=dict.fromkeys(cr.VOICE_CHECKS,"pass"):raise ValueError("all voice checks must pass")
    metrics=cr.measure(a["path"])
    if (abs(metrics["seconds"]-b["samples"]/RATE)>.041 or metrics["clipped_samples"] or metrics["active_fraction"]<.001):
        raise ValueError("voice technical veto")
    return cr.record({"draft":draft,"project":b["project"],"number":b["number"],"asset":b["asset"],
                      "asset_sha256":a["sha256"],"reviewer":string(reviewer,"reviewer",100),
                      "checks":checks,"note":string(note,"note",2000),"metrics":metrics})

def attach_voice(studio,reviewed,key):
    b=cr.verify(reviewed,key)
    with studio.db:
        studio.db.execute("BEGIN IMMEDIATE")
        if voice_review(studio,b["draft"],b["reviewer"],b["checks"],b["note"])!=reviewed:
            raise ValueError("voice review changed")
        studio.db.execute("CREATE TABLE IF NOT EXISTS performance_reviews(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        studio.db.execute("INSERT INTO performance_reviews VALUES(?,?)",(key,canonical(b)))
        studio.db.execute("INSERT INTO shot_media VALUES(?,?,?,?)",(b["project"],b["number"],"narration",b["asset"]))
    return {"asset":b["asset"],"sha256":b["asset_sha256"],"review_sha256":key}

def song_recovery_plan(studio,job,remote,reviewer,note):
    """Recover a known existing task, never submit a new generation."""
    s=soundtrack.song_status(studio,job)
    soundtrack.verify_song(studio,s["body"])
    if s["state"] not in ("submitting","needs_review") or s["remote"] is not None or s["asset"] is not None:
        raise ValueError("ambiguous unbound song submission required")
    remote=string(remote,"confirmed task id",200)
    if studio.db.execute("SELECT 1 FROM soundtrack_jobs WHERE port=? AND remote=?",(s["port"],remote)).fetchone():
        raise ValueError("task already bound")
    return cr.record({"job":job,"remote":remote,"port":s["port"],"state":s["state"],
                      "reviewer":string(reviewer,"reviewer",100),"note":string(note,"note",2000),
                      "scope":"operator confirms provider task belongs to this request; no resubmission"})

def recover_song(studio,reviewed,key):
    b=cr.verify(reviewed,key)
    args=(studio,b["job"],b["remote"],b["reviewer"],b["note"])
    if song_recovery_plan(*args)!=reviewed:raise ValueError("song recovery stale")
    status=AceStep(b["port"]).poll(b["remote"])
    if status.get("task_id")!=b["remote"] or type(status.get("status")) is not int or status["status"] not in (0,1,2):
        raise ValueError("unconfirmed provider task")
    state={0:"submitted",1:"ready",2:"failed"}[status["status"]]
    with studio.db:
        studio.db.execute("BEGIN IMMEDIATE")
        if song_recovery_plan(*args)!=reviewed:raise ValueError("song recovery changed")
        studio.db.execute("CREATE TABLE IF NOT EXISTS song_recoveries(id TEXT PRIMARY KEY,body TEXT NOT NULL)")
        studio.db.execute("INSERT INTO song_recoveries VALUES(?,?)",(key,canonical(b)))
        if studio.db.execute("UPDATE soundtrack_jobs SET remote=?,state=? WHERE id=? AND state=? AND remote IS NULL",
                             (b["remote"],state,b["job"],b["state"])).rowcount!=1:
            raise ValueError("song recovery state conflict")
    return soundtrack.song_status(studio,b["job"])

def evolve_gate(studio):
    """Aggregate existing verified matched pairs per project, not per repeated run."""
    advice_evaluation.summary(studio)
    rows={}
    for raw, in studio.db.execute("SELECT body FROM advice_evaluations"):
        b=json.loads(raw)
        rows.setdefault(b["project"],[]).append(b["scores"])
    result={};passes=[]
    for role in advice_evaluation.ROLES:
        gains=[sum(x[role]["candidate"]-x[role]["baseline"] for x in scores)/len(scores)
               for scores in rows.values()]
        passes.append(bool(gains) and min(gains)>=0 and sum(gains)/len(gains)>=5)
        result[role]={"mean_project_gain":round(sum(gains)/len(gains),3) if gains else None,
                      "worst_project_gain":round(min(gains),3) if gains else None,
                      "all_projects_nonnegative":bool(gains) and min(gains)>=0}
    eligible=len(rows)>=3 and all(passes)
    return {"projects":len(rows),"roles":result,"eligible_for_manual_review":eligible,
            "promotion":False,"scope":"descriptive project-balanced human ratings; not held-out training or automatic improvement"}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("voice-draft");a.add_argument("plan");a.add_argument("sha256");a.add_argument("output")
    a=sub.add_parser("voice-review");a.add_argument("draft");a.add_argument("reviewer");a.add_argument("checks");a.add_argument("note")
    a=sub.add_parser("voice-attach");a.add_argument("record");a.add_argument("sha256")
    a=sub.add_parser("song-recovery-plan");a.add_argument("job");a.add_argument("remote");a.add_argument("reviewer");a.add_argument("note")
    a=sub.add_parser("song-recover");a.add_argument("record");a.add_argument("sha256")
    sub.add_parser("evolve-gate")
    x=p.parse_args();s=ProductionStudio(x.root)
    def read(path):return json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        if x.cmd=="voice-draft":r=voice_draft(s,read(x.plan),x.sha256,x.output)
        elif x.cmd=="voice-review":r=voice_review(s,x.draft,x.reviewer,read(x.checks),x.note)
        elif x.cmd=="voice-attach":r=attach_voice(s,read(x.record),x.sha256)
        elif x.cmd=="song-recovery-plan":r=song_recovery_plan(s,x.job,x.remote,x.reviewer,x.note)
        elif x.cmd=="song-recover":r=recover_song(s,read(x.record),x.sha256)
        else:r=evolve_gate(s)
        print(json.dumps(r,ensure_ascii=False,indent=2))
    finally:s.db.close()
if __name__=="__main__":main()
