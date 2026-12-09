"""Documentary evidence notebook: exact local excerpts and human claim review.

No remote crawling, model fact verdict, or inferred truth. Evidence is not proof.
"""
import argparse
import hashlib
import json
from pathlib import Path
from .documentary import sha, text, url, review_date, snapshot
from .production import ProductionStudio, canonical

def table(s):
    s.db.execute("""CREATE TABLE IF NOT EXISTS research_sources(
        id TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES projects(id),
        record TEXT NOT NULL)""")
    s.db.execute("""CREATE TABLE IF NOT EXISTS research_claims(
        id TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES projects(id),
        number INTEGER NOT NULL, record TEXT NOT NULL,
        FOREIGN KEY(project,number) REFERENCES scenes(project,number))""")

def register_source(s,project,source):
    snapshot(s,project)
    if not isinstance(source,dict) or set(source)!={"url","title","accessed","excerpt"}:
        raise ValueError("source fields mismatch")
    url(source["url"]);text(source["title"],300);review_date(source["accessed"]);text(source["excerpt"],16000)
    key=sha({"project":project,"source":source})
    with s.db:
        table(s)
        s.db.execute("INSERT OR IGNORE INTO research_sources VALUES(?,?,?)",(key,project,canonical(source)))
    return {"id":key,"excerpt_sha256":hashlib.sha256(source["excerpt"].encode()).hexdigest(),"status":"recorded, not independently verified"}

def get_source(s,project,key):
    table(s)
    row=s.db.execute("SELECT record FROM research_sources WHERE id=? AND project=?",(key,project)).fetchone()
    if not row: raise ValueError("unknown project source")
    obj=json.loads(row[0])
    if sha({"project":project,"source":obj})!=key: raise ValueError("source record integrity mismatch")
    return obj

def review_claim(s,project,number,claim,reviewed_sha):
    snapshot(s,project)
    if type(number) is not int or not s.db.execute("SELECT 1 FROM scenes WHERE project=? AND number=?",(project,number)).fetchone():
        raise ValueError("unknown documentary shot")
    if not isinstance(claim,dict) or set(claim)!={"statement","reviewer","review_date","verdict","note","evidence"}:
        raise ValueError("claim fields mismatch")
    text(claim["statement"]);text(claim["reviewer"],100);review_date(claim["review_date"]);text(claim["note"])
    if claim["verdict"] not in ("supported","contradicted","uncertain"): raise ValueError("invalid review verdict")
    evidence=claim["evidence"]
    if not isinstance(evidence,list) or not 1<=len(evidence)<=10: raise ValueError("evidence required")
    seen=set();contradicted=False;supported=False
    for e in evidence:
        if not isinstance(e,dict) or set(e)!={"source","quote","relation"}:raise ValueError("invalid evidence")
        source=get_source(s,project,e["source"]);quote=text(e["quote"],2000)
        if quote not in source["excerpt"]:raise ValueError("quote not present in recorded excerpt")
        if e["relation"] not in ("supports","contradicts","context"):raise ValueError("invalid relation")
        if (e["source"],quote) in seen:raise ValueError("duplicate evidence")
        seen.add((e["source"],quote));contradicted|=e["relation"]=="contradicts";supported|=e["relation"]=="supports"
    if claim["verdict"]=="supported" and (contradicted or not supported):raise ValueError("unresolved contradiction or no supporting evidence")
    if claim["verdict"]=="contradicted" and not contradicted:raise ValueError("contradicting evidence required")
    key=sha({"project":project,"number":number,"claim":claim})
    if key!=reviewed_sha:raise ValueError("claim review digest mismatch")
    with s.db:
        table(s)
        s.db.execute("INSERT OR IGNORE INTO research_claims VALUES(?,?,?,?)",(key,project,number,canonical(claim)))
    return {"id":key,"verdict":claim["verdict"],"status":"human review recorded; independent fact check not performed"}

def export_claims(s,project,ids):
    """Convert explicitly selected, reviewed claims to existing documentary manifest fields."""
    snapshot(s,project);table(s)
    if not isinstance(ids,list) or not ids or len(ids)>3000 or len(set(ids))!=len(ids):raise ValueError("unique selected claims required")
    out={}
    for key in ids:
        row=s.db.execute("SELECT number,record FROM research_claims WHERE id=? AND project=?",(key,project)).fetchone()
        if not row:raise ValueError("unknown claim")
        number,raw=row;claim=json.loads(raw)
        if sha({"project":project,"number":number,"claim":claim})!=key:raise ValueError("claim integrity mismatch")
        if claim["verdict"]!="supported":raise ValueError("unresolved claim cannot be exported")
        sources=[]
        for e in claim["evidence"]:
            source=get_source(s,project,e["source"])
            if e["quote"].strip() not in source["excerpt"]:raise ValueError("source quote mismatch")
            sources.append({"url":source["url"],"title":source["title"],"accessed":source["accessed"],
                            "evidence_note":("Human-reviewed "+e["relation"]+"; "+claim["note"])[:2000]})
        out.setdefault(str(number),[]).append({"statement":claim["statement"],"sources":sources})
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("source");a.add_argument("project");a.add_argument("json")
    a=sub.add_parser("claim");a.add_argument("project");a.add_argument("number",type=int);a.add_argument("json");a.add_argument("sha256")
    a=sub.add_parser("digest");a.add_argument("project");a.add_argument("number",type=int);a.add_argument("json")
    a=sub.add_parser("export");a.add_argument("project");a.add_argument("ids",nargs="+")
    x=p.parse_args()
    if x.cmd=="digest":result={"sha256":sha({"project":x.project,"number":x.number,"claim":json.loads(Path(x.json).read_text())})}
    else:
        s=ProductionStudio(x.root)
        try:
            if x.cmd=="source":result=register_source(s,x.project,json.loads(Path(x.json).read_text()))
            elif x.cmd=="claim":result=review_claim(s,x.project,x.number,json.loads(Path(x.json).read_text()),x.sha256)
            else:result=export_claims(s,x.project,x.ids)
        finally:s.db.close()
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
