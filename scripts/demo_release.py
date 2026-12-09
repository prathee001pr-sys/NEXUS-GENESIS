"""Runnable local release demonstration: original synthetic assets, no neural models."""
import argparse
import json
from pathlib import Path
from PIL import Image,ImageDraw
from studio.production import ProductionStudio,digest_file
from studio.native_media import run
from studio.voice import plan,plan_sha,attach_voice
from studio.soundtrack import cue_plan,attach_mix
from studio.agents import register,produce,release,package_path
from studio.evolve import feedback_plan,feedback
from studio.movie import verify_movie
from studio.backup import backup,restore
from studio.runtime import preflight

def demo(output):
    output=Path(output).absolute()
    output.mkdir(parents=False,exist_ok=False)
    inputs=output/"synthetic_inputs";inputs.mkdir()
    workspace=output/"workspace"
    studio=ProductionStudio(workspace)
    try:
        script=json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text(encoding="utf-8"))
        script["title"]="GENESIS local system demonstration"
        script["shots"][0]["duration"]=5
        script["shots"][0]["dialogue"][0].update(text="नमस्ते।",start=.5,end=4)
        project=studio.import_screenplay(script)
        for n in (1,2):
            img=Image.new("RGB",(480,480),(25,43,65) if n==1 else (35,69,65))
            draw=ImageDraw.Draw(img);draw.rectangle((80,70,400,410),outline=(180,220,210),width=4)
            draw.text((105,195),"GENESIS - SYNTHETIC DEMO",fill="white")
            draw.text((105,230),f"SHOT {n} / NOT AI FOOTAGE",fill="white")
            f=inputs/f"shot{n}.png";img.save(f)
            studio.bind(project,n,"visual",studio.import_media(f,"image"))
        voices={"arjun":{"engine":"espeak","voice":"hi","direction":"neutral"}}
        attach_voice(studio,project,1,voices,plan_sha(plan(studio,project,1,voices)))
        tone=inputs/"tone.wav"
        run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","sine=frequency=440:duration=1","-c:a","pcm_s16le",tone])
        aid=studio.import_media(tone,"audio")
        cues=[{"asset":aid,"kind":"effect","start_ms":200,"length_ms":800,"source_ms":0,"gain_db":-8,"fade_ms":50}]
        c=cue_plan(studio,project,1,cues);attach_mix(studio,project,1,cues,c["sha256"])
        r=register(studio,project,"mixed","square");key=r["id"]
        preview=produce(studio,key,key)
        # Explicit fixture-only approval; never apply this to actual user projects.
        release(studio,key,preview["quality"]["sha256"],"synthetic demo fixture")
        verify_movie(studio,package_path(studio,key))
        scores={"story":50,"visual":50,"audio":50,"continuity":50}
        p=feedback_plan(studio,key,"synthetic demo fixture",scores,"Fixture ratings only, not creative evaluation")
        feedback(studio,key,"synthetic demo fixture",scores,p["body"]["lesson"],p["sha256"])
        movie=package_path(studio,key)/"movie.mp4"
        report={"project":project,"run":key,"movie_relative_path":movie.relative_to(output).as_posix(),
                "movie_sha256":digest_file(movie),"technical_review":preview["quality"],
                "scope":"synthetic stills, real Hindi eSpeak, real FFmpeg mixing; fixture approval only",
                "neural_generation_verified":False}
    finally:studio.db.close()
    b=backup(workspace,output/"backup")
    restore(output/"backup",output/"restored",b["sha256"])
    other=ProductionStudio(output/"restored")
    try:verify_movie(other,package_path(other,key))
    finally:other.db.close()
    audit_studio=ProductionStudio(workspace)
    try:
        from studio.release_candidate import final_audit
        report["release_candidate_audit"]=final_audit(audit_studio,key,output/"backup",b["sha256"])
    finally:audit_studio.db.close()
    report["backup_restore"]="verified released package in restored workspace"
    report["runtime"]=preflight(output)
    (output/"demo-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--output",required=True);x=p.parse_args()
    print(json.dumps(demo(x.output),ensure_ascii=False,indent=2))
if __name__=="__main__":main()
