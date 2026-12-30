import argparse
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI
from supabase import create_client

parser = argparse.ArgumentParser(description="Embed chunks and save them to Supabase.")
parser.add_argument("--size", type=int, choices=(300, 900))
parser.add_argument("--contextual", action="store_true")
args = parser.parse_args()

if args.contextual and args.size is not None:
    parser.error("--contextual uses the default 600-token chunks; omit --size")

suffix = "" if args.size is None else f"_{args.size}"
CHUNKS_PATH = Path(f"data/chunks{suffix}.jsonl")
TABLE_NAME = "chunks_contextual" if args.contextual else f"chunks{suffix}"

BATCH_SIZE = 100

def load_chunks():
    with CHUNKS_PATH.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


load_dotenv()

client = OpenAI()

supabase = create_client(
    os.environ["SUPABASE_URL"],
    os.environ["SUPABASE_KEY"]
)

chunks = load_chunks()
total_tokens = 0

contexts = {}
if args.contextual:
    with Path("data/chunk_contexts.jsonl").open(encoding="utf-8") as file:
        for line in file:
            if line.strip():
                row = json.loads(line)
                contexts[row["id"]] = row["context"]

    missing = [chunk["id"] for chunk in chunks if chunk["id"] not in contexts]
    if missing:
        raise SystemExit(f"Missing context for {len(missing)} chunks.")

if args.contextual:
    saved_ids = set()
    page_size = 500

    for offset in range(0, len(chunks), page_size):
        page = (
            supabase.table(TABLE_NAME)
            .select("id")
            .order("id")
            .range(offset, offset + page_size - 1)
            .execute()
            .data
        )
        saved_ids.update(row["id"] for row in page)
        if len(page) < page_size:
            break

    chunks = [chunk for chunk in chunks if chunk["id"] not in saved_ids]
    BATCH_SIZE = 25
    print(f"Remaining chunks: {len(chunks)}", flush=True)

for start in range(0, len(chunks), BATCH_SIZE):
    batch = chunks[start:start + BATCH_SIZE]
    texts = [chunk["text"] for chunk in batch]

    if args.contextual:
        texts = [
            contexts[chunk["id"]] + "\n\n" + chunk["text"]
            for chunk in batch
        ]

    response = client.embeddings.create(
        model="text-embedding-3-small",
        input=texts,
        dimensions=1536,
    )

    total_tokens +=  response.usage.total_tokens

    rows = []

    for item in response.data:
        chunk = batch[item.index]

        rows.append({
            "id": chunk["id"],
            "text": chunk["text"],
            "title": chunk["title"],
            "url": chunk["url"],
            "section": chunk["section"],
            "embedding": item.embedding,
        })

    supabase.table(TABLE_NAME).upsert(rows, on_conflict="id").execute()

    print(f"Saved {start + len(batch)}/{len(chunks)}")

print("Total tokens used:", total_tokens)