# RootSense AI v0.3.0 · Verification record

## Locally exercised

| Area | Check | Evidence |
| --- | --- | --- |
| Core API | Clean Python 3.12 environment, 27 passing tests, twice | [Test transcript](tests.txt) |
| Detection and ranking | 480 synthetic comparison windows and 80 stress windows | [Benchmark](benchmark.json) |
| Additional ranking models | NetworkX graph conversion, PyTorch Geometric GraphSAGE and XGBoost CPU. Logged both models' metrics and results to a local MLflow file store | [Counts](models.json) |
| External data | RCAEval RE1-OB, all 25 first repetitions. Separate metric-only method with known injection time | [Predictions](external.json) |
| Live local model | Qwen2.5-0.5B-Instruct via Transformers, LangGraph analyst, tool and auditor. Three synthetic logs and one API review | [Model outputs](agent-review.json) |
| Live trace export | OpenTelemetry Python SDK sent eight protobuf span exports across four controlled time buckets. The resulting incident identified ledger and the checkout → ledger edge | [Reproduce](../send_traces.py) |
| User interface | TypeScript type check and React build. Browser tested history filtering and recovery. Desktop and narrow viewport tests covered the incident dashboard | [React source](../console/index.tsx) |
| Storage and events | PostgreSQL 16 write/read/delete, Kafka 3.9.1 produce/consume, Qdrant 1.16.2 vector upsert/query/delete and Loki 3.4.2 push/query | [Smoke checks](../smoke_services.py) |
| Observability | Prometheus 3.2.1 scraped the running API. Grafana 11.5.2 provisioned two time series panels and one log panel | [Dashboard](../ops/grafana/dashboards/incidents.json) |
| Infrastructure configuration | Docker Compose configuration parsed successfully. Kubeconform validated the Deployment and Service against Kubernetes 1.32 schemas | [Manifests](../ops/kubernetes.yaml) |

## Hosted validation

Commit [f894f2a](https://github.com/achyuthsai321-svg/rootsense-ai/commit/f894f2a5438c4e740712502d7c2fc7f5fa7ad5bd) passed both workflows.

- [Tests, frontend and Docker Compose](https://github.com/achyuthsai321-svg/rootsense-ai/actions/runs/52114831532) passed. The adapter checks confirmed PostgreSQL, Qdrant, Kafka and Loki round trips.
- [Kubernetes rollout and two load trials](https://github.com/achyuthsai321-svg/rootsense-ai/actions/runs/52114831574) passed on kind. OpenTelemetry identified ledger. The ClusterIP service handled 96 analyses, four verified repairs and four duplicate approvals rejected with 409. The cluster was temporary.

## Boundaries

The service checks ran on local processes, not a shared production system. A PostgreSQL archive supplements SQLite. Kafka publishes compact incident events. It does not replace the inbound telemetry path. Qdrant uses hashed character n-gram vectors. Logs are queried in Loki. The remote Qdrant client emitted a server-version discovery warning, although its data operations succeeded. Each output uses a separate bounded queue with two retries. [Review load results and delivery limits](RELIABILITY.md).

The default API continues to use scikit-learn gradient boosting. The two new rankers run in an experiment. The independent data test uses a different method because raw metric columns and derived service observations have different semantics.

The local model selects from bounded answers. It does not generate free-form recovery commands. On the worker-crash example it classified an internal failure as a dependency symptom. A direction check now forces the evidence audit to return inconclusive if no outgoing failed call supports that classification. This is a useful counterexample for interviews. Three prompts are insufficient to estimate model reliability.

## Still unverified

- AIOpsLab execution. The bridge has a contract test only. RCAEval is the external experiment that was actually run.
- Long-duration reliability, real production workloads, live Ollama inference, per-incident power cost and independent human judgments of recommendation quality.
- Windows execution. The staging script and application were tested on Linux with Python 3.12. The Windows instructions use the same source.
