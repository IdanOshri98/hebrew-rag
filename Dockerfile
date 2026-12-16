FROM python:3.13-slim
WORKDIR /app

RUN pip install --no-cache-dir uv

COPY . .
RUN uv sync --locked

CMD ["uv", "run", "--no-sync", "fastapi", "run", "main.py", "--host", "0.0.0.0", "--port", "8000"]