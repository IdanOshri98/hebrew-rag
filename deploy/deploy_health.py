"""First public health deployment. Run with Python from a clean checkout."""
import json
import os
import subprocess as sp
import sys
import time
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

os.chdir(Path(__file__).resolve().parents[1])
region, profile = "eu-north-1", "hebrew-rag"
name = "hebrew-rag-health"
role = name + "-logs"
group = "/aws/lambda/" + name
tag = "first-" + uuid.uuid4().hex[:12]
os.environ["AWS_PAGER"] = ""

def aws(*args, missing=None):
    p = sp.run(["aws", "--profile", profile, "--region", region, "--output", "json", *args],
               check=False, capture_output=True, encoding="utf-8", errors="replace")
    if p.returncode:
        if missing and f"({missing})" in p.stderr:
            return None
        raise RuntimeError(p.stderr.strip())
    return json.loads(p.stdout) if p.stdout.strip() else {}

def check(url):
    with urlopen(url + "/health", timeout=40) as r:
        if r.status != 200 or json.load(r) != {"status": "ok"} or not r.headers.get("X-Request-ID"):
            raise ValueError(f"GET {url}/health: expected 200, status ok and X-Request-ID. HTTP {r.status}, X-Request-ID={r.headers.get('X-Request-ID')}")
        rid = r.headers["X-Request-ID"]
    try:
        urlopen(Request(url + "/ask", data=b"{}", headers={"Content-Type":"application/json"}), timeout=15)
    except HTTPError as e:
        if e.code == 404:
            return rid
        raise
    raise ValueError("Unexpected public /ask route")

def smoke():
    port = int(os.getenv("HEBREW_RAG_TEST_PORT", "8000"))
    if not 1 <= port <= 65535:
        raise ValueError("Invalid HEBREW_RAG_TEST_PORT")
    url = f"http://127.0.0.1:{port}"
    print(f"Testing {url}/health and POST /ask", flush=True)
    cid = sp.check_output(["docker", "run", "-d", "-p", f"127.0.0.1:{port}:8000", tag], text=True).strip()
    try:
        for attempt in range(30):
            try:
                rid = check(url)
                print("GET /health 200, POST /ask 404. Request ID:", rid)
                return
            except HTTPError as err:
                raise RuntimeError(f"{err.url} returned HTTP {err.code}: {err.reason}") from err
            except (URLError, ConnectionError, TimeoutError) as err:
                if attempt in (0, 9, 19, 29):
                    print(f"Attempt {attempt+1}: {err!r}", flush=True)
                if attempt == 29:
                    raise
                time.sleep(1)
    except Exception:
        sp.run(["docker", "logs", "--tail", "30", cid], check=False)
        raise
    finally:
        sp.run(["docker", "rm", "-f", cid], check=True)

def deploy():
    if "--local" not in sys.argv:
        preflight()
    build_and_push()

def preflight():
    account = aws("sts","get-caller-identity")["Account"]
    print("AWS account ending",account[-4:],region,name,flush=True)
    fn = ["--function-name",name]
    if aws("lambda","get-function-configuration",*fn,missing="ResourceNotFoundException"):
        sys.exit("Function already exists. No changes made. Use --verify to test an existing URL.")

def build_and_push():
    fn = ["--function-name",name]
    sp.run(["docker","buildx","build","--platform","linux/amd64","--provenance=false",
            "--sbom=false","--load","-f","deploy/docker/Dockerfile.lambda","-t",tag,"."],check=True)
    smoke()
    print("Local health and isolation checks passed.", flush=True)
    if "--local" in sys.argv:
        return
    repo = aws("ecr","describe-repositories","--repository-names",name,missing="RepositoryNotFoundException")
    if not repo:
        repo = aws("ecr","create-repository","--repository-name",name)["repository"]
    else:
        repo = repo["repositories"][0]
    uri = repo["repositoryUri"]
    password = sp.check_output(["aws","ecr","get-login-password","--profile",profile,"--region",region])
    sp.run(["docker","login","--username","AWS","--password-stdin",uri.split("/")[0]],input=password,check=True)
    image = uri + ":" + tag
    sp.run(["docker","tag",tag,image],check=True)
    sp.run(["docker","push",image],check=True)
    digest = aws("ecr","describe-images","--repository-name",name,"--image-ids","imageTag="+tag)["imageDetails"][0]["imageDigest"]
    trust = {"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}
    existing = aws("iam","get-role","--role-name",role,missing="NoSuchEntity")
    if existing:
        if existing["Role"].get("Description") != "Hebrew RAG health deployment logs only" or existing["Role"]["AssumeRolePolicyDocument"] != trust:
            sys.exit("Role name collision. Inspect IAM before proceeding.")
        arn = existing["Role"]["Arn"]
    else:
        with TemporaryDirectory() as d:
            policy = Path(d)/"trust.json"
            policy.write_text(json.dumps(trust),encoding="ascii")
            arn = aws("iam","create-role","--role-name",role,"--description","Hebrew RAG health deployment logs only",
                      "--assume-role-policy-document","file://"+str(policy))["Role"]["Arn"]
    aws("iam","attach-role-policy","--role-name",role,"--policy-arn","arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole")
    for i in range(10):
        try:
            aws("lambda","create-function",*fn,"--package-type","Image","--code","ImageUri="+uri+"@"+digest,
                "--architectures","x86_64","--role",arn,"--memory-size","1024","--timeout","30",
                "--environment","Variables={PUBLIC_HEALTH_ONLY=1}")
            break
        except RuntimeError as err:
            if "cannot be assumed" not in str(err) or i==9:
                raise
            time.sleep(5)
    aws("lambda","wait","function-active-v2",*fn)
    aws("lambda","create-function-url-config",*fn,"--auth-type","NONE")
    for sid, action, opts in [
        ("PublicHealthURL","lambda:InvokeFunctionUrl",["--function-url-auth-type","NONE"]),
        ("OnlyViaURL","lambda:InvokeFunction",["--invoked-via-function-url"])]:
        aws("lambda","add-permission",*fn,"--statement-id",sid,"--principal","*","--action",action,*opts)

def verify():
    url = aws("lambda","get-function-url-config","--function-name",name)["FunctionUrl"].rstrip("/")
    print(url+"/health",flush=True)
    start = int(time.time()*1000)-60000
    for i in range(8):
        try:
            rid = check(url)
            break
        except (URLError, ConnectionError, TimeoutError):
            if i==7:
                raise
            time.sleep(4)
    print("GET /health 200, POST /ask 404. Request ID:",rid,flush=True)
    print("https://eu-north-1.console.aws.amazon.com/cloudwatch/home?region=eu-north-1#logsV2:log-groups/log-group/$252Faws$252Flambda$252F"+name)
    for _ in range(30):
        events = aws("logs","filter-log-events","--log-group-name",group,"--start-time",str(start),
                     "--filter-pattern",json.dumps(rid),missing="ResourceNotFoundException")
        for event in (events or {}).get("events",[]):
            msg = event["message"]
            if rid in msg and "/health" in msg:
                print("CloudWatch:",msg)
                return
        time.sleep(5)
    sys.exit("Log not visible yet. Retry with --verify in a few minutes.")

if __name__ == "__main__":
    if sys.argv[1:] == ["--verify"]:
        verify()
    elif sys.argv[1:] == ["--local"]:
        deploy()
    elif not sys.argv[1:]:
        deploy()
        verify()
    else:
        sys.exit("Use --local for local testing, no arguments for first deploy or --verify to check.")
