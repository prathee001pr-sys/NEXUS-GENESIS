import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from studio.production import ProductionStudio,digest_file
from studio.native_media import run
from studio.movie import production_plan,export_movie,approve_movie,verify_movie
from studio.assembly import render

class MovieTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.s=ProductionStudio(self.root/"workspace")
        self.addCleanup(self.s.db.close)
        script=json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text())
        for shot in script["shots"]:
            shot["duration"]=.4
            shot["dialogue"]=[]
        self.project=self.s.import_screenplay(script)
        self.img=self.root/"image.png"
        Image.new("RGB",(128,128),"blue").save(self.img)
        self.image=self.s.import_media(self.img,"image")
    def bind_images(self):
        for n in (1,2): self.s.bind(self.project,n,"visual",self.image)
    def make_video(self,n,d=.6):
        p=self.root/f"clip{n}.mp4"
        run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","testsrc2=s=128x128:r=25","-t",str(d),"-threads","2","-c:v","libx264","-pix_fmt","yuv420p",p])
        aid=self.s.import_media(p,"video");self.s.bind(self.project,n,"visual",aid)
    def plan(self,policy="mixed"):
        return production_plan(self.s,self.project,policy)
    def test_missing_assets_block(self):
        p=self.plan()
        self.assertFalse(p["body"]["ready"])
        with self.assertRaisesRegex(ValueError,"production blockers"):
            export_movie(self.s,self.project,self.root/"out",p["sha256"],"mixed")
    def test_motion_policy_and_timeline(self):
        self.bind_images()
        self.assertFalse(self.plan("motion")["body"]["ready"])
        p=self.plan()
        self.assertTrue(p["body"]["ready"])
        self.assertEqual([s["start_frame"] for s in p["body"]["shots"]],[0,10])
        self.assertEqual(p["body"]["frames"],20)
    def test_scripted_dialogue_requires_audio(self):
        script=self.s.screenplay(self.project)
        script["shots"][0]["dialogue"]=[{"speaker":"arjun","text":"नमस्ते","start":0,"end":.3}]
        self.project=self.s.import_screenplay(script);self.bind_images()
        self.assertFalse(self.plan()["body"]["ready"])
        f=self.root/"voice.wav"
        with wave.open(str(f),"wb") as w:
            w.setparams((1,2,16000,0,"NONE","not compressed"));w.writeframes(b"\x00\x01"*4800)
        self.s.bind(self.project,1,"narration",self.s.import_media(f,"audio"))
        self.assertTrue(self.plan()["body"]["ready"])
    def test_short_video_blocked(self):
        self.make_video(1,.2);self.make_video(2)
        p=self.plan("motion")
        self.assertFalse(p["body"]["ready"])
        self.assertTrue(any("shorter" in f["issue"] for f in p["body"]["blockers"]))
    def test_real_export_approval_and_cache(self):
        self.make_video(1);self.make_video(2)
        p=self.plan("motion")
        a=export_movie(self.s,self.project,self.root/"first",p["sha256"],"motion")
        self.assertEqual(a["receipt"]["shots"],2)
        self.assertEqual(a["receipt"]["planned_seconds"],.8)
        with self.assertRaisesRegex(ValueError,"approval required"):
            verify_movie(self.s,self.root/"first")
        approve_movie(self.s,self.root/"first",a["review_sha256"],"fixture reviewer")
        self.assertEqual(verify_movie(self.s,self.root/"first")["status"],"approved_package_verified")
        b=export_movie(self.s,self.project,self.root/"second",p["sha256"],"motion")
        self.assertEqual(b["receipt"]["cache_hits"],2)
        self.assertEqual(digest_file(self.root/"second/movie.mp4"),b["receipt"]["files"]["movie.mp4"])
        with self.assertRaises(ValueError):
            export_movie(self.s,self.project,self.root/"first",p["sha256"],"motion")
    def test_tampered_cache_fails(self):
        self.bind_images();p=self.plan()
        export_movie(self.s,self.project,self.root/"first",p["sha256"],"mixed")
        entries=list((self.s.root/"render_cache_v1").glob("*/segment.mp4"))
        self.assertTrue(entries)
        entries[0].write_bytes(b"corrupt")
        with self.assertRaises(Exception):
            export_movie(self.s,self.project,self.root/"second",p["sha256"],"mixed")
        self.assertFalse((self.root/"second").exists())
    def test_stale_plan_and_tampered_preview(self):
        self.bind_images();p=self.plan()
        a=export_movie(self.s,self.project,self.root/"out",p["sha256"],"mixed")
        with self.assertRaisesRegex(ValueError,"approval digest"):
            approve_movie(self.s,self.root/"out","0"*64,"reviewer")
        approve_movie(self.s,self.root/"out",a["review_sha256"],"reviewer")
        (self.root/"out/subtitles.srt").write_text("tampered")
        with self.assertRaisesRegex(ValueError,"integrity"):
            verify_movie(self.s,self.root/"out")
        self.make_video(1)
        with self.assertRaisesRegex(ValueError,"plan changed"):
            export_movie(self.s,self.project,self.root/"new",p["sha256"],"mixed")
    def test_documentary_review_required(self):
        script=self.s.screenplay(self.project)
        self.project=self.s.import_screenplay(script,mode="documentary")
        self.bind_images()
        self.assertFalse(self.plan()["body"]["ready"])
    def test_reuse_after_interrupted_final_concat(self):
        self.bind_images();p=self.plan()
        from studio import assembly
        real=assembly.run
        def interrupted(args,timeout=600):
            if "-concat" in args or "concat" in args: raise RuntimeError("simulated interruption")
            return real(args,timeout)
        with patch("studio.assembly.run",side_effect=interrupted):
            with self.assertRaisesRegex(RuntimeError,"interruption"):
                export_movie(self.s,self.project,self.root/"out",p["sha256"],"mixed")
        self.assertFalse((self.root/"out").exists())
        self.s.db.close()
        self.s=ProductionStudio(self.root/"workspace")
        self.addCleanup(self.s.db.close)
        r=export_movie(self.s,self.project,self.root/"recovered",p["sha256"],"mixed")
        self.assertEqual(r["receipt"]["cache_hits"],2)

if __name__=="__main__": unittest.main()
