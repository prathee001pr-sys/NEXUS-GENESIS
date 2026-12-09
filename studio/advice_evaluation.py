"""Human-reviewed matched-pair evaluation of existing local agent advice.

No automatic model or prompt promotion. Ratings are reviewer observations.
"""
import argparse,json
from pathlib import Path
from .production import ProductionStudio,canonical
from .documentary import sha
from . import llm_agents,evolve
from .screenplay import string

ROLES=("director","research")
def tables(s):
    s.db.execute("""CREATE TABLE IF NOT EXISTS advice_evaluations(
      id TEXT PRIMARY KEY,baseline TEXT NOT NULL UNIQUE,candidate TEXT NOT NULL UNIQUE,body TEXT NOT NULL)""")

def pair(s,baseline,candidate,reviewer,scores,lesson):
    a=llm_agents.status(s,baseline);b=llm_agents.status(s,candidate)
    if a["state"]!="review_required" or b["state"]!="review_required" or not a["result"] or not b["result"]:raise ValueError("completed advice required")
    x,y=a["body"],b["body"]
    if x.get("advice_revision",1)!=1 or y.get("advice_revision")!=2:raise ValueError("compare revision 1 against 2")
    for k in ("project","policy","aspect","handoff_sha256","identity","memory","evolve_profile","ready"):
        if x[k]!=y[k]:raise ValueError("matched advice context required")
    if not isinstance(scores,dict) or set(scores)!=set(ROLES):raise ValueError("both role ratings required")
    for v in scores.values():
        if not isinstance(v,dict) or set(v)!={"baseline","candidate"}:raise ValueError("paired scores required")
        for n in v.values():evolve.rating(n)
    body={"baseline":baseline,"candidate":candidate,"baseline_result":a["result"]["sha256"],
          "candidate_result":b["result"]["sha256"],"handoff":x["handoff_sha256"],"project":x["project"],
          "reviewer":string(reviewer,"reviewer",100),"scores":scores,"lesson":string(lesson,"lesson",2000),
          "scope":"operator ratings only; no automatic promotion"}
    return {"body":body,"sha256":sha(body)}

def record(s,p,key):
    if p["sha256"]!=key or sha(p["body"])!=key:raise ValueError("evaluation approval mismatch")
    b=p["body"]
    if pair(s,b["baseline"],b["candidate"],b["reviewer"],b["scores"],b["lesson"])!=p:raise ValueError("evaluation changed")
    with s.db:
        tables(s)
        s.db.execute("INSERT INTO advice_evaluations VALUES(?,?,?,?)",(key,b["baseline"],b["candidate"],canonical(b)))
    return p

def summary(s):
    tables(s);rows=[]
    for key,raw in s.db.execute("SELECT id,body FROM advice_evaluations ORDER BY rowid"):
        b=json.loads(raw)
        if sha(b)!=key or pair(s,b["baseline"],b["candidate"],b["reviewer"],b["scores"],b["lesson"])["sha256"]!=key:raise ValueError("evaluation integrity mismatch")
        rows.append(b)
    gains={role:[r["scores"][role]["candidate"]-r["scores"][role]["baseline"] for r in rows] for role in ROLES}
    projects=len({r["project"] for r in rows})
    return {"cases":len(rows),"distinct_projects":projects,"roles":{role:{"mean_gain":round(sum(v)/len(v),2) if v else None,"worst_gain":min(v) if v else None} for role,v in gains.items()},"sufficient_for_review":projects>=3,"scope":"descriptive human ratings; no promotion or learned weights"}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("pair");a.add_argument("baseline");a.add_argument("candidate");a.add_argument("reviewer");a.add_argument("scores");a.add_argument("lesson")
    a=sub.add_parser("record");a.add_argument("record");a.add_argument("sha256")
    sub.add_parser("summary")
    x=p.parse_args();s=ProductionStudio(x.root)
    def read(path):return json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        if x.cmd=="pair":r=pair(s,x.baseline,x.candidate,x.reviewer,read(x.scores),x.lesson)
        elif x.cmd=="record":r=record(s,read(x.record),x.sha256)
        else:r=summary(s)
        print(json.dumps(r,ensure_ascii=False,indent=2))
    finally:s.db.close()
if __name__=="__main__":main()
