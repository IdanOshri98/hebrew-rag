# Hebrew Travel RAG · AWS deployment notes

The existing Lambda deployment uses a build-time overlay. The one-time migration in
tools/save_rag_v2.py is for the developer checkout containing the SSM and V2 kits
and the local retrieval experiments. This branch alone is not the full deployment.

## Request lifecycle

The public hebrew-rag-health function exposes GET /health only. The separate
hebrew-rag-ask Function URL requires AWS_IAM and a SigV4 signature. Lambda Web
Adapter forwards HTTP to Uvicorn on port 8000. At startup lambda_ask.py loads
five SecureString values from /hebrew-rag/ using ssm:GetParameters with decryption.
The runtime role can read the named parameters and write logs. Rotate credentials
by updating SSM and recycling execution environments. Never commit .env.

main.ask uses rag_v2.run to translate Hebrew into English, retrieve 20 candidates
from the 600-token index and rerank them with Cohere. Claude receives the original
question and five passages. No-answer responses can have zero returned sources
even when retrieval succeeded.

## Evidence and limits

| Local evaluation | Recall@5 | MRR@5 | Answer accuracy |
| --- | ---: | ---: | ---: |
| Baseline | 50.0% | 0.458 | 7/43 |
| Translated vector | 97.6% | 0.939 | 78.6% (33/42) |
| Translated vector + reranking | 97.6% | 0.947 | 78.6% (33/42) |
| Contextual retrieval | 96.3% | 0.907 | 78.6% (33/42) |

Each of the three newer runs has 41 retrieval scores and 42 judged answers. Reranking improved MRR@5 by 0.008 over translated search with unchanged aggregate recall and accuracy. The historical baseline used a different sample.

Different answer denominators. These are historical offline results. One signed
cloud smoke test returned five sources for the Colosseum, with an unsigned 403
and signed 200. Verify factuality and Hebrew quality separately. CloudWatch
reported 8.358 s retrieval, 15.766 s total handler latency, 230 MB peak memory.
The cost field covers final generation only.

## Local release

1. Create a fresh release/rag-v2 branch based on your local work. Keep the index empty.
2. Restore only these three new files from the integration branch, then run
   uv run python tools/save_rag_v2.py. It checks the expected source layout,
   edits the project files and stages an explicit allowlist. It never deploys.
3. Review git diff --cached and previous local commits for secrets before pushing.
   Review README, datasets, experiments and outputs independently. No git add -A.
4. Run uv run python test_ask_setup.py and uv run python tools/check_rag_v2.py.
   Run uv run python upgrade_ask.py verify to check the current live service.
   This last command invokes paid external services. Only deploy when needed.
5. For future releases, upgrade_ask.py deploy builds from source without rewriting
   the staged Python files. Record the previous image digest for rollback.
