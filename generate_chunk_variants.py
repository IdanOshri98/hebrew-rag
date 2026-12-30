from pathlib import Path

from experiments.chunk import save_all_chunks

check_path = Path("data/chunks_600_check.jsonl")
save_all_chunks(output_path=check_path, max_tokens=600)

for size in (300, 900):
    output_path = f"data/chunks_{size}.jsonl"
    documents, chunks, average = save_all_chunks(
        output_path=output_path,
        max_tokens=size,
    )
    print(f"{output_path}: {documents} documents, {chunks} chunks, {average:.1f} tokens on average")
    
baseline = Path("data/chunks.jsonl").read_text(encoding="utf-8")
regenerated = check_path.read_text(encoding="utf-8")
print(f"Baseline matches: {baseline == regenerated}")