import httpx

from settings import get_settings


def rerank_chunks(query, chunks, *, top_n=5):
    if not chunks:
        return []

    key = get_settings().cohere_api_key
    if key is None or not key.get_secret_value():
        raise RuntimeError("Set COHERE_API_KEY in .env to use reranking.")

    response = httpx.post(
        "https://api.cohere.com/v2/rerank",
        headers={"Authorization": f"Bearer {key.get_secret_value()}"},
        json={
            "model": "rerank-v3.5",
            "query": query,
            "documents": [chunk["text"] for chunk in chunks],
            "top_n": min(top_n, len(chunks)),
        },
        timeout=30.0,
    )
    response.raise_for_status()

    ranked_indices = [result["index"] for result in response.json()["results"]]
    print(f"Candidates sent: {len(chunks)} | Original positions picked: {ranked_indices}")
    return [chunks[index] for index in ranked_indices]