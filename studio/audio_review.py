"""Measured audio review and non-destructive mastering for local production."""
import argparse,json,math,tempfile,wave
from pathlib import Path
from .production import ProductionStudio,digest_file
from .documentary import sha
from .native_media import run,new_output,publish
from .runtime import recognition_metrics,check_srt
from .voice import synthesize,profile
from .soundtrack import song_status,verify_song

def measure(source):
    import numpy as np
    with tempfile.TemporaryDirectory() as d:
        pcm=Path(d)/"analysis.wav"
        run(["ffmpeg","-nostdin","-v","error","-protocol_whitelist","file,pipe","-i",source,
             "-map","0:a:0","-t","601","-ar","48000","-ac","2","-c:a","pcm_s16le",pcm])
        with wave.open(str(pcm),"rb") as w:
            frames=w.getnframes()
            if not 0<frames<=600*48000:raise ValueError("bounded audio duration required")
            peak=0.;energy=0.;clips=0;active=0;count=0
            while data:=w.readframes(48000):
                x=np.frombuffer(data,dtype="<i2").astype(np.float64)/32768
                peak=max(peak,float(np.max(np.abs(x))))
                energy+=float(np.sum(x*x));clips+=int(np.sum(np.abs(x)>=32767/32768))
                active+=int(np.sum(np.abs(x)>.003));count+=len(x)
    return {"seconds":frames/48000,"frames":frames,"peak_dbfs":round(20*math.log10(max(peak,1e-10)),3),
            "rms_dbfs":round(10*math.log10(max(energy/count,1e-20)),3),"clipped_samples":clips,
            "active_fraction":round(active/count,6),"scope":"decoded stereo sample metrics; not true peak, LUFS or perceptual quality"}

def master(source,output):
    dest=new_output(output,".wav");before=digest_file(source);a=measure(source)
    if a["active_fraction"]<.001:raise ValueError("silent audio rejected")
    with tempfile.TemporaryDirectory() as d:
        tmp=Path(d)/"master.wav"
        run(["ffmpeg","-nostdin","-v","error","-protocol_whitelist","file,pipe","-i",source,
             "-map","0:a:0","-af","loudnorm=I=-16:TP=-1.5:LRA=11","-ar","48000","-ac","2","-c:a","pcm_s16le",tmp])
        b=measure(tmp)
        if abs(a["seconds"]-b["seconds"])>.05 or b["clipped_samples"] or b["active_fraction"]<.001 or b["peak_dbfs"]>-.5:
            raise ValueError("master technical gate failed")
        if digest_file(source)!=before:raise ValueError("source changed")
        publish(tmp,dest)
    return {"source_sha256":before,"output_sha256":digest_file(dest),"before":a,"after":b,
            "scope":"single-pass loudness processing, measured sample metrics; no LUFS certification"}

def song_review(studio,job,reviewer,checks,note):
    s=song_status(studio,job)
    if s["state"]!="pending":raise ValueError("pending song required")
    verify_song(studio,s["body"])
    a=studio.asset(s["asset"]);metrics=measure(a["path"])
    target=s["body"]["duration"]
    if abs(metrics["seconds"]-target)>max(1,target*.1) or metrics["active_fraction"]<.001 or metrics["clipped_samples"]:
        raise ValueError("song technical gate failed")
    if not isinstance(reviewer,str) or not reviewer.strip() or len(reviewer)>100 or not isinstance(note,str) or not note.strip() or len(note)>2000:
        raise ValueError("reviewer and note required")
    required={"lyrics","pronunciation","music","originality","rights"}
    if not isinstance(checks,dict) or set(checks)!=required or any(v!="pass" for v in checks.values()):
        raise ValueError("all operator song checks must pass")
    body={"job":job,"asset_sha256":a["sha256"],"reviewer":reviewer.strip(),"checks":checks,"note":note.strip(),"metrics":metrics}
    return {"body":body,"sha256":sha(body)}

def approve_song(studio,record,reviewed_sha):
    if record.get("sha256")!=reviewed_sha or sha(record["body"])!=reviewed_sha:raise ValueError("song review digest mismatch")
    b=record["body"]
    if song_review(studio,b["job"],b["reviewer"],b["checks"],b["note"])!=record:raise ValueError("song review changed")
    with studio.db:
        studio.db.execute("BEGIN IMMEDIATE")
        if song_review(studio,b["job"],b["reviewer"],b["checks"],b["note"])!=record:raise ValueError("song review changed")
        studio.db.execute("CREATE TABLE IF NOT EXISTS audio_reviews(id TEXT PRIMARY KEY,job TEXT NOT NULL,record TEXT NOT NULL)")
        studio.db.execute("INSERT INTO audio_reviews VALUES(?,?,?)",(reviewed_sha,b["job"],json.dumps(record,ensure_ascii=False,sort_keys=True)))
        if studio.db.execute("UPDATE soundtrack_jobs SET state='accepted' WHERE id=? AND state='pending'",(b["job"],)).rowcount!=1:raise ValueError("song state conflict")
    return song_status(studio,b["job"])

def voice_sample(model,config,output,text):
    model=Path(model).resolve(strict=True);config=Path(config).resolve(strict=True)
    v={"engine":"piper","model":str(model),"config":str(config),"model_sha256":digest_file(model),
       "config_sha256":digest_file(config),"speaker":0,"length_scale":1.0}
    profile(v);dest=new_output(output,".wav")
    with tempfile.TemporaryDirectory() as d:
        tmp=Path(d)/"voice.wav";synthesize(text,v,tmp);metrics=measure(tmp)
        if metrics["active_fraction"]<.001 or metrics["clipped_samples"]:raise ValueError("voice technical gate failed")
        publish(tmp,dest)
    return {"text":text,"model_sha256":v["model_sha256"],"config_sha256":v["config_sha256"],
            "audio_sha256":digest_file(dest),"metrics":metrics,"quality":"human listening pending"}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("measure");a.add_argument("source")
    a=sub.add_parser("master");a.add_argument("source");a.add_argument("output")
    a=sub.add_parser("voice-sample");a.add_argument("model");a.add_argument("config");a.add_argument("output");a.add_argument("text")
    a=sub.add_parser("song-review");a.add_argument("job");a.add_argument("reviewer");a.add_argument("checks");a.add_argument("note")
    a=sub.add_parser("song-approve");a.add_argument("record");a.add_argument("sha256")
    x=p.parse_args()
    if x.cmd=="measure":r=measure(x.source)
    elif x.cmd=="master":r=master(x.source,x.output)
    elif x.cmd=="voice-sample":r=voice_sample(x.model,x.config,x.output,x.text)
    else:
        s=ProductionStudio(x.root)
        try:
            if x.cmd=="song-review":r=song_review(s,x.job,x.reviewer,json.loads(Path(x.checks).read_text()),x.note)
            else:r=approve_song(s,json.loads(Path(x.record).read_text()),x.sha256)
        finally:s.db.close()
    print(json.dumps(r,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
