# What the results mean

[Raw counts, feature importances, failed seeds and HTTP trials](benchmark.json) · [Test run](tests.txt)

The generator creates 12 observations per service at simulated ten-second intervals. A fault begins at frame 6, counting from zero. Callers can show delayed symptoms. The generator also varies trace coverage, pressure, change timing, unrelated bursts and error speed. Inference receives a graph and observations only. Training uses 450 generated windows, seeds 0–449. Training labels identify the injected service among detected candidates. Two binary classifiers score each service independently. Neither sees service names or fault labels as input features.

The same 160 fault seeds and 80 control seeds are replayed on the training topology and a different eight-service graph. Seeds start at 10001. These are paired experiments with shared generator assumptions. The 480 windows are not 480 independent real incidents. The extra 80 stress windows use seeds 20000–20079.

## Localization

Each cell gives top-1 / top-3 correct counts. Missed detections count as misses. Ties use graph support, then service name. Accuracy measures the responsible service, not the exact fault mechanism.

| Method | Familiar graph, 160 | Unseen graph, 160 | Stress, 80 |
| --- | --- | --- | --- |
| Largest peak latency | 60 / 127 | 60 / 130 | 15 / 59 |
| Affected callers minus affected children | 145 / 151 | 144 / 150 | 26 / 71 |
| Logistic regression | 151 / 151 | 149 / 150 | 25 / 69 |
| Gradient boosting | 151 / 151 | 149 / 150 | 26 / 71 |

**Unseen graph** — Boosting reached 93.1% top-1 and 93.8% top-3. The graph baseline reached 90.0% top-1. Logistic regression tied boosting on the primary test. A 3.1 percentage point difference over the graph rule warrants further testing on independent data. The largest tree importance belongs to failed children. An incomplete dependency graph is therefore a material risk.

**Stress test** — Remove pressure, logs and trace edges. Add a second service with errors and a recent deployment one tick before the labelled fault. That service can also be a caller. The model placed the designated target first in 26/80 and in the top three in 71/80. The alternative fault can be indistinguishable from the target. Treat the shortlist as triage. The UI warns when multiple candidates lack supporting telemetry. Scores are uncalibrated and cannot establish causation.

## Detection and timing

On the unseen graph the two-consecutive-breach rule detected 159/160 fault windows. Either latency of at least 200 ms or error rate of at least 2% triggers a breach. Six of 80 controls had alerts (7.5%). Controls can contain nuisance bursts. The median absolute deviation alternative detected 160/160 with six control alerts. An Isolation Forest gating the operational rule detected 159/160 with six control alerts. The primary benchmark keeps the fixed rule so that the rankers share one candidate set.

- Mean time to first alert was 10.63 simulated seconds over 159 detected cases. The measure counts any alert in the window.
- Mean time to first correct top-1 was 10.67 simulated seconds over 150 cases that ever ranked correctly. One later lost the top spot. Each prefix was rescored without later observations. These means exclude unsuccessful cases.
- Mean analysis runtime was 1.105 ms for the unseen graph on the build machine. This excludes startup, collection, storage, model API calls and human response. Timing varies by hardware.
- The runbook rule emitted 80 specific checks in 160 unseen-graph faults. Zero of those 80 mismatched the injected service or runbook category. The templates share vocabulary with the generator. This narrow proxy cannot measure hallucinations or human usefulness. The separate model smoke tests do not measure recommendation quality.
- No hosted model calls were made. Actual model cost per incident is unmeasured. For a priced endpoint, sum input tokens times the input rate and output tokens times the output rate across both roles. For local inference, measure hardware runtime and energy separately.

## Recovery

Four local HTTP trials restored the leading service and passed three consecutive checkout probes each. Evaluation calls the recovery method directly. Separate API tests exercise approval, stale IDs, repeated requests and refusal of imported data. A negative test restores the wrong service and requires verification to fail. Four successful trials cannot establish a production recovery rate. Capacity rejection is the only injected HTTP fault.

## Compatibility check

The [ResiliX recordings](https://github.com/achyuthsai321-svg/-resilix/blob/main/docs/states.json) contain six snapshots. Only service, status and latency were used. The adapter repeats each snapshot twice to satisfy the detector's input contract. Both degraded snapshots ranked the recorded service first (stock and payment). A final slow, HTTP-200 snapshot also flagged stock because latency exceeded 200 ms. Single snapshots provide no valid persistence or timing evidence. These checks are excluded from benchmark totals.

## Follow-up experiment

Freeze the model, graph mapping and thresholds before evaluating independent recordings. Split by incident and time, retain missing telemetry as unknown, and publish full failure counts. Compare against the graph rule and logistic regression. For model review, collect blinded engineer judgments about citation correctness and action safety. Reject claims of production impact until independent evidence exists.


## v0.3.0 experiments

[GraphSAGE and XGBoost](models.json) use the same held-out service topology, candidate mask and 160 fault seeds as the primary experiment. The graph model learns from standardized node features with two directed GraphSAGE layers. Training uses 450 generated graphs. Both additional models reached 149 top-1 and 150 top-3 hits. They did not outperform the simpler linear model.

[External experiment](external.json) uses every repetition-1 case in RCAEval RE1-OB, covering five services and five fault types. The metric-only baseline compares the five minutes before injection with the five minutes from injection. For each metric it divides the post-injection 90th percentile absolute deviation from the baseline median by a robust scale. The scale is the largest of 1.4826 times baseline MAD, one percent of absolute baseline median and 0.000001. Each service receives its maximum metric score. Only after ranking does the scorer examine the labelled target.

The result was 19/25 top-1 (76%) and 24/25 top-3 (96%). This is a small localization test with known injection time, separate from detection, service-graph learning or LLM performance. It is neither an official leaderboard submission nor a full RCAEval suite. Downloads use the dataset's main branch and may change. Individual predictions are retained.
