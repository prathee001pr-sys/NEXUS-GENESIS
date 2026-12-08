"""Bounded Wikimedia Commons discovery and reviewed documentary asset ingestion.

No paid API, arbitrary URL fetch, automatic rights clearance or automated fact verdict.
Network access is explicit; tests use API fixtures and actual local FFmpeg media.
"""
import argparse
import hashlib
import html
import json
import re
import tempfile
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

from .documentary import sha, text, snapshot
from .production import ProductionStudio
from .native_attach import existing_slot

API="https://commons.wikimedia.org/w/api.php"
MAX_BYTES=100*1024*1024
MIMES={"video/webm":".webm","video/mp4":".mp4"}
LICENSES={
    "https://creativecommons.org/licenses/by/4.0/":"CC BY 4.0",
    "https://creativecommons.org/licenses/by/3.0/":"CC BY 3.0",
    "https://creativecommons.org/publicdomain/zero/1.0/":"CC0 1.0",
}
FIELDS={"title","page_url","download_url","mime","size","sha1","license_url","license","artist","credit","description","restrictions"}

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())

def open_url(url):
    req=urllib.request.Request(url,headers={"User-Agent":"NEXUS-GENESIS/0.10 (local documentary research; https://github.com/prathee001pr-sys/NEXUS-GENESIS)","Accept-Encoding":"identity"})
    return opener().open(req,timeout=30)

def api(params):
    with open_url(API+"?"+urllib.parse.urlencode(params)) as response:
        raw=response.read(2*1024*1024+1)
    if len(raw)>2*1024*1024: raise ValueError("API response exceeds limit")
    obj=json.loads(raw)
    if not isinstance(obj,dict) or "error" in obj: raise ValueError("Commons API error")
    return obj

def plain(value,limit=2000):
    if not isinstance(value,str): return ""
    return html.unescape(re.sub(r"<[^>]*>"," ",value)).strip()[:limit]

def media_url(value):
    if not isinstance(value,str): raise ValueError("invalid media URL")
    u=urllib.parse.urlsplit(value)
    if u.scheme!="https" or u.netloc!="upload.wikimedia.org" or not u.path.startswith("/wikipedia/commons/") or u.query or u.fragment:
        raise ValueError("only original Commons HTTPS media URLs allowed")
    decoded=urllib.parse.unquote(u.path)
    if any(x in (".","..") for x in decoded.split("/")) or "\\" in decoded or any(ord(c)<32 for c in decoded):
        raise ValueError("invalid Commons media path")
    return value

def sha1_hex(value):
    # MediaWiki usually reports a base-36 SHA1; accept documented hex representation too.
    if not isinstance(value,str): raise ValueError("invalid source SHA1")
    if re.fullmatch(r"[0-9a-f]{40}",value): return value
    if not re.fullmatch(r"[0-9a-z]{1,31}",value): raise ValueError("invalid source SHA1")
    i=int(value,36)
    if i>=2**160: raise ValueError("source SHA1 overflow")
    return f"{i:040x}"

def candidate(page):
    if not isinstance(page,dict): raise ValueError("invalid page")
    title=page.get("title")
    if not isinstance(title,str) or not title.startswith("File:") or len(title)>500: raise ValueError("file title required")
    info=page["imageinfo"][0]; ext=info.get("extmetadata",{})
    def meta(k): return plain(ext.get(k,{}).get("value",""))
    license_url=meta("LicenseUrl").replace("http://","https://",1).rstrip("/")+"/"
    c={"title":title,"page_url":"https://commons.wikimedia.org/wiki/"+urllib.parse.quote(title.replace(" ","_"),safe=":"),
       "download_url":media_url(info["url"]),"mime":info["mime"],"size":info["size"],
       "sha1":sha1_hex(info["sha1"]),"license_url":license_url,"license":LICENSES.get(license_url,""),
       "artist":meta("Artist"),"credit":meta("Credit"),"description":meta("ImageDescription"),
       "restrictions":meta("Restrictions")}
    validate_candidate(c)
    return c

def validate_candidate(c):
    if not isinstance(c,dict) or set(c)!=FIELDS: raise ValueError("invalid candidate fields")
    title=text(c["title"],500)
    if not title.startswith("File:") or c["page_url"]!="https://commons.wikimedia.org/wiki/"+urllib.parse.quote(title.replace(" ","_"),safe=":"):
        raise ValueError("invalid source page")
    media_url(c["download_url"])
    if c["mime"] not in MIMES or type(c["size"]) is not int or not 0<c["size"]<=MAX_BYTES:
        raise ValueError("unsupported or oversized footage")
    if c["license_url"] not in LICENSES or c["license"]!=LICENSES[c["license_url"]]:
        raise ValueError("license not in conservative allowlist")
    if not re.fullmatch(r"[0-9a-f]{40}",c["sha1"]): raise ValueError("normalized SHA1 required")
    for k in ("artist","credit","description","restrictions"):
        if not isinstance(c[k],str) or len(c[k])>2000: raise ValueError("invalid source metadata")
    if c["restrictions"].strip(): raise ValueError("additional usage restrictions require manual process")
    if c["license"].startswith("CC BY") and not c["artist"].strip(): raise ValueError("attribution missing")
    return sha(c)

def discover(query,limit=12):
    q=text(query,200)
    if type(limit) is not int or not 1<=limit<=30: raise ValueError("limit must be 1-30")
    data=api({"action":"query","format":"json","formatversion":2,"generator":"search",
              "gsrsearch":q+" filetype:video","gsrnamespace":6,"gsrlimit":limit,
              "prop":"imageinfo","iiprop":"url|mime|size|sha1|extmetadata","iilimit":1,
              "iiextmetadatalanguage":"en"})
    pages=data.get("query",{}).get("pages",[])
    if not isinstance(pages,list) or len(pages)>limit: raise ValueError("unexpected API pages")
    found=[]; rejected=0
    for page in sorted(pages,key=lambda p:p.get("index",0)):
        try:
            c=candidate(page);found.append({"candidate":c,"sha256":sha(c)})
        except (ValueError,KeyError,IndexError,TypeError,AttributeError):
            rejected+=1
    return {"query":q,"candidates":found,"rejected":rejected,
            "more_results_available":"continue" in data,"rights":"metadata only; manual review required"}

def fetch(c,destination):
    validate_candidate(c)
    # Download bounded bytes only from allowlisted host. No redirects or implicit retries.
    count=0; h=hashlib.sha1(usedforsecurity=False)
    with open_url(c["download_url"]) as response:
        declared=response.headers.get("Content-Length")
        if declared is not None and int(declared)!=c["size"]: raise ValueError("source size changed")
        with Path(destination).open("xb") as out:
            while True:
                block=response.read(1024*1024)
                if not block: break
                count+=len(block)
                if count>c["size"] or count>MAX_BYTES: raise ValueError("download exceeds reviewed size")
                h.update(block);out.write(block)
    if count!=c["size"] or h.hexdigest()!=c["sha1"]: raise ValueError("source bytes do not match reviewed revision")

def table(studio):
    studio.db.execute("""CREATE TABLE IF NOT EXISTS documentary_footage(
        id TEXT PRIMARY KEY, project TEXT NOT NULL, number INTEGER NOT NULL,
        candidate TEXT NOT NULL, asset TEXT NOT NULL REFERENCES media_assets(id),
        state TEXT NOT NULL, review TEXT,
        FOREIGN KEY(project,number) REFERENCES scenes(project,number))""")

def retrieve(studio,project,number,c,reviewed_sha):
    snapshot(studio,project);existing_slot(studio,project,number,"visual")
    if validate_candidate(c)!=reviewed_sha: raise ValueError("candidate review digest mismatch")
    key=sha({"project":project,"number":number,"candidate":c})
    table(studio)
    if studio.db.execute("SELECT 1 FROM documentary_footage WHERE id=?",(key,)).fetchone():
        raise ValueError("candidate already retrieved; inspect existing asset")
    # Recheck exact source metadata before fetching: caller-supplied license claims are not authoritative.
    fresh=api({"action":"query","format":"json","formatversion":2,"titles":c["title"],
               "prop":"imageinfo","iiprop":"url|mime|size|sha1|extmetadata","iilimit":1,
               "iiextmetadatalanguage":"en"}).get("query",{}).get("pages",[])
    if not isinstance(fresh,list) or len(fresh)!=1 or candidate(fresh[0])!=c:
        raise ValueError("Commons source metadata changed; review candidate again")
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/("footage"+MIMES[c["mime"]])
        fetch(c,path)
        aid=studio.import_media(path,"video")
    asset=studio.asset(aid)
    with studio.db:
        studio.db.execute("INSERT INTO documentary_footage VALUES(?,?,?,?,?,'pending',NULL)",(key,project,number,json.dumps(c,sort_keys=True),aid))
    return {"id":key,"asset":aid,"sha256":asset["sha256"],"state":"pending","source":c,"rights":"not cleared"}

def attach_reviewed(studio,key,asset_sha,reviewer,credit,review_note):
    reviewer=text(reviewer,100);credit=text(credit);review_note=text(review_note)
    table(studio)
    row=studio.db.execute("SELECT project,number,candidate,asset,state FROM documentary_footage WHERE id=?",(key,)).fetchone()
    if not row or row[4]!="pending": raise ValueError("pending footage required")
    project,number,raw,aid,_=row; c=json.loads(raw);validate_candidate(c)
    asset=studio.asset(aid)
    if asset["sha256"]!=asset_sha: raise ValueError("footage approval digest mismatch")
    review={"reviewer":reviewer,"credit":credit,"review_note":review_note,"review_date":date.today().isoformat(),
            "source_page":c["page_url"],"license_url":c["license_url"],"asset_sha256":asset_sha}
    with studio.db:
        existing_slot(studio,project,number,"visual")
        studio.db.execute("INSERT INTO shot_media VALUES(?,?,'visual',?)",(project,number,aid))
        changed=studio.db.execute("UPDATE documentary_footage SET state='accepted',review=? WHERE id=? AND state='pending'",(json.dumps(review,sort_keys=True),key)).rowcount
        if changed!=1: raise ValueError("footage state conflict")
    return {"id":key,"asset":aid,"review":review,"status":"operator reviewed; independent rights clearance not established"}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("search");a.add_argument("query");a.add_argument("--limit",type=int,default=12)
    a=sub.add_parser("retrieve");a.add_argument("project");a.add_argument("number",type=int);a.add_argument("candidate_json");a.add_argument("sha256")
    a=sub.add_parser("attach");a.add_argument("id");a.add_argument("asset_sha256");a.add_argument("reviewer");a.add_argument("credit");a.add_argument("note")
    x=p.parse_args()
    if x.cmd=="search": result=discover(x.query,x.limit)
    else:
        s=ProductionStudio(x.root)
        try:
            if x.cmd=="retrieve": result=retrieve(s,x.project,x.number,json.loads(Path(x.candidate_json).read_text()),x.sha256)
            else: result=attach_reviewed(s,x.id,x.asset_sha256,x.reviewer,x.credit,x.note)
        finally:s.db.close()
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=="__main__":main()
