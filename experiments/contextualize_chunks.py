import argparse
import json
from collections import defaultdict
from pathlib import Path

from anthropic import Anthropic


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, required=True)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be at least 1")

    chunks_by_page = defaultdict(list)
    with Path("data/chunks.jsonl").open(encoding="utf-8") as file:
        for line in file:
            if line.strip():
                chunk = json.loads(line)
                page_id, _ = chunk["id"].rsplit("_", 1)
                chunks_by_page[page_id].append(chunk)

    output_path = Path("data/chunk_contexts.jsonl")
    completed_ids = set()
    if output_path.exists():
        with output_path.open(encoding="utf-8") as file:
            completed_ids = {
                json.loads(line)["id"] for line in file if line.strip()
            }

    client = Anthropic()
    processed = 0
    cost_usd = 0.0

    with output_path.open("a", encoding="utf-8") as output:
        for path in sorted(Path("data/clean").glob("*.json")):
            document = json.loads(path.read_text(encoding="utf-8"))
            pending = [
                chunk for chunk in chunks_by_page[str(document["pageid"])]
                if chunk["id"] not in completed_ids
            ][:args.limit - processed]

            document_block = {
                "type": "text",
                "text": (
                    f"<document>\nTitle: {document['title']}\n"
                    f"{document['content']}\n</document>"
                ),
            }
            if len(pending) > 1:
                document_block["cache_control"] = {"type": "ephemeral"}

            for chunk in pending:
                chunk_prompt = (
                    f"<chunk>\nSection: {chunk['section']}\n"
                    f"{chunk['text']}\n</chunk>\n\n"
                    "Write one short English sentence that situates this chunk "
                    "within the document for a search system. Identify its "
                    "specific place or subject. Use only information supported "
                    "by the document. Return only the sentence."
                )
                response = client.messages.create(
                    model="claude-haiku-4-5-20251001",
                    max_tokens=128,
                    messages=[{
                        "role": "user",
                        "content": [
                            document_block,
                            {"type": "text", "text": chunk_prompt},
                        ],
                    }],
                )
                context = "".join(
                    block.text for block in response.content if block.type == "text"
                ).strip()
                if not context or response.stop_reason == "max_tokens":
                    raise RuntimeError(f"Incomplete context for {chunk['id']}")

                output.write(json.dumps(
                    {"id": chunk["id"], "context": context},
                    ensure_ascii=False,
                ) + "\n")
                output.flush()
                completed_ids.add(chunk["id"])

                usage = response.usage
                cost_usd += (
                    usage.input_tokens
                    + 1.25 * (usage.cache_creation_input_tokens or 0)
                    + 0.10 * (usage.cache_read_input_tokens or 0)
                    + 5.0 * usage.output_tokens
                ) / 1_000_000

                processed += 1
                print(f"[{processed}/{args.limit}] {chunk['id']}: {context}", flush=True)

            if processed >= args.limit:
                break

    print(f"Saved {processed} new contexts to {output_path}")
    print(f"Estimated API cost for this run: ${cost_usd:.4f}")


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    main()