"""Public Lambda entry point. Share the existing health handler only."""
import json
import time
from uuid import uuid4

from fastapi import FastAPI, Request

from main import get_status

app = FastAPI(openapi_url=None, redirect_slashes=False)
app.add_api_route("/health", get_status, methods=["GET"])


@app.middleware("http")
async def log_request(request: Request, call_next):
    request_id = str(uuid4())
    start = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    print(json.dumps({
        "request_id": request_id,
        "endpoint": "/health" if request.url.path == "/health" else "other",
        "status": response.status_code,
        "latency_ms": round((time.perf_counter() - start) * 1000, 2),
    }), flush=True)
    return response
