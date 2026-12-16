"""One-time migration of the deployed V2 overlay into the local Git sources.
Run with uv run python tools/save_rag_v2.py from a separate local branch.
No network calls, pushes, history rewrites or AWS changes.
"""
import ast
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FILES = """main.py settings.py retrieval.py reranking.py rag_v2.py lambda_ask.py
Dockerfile.ask Dockerfile.ask.dockerignore deploy_ask.py upgrade_ask.py
test_ask_setup.py pyproject.toml uv.lock Dockerfile .dockerignore
Dockerfile.lambda Dockerfile.lambda.dockerignore lambda_health.py deploy_health.py
eval/collect_judge_cases.py eval/run_baseline.py eval/run_judge.py tool_demo.py
tools/save_rag_v2.py docs/aws-rag-v2.md tools/check_rag_v2.py""".split()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True,encoding="utf-8").strip()


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def migrate():
    branch = git("branch","--show-current")
    require(branch.startswith("release/rag-v2"), "Switch to a new release/rag-v2 branch first")
    require(not git("diff","--cached","--name-only"), "Existing staged changes. Finish reviewing those first.")
    require(not git("ls-files","--",".env"), "Tracked .env detected. Stop and review secrets.")
    require(git("check-ignore","--",".env")==".env", "Check .gitignore")
    originals = {f:(ROOT/f).read_bytes() for f in FILES}
    data = {f:b.decode("utf-8-sig").replace("\r\n","\n") for f,b in originals.items()}
    edits = {}
    source = data["main.py"]
    ask = next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name=="ask")
    calls = [n for n in ast.walk(ask) if isinstance(n,ast.Assign)
             and ast.unparse(n)=="chunks = retrieve(question, k=5)"]
    require(len(calls)==1 and "llm" in [a.arg for a in ask.args.args], "Unexpected main.ask")
    n = calls[0]
    lines = source.splitlines(keepends=True)
    space = " "*n.col_offset
    lines[n.lineno-1:n.end_lineno] = [space+"from rag_v2 import run as retrieve_v2\n",
                                     space+"chunks = retrieve_v2(question, llm)\n"]
    edits["main.py"] = "".join(lines)
    for f in ("lambda_ask.py","deploy_ask.py"):
        old = '"SUPABASE_URL", "SUPABASE_KEY")'
        require(data[f].count(old)==1 and "COHERE_API_KEY" not in data[f], "Unexpected "+f)
        edits[f] = data[f].replace(old, '"SUPABASE_URL", "SUPABASE_KEY", "COHERE_API_KEY")')
    edits["deploy_ask.py"] = edits["deploy_ask.py"].replace("ReadFourRagParameters","ReadFiveRagParameters").replace("Timeout=30,","Timeout=60,")
    f = "Dockerfile.ask.dockerignore"
    require(data[f].startswith("**\n") and "!rag_v2.py" not in data[f],"Unexpected "+f)
    edits[f] = data[f].rstrip()+"\n!rag_v2.py\n"
    edits["test_ask_setup.py"] = data["test_ask_setup.py"].replace("call_count == 4","call_count == 5").replace('len(allowed["Resource"]) == 4','len(allowed["Resource"]) == 5')
    f = "upgrade_ask.py"
    src = data[f]
    require(src.count("def stage(folder):")==1 and src.count("def preview():")==1,"Unexpected upgrade script")
    edits[f] = src[:src.index("def stage(folder):")]+'''def stage(folder):
    """Build the exact source files reviewed in Git."""
    for filename in FILES:
        shutil.copyfile(ROOT / filename, folder / filename)


'''+src[src.index("def preview():"):]
    data.update(edits)
    # Conservative check for common accidental secrets. Still review git diff before pushing.
    for path,source in data.items():
        if path.endswith(".py"):
            compile(source,path,"exec")
        secret = r"(?:sk-(?:ant-|proj-)?[a-zA-Z0-9_-]{20,}|AKIA[A-Z0-9]{16}|eyJ[\w-]{20,}\.eyJ|sb_secret_[\w-]{12,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)"
        require(not re.search(secret,source), "Review possible credential in "+path)
    with tempfile.TemporaryDirectory() as folder:
        for f,source in data.items():
            p=Path(folder)/f
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text(source,encoding="utf-8")
        for test in ["test_ask_setup.py","tools/check_rag_v2.py"]:
            subprocess.run([sys.executable,test],cwd=folder,check=True)
    for path in FILES:
        require((ROOT/path).read_bytes()==originals[path],"Source changed while testing")
    try:
        for f,source in edits.items():
            if b"\r\n" in originals[f]:
                source=source.replace("\n","\r\n")
            (ROOT/f).write_bytes(source.encode("utf-8"))
        git("add","--",*FILES)
    except BaseException:
        for f in edits:
            (ROOT/f).write_bytes(originals[f])
        raise
    print(git("diff","--cached","--stat"))
    print("Review git diff --cached before committing. No push or deployment performed.")


if __name__ == "__main__":
    migrate()
