"""Bounded owner operations used by the local dashboard.

One in-process worker at a time. Stop all other workspace writers while using it.
No arbitrary shell commands, remote provisioning or automatic final release.
"""
import json
import re
import tempfile
import threading
from pathlib import Path
from .production import ProductionStudio
from . import agents,llm_agents,evolve,draft_workflow,local_llm
from .documentary import sha
from .movie import load_preview,verify_movie
from .providers import Ollama

KEY=re.compile(r"^[0-9a-f]{64}$")
PID=re.compile(r"^[0-9a-f]{32}$")
MEDIA={"visual":{".png":"image",".jpg":"image",".jpeg":"image",".webp":"image",
                 ".mp4":"video",".mov":"video",".mkv":"video",".webm":"video"},
       "narration":{x:"audio" for x in (".wav",".mp3",".flac",".m4a",".ogg")},
       "music":{x:"audio" for x in (".wav",".mp3",".flac",".m4a",".ogg")}}
MAX_UPLOAD=32*1024*1024

def valid_key(x):
    if not isinstance(x,str) or not KEY.fullmatch(x):raise ValueError("invalid run digest")
    return x

def upload(s,project,number,role,ext,stream,size):
    if not isinstance(project,str) or not PID.fullmatch(project) or type(number) is not int:
        raise ValueError("invalid project or shot")
    if role not in MEDIA or ext not in MEDIA[role] or not 0<size<=MAX_UPLOAD:
        raise ValueError("invalid upload")
    if number not in {x["number"] for x in s.screenplay(project)["shots"]}:raise ValueError("unknown shot")
    if role in s.shot_assets(project,number):raise ValueError("occupied media slot; no overwrite")
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/("upload"+ext)
        with path.open("xb") as f:
            remaining=size
            while remaining:
                data=stream.read(min(remaining,1024*1024))
                if not data:raise ValueError("incomplete upload")
                f.write(data);remaining-=len(data)
        aid=s.import_media(path,MEDIA[role][ext])
    with s.db:
        # Plain insert: no overwrite even if a second writer filled the slot.
        s.db.execute("INSERT INTO shot_media VALUES(?,?,?,?)",(project,number,role,aid))
    return {"asset":aid,"sha256":s.asset(aid)["sha256"],"role":role}

class Worker:
    def __init__(self,root):
        self.root=root;self.lock=threading.Lock();self.thread=None;self.info=None
    def busy(self):
        return self.thread is not None and self.thread.is_alive()
    def state(self):
        with self.lock:return dict(self.info) if self.info else None
    def start(self,operation,key,work):
        with self.lock:
            if self.busy():raise ValueError("another operation is running")
            self.info={"operation":operation,"id":key,"state":"running"}
            def target():
                s=None
                try:
                    s=ProductionStudio(self.root);work(s)
                    state="completed"
                except Exception:
                    state="needs_review"
                finally:
                    if s is not None:s.db.close()
                    with self.lock:self.info={"operation":operation,"id":key,"state":state}
            self.thread=threading.Thread(target=target,daemon=False)
            self.thread.start()
        return {"operation":operation,"id":key,"state":"running"}

def start_render(s,worker,key,approved):
    valid_key(key)
    if key!=approved:raise ValueError("render approval mismatch")
    r=agents.current(s,key)
    if r["state"]!="awaiting_approval":raise ValueError("run not awaiting approval")
    if r["body"]["policy"]=="motion":
        from .release_candidate import project_plan
        b=r["body"]
        if not project_plan(s,b["project"],b["policy"],b["aspect"])["body"]["ready_for_preview"]:raise ValueError("reviewed cinematic inputs required")
    return worker.start("render",key,lambda studio:agents.produce(studio,key,approved))

def advice_plan(s,project,model,policy,aspect,feedback):
    return llm_agents.plan(s,Ollama(),project,model,policy,aspect,feedback)

def start_advice(s,worker,record,approved):
    valid_key(approved)
    if not isinstance(record,dict) or set(record)!={"body","sha256"} or record["sha256"]!=approved or sha(record["body"])!=approved:
        raise ValueError("advice approval mismatch")
    llm_agents.current(s,Ollama(),record)
    return worker.start("advice",approved,lambda studio:llm_agents.execute(studio,Ollama(),record,approved))

def media_file(s,key,name):
    valid_key(key)
    if name not in ("movie.mp4","subtitles.srt","credits.md"):raise ValueError("invalid export file")
    r=agents.status(s,key)
    if r["state"] not in ("preview_review","released"):raise ValueError("preview not ready")
    dest=agents.package_path(s,key)
    receipt=verify_movie(s,dest)["receipt"] if r["state"]=="released" else load_preview(s,dest)
    if receipt["project"]!=r["body"]["project"] or receipt["plan_sha256"]!=r["body"]["movie_plan_sha256"] or sha(receipt)!=r["quality"]["body"]["preview_sha256"]:
        raise ValueError("preview receipt mismatch")
    if name not in receipt["files"]:raise ValueError("file unavailable")
    return dest/name

def byte_range(value,length):
    if not value:return 0,length-1,False
    if length<=0 or len(value)>128:raise ValueError("unsatisfiable range")
    m=re.fullmatch(r"bytes=(\d*)-(\d*)",value)
    if not m or not any(m.groups()):raise ValueError("invalid range")
    a,b=m.groups()
    if not a:
        n=int(b)
        if n<=0:raise ValueError("invalid suffix range")
        return max(0,length-n),length-1,True
    start=int(a);end=min(int(b),length-1) if b else length-1
    if start>=length or end<start:raise ValueError("unsatisfiable range")
    return start,end,True

def draft_plan(model,idea,language,shot_count=1,character_count=1):
    return local_llm.plan(Ollama(),model,idea,language,shot_count=shot_count,character_count=character_count)

def start_draft(s,worker,record,approved):
    valid_key(approved)
    if not isinstance(record,dict) or set(record)!={"body","sha256"} or record["sha256"]!=approved or sha(record["body"])!=approved:
        raise ValueError("draft approval mismatch")
    b=record["body"]
    if local_llm.plan(Ollama(),b["identity"]["model"],b["idea"],b["language"],b["seed"],b.get("shot_count",1),b.get("character_count",1))!=record:
        raise ValueError("draft plan changed")
    draft_workflow.tables(s)
    if s.db.execute("SELECT 1 FROM llm_drafts WHERE id=?",(approved,)).fetchone():
        raise ValueError("draft already recorded")
    return worker.start("draft",approved,lambda studio:draft_workflow.generate(studio,Ollama(),record,approved))
