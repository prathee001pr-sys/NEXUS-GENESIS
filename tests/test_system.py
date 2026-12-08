"""Integration and security regression; all media fixtures are original."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from studio.production import ProductionStudio
from studio.native_media import run
from studio.voice import plan,plan_sha,attach_voice
from studio.soundtrack import cue_plan,attach_mix
from studio.agents import register,produce,release,package_path
from studio.evolve import feedback_plan,feedback,memory
from studio.movie import verify_movie
from studio.runtime import recognition_metrics

class SystemTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.s=ProductionStudio(self.root/"workspace");self.addCleanup(self.s.db.close)
    def test_hindi_production_to_evolve_memory(self):
        script=json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text())
        script["shots"][0]["duration"]=5
        script["shots"][0]["dialogue"][0].update(text="नमस्ते।",start=.5,end=4)
        p=self.s.import_screenplay(script)
        for n in (1,2):
            img=self.root/f"scene{n}.png";Image.new("RGB",(128,128),(n*60,100,120)).save(img)
            self.s.bind(p,n,"visual",self.s.import_media(img,"image"))
        voices={"arjun":{"engine":"espeak","voice":"hi","direction":"neutral"}}
        attach_voice(self.s,p,1,voices,plan_sha(plan(self.s,p,1,voices)))
        audio=self.root/"tone.wav"
        run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","sine=frequency=440:duration=1","-c:a","pcm_s16le",audio])
        aid=self.s.import_media(audio,"audio")
        cues=[{"asset":aid,"kind":"effect","start_ms":200,"length_ms":800,"source_ms":0,"gain_db":-6,"fade_ms":50}]
        cp=cue_plan(self.s,p,1,cues);attach_mix(self.s,p,1,cues,cp["sha256"])
        r=register(self.s,p,"mixed","square");key=r["id"]
        self.assertEqual(r["state"],"awaiting_approval")
        preview=produce(self.s,key,key)
        self.assertEqual(preview["state"],"preview_review")
        release(self.s,key,preview["quality"]["sha256"],"fixture reviewer")
        dest=package_path(self.s,key)
        self.assertIn("नमस्ते", (dest/"subtitles.srt").read_text())
        self.assertEqual(verify_movie(self.s,dest)["status"],"approved_package_verified")
        scores={"story":70,"visual":60,"audio":60,"continuity":70}
        fp=feedback_plan(self.s,key,"fixture reviewer",scores,"Synthetic integration test; no creative quality claim")
        feedback(self.s,key,"fixture reviewer",scores,fp["body"]["lesson"],fp["sha256"])
        other=ProductionStudio(self.s.root)
        try:self.assertEqual(memory(other)["entries"][0]["run"],key)
        finally:other.db.close()
    def test_changed_inputs_block_final_publish(self):
        from studio import assembly
        p=self.s.create("Fixture");self.s.add_scene(p,1,"Original synthetic image",.4)
        img=self.root/"initial.png";Image.new("RGB",(32,32),"blue").save(img)
        next_img=self.root/"changed.png";Image.new("RGB",(32,32),"red").save(next_img)
        self.s.bind(p,1,"visual",self.s.import_media(img,"image"))
        changed=self.s.import_media(next_img,"image")
        real=assembly.run
        def run_and_change(args,timeout=600):
            r=real(args,timeout)
            if "concat" in args:self.s.bind(p,1,"visual",changed)
            return r
        out=self.root/"movie.mp4"
        with patch("studio.assembly.run",side_effect=run_and_change):
            with self.assertRaisesRegex(ValueError,"inputs changed"):assembly.render(self.s,p,out,"square")
        self.assertFalse(out.exists())
    def test_media_directory_symlink_rejected(self):
        external=self.root/"external";external.mkdir()
        (self.s.root/"media").symlink_to(external,target_is_directory=True)
        p=self.root/"image.png";Image.new("RGB",(32,32)).save(p)
        with self.assertRaisesRegex(ValueError,"invalid media directory"):self.s.import_media(p,"image")
        self.assertEqual(list(external.iterdir()),[])
    def test_media_probe_disallows_http_playlist(self):
        p=self.root/"playlist.mp4";p.write_text("#EXTM3U\n#EXT-X-TARGETDURATION:5\n#EXTINF:5,\nhttp://127.0.0.1:1/private.ts\n#EXT-X-ENDLIST\n")
        with self.assertRaises(Exception):self.s.import_media(p,"video")
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM media_assets").fetchone()[0],0)
    def test_recognition_quality_not_execution_success(self):
        h=recognition_metrics("नमस्ते। आज मौसम साफ है।","Martin Lacardie. Andmossam saap-khet.","hi")
        self.assertFalse(h["script_pass"]);self.assertFalse(h["sample_quality_pass"])
        self.assertEqual(h["devanagari_letter_fraction"],0)
        self.assertTrue(recognition_metrics("नमस्ते। आज मौसम साफ है।","नमस्ते आज मौसम साफ है","hi")["sample_quality_pass"])
        e=recognition_metrics("The blue sky is clear today","The blue sky is clear to me","en")
        self.assertEqual(e["word_errors"],2)
        self.assertFalse(e["sample_quality_pass"])
if __name__=="__main__":unittest.main()
