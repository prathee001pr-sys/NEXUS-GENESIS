"""Actual Hindi OCR on original printed-text fixture, never on private documents."""
import argparse,json,time,tempfile,unicodedata
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from studio.production import ProductionStudio,digest_file
from studio.runtime import manifest,recognition_metrics
from studio.ocr_runtime import plan,execute,NAMES
from studio.editing import approve_transcript,export_transcript
from studio.documentary import sha

PINS=("0d63e78e2b680928f6b1747d76a08db6e645efb7","99dcce6d196bd4aaf268c7a5c72c3cc9f3ea4932")
EXPECTED="नमस्ते आज मौसम साफ है"
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("det");p.add_argument("rec");p.add_argument("font");p.add_argument("output")
    x=p.parse_args();out=Path(x.output);out.mkdir(exist_ok=False)
    im=Image.new("RGB",(1200,240),"white");font=ImageFont.truetype(x.font,76,layout_engine=ImageFont.Layout.RAQM)
    ImageDraw.Draw(im).text((60,60),EXPECTED,font=font,fill="black",language="hi")
    source=out/"synthetic.png";im.save(source)
    manifests=[manifest(root,"paddleocr","https://huggingface.co/PaddlePaddle/"+name+"/tree/"+rev,"Model card Apache-2.0; synthetic smoke only") for root,name,rev in zip((x.det,x.rec),NAMES,PINS)]
    with tempfile.TemporaryDirectory() as d:
        s=ProductionStudio(Path(d)/"workspace")
        try:
            aid=s.import_media(source,"image")
            p=plan(s,aid,x.det,x.rec,*manifests)
            start=time.monotonic();r=execute(s,x.det,x.rec,*manifests,p,p["sha256"]);elapsed=time.monotonic()-start
            lines=r["body"]["lines"]
            if not lines:raise ValueError("OCR returned no text")
            actual=" ".join(line["text"] for line in lines)
            report={"expected":EXPECTED,"actual":actual,"lines":lines,"metrics":recognition_metrics(EXPECTED,actual,"hi"),
                    "elapsed_seconds":round(elapsed,3),"runtime":p["body"]["runtime"],"models":manifests,
                    "scope":"one original synthetic printed Hindi line; not general OCR or document verification"}
            # Explicit fixture-only approval; do not fabricate a human assessment.
            correction=[line["text"] for line in lines]
            review={"source_record":r["id"],"reviewer":"synthetic fixture only","transcription":correction}
            approve_transcript(s,r["id"],review["reviewer"],correction,sha(review))
            export_transcript(s,r["id"],out/"transcript.txt")
            report["reviewed_export_sha256"]=digest_file(out/"transcript.txt")
            (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
            print(json.dumps({k:v for k,v in report.items() if k!="models"},ensure_ascii=False,indent=2))
        finally:s.db.close()
if __name__=="__main__":main()
