"""Durable local LLM draft lifecycle with atomic reviewed project import."""
import argparse,json
from pathlib import Path
from .production import ProductionStudio,canonical
from .documentary import sha
from .screenplay import validate,string
from . import local_llm
from .providers import Ollama

def tables(s):
    s.db.execute("""CREATE TABLE IF NOT EXISTS llm_drafts(
       id TEXT PRIMARY KEY, plan TEXT NOT NULL,state TEXT NOT NULL,
       result TEXT,result_sha TEXT,review TEXT,project TEXT REFERENCES projects(id))""")

def status(s,key):
    tables(s)
    row=s.db.execute("SELECT plan,state,result,result_sha,review,project FROM llm_drafts WHERE id=?",(key,)).fetchone()
    if not row:raise ValueError("unknown draft")
    p=json.loads(row[0]);state=row[1]
    if p["sha256"]!=key or sha(p["body"])!=key:raise ValueError("draft plan integrity mismatch")
    result=json.loads(row[2]) if row[2] else None
    if state in ("pending","imported"):
        if not result or sha(result)!=row[3] or result["receipt"]["draft_sha256"]!=sha(result["draft"]) or validate(result["draft"])!=result["draft"] or result["receipt"]["plan_sha256"]!=key or result["receipt"]["model"]!=p["body"]["identity"]:
            raise ValueError("draft result integrity mismatch")
    review=json.loads(row[4]) if row[4] else None
    if state=="imported":
        if not review or review["sha256"]!=sha(review["body"]) or review["body"]["draft"]!=key or review["body"]["result_sha256"]!=row[3] or sha(s.screenplay(row[5]))!=result["receipt"]["draft_sha256"]:
            raise ValueError("import provenance integrity mismatch")
    return {"id":key,"plan":p,"state":state,"result":result,"result_sha256":row[3],"review":review,"project":row[5]}

def generate(s,provider,record,approved):
    if not isinstance(record,dict) or set(record)!={"body","sha256"} or record["sha256"]!=approved or sha(record["body"])!=approved:
        raise ValueError("draft approval mismatch")
    b=record["body"]
    if local_llm.plan(provider,b["identity"]["model"],b["idea"],b["language"],b["seed"],b.get("shot_count",1),b.get("character_count",1))!=record:
        raise ValueError("draft plan changed")
    tables(s)
    with s.db:
        if s.db.execute("SELECT 1 FROM llm_drafts WHERE id=?",(approved,)).fetchone():raise ValueError("draft already recorded; inspect existing state")
        s.db.execute("INSERT INTO llm_drafts VALUES(?,?,'running',NULL,NULL,NULL,NULL)",(approved,canonical(record)))
    try:
        result=local_llm.generate(provider,record,approved)
        with s.db:
            if s.db.execute("UPDATE llm_drafts SET state='pending',result=?,result_sha=? WHERE id=? AND state='running'",
                            (canonical(result),sha(result),approved)).rowcount!=1:raise ValueError("draft state conflict")
    except Exception:
        with s.db:s.db.execute("UPDATE llm_drafts SET state='needs_review' WHERE id=? AND state='running'",(approved,))
        raise
    return status(s,approved)

def review_plan(s,key,reviewer):
    r=status(s,key)
    if r["state"]!="pending":raise ValueError("pending draft required")
    b={"draft":key,"result_sha256":r["result_sha256"],"reviewer":string(reviewer,"reviewer",100),
       "mode":"drama","scope":"import exact draft only; no media generation or release"}
    return {"body":b,"sha256":sha(b)}

def import_reviewed(s,record,approved):
    if not isinstance(record,dict) or set(record)!={"body","sha256"} or record["sha256"]!=approved or sha(record["body"])!=approved:raise ValueError("import approval mismatch")
    b=record["body"];key=b["draft"];tables(s)
    with s.db:
        s.db.execute("BEGIN IMMEDIATE")
        if review_plan(s,key,b["reviewer"])!=record:raise ValueError("import review changed")
        r=status(s,key)
        p=s._insert_screenplay(r["result"]["draft"],"drama")
        if s.db.execute("UPDATE llm_drafts SET state='imported',review=?,project=? WHERE id=? AND state='pending'",
                        (canonical(record),p,key)).rowcount!=1:raise ValueError("import state conflict")
    return status(s,key)

def recent(s):
    tables(s)
    return [{"id":k,"state":state,"title":json.loads(p)["body"]["idea"][:100],"project":project} for k,state,p,project in s.db.execute("SELECT id,state,plan,project FROM llm_drafts ORDER BY rowid DESC LIMIT 30")]

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("plan");a.add_argument("model");a.add_argument("idea");a.add_argument("--language",choices=["English","Hindi"],default="English");a.add_argument("--shots",type=int,choices=range(1,7),default=1);a.add_argument("--characters",type=int,choices=(1,2),default=1)
    a=sub.add_parser("generate");a.add_argument("plan_json");a.add_argument("sha256")
    a=sub.add_parser("status");a.add_argument("id")
    a=sub.add_parser("review");a.add_argument("id");a.add_argument("reviewer")
    a=sub.add_parser("import");a.add_argument("review_json");a.add_argument("sha256")
    sub.add_parser("recent")
    x=p.parse_args();s=ProductionStudio(x.root)
    def read(path):return json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        if x.cmd=="plan":r=local_llm.plan(Ollama(),x.model,x.idea,x.language,shot_count=x.shots,character_count=x.characters)
        elif x.cmd=="generate":r=generate(s,Ollama(),read(x.plan_json),x.sha256)
        elif x.cmd=="status":r=status(s,x.id)
        elif x.cmd=="review":r=review_plan(s,x.id,x.reviewer)
        elif x.cmd=="import":r=import_reviewed(s,read(x.review_json),x.sha256)
        else:r=recent(s)
        print(json.dumps(r,ensure_ascii=False,indent=2))
    finally:s.db.close()
if __name__=="__main__":main()
