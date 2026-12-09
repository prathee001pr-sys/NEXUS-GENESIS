import json,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock
from studio.production import ProductionStudio,canonical
from studio.documentary import sha
from studio.evolve import tables as evolve_tables
from studio.llm_agents import plan,execute,status,selected_memory
from studio.agents import ROLES

class LLMAdvisoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.s=ProductionStudio(Path(self.tmp.name)/"workspace");self.addCleanup(self.s.db.close)
        self.project=self.s.import_screenplay(json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text()))
        self.provider=Mock();self.provider.request.side_effect=self.request
        self.digest="a"*64;self.contexts=[];self.fail_at=None
    def request(self,path,payload=None):
        if path=="/api/tags":return {"models":[{"name":"fixture:1","digest":self.digest}]}
        if path=="/api/version":return {"version":"fixture"}
        if path=="/api/chat":
            context=json.loads(payload["messages"][1]["content"]);self.contexts.append(context)
            if self.fail_at==len(self.contexts):raise TimeoutError("fixture")
            choices=payload["format"]["properties"]["task_id"]["enum"]
            return {"model":"fixture:1","done":True,"done_reason":"stop","eval_count":30,
                    "message":{"role":"assistant","content":json.dumps({"task_id":choices[-1],"note":"Review assigned work"})}}
        raise AssertionError(path)
    def plan(self,ids=None):
        return plan(self.s,self.provider,self.project,"fixture:1","mixed","square",ids)
    def add_feedback(self,lesson="Prefer consistent lighting"):
        b={"project":"private-id","reviewer":"private-name","run":"fixture-run","preview_sha256":"0"*64,
           "scores":{"story":70,"visual":65,"audio":80,"continuity":60},"lesson":lesson}
        with self.s.db:
            evolve_tables(self.s)
            self.s.db.execute("INSERT INTO evolve_feedback VALUES(?,?,?)",(sha(b),b["run"],canonical(b)))
        return sha(b)
    def test_five_role_coordination_and_unchanged_veto(self):
        p=self.plan();r=execute(self.s,self.provider,p,p["sha256"])
        self.assertEqual([x["role"] for x in r["steps"]],list(ROLES))
        self.assertEqual(r["state"],"review_required")
        self.assertFalse(r["result"]["body"]["deterministic_ready"])
        self.assertEqual(r["steps"][3]["decision"]["task_id"],"none")
        self.assertEqual(len(self.contexts[-1]["priorities"]),4)
        self.assertTrue(self.contexts[2]["tasks"])
        self.assertTrue(all(t["blocking"] for t in self.contexts[2]["tasks"]))
        self.assertEqual(self.s.shot_assets(self.project,1),{})
        self.assertEqual(status(self.s,r["id"]),r)
    def test_selected_memory_only(self):
        k=self.add_feedback()
        self.assertEqual(self.plan()["body"]["memory"],[])
        p=self.plan([k]);r=execute(self.s,self.provider,p,p["sha256"])
        self.assertEqual(r["result"]["body"]["selected_feedback"],[k])
        for c in self.contexts:
            self.assertEqual(c["feedback"][0]["lesson"],"Prefer consistent lighting")
            self.assertNotIn("private-name",json.dumps(c))
            self.assertNotIn("private-id",json.dumps(c))
    def test_invalid_feedback(self):
        with self.assertRaisesRegex(ValueError,"unknown feedback"):self.plan(["b"*64])
        k=self.add_feedback()
        with self.assertRaises(ValueError):self.plan([k,k])
    def test_no_approval_no_inference(self):
        p=self.plan()
        with self.assertRaisesRegex(ValueError,"approval mismatch"):execute(self.s,self.provider,p,"0"*64)
        self.assertEqual(self.contexts,[])
    def test_changed_model_no_inference(self):
        p=self.plan();self.digest="b"*64
        with self.assertRaisesRegex(ValueError,"context changed"):execute(self.s,self.provider,p,p["sha256"])
        self.assertEqual(self.contexts,[])
    def test_invalid_task_rejected(self):
        p=self.plan();orig=self.request
        def invalid(path,payload=None):
            r=orig(path,payload)
            if path=="/api/chat":r["message"]["content"]='{"task_id":"execute_shell","note":"bad"}'
            return r
        self.provider.request.side_effect=invalid
        with self.assertRaisesRegex(ValueError,"assigned task scope"):execute(self.s,self.provider,p,p["sha256"])
        self.assertEqual(status(self.s,p["sha256"])["state"],"needs_review")
    def test_timeout_persistent_partial_no_retry(self):
        p=self.plan();self.fail_at=3
        with self.assertRaises(TimeoutError):execute(self.s,self.provider,p,p["sha256"])
        r=status(self.s,p["sha256"])
        self.assertEqual(r["state"],"needs_review");self.assertEqual(len(r["steps"]),2)
        with self.assertRaisesRegex(ValueError,"already recorded"):execute(self.s,self.provider,p,p["sha256"])
        self.assertEqual(len(self.contexts),3)
    def test_memory_changed_blocks_execution(self):
        k=self.add_feedback();p=self.plan([k])
        with self.s.db:self.s.db.execute("UPDATE evolve_feedback SET body='{}' WHERE id=?",(k,))
        with self.assertRaisesRegex(ValueError,"feedback integrity"):execute(self.s,self.provider,p,p["sha256"])
        self.assertEqual(self.contexts,[])
    def test_tampered_step_rejected(self):
        p=self.plan();execute(self.s,self.provider,p,p["sha256"])
        with self.s.db:self.s.db.execute("UPDATE llm_advice_steps SET payload='{}' WHERE run=? AND role='director'",(p["sha256"],))
        with self.assertRaisesRegex(ValueError,"step integrity"):status(self.s,p["sha256"])
    def test_director_research_context_and_tasks(self):
        p=self.plan();r=execute(self.s,self.provider,p,p["sha256"])
        self.assertEqual(p["body"]["advice_revision"],2)
        self.assertEqual(r["steps"][0]["decision"]["task_id"],"director-review")
        self.assertEqual(r["steps"][1]["decision"]["task_id"],"research-scope")
        self.assertIn("story_context",self.contexts[0])
        self.assertIn("story_context",self.contexts[1])
        self.assertNotIn("story_context",self.contexts[2])
        self.assertFalse(r["result"]["body"]["deterministic_ready"])
    def test_legacy_revision_remains_valid(self):
        p=plan(self.s,self.provider,self.project,"fixture:1","mixed","square",revision=1)
        self.assertNotIn("advice_revision",p["body"])
        r=execute(self.s,self.provider,p,p["sha256"])
        self.assertEqual(r["steps"][0]["decision"]["task_id"],"none")
    def test_revision_validation(self):
        for x in (0,3,True):
            with self.assertRaises(ValueError):plan(self.s,self.provider,self.project,"fixture:1",revision=x)
    def evaluation_pair(self):
        from studio import advice_evaluation as e
        a=plan(self.s,self.provider,self.project,"fixture:1","mixed","square",revision=1)
        b=self.plan()
        execute(self.s,self.provider,a,a["sha256"]);execute(self.s,self.provider,b,b["sha256"])
        scores={"director":{"baseline":40,"candidate":65},"research":{"baseline":50,"candidate":60}}
        return e.pair(self.s,a["sha256"],b["sha256"],"fixture",scores,"Synthetic ratings only")
    def test_matched_evaluation_summary(self):
        from studio import advice_evaluation as e
        p=self.evaluation_pair()
        with self.assertRaisesRegex(ValueError,"approval mismatch"):e.record(self.s,p,"0"*64)
        e.record(self.s,p,p["sha256"])
        result=e.summary(self.s)
        self.assertEqual(result["cases"],1);self.assertEqual(result["roles"]["director"]["mean_gain"],25)
        self.assertFalse(result["sufficient_for_review"])
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):e.record(self.s,p,p["sha256"])
    def test_evaluation_unmatched_rejected(self):
        from studio import advice_evaluation as e
        p=self.evaluation_pair();b=p["body"]
        q=plan(self.s,self.provider,self.project,"fixture:1","motion","square",revision=2)
        execute(self.s,self.provider,q,q["sha256"])
        with self.assertRaisesRegex(ValueError,"matched advice context"):
            e.pair(self.s,b["baseline"],q["sha256"],"fixture",b["scores"],"Mismatch")
    def test_evaluation_tamper_detected(self):
        from studio import advice_evaluation as e
        p=self.evaluation_pair();e.record(self.s,p,p["sha256"])
        with self.s.db:self.s.db.execute("UPDATE advice_evaluations SET body='{}'")
        with self.assertRaisesRegex(ValueError,"integrity"):e.summary(self.s)
    def test_explicit_resume_preserves_completed_roles(self):
        from studio import production_upgrade as u
        p=self.plan();self.fail_at=3
        with self.assertRaises(TimeoutError):execute(self.s,self.provider,p,p["sha256"])
        before=status(self.s,p["sha256"])["steps"]
        r=u.resume_plan(self.s,self.provider,p["sha256"],"fixture")
        self.assertEqual(r["body"]["remaining"],list(ROLES[2:]))
        self.fail_at=None
        final=u.resume_advice(self.s,self.provider,r,r["sha256"])
        self.assertEqual(final["steps"][:2],before)
        self.assertEqual(len(self.contexts),6)
        self.assertEqual(final["state"],"review_required")
        self.assertFalse(final["result"]["body"]["deterministic_ready"])
        with self.assertRaises(ValueError):u.resume_advice(self.s,self.provider,r,r["sha256"])
    def test_resume_changed_model_refused(self):
        from studio import production_upgrade as u
        p=self.plan();self.fail_at=2
        with self.assertRaises(TimeoutError):execute(self.s,self.provider,p,p["sha256"])
        r=u.resume_plan(self.s,self.provider,p["sha256"],"fixture")
        self.digest="b"*64
        with self.assertRaisesRegex(ValueError,"context changed"):u.resume_advice(self.s,self.provider,r,r["sha256"])
        self.assertEqual(len(self.contexts),2)
if __name__=="__main__":unittest.main()
