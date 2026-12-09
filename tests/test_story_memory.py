import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from studio.production import ProductionStudio
from studio import story_memory as sm,story_compile as sc
from studio.backup import backup,restore

class StoryMemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.s=ProductionStudio(self.root/"workspace");self.addCleanup(self.s.db.close)
        self.cast=[{"id":"maya","name":"Maya","appearance":"Adult gardener in blue coat","voice":"Calm"}]
        p=sm.book_plan("Garden story","English",self.cast,"A gardener tends a seed")
        self.key=sm.create(self.s,p,p["sha256"])["sha256"]
        self.provider=Mock();self.provider.request.side_effect=self.request
        self.contexts=[];self.result=None;self.digest="a"*64
    def request(self,path,payload=None):
        if path=="/api/tags":return {"models":[{"name":"fixture:1","digest":self.digest}]}
        if path=="/api/version":return {"version":"fixture"}
        if path=="/api/chat":
            self.contexts.append(json.loads(payload["messages"][1]["content"]))
            return {"model":"fixture:1","done":True,"done_reason":"stop","eval_count":100,"message":{"role":"assistant","content":json.dumps(self.result)}}
        raise AssertionError(path)
    def draft(self,beat):
        return {"version":1,"title":"Chapter","language":"English","characters":copy.deepcopy(self.cast),
                "shots":[{"number":i,"duration":5,"characters":["maya"],"location":"Garden","visual":f"{beat} action {i}","camera":"Wide shot","lighting":"Daylight","emotion":"Calm","dialogue":[]} for i in (1,2)]}
    def pending(self,beat):
        self.result=self.draft(beat);p=sm.plan(self.s,self.provider,self.key,"fixture:1",beat,2)
        return sm.generate(self.s,self.provider,p,p["sha256"])
    def accept(self,beat,note):
        r=self.pending(beat);review=sm.review(self.s,r["id"],"fixture",note)
        return sm.accept(self.s,review,review["sha256"])
    def test_chapter_memory_and_fixed_cast(self):
        a=self.accept("Plant seed","Seed planted, blue coat unchanged")
        b=self.pending("Water seed")
        self.assertEqual(b["plan"]["body"]["previous"],a["id"])
        self.assertEqual(self.contexts[-1]["prior_approved_notes"],[{"ordinal":1,"note":"Seed planted, blue coat unchanged"}])
        self.assertEqual(self.contexts[-1]["previous_shots"],a["result"]["body"]["draft"]["shots"])
        self.assertEqual(self.contexts[-1]["story"]["characters"],self.cast)
        self.assertEqual(len(sm.history(self.s,self.key)),1)
    def test_changed_cast_rejected_and_failure_recorded(self):
        p=sm.plan(self.s,self.provider,self.key,"fixture:1","Plant",2)
        self.result=self.draft("Plant");self.result["characters"][0]["appearance"]="Different coat"
        with self.assertRaisesRegex(ValueError,"cast"):sm.generate(self.s,self.provider,p,p["sha256"])
        self.assertEqual(sm.chapter(self.s,p["sha256"])["state"],"needs_review")
        self.assertEqual(sm.history(self.s,self.key),[])
    def test_stale_competing_chapter_review(self):
        a=self.pending("Plant");b=self.pending("Water")
        r=sm.review(self.s,a["id"],"fixture","Planted")
        other=sm.review(self.s,b["id"],"fixture","Watered")
        sm.accept(self.s,r,r["sha256"])
        with self.assertRaisesRegex(ValueError,"no longer extends"):sm.accept(self.s,other,other["sha256"])
        self.assertEqual(len(sm.history(self.s,self.key)),1)
    def test_approval_and_duplicate_generation(self):
        p=sm.plan(self.s,self.provider,self.key,"fixture:1","Plant",2);self.result=self.draft("Plant")
        with self.assertRaisesRegex(ValueError,"approval digest"):sm.generate(self.s,self.provider,p,"0"*64)
        self.assertEqual(self.contexts,[])
        sm.generate(self.s,self.provider,p,p["sha256"])
        with self.assertRaisesRegex(ValueError,"already recorded"):sm.generate(self.s,self.provider,p,p["sha256"])
    def test_compile_atomic_import_and_restore(self):
        self.accept("Plant","Seed planted")
        self.accept("Water","Seed watered")
        p=sc.compile_plan(self.s,self.key,"fixture")
        self.assertEqual(p["body"]["seconds"],20)
        self.assertEqual([x["number"] for x in p["body"]["draft"]["shots"]],[1,2,3,4])
        r=sc.import_reviewed(self.s,p,p["sha256"])
        self.assertEqual(len(self.s.screenplay(r["project"])["shots"]),4)
        other=sc.compile_plan(self.s,self.key,"another reviewer")
        with self.assertRaisesRegex(ValueError,"already imported"):sc.import_reviewed(self.s,other,other["sha256"])
        self.accept("Sprout","New leaf")
        self.assertEqual(sc.status(self.s,r["id"]),r)
        b=backup(self.s.root,self.root/"backup");restore(self.root/"backup",self.root/"restored",b["sha256"])
        restored=ProductionStudio(self.root/"restored")
        try:self.assertEqual(sc.status(restored,r["id"]),r)
        finally:restored.db.close()
    def test_compile_stale_plan(self):
        self.accept("Plant","Seed planted");p=sc.compile_plan(self.s,self.key,"fixture")
        self.accept("Water","Seed watered")
        with self.assertRaisesRegex(ValueError,"compiled story changed"):sc.import_reviewed(self.s,p,p["sha256"])
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM projects").fetchone()[0],0)
    def test_compile_rollback(self):
        self.accept("Plant","Seed planted");p=sc.compile_plan(self.s,self.key,"fixture")
        original=self.s._insert_screenplay
        def fail(*args):
            original(*args);raise RuntimeError("fixture")
        with patch.object(self.s,"_insert_screenplay",side_effect=fail):
            with self.assertRaises(RuntimeError):sc.import_reviewed(self.s,p,p["sha256"])
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM projects").fetchone()[0],0)
    def test_changed_review_detected(self):
        r=self.accept("Plant","Seed planted")
        with self.s.db:self.s.db.execute("UPDATE story_chapters SET review=replace(review,'Seed planted','Changed') WHERE id=?",(r["id"],))
        with self.assertRaisesRegex(ValueError,"review integrity"):sm.history(self.s,self.key)
    def test_browser_integral_float_roundtrip_story_import(self):
        from studio import dashboard_story
        self.accept("Plant","Seed planted")
        plan=sc.compile_plan(self.s,self.key,"fixture")
        browser=json.loads(json.dumps(plan).replace('"duration": 5.0','"duration": 5').replace('"seconds": 10.0','"seconds": 10'))
        self.assertNotEqual(sm.sha(browser["body"]),plan["sha256"])
        tampered=copy.deepcopy(browser)
        tampered["body"]["draft"]["title"]="Tampered title"
        with self.assertRaisesRegex(ValueError,"approval mismatch"):
            dashboard_story.post(self.s,None,"story-import",{"record":tampered,"sha256":plan["sha256"]})
        with self.assertRaisesRegex(ValueError,"approval mismatch"):
            dashboard_story.post(self.s,None,"story-import",{"record":browser,"sha256":"0"*64})
        result=dashboard_story.post(self.s,None,"story-import",{"record":browser,"sha256":plan["sha256"]})
        self.assertEqual(self.s.screenplay(result["project"])["title"],"Garden story")
    def test_story_timeline_report(self):
        from studio import production_queue as q
        self.accept("Plant","Seed planted")
        self.accept("Water","Seed watered")
        r=q.story_report(self.s,self.key)
        self.assertEqual(r["body"]["frames"],500)
        self.assertEqual(r["body"]["chapters"][1]["first_frame"],250)
        self.assertEqual(r["body"]["seconds"],20)
    def test_compiled_chapter_coverage_tracks_missing_visuals(self):
        from studio import dashboard_queue as dq
        self.accept("Plant","Seed planted")
        self.accept("Water","Seed watered")
        p=sc.compile_plan(self.s,self.key,"fixture");r=sc.import_reviewed(self.s,p,p["sha256"])
        coverage=dq.chapter_coverage(self.s,r["project"])
        self.assertEqual(len(coverage["chapters"]),2)
        self.assertEqual(coverage["chapters"][1]["unresolved_shots"],[3,4])
        self.assertEqual(coverage["chapters"][0]["frames"],250)
        self.assertFalse(dq.acceptance(self.s,r["project"])["release_authorized"])
if __name__=="__main__":unittest.main()
