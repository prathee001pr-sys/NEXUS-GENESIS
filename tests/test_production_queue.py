import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from studio import production_queue as q,agents,editing,backup
from studio.production import ProductionStudio

class QueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.s=ProductionStudio(self.root/"workspace");self.addCleanup(self.s.db.close)
        script=json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text())
        for x in script["shots"]:x["duration"]=.4;x["dialogue"]=[]
        self.p=self.s.import_screenplay(script)
        f=self.root/"image.png";Image.new("RGB",(64,64),"blue").save(f)
        self.asset=self.s.import_media(f,"image")
        for n in (1,2):self.s.bind(self.p,n,"visual",self.asset)
    def plan(self):
        r=agents.register(self.s,self.p,"mixed","square")
        return q.queue_plan(self.s,"preview",r["id"],"fixture")
    def queued(self):
        p=self.plan();return q.enqueue(self.s,p,p["sha256"])
    def test_real_queued_preview_release_evidence(self):
        r=self.queued()
        with self.assertRaisesRegex(ValueError,"approval"):q.execute(self.s,r["id"],"bad")
        result=q.execute(self.s,r["id"],r["id"])
        self.assertEqual(result["state"],"completed")
        run=r["body"]["target"];preview=agents.status(self.s,run)
        self.assertEqual(preview["state"],"preview_review")
        agents.release(self.s,run,preview["quality"]["sha256"],"fixture")
        b=backup.backup(self.s.root,self.root/"backup")
        e=q.release_evidence(self.s,run,self.root/"backup",b["sha256"])
        self.assertEqual(e["body"]["package_status"],"approved_package_verified")
        self.assertFalse(e["body"]["physical_android_verified"])
        with self.assertRaises(ValueError):q.execute(self.s,r["id"],r["id"])
    def test_duplicate_target_and_stale_inputs(self):
        p=self.plan();q.enqueue(self.s,p,p["sha256"])
        another=q.queue_plan(self.s,"preview",p["body"]["target"],"other")
        with self.assertRaisesRegex(ValueError,"already queued"):q.enqueue(self.s,another,another["sha256"])
        with self.s.db:self.s.db.execute("DELETE FROM shot_media WHERE project=? AND number=1",(self.p,))
        with self.assertRaises(ValueError):q.execute(self.s,p["sha256"],p["sha256"])
        self.assertEqual(q.queue_status(self.s,p["sha256"])["state"],"queued")
    def test_interrupted_operation_no_auto_retry(self):
        r=self.queued()
        with patch.object(agents,"produce",side_effect=RuntimeError("fixture")) as f:
            with self.assertRaises(RuntimeError):q.execute(self.s,r["id"],r["id"])
            with self.assertRaises(ValueError):q.execute(self.s,r["id"],r["id"])
            self.assertEqual(f.call_count,1)
        self.assertEqual(q.queue_status(self.s,r["id"])["state"],"needs_review")
        with self.assertRaisesRegex(ValueError,"complete verified"):q.reconcile_plan(self.s,r["id"],"fixture")
    def test_reconcile_existing_preview_without_rerender(self):
        r=self.queued();run=r["body"]["target"]
        agents.produce(self.s,run,run)
        with self.s.db:self.s.db.execute("UPDATE production_queue SET state='running' WHERE id=?",(r["id"],))
        p=q.reconcile_plan(self.s,r["id"],"fixture")
        with patch.object(agents,"produce") as f:
            self.assertEqual(q.reconcile(self.s,p,p["sha256"])["state"],"completed")
            f.assert_not_called()
    def test_edit_queue_actual_local_variant(self):
        options={"crop":None,"rotate":0,"width":64,"height":64,"brightness":1.2,"contrast":1,"sharpness":1,"grayscale":False}
        edit=editing.edit_plan(self.s,self.asset,"image",options)
        p=q.queue_plan(self.s,"edit",edit,"fixture");q.enqueue(self.s,p,p["sha256"])
        r=q.execute(self.s,p["sha256"],p["sha256"])
        self.assertEqual(r["state"],"completed")
        self.assertEqual(editing.variant(self.s,edit["sha256"])["state"],"pending")
        self.assertEqual(self.s.shot_assets(self.p,1)["visual"]["sha256"],self.s.asset(self.asset)["sha256"])
    def test_timing_report_missing_media(self):
        r=q.timing_report(self.s,self.p)
        self.assertTrue(r["body"]["timing_ready"]);self.assertEqual(r["body"]["frames"],20)
        self.assertEqual(r["body"]["shots"][1]["start_frame"],10)
        with self.s.db:self.s.db.execute("DELETE FROM shot_media WHERE project=? AND number=1",(self.p,))
        self.assertFalse(q.timing_report(self.s,self.p)["body"]["timing_ready"])
    def test_cancel_only_never_started_and_no_output(self):
        r=self.queued();key=r["id"]
        with self.assertRaises(ValueError):q.cancel_queued(self.s,key,"wrong")
        self.assertEqual(q.cancel_queued(self.s,key,key)["state"],"cancelled")
        with self.assertRaises(ValueError):q.execute(self.s,key,key)
        self.assertEqual(agents.status(self.s,r["body"]["target"])["state"],"awaiting_approval")
    def test_queue_recovery_blocks_cancellation_of_ambiguous_job(self):
        r=self.queued();key=r["id"]
        with self.s.db:self.s.db.execute("UPDATE production_queue SET state='needs_review' WHERE id=?",(key,))
        with self.assertRaisesRegex(ValueError,"only queued"):q.cancel_queued(self.s,key,key)
if __name__=="__main__":unittest.main()
