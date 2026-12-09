"""Local runtime preflight and real, explicit model smoke tests.

A checksum manifest is an operator-reviewed inventory, not proof of licensing,
security or model performance. No downloads, arbitrary commands or hosted fallback.
"""
import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

from .documentary import sha
from .native_media import whisper_subtitles, new_output, publish
from .creative_engines import flux_image, ocr_image
from .voice import synthesize
from .production import digest_file

ENGINES={"whisper","flux","piper","wan","musetalk","paddleocr","ace-step","ollama","comfyui"}
MAX_FILES=10000
MAX_BYTES=200*1024**3
HASH=re.compile(r"^[0-9a-f]{64}$")

def file_inventory(root):
    root=Path(root)
    if root.is_symlink() or not root.is_dir():raise ValueError("materialized local model directory required")
    files={};total=0
    for directory,dirs,names in os.walk(root,followlinks=False):
        for name in dirs:
            p=Path(directory)/name
            if p.is_symlink() or name==".git":raise ValueError("symlink or repository metadata in model directory")
        for name in sorted(names):
            p=Path(directory)/name
            if p.is_symlink() or not p.is_file():raise ValueError("regular model files required")
            rel=p.relative_to(root).as_posix()
            size=p.stat().st_size;total+=size
            if len(files)>=MAX_FILES or total>MAX_BYTES:raise ValueError("model inventory exceeds limits")
            files[rel]={"bytes":size,"sha256":digest_file(p)}
    if not files or not total:raise ValueError("nonempty model inventory required")
    return files

def manifest(root,engine,source,license_note):
    if engine not in ENGINES:raise ValueError("unknown engine")
    if not isinstance(source,str) or not source.startswith("https://") or len(source)>2000:raise ValueError("reviewed HTTPS source required")
    if not isinstance(license_note,str) or not license_note.strip() or len(license_note)>2000:raise ValueError("model license review note required")
    body={"version":1,"engine":engine,"source":source,"license_note":license_note,"files":file_inventory(root)}
    return {"body":body,"sha256":sha(body)}

def verify_manifest(root,record,reviewed_sha,engine=None):
    if not isinstance(record,dict) or set(record)!={"body","sha256"} or record["sha256"]!=reviewed_sha or sha(record["body"])!=reviewed_sha:
        raise ValueError("model manifest approval mismatch")
    b=record["body"]
    if set(b)!={"version","engine","source","license_note","files"} or b["version"]!=1 or (engine is not None and b["engine"]!=engine):
        raise ValueError("model manifest engine or schema mismatch")
    current=manifest(root,b["engine"],b["source"],b["license_note"])
    if current!=record:raise ValueError("model inventory changed")
    return b

def version(name):
    try:return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:return None

def cuda_probe():
    # Isolate import/runtime errors in a short-lived process. Actually execute
    # a tiny CUDA operation, not just test whether torch is installed.
    program="""import json,torch
r={'torch':torch.__version__,'cuda_build':torch.version.cuda,'available':torch.cuda.is_available()}
if r['available']:
    r['devices']=torch.cuda.device_count()
    r['name']=torch.cuda.get_device_name(0)
    free,total=torch.cuda.mem_get_info(0)
    r['free_bytes']=free
    r['total_bytes']=total
    r['bf16']=bool(torch.cuda.is_bf16_supported())
    x=torch.ones((32,32),device='cuda:0')
    r['compute_pass']=bool((x@x).sum().item()==32768)
    if r['bf16']:
        y=torch.ones((32,32),device='cuda:0',dtype=torch.bfloat16)
        z=y@y
        r['bf16']=bool(z.dtype==torch.bfloat16 and z.float().sum().item()==32768)
print(json.dumps(r))"""
    if version("torch") is None:return {"available":False,"reason":"torch not installed"}
    try:
        r=subprocess.run([sys.executable,"-c",program],check=True,capture_output=True,text=True,timeout=45)
        data=json.loads(r.stdout)
        if not isinstance(data,dict):raise ValueError("invalid CUDA probe")
        return data
    except (OSError,subprocess.SubprocessError,ValueError):
        return {"available":False,"reason":"CUDA probe failed"}

def preflight(root):
    path=Path(root).resolve(strict=True)
    return {"python":platform.python_version(),"platform":platform.system(),"architecture":platform.machine(),
            "cpu_count":os.cpu_count(),"disk_free_bytes":shutil.disk_usage(path).free,
            "binaries":{n:bool(shutil.which(n)) for n in ("ffmpeg","ffprobe","git","nvidia-smi","espeak-ng","espeak","piper","ollama","hyperframes")},
            "packages":{n:version(n) for n in ("torch","diffusers","accelerate","safetensors","openai-whisper","paddleocr","paddlepaddle","Pillow","opencv-python-headless")},
            "cuda":cuda_probe(),"scope":"hardware/runtime probe only; real model inference not established"}

def model_file(root,b,name):
    if not isinstance(name,str) or name not in b["files"]:raise ValueError("model file must be in reviewed inventory")
    # Membership in the scanned, regular-file inventory prevents path traversal.
    return Path(root)/name

def check_srt(path):
    text=Path(path).read_text(encoding="utf-8")
    if len(text)>100000:raise ValueError("unexpected smoke transcript size")
    lines=[x.strip() for x in text.splitlines() if x.strip() and not x.strip().isdigit() and "-->" not in x]
    if not lines or not any(re.search(r"\w",line) for line in lines):raise ValueError("empty smoke transcript")
    return " ".join(lines)

def normalized_words(value):
    # Keep combining marks (including Devanagari vowel signs); strip punctuation.
    value=unicodedata.normalize("NFC",value).casefold()
    return "".join(c if unicodedata.category(c)[0] in ("L","M","N") else " " for c in value).split()

def recognition_metrics(expected,transcript,language):
    a,b=normalized_words(expected),normalized_words(transcript)
    if not a or len(a)>1000 or len(b)>2000:raise ValueError("bounded recognition reference required")
    row=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        nxt=[i]
        for j,y in enumerate(b,1):nxt.append(min(row[j]+1,nxt[-1]+1,row[j-1]+(x!=y)))
        row=nxt
    errors=row[-1];wer=errors/len(a)
    letters=[c for c in transcript if unicodedata.category(c).startswith("L")]
    devanagari=sum("\u0900"<=c<="\u097f" for c in letters)/max(1,len(letters))
    script_pass=language!="hi" or devanagari>=.8
    return {"word_error_rate":round(wer,4),"word_errors":errors,"reference_words":len(a),
            "devanagari_letter_fraction":round(devanagari,4),"script_pass":script_pass,
            "sample_quality_pass":wer<=.25 and script_pass,"scope":"one synthetic phrase only; not general accuracy"}

def whisper_smoke(root,record,reviewed_sha,weights,output,language="en"):
    b=verify_manifest(root,record,reviewed_sha,"whisper")
    model=model_file(root,b,weights)
    if model.suffix!=".pt":raise ValueError("Whisper .pt checkpoint required")
    if language not in ("en","hi"):raise ValueError("smoke language must be en or hi")
    dest=new_output(output,".srt")
    phrase="The blue sky is clear today. This is a local speech recognition test." if language=="en" else "नमस्ते। आज मौसम साफ है। यह आवाज पहचानने की परीक्षा है।"
    start=time.monotonic()
    with tempfile.TemporaryDirectory() as d:
        work=Path(d);audio=work/"speech.wav";out=work/"result.srt"
        synthesize(phrase,{"engine":"espeak","voice":language,"direction":"neutral"},audio)
        whisper_subtitles(audio,model,out,language)
        transcript=check_srt(out)
        verify_manifest(root,record,reviewed_sha,"whisper")
        publish(out,dest)
    return {"engine":"Whisper","execution":"real adapter invocation","device":"cpu","manifest_sha256":reviewed_sha,
            "model_sha256":b["files"][weights]["sha256"],"output_sha256":digest_file(dest),"language":language,
            "expected":phrase,"transcript":transcript,"elapsed_seconds":round(time.monotonic()-start,3),
            "metrics":recognition_metrics(phrase,transcript,language),
            "quality":"nonempty timed transcript; recognition accuracy not certified"}

def flux_smoke(root,record,reviewed_sha,output,seed=7):
    b=verify_manifest(root,record,reviewed_sha,"flux")
    model_file(root,b,"model_index.json")
    cuda=cuda_probe()
    if not (cuda.get("available") and cuda.get("compute_pass") and cuda.get("bf16")):
        raise RuntimeError("verified CUDA/BF16 compute required; no CPU or remote fallback")
    dest=new_output(output,".png");start=time.monotonic()
    with tempfile.TemporaryDirectory() as d:
        out=Path(d)/"smoke.png"
        r=flux_image(root,"Original still life of a blue ceramic cup on a wooden table, daylight",out,seed,width=256,height=256)
        if digest_file(out)!=r["sha256"]:raise ValueError("image smoke output mismatch")
        verify_manifest(root,record,reviewed_sha,"flux");publish(out,dest)
    return {"engine":"FLUX.2 Klein","execution":"real adapter invocation","manifest_sha256":reviewed_sha,
            "output_sha256":digest_file(dest),"width":256,"height":256,"seed":seed,
            "elapsed_seconds":round(time.monotonic()-start,3),"cuda":cuda,"quality":"technical smoke only"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("preflight");a.add_argument("--root",default=".")
    a=sub.add_parser("manifest");a.add_argument("root");a.add_argument("engine",choices=sorted(ENGINES));a.add_argument("source");a.add_argument("license_note")
    for cmd in ("verify","whisper-smoke","flux-smoke"):
        a=sub.add_parser(cmd);a.add_argument("root");a.add_argument("manifest_json");a.add_argument("sha256")
        if cmd!="verify":
            a.add_argument("output");a.add_argument("--receipt")
        if cmd=="whisper-smoke":a.add_argument("--weights",default="tiny.pt");a.add_argument("--language",choices=["en","hi"],default="en")
        if cmd=="flux-smoke":a.add_argument("--seed",type=int,default=7)
    x=p.parse_args()
    if x.cmd=="preflight":r=preflight(x.root)
    elif x.cmd=="manifest":r=manifest(x.root,x.engine,x.source,x.license_note)
    else:
        record=json.loads(Path(x.manifest_json).read_text())
        if x.cmd=="verify":verify_manifest(x.root,record,x.sha256);r={"status":"inventory_verified","sha256":x.sha256}
        elif x.cmd=="whisper-smoke":r=whisper_smoke(x.root,record,x.sha256,x.weights,x.output,x.language)
        else:r=flux_smoke(x.root,record,x.sha256,x.output,x.seed)
    serialized=json.dumps(r,ensure_ascii=False,indent=2)
    if getattr(x,"receipt",None):
        with new_output(x.receipt,".json").open("x",encoding="utf-8") as handle:handle.write(serialized+"\n")
    print(serialized)
if __name__=="__main__":main()
