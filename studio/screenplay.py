"""Strict, versioned production-plan contract; LLM text is never executable."""
import json
import math
import re

ID = re.compile(r'^[a-z][a-z0-9_-]{0,63}$')
MAX_DURATION = 10800

def string(value, name, limit=4000, optional=False):
    if not isinstance(value, str) or len(value)>limit or (not optional and not value.strip()) or '\x00' in value:
        raise ValueError(f'invalid {name}')
    return value.strip()

def keys(obj, required, optional=()):
    if not isinstance(obj,dict) or not set(required)<=obj.keys() or obj.keys()-set(required)-set(optional):
        raise ValueError(f'invalid fields; required {required}, optional {optional}')

def identifier(value):
    if not isinstance(value,str) or not ID.fullmatch(value): raise ValueError('invalid identifier')
    return value

def validate(raw):
    keys(raw, ('version','title','language','characters','shots'), ('style','summary'))
    if type(raw['version']) is not int or raw['version']!=1: raise ValueError('unsupported screenplay version')
    title=string(raw['title'],'title',200); language=string(raw['language'],'language',40)
    if not isinstance(raw['characters'],list) or len(raw['characters'])>100: raise ValueError('invalid characters')
    characters=[]; ids=set()
    for c in raw['characters']:
        keys(c,('id','name','appearance','voice'),('personality','wardrobe'))
        cid=identifier(c['id'])
        if cid in ids: raise ValueError('duplicate character id')
        ids.add(cid)
        characters.append({'id':cid,**{k:string(c[k],k,2000,optional=k in ('personality','wardrobe')) for k in c if k!='id'}})
    if not isinstance(raw['shots'],list) or not 1<=len(raw['shots'])<=3000: raise ValueError('invalid shots')
    shots=[]; total=0
    for i,s in enumerate(raw['shots'],1):
        keys(s,('number','duration','characters','location','visual','camera','lighting','emotion','dialogue'),('sound','continuity'))
        if type(s['number']) is not int or s['number']!=i: raise ValueError('shot numbers must be consecutive from 1')
        d=s['duration']
        if type(d) not in (int,float) or not math.isfinite(d) or not .2<=d<=120: raise ValueError('invalid duration')
        # 25fps, quantized consistently with export
        frames=round(d*25); d=frames/25; total+=frames
        cast=s['characters']
        if not isinstance(cast,list) or any(not isinstance(x,str) or x not in ids for x in cast) or len(set(cast))!=len(cast): raise ValueError('invalid shot cast')
        if not isinstance(s['dialogue'],list) or len(s['dialogue'])>20: raise ValueError('invalid dialogue')
        lines=[]; end=0
        for line in s['dialogue']:
            keys(line,('speaker','text','start','end'))
            speaker=line['speaker']; a,b=line['start'],line['end']
            if not isinstance(speaker,str) or (speaker!='narrator' and speaker not in cast): raise ValueError('speaker not present')
            if any(type(x) not in (int,float) or not math.isfinite(x) for x in (a,b)) or not 0<=a<b<=d or a<end: raise ValueError('invalid or overlapping dialogue timing')
            lines.append({'speaker':speaker,'text':string(line['text'],'dialogue',1000),'start':a,'end':b}); end=b
        shots.append({'number':i,'duration':d,'characters':cast,'dialogue':lines,**{k:string(s[k],k,4000,optional=k in ('sound','continuity')) for k in s if k not in ('number','duration','characters','dialogue')}})
    if total>MAX_DURATION*25: raise ValueError('project exceeds 180 minute design limit')
    return {'version':1,'title':title,'language':language,'characters':characters,'shots':shots,**{k:string(raw[k],k,4000,True) for k in ('style','summary') if k in raw}}

def parse(text):
    if not isinstance(text,str) or len(text)>8_000_000: raise ValueError('invalid screenplay payload')
    def pairs(items):
        out={}
        for k,v in items:
            if k in out: raise ValueError('duplicate JSON key')
            out[k]=v
        return out
    return validate(json.loads(text,object_pairs_hook=pairs,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite JSON'))))

def prompt_for(shot,characters,style=''):
    profiles={c['id']:c for c in characters}
    parts=[style,shot['visual'],f"Location: {shot['location']}",f"Camera: {shot['camera']}",f"Lighting: {shot['lighting']}",f"Emotion: {shot['emotion']}"]
    for cid in shot['characters']:
        c=profiles[cid]; parts.append(f"Character {cid}: {c['appearance']}; wardrobe: {c.get('wardrobe','')}")
    if shot.get('continuity'): parts.append('Continuity: '+shot['continuity'])
    return '\n'.join(filter(None,parts))

def subtitles(shots):
    def timestamp(seconds):
        ms=round(seconds*1000); h,ms=divmod(ms,3600000); m,ms=divmod(ms,60000); s,ms=divmod(ms,1000)
        return f'{h:02}:{m:02}:{s:02},{ms:03}'
    out=[]; offset=0
    for s in shots:
        for line in s['dialogue']:
            text=' '.join(line['text'].split())
            out.append(f"{len(out)+1}\n{timestamp(offset+line['start'])} --> {timestamp(offset+line['end'])}\n{text}\n")
        offset+=s['duration']
    return '\n'.join(out)
