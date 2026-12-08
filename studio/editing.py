"""Non-destructive local image/video editing and reviewed OCR transcription."""
import argparse
import json
import math
import tempfile
from pathlib import Path
from PIL import Image, ImageEnhance, ImageOps

from .production import ProductionStudio, digest_file, probe as media_probe, canonical
from .documentary import sha
from .creative_engines import image_file, ocr_image
from .native_media import run
from .native_attach import existing_slot

SIZES={"vertical":(720,1280),"landscape":(1280,720),"square":(720,720)}
LOOKS={"neutral":"null","warm":"eq=saturation=1.1:contrast=1.05,colorbalance=rs=.04:bs=-.03",
       "mono":"hue=s=0","soft":"eq=contrast=.94:saturation=.92"}

def integer(value,lo,hi):
    if type(value) is not int or not lo<=value<=hi:raise ValueError("integer outside bounds")
    return value

def number(value,lo,hi):
    if type(value) not in (float,int) or not math.isfinite(value) or not lo<=value<=hi:raise ValueError("number outside bounds")
    return value

def image_options(source,options):
    if not isinstance(options,dict) or set(options)!={"crop","rotate","width","height","brightness","contrast","sharpness","grayscale"}:
        raise ValueError("image edit fields mismatch")
    with Image.open(image_file(source)) as original:
        w,h=ImageOps.exif_transpose(original).size
    crop=options["crop"]
    if crop is not None:
        if not isinstance(crop,list) or len(crop)!=4:raise ValueError("crop must be four coordinates")
        x,y,r,b=crop
        integer(x,0,w-1);integer(y,0,h-1);integer(r,x+1,w);integer(b,y+1,h)
    if type(options["rotate"]) is not int or options["rotate"] not in (0,90,180,270):raise ValueError("right-angle rotation required")
    integer(options["width"],16,4096);integer(options["height"],16,4096)
    for k in ("brightness","contrast","sharpness"):number(options[k],.25,3)
    if type(options["grayscale"]) is not bool:raise ValueError("grayscale must be boolean")
    return options

def video_options(asset,options):
    if not isinstance(options,dict) or set(options)!={"start_ms","end_ms","aspect","fit","look","audio"}:
        raise ValueError("video edit fields mismatch")
    duration=float(asset["metadata"]["format"]["duration"])
    if not math.isfinite(duration) or duration<=0:raise ValueError("invalid video duration")
    start=integer(options["start_ms"],0,round(duration*1000))
    end=integer(options["end_ms"],start+200,min(round(duration*1000),start+120000))
    if options["aspect"] not in SIZES or options["fit"] not in ("contain","cover") or options["look"] not in LOOKS:
        raise ValueError("unsupported video settings")
    # Existing movie assembly mixes narration and music independently.
    # No silent carry-over of potentially unlicensed source audio.
    if options["audio"]!="discard":raise ValueError("explicit discard of source audio required")
    if (end-start)%40:raise ValueError("duration must align with 25fps timeline")
    return options

def edit_plan(studio,asset,operation,options):
    source=studio.asset(asset)
    if operation=="image" and source["kind"]=="image":image_options(source["path"],options)
    elif operation=="video" and source["kind"]=="video":video_options(source,options)
    else:raise ValueError("operation and source type mismatch")
    body={"version":1,"source":asset,"source_sha256":source["sha256"],"operation":operation,"options":options}
    return {"body":body,"sha256":sha(body)}

def edit_image(source,options,out):
    image_options(source,options)
    with Image.open(source) as original:
        im=ImageOps.exif_transpose(original).convert("RGB")
    if options["crop"] is not None:im=im.crop(tuple(options["crop"]))
    if options["rotate"]:im=im.rotate(options["rotate"],expand=True)
    im=ImageOps.contain(im,(options["width"],options["height"]),Image.Resampling.LANCZOS)
    canvas=Image.new("RGB",(options["width"],options["height"]),"black")
    canvas.paste(im,((canvas.width-im.width)//2,(canvas.height-im.height)//2))
    im=ImageEnhance.Brightness(canvas).enhance(options["brightness"])
    im=ImageEnhance.Contrast(im).enhance(options["contrast"])
    im=ImageEnhance.Sharpness(im).enhance(options["sharpness"])
    if options["grayscale"]:im=ImageOps.grayscale(im).convert("RGB")
    im.save(out,format="PNG")
    image_file(out)

def edit_video(source,options,out):
    w,h=SIZES[options["aspect"]]
    if options["fit"]=="contain":
        fit=f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2"
    else:
        fit=f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"
    duration=(options["end_ms"]-options["start_ms"])/1000
    run(["ffmpeg","-nostdin","-v","error","-protocol_whitelist","file,pipe",
         "-ss",str(options["start_ms"]/1000),"-i",source,"-map","0:v:0","-an",
         "-vf",fit+",setsar=1,fps=25,"+LOOKS[options["look"]]+",format=yuv420p",
         "-t",str(duration),"-threads","2","-c:v","libx264","-movflags","+faststart",out])
    meta=media_probe(out);v=next(s for s in meta["streams"] if s["codec_type"]=="video")
    if (v["width"],v["height"],v["avg_frame_rate"])!=(w,h,"25/1") or any(s["codec_type"]=="audio" for s in meta["streams"]):
        raise ValueError("video edit output format mismatch")
    if abs(float(meta["format"]["duration"])-duration)>.08:raise ValueError("video edit output timing mismatch")

def table(studio):
    studio.db.execute("""CREATE TABLE IF NOT EXISTS edit_variants(
        id TEXT PRIMARY KEY, plan TEXT NOT NULL, state TEXT NOT NULL,
        asset TEXT REFERENCES media_assets(id), review TEXT)""")
    studio.db.execute("""CREATE TABLE IF NOT EXISTS ocr_transcripts(
        id TEXT PRIMARY KEY, source TEXT NOT NULL REFERENCES media_assets(id),
        payload TEXT NOT NULL, state TEXT NOT NULL, review TEXT)""")

def variant(studio,key):
    table(studio)
    row=studio.db.execute("SELECT plan,state,asset,review FROM edit_variants WHERE id=?",(key,)).fetchone()
    if not row:raise ValueError("unknown edit variant")
    body=json.loads(row[0])
    if sha(body)!=key:raise ValueError("edit plan integrity mismatch")
    return {"id":key,"body":body,"state":row[1],"asset":row[2],"review":json.loads(row[3]) if row[3] else None}

def execute_edit(studio,asset,operation,options,reviewed_sha):
    p=edit_plan(studio,asset,operation,options)
    if p["sha256"]!=reviewed_sha:raise ValueError("edit plan approval mismatch")
    table(studio)
    with studio.db:
        if studio.db.execute("SELECT 1 FROM edit_variants WHERE id=?",(reviewed_sha,)).fetchone():raise ValueError("edit already recorded; inspect status")
        studio.db.execute("INSERT INTO edit_variants VALUES(?,?,'running',NULL,NULL)",(reviewed_sha,canonical(p["body"])))
    try:
        source=studio.asset(asset)
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/("edit.png" if operation=="image" else "edit.mp4")
            (edit_image if operation=="image" else edit_video)(source["path"],options,out)
            if edit_plan(studio,asset,operation,options)["sha256"]!=reviewed_sha:raise ValueError("source changed during edit")
            aid=studio.import_media(out,operation)
        with studio.db:
            changed=studio.db.execute("UPDATE edit_variants SET state='pending',asset=? WHERE id=? AND state='running'",(aid,reviewed_sha)).rowcount
            if changed!=1:raise ValueError("edit state conflict")
    except Exception:
        with studio.db:studio.db.execute("UPDATE edit_variants SET state='needs_review' WHERE id=? AND state='running'",(reviewed_sha,))
        raise
    return {**variant(studio,reviewed_sha),"output_sha256":studio.asset(aid)["sha256"]}

def reviewer_name(value):
    if not isinstance(value,str) or not value.strip() or len(value)>100:raise ValueError("reviewer required")
    return value.strip()

def approve_edit(studio,key,output_sha,reviewer):
    v=variant(studio,key);reviewer=reviewer_name(reviewer)
    if v["state"]!="pending" or studio.asset(v["asset"])["sha256"]!=output_sha:raise ValueError("pending reviewed variant required")
    b=v["body"]
    if edit_plan(studio,b["source"],b["operation"],b["options"])["sha256"]!=key:raise ValueError("source changed")
    review={"reviewer":reviewer,"output_sha256":output_sha}
    with studio.db:
        if studio.db.execute("UPDATE edit_variants SET state='accepted',review=? WHERE id=? AND state='pending'",(canonical(review),key)).rowcount!=1:raise ValueError("edit state conflict")
    return variant(studio,key)

def bind_variant(studio,key,project,number):
    v=variant(studio,key)
    if v["state"]!="accepted" or studio.asset(v["asset"])["sha256"]!=v["review"]["output_sha256"]:raise ValueError("accepted intact edit required")
    b=v["body"]
    if edit_plan(studio,b["source"],b["operation"],b["options"])["sha256"]!=key:raise ValueError("source changed")
    # This is an explicit attachment into an empty slot; never replace an existing shot.
    with studio.db:
        existing_slot(studio,project,number,"visual")
        studio.db.execute("INSERT INTO shot_media VALUES(?,?,'visual',?)",(project,number,v["asset"]))
    return {"project":project,"number":number,"asset":v["asset"],"variant":key}

def transcript(studio,source,detection,recognition, *, model_names=None, runtime_guard=None):
    a=studio.asset(source)
    if a["kind"]!="image":raise ValueError("OCR requires image asset")
    runtime=runtime_guard() if runtime_guard is not None else None
    with tempfile.TemporaryDirectory() as d:
        out=Path(d)/"ocr.json"
        options={"model_names":model_names} if model_names is not None else {}
        receipt=ocr_image(a["path"],detection,recognition,out,**options)
        if out.stat().st_size>8*1024*1024 or digest_file(out)!=receipt["sha256"]:raise ValueError("invalid OCR receipt")
        raw=json.loads(out.read_text(encoding="utf-8"))
    if raw.get("source_sha256")!=a["sha256"] or studio.asset(source)["sha256"]!=a["sha256"]:raise ValueError("OCR source mismatch")
    lines=raw["lines"]
    if not isinstance(lines,list) or len(lines)>10000:raise ValueError("invalid OCR lines")
    for line in lines:
        if set(line)!={"text","confidence"} or not isinstance(line["text"],str) or len(line["text"])>16000:raise ValueError("invalid OCR text")
        number(line["confidence"],0,1)
    body={"source":source,"source_sha256":a["sha256"],"lines":lines,"engine":"PaddleOCR"}
    if runtime_guard is not None:
        if runtime_guard()!=runtime:raise ValueError("OCR runtime changed")
        body["runtime"]=runtime
    key=sha(body);table(studio)
    with studio.db:studio.db.execute("INSERT OR IGNORE INTO ocr_transcripts VALUES(?,?,?,'pending',NULL)",(key,source,canonical(body)))
    return {"id":key,"body":body,"low_confidence_lines":[i+1 for i,l in enumerate(lines) if l["confidence"]<.85],"state":"review_required"}

def get_transcript(studio,key):
    table(studio)
    row=studio.db.execute("SELECT payload,state,review FROM ocr_transcripts WHERE id=?",(key,)).fetchone()
    if not row:raise ValueError("unknown transcript")
    body=json.loads(row[0])
    if sha(body)!=key or studio.asset(body["source"])["sha256"]!=body["source_sha256"]:raise ValueError("OCR record integrity mismatch")
    review=None
    if row[2]:
        envelope=json.loads(row[2]);review=envelope["body"]
        if sha(review)!=envelope["sha256"] or review["source_record"]!=key:raise ValueError("OCR review integrity mismatch")
    return body,row[1],review

def approve_transcript(studio,key,reviewer,corrections,reviewed_sha):
    body,state,_=get_transcript(studio,key);reviewer=reviewer_name(reviewer)
    if state!="pending" or not isinstance(corrections,list) or len(corrections)!=len(body["lines"]):raise ValueError("review every extracted line")
    if any(not isinstance(x,str) or len(x)>16000 or "\x00" in x for x in corrections):raise ValueError("invalid reviewed transcript")
    review={"source_record":key,"reviewer":reviewer,"transcription":corrections}
    if sha(review)!=reviewed_sha:raise ValueError("transcript approval digest mismatch")
    with studio.db:
        if studio.db.execute("UPDATE ocr_transcripts SET state='accepted',review=? WHERE id=? AND state='pending'",(canonical({"body":review,"sha256":reviewed_sha}),key)).rowcount!=1:raise ValueError("transcript state conflict")
    return {"id":key,"review_sha256":reviewed_sha,"state":"accepted"}

def export_transcript(studio,key,output):
    body,state,review=get_transcript(studio,key)
    if state!="accepted":raise ValueError("reviewed transcript required")
    out=Path(output)
    if out.suffix.lower()!=".txt":raise ValueError("plain text transcript required")
    # Deliberately never recreate or alter the original document layout.
    data="OCR TRANSCRIPT — NOT THE ORIGINAL DOCUMENT\nSource SHA-256: "+body["source_sha256"]+"\nReviewer: "+review["reviewer"]+"\n\n"+"\n".join(review["transcription"])+"\n"
    with out.open("x",encoding="utf-8") as f:f.write(data)
    return {"path":str(out),"sha256":digest_file(out),"source_sha256":body["source_sha256"]}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    for cmd in ("plan","execute"):
        a=sub.add_parser(cmd);a.add_argument("asset");a.add_argument("operation",choices=["image","video"]);a.add_argument("options_json")
        if cmd=="execute":a.add_argument("sha256")
    a=sub.add_parser("approve");a.add_argument("id");a.add_argument("output_sha");a.add_argument("reviewer")
    a=sub.add_parser("bind");a.add_argument("id");a.add_argument("project");a.add_argument("number",type=int)
    a=sub.add_parser("status");a.add_argument("id")
    a=sub.add_parser("ocr");a.add_argument("source");a.add_argument("detection");a.add_argument("recognition")
    a=sub.add_parser("ocr-approve");a.add_argument("id");a.add_argument("reviewer");a.add_argument("corrections_json");a.add_argument("sha256")
    a=sub.add_parser("ocr-digest");a.add_argument("id");a.add_argument("reviewer");a.add_argument("corrections_json")
    a=sub.add_parser("ocr-export");a.add_argument("id");a.add_argument("output")
    x=p.parse_args();s=ProductionStudio(x.root)
    try:
        if x.cmd in ("plan","execute"):
            options=json.loads(Path(x.options_json).read_text())
            r=edit_plan(s,x.asset,x.operation,options) if x.cmd=="plan" else execute_edit(s,x.asset,x.operation,options,x.sha256)
        elif x.cmd=="approve":r=approve_edit(s,x.id,x.output_sha,x.reviewer)
        elif x.cmd=="bind":r=bind_variant(s,x.id,x.project,x.number)
        elif x.cmd=="status":r=variant(s,x.id)
        elif x.cmd=="ocr":r=transcript(s,x.source,x.detection,x.recognition)
        elif x.cmd=="ocr-approve":r=approve_transcript(s,x.id,x.reviewer,json.loads(Path(x.corrections_json).read_text()),x.sha256)
        elif x.cmd=="ocr-digest":
            get_transcript(s,x.id)
            r={"sha256":sha({"source_record":x.id,"reviewer":reviewer_name(x.reviewer),"transcription":json.loads(Path(x.corrections_json).read_text())})}
        else:r=export_transcript(s,x.id,x.output)
        print(json.dumps(r,ensure_ascii=False,indent=2))
    finally:s.db.close()
if __name__=="__main__":main()
