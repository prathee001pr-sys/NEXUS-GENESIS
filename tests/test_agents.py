import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from studio.production import ProductionStudio
from studio.agents import report,register,status,history,produce,recover_preview,release,package_path,ROLES

class AgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.s=ProductionStudio(self.root/"workspace");self.addCleanup(self.s.db.close)
        self.script=json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text())
        for shot in self.script["shots"]:shot["duration"]=.4;shot["dialogue"]=[]
        self.project=self.s.import_screenplay(self.script)
        img=self.root/"image.png";Image.new("RGB",(128,128),"blue").save(img)
        self.asset=self.s.import_media(img,"image")
    def bind(self):
        for n in (1,2):self.s.bind(self.project,n,"visual",self.asset)
    def register(self):
        return register(self.s,self.project,"mixed","square")
    def test_five_roles_and_veto(self):
        r=self.register()
        self.assertEqual(set(r["body"]["roles"]),set(ROLES))
        self.assertEqual(r["state"],"blocked")
        self.assertEqual(r["body"]["roles"]["quality"]["state"],"veto")
        self.assertEqual(len(history(self.s,r["id"])),5)
        with patch("studio.agents.export_movie") as export:
            with self.assertRaisesRegex(ValueError,"quality veto"):produce(self.s,r["id"],r["id"])
            export.assert_not_called()
    def test_idempotent_handoffs(self):
        a=self.register();b=self.register()
        self.assertEqual(a,b);self.assertEqual(len(history(self.s,a["id"])),5)
    def test_stale_handoff(self):
        r=self.register();self.bind()
        with self.assertRaisesRegex(ValueError,"stale"):produce(self.s,r["id"],r["id"])
        self.assertNotEqual(self.register()["id"],r["id"])
    def test_documentary_research_veto(self):
        self.project=self.s.import_screenplay(self.script,mode="documentary");self.bind()
        r=self.register()
        self.assertEqual(r["body"]["roles"]["research"]["state"],"blocked")
        self.assertEqual(r["state"],"blocked")
    def test_motion_policy_veto(self):
        self.bind()
        r=register(self.s,self.project,"motion","square")
        self.assertEqual(r["state"],"blocked")
        self.assertTrue(any(t["code"]=="prepare_motion_visual" for t in r["body"]["tasks"]))
    def test_wrong_approval_no_execution(self):
        self.bind();r=self.register()
        with patch("studio.agents.export_movie") as export:
            with self.assertRaisesRegex(ValueError,"approval digest"):produce(self.s,r["id"],"0"*64)
            export.assert_not_called()
    def test_real_preview_and_operator_release(self):
        self.bind();r=self.register();key=r["id"]
        p=produce(self.s,key,key)
        self.assertEqual(p["state"],"preview_review")
        self.assertEqual(p["quality"]["body"]["state"],"technical_pass")
        self.assertFalse((package_path(self.s,key)/"approval.json").exists())
        with self.assertRaisesRegex(ValueError,"quality approval"):release(self.s,key,"0"*64,"fixture")
        released=release(self.s,key,p["quality"]["sha256"],"fixture")
        self.assertEqual(released["state"],"released")
        self.assertEqual(released["result"]["state"],"approved_package_verified")
        self.assertEqual(history(self.s,key)[-1]["event"],"operator_release_recorded")
        with self.assertRaises(ValueError):produce(self.s,key,key)
    def test_recover_complete_preview_after_interruption(self):
        self.bind();r=self.register();key=r["id"]
        with patch("studio.agents.technical_review",side_effect=RuntimeError("interruption")):
            with self.assertRaises(RuntimeError):produce(self.s,key,key)
        self.assertEqual(status(self.s,key)["state"],"needs_review")
        with patch("studio.agents.export_movie") as export:
            p=recover_preview(self.s,key)
            export.assert_not_called()
        self.assertEqual(p["state"],"preview_review")
    def test_tampered_preview_blocks_release(self):
        self.bind();r=self.register();key=r["id"]
        p=produce(self.s,key,key)
        (package_path(self.s,key)/"subtitles.srt").write_text("changed")
        with self.assertRaisesRegex(ValueError,"integrity"):release(self.s,key,p["quality"]["sha256"],"fixture")
        self.assertEqual(status(self.s,key)["state"],"preview_review")
    def test_report_integrity(self):
        r=self.register()
        with self.s.db:self.s.db.execute("UPDATE agent_runs SET report='{}' WHERE id=?",(r["id"],))
        with self.assertRaisesRegex(ValueError,"integrity"):status(self.s,r["id"])
if __name__=="__main__":unittest.main()
