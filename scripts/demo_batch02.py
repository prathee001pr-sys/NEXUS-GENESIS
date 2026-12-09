"""Create a clearly synthetic assembly demo. No external models; no internet."""
import argparse,json,subprocess,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from studio.production import ProductionStudio
from studio.assembly import render
from studio.screenplay import parse

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',default='demo_batch02');a=p.parse_args()
    d=Path(a.output).resolve();d.mkdir(parents=True,exist_ok=False)
    def ff(*args): subprocess.run(['ffmpeg','-v','error','-threads','1',*args],check=True,timeout=30)
    still=d/'synthetic_still.png';clip=d/'synthetic_motion.mp4';tone=d/'synthetic_tone.wav'
    ff('-f','lavfi','-i','color=blue:s=320x240','-frames:v','1','-threads','1',str(still))
    ff('-f','lavfi','-i','testsrc2=s=320x240:r=25','-t','3','-c:v','libx264','-threads','1',str(clip))
    ff('-f','lavfi','-i','sine=frequency=440:duration=2','-c:a','pcm_s16le',str(tone))
    s=ProductionStudio(d/'workspace')
    try:
        plan=parse((Path(__file__).resolve().parents[1]/'studio/example_screenplay.json').read_text());pid=s.import_screenplay(plan)
        s.bind(pid,1,'visual',s.import_media(still,'image'));s.bind(pid,2,'visual',s.import_media(clip,'video'));s.bind(pid,1,'music',s.import_media(tone,'audio'))
        (d/'script.srt').write_text(s.export_srt(pid),encoding='utf-8');(d/'quality.json').write_text(json.dumps(s.quality(pid),indent=2));receipt=render(s,pid,d/'synthetic_assembly_demo.mp4');receipt['notice']='Synthetic fixture only; no AI actors, voice or cinematic generation.';(d/'receipt.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt,indent=2))
    finally:s.db.close()
if __name__=='__main__':main()
