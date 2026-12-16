# Hebrew Travel RAG · AWS deployment notes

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

Different answer denominators. These are historical offline results. One signed
cloud smoke test returned five sources for the Colosseum, with an unsigned 403
and signed 200. Verify factuality and Hebrew quality separately. CloudWatch
reported 8.358 s retrieval, 15.766 s total handler latency, 230 MB peak memory.
The cost field covers final generation only.

## Release commands

From the repository root use uv run python -m deploy.upgrade_ask preview,
then deploy instead of preview only for an intended release. The script prints
the old digest. Record it for rollback. Verify with uv run python -m deploy.upgrade_ask verify.
A rollback of the image does not revert IAM or timeout changes.
The scripts use the developer's AWS profile and Docker Desktop on Windows.
