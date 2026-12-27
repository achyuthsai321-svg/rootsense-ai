# Run the optional integrations

Start with a fresh Python 3.12 virtual environment and the base requirements in the README. The commands below use an activated environment from the repository root. In PowerShell, activate with .\.venv\Scripts\Activate.ps1 or replace python with .\.venv\Scripts\python.exe in each command.

## 1. Streaming telemetry

~~~powershell
python -m pip install -r services.txt
python app.py
~~~

In a second terminal using the same environment, run **python send_traces.py**. Open the dashboard and click Refresh. The example sends controlled timestamps through the actual SDK and OTLP/HTTP protobuf exporter. Its sampler explicitly records every demo span. Local proxy users should exclude 127.0.0.1 and localhost.

An exporter must POST uncompressed OTLP protobuf or JSON to http://127.0.0.1:8011/v1/traces with the X-RootSense header set to local. The receiver assumes one application, stores up to 12 batches, and analyzes consecutive 10-second buckets with complete service coverage. Incomplete batches can be acknowledged before an incident exists. A successful response does not imply a new report. Frames use peak server latency and percentage of errored spans. Restart the server to clear the stream between unrelated experiments. This demo does not handle arbitrary delayed spans, mixed tenants, or compressed payloads.

## 2. Research environment and live model

The tested research environment was Linux on CPU. On Windows, use WSL2 for the research extras. The core UI works without these packages. Allow several GB of space for dependencies and weights.

~~~bash
python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r research.txt
python experiments.py
python rcaeval_run.py
export ROOTSENSE_HF=Qwen/Qwen2.5-0.5B-Instruct
python agent_graph.py
python app.py
~~~

PowerShell uses `$env:ROOTSENSE_HF="Qwen/Qwen2.5-0.5B-Instruct"`. A local model directory is also accepted. Model weights are downloaded on first use and excluded from Git. The evaluator downloads the RCAEval index and 25 Parquet metric files into data/rcaeval. Only derived predictions are included. Click **Local AI review** after selecting an incident. ROOTSENSE_HF takes precedence over the optional Ollama path.

The experiment stores tracking data in mlruns by default. To use an existing MLflow server, set MLFLOW_TRACKING_URI before running the experiment. mlflow-skinny supplies the client. A separate MLflow server or full installation is required for a tracking UI. Use non-sensitive test telemetry only.

## 3. Full local service stack

With Docker Compose installed, stop the native API first. In PowerShell choose a random alphanumeric demo password once and retain it locally while reusing the database volume.

~~~powershell
$env:DEMO_PASSWORD = python -c "import secrets;print(secrets.token_hex(20))"
docker compose -f compose.yaml -f compose.services.yaml up --build -d
docker compose -f compose.yaml -f compose.services.yaml ps
docker compose -f compose.yaml -f compose.services.yaml exec rootsense python smoke_services.py
docker compose -f compose.yaml -f compose.services.yaml exec rootsense python send_traces.py
~~~

Wait for service readiness before running the checks. Open http://127.0.0.1:3000 with user admin and the generated password. Select **RootSense investigations**. The default browser endpoint is http://127.0.0.1:8011. The Compose network is for local experiments only. To stop while retaining volumes, run the following.

~~~powershell
docker compose -f compose.yaml -f compose.services.yaml down
~~~

Native adapters read ROOTSENSE_PG (PostgreSQL DSN), ROOTSENSE_QDRANT (HTTP URL), ROOTSENSE_KAFKA (broker host and port) and ROOTSENSE_LOKI (HTTP URL). Leave these unset for an offline demo. The smoke script uses a synthetic report and sends a test event. Run it only in an isolated lab. Do not commit credentials, local reports or environment files.

## 4. React history console

The compiled bundle is included. With Node 22 installed, run **npm ci** and **npm run build** inside console/ to rebuild it. Visit http://127.0.0.1:8011/history. This screen lists the most recent 20 reports and polls every ten seconds. The primary incident dashboard remains dependency-free JavaScript.

## 5. Kubernetes and GitHub Actions

The **Disposable Kubernetes smoke test** workflow creates a temporary kind cluster, loads the image, applies ops/kubernetes.yaml, waits for readiness and sends OTLP data. Each push also tests two rounds of concurrent API traffic through the ClusterIP service. See [recovery settings and test procedure](RELIABILITY.md). It needs no production credentials. The single-replica deployment uses emptyDir storage, which is lost with the pod. To inspect an equivalent local kind setup use these commands on a machine with Docker, kind and kubectl installed.

~~~bash
kind create cluster --name rootsense-lab
docker build -t rootsense:0.3.0 .
kind load docker-image rootsense:0.3.0 --name rootsense-lab
kubectl --context kind-rootsense-lab apply -f ops/kubernetes.yaml
kubectl --context kind-rootsense-lab rollout status deployment/rootsense
kubectl --context kind-rootsense-lab port-forward service/rootsense 8011:8011
~~~

The push workflow runs tests, the benchmark, the console build and the Compose smoke checks. The optional **Research benchmark** workflow uses public dataset downloads. Review runner capacity, network availability and account costs before manually launching jobs.

## 6. Microsoft AIOpsLab bridge

Use only an isolated localization task with service names matching the OTLP stream. Install AIOpsLab in its own supported environment using the upstream instructions in RESOURCES.md. Start a fresh RootSense API process. Forward the lab's server spans to the local receiver. Run this pattern inside the lab's async driver after selecting the problem ID. The bridge needs httpx and aiopslab_agent.py.

~~~python
from aiopslab.orchestrator import Orchestrator
from aiopslab_agent import LocalizationAgent

async def trial(problem_id):
    agent = LocalizationAgent(timeout=90)
    orch = Orchestrator()
    orch.register_agent(agent)
    await agent.arm()
    orch.init_problem(problem_id)
    return await orch.start_problem(max_steps=1)
~~~

The bridge waits for a new OTLP incident and returns a single candidate through the submission API. It does not deploy workloads, configure forwarding or alter the cluster. It times out without new evidence. A successful local contract test is not an AIOpsLab score.
