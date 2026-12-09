"""Staged target-host acceptance using the existing native engine adapters.

Run each stage in its compatible local Python environment. No model download,
service provisioning, public upload, automatic retries or production approval.
"""
import argparse
import json
import math
import tempfile
import time
from pathlib import Path
from . import runtime, motion_review, cinematic_readiness as cr
from . import native_media, creative_engines, engine_acceptance
from .production import digest_file, probe

PROMPT="Original fictional adult actor in a charcoal jacket turns slowly toward a window, subtle natural movement, stationary camera, daylight."

def gpu():
    r=runtime.cuda_probe()
    if not (r.get("available") and r.get("compute_pass") and r.get("bf16")):
        raise RuntimeError("actual CUDA BF16 computation required")
    return r

def media(path,kind):
    p=native_media.file_input(path)
    native_media.probe(p,kind)
    m=probe(p)
    duration=float(m["format"]["duration"])
    if not math.isfinite(duration) or not 0<duration<=120:raise ValueError("bounded media duration required")
    streams=m["streams"]
    return {"sha256":digest_file(p),"seconds":duration,
            "video":any(x["codec_type"]=="video" for x in streams),
            "audio":any(x["codec_type"]=="audio" for x in streams)}

def stage_plan(engine,root,manifest,checkout=None,image=None,video=None,audio=None,seed=7):
    if engine not in ("flux","wan","musetalk"):raise ValueError("unknown GPU stage")
    if type(seed) is not int or not 0<=seed<2**31:raise ValueError("invalid seed")
    inventory=runtime.verify_manifest(root,manifest,manifest["sha256"],engine)
    source=None;inputs={}
    if engine=="flux":
        if any(x is not None for x in (checkout,image,video,audio)):raise ValueError("unexpected FLUX input")
        config=runtime.model_file(root,inventory,"model_index.json")
        if json.loads(config.read_text())["_class_name"]!="Flux2KleinPipeline":raise ValueError("FLUX Klein snapshot required")
    else:
        if checkout is None:raise ValueError("reviewed upstream checkout required")
        source=motion_review.source_identity(checkout,engine)
        if engine=="wan":
            if image is None or video is not None or audio is not None:raise ValueError("one reviewed image required")
            inputs["image"]=digest_file(creative_engines.image_file(image))
        else:
            if Path(root).resolve()!= (Path(checkout)/"models").resolve():raise ValueError("MuseTalk reviewed models directory required")
            if video is None or audio is None or image is not None:raise ValueError("video and dialogue audio required")
            inputs={"video":media(video,"video"),"audio":media(audio,"audio")}
            if abs(inputs["video"]["seconds"]-inputs["audio"]["seconds"])>.08:
                raise ValueError("video and audio duration must match")
    return cr.record({"engine":engine,"manifest_sha256":manifest["sha256"],"source":source,
                      "inputs":inputs,"seed":seed,"prompt":PROMPT if engine=="wan" else None,
                      "scope":"technical sample only; human quality review separate"})

def execute(engine,root,manifest,review,key,output,checkout=None,image=None,video=None,audio=None):
    b=cr.verify(review,key)
    args=(engine,root,manifest,checkout,image,video,audio,b["seed"])
    if stage_plan(*args)!=review:raise ValueError("GPU stage plan changed")
    hw=gpu()
    dest=native_media.new_output(output,".png" if engine=="flux" else ".mp4")
    start=time.monotonic()
    with tempfile.TemporaryDirectory() as d:
        tmp=Path(d)/dest.name
        if engine=="flux":
            receipt=runtime.flux_smoke(root,manifest,manifest["sha256"],tmp,b["seed"])
            expected=receipt["output_sha256"]
            from PIL import Image
            with Image.open(creative_engines.image_file(tmp)) as im:
                if im.size!=(256,256):raise ValueError("FLUX smoke dimensions mismatch")
                metrics={"width":im.width,"height":im.height}
        elif engine=="wan":
            receipt=native_media.wan_video(checkout,root,image,PROMPT,tmp,b["seed"])
            expected=receipt["sha256"];metrics=media(tmp,"video")
            if metrics["seconds"]<1:raise ValueError("motion smoke too short")
        else:
            receipt=creative_engines.musetalk_video(checkout,video,audio,tmp)
            expected=receipt["sha256"];metrics=media(tmp,"video")
            if not metrics["audio"] or abs(metrics["seconds"]-b["inputs"]["video"]["seconds"])>.15:
                raise ValueError("lip-sync output duration or audio mismatch")
        if digest_file(tmp)!=expected:raise ValueError("engine output digest mismatch")
        if stage_plan(*args)!=review:raise ValueError("GPU stage plan changed during inference")
        native_media.publish(tmp,dest)
    return cr.record({"engine":engine,"plan_sha256":key,"output_sha256":digest_file(dest),
                      "metrics":metrics,"cuda":hw,"elapsed_seconds":round(time.monotonic()-start,3),
                      "scope":"adapter executed on target host; artistic quality and rights not certified"})

def inspect(root):
    r=runtime.preflight(root)
    return {"runtime":r,"gpu_compute_ready":all(r["cuda"].get(x) for x in ("available","compute_pass","bf16")),
            "next":["verify exact model manifests","execute FLUX smoke","execute Wan smoke in compatible environment",
                    "execute MuseTalk smoke with reviewed dialogue","review outputs independently"],
            "neural_production_ready":False,"scope":"host discovery, not inference acceptance"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("inspect");a.add_argument("root",default=".",nargs="?")
    for cmd in ("plan","execute"):
        a=sub.add_parser(cmd);a.add_argument("engine",choices=["flux","wan","musetalk"]);a.add_argument("root");a.add_argument("manifest")
        for opt in ("checkout","image","video","audio"):a.add_argument("--"+opt)
        if cmd=="plan":a.add_argument("--seed",type=int,default=7)
        else:a.add_argument("record");a.add_argument("sha256");a.add_argument("output")
    x=p.parse_args()
    def read(path):return json.loads(Path(path).read_text(encoding="utf-8"))
    if x.cmd=="inspect":r=inspect(x.root)
    else:
        m=read(x.manifest);args=(x.checkout,x.image,x.video,x.audio)
        if x.cmd=="plan":r=stage_plan(x.engine,x.root,m,*args,x.seed)
        else:r=execute(x.engine,x.root,m,read(x.record),x.sha256,x.output,*args)
    print(json.dumps(r,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
