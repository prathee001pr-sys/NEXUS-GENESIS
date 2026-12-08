"""Reviewed local soundtrack generation and sample-timed music/effect cues."""
import argparse
import json
import math
import tempfile
import wave
from pathlib import Path

from .documentary import sha
from .production import ProductionStudio, digest_file
from .native_media import AceStep, run, probe, new_output, publish
from .native_attach import existing_slot, attach

def shot(studio, project, number):
    if type(number) is not int or number<1: raise ValueError("invalid shot")
    script=studio.screenplay(project)
    if number>len(script["shots"]): raise ValueError("unknown shot")
    return script,script["shots"][number-1]

def song_plan(studio,project,number,prompt,lyrics="",duration=30,language="hi"):
    script,s=shot(studio,project,number)
    if not isinstance(prompt,str) or not 1<=len(prompt.strip())<=2500: raise ValueError("bounded music prompt required")
    if not isinstance(lyrics,str) or len(lyrics)>12000: raise ValueError("invalid lyrics")
    if type(duration) is not int or not 10<=duration<=600 or language not in ("hi","en","pa","ur"):raise ValueError("invalid song settings")
    # Emotion and dramatic context are directions, not a measured emotional score.
    body={"project":project,"number":number,"screenplay_sha256":sha(script),
          "prompt":prompt+"\nScene emotion: "+s["emotion"][:500]+". Dialogue-aware cinematic soundtrack.",
          "lyrics":lyrics,"duration":duration,"language":language}
    return {"body":body,"sha256":sha(body)}

def song_table(studio):
    studio.db.execute("""CREATE TABLE IF NOT EXISTS soundtrack_jobs(
        id TEXT PRIMARY KEY, request TEXT NOT NULL, state TEXT NOT NULL,
        remote TEXT, port INTEGER NOT NULL, asset TEXT REFERENCES media_assets(id))""")

def song_status(studio,job):
    song_table(studio)
    row=studio.db.execute("SELECT request,state,remote,port,asset FROM soundtrack_jobs WHERE id=?",(job,)).fetchone()
    if not row:raise ValueError("unknown soundtrack job")
    body=json.loads(row[0])
    if sha(body)!=job:raise ValueError("song request integrity mismatch")
    return {"id":job,"body":body,"state":row[1],"remote":row[2],"port":row[3],"asset":row[4]}

def verify_song(studio,body):
    script,_=shot(studio,body["project"],body["number"])
    if sha(script)!=body["screenplay_sha256"]:raise ValueError("song plan stale")

def submit_song(studio,plan,reviewed_sha,port=8001):
    if not isinstance(plan,dict) or set(plan)!={"body","sha256"} or sha(plan["body"])!=reviewed_sha or plan["sha256"]!=reviewed_sha:
        raise ValueError("song review digest mismatch")
    b=plan["body"];verify_song(studio,b)
    if set(b)!={"project","number","screenplay_sha256","prompt","lyrics","duration","language"}:raise ValueError("invalid song fields")
    if not isinstance(b["prompt"],str) or not 1<=len(b["prompt"].strip())<=4000 or not isinstance(b["lyrics"],str) or len(b["lyrics"])>12000 or type(b["duration"]) is not int or not 10<=b["duration"]<=600 or b["language"] not in ("hi","en","pa","ur"):
        raise ValueError("invalid song request")
    provider=AceStep(port)
    with studio.db:
        song_table(studio)
        if studio.db.execute("SELECT 1 FROM soundtrack_jobs WHERE id=?",(reviewed_sha,)).fetchone():raise ValueError("song request already recorded; reconcile instead of retrying")
        studio.db.execute("INSERT INTO soundtrack_jobs VALUES(?,?,'submitting',NULL,?,NULL)",(reviewed_sha,json.dumps(b,sort_keys=True,ensure_ascii=False),port))
    try:
        remote=provider.submit(b["prompt"],b["lyrics"],b["duration"],b["language"])
    except Exception:
        with studio.db:studio.db.execute("UPDATE soundtrack_jobs SET state='needs_review' WHERE id=?",(reviewed_sha,))
        raise
    with studio.db:studio.db.execute("UPDATE soundtrack_jobs SET state='submitted',remote=? WHERE id=? AND state='submitting'",(remote,reviewed_sha))
    return song_status(studio,reviewed_sha)

def poll_song(studio,job):
    s=song_status(studio,job);verify_song(studio,s["body"])
    if s["state"] not in ("submitted","ready") or not s["remote"]:raise ValueError("confirmed remote task required")
    result=AceStep(s["port"]).poll(s["remote"])
    state={0:"submitted",1:"ready",2:"failed"}[result["status"]]
    with studio.db:studio.db.execute("UPDATE soundtrack_jobs SET state=? WHERE id=? AND state IN ('submitted','ready')",(state,job))
    return {"id":job,"state":state,"outputs":len(result["files"])}

def receive_song(studio,job,index):
    s=song_status(studio,job);verify_song(studio,s["body"])
    if s["state"]!="ready":raise ValueError("poll a completed task first")
    with tempfile.TemporaryDirectory() as d:
        out=Path(d)/"song.wav"
        receipt=AceStep(s["port"]).receive(s["remote"],index,out)
        aid=studio.import_media(out,"audio")
    asset=studio.asset(aid)
    if asset["sha256"]!=receipt["sha256"]:raise ValueError("song output integrity mismatch")
    with studio.db:
        changed=studio.db.execute("UPDATE soundtrack_jobs SET state='pending',asset=? WHERE id=? AND state='ready'",(aid,job)).rowcount
        if changed!=1:raise ValueError("song state conflict")
    return {"id":job,"asset":aid,"sha256":asset["sha256"],"state":"pending","creative_quality":"not evaluated"}

def accept_song(studio,job,reviewed_sha):
    s=song_status(studio,job);verify_song(studio,s["body"])
    if s["state"]!="pending" or studio.asset(s["asset"])["sha256"]!=reviewed_sha:raise ValueError("pending reviewed song required")
    with studio.db:
        changed=studio.db.execute("UPDATE soundtrack_jobs SET state='accepted' WHERE id=? AND state='pending'",(job,)).rowcount
        if changed!=1:raise ValueError("song state conflict")
    return song_status(studio,job)

def cue_plan(studio,project,number,cues):
    script,s=shot(studio,project,number)
    if not isinstance(cues,list) or not 1<=len(cues)<=16:raise ValueError("one to sixteen cues required")
    total=round(s["duration"]*48000); result=[]
    for c in cues:
        if not isinstance(c,dict) or set(c)!={"asset","kind","start_ms","length_ms","source_ms","gain_db","fade_ms"}:raise ValueError("cue fields mismatch")
        if c["kind"] not in ("music","effect"):raise ValueError("cue kind")
        for k in ("start_ms","length_ms","source_ms","fade_ms"):
            if type(c[k]) is not int or c[k]<0 or c[k]>10800000:raise ValueError("invalid cue time")
        if not c["length_ms"] or (c["start_ms"]+c["length_ms"])*48>total or 2*c["fade_ms"]>c["length_ms"]:raise ValueError("cue timing exceeds shot")
        gain=c["gain_db"]
        if type(gain) not in (int,float) or not math.isfinite(gain) or not -40<=gain<=0:raise ValueError("cue gain must be -40 to 0 dB")
        a=studio.asset(c["asset"])
        if a["kind"]!="audio" or (c["source_ms"]+c["length_ms"])/1000>float(a["metadata"]["format"]["duration"])+.005:raise ValueError("cue requires sufficient audio")
        song_table(studio)
        if studio.db.execute("SELECT 1 FROM soundtrack_jobs WHERE asset=? AND state!='accepted'",(c["asset"],)).fetchone() and not studio.db.execute("SELECT 1 FROM soundtrack_jobs WHERE asset=? AND state='accepted'",(c["asset"],)).fetchone():
            raise ValueError("generated song needs approval before mixing")
        result.append({**c,"sha256":a["sha256"]})
    body={"project":project,"number":number,"screenplay_sha256":sha(script),"samples":total,"cues":result}
    return {"body":body,"sha256":sha(body)}

def inspect_wav(path):
    import numpy as np
    with wave.open(str(path),"rb") as f:
        if (f.getframerate(),f.getnchannels(),f.getsampwidth())!=(48000,2,2):raise ValueError("expected 48kHz stereo PCM")
        frames=f.getnframes();peak=0;energy=0.;clips=0
        while raw:=f.readframes(48000):
            v=np.frombuffer(raw,dtype="<i2").astype(np.float64)
            peak=max(peak,float(np.max(np.abs(v))))
            energy+=float(np.dot(v,v));clips+=int(np.count_nonzero(np.abs(v)>=32767))
    return {"samples":frames,"peak_dbfs":round(20*math.log10(max(peak,1)/32768),3),
            "rms_dbfs":round(10*math.log10(max(energy/max(1,frames*2),1)/32768**2),3),
            "clipped_samples":clips}

def mix_cues(studio,project,number,cues,reviewed_sha,output):
    p=cue_plan(studio,project,number,cues)
    if p["sha256"]!=reviewed_sha:raise ValueError("cue plan approval mismatch")
    dest=new_output(output,".wav");total=p["body"]["samples"]
    args=["ffmpeg","-nostdin","-v","error","-filter_complex_threads","1"];filters=[];labels=[]
    for i,c in enumerate(p["body"]["cues"]):
        a=studio.asset(c["asset"])
        args+=["-protocol_whitelist","file,pipe","-i",a["path"]]
        start=c["source_ms"]*48; length=c["length_ms"]*48; fade=c["fade_ms"]*48
        f=f"[{i}:a:0]aresample=48000,aformat=channel_layouts=stereo,atrim=start_sample={start}:end_sample={start+length},asetpts=PTS-STARTPTS,volume={c['gain_db']}dB"
        if fade:f+=f",afade=t=in:ss=0:ns={fade},afade=t=out:ss={length-fade}:ns={fade}"
        f+=f",adelay={c['start_ms']*48}S:all=1,apad=whole_len={total},atrim=end_sample={total}[c{i}]"
        filters.append(f);labels.append(f"[c{i}]")
    filters.append("".join(labels)+f"amix=inputs={len(labels)}:duration=longest:normalize=0,alimiter=limit=0.8:level=0:latency=1,apad=whole_len={total},atrim=end_sample={total}[out]")
    with tempfile.TemporaryDirectory() as d:
        tmp=Path(d)/"bed.wav"
        run(args+["-filter_complex",";".join(filters),"-map","[out]","-ar","48000","-ac","2","-c:a","pcm_s16le",tmp])
        quality=inspect_wav(tmp)
        if quality["samples"]!=total or quality["clipped_samples"] or quality["peak_dbfs"]>-1:raise ValueError("soundtrack technical quality gate")
        if cue_plan(studio,project,number,cues)["sha256"]!=reviewed_sha:raise ValueError("cue inputs changed")
        publish(tmp,dest)
    return {**probe(dest,"audio"),"cue_plan_sha256":reviewed_sha,"audio_quality":quality}

def attach_mix(studio,project,number,cues,reviewed_sha):
    existing_slot(studio,project,number,"music")
    with tempfile.TemporaryDirectory() as d:
        out=Path(d)/"bed.wav";r=mix_cues(studio,project,number,cues,reviewed_sha,out)
        result=attach(studio,project,number,"music",out,r)
    return {**result,"cue_plan_sha256":reviewed_sha,"audio_quality":r["audio_quality"]}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("song-plan");a.add_argument("project");a.add_argument("number",type=int);a.add_argument("prompt");a.add_argument("--lyrics",default="");a.add_argument("--duration",type=int,default=30);a.add_argument("--language",default="hi")
    a=sub.add_parser("song-submit");a.add_argument("plan_json");a.add_argument("sha256");a.add_argument("--port",type=int,default=8001)
    for cmd in ("song-status","song-poll","song-receive","song-accept"):
        a=sub.add_parser(cmd);a.add_argument("job")
        if cmd=="song-receive":a.add_argument("index",type=int)
        if cmd=="song-accept":a.add_argument("sha256")
    for cmd in ("cue-plan","mix","attach-mix"):
        a=sub.add_parser(cmd);a.add_argument("project");a.add_argument("number",type=int);a.add_argument("cues_json")
        if cmd!="cue-plan":a.add_argument("sha256")
        if cmd=="mix":a.add_argument("output")
    x=p.parse_args();s=ProductionStudio(x.root)
    try:
        if x.cmd=="song-plan":r=song_plan(s,x.project,x.number,x.prompt,x.lyrics,x.duration,x.language)
        elif x.cmd=="song-submit":r=submit_song(s,json.loads(Path(x.plan_json).read_text()),x.sha256,x.port)
        elif x.cmd=="song-status":r=song_status(s,x.job)
        elif x.cmd=="song-poll":r=poll_song(s,x.job)
        elif x.cmd=="song-receive":r=receive_song(s,x.job,x.index)
        elif x.cmd=="song-accept":r=accept_song(s,x.job,x.sha256)
        else:
            cues=json.loads(Path(x.cues_json).read_text())
            if x.cmd=="cue-plan":r=cue_plan(s,x.project,x.number,cues)
            elif x.cmd=="mix":r=mix_cues(s,x.project,x.number,cues,x.sha256,x.output)
            else:r=attach_mix(s,x.project,x.number,cues,x.sha256)
        print(json.dumps(r,ensure_ascii=False,indent=2))
    finally:s.db.close()
if __name__=="__main__":main()
