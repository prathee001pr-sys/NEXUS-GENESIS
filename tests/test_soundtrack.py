import json
import math
import tempfile
import unittest
import wave
from array import array
from pathlib import Path
from unittest.mock import patch,Mock
from PIL import Image
from studio.production import ProductionStudio,digest_file
from studio.soundtrack import song_plan,submit_song,song_status,poll_song,receive_song,accept_song,cue_plan,mix_cues,attach_mix,inspect_wav
from studio.native_media import probe
from studio.assembly import render

class SoundtrackTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.s=ProductionStudio(self.root/"workspace");self.addCleanup(self.s.db.close)
        self.project=self.s.import_screenplay(json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text()))
        self.audio=self.root/"tone.wav"
        self.tone(self.audio,440,1)
        self.aid=self.s.import_media(self.audio,"audio")
    def tone(self,path,freq,seconds):
        with wave.open(str(path),"wb") as f:
            f.setparams((1,2,48000,0,"NONE","not compressed"))
            f.writeframes(array("h",(int(14000*math.sin(2*math.pi*freq*i/48000)) for i in range(round(seconds*48000)))).tobytes())
    def cue(self,**kw):
        return {"asset":self.aid,"kind":"music","start_ms":500,"length_ms":800,"source_ms":0,"gain_db":-3,"fade_ms":50,**kw}
    def plan(self,cues):
        return cue_plan(self.s,self.project,1,cues)
    def song(self):
        return song_plan(self.s,self.project,1,"Original cinematic score","नई सुबह",30)
    def test_emotion_lyrics_and_approval(self):
        p=self.song();self.assertIn("Curiosity",p["body"]["prompt"]);self.assertEqual(p["body"]["lyrics"],"नई सुबह")
        with patch("studio.soundtrack.AceStep") as a:
            with self.assertRaisesRegex(ValueError,"digest mismatch"):submit_song(self.s,p,"0"*64)
            a.assert_not_called()
    def test_song_persistent_lifecycle(self):
        p=self.song();provider=Mock();provider.submit.return_value="task-fixture"
        provider.poll.return_value={"status":1,"files":["/v1/audio?path=sample.wav"]}
        def receive(task,index,out):
            out.write_bytes(self.audio.read_bytes());return probe(out,"audio")
        provider.receive.side_effect=receive
        with patch("studio.soundtrack.AceStep",return_value=provider):
            r=submit_song(self.s,p,p["sha256"])
            self.assertEqual(r["state"],"submitted")
            with self.assertRaisesRegex(ValueError,"already recorded"):submit_song(self.s,p,p["sha256"])
            provider.submit.assert_called_once()
            self.assertEqual(poll_song(self.s,r["id"])["state"],"ready")
            pending=receive_song(self.s,r["id"],0)
            with self.assertRaisesRegex(ValueError,"needs approval"):self.plan([self.cue(asset=pending["asset"])])
            self.assertEqual(accept_song(self.s,r["id"],pending["sha256"])["state"],"accepted")
            self.assertEqual(song_status(self.s,r["id"])["asset"],pending["asset"])
            self.assertEqual(self.plan([self.cue(asset=pending["asset"])])["body"]["cues"][0]["sha256"],pending["sha256"])
    def test_ambiguous_song_submit_no_retry(self):
        p=self.song();provider=Mock();provider.submit.side_effect=TimeoutError
        with patch("studio.soundtrack.AceStep",return_value=provider):
            with self.assertRaises(TimeoutError):submit_song(self.s,p,p["sha256"])
            self.assertEqual(song_status(self.s,p["sha256"])["state"],"needs_review")
            with self.assertRaisesRegex(ValueError,"already recorded"):submit_song(self.s,p,p["sha256"])
            provider.submit.assert_called_once()
    def test_invalid_cues(self):
        for c in (self.cue(start_ms=2900),self.cue(length_ms=1100),self.cue(gain_db=1),self.cue(fade_ms=500),self.cue(source_ms=500)):
            with self.assertRaises(ValueError):self.plan([c])
    def test_real_sample_timed_mix(self):
        cues=[self.cue(),self.cue(kind="effect",start_ms=1500,length_ms=400,fade_ms=20)]
        p=self.plan(cues);out=self.root/"bed.wav"
        r=mix_cues(self.s,self.project,1,cues,p["sha256"],out)
        self.assertEqual(r["audio_quality"]["samples"],144000)
        self.assertEqual(r["audio_quality"]["clipped_samples"],0)
        self.assertLess(r["audio_quality"]["peak_dbfs"],-1)
        with wave.open(str(out),"rb") as f:
            self.assertEqual(f.readframes(12000),b"\x00"*48000)
            f.setpos(36000);self.assertTrue(any(f.readframes(1000)))
            f.setpos(120000);self.assertFalse(any(f.readframes(1000)))
    def test_mix_rejects_wrong_review(self):
        with self.assertRaisesRegex(ValueError,"approval mismatch"):mix_cues(self.s,self.project,1,[self.cue()],"0"*64,self.root/"out.wav")
    def test_mix_attachment_and_actual_movie(self):
        cues=[self.cue()];p=self.plan(cues)
        r=attach_mix(self.s,self.project,1,cues,p["sha256"])
        self.assertEqual(self.s.shot_assets(self.project,1)["music"]["sha256"],r["sha256"])
        with self.assertRaises(ValueError):attach_mix(self.s,self.project,1,cues,p["sha256"])
        image=self.root/"visual.png";Image.new("RGB",(128,128),"blue").save(image)
        aid=self.s.import_media(image,"image")
        for n in (1,2):self.s.bind(self.project,n,"visual",aid)
        self.s.bind(self.project,1,"narration",self.aid)
        out=self.root/"movie.mp4";receipt=render(self.s,self.project,out,"square",cache=self.root/"cache")
        self.assertEqual(receipt["shots"],2)
        self.assertEqual(probe(out,"audio")["sha256"],digest_file(out))
    def test_stale_media_fails(self):
        c=[self.cue()];p=self.plan(c)
        self.s.asset(self.aid)["path"].write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"integrity"):mix_cues(self.s,self.project,1,c,p["sha256"],self.root/"out.wav")
if __name__=="__main__":unittest.main()
