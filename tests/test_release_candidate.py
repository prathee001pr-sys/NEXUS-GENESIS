import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from studio import release_candidate as rc,agents,production_queue as q,backup
from studio.production import ProductionStudio

class ReleaseCandidateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.s=ProductionStudio(self.root/"workspace");self.addCleanup(self.s.db.close)
        script=json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text())
        for x in script["shots"]:x["duration"]=.4;x["dialogue"]=[]
        self.p=self.s.import_screenplay(script)
    def visuals(self):
        f=self.root/"image.png";Image.new("RGB",(64,64),"blue").save(f)
        aid=self.s.import_media(f,"image")
        for n in (1,2):self.s.bind(self.p,n,"visual",aid)
    def test_core_setup_detection(self):
        r=rc.setup_check(self.root)
        self.assertTrue(r["core_ready"]);self.assertFalse(r["neural_ready"])
    def test_missing_core_binaries(self):
        with patch.object(rc.runtime,"preflight",return_value={"binaries":{}}):
            r=rc.setup_check(self.root)
        self.assertFalse(r["core_ready"]);self.assertIn("ffmpeg",r["missing"])
    def test_unified_plan_blocks_missing_inputs_and_stale(self):
        p=rc.project_plan(self.s,self.p)
        self.assertFalse(p["body"]["ready_for_preview"])
        with self.assertRaisesRegex(ValueError,"blockers"):rc.register_preview(self.s,p,p["sha256"],"fixture")
        self.visuals()
        with self.assertRaisesRegex(ValueError,"changed"):rc.register_preview(self.s,p,p["sha256"],"fixture")
        motion=rc.project_plan(self.s,self.p,"motion")
        self.assertFalse(motion["body"]["ready_for_preview"])
    def test_unified_preview_and_independent_restore(self):
        self.visuals()
        p=rc.project_plan(self.s,self.p,"mixed","square")
        self.assertTrue(p["body"]["ready_for_preview"])
        item=rc.register_preview(self.s,p,p["sha256"],"fixture")
        result=q.execute(self.s,item["id"],item["id"])
        self.assertEqual(result["state"],"completed")
        run=item["body"]["target"]
        r=agents.status(self.s,run)
        agents.release(self.s,run,r["quality"]["sha256"],"fixture")
        b=backup.backup(self.s.root,self.root/"backup")
        report=rc.final_audit(self.s,run,self.root/"backup",b["sha256"])["body"]
        self.assertTrue(report["restore_verified"])
        self.assertFalse(report["neural_generation_verified"])
        self.assertFalse(report["physical_android_verified"])
    def test_unreleased_audit_refused(self):
        self.visuals();p=rc.project_plan(self.s,self.p,"mixed","square")
        item=rc.register_preview(self.s,p,p["sha256"],"fixture")
        with self.assertRaisesRegex(ValueError,"released package"):rc.final_audit(self.s,item["body"]["target"],self.root/"none","0"*64)
if __name__=="__main__":unittest.main()
