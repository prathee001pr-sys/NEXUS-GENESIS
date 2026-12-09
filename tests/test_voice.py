import copy
import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
from studio.production import ProductionStudio
from studio.voice import plan,plan_sha,profile,render_plan,attach_voice,RATE

SAMPLE=json.loads((Path(__file__).parents[1]/'studio/example_screenplay.json').read_text())
VOICES={'arjun':{'engine':'espeak','voice':'hi','direction':'neutral'}}

class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        self.s=ProductionStudio(self.root/'workspace'); sample=copy.deepcopy(SAMPLE)
        sample['shots'][0]['duration']=5; sample['shots'][0]['dialogue'][0].update(text='नमस्ते।',start=.5,end=4)
        self.p=self.s.import_screenplay(sample)
    def tearDown(self):self.s.db.close(); self.tmp.cleanup()
    def plan(self): return plan(self.s,self.p,1,VOICES)
    def test_real_hindi_and_timing(self):
        p=self.plan(); out=self.root/'hindi.wav'; r=render_plan(p,out)
        with wave.open(str(out),'rb') as f:
            self.assertEqual(f.getframerate(),RATE); self.assertEqual(f.getnframes(),5*RATE)
            data=f.readframes(f.getnframes())
        self.assertFalse(any(data[:RATE])); self.assertTrue(any(data[RATE:8*RATE])); self.assertFalse(any(data[8*RATE:]))
        self.assertEqual(r['voice_quality'],'not evaluated')
    def test_attach_and_restart(self):
        r=attach_voice(self.s,self.p,1,VOICES,plan_sha(self.plan()))
        self.assertEqual(self.s.shot_assets(self.p,1)['narration']['sha256'],r['sha256'])
        other=ProductionStudio(self.s.root)
        try:
            self.assertEqual(other.db.execute('SELECT plan_sha FROM voice_receipts').fetchone()[0],r['plan_sha256'])
            with self.assertRaisesRegex(ValueError,'occupied'): attach_voice(other,self.p,1,VOICES,r['plan_sha256'])
        finally:other.db.close()
    def test_approval_required(self):
        with self.assertRaisesRegex(ValueError,'approval'): attach_voice(self.s,self.p,1,VOICES,'wrong')
        self.assertEqual(self.s.shot_assets(self.p,1),{})
    def test_explicit_voice_required(self):
        with self.assertRaisesRegex(ValueError,'profile required'):plan(self.s,self.p,1,{})
    def test_no_dialogue(self):
        with self.assertRaisesRegex(ValueError,'no dialogue'):plan(self.s,self.p,2,{})
    def test_invalid_voice(self):
        with self.assertRaises(ValueError): profile({'engine':'espeak','voice':'../../secret','direction':'neutral'})
    def test_changed_direction_digest(self):
        other=copy.deepcopy(VOICES);other['arjun']['direction']='calm'
        self.assertNotEqual(plan_sha(self.plan()),plan_sha(plan(self.s,self.p,1,other)))
    def test_overflow_blocks_output(self):
        p=self.plan();p['lines'][0]['end']=.55
        def fake(text,voice,out):
            with wave.open(str(out),'wb') as f:f.setparams((1,2,RATE,0,'NONE','not compressed'));f.writeframes(b'\x01\x02'*RATE)
        out=self.root/'overflow.wav'
        with self.assertRaisesRegex(ValueError,'too long'):render_plan(p,out,engine=fake)
        self.assertFalse(out.exists())
    def test_silence_blocks(self):
        def fake(text,voice,out):
            with wave.open(str(out),'wb') as f:f.setparams((1,2,RATE,0,'NONE','not compressed'));f.writeframes(b'\0\0'*RATE)
        with self.assertRaisesRegex(ValueError,'silent'):render_plan(self.plan(),self.root/'silent.wav',engine=fake)
    def test_piper_requires_local_model(self):
        with self.assertRaisesRegex(ValueError,'local Piper'):profile({'engine':'piper','model':'remote','config':'remote','model_sha256':'x','config_sha256':'x','speaker':0,'length_scale':1})
    def test_piper_model_hash(self):
        from studio.production import digest_file
        m=self.root/'m.onnx';c=self.root/'m.json';m.write_bytes(b'fixture');c.write_text('{}')
        p={'engine':'piper','model':str(m),'config':str(c),'model_sha256':digest_file(m),'config_sha256':digest_file(c),'speaker':0,'length_scale':1}
        self.assertEqual(profile(p),p);m.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'digest mismatch'):profile(p)
    def test_existing_output(self):
        out=self.root/'existing.wav';out.write_bytes(b'keep')
        with self.assertRaises(ValueError):render_plan(self.plan(),out)
        self.assertEqual(out.read_bytes(),b'keep')

    def test_unified_voice_dispatch(self):
        from studio.engine_control import execute,validate,status
        request={'operation':'voice','arguments':{'project':self.p,'number':1,'voices_json':json.dumps(VOICES),'reviewed_sha':plan_sha(self.plan())}}
        result=execute(self.s,request,validate(request))
        self.assertEqual(result['asset'],self.s.db.execute('SELECT asset FROM voice_receipts').fetchone()[0])
        self.assertEqual(status(self.s)[0]['status'],'completed')
