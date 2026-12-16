"""An empty search is a valid result. Do not call reranking or generation."""
from unittest.mock import Mock

from fastapi.testclient import TestClient

import main
import rag_v2


def test_empty_retrieval_returns_no_sources(monkeypatch):
    monkeypatch.setitem(main.app.dependency_overrides, main.get_llm, lambda: object())
    monkeypatch.setattr(rag_v2, "translate_query", lambda question, llm: ("query", None))
    monkeypatch.setattr(rag_v2, "retrieve", lambda *args, **kwargs: [])
    rerank = Mock()
    generate = Mock()
    monkeypatch.setattr(rag_v2, "rerank_chunks", rerank)
    monkeypatch.setattr(main, "generate_answer", generate)

    with TestClient(main.app) as client:
        response = client.post("/ask", json={"question": "שאלה ללא מקורות"})

    assert response.status_code == 200
    assert response.json() == {"answer": "לא מצאתי מידע על זה במקורות", "sources": []}
    rerank.assert_not_called()
    generate.assert_not_called()
