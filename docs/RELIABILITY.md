# Recovery and concurrency validation

The API runs in a single process. Start a disposable instance with a fresh SQLite file. Use a second terminal for the load test. It creates real reports, runs loopback services and approves two sandbox repairs. Keep it away from shared environments.

```bash
python -m unittest -v
python evaluate.py
python gate.py
python resilience.py
ROOTSENSE_DB="$(mktemp)" python app.py
```

```bash
curl -fsS http://127.0.0.1:8011/health/ready
python load_test.py
python load_test.py
```

## Recovery policy

| Environment variable | Default | Accepted values |
| --- | ---: | --- |
| ROOTSENSE_LATENCY_MS | 200 | Finite number greater than 0 and at most 3000 |
| ROOTSENSE_RECOVERY_ATTEMPTS | 8 | Integer from 3 through 20 |

Set both in the server environment before starting a sandbox. For a deliberately slower lab use `ROOTSENSE_LATENCY_MS=350 ROOTSENSE_RECOVERY_ATTEMPTS=10 python app.py`. The separate anomaly detector keeps its original thresholds.

Every qualifying probe needs HTTP 200 at checkout, samples from all four services, zero errors, no failed calls and every service latency strictly below the limit. A failure resets the streak. Probes back off after a failure, up to 200 ms. Recovery requires three consecutive successes before the budget runs out. A transport failure is recorded as code 0. The peak includes failed attempts, so it can exceed the limit even when the final three probes pass. Check the per-attempt reasons in the UI or response.

The tests cover a spike after two successes, continuous overload, the exact latency boundary, an increased limit, incomplete frames, a dependency error, transport failure and an incorrect repair. Invalid limits prevent the sandbox from starting. A verified repair applies only to this sandbox.

## Concurrent incidents

Each run starts two separate sandboxes. Eight clients post six incident windows each while four approval requests race for the two IDs. The test checks all 50 IDs, service predictions and saved recovery states through `GET /api/incidents/{id}`. Each duplicate must return 409. The analysis p95 uses nearest rank across the 48 HTTP calls and excludes subsequent reads.

| Local run | Reports | Verified repairs | Duplicate refusals | Analysis p50 | Analysis p95 | Highest probe |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 48 | 2 | 2 | 88.57 ms | 154.61 ms | 79.53 ms |
| 2 | 48 | 2 | 2 | 177.10 ms | 469.48 ms | 167.53 ms |

These are short local measurements on a shared CPU. API response time includes analysis and storage. The recovery limit applies to each sandbox service. Neither experiment establishes a production capacity limit. [Raw measurements](load.json) · [Test implementation](../load_test.py)

The [kind run](https://github.com/achyuthsai321-svg/rootsense-ai/actions/runs/52114831574/job/161145912813) repeated the same two trials inside the cluster through service DNS. Both passed. Analysis p95 rose from 204.82 ms to 1715.48 ms in the second round. The largest measured service latency across the two rounds was 81.89 ms. The test validates report isolation and recovery correctness. Investigate the tail latency with a longer run before setting an API response-time objective.

The dashboard shows the latest saved report. Retain individual IDs for concurrent work. SQLite keeps the most recent 100 writes by distinct report ID. Four sandboxes can run at once. A fifth receives 429. Pending approvals expire after ten minutes. Starting a new sandbox reclaims expired slots. Replays cancel all pending sandboxes. A restart clears pending approvals.

## Outage behaviour

SQLite is the local source of truth. Each enabled PostgreSQL, Kafka, Loki and Qdrant adapter has its own worker with 64 waiting slots. Remote calls run after local commit. Failures get two retries after 250 and 500 ms. A full queue drops the new delivery. Process exit can lose pending work and a retry can duplicate an event. Consumers should deduplicate by incident ID and recovery state. This is best-effort delivery.

Inspect `GET /api/integrations` for queued, delivered, retries, failed and dropped counts since startup. An empty object means no remote adapters are enabled. Local history supplies immediate matches. A Qdrant hit can enrich the stored report only if the saved snapshot still matches. Refresh to see the match. Explicit model review still waits for the requested local inference.

In a separate local Uvicorn run with Loki pointed at a closed loopback port, two POST requests completed in 33.42 and 17.27 ms. Both saved reports were readable. The worker recorded four retries and two failed deliveries. Reproduce by setting `ROOTSENSE_LOKI` to an unused local HTTP port, posting twice to `/api/demo/pool` with the `X-RootSense: local` header and checking the counters.

The outage tests hold one worker open while another delivers and the API handles another incident. They also exercise queue saturation, retry success, exhaustion and late lookup responses. The simulated Loki error in the test transcript is intentional.

## Ranker decision

Run `python experiments.py --no-track` in the research environment to skip MLflow. The comparison uses the baseline's fault schedule, feature extraction, candidate mask and tie rules. Each model trains on 450 synthetic incidents. All three found the target first in 149 of 160 held-out incidents and in the top three in 150. The ranker p95 includes the adapter's graph conversion where applicable, after shared feature extraction. It excludes training, HTTP and storage.

| Ranker | Run 1 p95 | Run 2 p95 |
| --- | ---: | ---: |
| scikit-learn gradient boosting | 0.574 ms | 0.433 ms |
| GraphSAGE | 0.898 ms | 0.665 ms |
| XGBoost through the experiment adapter | 0.945 ms | 0.654 ms |

Keep gradient boosting as the application default. Neither challenger improved held-out accuracy. XGBoost could avoid tensor conversion with a native adapter, so these timings describe this implementation only. Reconsider promotion after testing independent labelled traces and sparse telemetry. [Second run](models.json)
