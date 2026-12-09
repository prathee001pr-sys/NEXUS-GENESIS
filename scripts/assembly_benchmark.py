"""Measured synthetic multi-shot assembly, cache reuse and recovery benchmark."""
import argparse,json,math,time
from pathlib import Path
from PIL import Image,ImageDraw
from studio.production import ProductionStudio,probe,digest_file
from studio.agents import register,produce,release,package_path
from studio.movie import verify_movie
from studio.backup import backup,restore

def benchmark(output,shots=60,seconds=10):
    if type(shots) is not int or not 2<=shots<=120 or type(seconds) is not int or not 1<=seconds<=10:
        raise ValueError("bounded synthetic benchmark: 2-120 shots, 1-10 seconds")
    output=Path(output).absolute();output.mkdir(exist_ok=False)
    workspace=output/"workspace";start=time.monotonic()
    s=ProductionStudio(workspace)
    try:
        script={"version":1,"title":"GENESIS synthetic assembly benchmark","language":"English","characters":[],
                "shots":[{"number":i,"duration":seconds,"characters":[],"location":"Synthetic test",
                          "visual":"Original benchmark card","camera":"Static","lighting":"Flat","emotion":"Neutral","dialogue":[]} for i in range(1,shots+1)]}
        p=s.import_screenplay(script)
        aids=[]
        for n in (0,1):
            im=Image.new("RGB",(320,320),("navy","teal")[n]);ImageDraw.Draw(im).text((20,150),f"SYNTHETIC TEST {n}",fill="white")
            f=output/f"card-{n}.png";im.save(f);aids.append(s.import_media(f,"image"))
        for i in range(1,shots+1):s.bind(p,i,"visual",aids[i%2])
        r=register(s,p,"mixed","square");key=r["id"]
        render_start=time.monotonic();preview=produce(s,key,key);render_seconds=time.monotonic()-render_start
        release(s,key,preview["quality"]["sha256"],"synthetic benchmark fixture")
        dest=package_path(s,key);receipt=verify_movie(s,dest)["receipt"]
        movie=dest/"movie.mp4";meta=probe(movie);v=next(x for x in meta["streams"] if x["codec_type"]=="video")
        expected=shots*seconds;actual=float(meta["format"]["duration"])
        if not math.isfinite(actual) or abs(actual-expected)>max(.15,shots*.05):raise ValueError("duration mismatch")
        if int(v.get("nb_frames",0))!=expected*25:raise ValueError("video frame count mismatch")
        if receipt["cache_hits"]!=shots-2:raise ValueError("expected identical input cache reuse")
        report={"planned_seconds":expected,"actual_seconds":actual,"duration_drift_seconds":round(actual-expected,4),
                "video_frames":int(v["nb_frames"]),"shots":shots,"cache_hits":receipt["cache_hits"],
                "render_seconds":round(render_seconds,3),"output_bytes":movie.stat().st_size,
                "movie_sha256":digest_file(movie),"scope":"synthetic stills, silent audio; two distinct cache keys; not neural or general throughput"}
    finally:s.db.close()
    b=backup(workspace,output/"backup");restore(output/"backup",output/"restored",b["sha256"])
    other=ProductionStudio(output/"restored")
    try:
        verified=verify_movie(other,package_path(other,key))
        if verified["receipt"]["files"]["movie.mp4"]!=report["movie_sha256"]:raise ValueError("restored movie mismatch")
    finally:other.db.close()
    report["restore_verified"]=True;report["total_seconds"]=round(time.monotonic()-start,3)
    (output/"benchmark.json").write_text(json.dumps(report,indent=2))
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--output",required=True);p.add_argument("--shots",type=int,default=60);p.add_argument("--seconds",type=int,default=10)
    x=p.parse_args();print(json.dumps(benchmark(x.output,x.shots,x.seconds),indent=2))
if __name__=="__main__":main()
