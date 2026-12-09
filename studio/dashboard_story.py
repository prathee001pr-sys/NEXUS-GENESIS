"""Owner-only story dashboard operations; no arbitrary dispatch."""
from . import story_memory as sm,story_compile as sc
from .providers import Ollama

def recent(s):
    sm.tables(s)
    return [{"id":key,"title":sm.book(s,key)["body"]["title"]} for key, in s.db.execute("SELECT id FROM story_books ORDER BY rowid DESC LIMIT 30")]

def detail(s,key):
    b=sm.book(s,key)
    accepted=sm.history(s,key)
    rows=[sm.chapter(s,k) for k, in s.db.execute("SELECT id FROM story_chapters WHERE book=? AND state!='accepted' ORDER BY rowid DESC LIMIT 30",(key,))]
    return {"book":b,"accepted":accepted,"other":rows}

def start(s,worker,record,key):
    sm.approved(record,key);b=record["body"]
    if sm.plan(s,Ollama(),b["book"],b["identity"]["model"],b["beat"],b["shots"],b["seed"])!=record:raise ValueError("chapter plan stale")
    if s.db.execute("SELECT 1 FROM story_chapters WHERE id=?",(key,)).fetchone():raise ValueError("chapter already recorded")
    return worker.start("chapter",key,lambda studio:sm.generate(studio,Ollama(),record,key))

def post(s,worker,action,b):
    fields={
      "book-plan":{"title","language","characters","premise"},"book-create":{"record","sha256"},
      "chapter-plan":{"book","model","beat","shots"},"chapter-start":{"record","sha256"},
      "chapter-review":{"id","reviewer","continuity"},"chapter-accept":{"record","sha256"},
      "story-compile":{"book","reviewer"},"story-import":{"record","sha256"}}
    if action not in fields or set(b)!=fields[action]:raise ValueError("invalid story request")
    if action=="book-plan":return sm.book_plan(b["title"],b["language"],b["characters"],b["premise"])
    if action=="book-create":return sm.create(s,b["record"],b["sha256"])
    if action=="chapter-plan":return sm.plan(s,Ollama(),b["book"],b["model"],b["beat"],b["shots"])
    if action=="chapter-start":return start(s,worker,b["record"],b["sha256"])
    if action=="chapter-review":return sm.review(s,b["id"],b["reviewer"],b["continuity"])
    if action=="chapter-accept":return sm.accept(s,b["record"],b["sha256"])
    if action=="story-compile":return sc.compile_plan(s,b["book"],b["reviewer"])
    # Browser JSON round trips erase integral-float notation (5.0 becomes 5).
    # Rebuild the exact authoritative plan on the server, require the submitted
    # digest and semantic record to match, and never import client-supplied data.
    supplied=b["record"]
    if not isinstance(supplied,dict) or set(supplied)!={"body","sha256"} or not isinstance(supplied["body"],dict):
        raise ValueError("invalid story import record")
    body=supplied["body"]
    if not isinstance(body.get("book"),str) or not isinstance(body.get("reviewer"),str):
        raise ValueError("invalid story import identity")
    expected=sc.compile_plan(s,body["book"],body["reviewer"])
    if expected!=supplied or expected["sha256"]!=b["sha256"]:
        raise ValueError("compiled story approval mismatch")
    return sc.import_reviewed(s,expected,b["sha256"])
