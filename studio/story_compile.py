"""Compile approved story chapters into an independent reviewed production project."""
import argparse,json
from pathlib import Path
from .production import ProductionStudio,canonical
from .documentary import sha
from .screenplay import validate,string
from . import story_memory as sm
from .providers import Ollama

def tables(s):
    s.db.execute("""CREATE TABLE IF NOT EXISTS story_exports(
        id TEXT PRIMARY KEY,record TEXT NOT NULL,project TEXT NOT NULL REFERENCES projects(id))""")

def compile_plan(s,key,reviewer):
    b=sm.book(s,key)["body"];rows=sm.history(s,key)
    if not rows:raise ValueError("accepted chapters required")
    shots=[];links=[]
    for r in rows:
        first=len(shots)+1
        for x in r["result"]["body"]["draft"]["shots"]:
            shots.append({**x,"number":len(shots)+1})
        links.append({"chapter":r["id"],"result_sha256":r["result"]["sha256"],"review_sha256":r["review"]["sha256"],"first_shot":first,"last_shot":len(shots)})
    draft=validate({"version":1,"title":b["title"],"language":b["language"],"characters":b["characters"],"shots":shots})
    body={"book":key,"chapters":links,"draft":draft,"draft_sha256":sha(draft),
          "reviewer":string(reviewer,"reviewer",100),"seconds":sum(x["duration"] for x in shots)}
    return {"body":body,"sha256":sha(body)}

def import_reviewed(s,record,key):
    sm.approved(record,key);b=record["body"];tables(s)
    with s.db:
        s.db.execute("BEGIN IMMEDIATE")
        if compile_plan(s,b["book"],b["reviewer"])!=record:raise ValueError("compiled story changed")
        if s.db.execute("SELECT 1 FROM story_exports WHERE id=?",(key,)).fetchone():raise ValueError("story already imported")
        # Disallow another reviewer importing the same exact compiled screenplay.
        for raw, in s.db.execute("SELECT record FROM story_exports"):
            existing=json.loads(raw)
            if existing["body"]["book"]==b["book"] and existing["body"]["draft_sha256"]==b["draft_sha256"]:raise ValueError("story already imported")
        p=s._insert_screenplay(b["draft"],"drama")
        s.db.execute("INSERT INTO story_exports VALUES(?,?,?)",(key,canonical(record),p))
    return status(s,key)

def status(s,key):
    tables(s);r=s.db.execute("SELECT record,project FROM story_exports WHERE id=?",(key,)).fetchone()
    if not r:raise ValueError("unknown compiled story")
    record=json.loads(r[0]);sm.approved(record,key);b=record["body"]
    if sha(s.screenplay(r[1]))!=b["draft_sha256"] or sha(b["draft"])!=b["draft_sha256"]:raise ValueError("compiled project integrity mismatch")
    # Existing exports remain valid if further chapters are subsequently accepted.
    history=sm.history(s,b["book"])
    for i,link in enumerate(b["chapters"]):
        if i>=len(history) or history[i]["id"]!=link["chapter"] or history[i]["result"]["sha256"]!=link["result_sha256"] or history[i]["review"]["sha256"]!=link["review_sha256"]:raise ValueError("chapter provenance mismatch")
    return {"id":key,"project":r[1],"record":record}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("book-plan");a.add_argument("title");a.add_argument("language");a.add_argument("characters_json");a.add_argument("premise")
    a=sub.add_parser("create");a.add_argument("record");a.add_argument("sha256")
    a=sub.add_parser("chapter-plan");a.add_argument("book");a.add_argument("model");a.add_argument("beat");a.add_argument("--shots",type=int,default=3)
    a=sub.add_parser("generate");a.add_argument("record");a.add_argument("sha256")
    a=sub.add_parser("chapter");a.add_argument("id")
    a=sub.add_parser("history");a.add_argument("book")
    a=sub.add_parser("review");a.add_argument("id");a.add_argument("reviewer");a.add_argument("continuity")
    a=sub.add_parser("accept");a.add_argument("record");a.add_argument("sha256")
    a=sub.add_parser("compile");a.add_argument("book");a.add_argument("reviewer")
    a=sub.add_parser("import");a.add_argument("record");a.add_argument("sha256")
    a=sub.add_parser("status");a.add_argument("id")
    x=p.parse_args();s=ProductionStudio(x.root)
    def read(path):return json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        if x.cmd=="book-plan":r=sm.book_plan(x.title,x.language,read(x.characters_json),x.premise)
        elif x.cmd=="create":r=sm.create(s,read(x.record),x.sha256)
        elif x.cmd=="chapter-plan":r=sm.plan(s,Ollama(),x.book,x.model,x.beat,x.shots)
        elif x.cmd=="generate":r=sm.generate(s,Ollama(),read(x.record),x.sha256)
        elif x.cmd=="chapter":r=sm.chapter(s,x.id)
        elif x.cmd=="history":r=sm.history(s,x.book)
        elif x.cmd=="review":r=sm.review(s,x.id,x.reviewer,x.continuity)
        elif x.cmd=="accept":r=sm.accept(s,read(x.record),x.sha256)
        elif x.cmd=="compile":r=compile_plan(s,x.book,x.reviewer)
        elif x.cmd=="import":r=import_reviewed(s,read(x.record),x.sha256)
        else:r=status(s,x.id)
        print(json.dumps(r,ensure_ascii=False,indent=2))
    finally:s.db.close()
if __name__=="__main__":main()
