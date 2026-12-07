# Live replay: test set (2026-12-07T06:33:23+00:00)

689 questions sent to the running real router (Ollama juniors, Claude Opus 5.5, policy `run-e1d8cf42` on MLServer), balanced mode, 1 at a time. Latency is measured by the client, end to end. Measured, not estimated.

| Measure | Value |
|---|---|
| HTTP status counts | {200: 685, 400: 4} |
| Successful requests (HTTP 200) | 99.4% |
| Accuracy against gold (95% CI) | 85.5% (82.7%–87.9%) |
| Accuracy, choice (346 questions) | 87.3% |
| Accuracy, label (343 questions) | 83.7% |
| Escalated to Opus | 27.0% |
| Abstained | 0.0% |
| Answers outside the options | 0 |
| Paid cost per 1,000 questions (answers only) | $0.91 |
| Latency, all answered, p50 / p95 | 1073 / 3566 ms |
| Latency, answered locally (499), p50 / p95 | 978 / 1597 ms |
| Latency, escalated (186), p50 / p95 | 2348 / 5327 ms |
| Audits completed (extra paid calls) | 25 = 3.6% of requests |
| Audits skipped | 0 |
| Policy fallbacks to rule-v0 during the run | 0 |
| Spend counted by the router (answers and audits) | $0.6282 |

Routing reasons: {'policy_accepted': 499, 'escalated_low_confidence': 186}

## Live vs offline evaluation (same questions)

| Measure | Value |
|---|---|
| Accuracy, offline evaluation (recorded answers, policy v2) | 86.5% |
| Accuracy, live replay | 85.5% |
| Difference (live minus offline) | -1.0 points |
| Difference on the 685 questions the API accepted | -0.4 points |
| Same route (accepted locally vs escalated) | 99.9% |
| Same final answer | 98.5% |

Differences come from model output changing between runs: the juniors run at temperature 0 with a fixed seed, but the senior accepts no sampling settings.

Wall time 16.8 min. Raw records: `live_replay_test_20261207-1016.jsonl`.
