"""Offline checks only. Never connects to AWS or to the external providers."""
import json
import os
import runpy
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import Request
from fastapi.testclient import TestClient

from deploy import deploy_ask as d


def ask(req: Request):
    return {"id": req.state.request_id}

def test_setup():
    values = {key:"dummy" for key in d.KEYS}
    values["SUPABASE_URL"] = "https://example.invalid"
    client = MagicMock()
    items = [{"Name":name,"Type":"SecureString","Value":values[key]}
             for key,name in zip(d.KEYS,d.NAMES)]
    client.get_parameter.side_effect = [{"Parameter":p} for p in items]
    with patch.object(d,"dotenv_values",return_value=values):
        d.seed(client)
    assert client.put_parameter.call_count == 5
    assert all(not c.kwargs["Overwrite"] for c in client.put_parameter.call_args_list)
    client.get_parameters.return_value = {"Parameters":items}
    with patch.dict(os.environ,{}), patch("boto3.client",return_value=client), patch.dict(sys.modules,{"main":SimpleNamespace(ask=ask,get_status=lambda:{"status":"ok"})}):
        app = runpy.run_path("lambda_ask.py")["app"]
        with TestClient(app) as api:
            assert api.get("/health").status_code == 200
            for _ in range(2):
                r = api.post("/ask")
                assert r.json()["id"] == r.headers["X-Request-ID"]
            assert api.post("/chat").status_code == 404
    client.get_parameters.assert_called_once_with(Names=d.NAMES,WithDecryption=True)
    allowed = d.policy("123")["Statement"][0]
    assert allowed["Action"] == "ssm:GetParameters"
    assert len(allowed["Resource"]) == 5 and "*" not in str(allowed)
    s = MagicMock()
    s.client.return_value.get_function_url_config.return_value = {"FunctionUrl":"https://example.invalid/","AuthType":"AWS_IAM"}
    from botocore.credentials import Credentials
    s.get_credentials.return_value = Credentials("dummy","dummy")
    with patch.object(d,"URLLib3Session") as http:
        send = http.return_value.send
        send.side_effect = [SimpleNamespace(status_code=403), SimpleNamespace(status_code=200,content=json.dumps({"answer":"example","sources":[{}]}))]
        d.verify(s)
        assert "Authorization" not in send.call_args_list[0].args[0].headers
        assert "Authorization" in send.call_args_list[1].args[0].headers
if __name__ == "__main__":
    test_setup()
    print("Offline checks passed")
