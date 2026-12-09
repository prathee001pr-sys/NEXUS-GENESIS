import json,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from studio.production import ProductionStudio
from studio.local_llm import plan
from studio import draft_workflow as m

class DraftWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.s=ProductionStudio(Path(self.tmp.name)/"workspace");self.addCleanup(self.s.db.close)
        self.draft={"version":1,"title":"Garden","language":"English","characters":[{"id":"maya","name":"Maya","appearance":"Adult gardener","voice":"Calm"}],
                    "shots":[{"number":1,"duration":5,"characters":["maya"],"location":"Garden","visual":"Maya waters flowers","camera":"Wide shot","lighting":"Daylight","emotion":"Peaceful","dialogue":[]}]}
        self.provider=Mock();self.provider.request.side_effect=self.request;self.digest="a"*64
    def request(self,path,payload=None):
        if path=="/api/tags":return {"models":[{"name":"fixture:1","digest":self.digest}]}
        if path=="/api/version":return {"version":"fixture"}
        if path=="/api/chat":return {"model":"fixture:1","done":True,"done_reason":"stop","eval_count":90,"message":{"role":"assistant","content":json.dumps(self.draft)}}
        raise AssertionError(path)
    def plan(self):return plan(self.provider,"fixture:1","Original garden scene")
    def pending(self):
        p=self.plan();return m.generate(self.s,self.provider,p,p["sha256"])
    def count(self):return self.s.db.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
    def test_reviewed_import_and_restart(self):
        r=self.pending();self.assertEqual(self.count(),0);key=r["id"]
        review=m.review_plan(self.s,key,"fixture")
        with self.assertRaisesRegex(ValueError,"approval mismatch"):m.import_reviewed(self.s,review,"0"*64)
        out=m.import_reviewed(self.s,review,review["sha256"])
        self.assertEqual(out["state"],"imported");self.assertEqual(self.count(),1)
        self.assertEqual(self.s.screenplay(out["project"]),self.draft)
        other=ProductionStudio(self.s.root)
        try:self.assertEqual(m.status(other,key),out)
        finally:other.db.close()
        with self.assertRaisesRegex(ValueError,"pending draft"):m.import_reviewed(self.s,review,review["sha256"])
        self.assertEqual(self.count(),1)
    def test_rollback_on_partial_import(self):
        r=self.pending();review=m.review_plan(self.s,r["id"],"fixture");orig=self.s._insert_screenplay
        def fail(*a):
            orig(*a);raise RuntimeError("fixture interruption")
        with patch.object(self.s,"_insert_screenplay",side_effect=fail):
            with self.assertRaises(RuntimeError):m.import_reviewed(self.s,review,review["sha256"])
        self.assertEqual(self.count(),0);self.assertEqual(m.status(self.s,r["id"])["state"],"pending")
    def test_invalid_approval_no_model_call(self):
        p=self.plan()
        with self.assertRaisesRegex(ValueError,"approval mismatch"):m.generate(self.s,self.provider,p,"0"*64)
        self.assertFalse(any(x.args[0]=="/api/chat" for x in self.provider.request.call_args_list))
    def test_duplicate_generation_blocked(self):
        r=self.pending()
        with self.assertRaisesRegex(ValueError,"already recorded"):m.generate(self.s,self.provider,r["plan"],r["id"])
        self.assertEqual(sum(x.args[0]=="/api/chat" for x in self.provider.request.call_args_list),1)
    def test_failed_generation_persists(self):
        p=self.plan()
        with patch("studio.draft_workflow.local_llm.generate",side_effect=TimeoutError("fixture")):
            with self.assertRaises(TimeoutError):m.generate(self.s,self.provider,p,p["sha256"])
        self.assertEqual(m.status(self.s,p["sha256"])["state"],"needs_review")
        self.assertEqual(self.count(),0)
    def test_result_tamper_blocks_import(self):
        r=self.pending();review=m.review_plan(self.s,r["id"],"fixture")
        with self.s.db:self.s.db.execute("UPDATE llm_drafts SET result=replace(result,'Garden','Changed') WHERE id=?",(r["id"],))
        with self.assertRaisesRegex(ValueError,"result integrity"):m.import_reviewed(self.s,review,review["sha256"])
        self.assertEqual(self.count(),0)
    def test_linked_draft_import_retains_all_shots(self):
        original=self.draft["shots"][0]
        self.draft["shots"]=[{**original,"number":i,"visual":f"Action {i}"} for i in range(1,4)]
        p=plan(self.provider,"fixture:1","Original linked story",shot_count=3)
        r=m.generate(self.s,self.provider,p,p["sha256"])
        review=m.review_plan(self.s,r["id"],"fixture")
        imported=m.import_reviewed(self.s,review,review["sha256"])
        self.assertEqual(len(self.s.screenplay(imported["project"])["shots"]),3)
        self.assertEqual(self.count(),1)
if __name__=="__main__":unittest.main()
