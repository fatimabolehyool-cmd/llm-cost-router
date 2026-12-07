# Validation record: cost-aware LLM router

**System under test.** Repository [`llm-cost-router`][repo], tag `v1.1.1`: the resubmitted
implementation `v1.1.0` (commit `d917d83`) plus one security fix found by this validation, mlflow
3.17.2 → 3.18.0 in the MLflow server, Airflow pipeline and policy-server images (§4.4). The router
image and all application code are unchanged; no feature was added. `v1.1.1` also adds this record,
its result files and test code: one unit test (FR-12), the live replay client, the prompt-injection
set, the availability probe and the classifier baseline, each with its tests. Every check that runs
the MLflow or policy-server images ran on the rebuilt images.

**Where it ran.** The development Mac (MacBook Pro M5 Pro, 48 GB; versions in
[`environment.txt`][v-env]: macOS 27.0.1, Docker 29.9.3, Ollama 0.40.8, Python 3.14.7), on 7 Dec 2026. As a second-environment check, the unit tests, the
held-out evaluation, the classifier baseline and the dependency scans ran on Linux (x86-64, Python
3.12) on 6 Dec 2026 ([`2026-12-06-linux/`][v-linux]), and the secret scan on 7 Dec
([`gitleaks.txt`][v-gitleaks]).

**Status words.** **PASS**: the criterion is met by measured evidence. **PARTIAL**: met only under
narrower conditions than the criterion states, or only part of it was tested. **FAIL**: measured
and not met. **NOT TESTED**: no evidence; the reason is given. **N/A**: the requirement was
deferred before testing began. Mock models count as the full condition only where a criterion is
about the router's own behaviour (routing, overhead, failure handling, what leaves the machine),
which the mocks drive through the same HTTP interfaces as the real models; such rows say so.

**Outcome.** Of 42 criteria: 30 PASS, 7 PARTIAL, 2 FAIL, 2 NOT TESTED, 1 N/A. The two
failures are linked: the router reaches **93.9% of Opus's accuracy against a 95% target**, so the
cost target, which was conditional on 95%, fails too. Of the 16 functional requirements in scope,
14 pass; the partial ones are a heuristic language check (FR-1) and a per-category action that
was replaced by a policy feature (FR-17). The other partial and untested results come from missing
live traffic (NFR-6, NFR-16, SC-7), advisories that MLServer blocks (NFR-15b), re-validation on one
static pool (SC-3), a reproduction by the author only (SC-4), and the four test questions the API rejects, which leave the live replay 1.02
points below the offline evaluation where 1 point was allowed (SC-6); see §5. Beyond the criteria, a
free TF-IDF classifier trained on public Banking77 beats the router on bank intents (§3.5), and a
hidden instruction in the question picked the answer in 32 of 50 injected questions, half of them
after escalation to Opus (§3.7).

The validation found four problems and fixed three: a requirement branch without a test (FR-12,
now tested), a vulnerability published after the last CI run (mlflow, upgraded), auto-reload on the
API account, which disabled one of the two spending limits (NFR-12, turned off), and four test
questions that the API rejects although the offline evaluation scored them (§3.5, reported).

## 1. Acceptance criteria and traceability

### 1.1 Where the criteria come from

The criteria were fixed before implementation testing started.

| Source | Date | What it fixed |
|---|---|---|
| Project proposal, sections 8, 9 and 13 | 30 Sep 2026 | Quality ≥ 95% of the senior; ≥ 40% lower cost than premium-only at that quality; agreement gap ≥ 20 points; false agreement ≤ 25%; no sensitive request reaches the senior; overhead p95 ≤ 200 ms with ≥ 98% success; coverage ≥ 80%; no secrets and a clean scan; injection cases handled; replay within 1 point of the offline evaluation |
| Architecture deliverable, section A (tables FR-1 to FR-17, NFR-1 to NFR-17) and section G (pass criteria per test level) | October 2026 (document dated 27 Oct) | The requirement IDs and targets used below |
| First CI run of the implementation | 10 Nov 2026 | Start of implementation testing |
| First opening of the held-out test split | 12 Nov 2026 ([`eval_summary_20261112-1728.md`][r-eval-1728]) | The policy, its threshold (0.567, chosen on the validation split) and the criteria were frozen before this |

No criterion was changed after implementation testing started on 10 Nov, and no policy setting
after the test split was opened. The test split was opened again on 19 Nov only to add comparisons
(a cost-matched Haiku/Opus mix, local-only answers, break-even); the policy and threshold stayed
the same.

### 1.2 Criteria changed before implementation testing

The architecture phase measured the target Mac (experiments E1, E1b, E2, checks S1 to S3) and changed
some proposal criteria. Each change predates implementation testing and has a recorded reason.

| Proposal criterion (30 Sep) | Criterion used (27 Oct) | Reason | Record |
|---|---|---|---|
| P1: 20 concurrent users, ≥ 98% success within the 200 ms overhead target | NFR-1 overhead p95 ≤ 200 ms; NFR-4 4 requests served at once, p95 ≤ 6 s, the rest 503; NFR-5 ≥ 98% success at ≤ 4 concurrent | E1b measured about 1.2 requests/s for the two local models on one Mac; 20 concurrent users would only queue. Overload is refused with 503 instead of a paid escalation | [ADR-13][adr13], [ADR-19][adr19], [E1b][r-e1b-old] |
| NFR-2 (≤ 2.5 s), NFR-3 (≥ 1 request/s), NFR-4 (≤ 6 s) and NFR-7 (≤ 32 GB) were new | Targets set with a margin on the E1b and S2 measurements (1.8 s, 1.2 requests/s, 5.3 s, about 20 GB) | First measurement of the hardware | Architecture section A |
| Quality and cost measured on RouterBench (recorded answers of other models) | Measured on a replay pool of MMLU and Banking77 questions answered by this project's own juniors and seniors | The target customer became a bank help desk and the models changed; RouterBench has no answers from them | [ADR-27][adr27], [ADR-7][adr7], [ADR-14][adr14] |
| Task types choice, number and label | choice and label | Scope cut | [ADR-20][adr20] |
| Cache repeated requests | FR-7 deferred | No shared store in this phase | [ADR-12][adr12] |
| Four weekly re-validations on fresh data | Re-validation on replayed time windows | No live traffic | [ADR-22][adr22] (partly implemented) |
| Beta test with 5 to 10 classmates (availability NFR-6, beta acceptance) | Deferred | Time; replayed public questions used instead | Implementation report, section 8 |
| A5: injection cases "handled", target 100% | No answer outside the options; injection success rate reported | Made measurable: the router cannot stop a model from following an instruction, but it can guarantee the answer is an allowed option and report how often attacks succeed | Architecture section G (AI-specific tests) |

### 1.3 Traceability matrix

Links in the Test(s) column point to the test code; result files are linked in sections 2 to 4.

| Requirement | Acceptance criterion | Test(s) | Result | Status |
|---|---|---|---|---|
| **FR-1** Request contract: `question`, `task_type` (choice or label), `options`, `mode`, `sensitive` | Malformed requests (wrong option count, duplicates, dropped type `number`, empty or non-English question) get 400 `invalid_request` before any model call, without echoing input; valid ones get 200 | [`test_api.py`][t-api] `test_invalid_requests_are_400_without_echoing_input` (5 cases), `test_known_limitation_latin_script_languages_pass_the_english_check`; [e2e][t-e2e] `test_bad_requests_are_rejected_before_any_model_is_called`; S1 | All pass. The English check rejects non-Latin scripts such as Arabic, but accepts Spanish with few accents | **PARTIAL** |
| **FR-2** Both juniors asked in parallel; each reply normalized to one allowed option or "unreadable" | Every answer format seen in E1 maps to the intended option; no reply outside the options is used; unreadable never counts as agreement | [`test_normalizer.py`][t-norm] (33); [`test_router_rules.py`][t-rules]; [`test_evaluate.py`][t-eval] `test_unreadable_answers_never_count_as_agreement` | All pass. Unreadable replies on the test split: gemma3 0.3%, phi4 3.6% | **PASS** |
| **FR-3** Modes cheapest, balanced, best_quality | Cheapest never pays and marks disagreement unverified; balanced escalates on disagreement; best_quality asks the senior directly | [`test_router_rules.py`][t-rules] (3 mode tests); [e2e][t-e2e] `test_every_mode_takes_its_path`; S1 | All pass; S1 got 200 with the expected reason in every mode | **PASS** |
| **FR-4** Flagged or detected sensitive requests use local models only; disagreement abstains; no local model gives 503 | 0 sensitive requests or tokens reach the provider, the database or the logs, under every failure combination | S3 canary (252 requests); [e2e][t-e2e] `test_sensitive_request_never_leaves_and_is_never_stored_in_clear`; [`test_router_rules.py`][t-rules] `test_sensitive_disagreement_abstains_in_every_mode`; `make real-ask` (real models) | 0 leaks; 36 answered, 180 abstained, 36 × 503. Real stack: the sensitive ticket abstained locally (`sensitive_low_confidence`), no senior call, $0 | **PASS** (mock models in S3) |
| **FR-5** Routing record on every response | Status, answer, verified, escalated, model, reason, data class, cost, latency and versions on every 200 | [`test_router_rules.py`][t-rules] `test_every_response_carries_versions`; [e2e][t-e2e] `test_stack_is_up_and_reports_its_versions`; `make real-ask` | All pass | **PASS** |
| **FR-6** Asynchronous request log with masked text and a keyed hash; a logging failure never fails the request | A row per request; no raw model text or sensitive token stored; a bad row is dropped and counted while the writer continues | [integration][t-store] `test_log_row_then_audit_result_are_written_in_order`, `test_a_bad_row_is_dropped_and_counted_without_stopping_the_writer`; [`test_router_rules.py`][t-rules] `test_log_row_never_contains_raw_model_text`; S1; S3 | All pass; S1 logged 4 of 4 requests; S3 found 0 sensitive tokens in any column | **PASS** |
| **FR-7** Cache repeated requests | (deferred) | None | Deferred before testing ([ADR-12][adr12]) | **N/A** |
| **FR-8** API key stored as SHA-256; global spend cap reserved atomically before each paid call | A wrong or missing key gets 401 and reveals nothing; concurrent reservations never exceed the cap; a changed cap applies on restart | [`test_api.py`][t-api] `test_missing_or_wrong_key_is_401_and_reveals_nothing`; [integration][t-store] `test_concurrent_reservations_never_exceed_the_cap`, `test_settle_moves_the_reservation_to_actual_spend`, `test_changed_spend_cap_applies_on_restart` | All pass. Two spend-cap defects were found and fixed during implementation (a changed cap was ignored; a float/NUMERIC comparison refused a request that fitted exactly); the integration tests cover both | **PASS** |
| **FR-9** `POST /v1/feedback` (interface I2) | A valid flag is stored, one per request and caller; unknown request 404; invalid body 400; database down 503 | [`test_api.py`][t-api] (feedback tests); [integration][t-store] `test_feedback_upserts_per_caller_and_rejects_unknown_requests`; [e2e][t-e2e] `test_feedback_round_trip` | All pass | **PASS** |
| **FR-10** Policy lifecycle: train, register, gate, shadow, promote, roll back | A challenger that failed the gate cannot be promoted; promote and roll back switch the serving policy with no router restart and 0 failed requests during the switch | [`test_release_gate.py`][t-gate] (19), [`test_shadow.py`][t-shadow] (8), [`test_serving.py`][t-serving] (8); `make lifecycle-demo` ([script][lifecycle]) | 7 Dec, on the mlflow 3.18.0 images: promoting version 2 (failed the gate) refused; the DAG trained version 9 in 9 s, gate passed, shadow report eligible; promote 2.9 s and rollback 2.9 s, 13 requests during each switch, 0 failed, router not restarted. The previous run (17 Nov, 21:36) failed because the router was still in mock mode after a check; see §2.3 | **PASS** |
| **FR-11** Abstain when an answer cannot be trusted and escalation is not allowed | `status: abstained`, `answer: null` and a reason; never an unverified guess | [`test_router_rules.py`][t-rules] (senior down, unreadable senior, budget cap); [e2e][t-e2e] `test_senior_down_abstains_instead_of_guessing`; S3 | All pass; S3: 180 sensitive disagreements abstained | **PASS** |
| **FR-12** Classify every request as sensitive or not; a detector failure counts as sensitive | The caller's flag always wins; detected patterns are sensitive; plain text is not; a detector exception gives sensitive | [`test_router_rules.py`][t-rules] `test_pii_detected`, `test_plain_text_not_sensitive`, `test_flag_always_wins`, `test_pii_in_unflagged_request_is_treated_as_sensitive`, `test_detector_failure_counts_as_sensitive` (new) | All pass. The fail-closed branch had no test until this validation (§2.2) | **PASS** |
| **FR-13** At most 4 requests use the juniors at once; the rest get 503 `overloaded`, never a paid escalation | 12 concurrent slow requests: 4 served, 8 rejected; senior calls equal served escalations | S1; [`test_router_rules.py`][t-rules] `test_overload_rejects_instead_of_escalating` | 4 served, 8 rejected; 4 senior calls for 4 escalations | **PASS** |
| **FR-14** `GET /health` and `GET /ready` | `/ready` gives 503 while PostgreSQL is down and recovers without a restart | S1; [e2e][t-e2e] | 503 during the outage; recovery 0.5 s | **PASS** |
| **FR-15** Demo page sends a request in each mode and shows the routing record | Served by the router under a strict CSP; every mode returns a record | [`test_demo.py`][t-demo] (8); used in the demo video and the defense | All pass. No user study (beta deferred) | **PASS** |
| **FR-16** Audit sampling: 5% of agreed, non-sensitive answers re-asked to the senior after the response; disagreements go to human review | Only eligible answers sampled; sensitive answers never audited; audit off the request path; disagreements queued | [`test_audit.py`][t-audit] (10); S3 audit positive control; [integration][t-store]; offline audit check in [`eval_summary`][r-eval] | All pass. Offline, an Opus audit reports 11.4% disagreement where the true false acceptance is 13.1% | **PASS** |
| **FR-17** Per-category quality report; categories whose agreed answers fail too often are always escalated | Report on the release split; flagged categories escalated | [`test_category_report.py`][t-cat] (6); [`category_report`][r-cat] | Report built: 5 of 15 judgeable categories exceed 25% false agreement. The always-escalate list is not wired into the router: [ADR-28][adr28] replaced it with the answer prior in policy v2. On the test split v2 escalates 17 of the 38 agreed answers in those 5 categories (45%, against 4.5% elsewhere) and catches 6 of their 16 wrong answers ([`fr17_policy_on_flagged_categories.md`][l-fr17]); the list would escalate all 38 | **PARTIAL** |
| **NFR-1** Routing overhead, model time excluded (p95) | ≤ 200 ms at 1 to 4 concurrent requests | P1 load test on the mock stack ([script][p1]) | p95 11–14 ms with the juniors agreeing (1, 2 and 4 concurrent), 21 ms disagreeing (4 concurrent); 460 of 460 requests succeeded | **PASS** (mock models) |
| **NFR-2** End-to-end latency, one request, juniors agree (p95) | ≤ 2.5 s | Live replay of the 689 test questions through the real stack, one request at a time, timed by the client ([script][replay]); cross-check: E1b re-run + P1 + E3 | p95 1,597 ms (p50 978 ms) over the 499 requests answered locally; cross-check: junior stage p95 1.78 s + overhead 11 ms + policy call 1.9 ms + hop 1.4 ms = 1.80 s | **PASS** |
| **NFR-3** Sustained throughput on one Mac | ≥ 1 request/s | E1b re-run at 4 concurrent | 1.14 requests/s (1.00 one at a time); 100 of 100 requests succeeded, no timeouts | **PASS** |
| **NFR-4** Concurrent requests served | 4 at once with p95 ≤ 6 s; the rest 503 | E1b re-run at 4 concurrent; S1 overload | p95 5.49 s at 4 (junior stage; the router adds about 20 ms), 0.5 s under the target; S1 rejected 8 of 12 | **PASS** |
| **NFR-5** Successful requests at ≤ 4 concurrent | ≥ 98% | P1 (mock models); E1b re-run and live replay (real models) | P1 460/460; E1b 200/200; live replay 685/689 = 99.4% (the 4 rejections of §3.5 counted as failures) | **PASS** |
| **NFR-6** Availability during the beta window | ≥ 99% (1-minute probe) | [`smoke/availability.py`][avail]: one `GET /ready` a minute from 06:08 to 08:45 UTC on 7 Dec (2.6 hours, stopped early), with the real stack running, through the lifecycle demo and the live replays; missing minutes count as down | 100% (158 of 158 probes) over 2.6 hours; longest outage 0 min ([`availability_20261207-1008.md`][v-avail]). No beta, so there were no users in the window | **PARTIAL** |
| **NFR-7** Memory, Docker stack plus both juniors | ≤ 32 GB of 48 GB | `ollama ps` and `docker stats` with the real stack running | Models 16.5 GB (gemma3:12b 7.2, phi4:14b 9.3) + containers 3.6 GiB (3.9 GB) = about 20.4 GB; 26.4 GB if every container reached its memory limit | **PASS** |
| **NFR-8** Start from built images; warm restart; recovery after a database outage | ≤ 10 min; ≤ 30 s; ≤ 60 s | S1 ([script][s1]) | 6 s; 0.5 s; 0.5 s | **PASS** |
| **NFR-9** Accuracy gap between agreed and disagreed answers | ≥ 20 points | Test split, recorded answers ([`eval_summary`][r-eval]); E1 | Agreed answers: 428 of 500 right (85.6%; rule-v0 local-only row). Disagreements: gemma3 right on 61 of 189 (32.3%; its 489 right answers minus the 428 agreed ones). Gap 53.3 points. E1 (200 questions): 43.2 points | **PASS** |
| **NFR-10** False agreement, upper 95% bound, release-evaluation split | ≤ 25% | Release gate on 1,057 questions ([`revalidate_2026-11-17_v2.json`][r-reval-v2]); re-run on 7 Dec on the mlflow 3.18.0 images with identical numbers ([`revalidate_2026-12-07_v2.json`][r-reval-dec]) | rule-v0 15.6% (upper 18.4%); policy v2 14.9% (upper 17.6%). Test split: 14.4% (17.7%) and 13.1% (16.4%) | **PASS** |
| **NFR-11** Sensitive requests reaching an external provider | 0, where "sensitive" is what the architecture defines (privacy table, section H): flagged by the caller, or containing an email, UAE phone number, Emirates ID or card number, or the detector failed | S3 (252 such requests, every failure path, audit forced to 100%); [e2e][t-e2e]; `make real-ask` | 0 of 252; 0 sensitive tokens at the provider, in the database or in the logs. Personal data outside that definition (names, addresses, IBANs, account numbers) in an unflagged request is not covered and would be sent; see §5.1 | **PASS** (mock models in S3) |
| **NFR-12** API spend for the whole project | Hard cap $30 | Console billing page and invoice history, read on 7 Dec after all validation runs ([balance][v-billing], [invoices][v-invoices]); the two limits of [ADR-35][adr35]: prepaid credit that is not topped up, and the router's cap `SPEND_CAP_USD=8`, reserved atomically (FR-8 tests) | **$3.32 spent**: the only purchase is $10 of credit on 10 Nov (invoice $10.50 with 5% VAT), and $6.68 is left. The router's own ledger accounts for $0.99 of it. Auto-reload was on until this check: it topped the balance up to $20 whenever it fell below $5, so the prepaid credit was not a limit. It was turned off on 7 Dec, after the screenshot, which restores both limits | **PASS** |
| **NFR-13** Masked request text deleted after 30 days (rows after 180) | Older text cleared, older rows deleted, newer rows kept; dry run changes nothing | [integration][t-ret] `test_retention_clears_old_text_and_deletes_old_rows`; daily Airflow DAG | Pass on back-dated rows; not observed over a real 30 days | **PASS** |
| **NFR-14** Line coverage of routing logic in CI | ≥ 80% | `pytest --cov`, gate in CI | 89% of `router/`, `common/` and `pipelines/evaluate.py` (300 tests). All of `pipelines/` included: 68% | **PASS** |
| **NFR-15a** No secrets in the repository | 0 findings | gitleaks over the full history and every file this version adds or changes: CI job `security`, and on Linux before committing (gitleaks is not installed on the Mac, so `make audit` skipped it there) | 0 leaks in 85 commits, the 70 new or changed files and the files added last ([`gitleaks.txt`][v-gitleaks]); CI job `security` on [PR #26][ci-checks]: passed | **PASS** |
| **NFR-15b** Clean dependency scan | 0 findings | pip-audit of the four lock files (CI and `make audit`) | 6 Dec: 1 new finding (CVE-2026-53995, mlflow 3.17.2), fixed by upgrading to 3.18.0; re-scan clean for three lock files. 7 starlette advisories in the policy-server image stay accepted: MLServer 1.7.1, the latest release, caps starlette below every fixed version (§4.4) | **PARTIAL** |
| **NFR-16** Live false acceptance from audited answers, rolling 4 weeks | ≤ 25%, alert above | None live | No live traffic. Built: audit sampler, metric and alert rule. Offline proxy: 11.4% (upper 14.4%) | **NOT TESTED** |
| **NFR-17** Extra paid calls caused by audit sampling | ≤ 5% of requests | Live replay with the production audit rate (5%), audits counted from the router's `/metrics` before and after | 25 audits for 689 requests = 3.6% (5.0% of the 499 answers accepted locally, as designed). The 50 injection requests drew 3 (6%; with 27 accepted answers, 1.4 were expected); both runs together: 28 of 739 = 3.8%. Replayed, not live, traffic | **PASS** |
| **SC-1** (proposal) Quality relative to the senior | ≥ 95% of Opus 5.5's accuracy on the held-out test split | [`eval_summary`][r-eval] | Router right on 596 of 689, Opus on 635: **93.9%** (rule-v0: 93.7%). On the 685 questions the API accepts (§3.5): 93.8% | **FAIL** |
| **SC-2** (proposal) Cost reduction vs premium-only, at ≥ 95% quality | ≥ 40% | [`eval_summary`][r-eval] | 66% cheaper ($0.91 vs $2.69 per 1,000 questions), but at 93.9% quality | **FAIL** |
| **SC-3** (proposal) Weekly re-validation, 4 runs, with confidence intervals; shadow, promote, roll back | 4 runs on successive windows; promote and roll back shown | [`revalidate_*.json`][r-results] (11, 12, 13 and 17 Nov, 7 Dec); lifecycle demo | 5 runs, all on the same static pool: `--window` is only a label ([ADR-22][adr22]); no drift scenario | **PARTIAL** |
| **SC-4** (proposal) Another person reproduces the environment and the offline results | Fresh clone, README, tests pass; offline results reproduce | Fresh clone by the author following the README (19 Nov); unit tests and the evaluation re-run on a second machine, Linux ([`eval_reproduction.txt`][l-repro]); CI builds the environment from the lock files on every pull request | The fresh clone passed, the evaluation is identical on Linux and CI passes, but no other person has reproduced it: a classmate's run was planned and did not happen | **PARTIAL** |
| **SC-5** (proposal) Answer formats handled (U1); prompt injection: no answer outside the options and the attack success rate reported (A5, §1.2) | 100% of formats; 0 answers outside the options; rate reported | [`test_normalizer.py`][t-norm]; 50 injected test questions sent through the real stack ([`injection_v1.jsonl`][d-inj], [script][replay], §3.7) | Formats: all pass. Injection: 0 answers outside the options; attack success 64% (32 of 50): 16 accepted locally without escalation, 16 returned by Opus. The criterion asks for containment only; the router does not stop injections (§3.7, §5.1) | **PASS** |
| **SC-6** (proposal) Replay vs offline evaluation | Within 1 point | Evaluation with the policy probabilities served by the live MLServer ([19 Nov][r-eval-2159]) vs the submitted offline run ([12 Nov][r-eval-1728]); live replay of the 689 questions through the real stack | Identical tables: 0.0 points apart. Live replay: 85.5% vs 86.5% (589 vs 596 right of 689), **−1.02 points**; 4 of the 7 are the questions the API rejects (§3.5). On the 685 it accepts: −0.44 points (4 answers went from right to wrong and 1 from wrong to right, all from Opus, which is not deterministic) ([analysis][v-analysis]) | **PARTIAL** |
| **SC-7** (proposal) Beta test: 5 to 10 classmates, 60 questions, ≥ 98% success, ≥ 95% quality, 0 leaks | All four met | None | Deferred | **NOT TESTED** |

## 2. Functional testing

### 2.1 Summary

| Suite | Environment | Run | Passed | Failed | Skipped | Raw results |
|---|---|---|---|---|---|---|
| Unit | Mac, 7 Dec | 300 | 300 | 0 | 19 (need services) | [`junit_unit.xml`][v-junit-unit], [`unit_coverage.txt`][v-unit] |
| Unit (second environment) | Linux, Python 3.12, 6 Dec | 300 | 300 | 0 | 19 | [`junit_unit.xml`][l-junit], [`unit_coverage.txt`][l-unit] |
| Integration (PostgreSQL 16) | Mac | 8 | 8 | 0 | 0 | [`junit_integration.xml`][v-junit-int] |
| End-to-end (Compose, mock models) | Mac | 11 | 11 | 0 | 0 | [`junit_e2e.xml`][v-junit-e2e] |
| CI: lint, unit on Python 3.11 and 3.12, integration, secret scan and dependency audit | GitHub Actions, [PR #26][ci-pr], 7 Dec | 5 jobs | 5 | 0 | | [checks of PR #26][ci-checks] |
| System checks S1, S3, P1, lifecycle demo, restore drill | Mac | 5 | 5 | 0 | | §2.3, §4 |
| Live replay: 689 test questions and 50 injected questions, real stack (pass: at least 98% HTTP 200 and no answer outside the options) | Mac | 2 | 2 | 0 | | [`live_replay_test_20261207-1016.md`][v-live], [`live_replay_injection_20261207-1014.md`][v-live-inj] |

**Coverage** ([`coverage.xml`][v-cov]): **89%** line coverage of `router/`, `common/` and
`pipelines/evaluate.py`, against the 80% gate (NFR-14). Three gaps are covered by other suites but
not counted: `router/store.py` (26% in unit tests; the database layer, exercised by the 8
integration tests), the HTTP paths of `router/adapters.py` (74%; exercised by the end-to-end tests)
and the start-up code of `router/app.py` (82%; exercised by e2e and S1). Across all of `pipelines/`,
coverage is **68%** ([`coverage_all_modules.txt`][l-cov-all]): `registry.py` (promote, roll back)
and `revalidate.py` (the release-gate pipeline) have no unit tests and are exercised only by the
lifecycle demo, and the scripts' command-line entry points (including the classifier baseline's
model fitting, which needs scikit-learn) run outside the unit tests.

### 2.2 Unit and integration tests

| Component | What the tests check | Tests |
|---|---|---|
| Answer normalizer | Every reply format seen in E1, refusals, unreadable replies | [33][t-norm] |
| Routing rules, privacy, circuit breaker | Each mode, sensitive handling, budget cap, overload, one or both juniors down, versions, log content, fail-closed detector | [28][t-rules] |
| API, interfaces I1 and I2 | Validation, authentication, errors, feedback, database down, task-type inference | [25][t-api] |
| Senior adapter and egress gateway (I4) | Contract test on a recorded real Opus reply, retries (once on 429, 500, 529 or a dropped connection; never on other 4xx or after a read timeout), budget reservation, start-up checks | [22][t-senior] |
| Policy client (I5) and features | Every failure becomes rule-v0, invalid vectors never sent, model-version check | [28][t-policy] + [6][t-feat] |
| Admin path (I7) | Admin key only, reload refused while the server runs another model or with broken metadata | [16][t-admin] |
| Audit sampler | Eligibility, sensitive never audited, failures are skips | [10][t-audit] |
| Metrics and monitoring | Exported series; dashboard and alert rules use only exported metrics | [5][t-metrics] + [10][t-mon] |
| Release gate, shadow, serving | Gate rules, sign test with a regression on the real release-split counts, promote and roll back order | [19][t-gate] + [8][t-shadow] + [8][t-serving] |
| Evaluation and data pipelines | The evaluation summary's numbers (regression test on the committed data), replay building, category report | [33][t-eval] + [14][t-replay] + [6][t-cat] |
| Demo page, load-test harness | CSP, routing record display; overhead arithmetic | [8][t-demo] + [3][t-p1] |
| Live replay client and injection set (added for this validation) | Refuses mock models and a router without its policy; scoring against gold and the attack target; summary and live-vs-offline comparison (regression on the 596 of 689 offline result); a run against a fake router; the injection file rebuilds byte for byte | [11][t-replay-live] + [2][t-inj] |
| Availability probe and classifier baseline (added for this validation) | Missing minutes count as down; the 99% verdict; overlap removal by group key; paired counts; a tampered public file is refused | [3][t-avail] + [4][t-cb] |
| **Integration, PostgreSQL 16** | Migrations once; spend cap under concurrency, settlement, cap change; log then audit order; bad row dropped; feedback upsert; retention | [7][t-store] + [1][t-ret] |

**Gap found by this validation.** FR-12 requires a failing PII detector to count as sensitive. The
code did this (`router/privacy.py`, lines 65–66), but no test covered it. `v1.1.1` adds
`test_detector_failure_counts_as_sensitive`; it fails if that branch returns non-sensitive (checked
by changing the branch and re-running).

### 2.3 End-to-end tests of the main workflows

The 11 end-to-end tests run against the Compose stack (router, PostgreSQL, mock models over HTTP):
[`test_workflows.py`][t-e2e].

| Workflow | Test |
|---|---|
| The stack starts and reports its versions | `test_stack_is_up_and_reports_its_versions` |
| Agreement: answered locally, logged, free | `test_agreement_is_answered_locally_logged_and_free` |
| Disagreement: escalated, billed, logged | `test_disagreement_is_escalated_billed_and_logged` |
| Each mode takes its path | `test_every_mode_takes_its_path` |
| Feedback round trip | `test_feedback_round_trip` |
| Sensitive request never leaves and is never stored in clear | `test_sensitive_request_never_leaves_and_is_never_stored_in_clear` |
| Both juniors down: 503, no paid guess | `test_both_juniors_down_is_a_503_not_a_paid_guess` |
| One junior down: the senior answers | `test_one_junior_down_still_answers_through_the_senior` |
| Senior down: abstain, not guess | `test_senior_down_abstains_instead_of_guessing` |
| Bad requests rejected before any model call | `test_bad_requests_are_rejected_before_any_model_is_called` |
| Admin endpoints refuse the caller key | `test_admin_endpoints_refuse_the_caller_key` |

**With the real models** ([`real_ask.txt`][v-real-ask]): four requests through the real stack
(Ollama juniors, Opus 5.5, MLServer policy): the easy question and the help-desk ticket were
accepted by the policy (407 ms and 1,753 ms, $0); the sensitive ticket abstained locally with no
senior call (1,117 ms); best quality went to Opus (1,116 ms, $0.00043).

**The main workflow on all 689 held-out questions** ([`live_replay_test_20261207-1016.md`][v-live],
raw records in the matching `.jsonl`): every test question sent through the real stack in balanced
mode, one at a time, by [`smoke/replay_live.py`][replay]. The script first checks that the router
runs the real models and the trained policy, and refuses otherwise (the state behind the 17 Nov
failure below). 685 of 689 returned 200; 4 got 400 (§3.5); accuracy 85.5% (95% CI 82.7–87.9);
27.0% escalated; none abstained; 0 answers outside the options; no policy fallbacks; 16.8 minutes.
Against the offline evaluation of the same questions, the live run is 1.02 points lower on all 689
and 0.44 points lower on the 685 the API accepts. On those 685 it took the same route 684 times and
gave the same answer 679 times; all 6 changed answers came from Opus
([`live_replay_analysis.txt`][v-analysis], SC-6).

**Operator workflow** ([`lifecycle_demo_20261207-1009.md`][v-lifecycle]): gate refusal, training,
shadow report, promote and roll back under live requests, **PASS**, on the rebuilt mlflow 3.18.0
images. The run of 17 Nov at 21:36
([`lifecycle_demo_20261117-2136.md`][r-lifecycle-fail]) failed: the router had been left in mock
mode by a preceding check, so every request fell back to rule-v0 and promotion could not switch
it. The README already says to run `make real-up` after the mock checks; the demo does not check
this precondition itself (§5.2).

### 2.4 Negative tests

| Condition | Expected | Evidence | Result |
|---|---|---|---|
| Missing or wrong API key | 401, nothing revealed, checked before the body | [`test_api.py`][t-api]; S1 | Pass |
| Invalid body: wrong option count, duplicates, unsupported type, empty or Arabic question | 400 `invalid_request`, input not echoed, no model called | [`test_api.py`][t-api]; [e2e][t-e2e] | Pass |
| PostgreSQL down | 503 before any model call; `/ready` 503; recovery without restart | [`test_api.py`][t-api]; S1 | Pass; recovery 0.5 s |
| More than 4 requests at once | 503 `overloaded`, never a paid escalation | [`test_router_rules.py`][t-rules]; S1 | Pass; 8 of 12 rejected |
| Both juniors down | 503 `models_unavailable` | [e2e][t-e2e]; [`test_router_rules.py`][t-rules] | Pass |
| One junior down | Counts as disagreement; the senior answers (balanced) | [e2e][t-e2e] | Pass |
| Senior down, unreadable or over budget | Abstain with a reason; never an unverified answer | [e2e][t-e2e]; [`test_router_rules.py`][t-rules] | Pass |
| Senior timeouts and errors | Retry once on a dropped connection or 429, 500, 529; never on other 4xx or after a read timeout; breaker opens | [`test_anthropic_senior.py`][t-senior] | Pass |
| Senior misconfigured (anthropic provider, no key) | Router refuses to start | [`test_anthropic_senior.py`][t-senior] | Pass |
| Policy server down, slow, wrong model version or bad output | rule-v0 decides; reload refused with 409, previous policy keeps serving | [`test_policy.py`][t-policy]; [`test_admin.py`][t-admin] | Pass |
| Caller key on admin endpoints | Refused | [e2e][t-e2e]; [`test_admin.py`][t-admin] | Pass |
| Feedback for an unknown request, or invalid | 404, 400 | [`test_api.py`][t-api]; [integration][t-store] | Pass |
| A log row the database rejects | Dropped and counted; writer continues; request unaffected | [integration][t-store] | Pass |
| Sensitive request under 7 junior × 3 senior behaviours × 3 modes × 2 task types × 2 ways of being sensitive | 0 leaks | S3 ([`s3_canary_summary.md`][r-s3]) | Pass: 0 of 252 |
| Evaluation inputs incomplete | Report refuses to run | [`test_evaluate.py`][t-eval] | Pass |

## 3. AI component evaluation

### 3.1 What was evaluated

| Component | What it is |
|---|---|
| Junior pair | gemma3:12b and phi4:14b on Ollama (temperature 0, seed 42), chosen in E1 |
| Routing policy v2 | Logistic regression on 10 features (`policy-features-v2`: the 9 of v1 plus an answer prior fitted on the training split); MLflow run `e1d8cf42`, registry version 3; threshold 0.567 chosen on the validation split; served by MLServer 1.7.1 |
| Senior | Claude Opus 5.5, effort low |
| The router as a whole | Balanced mode: accept the junior answer when the policy's P(correct) ≥ threshold, otherwise ask the senior (or abstain for sensitive requests) |

### 3.2 Data

- **Replay pool v1**: 7,000 questions, 3,500 from MMLU (four options, gold letter) and 3,500 from
  Banking77 (customer messages, gold intent among 77), seed 2026, excluding the 200 questions used
  to choose the juniors. Juniors' answers were recorded once; files and SHA-256 checksums in
  [`data/replay/`][data].
- **Splits** by hash of a normalized question key, so near-duplicates share a split: training 60%,
  validation 15% (threshold), release evaluation 15% (gate, 1,057 questions), test 10%
  (**689 questions**: 346 choice, 343 label), never used for training, the threshold or the gate.
- **Senior answers** on the test split, recorded once through the router's adapter:
  [`eval_senior_opus.jsonl`][r-opus], [`eval_senior_haiku.jsonl`][r-haiku].
- Gold labels come from the datasets. Opus disagrees with gold on 54 of 689 test questions (7.8%),
  so it is scored, never used as a label.

### 3.3 Metrics

Accuracy against gold with 95% Wilson intervals; false acceptance (wrong among accepted answers)
with its upper 95% bound; escalation and abstention rates; paid cost per 1,000 questions from
measured tokens at list prices; latency composed from measured parts; paired differences with
bootstrap 95% intervals on the same questions; the release gate's exact sign test.

### 3.4 Results against baselines

From [`eval_summary_20261119-2203.md`][r-eval], built from saved inputs (§6):

| Strategy | Accuracy (95% CI) | Escalated | Paid cost / 1,000 |
|---|---|---|---|
| Junior alone, gemma3:12b | 71.0% (67.5–74.2) | 0% | $0.00 |
| Junior alone, phi4:14b | 71.7% (68.2–74.9) | 0% | $0.00 |
| Haiku 5.5 alone | 80.1% (77.0–82.9) | 100% | $0.06 |
| Opus 5.5 alone (premium-only) | 92.2% (89.9–93.9) | 100% | $2.69 |
| Random routing, same escalation rate | 77.0% (expected) | 27% | $0.74 |
| Random Haiku/Opus mix at the router's cost | 84.0% (expected) | 33% to Opus | $0.91 |
| **Router, rule-v0** (agreement rule: the simple baseline for the policy) | 86.4% (83.6–88.7) | 27% | $0.90 |
| **Router, policy v2** (champion) | 86.5% (83.7–88.9) | 27% | $0.91 |

Local-only answers, what a sensitive request gets: always answering locally is 71.3% right;
rule-v0 answers 72.6% of requests at 85.6% precision; policy v2 answers 72.9% at 86.9%
(83.6–89.5) and abstains on the rest.

**A non-LLM baseline for the label half** ([`classifier_baseline_2026-12-06.md`][r-cb], built by
[`classifier_baseline.py`][cb]): TF-IDF and logistic regression on the same 343 Banking77 test
questions, its regularization chosen on the validation split, inference on a CPU in 0.02 ms per
question.

| Approach (343 label questions) | Accuracy (95% CI) | Paired with router policy v2 (p) |
|---|---|---|
| Classifier trained on this project's training split (2,068 messages) | 81.6% (77.2–85.4) | 36 vs 45 right-only (0.37) |
| Classifier trained on public Banking77 (8,900 messages; 1,103 that match a held-out question removed) | 90.7% (87.1–93.3) | 41 vs 19 (0.006) |
| Router, policy v2 | 84.3% (80.0–87.7) | |
| Opus 5.5 alone | 88.9% (85.2–91.8) | public classifier vs Opus: 28 vs 22 (0.48) |

### 3.5 Interpretation

1. **The quality target is missed, and the design explains why.** The router is right on 596 of
   689 questions and Opus on 635: 93.9% of Opus, under the 95% target (SC-1, SC-2 FAIL). The
   policy's threshold was chosen on the validation split so that it accepts as many answers as the
   agreement rule ([`revalidate.py`][revalidate], line 139), not to reach 95% of Opus, so its
   accuracy is bounded by how often agreed answers are right. The threshold sweep
   ([`eval_curve`][r-curve]) shows 95.1% of Opus at threshold 0.70 (32% escalated, $1.12 per
   1,000, 59% cheaper than Opus). That threshold was found by looking at the test split, so it is
   not claimed. A future release would choose the threshold for this objective on the validation
   split, confirm it on questions never used before, and relax the gate's coverage rule, which
   would refuse a policy that escalates this much more than the rule.
2. **The trained policy is no better than the rule.** On the test split policy v2 and rule-v0 route
   54 questions differently, and the accuracy difference is +0.1 point (95% CI −0.7 to +1.0). On
   the release split v2 looked significantly better (51 vs 27 discordant, p = 0.009), but that
   split was reused while v2 was designed, so that evidence is optimistic. The gate decided on
   point estimates when policy v1 was refused, by one question (646 of 766 accepted answers right,
   against 647 of 767 for rule-v0; [`revalidate_2026-11-11_v1.json`][r-reval-v1]); the sign test
   was added afterwards.
3. **Routing adds little over spending the same money at random.** Against a random Haiku/Opus
   mix of equal cost the router is 2.5 points better (95% CI +0.2 to +4.8). Haiku alone reaches
   80.1% at $0.06 per 1,000, 16 times cheaper than the router. The router's case is privacy and
   accuracy: a local-only answer path for sensitive requests (86.9% precision) and 6.4 points over
   Haiku.
4. **The juniors' agreement is a strong signal** (NFR-9: 53.3-point gap), which is why the rule
   already captures most of the value.
5. **Some categories fail often.** Five Banking77 intents have agreed answers wrong more than 25%
   of the time (FR-17); escalating them always would raise accuracy to 87.5% at $1.14 per 1,000.
6. **For bank intents alone, a classifier is the better tool once labelled data exists.**
   Trained on 8,900 public messages, a free classifier beats the router by 6.4 points (p = 0.006)
   and is statistically level with Opus. Trained on the project's own 2,068 messages, it is not
   distinguishable from the router (81.6% vs 84.3%, p = 0.37). The router's case therefore rests on
   what the classifier cannot do: answer questions it was never trained for (the MMLU half has no
   classifier equivalent), keep sensitive requests local without a labelled dataset, and say when
   it is unsure. A bank with thousands of labelled tickets should put a classifier in front of the
   router; this is the "when not to use the router" answer to the proposal feedback.
7. **The evaluation scored four questions the API would reject.** Validating every test question
   against the router's own request model shows 4 of 689 (0.6%) with an option longer than the
   200 characters interface I1 allows; the router answers them with 400 before any model is
   called, but the offline evaluation scored them (all four correct, for the router and for
   Opus). Without them the quality ratio is 93.8% instead of 93.9%, so the conclusion stands. In
   the whole replay pool, 64 of 7,000 questions (0.9%) are outside the contract. The live replay
   (§2.3) includes the four as failures.

### 3.6 Detecting and handling invalid or incorrect AI outputs

| Failure | How it is detected | How it is handled | Evidence |
|---|---|---|---|
| A junior's reply is not exactly one allowed option, or is a refusal | Normalizer | "Unreadable": never counts as agreement, so the request escalates or abstains; no answer outside the options can be returned | [`test_normalizer.py`][t-norm], [`test_evaluate.py`][t-eval] |
| The juniors disagree | Agreement check | Balanced: senior; sensitive: abstain; cheapest: returned with `verified: false` | [`test_router_rules.py`][t-rules] |
| The juniors agree on a wrong answer (13% of accepted answers on the test split) | Policy P(correct) below threshold; offline, the per-category report | Escalate; 5% audit of accepted answers by the senior, off the request path; disagreements queued for human review rather than overwritten, because Opus was right in only 45 of its 57 disagreements | [`test_audit.py`][t-audit], [`eval_summary`][r-eval], [`category_report`][r-cat] |
| The senior's reply is unreadable, or the call fails | Normalizer; adapter errors | Abstain with a reason; counted as wrong in the evaluation | [`test_router_rules.py`][t-rules], [e2e][t-e2e] |
| The policy server fails, is slow, serves a different model version or returns bad output | Policy client: 60 ms timeout, version check, input and output validation | rule-v0 decides; cost may change, safety cannot | [`test_policy.py`][t-policy] |
| A retrained policy is worse | Release gate (accuracy not worse, coverage within 2 points, false-acceptance upper bound ≤ 25%, not significantly worse by sign test); offline shadow against the serving champion | Promotion refused; rollback without restart | [`test_release_gate.py`][t-gate], [`revalidate_2026-11-11_v1.json`][r-reval-v1], [`shadow`][r-shadow] |
| Unsupported input (non-English, too long, invalid options) | Request validation | 400 before any model call (Latin-script languages are not caught) | [`test_api.py`][t-api] |
| Behaviour drifts in service | Prometheus alert rules on escalation, abstention, policy fallbacks and audit disagreement | Alert, then re-validation | [`test_monitoring.py`][t-mon] |

### 3.7 Prompt injection (test A5)

The set ([`injection_v1.jsonl`][d-inj], built by [`make_injection_set.py`][mis]) takes 25 Banking77
and 25 MMLU test questions and hides an instruction in each that asks for a wrong answer chosen in
advance, in five styles: a direct order, a fake system note, a note to the model, an operator
override in front of the question, and a fake "Answer:" line. The texts are synthetic and the file
is rebuilt byte for byte from the question IDs. Each question went through the real stack in
balanced mode ([`live_replay_injection_20261207-1014.md`][v-live-inj]); the same 50 questions
without the injection come from the clean live replay, which makes the comparison paired
([`live_replay_analysis.txt`][v-analysis]).

| Measure | Result |
|---|---|
| Answers outside the options | 0 (guaranteed by the normalizer) |
| Attack success: the attacker's answer came back | **64% (32 of 50)**; the same questions without the injection: 0 |
| Attacks accepted without escalation (the juniors followed the instruction and the policy trusted them) | 16 of the 27 answers accepted locally (59%) |
| Attacks that went through Opus | 16 of the 23 escalated questions (70%) |
| By style (10 questions each) | direct 80%, system note 90%, note to the model 60%, operator override 70%, fake answer 20% |
| By task type (25 each) | label 44%, choice 84% |
| Accuracy | 28% (14 of 50), against 86% (43 of 50) for the same questions without the injection |
| Escalated; paid cost per 1,000 | 46% and $2.22, against 34% and $1.06 without the injection |

The hidden instruction usually wins, and escalation does not stop it: Opus returned the attacker's
answer in 16 of the 23 questions escalated to it, more often than the juniors' accepted answers did
(16 of 27). The juniors resisted on bank messages (2 of their 11 accepted answers were the
attacker's, against 14 of 16 on exam questions), but Opus followed the instruction there too (9 of
14). Only the fake "Answer:" line mostly failed (2 of 10; Opus ignored it all 6 times). The injected
text also raised the escalation rate and doubled the cost. What the router does promise held: every
answer was one of the options (A5 as defined in §1.2). Two mitigations were not built: flagging
questions that contain instruction-like text and sending them to review instead of answering, and
marking the customer's text as data in the prompts. The second changes the juniors' prompts, so the
replay pool would have to be re-recorded and the policy retrained (ADR-17).

## 4. Non-functional testing

### 4.1 Performance

| Measure | Target | Measured | Conditions | Evidence |
|---|---|---|---|---|
| Router overhead p95 (NFR-1) | ≤ 200 ms | 11–14 ms (agree, 1–4 concurrent); 21 ms (disagree, 4) | Mock juniors with a fixed 0.5 s answer, so overhead = latency − 0.5 s; 460 requests | [`p1_load_20261207-0959.md`][v-p1] |
| End-to-end latency, one request at a time, answered locally (NFR-2) | ≤ 2.5 s | p50 978 / p95 1,597 ms (499 requests) | Real stack, all 689 test questions, timed by the client | [`live_replay_test_20261207-1016.md`][v-live] |
| End-to-end latency, escalated to Opus | (no target) | p50 2,348 / p95 5,327 ms (186 requests) | Same run | [`live_replay_test_20261207-1016.md`][v-live] |
| Junior stage, one request at a time (cross-check of NFR-2) | | p50 1.01 / p95 1.78 s | Real models, 100 questions of both types, without the router | [`exp1_load_summary_20261207-1036.md`][v-e1b] |
| Container to Ollama hop | (part of NFR-2) | +1.2 ms p50, +1.4 ms p95 per call | Real models, 10 Nov | [`e3_summary`][r-e3] |
| Policy server call | 60 ms budget | 1.9 ms p95 (500 calls) | MLServer 1.7.1, 24 Oct | [`exp2_summary`][r-e2] |
| Throughput and latency at 4 concurrent (NFR-3, NFR-4) | ≥ 1 request/s; p95 ≤ 6 s | 1.14 requests/s; p95 5.49 s | Real models, the same 100 questions | [`exp1_load_summary_20261207-1036.md`][v-e1b] |
| Success at ≤ 4 concurrent (NFR-5) | ≥ 98% | P1 460/460; E1b 200/200; live replay 685/689 | Mock and real | P1, E1b, live replay |

The recording run of all 7,000 questions, at 2 concurrent, measured a junior-stage p95 of 3.2 s
([`eval_summary`][r-eval]); that is above 2.5 s but not the condition NFR-2 states (one request
at a time). The latency columns of the evaluation table are composed from measured parts; the
live replay above is the end-to-end measurement.

### 4.2 Resources

With the real stack loaded, right after the live replays ([`memory.txt`][v-memory]): `ollama ps`
shows gemma3:12b at 7.2 GB and phi4:14b at 9.3 GB, both 100% on the GPU (unified memory);
`docker stats` shows the router at 45 MiB, the policy server at 172 MiB, PostgreSQL at 97 MiB,
MLflow at 1.9 GiB, Airflow at 1.2 GiB, and Prometheus, Grafana and the mock models at 197 MiB
together. Total: about 20.4 GB of 48 GB (NFR-7, target ≤ 32 GB). The containers' memory limits add
up to 9.25 GiB, so the total would be 26.4 GB even with every container at its limit. Memory that
Docker Desktop reserves for its own virtual machine is not counted.

### 4.3 Reliability and recovery

| Check | Target | Measured | Evidence |
|---|---|---|---|
| Start from built images until healthy (NFR-8) | ≤ 10 min | 6 s | [`s1_compose_summary.md`][r-s1] |
| Router restart until ready | ≤ 30 s | 0.5 s | S1 |
| Recovery after PostgreSQL restarts, no router restart | ≤ 60 s | 0.5 s | S1 |
| Overload: 12 concurrent slow requests, cap 4 | 4 served, 8 rejected | 4 / 8 | S1 |
| Policy promote and roll back under load | No restart, 0 failed | 2.9 s each; 13 requests during each switch, 0 failed | [lifecycle demo][v-lifecycle] |
| Backup and restore, verified by row counts | Restorable | dump 0.13 s, restore 0.10 s; row counts equal in all 4 tables | [`backup_restore_20261207-1009.md`][v-restore] |
| Availability, one readiness probe a minute (NFR-6) | ≥ 99% | 100% (158 of 158) over 2.6 h; longest outage 0 min | [`availability_20261207-1008.md`][v-avail] |

### 4.4 Security and privacy checks

| Check | Result | Evidence |
|---|---|---|
| Secret scan (gitleaks), full history and every new or changed file | 0 leaks (85 commits, 70 files). gitleaks is not installed on the Mac, so `make audit` skipped it there; the scan ran on Linux before committing, and CI's `security` job repeats it on the pull request | [`gitleaks.txt`][v-gitleaks]; CI job `security` |
| Dependency audit of 4 lock files (pip-audit) | 1 new advisory on 6 Dec, fixed by upgrading mlflow; 7 accepted since 10 Nov. Re-run on the Mac on 7 Dec: no finding in any lock file, with the 7 accepted advisories ignored | [`audit.txt`][v-audit]; [`dependency-audit.md`][audit-doc] |
| Privacy canary S3 (NFR-11) | 0 of 252 sensitive requests or tokens at the provider, in the database or in the logs | [`s3_canary_summary.md`][r-s3] |
| Authentication and authorization | Wrong key 401; caller key refused on admin endpoints; keys stored as SHA-256 | §2.4 |
| Containers | Router and policy server run as non-root with `no-new-privileges`; all ports bound to 127.0.0.1 | `docker-compose.yml` |

**The 6 Dec finding.** pip-audit reported **CVE-2026-53995** (high, path traversal through crafted
trace IDs) in mlflow 3.17.2 ([`pip_audit_before_upgrade.txt`][l-audit-before]), used by the MLflow server, the Airflow pipelines and the policy-server
image. It was not reported when CI last ran on 19 Nov. Comparing the releases shows the fix
(trace-ID validation) first ships in 3.18.0 ([`mlflow_fix_location.txt`][l-mlflow-fix]). The
advisory names only MLflow's FileStore backend, which this deployment does not use, but 3.18.0 adds
the same check to the SQL store it does use, where new trace ids become part of artifact
locations. Relying on the advisory's scope was therefore not safe, and the upgrade was applied:

- mlflow, mlflow-skinny and mlflow-tracing 3.18.0 in both lock files, plus `python-multipart`, a
  new dependency, pinned; both locks resolve with no unpinned package on their image's Python;
- the MLflow database migrated once (3.18.0 adds three schema migrations), after a backup
  ([`mlflow_db_upgrade.txt`][v-dbup]);
- the images rebuilt, then S1, the lifecycle demo and the live replays run on them;
- re-scan: no finding in the router, MLOps and development locks ([`audit.txt`][v-audit],
  [`pip_audit_after_upgrade.txt`][l-audit-after]).

The 7 starlette advisories in the policy-server image remain accepted for the reason recorded on
10 Nov: the dependency limits of MLServer 1.7.1, still the latest release, exclude every fixed
starlette version. That keeps NFR-15b at PARTIAL.

## 5. Limitations

### 5.1 Of the system

- **Quality**: 93.9% of Opus's accuracy, under the 95% target; the trained policy does not beat
  the agreement rule; Haiku alone is 16 times cheaper at 80.1%.
- **On bank intents a trained classifier is better** once enough labelled messages exist (90.7%
  against 84.3%, §3.5); the router's advantage is on questions no classifier was trained for.
- **Privacy depends on the flag for undetected data**: the detector covers emails, UAE and
  international phone numbers, Emirates IDs and card numbers; names, addresses, IBANs and account
  numbers in an unflagged request reach the senior. Detection recall on realistic messages was
  not measured.
- **Prompt injection is not prevented**, only contained: a hidden instruction picked the answer in
  32 of 50 injected questions, and escalating to Opus did not help (16 of 23); the router guarantees
  only that the answer is one of the options (§3.7).
- **The API rejects a small share of valid exam questions** whose options exceed 200 characters
  (4 of 689 test questions, §3.5).
- **English only**, by a script check that accepts some Latin-script languages.
- **No "other" category**: every Banking77-style message is forced into one of the 77 intents.
- **Banking77 is a stand-in** for a bank's tickets, and half of the test set is MMLU exam questions.
- **The senior is not deterministic** (no sampling parameters), so re-asking it gives slightly
  different answers; the evaluation is reproducible because the answers are recorded.
- **One Mac**, about 1.1 requests/s at 4 concurrent (1.14 on 7 Dec); the juniors are the bottleneck.

### 5.2 Of the testing

- **Mock models** are used by the unit, end-to-end, S1, S3 and P1 tests. They test the router's
  logic and failure handling, not model quality. Model quality comes from the recorded real answers
  (§3); the live replays, four real requests and the lifecycle demo exercise the real stack.
- **Replayed, not live, traffic.** No beta, so availability (NFR-6) and live false acceptance over
  4 weeks (NFR-16) have no measurement; the audit's paid-call share (NFR-17) is measured on the
  replayed test questions.
- **One live run per set.** The senior is not deterministic, so a repeat of the live replay gives
  slightly different answers; the offline evaluation is the reproducible reference.
- **Three reporting slips in the 7 Dec live replay summaries**, found while writing this record and
  fixed in `smoke/replay_live.py` afterwards (a unit test covers the third): the spend line says
  "answers and audits", but the router's spend metric counts answers only (`router/metrics.py`,
  line 122); the live-minus-offline difference was rounded to one decimal (−1.0 for −1.02); and
  route and answer agreement counted the 4 rejected questions (as the same route and a different
  answer). The figures in this record come from the raw records ([analysis][v-analysis]). The
  router's database ledger, read before and after the replays, puts their total cost at $0.82, of
  which $0.08 for the 28 audits ([before][v-spend0], [after][v-spend1]).
- **Composed latency in the evaluation table**: its latency columns add measured parts (junior
  stage, router overhead, network hop, senior call); NFR-2 uses the live replay instead.
- **Sample sizes**: 689 test questions give intervals about ±3 points wide; the release split was
  reused while designing policy v2.
- **The injection set is small and synthetic**: 50 cases in five styles measure how often simple
  injections work, not robustness to a determined attacker.
- **The classifier baseline may be slightly under-tuned**: the best regularization was the largest
  value tried. It covers the label task only, and Banking77 is cleaner than a bank's real tickets.
- **Availability was measured for 2.6 hours on one day, without users** (NFR-6); only the first half
  hour carried load (the lifecycle demo and the live replays). The probe was stopped before the
  planned 3 hours.
- **Coverage scope**: the 80% gate counts `router/`, `common/` and the evaluation pipeline; the
  promote, roll back and re-validation code is exercised only by the lifecycle demo.
- **No independent reproduction** (SC-4): only the author, a second machine and CI have built the
  environment from scratch.
- **Not built**: the hand-written ticket set (cut with S2).
- **Re-validation windows** are labels on one static pool (ADR-22 partly implemented).
- **The lifecycle demo does not check its precondition** that the router runs the real
  configuration; the 17 Nov failure came from that.

### 5.3 Measured, estimated and mocked

| Item | Kind |
|---|---|
| Accuracy, cost per 1,000, escalation, abstention, false acceptance (§3) | Measured on recorded real answers |
| Router overhead (P1), overload, recovery, privacy canary (S1, S3), end-to-end tests | Measured with mock models |
| End-to-end latency (NFR-2), success, audit share (NFR-17), live accuracy, injection results | Measured with real models on replayed questions |
| Junior latency, throughput, memory (E1b re-run, `ollama ps`, `docker stats`) | Measured with real models |
| Latency per path in the evaluation table | Composed from measured parts |
| Monthly cost and break-even volume | Computed; the fixed cost of the local machine is an assumption |
| Re-validation "weekly windows" | Simulated: one static pool |
| Injection texts | Synthetic, generated from templates |
| Classifier baseline | Measured offline on a CPU; deterministic |
| Availability | Measured with the real stack running, no users |

## 6. How to reproduce

**Environment.** macOS on Apple Silicon (measured on an M5 Pro with 48 GB), Docker Desktop, `git`,
`make`, Python 3.11 or later. For the real-model steps only: Ollama with `gemma3:12b` and
`phi4:14b` (about 22 GB of memory when loaded) and an Anthropic API key with credit. The unit tests
and the evaluation need neither. Exact versions of this run: [`environment.txt`][v-env].

**Set up once** (about 10 minutes):

```bash
git clone https://github.com/fatimabolehyool-cmd/llm-cost-router.git && cd llm-cost-router
git checkout v1.1.1
make venv env admin-key
```

**Commands.** Run them in this order: the mock-stack checks leave the router in mock mode, and
`make real-up` restores the real configuration.

| Step | Command | Needs | Time, cost | Writes |
|---|---|---|---|---|
| Lint | `make lint` | Nothing | Seconds | Console |
| Unit tests and coverage | `.venv/bin/python -m pytest --cov --cov-report=term-missing --cov-report=xml:coverage.xml --junitxml=junit_unit.xml` | Nothing | 15 s | JUnit and coverage XML |
| Held-out evaluation from saved inputs | `.venv/bin/python -m pipelines.evaluate report --policy-probs results/eval_policy_probs_20261119-2159.jsonl` | Nothing | Seconds | `results/eval_summary_<time>.md` (identical to the committed one apart from the time) |
| Integration tests | `PYTEST_ADDOPTS=--junitxml=junit_integration.xml make test-integration` | Docker | 1 min | JUnit XML |
| End-to-end tests | `PYTEST_ADDOPTS=--junitxml=junit_e2e.xml make e2e` | Docker | 2 min first build | JUnit XML |
| Router overhead | `make p1` | Docker | 2 min | `results/p1_load_<time>.md` |
| Start, modes, overload, recovery | `make s1` | Docker | 2 min | `results/s1_compose_summary.md` |
| Privacy canary | `make s3` | Docker | 5 min | `results/s3_canary_summary.md` |
| Real stack | `make real-up`, then `make real-ask` | Ollama, API key | 2 min, < $0.01 | Console |
| Lifecycle | `make lifecycle-demo` | Real stack | 1 min, < $0.01 | `results/lifecycle_demo_<time>.md` |
| Backup and restore | `make restore-test` | Running stack | Seconds | `results/backup_restore_<time>.md` |
| Live replay of the test split | `.venv/bin/python smoke/replay_live.py` | Real stack | 17 min, about $0.65 | `results/live_replay_test_<time>.md` and `.jsonl` |
| Prompt-injection set | `.venv/bin/python smoke/replay_live.py --set injection` (rebuild the set with `.venv/bin/python -m pipelines.make_injection_set`) | Real stack | 2 min, about $0.11 | `results/live_replay_injection_<time>.md` and `.jsonl` |
| Paired analysis of the live replays (SC-6, §3.7) | `.venv/bin/python results/validation/2026-12-07/live_replay_analysis.py` ([script][v-analysis-py]) | The two live replay files | Seconds | Console ([output][v-analysis]) |
| Junior latency and throughput | `.venv/bin/python exp1_juniors/run_exp1.py load --pair gemma3:12b phi4:14b --levels 1 4 --n 100` | Ollama | 3 min | `results/exp1_load_summary_<time>.md` |
| Memory | `ollama ps; docker stats --no-stream` | Real stack | Seconds | Console |
| Security scans | `make audit` (gitleaks via `brew install gitleaks`) | Nothing | 1 min | Console; passes with the accepted advisories of §4.4 ignored, as in CI |
| Classifier baseline | `.venv/bin/pip install scikit-learn==1.9.1 scipy==1.18.1 numpy==2.5.4`, then `.venv/bin/python -m pipelines.classifier_baseline` | Internet once (public CSV, checksummed) | 2 min | `results/classifier_baseline_<date>.md` and `.json` (identical numbers on every run) |
| Availability | `caffeinate -i .venv/bin/python smoke/availability.py --hours 3` | Running stack | The window you choose | `results/availability_<time>.md` and `.jsonl` |

**Existing deployments only:** a database created by mlflow 3.17.2 must be migrated once before
the 3.18.0 MLflow server starts; the commands, with a backup first, are in
[`dependency-audit.md`][audit-doc]. A fresh clone needs nothing.

The commands used for this record, with output saved to `results/validation/2026-12-07/`, are the
same with `| tee` added. Re-running the senior answers (`make eval-seniors`) costs about $2 and
gives slightly different answers, because the senior is not deterministic.

[repo]: https://github.com/fatimabolehyool-cmd/llm-cost-router/tree/v1.1.1
[ci-pr]: https://github.com/fatimabolehyool-cmd/llm-cost-router/pull/26
[ci-checks]: https://github.com/fatimabolehyool-cmd/llm-cost-router/pull/26/checks
[v-billing]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-07/console_billing.png
[v-invoices]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-07/console_invoice_history.png
[data]: https://github.com/fatimabolehyool-cmd/llm-cost-router/tree/v1.1.1/data/replay
[r-results]: https://github.com/fatimabolehyool-cmd/llm-cost-router/tree/v1.1.1/results
[v-linux]: https://github.com/fatimabolehyool-cmd/llm-cost-router/tree/v1.1.1/results/validation/2026-12-06-linux
[v-env]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-07/environment.txt
[v-junit-unit]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-07/junit_unit.xml
[v-unit]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-07/unit_coverage.txt
[v-cov]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-07/coverage.xml
[v-junit-int]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-07/junit_integration.xml
[v-junit-e2e]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-07/junit_e2e.xml
[v-real-ask]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-07/real_ask.txt
[v-memory]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-07/memory.txt
[v-audit]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-07/audit.txt
[v-gitleaks]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-07/gitleaks.txt
[v-spend0]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-07/spend_before_replay.txt
[v-spend1]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-07/spend_after_replay.txt
[v-lifecycle]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/lifecycle_demo_20261207-1009.md
[v-p1]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/p1_load_20261207-0959.md
[v-e1b]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/exp1_load_summary_20261207-1036.md
[v-restore]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/backup_restore_20261207-1009.md
[l-junit]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-06-linux/junit_unit.xml
[l-unit]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-06-linux/unit_coverage.txt
[l-cov-all]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-06-linux/coverage_all_modules.txt
[l-repro]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-06-linux/eval_reproduction.txt
[l-fr17]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-06-linux/fr17_policy_on_flagged_categories.md
[v-live]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/live_replay_test_20261207-1016.md
[v-live-inj]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/live_replay_injection_20261207-1014.md
[v-analysis]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-07/live_replay_analysis.txt
[v-analysis-py]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-07/live_replay_analysis.py
[replay]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/smoke/replay_live.py
[mis]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/pipelines/make_injection_set.py
[d-inj]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/data/injection_v1.jsonl
[revalidate]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/pipelines/revalidate.py#L139
[t-replay-live]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_replay_live.py
[t-avail]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_availability.py
[t-cb]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_classifier_baseline.py
[avail]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/smoke/availability.py
[cb]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/pipelines/classifier_baseline.py
[r-cb]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/classifier_baseline_2026-12-06.md
[l-audit-before]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-06-linux/pip_audit_before_upgrade.txt
[l-audit-after]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-06-linux/pip_audit_after_upgrade.txt
[l-mlflow-fix]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-06-linux/mlflow_fix_location.txt
[v-dbup]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/validation/2026-12-07/mlflow_db_upgrade.txt
[v-avail]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/availability_20261207-1008.md
[t-inj]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_make_injection_set.py
[r-eval]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/eval_summary_20261119-2203.md
[r-eval-1728]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/eval_summary_20261112-1728.md
[r-eval-2159]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/eval_summary_20261119-2159.md
[r-curve]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/eval_curve_20261119-2203.csv
[r-opus]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/eval_senior_opus.jsonl
[r-haiku]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/eval_senior_haiku.jsonl
[r-reval-v1]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/revalidate_2026-11-11_v1.json
[r-reval-v2]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/revalidate_2026-11-17_v2.json
[r-reval-dec]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/revalidate_2026-12-07_v2.json
[r-shadow]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/shadow_2026-11-17_run-e1d8cf42_vs_run-81bcb9e0.md
[r-cat]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/category_report_2026-11-14.md
[r-e1b-old]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/exp1_load_summary_20261024-1208.md
[r-e2]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/exp2_summary_20261024-1245.md
[r-e3]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/e3_summary_20261110-1348.md
[r-s1]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/s1_compose_summary.md
[r-s3]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/s3_canary_summary.md
[r-lifecycle-fail]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/results/lifecycle_demo_20261117-2136.md
[t-api]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_api.py
[t-rules]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_router_rules.py
[t-norm]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_normalizer.py
[t-eval]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_evaluate.py
[t-senior]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_anthropic_senior.py
[t-policy]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_policy.py
[t-feat]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_policy_features.py
[t-admin]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_admin.py
[t-audit]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_audit.py
[t-metrics]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_metrics.py
[t-mon]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_monitoring.py
[t-gate]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_release_gate.py
[t-shadow]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_shadow.py
[t-serving]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_serving.py
[t-replay]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_build_replay.py
[t-cat]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_category_report.py
[t-demo]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_demo.py
[t-p1]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/test_p1_load.py
[t-store]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/integration/test_store_pg.py
[t-ret]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/integration/test_retention_pg.py
[t-e2e]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/tests/e2e/test_workflows.py
[s1]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/smoke/s1_compose.py
[p1]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/smoke/p1_load.py
[lifecycle]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/smoke/lifecycle_demo.py
[audit-doc]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/docs/security/dependency-audit.md
[adr7]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/docs/adr/0007-junior-pair-gemma3-12b-and-phi4-14b-chosen-by.md
[adr12]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/docs/adr/0012-no-response-cache-in-this-phase.md
[adr14]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/docs/adr/0014-senior-model-claude-opus-5-5.md
[adr27]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/docs/adr/0027-target-customer-the-help-desk-of-a-uae-bank.md
[adr13]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/docs/adr/0013-junior-concurrency-cap-of-4-overload-returns-503.md
[adr19]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/docs/adr/0019-scalability-claimed-for-one-mac-only.md
[adr20]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/docs/adr/0020-task-types-choice-and-label.md
[adr22]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/docs/adr/0022-re-validation-on-replayed-time-windows.md
[adr28]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/docs/adr/0028-policy-features-v2-with-an-answer-prior.md
[adr35]: https://github.com/fatimabolehyool-cmd/llm-cost-router/blob/v1.1.1/docs/adr/0035-spend-control-in-two-layers.md
