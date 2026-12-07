"""Limited known-format secret check; not a complete security audit."""
import re
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
PATTERNS = [re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"), re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}\b"), re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"), re.compile(r"-----BEGIN (?:[A-Z0-9]+ )?PRIVATE KEY-----"), re.compile(r"\bsk-[A-Za-z0-9_-]{30,}\b")]
def scan(root):
    bad=[]
    for p in root.rglob('*'):
        if not p.is_file() or any(x in {'.git','__pycache__','.venv'} for x in p.relative_to(root).parts): continue
        if p.name == '.env' or p.suffix in {'.pem','.key'}: bad.append(str(p.relative_to(root))); continue
        if p.suffix not in {'.py','.md','.txt','.json','.yml','.yaml','.toml','.ini','.cfg'}: continue
        s=p.read_text(encoding='utf-8',errors='replace')
        if any(rx.search(s) for rx in PATTERNS): bad.append(str(p.relative_to(root)))
    return bad
if __name__=='__main__':
    bad=scan(ROOT)
    for p in bad: print('Review possible credential:',p)
    print('Known-format scan:', 'FAILED' if bad else 'PASS')
    raise SystemExit(bool(bad))
