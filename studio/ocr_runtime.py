"""Explicit local Hindi OCR with reviewed source and complete model manifests."""
import argparse,json
from pathlib import Path
from .production import ProductionStudio
from .runtime import verify_manifest,version
from .documentary import sha
from .editing import transcript

NAMES=("PP-OCRv5_mobile_det","devanagari_PP-OCRv5_mobile_rec")

def plan(s,asset,det,rec,det_manifest,rec_manifest):
    a=s.asset(asset)
    if a["kind"]!="image":raise ValueError("image asset required")
    for root,record,name in ((det,det_manifest,NAMES[0]),(rec,rec_manifest,NAMES[1])):
        body=verify_manifest(root,record,record["sha256"],"paddleocr")
        if not {"inference.json","inference.pdiparams","inference.yml"}<=set(body["files"]):
            raise ValueError("incomplete PaddleOCR model directory")
        if not body["source"].startswith("https://huggingface.co/PaddlePaddle/"+name+"/"):
            raise ValueError("reviewed official model source required")
    body={"version":1,"asset":asset,"source_sha256":a["sha256"],"det_sha256":det_manifest["sha256"],
          "rec_sha256":rec_manifest["sha256"],"models":list(NAMES),"runtime":{"paddleocr":version("paddleocr"),"paddlepaddle":version("paddlepaddle")},
          "scope":"read-only text recognition; human review required"}
    return {"body":body,"sha256":sha(body)}

def execute(s,det,rec,det_manifest,rec_manifest,record,approved):
    if not isinstance(record,dict) or set(record)!={"body","sha256"} or record["sha256"]!=approved or sha(record["body"])!=approved:
        raise ValueError("OCR approval mismatch")
    args=(s,record["body"]["asset"],det,rec,det_manifest,rec_manifest)
    def guard():
        current=plan(*args)
        if current!=record:raise ValueError("OCR reviewed input changed")
        return current
    guard()
    if not all(record["body"]["runtime"].values()):raise RuntimeError("local PaddleOCR runtime missing")
    return transcript(s,record["body"]["asset"],det,rec,model_names=NAMES,runtime_guard=guard)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    for cmd in ("plan","execute"):
        a=sub.add_parser(cmd)
        if cmd=="plan":a.add_argument("asset")
        else:a.add_argument("plan_json");a.add_argument("sha256")
        a.add_argument("det");a.add_argument("rec");a.add_argument("det_manifest");a.add_argument("rec_manifest")
    x=p.parse_args();s=ProductionStudio(x.root)
    def read(path):return json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        dm,rm=read(x.det_manifest),read(x.rec_manifest)
        if x.cmd=="plan":r=plan(s,x.asset,x.det,x.rec,dm,rm)
        else:r=execute(s,x.det,x.rec,dm,rm,read(x.plan_json),x.sha256)
        print(json.dumps(r,ensure_ascii=False,indent=2))
    finally:s.db.close()
if __name__=="__main__":main()
