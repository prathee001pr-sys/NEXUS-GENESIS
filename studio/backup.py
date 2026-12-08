"""Verified local workspace snapshots. Stop all writers before backup/restore.

Backups contain private media and database records. Not encrypted; never publish
them. Model weights, external source files and disposable render cache excluded.
"""
import argparse
import json
import os
import re
import shutil
import sqlite3
import tempfile
from pathlib import Path
from urllib.parse import quote

from .production import digest_file,canonical
from .documentary import sha

DB="studio.sqlite3"
MANIFEST="backup-manifest.json"
DIRS=("media","assets","agent_exports")
MAX_FILES=20000
MAX_BYTES=200*1024**3
HEX=re.compile(r"^[0-9a-f]{64}$")

def scan(root,backup=False):
    root=Path(root)
    if root.is_symlink() or not root.is_dir():raise ValueError("regular workspace directory required")
    result={};total=0
    def add(p):
        nonlocal total
        if p.is_symlink() or not p.is_file():raise ValueError("regular backup file required")
        n=p.stat().st_size;total+=n
        if len(result)>=MAX_FILES or total>MAX_BYTES:raise ValueError("backup exceeds limits")
        result[p.relative_to(root).as_posix()]={"bytes":n,"sha256":digest_file(p)}
    add(root/DB)
    for name in DIRS:
        d=root/name
        if not d.exists() and not d.is_symlink():continue
        if d.is_symlink() or not d.is_dir():raise ValueError("invalid workspace directory")
        for directory,dirs,files in os.walk(d,followlinks=False):
            for n in dirs:
                if (Path(directory)/n).is_symlink():raise ValueError("symlink in workspace")
            for n in files:add(Path(directory)/n)
    if backup:
        for p in root.iterdir():
            if p.name not in (*DIRS,DB,MANIFEST):raise ValueError("unexpected backup entry")
    return result

def db_check(root):
    p=Path(root)/DB
    if p.is_symlink() or not p.is_file():raise ValueError("workspace database missing")
    conn=sqlite3.connect(p.resolve().as_uri()+"?mode=ro&immutable=1",uri=True)
    try:
        if conn.execute("PRAGMA integrity_check").fetchall()!=[("ok",)] or conn.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("database integrity check failed")
        tables={x[0] for x in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"projects","scenes","characters"}<=tables:raise ValueError("not a GENESIS database")
        def check(directory,name,digest):
            if not isinstance(name,str) or Path(name).name!=name or not HEX.fullmatch(digest):raise ValueError("invalid database media reference")
            f=Path(root)/directory/name
            if f.parent.is_symlink() or f.is_symlink() or not f.is_file() or digest_file(f)!=digest:raise ValueError("referenced media missing or changed")
        if "media_assets" in tables:
            for name,digest in conn.execute("SELECT filename,sha256 FROM media_assets"):check("media",name,digest)
        for name,digest in conn.execute("SELECT image,digest FROM scenes WHERE image IS NOT NULL"):check("assets",name,digest)
        return {"projects":conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0],"database":"integrity and foreign keys passed"}
    finally:conn.close()

def destination(source,dest):
    s=Path(source).resolve(strict=True);d=Path(dest).absolute()
    if d.exists() or d.is_symlink() or not d.parent.is_dir():raise ValueError("new destination under existing parent required")
    resolved=d.parent.resolve()/d.name
    if resolved==s or s in resolved.parents:raise ValueError("destination must be outside source")
    return resolved

def copy_files(src,dst,files):
    for name,info in files.items():
        p=src/name;q=dst/name
        if p.is_symlink() or not p.is_file():raise ValueError("source file changed")
        q.parent.mkdir(parents=True,exist_ok=True)
        with p.open("rb") as a,q.open("xb") as b:shutil.copyfileobj(a,b,1024*1024)
        if q.stat().st_size!=info["bytes"] or digest_file(q)!=info["sha256"]:raise ValueError("copied file digest mismatch")

def publish_directory(stage,dest,names):
    # Reserve a new directory exclusively; receipt is copied last by caller.
    dest.mkdir(mode=0o700)
    try:
        for n in names:
            p=stage/n;q=dest/n;q.parent.mkdir(parents=True,exist_ok=True)
            os.link(p,q)
    except Exception:
        shutil.rmtree(dest)
        raise

def backup(root,output):
    root=Path(root).resolve(strict=True);dest=destination(root,output)
    before=scan(root)
    with tempfile.TemporaryDirectory(prefix=".genesis-backup-",dir=dest.parent) as temp:
        stage=Path(temp)
        # SQLite backup API includes committed WAL content. All writers must be stopped.
        src=sqlite3.connect((root/DB).as_uri()+"?mode=ro",uri=True)
        dst=sqlite3.connect(stage/DB)
        try:src.backup(dst)
        finally:dst.close();src.close()
        copy_files(root,stage,{n:v for n,v in before.items() if n!=DB})
        if scan(root)!=before:raise ValueError("workspace changed during backup; stop all writers")
        db=db_check(stage);files=scan(stage)
        body={"version":1,"files":files,"database":db,"scope":"database, media, legacy assets and workspace agent exports; no cache/models/external assets"}
        record={"body":body,"sha256":sha(body)}
        (stage/MANIFEST).write_text(canonical(record),encoding="utf-8")
        publish_directory(stage,dest,list(files)+[MANIFEST])
    return {"directory":str(dest),"sha256":record["sha256"],"files":len(files),"database":db,"privacy":"private unencrypted backup"}

def verify(root,reviewed_sha):
    root=Path(root)
    p=root/MANIFEST
    if p.is_symlink() or not p.is_file() or p.stat().st_size>8*1024*1024:raise ValueError("backup manifest missing or invalid")
    record=json.loads(p.read_text(encoding="utf-8"));body=record["body"]
    if set(record)!={"body","sha256"} or record["sha256"]!=reviewed_sha or sha(body)!=reviewed_sha or body.get("version")!=1:raise ValueError("backup manifest approval mismatch")
    if scan(root,backup=True)!=body["files"]:raise ValueError("backup file inventory mismatch")
    if db_check(root)!=body["database"]:raise ValueError("backup database mismatch")
    return record

def restore(root,output,reviewed_sha):
    root=Path(root).resolve(strict=True);dest=destination(root,output)
    record=verify(root,reviewed_sha)
    with tempfile.TemporaryDirectory(prefix=".genesis-restore-",dir=dest.parent) as temp:
        stage=Path(temp)
        copy_files(root,stage,record["body"]["files"])
        if scan(stage)!=record["body"]["files"] or db_check(stage)!=record["body"]["database"]:raise ValueError("restored workspace mismatch")
        verify(root,reviewed_sha)
        publish_directory(stage,dest,list(record["body"]["files"]))
    return {"directory":str(dest),"backup_sha256":reviewed_sha,"database":record["body"]["database"],"status":"restored_new_workspace","warning":"reconcile external runtime jobs and model paths manually"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("backup");a.add_argument("workspace");a.add_argument("output")
    a=sub.add_parser("verify");a.add_argument("backup");a.add_argument("sha256")
    a=sub.add_parser("restore");a.add_argument("backup");a.add_argument("output");a.add_argument("sha256")
    x=p.parse_args()
    if x.cmd=="backup":r=backup(x.workspace,x.output)
    elif x.cmd=="verify":r=verify(x.backup,x.sha256)
    else:r=restore(x.backup,x.output,x.sha256)
    print(json.dumps(r,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
