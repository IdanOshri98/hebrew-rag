"""Translated vector retrieval followed by reranking. The answer uses the original Hebrew question."""
import json
import time

from reranking import rerank_chunks
from retrieval import retrieve, translate_query


def run(question, llm, preview=False):
    start = time.perf_counter()
    translated, usage = translate_query(question, llm)
    candidates = retrieve(translated, k=20, chunk_size=600)
    if candidates == []:
        return []
    ranked = rerank_chunks(translated, candidates, top_n=5)
    if isinstance(ranked, tuple):
        ranked = ranked[0]
    if not isinstance(ranked,list) or not 1 <= len(ranked) <= 5:
        raise RuntimeError("Inspect rerank_chunks return format")
    if any(not isinstance(c,dict) or not {"title","section","text","url"} <= c.keys() for c in ranked):
        raise RuntimeError("Expected reranked chunks with title, section, text, url")
    print(
        json.dumps({
            "pipeline": "translated_vector_rerank",
            "candidates": len(candidates),
            "selected": len(ranked),
            "translation_input": usage.input_tokens,
            "translation_output": usage.output_tokens,
            "retrieval_ms": round((time.perf_counter() - start) * 1000)
        }),
        flush=True
    )
                          
    if preview:
        print("Query:",translated)
        for c in ranked:
            print(c["title"], "-", c["section"])
    return ranked
