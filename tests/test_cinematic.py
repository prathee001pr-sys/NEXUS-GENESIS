import json
import shutil
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from studio.production import ProductionStudio, digest_file
from studio.creative_attach import candidate, accept_reference
from studio.cinematic import shot_plan, keyframe, accept, motion, get_take, grade
from studio.native_media import run, probe

class CinematicTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.s=ProductionStudio(self.root/"workspace")
        self.addCleanup(self.s.db.close)
        self.project=self.s.import_screenplay(json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text()))
        self.img=self.root/"reference.png"
        Image.new("RGB",(256,256),"blue").save(self.img)
        self.model=self.root/"model"; self.model.mkdir()
        (self.model/"model_index.json").write_text('{"_class_name":"Flux2KleinPipeline"}')

    def approve_ref(self):
        r=candidate(self.s,self.project,"arjun","front",self.img,{"sha256":digest_file(self.img)})
        accept_reference(self.s,r["candidate"],r["sha256"])

    def fake_flux(self,model,prompt,out,seed,references,width,height):
        self.assertIn("Camera:",prompt)
        self.assertIn("charcoal suit",prompt)
        Image.new("RGB",(width,height),"red").save(out)
        return {"sha256":digest_file(out),"reference_sha256":[digest_file(p) for p in references],
                "model_index_sha256":digest_file(Path(model)/"model_index.json")}

    def pending_key(self):
        self.approve_ref()
        plan=shot_plan(self.s,self.project,1)
        with patch("studio.cinematic.flux_image",side_effect=self.fake_flux):
            k=keyframe(self.s,self.project,1,self.model,7,plan["sha256"])
        return plan,k

    def accepted_key(self):
        plan,k=self.pending_key()
        return plan,accept(self.s,k["id"],k["receipt"]["sha256"])

    def video_fixture(self,path,duration=3.2):
        run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","testsrc2=s=128x128:r=25",
             "-t",str(duration),"-threads","2","-c:v","libx264","-pix_fmt","yuv420p",path])
        return probe(path,"video")

    def fake_wan(self,checkout,checkpoint,reference,prompt,out,seed):
        self.assertIn("Camera:",prompt)
        self.assertTrue(Path(reference).exists())
        return self.video_fixture(out)

    def narration(self):
        f=self.root/"voice.wav"
        with wave.open(str(f),"wb") as w:
            w.setparams((1,2,16000,0,"NONE","not compressed"))
            w.writeframes(b"\x00\x01"*48000)
        aid=self.s.import_media(f,"audio")
        self.s.bind(self.project,1,"narration",aid)
        return aid

    def test_requires_reviewed_reference(self):
        with self.assertRaisesRegex(ValueError,"reviewed front"):
            shot_plan(self.s,self.project,1)
        # Directly bound reference is not sufficient for reviewed cinematic workflow.
        aid=self.s.import_media(self.img,"image")
        with self.s.db:
            self.s.db.execute("INSERT INTO character_refs VALUES(?,?,?,?)",(self.project,"arjun","front",aid))
        with self.assertRaisesRegex(ValueError,"reviewed front"):
            shot_plan(self.s,self.project,1)

    def test_plan_continuity(self):
        self.approve_ref()
        p=shot_plan(self.s,self.project,2)
        self.assertEqual(p["body"]["previous"]["number"],1)
        self.assertEqual(p["body"]["shot"]["continuity"],"Same suit, same door")
        self.assertEqual(p["body"]["references"][0]["sha256"],digest_file(self.img))
        self.assertEqual(p,shot_plan(self.s,self.project,2))

    def test_wrong_plan_digest_no_generation(self):
        self.approve_ref()
        with patch("studio.cinematic.flux_image") as f:
            with self.assertRaisesRegex(ValueError,"approval mismatch"):
                keyframe(self.s,self.project,1,self.model,7,"0"*64)
            f.assert_not_called()

    def test_keyframe_review_and_duplicate(self):
        plan,k=self.pending_key()
        self.assertEqual(k["state"],"pending")
        self.assertNotIn("visual",self.s.shot_assets(self.project,1))
        with self.assertRaisesRegex(ValueError,"digest mismatch"):
            accept(self.s,k["id"],"0"*64)
        with self.assertRaisesRegex(ValueError,"approved keyframe"):
            motion(self.s,k["id"],plan["sha256"],"unused","unused",1)
        with patch("studio.cinematic.flux_image") as f:
            with self.assertRaisesRegex(ValueError,"already recorded"):
                keyframe(self.s,self.project,1,self.model,7,plan["sha256"])
            f.assert_not_called()
        self.assertEqual(accept(self.s,k["id"],k["receipt"]["sha256"])["state"],"accepted")

    def test_stale_plan_blocks_review(self):
        plan,k=self.pending_key()
        with self.s.db:
            self.s.db.execute("UPDATE scenes SET prompt=prompt||' changed' WHERE project=? AND number=1",(self.project,))
        with self.assertRaisesRegex(ValueError,"approval mismatch"):
            accept(self.s,k["id"],k["receipt"]["sha256"])
        self.assertEqual(get_take(self.s,k["id"])["state"],"pending")

    def test_motion_review_and_actual_vfx(self):
        plan,k=self.accepted_key()
        with patch("studio.cinematic.wan_video",side_effect=self.fake_wan):
            m=motion(self.s,k["id"],plan["sha256"],"unused","unused",7,"dream")
        self.assertEqual(m["state"],"pending")
        self.assertEqual(m["receipt"]["identity_quality"],"not measured")
        self.assertEqual(m["receipt"]["look"],"dream")
        self.assertGreater(m["receipt"]["diagnostics"]["samples_decoded"],0)
        self.assertNotIn("visual",self.s.shot_assets(self.project,1))
        accept(self.s,m["id"],m["receipt"]["sha256"])
        self.assertEqual(self.s.shot_assets(self.project,1)["visual"]["sha256"],m["receipt"]["sha256"])
        with self.assertRaises(ValueError):
            accept(self.s,m["id"],m["receipt"]["sha256"])

    def test_short_motion_fails_closed(self):
        plan,k=self.accepted_key()
        def short(a,b,c,d,out,seed): return self.video_fixture(out,.5)
        with patch("studio.cinematic.wan_video",side_effect=short):
            with self.assertRaisesRegex(ValueError,"shorter"):
                motion(self.s,k["id"],plan["sha256"],"unused","unused",7)
        self.assertNotIn("visual",self.s.shot_assets(self.project,1))
        states=self.s.db.execute("SELECT state FROM cinematic_takes WHERE kind='motion'").fetchall()
        self.assertEqual(states,[("needs_review",)])

    def test_lip_sync_and_changed_narration(self):
        plan,k=self.accepted_key()
        with self.assertRaisesRegex(ValueError,"bound narration"):
            motion(self.s,k["id"],plan["sha256"],"unused","unused",7,muse="unused")
        self.narration()
        def lip(checkout,video,audio,out):
            self.assertTrue(Path(audio).is_file())
            shutil.copyfile(video,out)
            return probe(out,"video")
        with patch("studio.cinematic.wan_video",side_effect=self.fake_wan),patch("studio.cinematic.musetalk_video",side_effect=lip):
            m=motion(self.s,k["id"],plan["sha256"],"unused","unused",7,muse="unused")
        with self.s.db:
            self.s.db.execute("DELETE FROM shot_media WHERE project=? AND number=1 AND role='narration'",(self.project,))
        with self.assertRaisesRegex(ValueError,"narration changed"):
            accept(self.s,m["id"],m["receipt"]["sha256"])

    def test_real_grade_and_invalid_look(self):
        src=self.root/"source.mp4"; out=self.root/"graded.mp4"
        self.video_fixture(src,.5)
        before=digest_file(src)
        with self.assertRaises(ValueError): grade(src,out,"arbitrary filter")
        self.assertFalse(out.exists())
        receipt=grade(src,out,"noir")
        self.assertEqual(receipt["sha256"],digest_file(out))
        self.assertEqual(before,digest_file(src))
        with self.assertRaises(ValueError): grade(src,out,"warm")

    def test_tampered_reference_blocks_generation(self):
        self.approve_ref()
        plan=shot_plan(self.s,self.project,1)
        asset=self.s.asset(plan["body"]["references"][0]["asset"])
        asset["path"].write_bytes(b"tampered")
        with patch("studio.cinematic.flux_image") as f:
            with self.assertRaisesRegex(ValueError,"integrity"):
                keyframe(self.s,self.project,1,self.model,7,plan["sha256"])
            f.assert_not_called()

    def test_model_bound_keyframe_review_and_no_gpu(self):
        from studio import production_upgrade as u
        from studio.runtime import manifest
        self.approve_ref()
        inv=manifest(self.model,"flux","https://example.org/model","fixture")
        p=u.keyframe_plan(self.s,self.project,1,self.model,inv,7)
        with patch.object(u,"cuda_probe",return_value={"available":False}),patch("studio.cinematic.flux_image") as f:
            with self.assertRaisesRegex(RuntimeError,"CUDA"):u.generate_keyframe(self.s,self.model,inv,p,p["sha256"])
            f.assert_not_called()
        with patch.object(u,"cuda_probe",return_value={"available":True,"compute_pass":True,"bf16":True}),patch("studio.cinematic.flux_image",side_effect=self.fake_flux):
            t=u.generate_keyframe(self.s,self.model,inv,p,p["sha256"])
        self.assertEqual(t["receipt"]["model_binding"]["model_manifest_sha256"],inv["sha256"])
        with self.assertRaisesRegex(ValueError,"explicit keyframe review"):accept(self.s,t["id"],t["receipt"]["sha256"])
        with self.assertRaisesRegex(ValueError,"every cast"):u.keyframe_review(self.s,t["id"],"owner",{},"fixture")
        r=u.keyframe_review(self.s,t["id"],"owner",{"arjun":{"identity":"pass","wardrobe":"pass","placement":"pass"}},"fixture")
        self.assertEqual(u.accept_keyframe(self.s,r,r["sha256"])["state"],"accepted")

    def test_model_snapshot_change_during_keyframe(self):
        from studio import production_upgrade as u
        from studio.runtime import manifest
        self.approve_ref()
        inv=manifest(self.model,"flux","https://example.org/model","fixture")
        p=u.keyframe_plan(self.s,self.project,1,self.model,inv,7)
        def change(*args,**kwargs):
            r=self.fake_flux(*args,**kwargs)
            (self.model/"weights.fixture").write_text("changed")
            return r
        with patch.object(u,"cuda_probe",return_value={"available":True,"compute_pass":True,"bf16":True}),patch("studio.cinematic.flux_image",side_effect=change):
            with self.assertRaisesRegex(ValueError,"inventory changed"):u.generate_keyframe(self.s,self.model,inv,p,p["sha256"])
        self.assertEqual(self.s.db.execute("SELECT state FROM cinematic_takes").fetchone()[0],"needs_review")

    def test_duplicate_reference_for_two_characters(self):
        from studio import production_upgrade as u
        from studio.runtime import manifest
        script=self.s.screenplay(self.project)
        script["characters"].append({"id":"maya","name":"Maya","appearance":"Adult woman","voice":"Hindi"})
        script["shots"][0]["characters"].append("maya")
        self.project=self.s.import_screenplay(script)
        self.approve_ref()
        r=candidate(self.s,self.project,"maya","front",self.img,{"sha256":digest_file(self.img)})
        accept_reference(self.s,r["candidate"],r["sha256"])
        inv=manifest(self.model,"flux","https://example.org/model","fixture")
        with self.assertRaisesRegex(ValueError,"distinct cast"):u.keyframe_plan(self.s,self.project,1,self.model,inv,7)

if __name__=="__main__":
    unittest.main()
