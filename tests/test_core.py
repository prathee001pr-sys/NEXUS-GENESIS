import tempfile,unittest,subprocess,shutil,json
from pathlib import Path
from studio.core import Studio
from studio.providers import LocalAPI,Ollama,ComfyUI
from unittest.mock import patch
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.s=Studio(self.root);self.p=self.s.create('Demo')
 def tearDown(self): self.s.db.close();self.tmp.cleanup()
 def test_restart(self):
  self.s.add_scene(self.p,1,'test',1);self.s.character(self.p,'hero',{'voice':'v1'});s=Studio(self.root);self.assertEqual(s.plan(self.p)['characters']['hero']['voice'],'v1');s.db.close()
 def test_invalid_duration(self):
  for n in (0,-1,float('nan'),float('inf'),121):
   with self.assertRaises(ValueError): self.s.add_scene(self.p,1,'x',n)
 def test_duplicate(self):
  self.s.add_scene(self.p,1,'x',1)
  with self.assertRaises(Exception): self.s.add_scene(self.p,1,'y',1)
 def test_empty_render(self):
  with self.assertRaises(ValueError): self.s.render(self.p,self.root/'a.mp4')
 def test_missing_asset(self):
  self.s.add_scene(self.p,1,'x',1)
  with self.assertRaises(ValueError): self.s.render(self.p,self.root/'a.mp4')
 def test_digest(self):
  self.s.add_scene(self.p,1,'x',1);f=self.root/'a.png';f.write_bytes(b'abc');self.s.attach(self.p,1,f);(self.root/'assets'/self.s.plan(self.p)['scenes'][0]['image']).write_bytes(b'wrong')
  with self.assertRaises(ValueError): self.s.render(self.p,self.root/'a.mp4')
 def test_loopback_only(self):
  for x in ('https://127.0.0.1','http://example.com','http://localhost@evil.com','http://localhost/path'):
   with self.assertRaises(ValueError): LocalAPI(x)
 def test_ollama_contract(self):
  with patch.object(Ollama,'request',return_value={'response':'draft'}) as f:
   self.assertEqual(Ollama().draft('qwen','story'),'draft');self.assertFalse(f.call_args.args[1]['stream'])
 def test_comfy_rejection(self):
  with patch.object(ComfyUI,'request',return_value={'node_errors':{'1':'bad'}}):
   with self.assertRaises(ValueError): ComfyUI().submit({'1':{'class_type':'x'}})
 @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'ffmpeg needed')
 def test_actual_render(self):
  for i,col in enumerate(((255,0,0),(0,0,255)),1):
   import struct,zlib
   def chunk(t,d): return struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d)&0xffffffff)
   f=self.root/f'{i}.png';f.write_bytes(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',16,16,8,2,0,0,0))+chunk(b'IDAT',zlib.compress((b'\0'+bytes(col)*16)*16))+chunk(b'IEND',b''));self.s.add_scene(self.p,i,'x',1);self.s.attach(self.p,i,f)
  out=self.s.render(self.p,self.root/'out.mp4');data=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(out)]));self.assertAlmostEqual(float(data['format']['duration']),2,delta=.15);self.assertEqual(data['streams'][0]['width'],720)
  with self.assertRaises(FileExistsError): self.s.render(self.p,out)
