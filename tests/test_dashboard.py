import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from studio.dashboard import DashboardServer

class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.code="fixture-owner-access-code-123456"
        self.server=DashboardServer(Path(self.tmp.name)/"workspace",0,self.code)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.close_server)
        self.cookie=None
        self.script=json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text())
    def close_server(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
    def req(self,path,body=None,headers=None):
        h={}
        if self.cookie:h["Cookie"]=self.cookie
        if body is not None:h.update({"Origin":self.server.origin,"Content-Type":"application/json"})
        h.update(headers or {})
        conn=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=10)
        try:
            conn.request("GET" if body is None else "POST",path,body=None if body is None else json.dumps(body),headers=h)
            r=conn.getresponse();raw=r.read();return r.status,dict(r.getheaders()),raw
        finally:conn.close()
    def login(self):
        status,h,_=self.req("/api/login",{"code":self.code})
        self.assertEqual(status,200);self.cookie=h["Set-Cookie"].split(";")[0]
        self.assertIn("HttpOnly",h["Set-Cookie"]);self.assertIn("SameSite=Strict",h["Set-Cookie"])
    def import_project(self):
        status,_,raw=self.req("/api/import",{"screenplay":self.script,"mode":"drama"})
        self.assertEqual(status,200);return json.loads(raw)["id"]
    def test_loopback_and_public_shell(self):
        self.assertEqual(self.server.server_address[0],"127.0.0.1")
        status,h,body=self.req("/")
        self.assertEqual(status,200);self.assertIn(b"NEXUS GENESIS",body)
        self.assertIn("frame-ancestors 'none'",h["Content-Security-Policy"])
        self.assertEqual(h["Cache-Control"],"no-store")
    def test_manifest_icons_and_offline_boundaries(self):
        status,_,raw=self.req("/manifest.webmanifest")
        self.assertEqual(status,200);m=json.loads(raw);self.assertEqual(m["display"],"standalone")
        for i in m["icons"]:
            status,_,raw=self.req(i["src"]);self.assertEqual(status,200);self.assertTrue(raw.startswith(b"\x89PNG"))
        _,_,raw=self.req("/sw.js")
        self.assertIn(b"SHELL.includes",raw);self.assertNotIn(b"/api/",raw)
        self.assertEqual(self.req("/../production.py")[0],404)
    def test_unauthenticated_data_and_import(self):
        self.assertEqual(self.req("/api/overview")[0],401)
        self.assertEqual(self.req("/api/import",{"screenplay":self.script,"mode":"drama"})[0],401)
        self.assertEqual(self.req("/api/login",{"code":"wrong"})[0],401)
    def test_host_and_origin_restrictions(self):
        self.assertEqual(self.req("/",headers={"Host":"attacker.example"})[0],403)
        self.assertEqual(self.req("/api/login",{"code":self.code},{"Origin":"https://attacker.example"})[0],403)
        self.login()
        self.assertEqual(self.req("/api/import",{"screenplay":self.script,"mode":"drama"},{"Origin":"null"})[0],403)
    def test_owner_project_import_and_handoff(self):
        self.login();p=self.import_project()
        status,h,raw=self.req("/api/overview");self.assertEqual(status,200)
        overview=json.loads(raw);self.assertEqual(overview["projects"][0]["id"],p)
        self.assertEqual(overview["evolve"]["look"],"neutral");self.assertEqual(h["Cache-Control"],"no-store")
        status,_,raw=self.req("/api/project?id="+p);self.assertEqual(status,200)
        d=json.loads(raw);self.assertEqual(len(d["shots"]),2);self.assertTrue(d["structured"])
        self.assertFalse(d["handoff"]["body"]["ready"])
        status,_,raw=self.req("/api/register",{"project":p,"policy":"mixed","aspect":"vertical"})
        self.assertEqual(status,200);self.assertEqual(json.loads(raw)["state"],"blocked")
        status,_,raw=self.req("/api/project?id="+p);self.assertEqual(status,200);self.assertEqual(len(json.loads(raw)["runs"]),1)
    def test_invalid_import_and_unknown_operations(self):
        self.login()
        self.assertEqual(self.req("/api/import",{"screenplay":{},"mode":"drama"})[0],400)
        self.assertEqual(self.req("/api/project?id=../private")[0],400)
        self.assertEqual(self.req("/api/produce",{"id":"anything"})[0],404)
        self.assertEqual(self.req("/api/release",{"id":"anything"})[0],404)
    def test_logout_revokes_session(self):
        self.login();old=self.cookie
        self.assertEqual(self.req("/api/logout",{})[0],200)
        self.cookie=old;self.assertEqual(self.req("/api/overview")[0],401)
        self.login();self.assertNotEqual(self.cookie,old)
if __name__=="__main__":unittest.main()
