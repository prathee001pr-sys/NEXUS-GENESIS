import json
import shutil
import sys
import tempfile
import types
import unittest
import wave
from pathlib import Path
from unittest.mock import Mock, patch
from PIL import Image
from studio.creative_engines import flux_image, ocr_image, musetalk_video, hyperframes_video, digest, run
from studio.creative_attach import candidate, accept_reference, generate_reference, render_shot, lip_shot
from studio.production import ProductionStudio

class CreativeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.p=Path(self.tmp.name)
        self.image=self.p/'reference.png'; Image.new('RGB',(256,256),'blue').save(self.image)
        self.model=self.p/'model'; self.model.mkdir(); (self.model/'model_index.json').write_text(json.dumps({'_class_name':'Flux2KleinPipeline'}))
    def tearDown(self): self.tmp.cleanup()
    def test_flux_local_pipeline_contract(self):
        gen=Mock(); gen.manual_seed.return_value=gen
        torch=types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda:True),bfloat16='bf16',Generator=Mock(return_value=gen))
        pipe=Mock(); pipe.return_value=types.SimpleNamespace(images=[Image.new('RGB',(256,256),'red')])
        factory=Mock(return_value=pipe)
        with patch.dict(sys.modules,{'torch':torch,'diffusers':types.SimpleNamespace(Flux2KleinPipeline=types.SimpleNamespace(from_pretrained=factory))}):
            r=flux_image(self.model,'fictional actor',self.p/'out.png',4,[self.image],256,256)
        self.assertEqual(r['reference_sha256'],[digest(self.image)])
        self.assertTrue(factory.call_args.kwargs['local_files_only']); self.assertTrue(factory.call_args.kwargs['use_safetensors']); self.assertEqual(pipe.call_args.kwargs['image'][0].size,(256,256)); self.assertEqual(r['sha256'],digest(self.p/'out.png'))
    def test_flux_invalid_config_and_seed(self):
        with self.assertRaises(ValueError): flux_image(self.model,'x',self.p/'out.png',-1)
        (self.model/'model_index.json').write_text('{}')
        with self.assertRaises(ValueError): flux_image(self.model,'x',self.p/'out.png',1)
    def test_ocr_local_contract_and_original_unchanged(self):
        payload={'res':{'rec_texts':['नमस्ते','Example'],'rec_scores':[.98,.9]}}
        instance=Mock(); instance.predict.return_value=[types.SimpleNamespace(json=payload)]; factory=Mock(return_value=instance)
        before=digest(self.image)
        with patch.dict(sys.modules,{'paddleocr':types.SimpleNamespace(PaddleOCR=factory)}):
            result=ocr_image(self.image,self.model,self.model,self.p/'text.json')
        self.assertEqual(before,digest(self.image)); self.assertEqual(result['line_count'],2); self.assertEqual(json.loads((self.p/'text.json').read_text())['lines'][0]['text'],'नमस्ते'); self.assertFalse(factory.call_args.kwargs['use_doc_unwarping']); self.assertEqual(factory.call_args.kwargs['device'],'cpu')
    def test_ocr_reject_invalid_confidence(self):
        inst=Mock(); inst.predict.return_value=[types.SimpleNamespace(json={'res':{'rec_texts':['x'],'rec_scores':[float('nan')]}})]
        with patch.dict(sys.modules,{'paddleocr':types.SimpleNamespace(PaddleOCR=Mock(return_value=inst))}):
            with self.assertRaises(ValueError): ocr_image(self.image,self.model,self.model,self.p/'bad.json')
        self.assertFalse((self.p/'bad.json').exists())
    def studio(self):
        s=ProductionStudio(self.p/'workspace'); p=s.import_screenplay(json.loads((Path(__file__).parents[1]/'studio/example_screenplay.json').read_text())); self.addCleanup(s.db.close); return s,p
    def test_reference_review_persistence(self):
        s,p=self.studio(); r=candidate(s,p,'arjun','front',self.image,{'sha256':digest(self.image),'engine':'fixture','seed':5})
        self.assertEqual(s.character_manifest(p,'arjun')['references'],{})
        with self.assertRaises(ValueError): accept_reference(s,r['candidate'],'0'*64)
        accept_reference(s,r['candidate'],r['sha256']); self.assertEqual(s.character_manifest(p,'arjun')['references']['front']['sha256'],digest(self.image))
        with self.assertRaises(ValueError): accept_reference(s,r['candidate'],r['sha256'])
        next_r=candidate(s,p,'arjun','front',self.image,{'sha256':digest(self.image)})
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError): accept_reference(s,next_r['candidate'],next_r['sha256'])
    def test_reference_continuity_uses_approved_front(self):
        s,p=self.studio()
        with self.assertRaises(ValueError): generate_reference(s,p,'arjun','left',self.model,4)
        r=candidate(s,p,'arjun','front',self.image,{'sha256':digest(self.image)}); accept_reference(s,r['candidate'],r['sha256'])
        def fake(model,prompt,out,seed,references):
            self.assertEqual(len(references),1); self.assertEqual(digest(references[0]),digest(self.image)); self.assertIn('charcoal suit',prompt); shutil.copyfile(self.image,out); return {'sha256':digest(out),'engine':'fixture'}
        with patch('studio.creative_attach.flux_image',side_effect=fake): r=generate_reference(s,p,'arjun','left',self.model,4)
        self.assertEqual(r['state'],'pending'); self.assertNotIn('left',s.character_manifest(p,'arjun')['references'])
    def test_hyperframes_real_media_fixture(self):
        root=self.p/'html'; root.mkdir(); (root/'index.html').write_text('<html></html>')
        cli=self.p/'hyperframes'; cli.write_text('#!/usr/bin/env python3\nimport sys, subprocess\nassert sys.argv[1]=="render" and "--no-best-effort" in sys.argv\nsubprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=blue:s=128x128:r=25","-t","0.5","-c:v","libx264","-pix_fmt","yuv420p",sys.argv[sys.argv.index("--output")+1]],check=True)\n'); cli.chmod(0o755)
        out=self.p/'render.mp4'; r=hyperframes_video(root,out,str(cli)); self.assertEqual(r['kind'],'video')
        s,p=self.studio()
        with patch('studio.creative_attach.hyperframes_video',side_effect=lambda composition,dest: hyperframes_video(composition,dest,str(cli))):
            a=render_shot(s,p,1,root)
        self.assertEqual(s.shot_assets(p,1)['visual']['sha256'],a['sha256'])
    def test_musetalk_requires_safe_root(self):
        root=self.p/'unsafe;name'; (root/'scripts').mkdir(parents=True); (root/'scripts/inference.py').write_text('pass')
        with self.assertRaisesRegex(ValueError,'shell-safe'): musetalk_video(root,'x','y',self.p/'lip.mp4')
    def test_musetalk_local_process_fixture(self):
        root=self.p/'muse'; (root/'scripts').mkdir(parents=True); (root/'models/musetalkV15').mkdir(parents=True); (root/'models/whisper').mkdir()
        for n in ('models/musetalkV15/unet.pth','models/musetalkV15/musetalk.json','models/whisper/fixture'): (root/n).write_bytes(b'fixture')
        # Simulated original command contract, producing valid synthetic media with actual FFmpeg.
        (root/'scripts/inference.py').write_text('''import sys,json,pathlib,subprocess\nargs=sys.argv\nget=lambda k:args[args.index(k)+1]\ntask=json.loads(pathlib.Path(get('--inference_config')).read_text())['shot']\nassert pathlib.Path(task['video_path']).name=='face.mp4' and pathlib.Path(task['audio_path']).name=='speech.wav'\nfolder=pathlib.Path(get('--result_dir'))/'v15'; folder.mkdir(parents=True)\nsubprocess.run(['ffmpeg','-v','error','-i',task['video_path'],'-i',task['audio_path'],'-c:v','copy','-c:a','aac','-shortest',str(folder/task['result_name'])],check=True)\n''')
        src=self.p/'source with spaces.mp4'; audio=self.p/'audio with spaces.wav'
        run(['ffmpeg','-v','error','-f','lavfi','-i','color=red:s=128x128:r=25','-t','1','-c:v','libx264',src])
        with wave.open(str(audio),'wb') as f: f.setparams((1,2,16000,0,'NONE','not compressed')); f.writeframes(b'\x00\x01'*16000)
        out=self.p/'lip.mp4'; r=musetalk_video(root,src,audio,out); self.assertEqual(r['engine'],'MuseTalk'); self.assertEqual(r['lip_sync_quality'],'not measured')
        s,p=self.studio(); v=s.import_media(src,'video'); a=s.import_media(audio,'audio')
        with patch('studio.creative_attach.musetalk_video',side_effect=lambda checkout,video,speech,dest: musetalk_video(checkout,video,speech,dest)):
            r=lip_shot(s,p,1,root,v,a)
        self.assertEqual(s.shot_assets(p,1)['narration']['sha256'],digest(audio))
        self.assertEqual(s.shot_assets(p,1)['visual']['sha256'],r['sha256'])
        with self.assertRaises(ValueError): lip_shot(s,p,1,root,v,a)


if __name__=='__main__': unittest.main()
