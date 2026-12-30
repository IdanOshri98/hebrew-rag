# Hebrew Travel RAG
[![CI](https://github.com/IdanOshri98/hebrew-rag/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/IdanOshri98/hebrew-rag/actions/workflows/ci.yml)
[![CD](https://github.com/IdanOshri98/hebrew-rag/actions/workflows/cd.yml/badge.svg?branch=main)](https://github.com/IdanOshri98/hebrew-rag/actions/workflows/cd.yml)

Ask a travel or culture question in Hebrew and get a Hebrew answer with numbered references to English Wikipedia passages. The FastAPI service runs on AWS Lambda as a Docker image. Its question endpoint requires a signed AWS request.

**Example** · למה נבנה הקולוסיאום ולמה שימש?

Direct Hebrew vector search returned five unrelated passages for this question. Translating the search query and reranking 20 candidates returned five passages about the Colosseum. One passage moved from rank 11 to rank 3. This example illustrates why the first search retrieves more passages than the final prompt uses.

## Evaluation

| Local experiment | Recall@5 | MRR@5 | Answer accuracy |
| --- | ---: | ---: | ---: |
| Direct vector search | 50.0% | 0.458 | 16.3% (7/43) |
| Translated vector | 97.6% | 0.939 | 78.6% (33/42) |
| Translated vector + reranking | 97.6% | 0.947 | 78.6% (33/42) |
| Contextual retrieval | 96.3% | 0.907 | 78.6% (33/42) |

These are historical offline measurements. The answer sets differ by one case. Recall measures retrieval of an expected source. It does not measure factual accuracy or Hebrew fluency. The cloud smoke test covered one question and surfaced wording errors even with relevant sources.

## How a request works

```mermaid
flowchart TD
  Q[Hebrew question] --> T[Claude translates the query]
  T --> E[OpenAI embedding]
  E --> V[Supabase pgvector retrieves 20 passages]
  V --> R[Cohere reranks to 5]
  Q --> G[Claude generates a Hebrew answer]
  R --> G
  G --> A[Answer and sources]
```

The offline pipeline ingests English Wikipedia, cleans sections and embeds chunks of up to 600 tokens with about 50 tokens of overlap. The original dataset contained 408 articles and 3,382 chunks. The online pipeline uses text-embedding-3-small (1,536 dimensions) and the match_chunks RPC. The final prompt asks for citations and an explicit fallback if the evidence is insufficient. An empty sources list can also mean the model abstained.

## Run locally

Use Python 3.13, uv and a Supabase project with pgvector, a populated chunks table and the match_chunks RPC. See [SQL](sql/) and [data notes](docs/data-notes.md). Review the scripts before building a new index. External API calls incur costs.

1. Run `uv sync --locked`.
2. Create a local, ignored `.env` containing ANTHROPIC_API_KEY, OPENAI_API_KEY, SUPABASE_URL, SUPABASE_KEY and COHERE_API_KEY. Never commit credentials.
3. Run `uv run fastapi dev main.py` and open http://127.0.0.1:8000/docs.
4. Submit `{"question":"למה נבנה הקולוסיאום ולמה שימש?"}` to `POST /ask`. Inspect the answer, numbered citations and source URLs.

Local Docker alternative, from the repository root:

```sh
docker build -t hebrew-rag .
docker run --rm -p 127.0.0.1:8000:8000 --env-file .env hebrew-rag
```

## AWS deployment

| Function | Routes | Access |
| --- | --- | --- |
| hebrew-rag-health | GET /health | Public, no model calls |
| hebrew-rag-ask | GET /health, POST /ask | AWS_IAM, signed with SigV4 |

Both use Lambda Web Adapter on port 8000 with separate images in ECR. The ask runtime reads five named SecureString parameters from SSM at process startup. Refresh execution environments after rotating a key. The execution role reads the parameters, while caller permissions control access to the URL. Local chat and classification routes are not exposed there.

One cold signed request returned HTTP 200 with five sources. An unsigned request returned 403. CloudWatch recorded 8.358 seconds for retrieval including translation and reranking, 15.766 seconds inside the handler and 230 MB peak memory. The recorded cost field covers final generation only.

## CI/CD

The project uses GitHub Actions for automated testing and deployment to AWS Lambda.

```mermaid
flowchart TD
    PR[Pull Request] --> CI[Ruff and Pytest]
    CI --> M[Merge to protected main]
    M --> C[CI on main]
    C --> O[Authenticate to AWS via OIDC]
    O --> D[Build Docker image]
    D --> E[Push to Amazon ECR]
    E --> L[Update AWS Lambda]
    L --> W[Wait for deployment]
```

- **Continuous Integration:** Automated linting and testing on pull requests and pushes to main. Branch protection requires successful checks before merging.
- **Continuous Deployment:** Successful CI runs on main trigger an automated Docker build, ECR push and Lambda update using the tested commit.
- **Security:** GitHub authenticates to AWS through OIDC using temporary credentials and a scoped IAM role. No long-lived AWS access keys are stored in GitHub.
- **Traceability and rollback:** Images are tagged with the Git commit SHA. Previous image digests can be used to restore earlier deployments.
- **Verification:** The pipeline waits for Lambda to complete the update. A separate signed API smoke test can verify the live service.

Run CI checks locally:

```sh
uv sync --locked
uv run ruff check .
uv run pytest -q
```


## Checks and project map

Run from the root. The first two checks are offline. The last command calls the live service and can incur charges. Review the AWS profile, region, account and resource names in the deployment modules before use.

```sh
uv run python -m tests.test_ask_setup
uv run python tools/check_rag_v2.py
uv run python -m deploy.upgrade_ask verify
```

| Location | Responsibility |
| --- | --- |
| main.py, settings.py | Local API, validation and configuration |
| rag_v2.py, retrieval.py, reranking.py | Translation, vector search, ranking and generation |
| lambda_ask.py, lambda_health.py | Separate Lambda entry points |
| deploy/ | AWS scripts, container recipes and trust policy |
| tests/, tools/ | Offline checks and developer utilities |
| eval/, experiments/, results/ | Evaluation cases, experiments and selected results |
| docs/, sql/ | Design notes and database schema |

[Release notes](docs/aws-rag-v2.md) · [Wikipedia text license (CC BY-SA 4.0)](https://creativecommons.org/licenses/by-sa/4.0/). Source article links are included with supported answers.
