"""Reuse installed OpenCV for descriptive visual diagnostics, not identity or aesthetics scoring."""
import math
from pathlib import Path
from .production import digest_file,probe

def inspect_video(path,samples=16):
    import cv2
    import numpy as np
    if type(samples) is not int or not 2<=samples<=64:raise ValueError('sample count must be 2–64')
    path=Path(path);meta=probe(path)
    video=next((s for s in meta.get('streams',[]) if s.get('codec_type')=='video'),None)
    duration=float(meta.get('format',{}).get('duration',0))
    if not video or not math.isfinite(duration) or not 0<duration<=10800:raise ValueError('valid video required')
    cap=cv2.VideoCapture(str(path));frames=[];prev=None
    try:
        if not cap.isOpened():raise ValueError('cannot decode video')
        for i in range(samples):
            sec=duration*(i+.5)/samples
            cap.set(cv2.CAP_PROP_POS_MSEC,sec*1000);ok,bgr=cap.read()
            if not ok:continue
            gray=cv2.cvtColor(cv2.resize(bgr,(320,180),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
            mean=float(gray.mean());black=float(np.mean(gray<=16));sharpness=float(cv2.Laplacian(gray,cv2.CV_64F).var())
            change=None if prev is None else float(cv2.absdiff(gray,prev).mean())
            frames.append({'time_seconds':round(sec,3),'mean_luma':round(mean,3),'dark_pixel_fraction':round(black,5),'laplacian_variance':round(sharpness,3),'sample_change':None if change is None else round(change,3)})
            prev=gray
    finally:cap.release()
    if not frames:raise ValueError('no decodable sample')
    flags=[]
    if len(frames)<samples:flags.append('some samples could not be decoded')
    if any(f['dark_pixel_fraction']>=.98 for f in frames):flags.append('near-black sampled frame; inspect intent')
    if len(frames)>1 and all(f['sample_change']<=.1 for f in frames[1:]):flags.append('sampled frames nearly static; inspect intent')
    return {'sha256':digest_file(path),'duration_seconds':duration,'width':video['width'],'height':video['height'],'frame_rate':video.get('avg_frame_rate'),'samples_requested':samples,'samples_decoded':len(frames),'frames':frames,'review_flags':flags,'limitations':'Sparse samples only; cuts and intended dark/static shots may be valid. No face identity, acting, lip-sync, realism or overall creative quality score.'}
