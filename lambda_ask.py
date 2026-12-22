"""Authenticated Lambda only. Load configuration before importing project modules."""
import os
import uuid
import boto3
from fastapi import FastAPI, Request

PREFIX = "/hebrew-rag/"
KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "SUPABASE_URL", "SUPABASE_KEY", "COHERE_API_KEY")
NAMES = [PREFIX + key for key in KEYS]


def load_settings(ssm):
    response = ssm.get_parameters(Names=NAMES, WithDecryption=True)
    values = {item["Name"]: item["Value"] for item in response["Parameters"]
              if item["Type"] == "SecureString" and item["Value"].strip()}
    if set(values) != set(NAMES):
        raise RuntimeError("Missing or invalid SSM configuration")
    # Process memory only. Lambda configuration and the Docker image contain no keys.
    os.environ.update({key: values[PREFIX + key] for key in KEYS})


load_settings(boto3.client("ssm"))
from main import ask, get_status  # noqa: E402 - requires SSM settings above

app = FastAPI(openapi_url=None, redirect_slashes=False)
app.add_api_route("/health", get_status, methods=["GET"])
app.add_api_route("/ask", ask, methods=["POST"])


@app.middleware("http")
async def trace(request: Request, call_next):
    request.state.request_id = str(uuid.uuid4())
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    return response
