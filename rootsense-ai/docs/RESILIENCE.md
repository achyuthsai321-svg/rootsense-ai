# Which evidence changes the diagnosis?

Run `python resilience.py` from the repository root. The experiment reuses the stress suite seeds 20000–20079 and holds the trained ranker fixed. Each row contains the same 80 incidents with a different observation removed. Count each incident once per row. These are paired comparisons, not 480 independent incidents.

| Available observations | Correct first | Correct in first three | Uncertain | No alert | Runbook checks proposed |
|---|---:|---:|---:|---:|---:|
| All | 71 | 71 | 27 | 2 | 31 |
| Without logs | 70 | 71 | 28 | 2 | 0 |
| Without failed-call edges | 71 | 71 | 27 | 2 | 31 |
| Without pressure | 71 | 71 | 27 | 2 | 31 |
| All three removed | 70 | 71 | 70 | 2 | 0 |
| All three removed plus a competing alert | 26 | 71 | 78 | 0 | 0 |

A competing deployment and latency spike pushed the correct service out of first place in many cases. With the same sparse signals, the top-three count stayed at 71. Show the shortlist and request traces before acting. A missing log blocks runbook retrieval by design. The two alerts with a confident ranking in the last row still lacked runbook evidence.

[Raw counts and misses](ablation.json) include seeds for replay. The competing service starts at tick 5. This experiment does not isolate the decoy effect with intact observations. Guidance counts measure retrieval with a confidence check. They do not measure whether a human considers a repair appropriate. The simulator cannot establish production reliability.
