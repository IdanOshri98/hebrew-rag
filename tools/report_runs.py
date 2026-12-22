"""Read saved evaluations only. Use --write to refresh the project's two summary tables."""
import json
import sys
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
RUNS = {"Translated vector":"hebrew_translated_vector_600.jsonl",
        "Translated vector + reranking":"hebrew_rerank_600.jsonl",
        "Contextual retrieval":"hebrew_contextual_600.jsonl"}


def summarize(path):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    if not rows or any(not isinstance(r,dict) or not {"recall_at_5","reciprocal_rank"} <= r.keys() for r in rows):
        raise SystemExit(f"Check schema for {path.name}: {list(rows[0]) if rows and isinstance(rows[0],dict) else 'unknown'}")
    scored = [r for r in rows if r["recall_at_5"] is not None]
    labels = [r["judge"]["correctness"] for r in rows if isinstance(r.get("judge"),dict) and r["judge"].get("correctness")]
    if not scored:
        raise SystemExit("No scored rows: "+path.name)
    correct = labels.count("correct")
    acc = f"{correct/len(labels):.1%} ({correct}/{len(labels)})" if labels else "Unverified"
    recall = mean(r["recall_at_5"] for r in scored)
    mrr = mean(r["reciprocal_rank"] for r in scored)
    print(path.name, "rows",len(rows),"scored",len(scored),"Recall@5",f"{recall:.1%}","MRR@5",f"{mrr:.3f}","accuracy",acc)
    return f"{recall:.1%} | {mrr:.3f} | {acc}"


def main():
    metrics = {k:summarize(ROOT/"results"/v) for k,v in RUNS.items()}
    if sys.argv[1:] != ["--write"]:
        return
    if not metrics["Translated vector"].endswith("(33/42)"):
        raise SystemExit("Translated run does not match error-analysis.md. No changes.")
    updates = {}
    for name in ("README.md","docs/aws-rag-v2.md"):
        p=ROOT/name
        lines=p.read_text(encoding="utf-8-sig").splitlines()
        idx=[i for i,line in enumerate(lines) if line.startswith("| Translated") and "reranking" in line]
        if len(idx)!=1:
            raise SystemExit("Check table in "+name)
        lines=[line for line in lines if not line.startswith(("| Translated","| Contextual retrieval"))]
        i=next(i for i,line in enumerate(lines) if line.startswith(("| Direct vector","| Baseline ")))
        lines[i+1:i+1]=[f"| {k} | {v} |" for k,v in metrics.items()]
        updates[p]="\n".join(lines)+"\n"
    for p,body in updates.items():
        p.write_text(body,encoding="utf-8")
    print("Updated README and AWS notes. Review git diff before staging.")

if __name__=="__main__":
    main()
