import http.client
import json
import tempfile
import threading
import io
import time
from PIL import Image
from unittest.mock import patch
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
        if self.server.worker.thread:self.server.worker.thread.join(timeout=60)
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
    def test_owner_cinematic_readiness(self):
        self.assertEqual(self.req("/api/readiness?id="+"0"*32)[0],401)
        self.login();p=self.import_project()
        status,h,raw=self.req("/api/readiness?id="+p)
        self.assertEqual(status,200)
        self.assertEqual(h["Cache-Control"],"no-store")
        report=json.loads(raw)
        self.assertFalse(report["release_authorized"])
        self.assertEqual(len(report["shots"]),2)
        self.assertEqual(self.req("/api/readiness?id=../private")[0],400)
    def test_queue_authenticated_preview_execution(self):
        self.assertEqual(self.req("/api/queue")[0],401)
        p,run=self.ready_run()
        status,_,raw=self.req("/api/queue-plan",{"id":run,"reviewer":"fixture"})
        self.assertEqual(status,200);record=json.loads(raw);key=record["sha256"]
        self.assertEqual(self.req("/api/queue-add",{"record":record,"sha256":"0"*64})[0],400)
        self.assertEqual(self.req("/api/queue-add",{"record":record,"sha256":key})[0],200)
        self.assertEqual(self.req("/api/queue-start",{"id":key,"sha256":"0"*64})[0],400)
        self.assertEqual(self.req("/api/queue-start",{"id":key,"sha256":key})[0],200)
        self.wait_worker()
        result=json.loads(self.req("/api/queue")[2])["items"][0]
        self.assertEqual(result["state"],"completed")
        self.assertEqual(result["run_state"],"preview_review")
        self.assertEqual(self.req("/api/queue-cancel",{"id":key,"sha256":key})[0],400)
    def test_queue_cancel_and_acceptance(self):
        p,run=self.ready_run()
        r=json.loads(self.req("/api/queue-plan",{"id":run,"reviewer":"fixture"})[2]);key=r["sha256"]
        self.assertEqual(self.req("/api/queue-add",{"record":r,"sha256":key})[0],200)
        self.assertEqual(self.req("/api/queue-cancel",{"id":key,"sha256":key})[0],200)
        self.assertEqual(self.req("/api/queue-start",{"id":key,"sha256":key})[0],400)
        result=json.loads(self.req("/api/acceptance?id="+p)[2])
        self.assertTrue(result["timing_ready"]);self.assertFalse(result["release_authorized"])
        self.assertIsNone(result["chapter_coverage"])
        self.assertFalse(json.loads(self.req("/api/evolve-gate")[2])["promotion"])
        self.req("/api/logout",{})
        self.assertEqual(self.req("/api/acceptance?id="+p)[0],401)
        self.assertEqual(self.req("/api/evolve-gate")[0],401)
    def test_owner_engine_acceptance_audit(self):
        self.assertEqual(self.req("/api/engine-audit")[0],401)
        self.login()
        code,h,raw=self.req("/api/engine-audit")
        self.assertEqual(code,200)
        self.assertEqual(h["Cache-Control"],"no-store")
        self.assertFalse(json.loads(raw)["actual_neural_video_verified"])
        self.assertEqual(self.req("/api/engine-audit?path=other")[0],400)
    def test_unified_plan_queue_and_owner_boundary(self):
        self.assertEqual(self.req("/api/unified-plan",{"project":"0"*32,"policy":"mixed","aspect":"square"})[0],401)
        p,run=self.ready_run()
        code,_,raw=self.req("/api/unified-plan",{"project":p,"policy":"mixed","aspect":"square"})
        self.assertEqual(code,200);record=json.loads(raw)
        self.assertTrue(record["body"]["ready_for_preview"])
        b={"record":record,"sha256":record["sha256"],"reviewer":"fixture"}
        self.assertEqual(self.req("/api/unified-queue",{**b,"sha256":"0"*64})[0],400)
        self.assertEqual(self.req("/api/unified-queue",b)[0],200)
        self.assertEqual(self.req("/api/unified-queue",b)[0],400)
    def test_motion_finalization_cannot_use_mixed_endpoint(self):
        self.login()
        from studio import agents
        with patch.object(agents,"status",return_value={"body":{"policy":"motion"}}),patch.object(agents,"release") as release:
            self.assertEqual(self.req("/api/finalize",{"id":"a"*64,"sha256":"b"*64,"reviewer":"fixture"})[0],400)
            release.assert_not_called()
    def test_cinematic_review_http_approval_boundary(self):
        from studio import cinematic_readiness as cr
        self.login()
        record=cr.record({"run":"a"*64,"reviewer":"fixture","reviews":[]})
        with patch.object(cr,"review_plan",return_value=record),patch.object(cr,"release",return_value={"state":"released"}) as release:
            b={"record":record,"sha256":"0"*64}
            self.assertEqual(self.req("/api/cinematic-release",b)[0],400)
            release.assert_not_called()
            self.assertEqual(self.req("/api/cinematic-release",{**b,"sha256":record["sha256"]})[0],200)
            release.assert_called_once()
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
    def raw_upload(self,p,n,role="visual",ext=".png",data=None,headers=None):
        if data is None:
            b=io.BytesIO();Image.new("RGB",(64,64),"blue").save(b,format="PNG");data=b.getvalue()
        h={"Origin":self.server.origin,"Content-Type":"application/octet-stream"}
        if self.cookie:h["Cookie"]=self.cookie
        h.update(headers or {})
        conn=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=10)
        try:
            conn.request("POST",f"/api/upload?project={p}&number={n}&role={role}&ext={ext}",body=data,headers=h)
            r=conn.getresponse();return r.status,json.loads(r.read())
        finally:conn.close()
    def ready_run(self):
        for shot in self.script["shots"]:shot["duration"]=.4;shot["dialogue"]=[]
        self.login();p=self.import_project()
        for n in (1,2):self.assertEqual(self.raw_upload(p,n)[0],200)
        status,_,raw=self.req("/api/register",{"project":p,"policy":"mixed","aspect":"square"})
        self.assertEqual(status,200);r=json.loads(raw);self.assertEqual(r["state"],"awaiting_approval");return p,r["id"]
    def wait_worker(self):
        deadline=time.monotonic()+45
        while time.monotonic()<deadline:
            status,_,raw=self.req("/api/worker");self.assertEqual(status,200)
            w=json.loads(raw)
            if not w["busy"]:return w["worker"]
            time.sleep(.1)
        self.fail("worker did not complete")
    def test_upload_auth_and_origin(self):
        self.assertEqual(self.raw_upload("a"*32,1)[0],401)
        self.login();p=self.import_project()
        self.assertEqual(self.raw_upload(p,1,headers={"Origin":"https://other.example"})[0],403)
        self.assertEqual(self.raw_upload(p,1,ext=".html")[0],400)
        self.assertEqual(self.raw_upload(p,999)[0],400)
    def test_upload_empty_slot_and_no_overwrite(self):
        self.login();p=self.import_project()
        status,asset=self.raw_upload(p,1);self.assertEqual(status,200)
        self.assertEqual(self.raw_upload(p,1)[0],400)
        status,_,raw=self.req("/api/project?id="+p);self.assertEqual(status,200)
        self.assertEqual(json.loads(raw)["media"][0]["roles"]["visual"]["sha256"],asset["sha256"])
    def test_invalid_media_type_and_size(self):
        self.login();p=self.import_project()
        self.assertEqual(self.raw_upload(p,1,role="narration")[0],400)
        self.assertEqual(self.raw_upload(p,1,data=b"not a PNG")[0],400)
        jpeg=io.BytesIO();Image.new("RGB",(32,32),"blue").save(jpeg,format="JPEG")
        self.assertEqual(self.raw_upload(p,1,data=jpeg.getvalue())[0],400)
        self.assertEqual(self.raw_upload(p,1,data=b"")[0],400)
    def test_render_digest_and_blocked_plan(self):
        self.login();p=self.import_project()
        _,_,raw=self.req("/api/register",{"project":p,"policy":"mixed","aspect":"square"})
        key=json.loads(raw)["id"]
        self.assertEqual(self.req("/api/render",{"id":key,"sha256":key})[0],400)
        self.assertEqual(self.req("/api/render",{"id":key,"sha256":"0"*64})[0],400)
        self.assertEqual(self.req("/api/export?id="+key+"&name=movie.mp4")[0],400)
    def test_real_upload_render_stream_release_feedback(self):
        p,key=self.ready_run()
        self.assertEqual(self.req("/api/render",{"id":key,"sha256":key})[0],200)
        self.assertEqual(self.wait_worker()["state"],"completed")
        _,_,raw=self.req("/api/project?id="+p);r=json.loads(raw)["runs"][0]
        self.assertEqual(r["state"],"preview_review")
        url="/api/export?id="+key+"&name=movie.mp4"
        status,h,body=self.req(url,headers={"Range":"bytes=0-31"})
        self.assertEqual(status,206);self.assertEqual(len(body),32);self.assertIn("bytes 0-31/",h["Content-Range"])
        self.assertIn(b"ftyp",body);self.assertEqual(h["Cache-Control"],"no-store")
        self.assertEqual(self.req(url,headers={"Range":"bytes=999999999-"})[0],416)
        self.assertEqual(self.req("/api/finalize",{"id":key,"sha256":"0"*64,"reviewer":"fixture"})[0],400)
        self.assertEqual(self.req("/api/finalize",{"id":key,"sha256":r["quality"]["sha256"],"reviewer":"fixture"})[0],200)
        b={"run":key,"reviewer":"fixture","scores":{"story":50,"visual":50,"audio":50,"continuity":50},"lesson":"Synthetic test only"}
        status,_,raw=self.req("/api/feedback-plan",b);self.assertEqual(status,200)
        self.assertEqual(self.req("/api/feedback-record",{**b,"sha256":json.loads(raw)["sha256"]})[0],200)
        _,_,raw=self.req("/api/feedback");self.assertEqual(len(json.loads(raw)["entries"]),1)
        self.assertEqual(self.req("/api/export?id="+key+"&name=../studio.sqlite3")[0],400)
        self.cookie=None;self.assertEqual(self.req(url)[0],401)
    def test_busy_worker_rejects_write(self):
        self.login()
        entered=threading.Event();leave=threading.Event()
        def work(studio):entered.set();leave.wait(5)
        self.server.worker.start("fixture","a"*64,work)
        try:
            self.assertTrue(entered.wait(3))
            self.assertEqual(self.req("/api/import",{"screenplay":self.script,"mode":"drama"})[0],409)
            self.assertEqual(self.req("/api/worker")[0],200)
        finally:leave.set()
        self.assertEqual(self.wait_worker()["state"],"completed")
    def test_advice_plan_and_approval_boundary(self):
        self.login();p=self.import_project()
        from unittest.mock import Mock
        provider=Mock()
        def request(path,payload=None):
            if path=="/api/tags":return {"models":[{"name":"fixture:1","digest":"a"*64}]}
            if path=="/api/version":return {"version":"fixture"}
            return {"model":"fixture:1","done":True,"done_reason":"stop","eval_count":10,"message":{"role":"assistant","content":'{"task_id":"none","note":"Fixture only"}'}}
        provider.request.side_effect=request
        with patch("studio.dashboard_ops.Ollama",return_value=provider):
            status,_,raw=self.req("/api/advice-plan",{"project":p,"model":"fixture:1","policy":"motion","aspect":"vertical","feedback":[]})
            self.assertEqual(status,200);record=json.loads(raw)
            self.assertEqual(self.req("/api/advice-start",{"record":record,"sha256":"0"*64})[0],400)
            self.assertEqual(self.req("/api/advice-start",{"record":record,"sha256":record["sha256"]})[0],200)
            self.assertEqual(self.wait_worker()["state"],"completed")
        _,_,raw=self.req("/api/project?id="+p)
        self.assertEqual(len(json.loads(raw)["advice"][0]["steps"]),5)
    def draft_provider(self):
        from unittest.mock import Mock
        provider=Mock()
        script={"version":1,"title":"Garden fixture","language":"English","characters":[{"id":"maya","name":"Maya","appearance":"Adult gardener","voice":"Calm"}],"shots":[{"number":1,"duration":5,"characters":["maya"],"location":"Garden","visual":"Maya waters flowers","camera":"Wide shot","lighting":"Daylight","emotion":"Peaceful","dialogue":[]}]}
        def request(path,payload=None):
            if path=="/api/tags":return {"models":[{"name":"fixture:1","digest":"a"*64}]}
            if path=="/api/version":return {"version":"fixture"}
            if path=="/api/chat":return {"model":"fixture:1","done":True,"done_reason":"stop","eval_count":90,"message":{"role":"assistant","content":json.dumps(script)}}
            raise AssertionError(path)
        provider.request.side_effect=request
        return provider
    def test_draft_auth_and_origin(self):
        b={"model":"fixture:1","idea":"Garden","language":"English"}
        self.assertEqual(self.req("/api/drafts")[0],401)
        self.assertEqual(self.req("/api/draft?id="+"a"*64)[0],401)
        for route in ("draft-plan","draft-start","draft-review","draft-import"):
            self.assertEqual(self.req("/api/"+route,b)[0],401)
        self.login()
        self.assertEqual(self.req("/api/draft-plan",b,{"Origin":"https://other.example"})[0],403)
        self.assertEqual(self.req("/api/draft?id=../private")[0],400)
    def test_draft_reviewed_import_and_duplicate(self):
        self.login();provider=self.draft_provider()
        with patch("studio.dashboard_ops.Ollama",return_value=provider):
            code,_,raw=self.req("/api/draft-plan",{"model":"fixture:1","idea":"Garden","language":"English"})
            self.assertEqual(code,200);plan=json.loads(raw);key=plan["sha256"]
            self.assertEqual(self.req("/api/draft-start",{"record":plan,"sha256":"0"*64})[0],400)
            self.assertEqual(self.req("/api/draft-start",{"record":plan,"sha256":key})[0],200)
            self.assertEqual(self.wait_worker()["state"],"completed")
            self.assertEqual(self.req("/api/draft-start",{"record":plan,"sha256":key})[0],400)
        _,_,raw=self.req("/api/draft?id="+key);self.assertEqual(json.loads(raw)["state"],"pending")
        _,_,raw=self.req("/api/overview");self.assertEqual(json.loads(raw)["projects"],[])
        code,_,raw=self.req("/api/draft-review",{"id":key,"reviewer":"fixture"})
        self.assertEqual(code,200);review=json.loads(raw)
        self.assertEqual(self.req("/api/draft-import",{"record":review,"sha256":"0"*64})[0],400)
        code,_,raw=self.req("/api/draft-import",{"record":review,"sha256":review["sha256"]})
        self.assertEqual(code,200);r=json.loads(raw);self.assertEqual(r["state"],"imported")
        self.assertEqual(self.req("/api/draft-import",{"record":review,"sha256":review["sha256"]})[0],400)
        _,_,raw=self.req("/api/drafts");self.assertEqual(json.loads(raw)["drafts"][0]["project"],r["project"])
        _,_,raw=self.req("/api/project?id="+r["project"]);self.assertEqual(json.loads(raw)["title"],"Garden fixture")
        self.req("/api/logout",{});self.assertEqual(self.req("/api/draft?id="+key)[0],401)
    def test_draft_busy_worker_blocks_mutation(self):
        self.login();entered=threading.Event();leave=threading.Event()
        def work(s):entered.set();leave.wait(5)
        self.server.worker.start("fixture","a"*64,work)
        try:
            self.assertTrue(entered.wait(3))
            self.assertEqual(self.req("/api/draft-plan",{"model":"fixture:1","idea":"Garden","language":"English"})[0],409)
            self.assertEqual(self.req("/api/drafts")[0],200)
        finally:leave.set()
        self.assertEqual(self.wait_worker()["state"],"completed")
    def test_linked_draft_scope_http(self):
        self.login();provider=self.draft_provider()
        with patch("studio.dashboard_ops.Ollama",return_value=provider):
            b={"model":"fixture:1","idea":"Linked story","language":"English","shot_count":3}
            status,_,raw=self.req("/api/draft-plan",b);self.assertEqual(status,200)
            self.assertEqual(json.loads(raw)["body"]["shot_count"],3)
            self.assertEqual(self.req("/api/draft-plan",{**b,"shot_count":7})[0],400)
            self.assertEqual(self.req("/api/draft-plan",{**b,"shot_count":True})[0],400)
            status,_,raw=self.req("/api/draft-plan",{**b,"shot_count":6,"character_count":2});self.assertEqual(status,200)
            self.assertEqual(json.loads(raw)["body"]["character_count"],2)
            self.assertEqual(self.req("/api/draft-plan",{**b,"character_count":3})[0],400)
    def test_story_owner_boundaries(self):
        b={"title":"Garden","language":"English","premise":"A gardener finds a seed","characters":[{"id":"maya","name":"Maya","appearance":"Adult gardener","voice":"Calm"}]}
        self.assertEqual(self.req("/api/stories")[0],401)
        self.assertEqual(self.req("/api/book-plan",b)[0],401)
        self.assertEqual(self.req("/api/advice-evaluation")[0],401)
        self.login()
        self.assertEqual(self.req("/api/book-plan",b,{"Origin":"https://other.example"})[0],403)
        self.assertEqual(self.req("/api/story?id=../secret")[0],400)
        self.assertEqual(json.loads(self.req("/api/advice-evaluation")[2])["cases"],0)
    def test_story_http_chapter_to_project(self):
        self.login();provider=self.draft_provider()
        b={"title":"Garden","language":"English","premise":"A gardener finds a seed","characters":[{"id":"maya","name":"Maya","appearance":"Adult gardener","voice":"Calm"}]}
        def post(route,body):
            code,_,raw=self.req("/api/"+route,body);self.assertEqual(code,200,raw);return json.loads(raw)
        def approve(route,record):return post(route,{"record":record,"sha256":record["sha256"]})
        bible=post("book-plan",b);key=approve("book-create",bible)["sha256"]
        with patch("studio.dashboard_story.Ollama",return_value=provider):
            p=post("chapter-plan",{"book":key,"model":"fixture:1","beat":"Water flowers","shots":1})
            self.assertEqual(self.req("/api/chapter-start",{"record":p,"sha256":"0"*64})[0],400)
            approve("chapter-start",p);self.assertEqual(self.wait_worker()["state"],"completed")
        d=json.loads(self.req("/api/story?id="+key)[2]);self.assertEqual(d["other"][0]["state"],"pending")
        r=post("chapter-review",{"id":p["sha256"],"reviewer":"fixture","continuity":"Flowers watered"})
        approve("chapter-accept",r)
        compiled=post("story-compile",{"book":key,"reviewer":"fixture"})
        result=approve("story-import",compiled)
        self.assertEqual(json.loads(self.req("/api/project?id="+result["project"])[2])["title"],"Garden")
        self.assertEqual(self.req("/api/story-import",{"record":compiled,"sha256":compiled["sha256"]})[0],400)
    def test_interrupted_preview_review_recovery(self):
        from studio.production import ProductionStudio,digest_file
        from studio.agents import package_path
        p,key=self.ready_run()
        self.assertEqual(self.req("/api/render",{"id":key,"sha256":key})[0],200)
        self.assertEqual(self.wait_worker()["state"],"completed")
        s=ProductionStudio(self.server.root)
        try:
            movie=package_path(s,key)/"movie.mp4";before=digest_file(movie)
            with s.db:s.db.execute("UPDATE agent_runs SET state='needs_review',quality=NULL WHERE id=?",(key,))
        finally:s.db.close()
        code,_,raw=self.req("/api/recovery-plan",{"id":key,"reviewer":"fixture"});self.assertEqual(code,200)
        record=json.loads(raw)
        self.assertEqual(self.req("/api/recovery-accept",{"record":record,"sha256":"0"*64})[0],400)
        code,_,raw=self.req("/api/recovery-accept",{"record":record,"sha256":record["sha256"]})
        self.assertEqual(code,200);self.assertEqual(json.loads(raw)["state"],"preview_review")
        self.assertEqual(digest_file(movie),before)
        self.assertEqual(self.req("/api/recovery-accept",{"record":record,"sha256":record["sha256"]})[0],400)
    def test_missing_preview_not_recovered(self):
        p,key=self.ready_run()
        from studio.production import ProductionStudio
        s=ProductionStudio(self.server.root)
        try:
            with s.db:s.db.execute("UPDATE agent_runs SET state='needs_review' WHERE id=?",(key,))
        finally:s.db.close()
        self.assertEqual(self.req("/api/recovery-plan",{"id":key,"reviewer":"fixture"})[0],400)
if __name__=="__main__":unittest.main()
