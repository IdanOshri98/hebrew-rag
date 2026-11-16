# Hebrew Travel RAG

A retrieval-augmented generation (RAG) service that answers travel and culture questions **in Hebrew**, grounded in **English Wikipedia** articles, with a citation for every claim.

Ask about a city, landmark, museum, festival or natural site. The service finds the most relevant passages and has Claude write an answer that uses only those passages. When the sources don't cover the question, it says so instead of guessing.

> **Status: work in progress.** The ingestion pipeline, evaluation harness, and experiments on chunk size, query translation, and hybrid search are complete. Error analysis, reranking, and deployment remain on the roadmap.

## How it works

```mermaid
flowchart LR
    subgraph Offline["Offline pipeline"]
        A[Wikipedia<br/>MediaWiki API] -->|ingest.py| B[data/raw<br/>408 articles]
        B -->|clean.py| C[data/clean]
        C -->|chunk.py| D[data/chunks.jsonl<br/>3,382 chunks]
        D -->|embed_chunks.py| E[(Supabase<br/>pgvector)]
    end
    subgraph Online["POST /ask"]
        Q[Question] --> F[Embed question]
        F --> G[Top-5 vector search<br/>match_chunks]
        E --> G
        G --> H[Claude Haiku 4.5<br/>answer from sources only]
        H --> R[Hebrew answer<br/>+ cited sources]
    end
```

1. **Ingest.** `ingest.py` pulls plain-text extracts from the MediaWiki API: a hand-picked list of cities, landmarks, cuisines, festivals and natural sites, plus pages from categories like *Tourist attractions in Paris* and *Museums in London*. It retries with backoff, skips pages it already saved, and rejects empty pages.
2. **Clean.** Wiki headings (`== History ==`) are converted to Markdown headings, and reference and navigation sections (References, See also, External links, Notes, Bibliography, Further reading) are removed.
3. **Chunk.** Documents are split on section headings. Long sections are split by paragraph, then sentence, then word, with a maximum of 600 tokens and about 50 tokens of overlap. Every chunk keeps its `title`, `url` and `section` for citations.
4. **Embed and index.** Chunks are embedded with OpenAI `text-embedding-3-small` (1536 dimensions) in batches of 100, then upserted into a Supabase Postgres table with pgvector.
5. **Answer.** `/ask` embeds the question, retrieves the 5 nearest chunks, and sends them to Claude as numbered sources. The prompt requires a Hebrew answer, a `[n]` citation next to each factual claim, and the exact fallback sentence `לא מצאתי מידע על זה במקורות` when the sources don't answer the question. In that case no sources are returned.

## Dataset

| | |
|---|---|
| Source | English Wikipedia, via the MediaWiki API (`prop=extracts`, plain text) |
| Articles | 408 |
| Chunks | 3,382 |
| Average chunk size | 336 tokens (`cl100k_base`) |
| Max chunk size / overlap | 600 / ~50 tokens |
| Coverage | European capitals and their museums and attractions, plus selected landmarks, cuisines, festivals and natural sites worldwide |

Chunk validation: 3,382 unique IDs, 0 empty chunks, 0 chunks with missing metadata, 0 chunks over 600 tokens. Full exploration notes and design decisions are in [docs/data-notes.md](docs/data-notes.md).

Wikipedia text is licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Every answer links back to the source articles.

## API

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Liveness check |
| POST | `/ask` | RAG answer in Hebrew with sources. Body: `{"question": "..."}` |
| POST | `/chat` | Plain chat with Claude, no retrieval. Body: `{"text": "..."}` |
| POST | `/chat/stream` | Same as `/chat`, streamed as plain text |
| POST | `/classify` | Structured output: `{category, entities, needs_search}` |

Example:

```bash
curl -X POST http://127.0.0.1:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "What was the Colosseum used for?"}'
```

```json
{
  "answer": "...Hebrew answer with [1] style citations...",
  "sources": [{"title": "Colosseum", "url": "https://en.wikipedia.org/?curid=49603"}]
}
```

Every request is logged as one JSON line with a request ID (also returned in the `X-Request-ID` header), input and output tokens, cost in USD, and latency.

## Running locally

**Requirements:** Python 3.13+, [uv](https://docs.astral.sh/uv/), a Supabase project with the `vector` extension enabled, and API keys for Anthropic and OpenAI.

```bash
uv sync
```

Create a `.env` file in the project root:

```env
ANTHROPIC_API_KEY=...
OPENAI_API_KEY=...
SUPABASE_URL=https://<project>.supabase.co
SUPABASE_KEY=...
```

### Database

### Database

For a fresh Supabase project, run [sql/chunk_search.sql](sql/chunk_search.sql) in the SQL Editor to create the chunk tables, indexes, and search functions. Then follow the indexing steps below to load the baseline chunks and embeddings.

### Build the index

Run from the project root:

```bash
uv run python ingest.py
uv run python experiments/clean.py
uv run python experiments/chunk.py
uv run python experiments/embed_chunks.py
```

Embedding all 3,382 chunks with `text-embedding-3-small` costs a few cents.

### Start the server

```bash
uv run fastapi dev main.py
```

Interactive docs are at http://127.0.0.1:8000/docs.

## Testing

Run the unit tests from the project root:

```bash
uv run pytest
```

The unit tests replace the Anthropic client with a fake through FastAPI dependency overrides, so they run offline.

To check the `/ask` response format, start the server and run:

```bash
uv run python -X utf8 eval/check_ask.py
```

The smoke check verifies that `/ask` returns a non-empty answer, that source entries include URLs, and that the fallback response returns an empty source list. An earlier smoke run passed these checks on 20 questions.

Retrieval and answer quality are measured separately. See the [evaluation results](#evaluation-baseline) for the baseline, chunk-size experiments, and the comparison of query translation and hybrid search.

## Project structure

```
main.py               FastAPI app: endpoints, cost and latency logging
retrieval.py          Question embedding, vector search, prompt construction
settings.py           Typed settings loaded from .env (pydantic-settings)
ingest.py             Wikipedia ingestion via the MediaWiki API
experiments/          Pipeline steps (clean, chunk, embed) and exploration scripts
data/                 raw/ and clean/ articles, chunks.jsonl
eval/                 golden.jsonl and the /ask smoke check
tests/                Unit tests with a fake LLM
docs/data-notes.md    Data exploration and design decisions
```

## Roadmap

- [x] **Evaluation harness** with a 62-question golden set and a calibrated LLM judge.
- [x] **Baseline results** saved in `results/`.
- [x] **Retrieval experiments** on chunk size, Hebrew-to-English query translation, and hybrid search.
- [ ] **Reranking experiment.**
- [ ] **Error analysis** of failed questions, by category.
- [ ] **Deployment:** Docker, Google Cloud Run, Secret Manager, CI/CD with GitHub Actions, and Langfuse tracing.
- [ ] **Web UI:** a minimal right-to-left React page.

## Tech stack

Python · FastAPI · Pydantic · Anthropic Claude (Haiku 4.5) · OpenAI embeddings · Supabase Postgres + pgvector · tiktoken · pytest · uv

## Evaluation baseline

| Configuration | Recall@5 | MRR@5 | Answer accuracy | Avg. API cost/query | Avg. latency |
|---|---:|---:|---:|---:|---:|
| Direct vector search, top 5 | 50.0% | 0.458 | 16.3% (7/43) | $0.002782 | 2,861 ms |
| Direct vector search, top 5 (300-token chunk limit) | 47.5% | 0.432 | 18.6% (8/43) | $0.002012 | 3,195 ms |
| Direct vector search, top 5 (900-token chunk limit) | 50.8% | 0.460 | 20.9% (9/43) | $0.003349 | 3,076 ms |

Retrieval metrics cover 60 questions with expected source URLs. Answer accuracy
is the share of answers rated `correct` by the LLM judge among the 43 questions
with reference answers. Cost and latency are averaged over all 62 queries and
cover retrieval and answer generation. The judge runs separately.

[Per-question results](results/baseline_full.jsonl)

### Experiment 2 — Query translation and hybrid search

All three configurations used the same 42 Hebrew questions and the same 600-token chunk limit.

| Search configuration | Recall@5 | MRR@5 | Answer accuracy | Avg. cost per query | Avg. latency |
|---|---:|---:|---:|---:|---:|
| Vector search with original Hebrew query | 26.8% | 0.211 | 14.3% (6/42) | $0.002564 | 2,596 ms |
| Vector search with English translation | 97.6% | 0.939 | 78.6% (33/42) | $0.003680 | 5,661 ms |
| Hybrid search with English translation | 97.6% | 0.935 | 76.2% (32/42) | $0.003642 | 5,388 ms |

Translating the query before vector search increased Recall@5 by 70.8 percentage points and produced 27 more answers rated correct. Hybrid search tied translated vector search on Recall@5 and produced one fewer answer rated correct. The translated runs generated their translations independently, and each configuration was evaluated once.


#### Run-to-run variability

Two runs of the same Hebrew vector-search configuration produced identical
per-question Recall@5 and reciprocal rank. Overall Recall@5 remained 26.8%
and MRR@5 remained 0.211. One of 42 questions changed its correctness label,
moving answer accuracy from 14.3% (6/42) to 16.7% (7/42), a difference of
2.4 percentage points. This check did not isolate variation in answer
generation from variation in judging.