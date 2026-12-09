"""Optional local creative engines. No model download or paid API fallback.
Trusted, separately installed runtimes only; this module is not a sandbox.
"""
import argparse
import hashlib
import json
import math
import re
import shutil
import sys
import tempfile
from pathlib import Path

from .native_media import file_input, new_output, probe, publish, run


def directory(value):
    p = Path(value).resolve(strict=True)
    if not p.is_dir() or not any(p.iterdir()):
        raise ValueError('nonempty local directory required')
    return p


def digest(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def image_file(path):
    from PIL import Image
    p = file_input(path)
    with Image.open(p) as im:
        if im.format not in ('PNG', 'JPEG', 'WEBP') or im.width * im.height > 32_000_000:
            raise ValueError('supported bounded still image required')
        im.verify()
    return p


def flux_image(model, prompt, output, seed, references=(), width=768, height=1024):
    """FLUX.2 Klein via the official Diffusers pipeline, local snapshot only."""
    root = directory(model)
    config = json.loads(file_input(root / 'model_index.json').read_text())
    if config.get('_class_name') != 'Flux2KleinPipeline':
        raise ValueError('local FLUX.2 Klein Diffusers snapshot required')
    dest = new_output(output, '.png')
    if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 8000:
        raise ValueError('bounded nonempty prompt required')
    if type(seed) is not int or not 0 <= seed < 2**31:
        raise ValueError('explicit seed required')
    if any(type(v) is not int or v % 16 or not 256 <= v <= 1536 for v in (width, height)):
        raise ValueError('dimensions must be multiples of 16 between 256 and 1536')
    if not isinstance(references, (list, tuple)) or len(references) > 4:
        raise ValueError('at most four reviewed reference images')
    refs = [image_file(p) for p in references]
    from PIL import Image
    import torch
    from diffusers import Flux2KleinPipeline
    if not torch.cuda.is_available():
        raise RuntimeError('compatible CUDA GPU required; no remote fallback')
    inputs = []
    for p in refs:
        with Image.open(p) as im:
            inputs.append(im.convert('RGB'))
    pipe = Flux2KleinPipeline.from_pretrained(str(root), torch_dtype=torch.bfloat16,
                                            local_files_only=True, use_safetensors=True)
    pipe.enable_model_cpu_offload()
    kwargs = dict(prompt=prompt, width=width, height=height, num_inference_steps=4,
                  guidance_scale=1.0, generator=torch.Generator(device='cpu').manual_seed(seed))
    if inputs:
        kwargs['image'] = inputs
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work) / 'image.png'
        pipe(**kwargs).images[0].save(tmp, format='PNG')
        image_file(tmp)
        with Image.open(tmp) as im:
            if im.size != (width, height):
                raise ValueError('unexpected output dimensions')
        publish(tmp, dest)
    return {'engine':'FLUX.2 Klein','path':str(dest),'sha256':digest(dest),
            'seed':seed,'reference_sha256':[digest(p) for p in refs],
            'model_index_sha256':digest(root/'model_index.json'), 'identity_consistency':'not measured'}


def musetalk_video(checkout, video, audio, output, python=sys.executable):
    """MuseTalk 1.5 original inference module. Stage safe names for its FFmpeg shell calls."""
    root = directory(checkout)
    file_input(root/'scripts'/'inference.py')
    # The pinned upstream interpolates paths into shell commands; do not pass user filenames.
    if not re.fullmatch(r'/[A-Za-z0-9_./-]+', str(root)):
        raise ValueError('MuseTalk checkout requires a shell-safe absolute POSIX path')
    model = file_input(root/'models'/'musetalkV15'/'unet.pth')
    config = file_input(root/'models'/'musetalkV15'/'musetalk.json')
    whisper = directory(root/'models'/'whisper')
    src, speech = file_input(video), file_input(audio)
    probe(src, 'video'); probe(speech, 'audio')
    dest = new_output(output, '.mp4')
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        raise RuntimeError('FFmpeg required')
    with tempfile.TemporaryDirectory(prefix='genesis_muse_', dir='/tmp') as work:
        w = Path(work)
        v, a, r = w/'face.mp4', w/'speech.wav', w/'results'
        run(['ffmpeg','-nostdin','-v','error','-protocol_whitelist','file,pipe','-i',src,
             '-map','0:v:0','-an','-vf','fps=25','-pix_fmt','yuv420p','-c:v','libx264',v])
        run(['ffmpeg','-nostdin','-v','error','-protocol_whitelist','file,pipe','-i',speech,
             '-map','0:a:0','-ar','16000','-ac','1',a])
        # JSON is valid YAML for OmegaConf; fixed paths only.
        task = w/'task.json'
        task.write_text(json.dumps({'shot':{'video_path':str(v),'audio_path':str(a),'result_name':'lip.mp4'}}))
        run([python,'-m','scripts.inference','--version','v15','--inference_config',task,
             '--result_dir',r,'--unet_model_path',model,'--unet_config',config,
             '--whisper_dir',whisper,'--ffmpeg_path',str(Path(ffmpeg).parent),
             '--fps','25','--use_float16'],timeout=7200,cwd=root)
        tmp = r/'v15'/'lip.mp4'
        probe(tmp,'video'); probe(tmp,'audio'); publish(tmp,dest)
    return {**probe(dest,'video'),'engine':'MuseTalk','lip_sync_quality':'not measured'}


def ocr_image(source, detection, recognition, output, *, model_names=None):
    """Read-only OCR, using separately acquired local detection/recognition models."""
    src = image_file(source)
    det, rec = directory(detection), directory(recognition)
    dest = new_output(output,'.json')
    from paddleocr import PaddleOCR
    options={}
    if model_names is not None:
        if model_names != ('PP-OCRv5_mobile_det','devanagari_PP-OCRv5_mobile_rec'):
            raise ValueError('unsupported reviewed OCR model pair')
        options={'text_detection_model_name':model_names[0], 'text_recognition_model_name':model_names[1], 'enable_mkldnn':False, 'cpu_threads':2}
    ocr = PaddleOCR(text_detection_model_dir=str(det), text_recognition_model_dir=str(rec),
                    use_doc_orientation_classify=False, use_doc_unwarping=False,
                    use_textline_orientation=False, device='cpu', **options)
    lines=[]
    for result in ocr.predict(str(src)):
        payload = result.json
        data = payload.get('res',payload)
        texts, scores = data.get('rec_texts'), data.get('rec_scores')
        if not isinstance(texts,(list,tuple)) or scores is None or len(texts)!=len(scores):
            raise ValueError('unexpected OCR result schema')
        for text, score in zip(texts,scores):
            score=float(score)
            if not isinstance(text,str) or not math.isfinite(score) or not 0<=score<=1:
                raise ValueError('invalid OCR result')
            lines.append({'text':text,'confidence':score})
            if len(lines)>10000:
                raise ValueError('OCR line count exceeds limit')
    receipt={'engine':'PaddleOCR','source_sha256':digest(src),'lines':lines,'review_required':True}
    with dest.open('x',encoding='utf-8') as f:
        json.dump(receipt,f,ensure_ascii=False,indent=2,allow_nan=False)
    return {'path':str(dest),'sha256':digest(dest),'line_count':len(lines),'review_required':True}


def hyperframes_video(project, output, executable='hyperframes'):
    """Render a reviewed local HyperFrames composition using an installed CLI, not npx."""
    root=directory(project); file_input(root/'index.html')
    cli=shutil.which(executable)
    if cli is None:
        raise RuntimeError('install a reviewed HyperFrames CLI separately')
    dest=new_output(output,'.mp4')
    with tempfile.TemporaryDirectory() as work:
        tmp=Path(work)/'render.mp4'
        run([str(Path(cli).resolve()),'render','--output',tmp,'--no-best-effort'],timeout=3600,cwd=root)
        probe(tmp,'video'); publish(tmp,dest)
    return {**probe(dest,'video'),'engine':'HyperFrames'}


def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='cmd',required=True)
    a=sub.add_parser('flux'); a.add_argument('model'); a.add_argument('prompt'); a.add_argument('output'); a.add_argument('--seed',type=int,required=True); a.add_argument('--reference',action='append',default=[]); a.add_argument('--width',type=int,default=768); a.add_argument('--height',type=int,default=1024)
    a=sub.add_parser('lip'); a.add_argument('checkout'); a.add_argument('video'); a.add_argument('audio'); a.add_argument('output')
    a=sub.add_parser('ocr'); a.add_argument('source'); a.add_argument('detection'); a.add_argument('recognition'); a.add_argument('output')
    a=sub.add_parser('render'); a.add_argument('project'); a.add_argument('output')
    x=p.parse_args()
    if x.cmd=='flux': r=flux_image(x.model,x.prompt,x.output,x.seed,x.reference,x.width,x.height)
    elif x.cmd=='lip': r=musetalk_video(x.checkout,x.video,x.audio,x.output)
    elif x.cmd=='ocr': r=ocr_image(x.source,x.detection,x.recognition,x.output)
    else: r=hyperframes_video(x.project,x.output)
    print(json.dumps(r,ensure_ascii=False,indent=2))

if __name__=='__main__': main()
