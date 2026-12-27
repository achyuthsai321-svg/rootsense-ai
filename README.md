# RootSense AI

**Incident investigation for distributed services** · Python · FastAPI · scikit-learn · SQLite

When checkout slows down, several services can report errors at once. RootSense uses the timing of those errors, failed calls, log messages and recent deployments to rank the services worth inspecting first. A reviewer can inspect the evidence, approve a proposed repair and verify the result in a disposable HTTP sandbox.

![RootSense dashboard ranking ledger first in the checkout failure replay](docs/screenshots/checkout.png)

[Trace the failed calls](docs/case.svg) · [Review the architecture](docs/architecture.svg) · [See the test workflow](.github/workflows/check.yml)

**Why ledger?** In the [sample report](examples/report.json), orders has higher latency than ledger. Orders reports an upstream timeout, while ledger reports a local connection pool timeout. The direction of the failed calls helps explain why ledger ranks first. The deployment time is a clue, not proof of causation.

**Run locally** with Python 3.12 on a CPU. The core investigator needs no API key. Download the project and open [the offline replay](docs/demo.html) to explore recorded incidents without installing dependencies.

[Telemetry loss experiment](docs/RESILIENCE.md) · [Individual misses](docs/ablation.json)

[Benchmark and failure analysis](docs/EVALUATION.md) · [Interview guide](docs/INTERVIEW.md) · [Data and research](docs/RESOURCES.md) · [Example report](examples/report.json)

[Integration setup](docs/RUNBOOK.md) · [Release status](docs/STATUS.md) · [Offline replay](docs/demo.html) · [Architecture](docs/architecture.svg)

[Recovery settings, outage tests and ranker decision](docs/RELIABILITY.md) · [GitHub Actions](https://github.com/achyuthsai321-svg/rootsense-ai/actions)

## Results at a glance

On an eight-service topology withheld from training, the boosted model identified the injected service first in **149 of 160 synthetic incidents**. Logistic regression tied it. Under competing alerts and missing telemetry, top-1 performance dropped to **26 of 80**. The shortlist retained the target in **71 of 80** stress cases.

![Synthetic localization accuracy for four rankers on the held-out topology and the stress test](docs/results.svg)

| Experiment | Top-1 | Top-3 |
| --- | ---: | ---: |
| Gradient boosting, synthetic holdout | 149/160 | 150/160 |
| GraphSAGE, synthetic holdout | 149/160 | 150/160 |
| XGBoost, synthetic holdout | 149/160 | 150/160 |
| Separate metric-change baseline on RCAEval RE1-OB | 19/25 | 24/25 |

The last row uses independent public telemetry and known injection times. It cannot be compared directly with synthetic ranker results. [Inspect the individual predictions](docs/external.json).

**27 tests passed twice** in a clean Python environment. Four HTTP recovery trials passed. The optional LangGraph workflow ran a local Qwen model on three controlled logs. [Review the model outputs](docs/agent-review.json), including an inconclusive audit on a worker crash.

## Try it in two minutes

From a terminal with Git installed, run the following commands. If you downloaded a ZIP, open the extracted folder containing `app.py` instead.

~~~bash
git clone https://github.com/achyuthsai321-svg/rootsense-ai.git
cd rootsense-ai
~~~

For an offline tour, open **docs/demo.html** in a browser. Choose a scenario and press **Run replay**. Select a service to compare latency, dependency errors and deployment timing. Export the JSON report. This mode contains four recorded model outputs.

For the live investigator, use Python 3.12 and an internet connection for the initial package installation. On Windows, double-click **start.bat** or run the following from the extracted folder in PowerShell.

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe app.py
~~~

On Linux or macOS use the following.

~~~bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v
python app.py
~~~

Open [the console](http://127.0.0.1:8011) or [the API schema](http://127.0.0.1:8011/docs). Training happens at startup. Use one worker. Ctrl+C stops the app. Optional container route from the same folder is `docker compose up --build`. Stop with `docker compose down`. The compose volume retains the report database. Both the native installation and Docker Compose passed [validation](docs/STATUS.md).

### Demo script

1. In **Checkout failures**, ledger reports a pool acquisition timeout. The change is 300 seconds old at the first breach. Orders and payment both have failed calls into ledger. The timestamp is a lead, not proof of causation.
2. Select a caller. Compare its log and pressure with ledger. The recommendation stays tied to the highest-ranked service.
3. Press **Start HTTP sandbox**. This is a separate experiment. Four loopback servers send actual HTTP requests. Inventory rejects calls with 503, orders and checkout propagate 502, and payment stays healthy. The servers share one Python process.
4. Press **Approve sandbox recovery**. Only the leading candidate's capacity is restored. Recovery needs three consecutive healthy probes within eight attempts by default. Every service in each qualifying probe must stay below 200 ms. [Configure the policy and inspect load tests](docs/RELIABILITY.md). The dashboard retains the original evidence alongside the verification result.
5. Repeat the HTTP sandbox to see the previous verified incident retrieved by log similarity. Starting another replay discards the pending sandbox. Repeated and stale approvals return 409.

### Sandbox recovery in the running app

The checkout replay above points to **ledger**. This separate HTTP experiment deliberately limits **inventory** capacity. The dashboard asks for approval before restoring capacity and then checks the entire checkout path three times.

| Before approval | After approval |
| --- | --- |
| [![Inventory incident awaiting approval](docs/screenshots/approval.png)](docs/screenshots/approval.png) | [![Three successful checkout probes](docs/screenshots/recovery.png)](docs/screenshots/recovery.png) |
| Inventory returns 503 and its callers report errors. | Checkout returns HTTP 200 on all three probes. |

### Checkout investigation

![Ledger pressure, deployment timing and failed calls in the checkout example](docs/case.svg)

### System architecture

![RootSense architecture](docs/architecture.svg)

## Connect your own data

Use the [example input](examples/incident.json). Edges point from callers to dependencies. Each of 2–120 frames must cover the same 1–32 services. Provide latency in ms and error percentage. Optional fields contain pressure percentage, a sanitized log excerpt, failed dependency names and seconds since a preceding deployment. Leave unknown values out. Do not include secrets or personal data.

~~~powershell
curl.exe -H "Content-Type: application/json" -H "X-RootSense: local" --data-binary "@examples/incident.json" http://127.0.0.1:8011/api/analyze
~~~

Use curl on Unix. Press **Refresh** on the dashboard to see the latest submitted report. GET /api/history returns the latest 20 reports from a local SQLite store capped at 100. GET /metrics exposes two Prometheus gauges. A host-side scrape example is in ops/. The custom request header is a browser write guard. There is no login or tenant isolation. Keep the service on loopback and only use trusted data.

- **Continuous probes** — Edit examples/probes.json with your own local, read-only HTTP health URLs. Run `python monitor.py examples/probes.json` in another activated terminal. The monitor probes sequentially approximately every ten seconds and submits changed sets of affected services from a rolling 12-frame window. Old failures age out within 12 samples. A stable fingerprint suppresses updates, so details can become stale. Use direct submissions for continuously changing evidence.
- **Trace import** — Run `python adapters.py traces.json > window.json` in Bash or cmd.exe and submit the output. The adapter expects complete OTLP JSON server spans in consecutive 10-second buckets with service.name, status, timestamps and trace identifiers. It calculates peak latency and error percentage. It recognizes direct and one-client-span parent links. Incomplete buckets fail validation. No collector runs inside the app.
- **Additional faults** — POST /api/lab/payment, /api/lab/checkout or /api/lab/orders with the same custom header and refresh. POST /api/approve/{id} only works for an active sandbox. Imported windows and replay scenarios are read-only.
- **Local model** — With a local Ollama server and a model supporting structured JSON already installed, set `$env:ROOTSENSE_MODEL="your-installed-model-tag"` in PowerShell before starting Python. Click **Local AI review**. A log analyst selects a read-only evidence lookup. A second call audits the classification and cites one allowed fact. Only approved fields are rendered. Both roles use the same model. Their output cannot approve repairs or change ranking. Token usage appears when available. The default Docker configuration cannot access a host model through loopback.

## Reproduce the results

~~~bash
python -m unittest -v
python evaluate.py
python gate.py
python score_external.py examples/manifest.json
python build_demo.py
~~~

Evaluation overwrites docs/benchmark.json. The final command rebuilds the offline demo from fresh reports. The workflow in .github/workflows runs tests and regression checks on pushes and pull requests.

## Architecture and scope

The base app uses Python, scikit-learn, FastAPI and SQLite. The separate React and TypeScript history console is compiled into the app. The optional service stack adds PostgreSQL, Qdrant, Kafka, Prometheus, Grafana and Loki. The research scripts implement GraphSAGE, XGBoost, MLflow tracking and a two-role LangGraph workflow with Transformers.

The service is a local, single-user prototype. Only the disposable sandbox supports recovery. The [Kubernetes workflow](https://github.com/achyuthsai321-svg/rootsense-ai/actions/workflows/cluster.yml) deploys to a disposable kind cluster on push. See [verification boundaries](docs/STATUS.md) before interpreting the results.
