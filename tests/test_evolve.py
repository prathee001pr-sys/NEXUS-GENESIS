import json
import tempfile
import unittest
from pathlib import Path
from PIL import Image

from studio.production import ProductionStudio
from studio.native_media import run
from studio.editing import edit_plan,execute_edit,approve_edit
from studio.agents import register,produce,release
from studio.evolve import (comparison,record_case,propose,activate,profile,rollback_plan,
    rollback,suggest_edit,feedback_plan,feedback,memory)

class EvolveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.s=ProductionStudio(self.root/"workspace");self.addCleanup(self.s.db.close)
        self.options={"start_ms":0,"end_ms":400,"aspect":"square","fit":"contain","look":"neutral","audio":"discard"}
    def pair(self,i,look="warm"):
        path=self.root/f"source{i}.mp4"
        run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i",f"color=c={['red','green','blue','yellow'][i]}:s=64x64:r=25","-t",".6".replace(".6","0.6"),"-threads","2","-c:v","libx264",path])
        asset=self.s.import_media(path,"video")
        ids=[]
        for o in (self.options,{**self.options,"look":look}):
            p=edit_plan(self.s,asset,"video",o)
            r=execute_edit(self.s,asset,"video",o,p["sha256"])
            approve_edit(self.s,r["id"],r["output_sha256"],"fixture")
            ids.append(r["id"])
        return asset,*ids
    def case(self,pair,old=70,new=80):
        _,a,b=pair
        p=comparison(self.s,a,b,"fixture",old,new,"Reviewed synthetic media; fixture rating")
        record_case(self.s,p,p["sha256"])
        return p["sha256"]
    def test_default_profile(self):
        self.assertEqual(profile(self.s)["look"],"neutral")
        with self.assertRaises(ValueError):rollback_plan(self.s,"fixture")
    def test_real_paired_edits_activate_and_rollback(self):
        pairs=[self.pair(i) for i in range(3)]
        ids=[self.case(x) for x in pairs]
        p=propose(self.s,ids)
        self.assertTrue(p["body"]["eligible"]);self.assertEqual(p["body"]["mean_gain"],10)
        self.assertEqual(profile(self.s)["look"],"neutral")
        with self.assertRaisesRegex(ValueError,"approval mismatch"):activate(self.s,p["sha256"],"fixture","0"*64)
        self.assertEqual(activate(self.s,p["sha256"],"fixture",p["sha256"])["look"],"warm")
        suggestion=suggest_edit(self.s,pairs[0][0],self.options)
        self.assertEqual(suggestion["plan"]["body"]["options"]["look"],"warm")
        self.assertEqual(self.options["look"],"neutral")
        with self.assertRaises(ValueError):activate(self.s,p["sha256"],"fixture",p["sha256"])
        rb=rollback_plan(self.s,"fixture")
        self.assertEqual(rollback(self.s,"fixture",rb["sha256"])["look"],"neutral")
        with self.assertRaises(ValueError):rollback(self.s,"fixture",rb["sha256"])
    def test_duplicate_sources_and_insufficient_evidence(self):
        pair=self.pair(0);ids=[self.case(pair,60+i,80) for i in range(3)]
        with self.assertRaisesRegex(ValueError,"distinct source"):propose(self.s,ids)
        with self.assertRaises(ValueError):propose(self.s,ids[:2])
    def test_regression_rejects_activation(self):
        ids=[self.case(self.pair(i),70,69 if i==0 else 90) for i in range(3)]
        p=propose(self.s,ids);self.assertFalse(p["body"]["eligible"])
        with self.assertRaisesRegex(ValueError,"evaluation failed"):activate(self.s,p["sha256"],"fixture",p["sha256"])
        self.assertEqual(profile(self.s)["look"],"neutral")
    def test_mismatched_source_rejected(self):
        a=self.pair(0);b=self.pair(1)
        with self.assertRaisesRegex(ValueError,"exact source"):comparison(self.s,a[1],b[2],"fixture",70,80,"test")
    def test_invalid_scores_and_approval(self):
        pair=self.pair(0)
        with self.assertRaises(ValueError):self.case(pair,101,80)
        p=comparison(self.s,pair[1],pair[2],"fixture",70,80,"test")
        with self.assertRaisesRegex(ValueError,"approval mismatch"):record_case(self.s,p,"0"*64)
    def test_tampered_evidence(self):
        pair=self.pair(0);key=self.case(pair)
        with self.s.db:self.s.db.execute("UPDATE evolve_cases SET body='{}' WHERE id=?",(key,))
        from studio.evolve import get_case
        with self.assertRaisesRegex(ValueError,"integrity"):get_case(self.s,key)
    def test_actual_production_feedback(self):
        script=json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text())
        for shot in script["shots"]:shot["duration"]=.4;shot["dialogue"]=[]
        p=self.s.import_screenplay(script)
        img=self.root/"image.png";Image.new("RGB",(128,128),"blue").save(img)
        asset=self.s.import_media(img,"image")
        for n in (1,2):self.s.bind(p,n,"visual",asset)
        r=register(self.s,p,"mixed","square");key=r["id"]
        scores={"story":80,"visual":60,"audio":50,"continuity":75}
        with self.assertRaisesRegex(ValueError,"released production"):feedback_plan(self.s,key,"fixture",scores,"Review")
        preview=produce(self.s,key,key)
        release(self.s,key,preview["quality"]["sha256"],"fixture")
        plan=feedback_plan(self.s,key,"fixture",scores,"Improve visual continuity")
        feedback(self.s,key,"fixture",scores,"Improve visual continuity",plan["sha256"])
        self.assertEqual(memory(self.s)["entries"][0]["scores"],scores)
        feedback(self.s,key,"fixture",scores,"Improve visual continuity",plan["sha256"])
        self.assertEqual(len(memory(self.s)["entries"]),1)
    def test_history_integrity(self):
        from studio.evolve import tables
        tables(self.s)
        with self.s.db:self.s.db.execute("INSERT INTO evolve_history(body,digest) VALUES('{}','invalid')")
        with self.assertRaisesRegex(ValueError,"integrity"):profile(self.s)
if __name__=="__main__":unittest.main()
