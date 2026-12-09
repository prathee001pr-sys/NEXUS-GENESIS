"""Loopback-only owner dashboard. No public hosting or arbitrary engine execution."""
import argparse
import hmac
import io
import json
import re
import secrets
import sqlite3
import subprocess
from http.cookies import SimpleCookie
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from PIL import Image, ImageDraw

from .production import ProductionStudio
from .agents import register, report, status as agent_status, tables as agent_tables
from .evolve import profile, memory
from .engine_control import inventory
from . import dashboard_ops as ops, agents, llm_agents, evolve, draft_workflow, dashboard_story, advice_evaluation, preview_recovery, production_upgrade, dashboard_queue, operational_acceptance, engine_acceptance, release_candidate, cinematic_readiness

STATIC=Path(__file__).with_name("web")
MAX_BODY=2*1024*1024
ID=re.compile(r"^[0-9a-f]{32}$")

def icon(size):
    im=Image.new("RGB",(size,size),"#172033");d=ImageDraw.Draw(im)
    # Simple original geometric G, generous safe area for maskable icons.
    d.arc((size*.24,size*.24,size*.76,size*.76),35,325,fill="#61d6c6",width=max(2,size//12))
    d.line((size*.5,size*.5,size*.76,size*.5,size*.76,size*.64),fill="#61d6c6",width=max(2,size//12))
    b=io.BytesIO();im.save(b,format="PNG");return b.getvalue()

def projects(s):
    rows=s.db.execute("SELECT p.id,p.title,p.mode,COUNT(sc.number) FROM projects p LEFT JOIN scenes sc ON p.id=sc.project GROUP BY p.id,p.title,p.mode ORDER BY p.rowid DESC LIMIT 200")
    return [{"id":p,"title":t,"mode":m,"shots":n} for p,t,m,n in rows]

def project_detail(s,p):
    if not isinstance(p,str) or not ID.fullmatch(p):raise ValueError("invalid project identifier")
    plan=s.plan(p);agent_tables(s)
    runs=[]
    for key,raw in s.db.execute("SELECT id,report FROM agent_runs ORDER BY rowid DESC"):
        if json.loads(raw).get("project")==p:
            item=agent_status(s,key)
            runs.append({"id":key,"state":item["state"],"quality":item["quality"],"policy":item["body"]["policy"],"aspect":item["body"]["aspect"]})
            if len(runs)>=20:break
    llm_agents.tables(s)
    advice=[]
    for key,raw in s.db.execute("SELECT id,plan FROM llm_advice_runs ORDER BY rowid DESC"):
        if json.loads(raw).get("project")==p:
            item=llm_agents.status(s,key);advice.append({"id":key,"state":item["state"],"steps":item["steps"]})
            if len(advice)>=10:break
    structured=s.db.execute("SELECT 1 FROM screenplays WHERE project=?",(p,)).fetchone()
    dialogue={x["number"]:bool(x["dialogue"]) for x in s.screenplay(p)["shots"]} if structured else {}
    return {"id":p,"title":plan["title"],"mode":plan["mode"],
            "shots":[{"number":x["number"],"duration":x["duration"],"dialogue":dialogue.get(x["number"],False)} for x in plan["scenes"]],
            "characters":len(plan["characters"]),"structured":bool(structured),"runs":runs,"advice":advice,
            "media":[{"number":x["number"],"roles":{k:{"kind":v["kind"],"sha256":v["sha256"]} for k,v in s.shot_assets(p,x["number"]).items()}} for x in plan["scenes"]],
            "quality":s.quality(p),"handoff":report(s,p,"mixed","vertical") if structured else None}

class DashboardServer(HTTPServer):
    def __init__(self,root,port=8765,access_code=None):
        self.root=Path(root).resolve()
        self.access_code=access_code or secrets.token_urlsafe(24)
        if not isinstance(self.access_code,str) or len(self.access_code)<24:raise ValueError("strong access code required")
        self.session=secrets.token_urlsafe(32)
        self.worker=ops.Worker(self.root)
        super().__init__(("127.0.0.1",port),Handler)
        self.host="127.0.0.1:"+str(self.server_port)
        self.origin="http://"+self.host

class Handler(BaseHTTPRequestHandler):
    server_version="GENESIS"
    sys_version=""
    def setup(self):
        super().setup();self.connection.settimeout(15)
    def log_message(self,*args):pass
    def send(self,status,data,mime="application/json; charset=utf-8",cookie=None):
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; media-src 'self'; connect-src 'self'; worker-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        if cookie:self.send_header("Set-Cookie",cookie)
        self.end_headers()
        self.wfile.write(data)
    def json(self,status,value,cookie=None):
        self.send(status,json.dumps(value,ensure_ascii=False,allow_nan=False).encode(),cookie=cookie)
    def valid_host(self):
        if self.headers.get("Host")!=self.server.host:
            self.json(403,{"error":"invalid host"});return False
        return True
    def authenticated(self):
        try:
            c=SimpleCookie(self.headers.get("Cookie",""))
            token=c.get("genesis_session")
            return token is not None and hmac.compare_digest(token.value.encode(),self.server.session.encode())
        except Exception:return False
    def require_auth(self):
        if not self.authenticated():
            self.json(401,{"error":"owner login required"});return False
        return True
    def body(self):
        if self.headers.get("Transfer-Encoding") or self.headers.get("Content-Type","").split(";")[0]!="application/json":raise ValueError("JSON body required")
        size=int(self.headers.get("Content-Length","0"))
        if not 0<size<=MAX_BODY:raise ValueError("invalid request size")
        data=self.rfile.read(size)
        if len(data)!=size:raise ValueError("incomplete body")
        def pairs(items):
            out={}
            for k,v in items:
                if k in out:raise ValueError("duplicate JSON field")
                out[k]=v
            return out
        value=json.loads(data,object_pairs_hook=pairs,parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite JSON")))
        if not isinstance(value,dict):raise ValueError("JSON object required")
        return value
    def do_GET(self):
        if not self.valid_host():return
        u=urlsplit(self.path)
        assets={"/":("index.html","text/html; charset=utf-8"),"/app.js":("app.js","text/javascript; charset=utf-8"),
                "/app.css":("app.css","text/css; charset=utf-8"),"/sw.js":("sw.js","text/javascript; charset=utf-8"),
                "/manifest.webmanifest":("manifest.webmanifest","application/manifest+json")}
        if u.path in assets and not u.query:
            name,mime=assets[u.path];self.send(200,(STATIC/name).read_bytes(),mime);return
        if u.path in ("/icon-192.png","/icon-512.png") and not u.query:
            self.send(200,icon(192 if u.path=="/icon-192.png" else 512),"image/png");return
        if u.path not in ("/api/overview","/api/project","/api/worker","/api/export","/api/feedback","/api/drafts","/api/draft","/api/stories","/api/story","/api/advice-evaluation","/api/readiness","/api/queue","/api/acceptance","/api/evolve-gate","/api/engine-audit"):
            self.json(404,{"error":"not found"});return
        if not self.require_auth():return
        if u.path=="/api/worker" and not u.query:
            self.json(200,{"worker":self.server.worker.state(),"busy":self.server.worker.busy()});return
        s=ProductionStudio(self.server.root)
        try:
            if u.path=="/api/export":
                q=parse_qs(u.query,strict_parsing=True)
                if set(q)!={"id","name"} or any(len(x)!=1 for x in q.values()):raise ValueError("invalid export request")
                path=ops.media_file(s,q["id"][0],q["name"][0])
                self.stream_file(path);return
            elif u.path=="/api/stories" and not u.query:
                result={"stories":dashboard_story.recent(s)}
            elif u.path=="/api/story":
                q=parse_qs(u.query,strict_parsing=True)
                if set(q)!={"id"} or len(q["id"])!=1:raise ValueError("story ID required")
                result=dashboard_story.detail(s,ops.valid_key(q["id"][0]))
            elif u.path=="/api/queue" and not u.query:
                result=dashboard_queue.list_preview(s)
            elif u.path=="/api/engine-audit" and not u.query:
                result=engine_acceptance.audit(s)
            elif u.path=="/api/evolve-gate" and not u.query:
                result=operational_acceptance.evolve_gate(s)
            elif u.path=="/api/acceptance":
                q=parse_qs(u.query,strict_parsing=True)
                if set(q)!={"id"} or len(q["id"])!=1 or not ID.fullmatch(q["id"][0]):raise ValueError("project ID required")
                result=dashboard_queue.acceptance(s,q["id"][0])
            elif u.path=="/api/readiness":
                q=parse_qs(u.query,strict_parsing=True)
                if set(q)!={"id"} or len(q["id"])!=1 or not ID.fullmatch(q["id"][0]):raise ValueError("project ID required")
                result=production_upgrade.project_readiness(s,q["id"][0])
            elif u.path=="/api/advice-evaluation" and not u.query:
                result=advice_evaluation.summary(s)
            elif u.path=="/api/drafts" and not u.query:
                result={"drafts":draft_workflow.recent(s)}
            elif u.path=="/api/draft":
                q=parse_qs(u.query,strict_parsing=True)
                if set(q)!={"id"} or len(q["id"])!=1:raise ValueError("draft ID required")
                result=draft_workflow.status(s,ops.valid_key(q["id"][0]))
            elif u.path=="/api/feedback" and not u.query:
                result=memory(s)
            elif u.path=="/api/overview" and not u.query:
                result={"projects":projects(s),"engines":inventory(),"evolve":profile(s),"memory_count_recent":len(memory(s)["entries"])}
            elif u.path=="/api/project":
                q=parse_qs(u.query,strict_parsing=True)
                if set(q)!={"id"} or len(q["id"])!=1:raise ValueError("project ID required")
                result=project_detail(s,q["id"][0])
            else:raise ValueError("invalid query")
            self.json(200,result)
        except (ValueError,KeyError,TypeError,OSError,sqlite3.Error,RuntimeError,subprocess.SubprocessError):
            self.json(400,{"error":"invalid request or workspace integrity issue; inspect local CLI"})
        finally:s.db.close()
    def stream_file(self,path):
        length=path.stat().st_size
        try:start,end,partial=ops.byte_range(self.headers.get("Range"),length)
        except ValueError:
            self.send_response(416);self.send_header("Content-Range",f"bytes */{length}");self.send_header("Content-Length","0");self.send_header("Cache-Control","no-store");self.end_headers();return
        mime="video/mp4" if path.name=="movie.mp4" else "text/plain; charset=utf-8"
        self.send_response(206 if partial else 200)
        self.send_header("Content-Type",mime)
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Length",str(end-start+1))
        self.send_header("Accept-Ranges","bytes")
        self.send_header("Content-Disposition",'inline; filename="'+path.name+'"')
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'none'; frame-ancestors 'none'; sandbox")
        if partial:self.send_header("Content-Range",f"bytes {start}-{end}/{length}")
        self.end_headers()
        try:
            with path.open("rb") as f:
                f.seek(start);left=end-start+1
                while left:
                    data=f.read(min(left,1024*1024))
                    if not data:break
                    self.wfile.write(data);left-=len(data)
        except (BrokenPipeError,ConnectionResetError):pass
    def do_POST(self):
        if not self.valid_host():return
        if self.headers.get("Origin")!=self.server.origin:
            self.json(403,{"error":"same-origin request required"});return
        u=urlsplit(self.path);action=u.path
        if action not in ("/api/login","/api/logout","/api/import","/api/register","/api/upload","/api/render","/api/finalize","/api/advice-plan","/api/advice-start","/api/feedback-plan","/api/feedback-record","/api/draft-plan","/api/draft-start","/api/draft-review","/api/draft-import","/api/book-plan","/api/book-create","/api/chapter-plan","/api/chapter-start","/api/chapter-review","/api/chapter-accept","/api/story-compile","/api/story-import","/api/recovery-plan","/api/recovery-accept","/api/queue-plan","/api/queue-add","/api/queue-start","/api/queue-cancel","/api/queue-recover-plan","/api/queue-recover","/api/unified-plan","/api/unified-queue","/api/cinematic-review","/api/cinematic-release") or (u.query and action!="/api/upload"):
            self.json(404,{"error":"not found"});return
        if action!="/api/login" and not self.require_auth():return
        if action not in ("/api/login","/api/logout") and self.server.worker.busy():
            self.json(409,{"error":"operation running; wait for completion"});return
        try:
            if action=="/api/upload":
                if self.headers.get("Transfer-Encoding") or self.headers.get("Content-Type")!="application/octet-stream":raise ValueError("raw upload required")
                q=parse_qs(u.query,strict_parsing=True)
                if set(q)!={"project","number","role","ext"} or any(len(x)!=1 for x in q.values()):raise ValueError("invalid upload query")
                s=ProductionStudio(self.server.root)
                try:result=ops.upload(s,q["project"][0],int(q["number"][0]),q["role"][0],q["ext"][0],self.rfile,int(self.headers.get("Content-Length","0")))
                finally:s.db.close()
                self.json(200,result);return
            b=self.body()
            if self.path=="/api/login":
                code=b.get("code")
                if set(b)!={"code"} or not isinstance(code,str) or not hmac.compare_digest(code.encode(),self.server.access_code.encode()):
                    self.json(401,{"error":"invalid access code"});return
                self.json(200,{"ok":True},cookie="genesis_session="+self.server.session+"; Path=/; HttpOnly; SameSite=Strict")
                return
            if self.path=="/api/logout":
                if b:raise ValueError("empty object required")
                self.server.session=secrets.token_urlsafe(32)
                self.json(200,{"ok":True},cookie="genesis_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict");return
            s=ProductionStudio(self.server.root)
            try:
                if self.path=="/api/import":
                    if set(b)!={"screenplay","mode"}:raise ValueError("invalid import")
                    result={"id":s.import_screenplay(b["screenplay"],b["mode"])}
                elif action in ("/api/book-plan","/api/book-create","/api/chapter-plan","/api/chapter-start","/api/chapter-review","/api/chapter-accept","/api/story-compile","/api/story-import"):
                    result=dashboard_story.post(s,self.server.worker,action[5:],b)
                elif action in ("/api/queue-plan","/api/queue-add","/api/queue-start","/api/queue-cancel","/api/queue-recover-plan","/api/queue-recover"):
                    result=dashboard_queue.post(s,self.server.worker,action[5:],b)
                elif action=="/api/unified-plan":
                    if set(b)!={"project","policy","aspect"} or not ID.fullmatch(b["project"]):raise ValueError("invalid unified plan")
                    result=release_candidate.project_plan(s,b["project"],b["policy"],b["aspect"])
                elif action=="/api/unified-queue":
                    if set(b)!={"record","sha256","reviewer"}:raise ValueError("invalid unified approval")
                    supplied=b["record"];p=supplied["body"]
                    expected=release_candidate.project_plan(s,p["project"],p["policy"],p["aspect"])
                    if supplied!=expected or expected["sha256"]!=ops.valid_key(b["sha256"]):raise ValueError("unified plan changed")
                    result=release_candidate.register_preview(s,expected,b["sha256"],b["reviewer"])
                elif action=="/api/cinematic-review":
                    if set(b)!={"id","reviewer","reviews"}:raise ValueError("invalid cinematic review")
                    result=cinematic_readiness.review_plan(s,ops.valid_key(b["id"]),b["reviewer"],b["reviews"])
                elif action=="/api/cinematic-release":
                    if set(b)!={"record","sha256"}:raise ValueError("invalid cinematic approval")
                    supplied=b["record"];p=supplied["body"]
                    expected=cinematic_readiness.review_plan(s,ops.valid_key(p["run"]),p["reviewer"],p["reviews"])
                    if supplied!=expected or expected["sha256"]!=ops.valid_key(b["sha256"]):raise ValueError("cinematic plan changed")
                    result=cinematic_readiness.release(s,expected,b["sha256"])
                elif action=="/api/draft-plan":
                    if not {"model","idea","language"}<=set(b) or set(b)-{"model","idea","language","shot_count","character_count"}:raise ValueError("invalid draft plan")
                    result=ops.draft_plan(b["model"],b["idea"],b["language"],b.get("shot_count",1),b.get("character_count",1))
                elif action=="/api/draft-start":
                    if set(b)!={"record","sha256"}:raise ValueError("invalid draft approval")
                    result=ops.start_draft(s,self.server.worker,b["record"],b["sha256"])
                elif action=="/api/draft-review":
                    if set(b)!={"id","reviewer"}:raise ValueError("invalid draft review")
                    result=draft_workflow.review_plan(s,ops.valid_key(b["id"]),b["reviewer"])
                elif action=="/api/draft-import":
                    if set(b)!={"record","sha256"}:raise ValueError("invalid import approval")
                    result=draft_workflow.import_reviewed(s,b["record"],ops.valid_key(b["sha256"]))
                elif action=="/api/recovery-plan":
                    if set(b)!={"id","reviewer"}:raise ValueError("invalid recovery plan")
                    result=preview_recovery.plan(s,ops.valid_key(b["id"]),b["reviewer"])
                elif action=="/api/recovery-accept":
                    if set(b)!={"record","sha256"}:raise ValueError("invalid recovery approval")
                    result=preview_recovery.recover(s,b["record"],ops.valid_key(b["sha256"]))
                elif action=="/api/render":
                    if set(b)!={"id","sha256"}:raise ValueError("invalid render approval")
                    result=ops.start_render(s,self.server.worker,b["id"],b["sha256"])
                elif action=="/api/finalize":
                    if set(b)!={"id","sha256","reviewer"}:raise ValueError("invalid final review")
                    key=ops.valid_key(b["id"])
                    if agents.status(s,key)["body"]["policy"]=="motion":raise ValueError("strict cinematic review required")
                    result=agents.release(s,key,b["sha256"],b["reviewer"])
                elif action=="/api/advice-plan":
                    if set(b)!={"project","model","policy","aspect","feedback"} or not ID.fullmatch(b["project"]):raise ValueError("invalid advice plan")
                    result=ops.advice_plan(s,b["project"],b["model"],b["policy"],b["aspect"],b["feedback"])
                elif action=="/api/advice-start":
                    if set(b)!={"record","sha256"}:raise ValueError("invalid advice approval")
                    result=ops.start_advice(s,self.server.worker,b["record"],b["sha256"])
                elif action in ("/api/feedback-plan","/api/feedback-record"):
                    required={"run","reviewer","scores","lesson"}
                    if action=="/api/feedback-record":required.add("sha256")
                    if set(b)!=required:raise ValueError("invalid feedback")
                    args=(s,ops.valid_key(b["run"]),b["reviewer"],b["scores"],b["lesson"])
                    result=evolve.feedback_plan(*args) if action=="/api/feedback-plan" else evolve.feedback(*args,b["sha256"])
                else:
                    if set(b)!={"project","policy","aspect"} or not isinstance(b["project"],str) or not ID.fullmatch(b["project"]):raise ValueError("invalid registration")
                    result=register(s,b["project"],b["policy"],b["aspect"])
                self.json(200,result)
            finally:s.db.close()
        except (ValueError,KeyError,TypeError,OSError,OverflowError,sqlite3.Error,RuntimeError,subprocess.SubprocessError):
            self.json(400,{"error":"invalid input or workspace integrity issue; inspect local CLI"})

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace");p.add_argument("--port",type=int,default=8765)
    x=p.parse_args()
    from .deployment import dashboard_lock
    with dashboard_lock(x.root) as root:
        server=DashboardServer(root,x.port)
        print("GENESIS local dashboard: "+server.origin,flush=True)
        print("Owner access code (private; changes on restart): "+server.access_code,flush=True)
        print("Loopback only. Do not publicly expose this server.",flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
        finally:
            server.server_close()
            if server.worker.thread:server.worker.thread.join()

if __name__=="__main__":main()
