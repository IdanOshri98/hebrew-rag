"""Run once from the local checkout. No push, deploy, reset or deletion of user data."""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile
import save_rag_v2 as migration

root = migration.ROOT
os.chdir(root)
git, check = migration.git, migration.require
check(git("branch","--show-current").startswith("release/rag-v2"),"Create a release/rag-v2 branch first")
check(not git("diff","--cached","--name-only"),"Index is not empty. Review staged changes first.")
check(not git("ls-files","--",".env") and git("check-ignore",".env")==".env","Check .env protection")
moves = {n:"deploy/"+n for n in ["deploy_ask.py","deploy_health.py","upgrade_ask.py","lambda-trust-policy.json"]}
for n in ["Dockerfile.ask","Dockerfile.lambda"]:
    for suffix in ("",".dockerignore"):
        moves[n+suffix] = "deploy/docker/"+n+suffix
moves["test_ask_setup.py"]="tests/test_ask_setup.py"
for n in ["ASK_SETUP.md","RAG_V2.md"]:
    moves[n]="docs/archive/"+n
files = list(dict.fromkeys(migration.FILES + list(moves) + ["README.md",".gitignore"]))
for f in files:
    check(Path(f).is_file() and not Path(f).is_symlink(),"Missing or unexpected input: "+f)
for src,dst in moves.items():
    check(not Path(dst).exists(),"Destination exists: "+dst)
    check(not git("ls-files","--",src),"Expected an untracked file: "+src)
old = {f:Path(f).read_bytes() for f in files}
def change(path, before, after):
    s=path.read_text(encoding="utf-8")
    check(before in s,"Unexpected source: "+path.name)
    path.write_text(s.replace(before,after),encoding="utf-8")

with tempfile.TemporaryDirectory() as t:
    work = Path(t).resolve()
    for f,b in old.items():
        (work/f).parent.mkdir(exist_ok=True,parents=True)
        (work/f).write_bytes(b)
    # Isolate the earlier migration and all offline checks from the developer index.
    subprocess.run(["git","init","-q","-b","release/rag-v2-check"],cwd=work,check=True)
    migration.ROOT=work
    try:
        migration.migrate()
    finally:
        migration.ROOT=root
    for a,b in moves.items():
        (work/b).parent.mkdir(exist_ok=True,parents=True)
        (work/a).rename(work/b)
    for f in ["deploy/__init__.py","tests/__init__.py"]:
        if Path(f).exists():
            shutil.copyfile(f,work/f)
        else:
            (work/f).touch()
    for f in ["deploy/deploy_ask.py","deploy/deploy_health.py","deploy/upgrade_ask.py"]:
        change(work/f,"Path(__file__).resolve().parent","Path(__file__).resolve().parents[1]")
    for f in ["tests/test_ask_setup.py","deploy/upgrade_ask.py"]:
        change(work/f,"import deploy_ask as d","from deploy import deploy_ask as d")
    change(work/"deploy/deploy_health.py",'"Dockerfile.lambda"','"deploy/docker/Dockerfile.lambda"')
    change(work/"deploy/deploy_ask.py",'"Dockerfile.ask"','"deploy/docker/Dockerfile.ask"')
    change(work/"deploy/upgrade_ask.py",'"Dockerfile.ask","Dockerfile.ask.dockerignore"',
           '"deploy/docker/Dockerfile.ask","deploy/docker/Dockerfile.ask.dockerignore"')
    change(work/"deploy/upgrade_ask.py","        shutil.copyfile(ROOT / filename",
           "        (folder / filename).parent.mkdir(parents=True, exist_ok=True)\n        shutil.copyfile(ROOT / filename")
    change(work/"tools/check_rag_v2.py",'root/"Dockerfile.ask.dockerignore"','root/"deploy/docker/Dockerfile.ask.dockerignore"')
    shutil.copyfile(root/"tools/README.v2.md",work/"README.md")
    doc=work/"docs/aws-rag-v2.md"
    text=doc.read_text(encoding="utf-8")
    text=text[:text.index("The existing Lambda")]+text[text.index("## Request lifecycle"):text.index("## Local release")]
    doc.write_text(text+"""## Release commands

From the repository root use uv run python -m deploy.upgrade_ask preview,
then deploy instead of preview only for an intended release. The script prints
the old digest. Record it for rollback. Verify with uv run python -m deploy.upgrade_ask verify.
A rollback of the image does not revert IAM or timeout changes.
The scripts use the developer's AWS profile and Docker Desktop on Windows.
""",encoding="utf-8")
    with (work/".gitignore").open("a",encoding="utf-8") as f:
        f.write("\n# Local credentials and generated experiment artifacts\n.env.*\n!.env.example\n/data/chunk_contexts.jsonl\n/results/baseline_full_before_*.jsonl\n")
    for f in (work/"deploy").glob("*.py"):
        compile(f.read_bytes(),str(f),"exec")
    for cmd in [["-m","tests.test_ask_setup"],["tools/check_rag_v2.py"],
                ["-c","from deploy.upgrade_ask import stage,ROOT; from pathlib import Path; stage(ROOT/'build-check'); assert (ROOT/'build-check/deploy/docker/Dockerfile.ask').is_file()"]]:
        subprocess.run([sys.executable,*cmd],cwd=work,check=True)
    targets=[moves.get(f,f) for f in files]+["deploy/__init__.py","tests/__init__.py"]
    staged=[f for f in targets if not f.startswith("docs/archive/") and f!="tools/save_rag_v2.py"]
    check(not (root/"docs/archive/README-before-v2.md").exists(),"Previous README archive already exists")
    for f in ["tools/README.v2.md","tools/organize_v2.py","tools/save_rag_v2.py"]:
        check(not git("ls-files","--",f),"Restore migration tools as untracked files only")
    check(all(Path(f).read_bytes()==v for f,v in old.items()),"Source changed during checks")
    backup=Path(tempfile.mkdtemp(prefix="rag-backup-",dir=git("rev-parse","--absolute-git-dir")))
    for f,v in old.items():
        (backup/f).parent.mkdir(parents=True,exist_ok=True)
        (backup/f).write_bytes(v)
    print("Local backup:",backup)
    for f in targets:
        p=root/f
        p.parent.mkdir(parents=True,exist_ok=True)
        if not p.exists() or p.read_bytes()!=(work/f).read_bytes():
            shutil.copyfile(work/f,p)
    (root/"docs/archive/README-before-v2.md").write_bytes(old["README.md"])
    for f in moves:
        if (root/f).read_bytes()==old[f]:
            (root/f).unlink()
    git("add","--",*staged)
    print(git("diff","--cached","--stat"))
    print("Review the staged diff. Experiments, results, archived docs and datasets were not staged.")
