"""GENESIS EVOLVE: durable feedback and bounded, evidence-reviewed preferences.

Never changes code, model weights, permissions, quality gates or release policy.
Human ratings are observations, not an independent quality measurement.
"""
import argparse
import json
from pathlib import Path

from .documentary import sha
from .production import ProductionStudio, canonical
from .agents import status as agent_status, package_path
from .movie import verify_movie
from .editing import variant, edit_plan, LOOKS, reviewer_name

MIN_CASES=3
MIN_GAIN=5

def tables(s):
    s.db.execute("""CREATE TABLE IF NOT EXISTS evolve_feedback(
        id TEXT PRIMARY KEY, run TEXT UNIQUE NOT NULL, body TEXT NOT NULL)""")
    s.db.execute("""CREATE TABLE IF NOT EXISTS evolve_cases(
        id TEXT PRIMARY KEY, body TEXT NOT NULL)""")
    s.db.execute("""CREATE TABLE IF NOT EXISTS evolve_proposals(
        id TEXT PRIMARY KEY, body TEXT NOT NULL)""")
    s.db.execute("""CREATE TABLE IF NOT EXISTS evolve_history(
        seq INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT NOT NULL, digest TEXT NOT NULL)""")

def rating(x):
    if type(x) is not int or not 0<=x<=100:raise ValueError("rating must be integer 0-100")
    return x

def note(x):
    if not isinstance(x,str) or not x.strip() or len(x)>2000:raise ValueError("bounded review note required")
    return x.strip()

def feedback_plan(s,run,reviewer,scores,lesson):
    r=agent_status(s,run)
    if r["state"]!="released":raise ValueError("released production required")
    verified=verify_movie(s,package_path(s,run))
    if verified["approval"]["preview_sha256"]!=r["result"]["preview_sha256"]:raise ValueError("release evidence mismatch")
    if not isinstance(scores,dict) or set(scores)!={"story","visual","audio","continuity"}:raise ValueError("all four feedback ratings required")
    for v in scores.values():rating(v)
    body={"run":run,"project":r["body"]["project"],"preview_sha256":r["result"]["preview_sha256"],
          "reviewer":reviewer_name(reviewer),"scores":scores,"lesson":note(lesson)}
    return {"body":body,"sha256":sha(body)}

def feedback(s,run,reviewer,scores,lesson,reviewed_sha):
    p=feedback_plan(s,run,reviewer,scores,lesson);body=p["body"];key=p["sha256"]
    if key!=reviewed_sha:raise ValueError("feedback digest mismatch")
    with s.db:
        tables(s)
        row=s.db.execute("SELECT id FROM evolve_feedback WHERE run=?",(run,)).fetchone()
        if row and row[0]!=key:raise ValueError("feedback already recorded for this run")
        s.db.execute("INSERT OR IGNORE INTO evolve_feedback VALUES(?,?,?)",(key,run,canonical(body)))
    return {"id":key,"body":body}

def memory(s,limit=20):
    if type(limit) is not int or not 1<=limit<=100:raise ValueError("limit 1-100 required")
    tables(s);entries=[]
    for key,raw in s.db.execute("SELECT id,body FROM evolve_feedback ORDER BY rowid DESC LIMIT ?",(limit,)):
        body=json.loads(raw)
        if sha(body)!=key:raise ValueError("feedback integrity mismatch")
        entries.append({"id":key,**body})
    return {"entries":entries,"rating_scope":"operator feedback; not model training"}

def accepted_video(s,key):
    v=variant(s,key);b=v["body"]
    if v["state"]!="accepted" or b["operation"]!="video":raise ValueError("accepted video variant required")
    asset=s.asset(v["asset"])
    if asset["sha256"]!=v["review"]["output_sha256"]:raise ValueError("variant output integrity mismatch")
    if edit_plan(s,b["source"],"video",b["options"])["sha256"]!=key:raise ValueError("variant input integrity mismatch")
    return v,asset

def comparison(s,baseline,candidate,reviewer,baseline_score,candidate_score,review_note):
    a,aa=accepted_video(s,baseline);b,ba=accepted_video(s,candidate)
    x,y=a["body"],b["body"]
    if x["source"]!=y["source"] or x["source_sha256"]!=y["source_sha256"]:raise ValueError("paired variants must share exact source")
    ao,bo=x["options"],y["options"]
    if ao["look"]==bo["look"] or {k:v for k,v in ao.items() if k!="look"}!={k:v for k,v in bo.items() if k!="look"}:
        raise ValueError("only fixed color look may differ")
    if aa["sha256"]==ba["sha256"]:raise ValueError("identical outputs cannot establish improvement")
    body={"source_sha256":x["source_sha256"],"baseline":baseline,"candidate":candidate,
          "baseline_output":aa["sha256"],"candidate_output":ba["sha256"],
          "baseline_look":ao["look"],"candidate_look":bo["look"],
          "reviewer":reviewer_name(reviewer),"baseline_score":rating(baseline_score),
          "candidate_score":rating(candidate_score),"note":note(review_note)}
    return {"body":body,"sha256":sha(body)}

def record_case(s,record,reviewed_sha):
    if not isinstance(record,dict) or set(record)!={"body","sha256"}:raise ValueError("comparison record required")
    b=record["body"]
    expected=comparison(s,b["baseline"],b["candidate"],b["reviewer"],b["baseline_score"],b["candidate_score"],b["note"])
    if expected!=record or reviewed_sha!=expected["sha256"]:raise ValueError("comparison approval mismatch")
    with s.db:
        tables(s);s.db.execute("INSERT OR IGNORE INTO evolve_cases VALUES(?,?)",(reviewed_sha,canonical(b)))
    return expected

def get_case(s,key):
    tables(s)
    row=s.db.execute("SELECT body FROM evolve_cases WHERE id=?",(key,)).fetchone()
    if not row:raise ValueError("unknown comparison")
    b=json.loads(row[0])
    if sha(b)!=key:raise ValueError("comparison integrity mismatch")
    current=comparison(s,b["baseline"],b["candidate"],b["reviewer"],b["baseline_score"],b["candidate_score"],b["note"])
    if current["sha256"]!=key:raise ValueError("comparison evidence changed")
    return b

def profile(s):
    tables(s);look="neutral";head=None
    for raw,digest in s.db.execute("SELECT body,digest FROM evolve_history ORDER BY seq"):
        body=json.loads(raw)
        if sha(body)!=digest or body["previous"]!=head or body["from"]!=look or body["to"] not in LOOKS:raise ValueError("profile history integrity mismatch")
        look=body["to"];head=digest
    return {"look":look,"head":head,"scope":"optional video color preference; all quality gates unchanged"}

def evaluate(s,ids):
    if not isinstance(ids,list) or not MIN_CASES<=len(ids)<=100 or len(set(ids))!=len(ids):raise ValueError("at least three unique comparison IDs required")
    current=profile(s);cases=[get_case(s,k) for k in sorted(ids)]
    sources={c["source_sha256"] for c in cases}
    if len(sources)!=len(cases):raise ValueError("distinct source samples required")
    old={c["baseline_look"] for c in cases};new={c["candidate_look"] for c in cases}
    if old!={current["look"]} or len(new)!=1:raise ValueError("compare one candidate against current profile")
    gains=[c["candidate_score"]-c["baseline_score"] for c in cases]
    mean=sum(gains)/len(gains)
    passed=min(gains)>=0 and mean>=MIN_GAIN
    body={"version":1,"previous":current["head"],"from":current["look"],"to":next(iter(new)),
          "cases":sorted(ids),"samples":len(cases),"mean_gain":mean,"worst_gain":min(gains),
          "eligible":passed,"metric":"paired human ratings; not independent or held-out validation"}
    return {"body":body,"sha256":sha(body)}

def propose(s,ids):
    p=evaluate(s,ids)
    with s.db:
        tables(s);s.db.execute("INSERT OR IGNORE INTO evolve_proposals VALUES(?,?)",(p["sha256"],canonical(p["body"])))
    return p

def activate(s,key,reviewer,reviewed_sha):
    if key!=reviewed_sha:raise ValueError("proposal approval mismatch")
    reviewer=reviewer_name(reviewer);tables(s)
    row=s.db.execute("SELECT body FROM evolve_proposals WHERE id=?",(key,)).fetchone()
    if not row:raise ValueError("unknown proposal")
    b=json.loads(row[0])
    if sha(b)!=key or evaluate(s,b["cases"])["sha256"]!=key:raise ValueError("proposal stale or evidence changed")
    if not b["eligible"]:raise ValueError("improvement evaluation failed")
    body={"action":"activate","previous":b["previous"],"from":b["from"],"to":b["to"],"proposal":key,"reviewer":reviewer}
    with s.db:
        # Acquire SQLite write lock before verifying the current profile head.
        s.db.execute("BEGIN IMMEDIATE")
        if profile(s)["head"]!=b["previous"]:raise ValueError("profile changed")
        s.db.execute("INSERT INTO evolve_history(body,digest) VALUES(?,?)",(canonical(body),sha(body)))
    return profile(s)

def rollback_plan(s,reviewer):
    reviewer=reviewer_name(reviewer);p=profile(s)
    row=s.db.execute("SELECT body FROM evolve_history ORDER BY seq DESC LIMIT 1").fetchone()
    if not row:raise ValueError("no profile change to roll back")
    last=json.loads(row[0])
    if last["action"]!="activate":raise ValueError("latest change is already a rollback")
    body={"action":"rollback","previous":p["head"],"from":p["look"],"to":last["from"],"reviewer":reviewer}
    return {"body":body,"sha256":sha(body)}

def rollback(s,reviewer,reviewed_sha):
    p=rollback_plan(s,reviewer)
    if p["sha256"]!=reviewed_sha:raise ValueError("rollback approval mismatch")
    with s.db:
        s.db.execute("BEGIN IMMEDIATE")
        if profile(s)["head"]!=p["body"]["previous"]:raise ValueError("profile changed")
        s.db.execute("INSERT INTO evolve_history(body,digest) VALUES(?,?)",(canonical(p["body"]),reviewed_sha))
    return profile(s)

def suggest_edit(s,asset,options):
    p=profile(s);suggested={**options,"look":p["look"]}
    return {"profile":p,"plan":edit_plan(s,asset,"video",suggested),
            "notice":"explicit edit approval still required"}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    sub.add_parser("profile")
    a=sub.add_parser("memory");a.add_argument("--limit",type=int,default=20)
    a=sub.add_parser("compare");a.add_argument("baseline");a.add_argument("candidate");a.add_argument("reviewer");a.add_argument("baseline_score",type=int);a.add_argument("candidate_score",type=int);a.add_argument("note")
    a=sub.add_parser("record");a.add_argument("record_json");a.add_argument("sha256")
    a=sub.add_parser("propose");a.add_argument("ids",nargs="+")
    a=sub.add_parser("activate");a.add_argument("id");a.add_argument("reviewer");a.add_argument("sha256")
    a=sub.add_parser("rollback-plan");a.add_argument("reviewer")
    a=sub.add_parser("rollback");a.add_argument("reviewer");a.add_argument("sha256")
    a=sub.add_parser("suggest-edit");a.add_argument("asset");a.add_argument("options_json")
    for cmd in ("feedback-plan","feedback"):
        a=sub.add_parser(cmd);a.add_argument("run");a.add_argument("reviewer");a.add_argument("scores_json");a.add_argument("lesson")
        if cmd=="feedback":a.add_argument("sha256")
    x=p.parse_args();s=ProductionStudio(x.root)
    try:
        if x.cmd=="profile":r=profile(s)
        elif x.cmd=="memory":r=memory(s,x.limit)
        elif x.cmd=="compare":r=comparison(s,x.baseline,x.candidate,x.reviewer,x.baseline_score,x.candidate_score,x.note)
        elif x.cmd=="record":r=record_case(s,json.loads(Path(x.record_json).read_text()),x.sha256)
        elif x.cmd=="propose":r=propose(s,x.ids)
        elif x.cmd=="activate":r=activate(s,x.id,x.reviewer,x.sha256)
        elif x.cmd=="rollback-plan":r=rollback_plan(s,x.reviewer)
        elif x.cmd=="rollback":r=rollback(s,x.reviewer,x.sha256)
        elif x.cmd=="feedback-plan":r=feedback_plan(s,x.run,x.reviewer,json.loads(Path(x.scores_json).read_text()),x.lesson)
        elif x.cmd=="feedback":r=feedback(s,x.run,x.reviewer,json.loads(Path(x.scores_json).read_text()),x.lesson,x.sha256)
        else:r=suggest_edit(s,x.asset,json.loads(Path(x.options_json).read_text()))
        print(json.dumps(r,ensure_ascii=False,indent=2))
    finally:s.db.close()
if __name__=="__main__":main()
