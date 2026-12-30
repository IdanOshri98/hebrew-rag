"""Windows, from project root. Reuses deploy_ask.py. No changes to tracked sources."""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from botocore.exceptions import ClientError
from dotenv import dotenv_values

from deploy import deploy_ask as d

ROOT = Path(__file__).resolve().parents[1]
KEY = "COHERE_API_KEY"
NAME = "/hebrew-rag/" + KEY
QUESTION = "למה נבנה הקולוסיאום ולמה שימש?"
FILES = ["main.py","settings.py","retrieval.py","reranking.py","lambda_ask.py",
         "rag_v2.py","deploy/docker/Dockerfile.ask","deploy/docker/Dockerfile.ask.dockerignore","uv.lock","pyproject.toml"]
FN = d.FN


def stage(folder):
    """Build the exact source files reviewed in Git."""
    for filename in FILES:
        (folder / filename).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / filename, folder / filename)


def preview():
    from main import get_llm
    from rag_v2 import run
    ranked=run(QUESTION,get_llm(),True)
    if not any("colosseum" in c["title"].lower() for c in ranked):
        sys.exit("No Colosseum title in top 5. Inspect the local experiment before deploying.")


def add_secret(s,account):
    ssm=s.client("ssm")
    key=dotenv_values(".env",interpolate=False).get(KEY)
    if not key or not key.strip():
        sys.exit("Missing COHERE_API_KEY")
    try:
        ssm.put_parameter(Name=NAME,Value=key,Type="SecureString",Tier="Standard",Overwrite=False)
    except ssm.exceptions.ParameterAlreadyExists:
        pass
    item=ssm.get_parameter(Name=NAME,WithDecryption=True)["Parameter"]
    if item["Type"]!="SecureString" or item["Value"]!=key:
        sys.exit("Existing Cohere parameter differs. No overwrite.")
    policy={"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":"ssm:GetParameters",
             "Resource":f"arn:aws:ssm:{d.REGION}:{account}:parameter{NAME}"}]}
    s.client("iam").put_role_policy(RoleName=d.ROLE,PolicyName="ReadRagCohereOnly",PolicyDocument=json.dumps(policy))
    print("Cohere parameter and scoped policy ready.")


def main(mode):
    os.chdir(ROOT)
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        stage(folder)
        if mode=="preview":
            return preview()
        s=d.session()
        account=s.client("sts").get_caller_identity()["Account"]
        if account!="256663927261" or FN!="hebrew-rag-ask":
            sys.exit("Unexpected target")
        lam=s.client("lambda")
        if lam.get_function_url_config(FunctionName=FN)["AuthType"]!="AWS_IAM":
            sys.exit("Expected IAM URL")
        current=lam.get_function(FunctionName=FN)
        cfg=current["Configuration"]
        if cfg["Role"]!=f"arn:aws:iam::{account}:role/{d.ROLE}":
            sys.exit("Unexpected execution role")
        if mode=="verify":
            return d.verify(s)
        if mode!="deploy":
            sys.exit("Choose preview, deploy or verify")
        preview()
        add_secret(s,account)
        print("Previous image for rollback:",current["Code"]["ResolvedImageUri"],flush=True)
        try:
            os.chdir(folder)
            image=d.push(s.client("ecr"))
        finally:
            os.chdir(ROOT)
        if cfg["Timeout"]<60:
            lam.update_function_configuration(FunctionName=FN,RevisionId=cfg["RevisionId"],Timeout=60)
            lam.get_waiter("function_updated_v2").wait(FunctionName=FN)
            cfg=lam.get_function_configuration(FunctionName=FN)
        lam.update_function_code(FunctionName=FN,ImageUri=image,RevisionId=cfg["RevisionId"])
        lam.get_waiter("function_updated_v2").wait(FunctionName=FN)
        result=lam.get_function(FunctionName=FN)
        if result["Code"]["ResolvedImageUri"]!=image:
            sys.exit("Unexpected deployed digest")
        print("Image updated. Verifying signed and unsigned requests.")
        d.verify(s)


if __name__=="__main__":
    try:
        main(sys.argv[1] if len(sys.argv)==2 else "preview")
    except ClientError as exc:
        sys.exit(exc.operation_name+": "+exc.response["Error"]["Code"])
    except Exception as exc:    # noqa: BLE001 - Avoid exposing sensitive deployment details
        sys.exit("Failed: "+type(exc).__name__+" in "+str(exc.__traceback__.tb_next.tb_lineno if exc.__traceback__.tb_next else "setup")+". Inspect locally. Do not share credentials.")
