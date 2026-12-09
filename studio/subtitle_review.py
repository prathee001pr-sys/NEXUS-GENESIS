"""Review-gated subtitles from verified local audio and Whisper weights.

Preserves model output and cue timing; corrections require explicit review.
Independent SRT export, not a replacement of the screenplay or movie package.
"""
import argparse,hashlib,json,math,re,tempfile
from pathlib import Path
from .production import ProductionStudio,canonical,digest_file
from .documentary import sha
from .runtime import verify_manifest,model_file
from .native_media import whisper_subtitles,new_output

STAMP=r"(\d{2}):([0-5]\d):([0-5]\d),(\d{3})"
TIMING=re.compile("^"+STAMP+" --> "+STAMP+"$")
def parse_srt(text,duration_ms):
    if not isinstance(text,str) or not 0<len(text)<=2_000_000 or type(duration_ms) is not int or duration_ms<=0:
        raise ValueError("bounded SRT and audio duration required")
    blocks=re.split(r"\n[ \t]*\n",text.replace("\r\n","\n").strip())
    if not 1<=len(blocks)<=2000:raise ValueError("invalid cue count")
    cues=[];last=0
    def ms(x):return (int(x[0])*3600+int(x[1])*60+int(x[2]))*1000+int(x[3])
    for i,block in enumerate(blocks,1):
        lines=block.split("\n")
        if len(lines)<3 or lines[0]!=str(i):raise ValueError("invalid sequential cue number")
        m=TIMING.fullmatch(lines[1])
        if not m:raise ValueError("invalid subtitle timestamp")
        a,b=ms(m.groups()[:4]),ms(m.groups()[4:])
        if not last<=a<b<=duration_ms+100:raise ValueError("overlapping or out-of-bounds cue")
        value=" ".join(x.strip() for x in lines[2:])
        if not value.strip() or len(value)>2000 or any(ord(c)<32 for c in value) or "<" in value or ">" in value:
            raise ValueError("invalid plain subtitle text")
        cues.append({"number":i,"start_ms":a,"end_ms":b,"text":value.strip()});last=b
    return cues

def tables(s):
    s.db.execute("""CREATE TABLE IF NOT EXISTS subtitle_reviews(
        id TEXT PRIMARY KEY,body TEXT NOT NULL,state TEXT NOT NULL,review TEXT)""")

def audio_info(s,asset):
    a=s.asset(asset)
    duration=float(a["metadata"]["format"]["duration"])
    if a["kind"]!="audio" or not math.isfinite(duration) or not 0<duration<=600:
        raise ValueError("audio asset of at most ten minutes required")
    return a,round(duration*1000)

def plan(s,asset,root,manifest,model_sha,weights,language):
    a,duration=audio_info(s,asset)
    b=verify_manifest(root,manifest,model_sha,"whisper")
    if model_file(root,b,weights).suffix!=".pt" or language not in ("hi","en","pa","ur"):
        raise ValueError("local Whisper weights and supported language required")
    body={"asset":asset,"audio_sha256":a["sha256"],"duration_ms":duration,
          "model_manifest_sha256":model_sha,"weights":weights,"language":language}
    return {"body":body,"sha256":sha(body)}

def transcribe(s,root,manifest,record,approved):
    if not isinstance(record,dict) or set(record)!={"body","sha256"} or record["sha256"]!=approved or sha(record["body"])!=approved:
        raise ValueError("transcription approval mismatch")
    b=record["body"]
    args=(s,b["asset"],root,manifest,b["model_manifest_sha256"],b["weights"],b["language"])
    if plan(*args)!=record:raise ValueError("transcription input changed")
    a,_=audio_info(s,b["asset"]);tables(s)
    with s.db:
        if s.db.execute("SELECT 1 FROM subtitle_reviews WHERE id=?",(approved,)).fetchone():
            raise ValueError("request already recorded; inspect before retry")
        s.db.execute("INSERT INTO subtitle_reviews VALUES(?,?,'running',NULL)",(approved,canonical({"plan":record})))
    try:
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"draft.srt"
            whisper_subtitles(a["path"],Path(root)/b["weights"],out,b["language"])
            if out.stat().st_size>2_000_000:raise ValueError("subtitle output too large")
            raw=out.read_bytes().decode("utf-8")
            cues=parse_srt(raw,b["duration_ms"])
            body={"plan":record,"raw_sha256":digest_file(out),"raw":raw,"cues":cues}
        if plan(*args)!=record:raise ValueError("transcription input changed during inference")
        with s.db:
            s.db.execute("UPDATE subtitle_reviews SET body=?,state='pending' WHERE id=? AND state='running'",
                         (canonical({"payload":body,"sha256":sha(body)}),approved))
    except Exception:
        with s.db:s.db.execute("UPDATE subtitle_reviews SET state='needs_review' WHERE id=? AND state='running'",(approved,))
        raise
    return status(s,approved)

def status(s,key):
    tables(s)
    row=s.db.execute("SELECT body,state,review FROM subtitle_reviews WHERE id=?",(key,)).fetchone()
    if not row:raise ValueError("unknown subtitle request")
    data=json.loads(row[0]);state=row[1]
    if state in ("pending","accepted"):
        body=data["payload"]
        if sha(body)!=data["sha256"] or hashlib.sha256(body["raw"].encode("utf-8")).hexdigest()!=body["raw_sha256"] or parse_srt(body["raw"],body["plan"]["body"]["duration_ms"])!=body["cues"]:
            raise ValueError("subtitle evidence integrity mismatch")
        record=body["plan"]
    else:body=None;record=data["plan"]
    b=record["body"]
    if record["sha256"]!=key or sha(b)!=key or audio_info(s,b["asset"])[0]["sha256"]!=b["audio_sha256"]:
        raise ValueError("subtitle source integrity mismatch")
    review=json.loads(row[2]) if row[2] else None
    if state=="accepted" and (not review or sha(review["body"])!=review["sha256"] or review["body"]["request"]!=key or review["body"]["draft_sha256"]!=data["sha256"]):
        raise ValueError("subtitle review integrity mismatch")
    return {"id":key,"state":state,"draft":body,"review":review}

def review_plan(s,key,reviewer,corrections):
    r=status(s,key)
    if r["state"]!="pending":raise ValueError("pending subtitle draft required")
    if not isinstance(reviewer,str) or not reviewer.strip() or len(reviewer)>100:raise ValueError("reviewer required")
    cues=r["draft"]["cues"]
    if not isinstance(corrections,list) or len(corrections)!=len(cues):raise ValueError("review every cue")
    if any(not isinstance(x,str) or not x.strip() or len(x)>2000 or any(ord(c)<32 for c in x) or "<" in x or ">" in x for x in corrections):
        raise ValueError("invalid plain reviewed cue")
    body={"request":key,"draft_sha256":sha(r["draft"]),"reviewer":reviewer.strip(),
          "corrections":[x.strip() for x in corrections],"scope":"human-reviewed text; timing unchanged"}
    return {"body":body,"sha256":sha(body)}

def approve(s,record,approved):
    b=record["body"]
    if record["sha256"]!=approved or review_plan(s,b["request"],b["reviewer"],b["corrections"])!=record:
        raise ValueError("subtitle review approval mismatch")
    with s.db:
        if s.db.execute("UPDATE subtitle_reviews SET state='accepted',review=? WHERE id=? AND state='pending'",
                        (canonical(record),b["request"])).rowcount!=1:raise ValueError("subtitle state conflict")
    return status(s,b["request"])

def export(s,key,output):
    r=status(s,key)
    if r["state"]!="accepted":raise ValueError("reviewed subtitles required")
    def stamp(ms):
        h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);sec,ms=divmod(ms,1000)
        return f"{h:02}:{m:02}:{sec:02},{ms:03}"
    lines=[]
    for cue,text in zip(r["draft"]["cues"],r["review"]["body"]["corrections"],strict=True):
        lines.append(f'{cue["number"]}\n{stamp(cue["start_ms"])} --> {stamp(cue["end_ms"])}\n{text}\n')
    dest=new_output(output,".srt")
    with dest.open("x",encoding="utf-8") as f:f.write("\n".join(lines))
    return {"output_sha256":digest_file(dest),"review_sha256":r["review"]["sha256"],"scope":"separate reviewed SRT"}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("plan");a.add_argument("asset");a.add_argument("model");a.add_argument("manifest");a.add_argument("model_sha");a.add_argument("weights");a.add_argument("--language",default="hi")
    a=sub.add_parser("transcribe");a.add_argument("model");a.add_argument("manifest");a.add_argument("plan_json");a.add_argument("sha256")
    a=sub.add_parser("status");a.add_argument("id")
    a=sub.add_parser("review");a.add_argument("id");a.add_argument("reviewer");a.add_argument("corrections")
    a=sub.add_parser("approve");a.add_argument("review_json");a.add_argument("sha256")
    a=sub.add_parser("export");a.add_argument("id");a.add_argument("output")
    x=p.parse_args();s=ProductionStudio(x.root)
    def read(path):return json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        if x.cmd=="plan":r=plan(s,x.asset,x.model,read(x.manifest),x.model_sha,x.weights,x.language)
        elif x.cmd=="transcribe":r=transcribe(s,x.model,read(x.manifest),read(x.plan_json),x.sha256)
        elif x.cmd=="status":r=status(s,x.id)
        elif x.cmd=="review":r=review_plan(s,x.id,x.reviewer,read(x.corrections))
        elif x.cmd=="approve":r=approve(s,read(x.review_json),x.sha256)
        else:r=export(s,x.id,x.output)
        print(json.dumps(r,ensure_ascii=False,indent=2))
    finally:s.db.close()
if __name__=="__main__":main()
