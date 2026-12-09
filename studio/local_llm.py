"""Reviewed local Ollama inference: exact installed model identity, strict screenplay validation.

The server is trusted local software. Its reported digest is not an independent
verification of all weights. No model pull, remote fallback, tools or auto-import.
"""
import argparse
import json
import re
import time
from pathlib import Path

from .providers import Ollama
from .documentary import sha
from .screenplay import parse, string
from .native_media import new_output

HEX=re.compile(r"^[0-9a-f]{64}$")
MODEL=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,199}$")

def identity(provider,model):
    if not isinstance(model,str) or not MODEL.fullmatch(model) or ":" not in model:raise ValueError("explicit local model tag required")
    tags=provider.request("/api/tags")
    rows=[x for x in tags["models"] if x.get("name")==model]
    if len(rows)!=1:raise ValueError("exact installed model required; no automatic pull")
    digest=rows[0].get("digest","")
    if not isinstance(digest,str) or not HEX.fullmatch(digest):raise ValueError("invalid model digest")
    version=provider.request("/api/version").get("version")
    if not isinstance(version,str) or not 1<=len(version)<=100:raise ValueError("invalid server version")
    return {"model":model,"digest":digest,"server_version":version}

def screenplay_schema(shot_count=1,character_count=1):
    if type(shot_count) is not int or not 1<=shot_count<=6:raise ValueError("one to six shots required")
    if type(character_count) is not int or not 1<=character_count<=2:raise ValueError("one or two characters required")
    def obj(fields):return {"type":"object","properties":fields,"required":list(fields),"additionalProperties":False}
    def txt():return {"type":"string","minLength":1,"maxLength":500}
    character=obj({k:txt() for k in ("id","name","appearance","voice")})
    line=obj({"speaker":txt(),"text":txt(),"start":{"type":"number","minimum":0,"maximum":5},"end":{"type":"number","minimum":0,"maximum":5}})
    shot=obj({"number":{"type":"integer","enum":list(range(1,shot_count+1))},"duration":{"type":"number","enum":[5]},
              "characters":{"type":"array","items":txt(),"minItems":1,"maxItems":character_count},
              **{k:txt() for k in ("location","visual","camera","lighting","emotion")},
              "dialogue":{"type":"array","items":line,"maxItems":1}})
    return obj({"version":{"type":"integer","enum":[1]},"title":txt(),"language":txt(),
                "characters":{"type":"array","items":character,"minItems":character_count,"maxItems":character_count},
                "shots":{"type":"array","items":shot,"minItems":shot_count,"maxItems":shot_count}})

def plan(provider,model,idea,language="English",seed=7,shot_count=1,character_count=1):
    schema=screenplay_schema(shot_count,character_count)
    idea=string(idea,"idea",2000)
    if language not in ("English","Hindi"):raise ValueError("English or Hindi required")
    if type(seed) is not int or not 0<=seed<2**31:raise ValueError("invalid seed")
    body={"version":1,"identity":identity(provider,model),"idea":idea,"language":language,
          "seed":seed,"schema_sha256":sha(schema),"scope":"single five-second draft, human review required"}
    # Preserve the original single-shot plan digest for existing records.
    if shot_count>1:body.update(shot_count=shot_count,scope="linked five-second shots, one shared character, human review required")
    if character_count>1:body.update(character_count=character_count,scope="linked five-second shots, two shared character profiles, human review required")
    return {"body":body,"sha256":sha(body)}

def generate(provider,record,reviewed_sha):
    if not isinstance(record,dict) or set(record)!={"body","sha256"} or sha(record["body"])!=reviewed_sha or record["sha256"]!=reviewed_sha:
        raise ValueError("review digest mismatch")
    b=record["body"]
    count=b.get("shot_count",1);cast_count=b.get("character_count",1)
    if plan(provider,b["identity"]["model"],b["idea"],b["language"],b["seed"],count,cast_count)!=record:
        raise ValueError("model identity or draft plan changed")
    example={"version":1,"title":"The cup","language":b["language"],
             "characters":[{"id":"maya","name":"Maya","appearance":"Adult in a blue jacket","voice":"Calm"}],
             "shots":[{"number":1,"duration":5,"characters":["maya"],"location":"Kitchen","visual":"Maya lifts a cup","camera":"Close-up","lighting":"Daylight","emotion":"Calm","dialogue":[]}]}
    instruction="Create one original five-second fictional shot in "+b["language"]+". Use one character with lowercase id; shot characters must contain that exact id. Use empty dialogue unless needed. Return only JSON matching this example's structure (do not copy its content): "+json.dumps(example,ensure_ascii=False)
    if count>1:
        instruction="Create exactly "+str(count)+" consecutive five-second fictional shots in "+b["language"]+". Use exactly one shared character with a lowercase id in every shot. Keep their appearance and wardrobe consistent. Develop a beginning, progression and ending through distinct visual actions. Number shots consecutively from 1. Use empty dialogue unless needed. Return only JSON using the supplied schema. Each shot uses this structure: "+json.dumps(example["shots"][0],ensure_ascii=False)+". Character structure: "+json.dumps(example["characters"][0],ensure_ascii=False)
    if cast_count==2:
        instruction="Create exactly "+str(count)+" consecutive five-second fictional shots in "+b["language"]+". Define exactly two distinct adult character profiles with different lowercase IDs and names. Keep both profiles stable throughout. Each shot must use one or both of those exact IDs; both characters must appear somewhere in the story. Develop distinct visual actions with a clear progression. Use at most one dialogue line per shot, from a present character. Return only JSON matching the supplied schema. Shot structure: "+json.dumps(example["shots"][0],ensure_ascii=False)+". Character structure: "+json.dumps(example["characters"][0],ensure_ascii=False)
    budget=(1000 if count==1 else 800+400*count)+400*(cast_count-1)
    start=time.monotonic()
    response=provider.request("/api/chat",{"model":b["identity"]["model"],"stream":False,"format":screenplay_schema(count,cast_count),
        "options":{"temperature":0,"seed":b["seed"],"num_predict":budget,"num_ctx":4096 if count==1 and cast_count==1 else 8192,"num_thread":2,"num_gpu":0},
        "keep_alive":0,"messages":[{"role":"system","content":instruction},
        {"role":"user","content":b["idea"]}]})
    if not isinstance(response,dict) or response.get("done") is not True or response.get("done_reason")!="stop" or response.get("model")!=b["identity"]["model"]:
        raise ValueError("incomplete or mismatched model response")
    if response.get("message",{}).get("role")!="assistant" or response["message"].get("tool_calls"):raise ValueError("invalid assistant response")
    raw=response["message"].get("content")
    if not isinstance(raw,str) or len(raw)>100000:raise ValueError("bounded response required")
    draft=parse(raw)
    if set(draft)!={"version","title","language","characters","shots"} or len(draft["characters"])!=cast_count or any(set(c)!={"id","name","appearance","voice"} for c in draft["characters"]) or len(draft["shots"])!=count or draft["language"].casefold()!=b["language"].casefold():
        raise ValueError("draft differs from reviewed scope")
    cast={c["id"] for c in draft["characters"]};seen=set()
    if cast_count==2 and len({c["name"].casefold() for c in draft["characters"]})!=2:raise ValueError("distinct character names required")
    for shot in draft["shots"]:
        if set(shot)!={"number","duration","characters","location","visual","camera","lighting","emotion","dialogue"} or not shot["characters"] or not set(shot["characters"])<=cast or shot["duration"]!=5 or len(shot["dialogue"])>1:
            raise ValueError("draft violates linked-shot schema")
        if cast_count==2 and any(line["speaker"] not in shot["characters"] for line in shot["dialogue"]):raise ValueError("dialogue speaker must be present")
        seen.update(shot["characters"])
    if seen!=cast:raise ValueError("every reviewed character must appear")
    if count>1 and len({shot["visual"].strip().casefold() for shot in draft["shots"]})!=count:
        raise ValueError("repeated visual action in linked draft")
    if identity(provider,b["identity"]["model"])!=b["identity"]:raise ValueError("model changed during inference")
    tokens=response.get("eval_count")
    if type(tokens) is not int or tokens<1 or tokens>budget:raise ValueError("invalid generation token count")
    return {"draft":draft,"receipt":{"plan_sha256":reviewed_sha,"model":b["identity"],"draft_sha256":sha(draft),
        "generated_tokens":tokens,"elapsed_seconds":round(time.monotonic()-start,3),
        "status":"schema_and_semantics_validated","creative_quality":"not independently evaluated","release":"operator review required"}}

def save(result,output):
    dest=new_output(output,".json")
    with dest.open("x",encoding="utf-8") as f:json.dump(result,f,ensure_ascii=False,indent=2)
    return dest

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base",default="http://127.0.0.1:11434")
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("plan");a.add_argument("model");a.add_argument("idea");a.add_argument("--language",choices=["English","Hindi"],default="English");a.add_argument("--shots",type=int,choices=range(1,7),default=1);a.add_argument("--characters",type=int,choices=(1,2),default=1)
    a=sub.add_parser("generate");a.add_argument("plan_json");a.add_argument("sha256");a.add_argument("output")
    a=sub.add_parser("smoke");a.add_argument("model");a.add_argument("output")
    x=p.parse_args();provider=Ollama(x.base)
    if x.cmd=="plan":r=plan(provider,x.model,x.idea,x.language,shot_count=x.shots,character_count=x.characters)
    elif x.cmd=="generate":
        r=generate(provider,json.loads(Path(x.plan_json).read_text()),x.sha256);save(r,x.output)
    else:
        # Fixed original fixture, explicitly selected via smoke command.
        record=plan(provider,x.model,"An adult gardener discovers a small glowing seed in a quiet greenhouse. Make a single silent scene.")
        r=generate(provider,record,record["sha256"]);save(r,x.output)
    print(json.dumps(r,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
