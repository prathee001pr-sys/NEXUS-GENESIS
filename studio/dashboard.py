"""Loopback-only owner dashboard. No public hosting or arbitrary engine execution."""
import argparse
import hmac
import io
import json
import re
import secrets
from http.cookies import SimpleCookie
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from PIL import Image, ImageDraw

from .production import ProductionStudio
from .agents import register, report, status as agent_status, tables as agent_tables
from .evolve import profile, memory
from .engine_control import inventory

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
            runs.append({"id":key,"state":item["state"]})
            if len(runs)>=20:break
    structured=s.db.execute("SELECT 1 FROM screenplays WHERE project=?",(p,)).fetchone()
    return {"id":p,"title":plan["title"],"mode":plan["mode"],
            "shots":[{"number":x["number"],"duration":x["duration"]} for x in plan["scenes"]],
            "characters":len(plan["characters"]),"structured":bool(structured),"runs":runs,
            "quality":s.quality(p),"handoff":report(s,p,"mixed","vertical") if structured else None}

class DashboardServer(HTTPServer):
    def __init__(self,root,port=8765,access_code=None):
        self.root=Path(root).resolve()
        self.access_code=access_code or secrets.token_urlsafe(24)
        if not isinstance(self.access_code,str) or len(self.access_code)<24:raise ValueError("strong access code required")
        self.session=secrets.token_urlsafe(32)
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
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; worker-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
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
        if u.path not in ("/api/overview","/api/project"):
            self.json(404,{"error":"not found"});return
        if not self.require_auth():return
        s=ProductionStudio(self.server.root)
        try:
            if u.path=="/api/overview" and not u.query:
                result={"projects":projects(s),"engines":inventory(),"evolve":profile(s),"memory_count_recent":len(memory(s)["entries"])}
            elif u.path=="/api/project":
                q=parse_qs(u.query,strict_parsing=True)
                if set(q)!={"id"} or len(q["id"])!=1:raise ValueError("project ID required")
                result=project_detail(s,q["id"][0])
            else:raise ValueError("invalid query")
            self.json(200,result)
        except (ValueError,KeyError,TypeError,OSError):
            self.json(400,{"error":"invalid request or workspace integrity issue; inspect local CLI"})
        finally:s.db.close()
    def do_POST(self):
        if not self.valid_host():return
        if self.headers.get("Origin")!=self.server.origin:
            self.json(403,{"error":"same-origin request required"});return
        if self.path not in ("/api/login","/api/logout","/api/import","/api/register"):
            self.json(404,{"error":"not found"});return
        if self.path!="/api/login" and not self.require_auth():return
        try:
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
                else:
                    if set(b)!={"project","policy","aspect"} or not isinstance(b["project"],str) or not ID.fullmatch(b["project"]):raise ValueError("invalid registration")
                    result=register(s,b["project"],b["policy"],b["aspect"])
                self.json(200,result)
            finally:s.db.close()
        except (ValueError,KeyError,TypeError,OSError,OverflowError):
            self.json(400,{"error":"invalid input or workspace integrity issue; inspect local CLI"})

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace");p.add_argument("--port",type=int,default=8765)
    x=p.parse_args();server=DashboardServer(x.root,x.port)
    print("GENESIS local dashboard: "+server.origin,flush=True)
    print("Owner access code (private; changes on restart): "+server.access_code,flush=True)
    print("Loopback only. Do not publicly expose this server.",flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=="__main__":main()
