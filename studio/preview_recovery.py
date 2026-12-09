"""Owner-reviewed recovery of an existing complete preview, never a rerender."""
from . import agents
from .documentary import sha
from .screenplay import string

def plan(s,key,reviewer):
    r=agents.current(s,key)
    if r["state"] not in ("rendering","needs_review"):raise ValueError("interrupted render required")
    q=agents.technical_review(s,key)
    body={"run":key,"state":r["state"],"quality":q,"reviewer":string(reviewer,"reviewer",100),
          "scope":"recover existing preview only; not release"}
    return {"body":body,"sha256":sha(body)}

def recover(s,record,key):
    if not isinstance(record,dict) or set(record)!={"body","sha256"} or record["sha256"]!=key or sha(record["body"])!=key:
        raise ValueError("recovery approval mismatch")
    b=record["body"]
    if plan(s,b["run"],b["reviewer"])!=record:raise ValueError("recovery plan changed")
    # No engine call. Existing agent implementation checks the complete package.
    r=agents.recover_preview(s,b["run"])
    with s.db:
        agents.event(s,b["run"],"quality","owner_recovery",{"reviewer":b["reviewer"],"sha256":key})
    return r
