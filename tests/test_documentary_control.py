import copy
import json
import tempfile
import unittest
import wave
from datetime import date
from pathlib import Path
from PIL import Image
from studio.production import ProductionStudio
from studio.documentary import snapshot, validate, approve, require_review, credits, sha
from studio.assembly import render
from studio.engine_control import execute, status, inventory, validate as validate_op

SAMPLE=json.loads((Path(__file__).parents[1]/'studio/example_screenplay.json').read_text())

class DocumentaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        self.s=ProductionStudio(self.root/'workspace'); script=copy.deepcopy(SAMPLE)
        script['shots']=script['shots'][:1]; script['shots'][0]['duration']=1; script['shots'][0]['dialogue']=[]
        self.p=self.s.import_screenplay(script,mode='documentary')
        img=self.root/'fixture.png'; Image.new('RGB',(64,64),'blue').save(img)
        self.a=self.s.import_media(img,'image'); self.s.bind(self.p,1,'visual',self.a)
        self.m={'version':1,'reviewer':'Fixture reviewer','review_date':date.today().isoformat(),'snapshot':snapshot(self.s,self.p),'shots':{'1':{'visual_type':'labeled_illustration','claims':[],'review_note':'Synthetic fixture, illustration only; no factual claim.'}},'rights':{self.s.asset(self.a)['sha256']:{'basis':'owned','credit':'Synthetic fixture','evidence':'Created for test','commercial_use':True,'review_note':'Not a third party asset'}}}
    def tearDown(self): self.s.db.close(); self.tmp.cleanup()
    def test_review_required(self):
        with self.assertRaisesRegex(ValueError,'review required'): render(self.s,self.p,self.root/'blocked.mp4')
        self.assertFalse((self.root/'blocked.mp4').exists())
    def test_review_render_and_restart(self):
        r=approve(self.s,self.p,self.m,sha(self.m)); other=ProductionStudio(self.s.root)
        try:
            self.assertEqual(require_review(other,self.p)['digest'],r['digest']); self.assertIn('Synthetic fixture',credits(other,self.p))
            result=render(other,self.p,self.root/'approved.mp4','square')
            self.assertEqual(result['documentary_review_sha256'],r['digest']); self.assertTrue((self.root/'approved.mp4').exists())
        finally: other.db.close()
    def test_claim_requires_evidence(self):
        self.m['shots']['1']['claims']=[{'statement':'Example claim','sources':[]}]
        with self.assertRaisesRegex(ValueError,'needs evidence'): validate(self.s,self.p,self.m)
    def test_unsafe_source(self):
        self.m['shots']['1']['claims']=[{'statement':'Example claim','sources':[{'url':'file:///secret','title':'source','accessed':date.today().isoformat(),'evidence_note':'fixture'}]}]
        with self.assertRaisesRegex(ValueError,'HTTPS'): validate(self.s,self.p,self.m)
    def test_rights_gate(self):
        self.m['rights']={}
        with self.assertRaisesRegex(ValueError,'rights required'): validate(self.s,self.p,self.m)
    def test_commercial_gate(self):
        next(iter(self.m['rights'].values()))['commercial_use']=False
        with self.assertRaisesRegex(ValueError,'commercial use'): validate(self.s,self.p,self.m)
    def test_actual_footage_cannot_be_image(self):
        self.m['shots']['1']['visual_type']='actual_footage'
        with self.assertRaisesRegex(ValueError,'requires video'): validate(self.s,self.p,self.m)
    def test_snapshot_change_invalidates_approval(self):
        approve(self.s,self.p,self.m,sha(self.m)); img=self.root/'new.png'; Image.new('RGB',(64,64),'red').save(img)
        self.s.bind(self.p,1,'visual',self.s.import_media(img,'image'))
        with self.assertRaisesRegex(ValueError,'stale'): require_review(self.s,self.p)
    def test_wrong_digest(self):
        with self.assertRaisesRegex(ValueError,'digest mismatch'): approve(self.s,self.p,self.m,'wrong')

class ControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name); self.s=ProductionStudio(self.root/'workspace')
        self.p=self.s.create('Fixture'); self.s.add_scene(self.p,1,'Scene',2)
        self.wav=self.root/'tone.wav'
        with wave.open(str(self.wav),'wb') as f:
            f.setparams((1,2,16000,0,'NONE','not compressed')); f.writeframes(b'\x00\x01'*16000)
        self.r={'operation':'normalize','arguments':{'project':self.p,'number':1,'role':'narration','source':str(self.wav)}}
    def tearDown(self): self.s.db.close(); self.tmp.cleanup()
    def test_inventory(self):
        self.assertEqual(len(inventory()['engines']),12); self.assertIn('no execution',inventory()['engines']['OpenMontage']['integration'])
    def test_real_dispatch_restart_and_duplicate(self):
        digest=validate_op(self.r); result=execute(self.s,self.r,digest)
        self.assertEqual(result['sha256'],self.s.shot_assets(self.p,1)['narration']['sha256'])
        other=ProductionStudio(self.s.root)
        try:
            self.assertEqual(status(other)[0]['status'],'completed')
            with self.assertRaisesRegex(ValueError,'already recorded'): execute(other,self.r,digest)
        finally: other.db.close()
    def test_approval_required(self):
        with self.assertRaisesRegex(ValueError,'approval'): execute(self.s,self.r,'wrong')
        self.assertEqual(status(self.s),[])
    def test_unknown_operation(self):
        with self.assertRaises(ValueError): validate_op({'operation':'shell','arguments':{}})
    def test_failed_request_no_retry(self):
        self.r['arguments']['source']=str(self.root/'missing.wav'); digest=validate_op(self.r)
        with self.assertRaises(FileNotFoundError): execute(self.s,self.r,digest)
        self.assertEqual(status(self.s)[0]['status'],'needs_review')
        with self.assertRaisesRegex(ValueError,'already recorded'): execute(self.s,self.r,digest)
