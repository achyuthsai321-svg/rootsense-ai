# Portfolio and interview guide

Use these bullets after running the project and understanding the code. Keep only claims you can explain and reproduce.

**RootSense AI | Python, FastAPI, scikit-learn, SQLite, HTTP, GitHub Actions**

- Built a service incident investigator that combines dependency graphs, latency, errors, log signals and deployment timing to rank likely fault locations.
- Compared four ranking methods on a held-out synthetic topology. Gradient boosting placed the injected service first in 149 of 160 cases, versus 144 for a graph heuristic.
- Implemented approval-gated recovery in a four-service HTTP sandbox, verified repairs with three consecutive probes and tested rejection of stale approvals and incorrect repairs.

- Evaluated a metric-change baseline on 25 public RCAEval cases, placing the faulting service in the top three in 24 cases. Tested a separate LangGraph reviewer with local Qwen inference.

## 90-second walkthrough

Start with a checkout outage. Explain why the slowest caller might be waiting on a failing dependency. Open the ledger replay and point out the failed calls, timeout log and preceding change. Select payment to show the difference between a caller and a suspect. Explain that the model uses binary indicators and counts, while the timestamp and logs remain available as evidence.

Launch the separate HTTP sandbox. Ask what should happen if the top prediction is wrong. Approve recovery and show the three responses. Open test_rollback_wrong_service to show why recovery can fail. End with the stress-test result and explain why on-call engineers need alternatives.

## Be ready for these questions

**Why boosting?** It learns nonlinear interactions and runs on a CPU. Logistic regression tied on the main split, so simpler deployment is a reasonable alternative. The experiment does not establish a universal winner.

**How do you prevent leakage?** Labels stay in the generator and scorer. Service names do not enter the model. The holdout graph changes edges and names. Shared generator rules still create shortcuts. Missing traces and concurrent faults challenge them.

**Why are some top-3 misses unavoidable?** Only services with sustained breaches reach the ranker. A quiet database can fail without crossing a threshold. Expand the candidate set using trace ancestry and test the precision trade-off.

**Where is generative AI used?** The optional local analyst selects an evidence lookup and the auditor cites a permitted fact. A fixed schema restricts outputs. The ranker remains independently testable. The Qwen model was exercised on three logs. It misclassified the worker crash, and a direction check rejected the evidence as inconclusive. The separate Ollama interface has mock tests.

**How does this extend ResiliX?** ResiliX already demonstrates propagation and recovery. RootSense adds learned ranking, configurable graphs, controlled comparisons, retrieval and uncertainty analysis. Keep both projects' histories intact. For one portfolio entry, develop this in a dedicated subdirectory on a branch of the existing repository.

## Suggested GitHub presentation

Repository name suggestion: rootsense-ai

Short description: Evidence-based incident investigation with learned service ranking, reproducible fault benchmarks and approval-gated HTTP recovery.

Suggested topics: aiops, root-cause-analysis, fastapi, scikit-learn, observability, incident-response, machine-learning.

Before sharing, run the tests, remove any local incident data, inspect the diff and decide on a license. The offline viewer works after download. GitHub's source view does not run it.
