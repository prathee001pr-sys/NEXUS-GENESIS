"""Opt-in, model-bound cinematic motion generation and human review.

Reuses the existing cinematic take workflow. No automatic model installation,
remote inference, or automated claims of actor identity or lip-sync accuracy.
"""
import argparse
import json
import math
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw

from .documentary import sha
from .production import ProductionStudio, digest_file, probe as media_probe
from .runtime import verify_manifest, cuda_probe
from .native_media import run, new_output
from .native_attach import existing_slot
from . import cinematic

PINS={"wan":("https://github.com/Wan-Video/Wan2.2.git","1ea34ff48f87168174e12956e200b1d908b1c5ff"),
      "musetalk":("https://github.com/TMElyralab/MuseTalk.git","c7513c27150a86d8c11222a5058940269fd06196")}

def source_identity(checkout,engine):
    p=Path(checkout).resolve(strict=True)
    def git(*args):
        return subprocess.run(["git","-C",str(p),*args],check=True,capture_output=True,text=True,timeout=30).stdout.strip()
    url,commit=PINS[engine]
    if Path(git("rev-parse","--show-toplevel")).resolve()!=p or git("remote","get-url","origin")!=url or git("rev-parse","HEAD")!=commit or git("status","--porcelain","--untracked-files=no"):
        raise ValueError("exact clean tracked upstream source required")
    return {"engine":engine,"origin":url,"commit":commit}

def runtime_binding(checkout,checkpoint,wan_manifest,muse=None,muse_manifest=None):
    source=source_identity(checkout,"wan")
    verify_manifest(checkpoint,wan_manifest,wan_manifest["sha256"],"wan")
    result={"wan":source,"wan_model_sha256":wan_manifest["sha256"],"musetalk":None}
    if muse is not None:
        if muse_manifest is None:raise ValueError("MuseTalk model manifest required")
        result["musetalk"]=source_identity(muse,"musetalk")
        verify_manifest(Path(muse)/"models",muse_manifest,muse_manifest["sha256"],"musetalk")
        result["musetalk"]["model_sha256"]=muse_manifest["sha256"]
    elif muse_manifest is not None:raise ValueError("unused MuseTalk manifest")
    return result

def frame_fit(source,out,duration):
    frames=round(duration*25)
    if not 1<=frames<=3000 or abs(frames/25-duration)>1e-7:raise ValueError("25 fps shot duration required")
    # Decode actual frames, do not pad short generation by freezing the final frame.
    run(["ffmpeg","-nostdin","-v","error","-protocol_whitelist","file,pipe","-i",source,
         "-map","0:v:0","-an","-vf",f"fps=25,trim=end_frame={frames},setpts=PTS-STARTPTS",
         "-c:v","libx264","-threads","2","-pix_fmt","yuv420p",out])
    meta=media_probe(out)
    v=next(x for x in meta["streams"] if x["codec_type"]=="video")
    if v["avg_frame_rate"]!="25/1" or int(v.get("nb_frames",0))!=frames:
        raise ValueError("motion has insufficient frames or invalid timing")
    if abs(float(meta["format"]["duration"])-duration)>.041:raise ValueError("motion duration mismatch")

def plan(studio,key,checkout,checkpoint,wan_manifest,seed,look="neutral",muse=None,muse_manifest=None):
    take=cinematic.get_take(studio,key)
    if take["kind"]!="keyframe" or take["state"]!="accepted":raise ValueError("accepted keyframe required")
    if type(seed) is not int or not 0<=seed<2**31 or look not in cinematic.LOOKS:raise ValueError("invalid seed or look")
    p,n=take["project"],take["number"]
    shot=cinematic.review_plan(studio,p,n,take["plan_sha"])
    existing_slot(studio,p,n,"visual")
    a=studio.asset(take["asset"])
    if a["sha256"]!=take["receipt"]["sha256"]:raise ValueError("keyframe integrity mismatch")
    narration=None
    if muse is not None:
        speakers={x["speaker"] for x in shot["shot"]["dialogue"]}
        if len(shot["shot"]["characters"])!=1 or speakers!=set(shot["shot"]["characters"]):raise ValueError("single visible speaker required")
        aid=cinematic.bound_narration(studio,p,n)
        if not aid:raise ValueError("bound narration required")
        speech=studio.asset(aid)
        length=float(speech["metadata"]["format"]["duration"])
        if not math.isfinite(length) or abs(length-shot["shot"]["duration"])>.041:raise ValueError("narration must match shot duration; use timed voice workflow")
        narration={"asset":aid,"sha256":speech["sha256"]}
    body={"version":1,"keyframe":key,"shot_plan":take["plan_sha"],"keyframe_sha256":a["sha256"],
          "runtime":runtime_binding(checkout,checkpoint,wan_manifest,muse,muse_manifest),
          "seed":seed,"look":look,"narration":narration}
    return {"body":body,"sha256":sha(body)}

def generate(studio,record,reviewed_sha,checkout,checkpoint,wan_manifest,muse=None,muse_manifest=None):
    if not isinstance(record,dict) or set(record)!={"body","sha256"} or record["sha256"]!=reviewed_sha or sha(record["body"])!=reviewed_sha:
        raise ValueError("motion approval mismatch")
    b=record["body"]
    args=(studio,b["keyframe"],checkout,checkpoint,wan_manifest,b["seed"],b["look"],muse,muse_manifest)
    if plan(*args)!=record:raise ValueError("motion plan changed")
    hw=cuda_probe()
    if not (hw.get("available") and hw.get("compute_pass") and hw.get("bf16")):raise RuntimeError("actual CUDA BF16 computation required")
    def guard():
        if plan(*args)!=record:raise ValueError("motion plan changed during generation")
        return {"plan_sha256":reviewed_sha,**b["runtime"]}
    return cinematic.motion(studio,b["keyframe"],b["shot_plan"],checkout,checkpoint,b["seed"],b["look"],muse,
                            runtime_guard=guard,frame_fit=frame_fit)

def contact_sheet(studio,take_id,output):
    import cv2
    t=cinematic.get_take(studio,take_id)
    if t["kind"]!="motion" or t["state"] not in ("pending","accepted"):raise ValueError("reviewable motion required")
    asset=studio.asset(t["asset"])
    if asset["sha256"]!=t["receipt"]["sha256"]:raise ValueError("take digest mismatch")
    key=cinematic.get_take(studio,t["request"]["keyframe"])
    still=studio.asset(key["asset"])
    if still["sha256"]!=t["receipt"]["keyframe_sha256"]:raise ValueError("keyframe digest mismatch")
    canvas=Image.new("RGB",(900,680),"#18202b")
    draw=ImageDraw.Draw(canvas)
    draw.text((16,10),"GENESIS / Motion review / sparse samples, not identity or lip-sync measurement",fill="white")
    def tile(im,i,label):
        x=(i%3)*300;y=32+(i//3)*216
        im.thumbnail((288,188))
        canvas.paste(im,(x+(300-im.width)//2,y+(188-im.height)//2))
        draw.text((x+10,y+192),label,fill="white")
    with Image.open(still["path"]) as im:tile(im.convert("RGB"),0,"Approved keyframe")
    cap=cv2.VideoCapture(str(asset["path"]))
    times=[]
    try:
        total=int(cap.get(cv2.CAP_PROP_FRAME_COUNT));fps=cap.get(cv2.CAP_PROP_FPS)
        if total<1 or not math.isfinite(fps) or fps<=0:raise ValueError("invalid review video")
        for i in range(8):
            index=round(i*(total-1)/7)
            cap.set(cv2.CAP_PROP_POS_FRAMES,index);ok,bgr=cap.read()
            if not ok:raise ValueError("review frame decode failed")
            sec=round(index/fps,3);times.append(sec)
            tile(Image.fromarray(cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB)),i+1,f"{sec:.3f} s")
    finally:cap.release()
    dest=new_output(output,".png")
    with dest.open("xb") as f:canvas.save(f,format="PNG")
    return {"take":take_id,"asset_sha256":asset["sha256"],"sheet_sha256":digest_file(dest),"times":times}

def review_plan(studio,take_id,reviewer,checks,note):
    t=cinematic.get_take(studio,take_id)
    if t["kind"]!="motion" or t["state"]!="pending" or not t["request"].get("runtime"):raise ValueError("verified pending motion required")
    a=studio.asset(t["asset"])
    if a["sha256"]!=t["receipt"]["sha256"]:raise ValueError("take digest mismatch")
    if not isinstance(reviewer,str) or not reviewer.strip() or len(reviewer)>100 or not isinstance(note,str) or not note.strip() or len(note)>2000:raise ValueError("reviewer and review note required")
    required={"identity","continuity","acting","camera","timing","lip_sync"}
    if not isinstance(checks,dict) or set(checks)!=required:raise ValueError("all six review checks required")
    for k,v in checks.items():
        expected="not_applicable" if k=="lip_sync" and not t["request"]["lip_sync"] else "pass"
        if v!=expected:raise ValueError("operator quality veto: "+k)
    b={"take":take_id,"asset_sha256":a["sha256"],"reviewer":reviewer.strip(),"checks":checks,"note":note.strip(),
       "scope":"operator assessment, not automated creative quality measurement"}
    return {"body":b,"sha256":sha(b)}

def validate_review(studio,take,record):
    if not isinstance(record,dict) or set(record)!={"body","sha256"}:raise ValueError("explicit operator motion review required")
    b=record["body"]
    if review_plan(studio,take,b["reviewer"],b["checks"],b["note"])!=record:raise ValueError("motion review digest mismatch")

def accept(studio,take,record,reviewed_sha):
    if record.get("sha256")!=reviewed_sha:raise ValueError("motion review approval mismatch")
    validate_review(studio,take,record)
    return cinematic.accept(studio,take,record["body"]["asset_sha256"],operator_review=record)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    for cmd in ("plan","generate"):
        a=sub.add_parser(cmd)
        if cmd=="plan":
            a.add_argument("keyframe");a.add_argument("--seed",type=int,required=True);a.add_argument("--look",choices=cinematic.LOOKS,default="neutral")
        else:a.add_argument("plan_json");a.add_argument("sha256")
        a.add_argument("checkout");a.add_argument("checkpoint");a.add_argument("wan_manifest");a.add_argument("--muse");a.add_argument("--muse-manifest")
    a=sub.add_parser("sheet");a.add_argument("take");a.add_argument("output")
    a=sub.add_parser("review");a.add_argument("take");a.add_argument("reviewer");a.add_argument("checks_json");a.add_argument("note")
    a=sub.add_parser("accept");a.add_argument("take");a.add_argument("review_json");a.add_argument("sha256")
    x=p.parse_args();s=ProductionStudio(x.root)
    def read(p):return json.loads(Path(p).read_text())
    try:
        if x.cmd in ("plan","generate"):
            wan=read(x.wan_manifest);muse=read(x.muse_manifest) if x.muse_manifest else None
            if x.cmd=="plan":r=plan(s,x.keyframe,x.checkout,x.checkpoint,wan,x.seed,x.look,x.muse,muse)
            else:r=generate(s,read(x.plan_json),x.sha256,x.checkout,x.checkpoint,wan,x.muse,muse)
        elif x.cmd=="sheet":r=contact_sheet(s,x.take,x.output)
        elif x.cmd=="review":r=review_plan(s,x.take,x.reviewer,read(x.checks_json),x.note)
        else:r=accept(s,x.take,read(x.review_json),x.sha256)
        print(json.dumps(r,ensure_ascii=False,indent=2))
    finally:s.db.close()
if __name__=="__main__":main()
