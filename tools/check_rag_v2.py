"""Offline wiring check. No .env file or provider credentials needed."""
import ast
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

root = Path(__file__).resolve().parents[1]
ask = next(n for n in ast.parse((root/"main.py").read_text(encoding="utf-8-sig")).body
           if isinstance(n,ast.FunctionDef) and n.name=="ask")
assert "retrieve_v2(question, llm)" in ast.unparse(ask)
assert "!rag_v2.py" in (root/"deploy/docker/Dockerfile.ask.dockerignore").read_text().splitlines()
chunks = [{"title": str(i),"section": "Intro","url": "https://example.org","text": "sample"} for i in range(20)]
retrieval, ranking = Mock(), Mock()
retrieval.translate_query.return_value = "English", SimpleNamespace(input_tokens=4,output_tokens=2)
retrieval.retrieve.return_value = chunks
ranking.rerank_chunks.return_value = chunks[:5]
with patch.dict(sys.modules, {"retrieval":retrieval,"reranking":ranking}):
    run = runpy.run_path(str(root/"rag_v2.py"))["run"]
    assert run("שאלה",None)==chunks[:5]
    retrieval.retrieve.assert_called_once_with("English",k=20,chunk_size=600)
    ranking.rerank_chunks.assert_called_once_with("English",chunks,top_n=5)
print("V2 retrieval wiring passed")
