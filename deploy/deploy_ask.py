"""Run locally from the project root. No secret values in CLI arguments or logs."""
import hashlib
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory

import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.exceptions import ClientError
from botocore.httpsession import URLLib3Session
from dotenv import dotenv_values

REGION, PROFILE = "eu-north-1", "hebrew-rag"
FN, ROLE, REPO = "hebrew-rag-ask", "hebrew-rag-ask-runtime", "hebrew-rag-health"
KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "SUPABASE_URL", "SUPABASE_KEY", "COHERE_API_KEY")
NAMES = ["/hebrew-rag/" + key for key in KEYS]


def session():
    # Use the existing AWS CLI login, even if local boto3 lacks login support.
    raw = subprocess.check_output(["aws","configure","export-credentials","--profile",
                                   PROFILE,"--format","process","--no-cli-pager"])
    c = json.loads(raw)
    return boto3.Session(aws_access_key_id=c["AccessKeyId"],
                         aws_secret_access_key=c["SecretAccessKey"],
                         aws_session_token=c.get("SessionToken"), region_name=REGION)


def seed(ssm):
    data = dotenv_values(".env", interpolate=False)
    missing = [k for k in KEYS if not (data.get(k) or "").strip()]
    if missing:
        sys.exit("Missing .env fields: " + ", ".join(missing))
    if not data["SUPABASE_URL"].startswith("https://"):
        sys.exit("Expected an HTTPS Supabase URL")
    for key, name in zip(KEYS, NAMES):
        try:
            ssm.put_parameter(Name=name, Value=data[key], Type="SecureString",
                              Tier="Standard", Overwrite=False)
        except ssm.exceptions.ParameterAlreadyExists:
            pass
        item = ssm.get_parameter(Name=name, WithDecryption=True)["Parameter"]
        if item["Type"] != "SecureString" or item["Value"] != data[key]:
            sys.exit("Existing parameter differs. No overwrite: " + name)
        print(name, "SecureString verified")


def policy(account):
    return {"Version":"2012-10-17","Statement":[{
        "Effect":"Allow","Action":"ssm:GetParameters",
        "Resource":[f"arn:aws:ssm:{REGION}:{account}:parameter{n}" for n in NAMES]}]}


def role(iam, account):
    trust = {"Version":"2012-10-17","Statement":[{"Effect":"Allow",
             "Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}
    try:
        info = iam.create_role(RoleName=ROLE, AssumeRolePolicyDocument=json.dumps(trust),
                               Tags=[{"Key":"Project","Value":FN}])["Role"]
    except iam.exceptions.EntityAlreadyExistsException:
        info = iam.get_role(RoleName=ROLE)["Role"]
        if {"Key":"Project","Value":FN} not in info.get("Tags",[]):
            sys.exit("Unrecognized role. Stopping.")
    iam.attach_role_policy(RoleName=ROLE,PolicyArn=
        "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole")
    iam.put_role_policy(RoleName=ROLE,PolicyName="ReadFiveRagParameters",
                        PolicyDocument=json.dumps(policy(account)))
    print("Runtime role configured:", ROLE)
    return info["Arn"]


def push(ecr):
    uri = ecr.describe_repositories(repositoryNames=[REPO])["repositories"][0]["repositoryUri"]
    registry = uri.split("/")[0]
    tag = "ask-" + uuid.uuid4().hex[:12]
    image = uri + ":" + tag
    subprocess.run(["docker","buildx","build","--platform","linux/amd64","--load",
                    "--provenance=false","--sbom=false","-f","deploy/docker/Dockerfile.ask","-t",image,"."],check=True)
    host = subprocess.check_output(["docker","context","inspect","desktop-linux",
                                    "--format","{{.Endpoints.docker.Host}}"],text=True).strip()
    if not host.startswith("npipe://"):
        sys.exit("Expected local Docker Desktop on Windows")
    token = ecr.get_authorization_token()["authorizationData"][0]["authorizationToken"]
    with TemporaryDirectory() as folder:
        path = Path(folder)/"config.json"
        path.write_text(json.dumps({"auths":{registry:{"auth":token}}}),encoding="ascii")
        subprocess.run(["docker","--config",folder,"--host",host,"push",image],check=True)
    digest = ecr.describe_images(repositoryName=REPO,imageIds=[{"imageTag":tag}])["imageDetails"][0]["imageDigest"]
    return uri + "@" + digest


def deploy(s, account):
    lam = s.client("lambda")
    fn = {"FunctionName":FN}
    try:
        lam.get_function(**fn)
    except lam.exceptions.ResourceNotFoundException:
        pass
    else:
        sys.exit("Function exists. Use verify. Existing code was not modified.")
    seed(s.client("ssm"))
    image = push(s.client("ecr"))
    arn = role(s.client("iam"),account)
    for i in range(10):
        try:
            lam.create_function(**fn,Role=arn,PackageType="Image",Code={"ImageUri":image},
                                MemorySize=1024,Timeout=60,Architectures=["x86_64"])
            break
        except lam.exceptions.InvalidParameterValueException as exc:
            if "cannot be assumed" not in str(exc) or i == 9:
                raise
            time.sleep(4)
    lam.get_waiter("function_active_v2").wait(**fn)
    lam.create_function_url_config(**fn, AuthType="AWS_IAM")
    print("Created authenticated Lambda. Run verify.")


def verify(s):
    cfg = s.client("lambda").get_function_url_config(FunctionName=FN)
    if cfg["AuthType"] != "AWS_IAM":
        sys.exit("Unexpected URL auth type")
    url = cfg["FunctionUrl"].rstrip("/") + "/ask"
    payload = json.dumps({"question":"למה נבנה הקולוסיאום ולמה שימש?"}).encode()
    http = URLLib3Session(timeout=50)
    def post(signed):
        request = AWSRequest(method="POST",url=url,data=payload,headers={
            "Content-Type":"application/json","X-Amz-Content-SHA256":hashlib.sha256(payload).hexdigest()})
        if signed:
            SigV4Auth(s.get_credentials().get_frozen_credentials(),"lambda",REGION).add_auth(request)
        return http.send(request.prepare())
    if post(False).status_code != 403:
        sys.exit("Expected anonymous HTTP 403. Check permissions.")
    print("Anonymous POST /ask: 403")
    r = post(True)
    print("Signed POST /ask:",r.status_code)
    if r.status_code != 200:
        sys.exit("Inspect CloudWatch /aws/lambda/" + FN)
    data = json.loads(r.content)
    if not isinstance(data.get("answer"),str) or not data["answer"].strip() or not isinstance(data.get("sources"),list):
        sys.exit("Unexpected response schema")
    print(data["answer"])
    print("Sources:",len(data["sources"]))
    if not data["sources"]:
        sys.exit("No sources. Verify retrieval separately.")


if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parents[1])
    if sys.argv[1:] not in (["seed"],["deploy"],["verify"]):
        sys.exit("Select seed, deploy or verify")
    try:
        s = session()
        account = s.client("sts").get_caller_identity()["Account"]
        if account != "256663927261":
            sys.exit("Unexpected AWS account")
        if sys.argv[1] == "seed":
            seed(s.client("ssm"))
        elif sys.argv[1] == "deploy":
            deploy(s,account)
        else:
            verify(s)
    except ClientError as exc:
        sys.exit(exc.operation_name + ": " + exc.response["Error"]["Code"])
