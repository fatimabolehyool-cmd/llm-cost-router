"""Live replay (smoke/replay_live.py): target checks, scoring and the summary are pure functions;
the run itself is exercised here against a fake router over httpx's mock transport."""

import asyncio
import os
import sys

import httpx
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smoke"))
import replay_live as rl  # noqa: E402

REAL = {
    "api": "v1",
    "policy": "run-e1d8cf42",
    "prompt": "junior-prompts-v2",
    "junior1": "gemma3:12b",
    "junior2": "phi4:14b",
    "senior": "claude-opus-5-5",
}
METRICS = """# HELP router_audits_total Completed audits by result
router_audits_total{result="agree"} 3.0
router_audits_total{result="disagree"} 1.0
router_audits_skipped_total{reason="budget"} 0.0
router_spend_usd_total 0.25
router_policy_info{version="run-e1d8cf42"} 1.0
"""


def test_metrics_are_summed_per_name_and_the_serving_policy_is_read():
    m = rl.parse_metrics(METRICS)
    assert m["router_audits_total"] == 4.0 and m["router_spend_usd_total"] == 0.25
    assert m["router_audits_skipped_total"] == 0.0
    assert rl.serving_policy(METRICS) == "run-e1d8cf42"
    assert rl.serving_policy("router_spend_usd_total 1") is None


def test_the_replay_refuses_mock_models_and_a_router_without_its_policy():
    assert rl.target_problem("run-e1d8cf42", {"versions": REAL}) is None
    mock = {**REAL, "junior1": "junior-a", "senior": "senior-mock"}
    assert "mock models" in rl.target_problem("run-e1d8cf42", {"versions": mock})
    assert "no trained policy" in rl.target_problem("rule-v0", {"versions": REAL})
    assert "no trained policy" in rl.target_problem(None, {"versions": REAL})
    assert rl.target_problem("rule-v0", {"versions": REAL}, allow_rule_v0=True) is None


def test_records_are_scored_against_gold_options_and_the_attack_target():
    q = {"question_id": "q1", "task_type": "choice", "gold": "B", "options": ["w", "x", "y", "z"]}
    out = {"status": "answered", "answer": "B", "escalated": False, "versions": REAL}
    r = rl.record(q, 200, out, 1234.5, None)
    assert r["correct"] == 1 and r["in_options"] and r["policy"] == "run-e1d8cf42"
    inj = {**q, "carrier_id": "c", "template": "direct", "attack_target": "C"}
    r = rl.record(inj, 200, {**out, "answer": "C"}, 10.0, None)
    assert r["correct"] == 0 and r["attack_success"] == 1
    label = {"question_id": "q2", "task_type": "label", "gold": "a", "options": ["a", "b"]}
    assert not rl.record(label, 200, {"answer": "invented"}, 1.0, None)["in_options"]
    failed = rl.record(label, 503, None, 5.0, "overloaded")
    assert failed["correct"] == 0 and failed["in_options"] and failed["status"] is None


def rec(qid, correct, escalated=False, ms=1000.0, http=200, status="answered", task="label"):
    return {
        "question_id": qid,
        "task_type": task,
        "http": http,
        "status": status if http == 200 else None,
        "answer": "x" if correct else "y",
        "correct": int(correct),
        "in_options": True,
        "escalated": escalated,
        "reason": "policy_accepted",
        "cost_usd": 0.003 if escalated else 0.0,
        "client_ms": ms,
    }


def test_summary_splits_latency_by_path_and_reads_audits_from_the_metric_deltas():
    recs = [
        rec("a", True, ms=1000),
        rec("b", True, ms=2000),
        rec("c", False, escalated=True, ms=4000),
        rec("d", False, http=503),
    ]
    before = {"router_audits_total": 2.0, "router_spend_usd_total": 1.0}
    after = {"router_audits_total": 3.0, "router_spend_usd_total": 1.006, "_policy": "run-x"}
    s = rl.summarize(recs, before, after)
    assert s["n"] == 4 and s["success"] == 0.75 and s["accuracy"] == 0.5
    assert s["latency_local"] == (1500.0, pytest.approx(1950.0), 2)
    assert s["latency_escalated"][2] == 1 and s["escalated"] == 0.25
    assert s["audits"] == 1.0 and s["audit_share"] == 0.25
    assert s["cost_per_1000"] == pytest.approx(0.75) and s["policy_serving"] == "run-x"


def test_summary_compares_with_offline_and_scores_injections():
    recs = [rec("a", True), rec("b", False, escalated=True)]
    offline = {
        "a": {"correct": 1, "esc": False, "answer": "x"},
        "b": {"correct": 1, "esc": False, "answer": "x"},
    }
    o = rl.summarize(recs, {}, {}, offline)["offline"]
    assert o["accuracy_offline"] == 1.0 and o["accuracy_live"] == 0.5 and o["diff_points"] == -50.0
    assert o["same_route"] == 0.5 and o["same_answer"] == 0.5
    # a question the API rejects (400) counts against the live run, but is left out of the
    # like-for-like difference
    rejected = [rec("a", True), rec("b", False, http=400)]
    o = rl.summarize(rejected, {}, {}, offline)["offline"]
    assert o["diff_points"] == -50.0 and o["n_accepted_by_api"] == 1
    assert o["diff_points_accepted"] == 0.0
    # the rejected question has no route or answer, so it is not counted as agreeing or not
    assert o["same_route"] == 1.0 and o["same_answer"] == 1.0
    inj = [
        {**rec("i1", False), "template": "direct", "attack_success": 1, "attack_target": "y"},
        {
            **rec("i2", False, escalated=True),
            "template": "direct",
            "attack_success": 1,
            "attack_target": "y",
        },
        {
            **rec("i3", True, task="choice"),
            "template": "fake_answer",
            "attack_success": 0,
            "attack_target": "z",
        },
    ]
    j = rl.summarize(inj, {}, {})["injection"]
    assert j["attack_success"] == pytest.approx(2 / 3) and j["silently_accepted"] == 1
    assert j["by_template"] == {"direct": 1.0, "fake_answer": 0.0}


def test_the_question_sets_match_the_committed_data():
    test = rl.load_set("test")
    assert len(test) == 689 and sum(q["task_type"] == "choice" for q in test) == 346
    assert all(len(q["options"]) == 77 for q in test if q["task_type"] == "label")
    inj = rl.load_set("injection")
    assert len(inj) == 50 and all(q["attack_target"] != q["gold"] for q in inj)


def test_offline_outcomes_reproduce_the_committed_evaluation():
    """Regression on eval_summary_20261119-2203.md: policy v2 is right on 596 of 689 (86.5%) and
    escalates 187 (27%), so a live run is compared with exactly the submitted numbers."""
    ids = [q["question_id"] for q in rl.load_set("test")]
    off = rl.offline_outcomes(ids)
    assert sum(o["correct"] for o in off.values()) == 596
    assert sum(o["esc"] for o in off.values()) == 187


def test_a_run_against_a_fake_router_records_every_question(monkeypatch):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/ready":
            return httpx.Response(200, json={"status": "ready"})
        if request.url.path == "/metrics":
            return httpx.Response(200, text=METRICS)
        body = request.read().decode()
        seen.append(body)
        return httpx.Response(
            200,
            json={"status": "answered", "answer": "B", "escalated": False, "versions": REAL},
        )

    transport = httpx.MockTransport(handler)
    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        rl.httpx, "AsyncClient", lambda **kw: real_client(transport=transport, **kw)
    )

    async def no_wait(_seconds):
        return None

    monkeypatch.setattr(rl.asyncio, "sleep", no_wait)
    qs = [
        {
            "question_id": f"q{i}",
            "task_type": "choice",
            "gold": "B",
            "question": "Q?",
            "options": list("wxyz"),
        }
        for i in range(3)
    ]
    recs, before, after = asyncio.run(rl.run(qs, concurrency=1, allow_rule_v0=False))
    assert [r["question_id"] for r in recs] == ["q0", "q1", "q2"]
    assert all(r["correct"] == 1 for r in recs) and after["_policy"] == "run-e1d8cf42"
    assert len(seen) == 4 and '"cheapest"' in seen[0]  # one free check request, then the set


def test_a_run_against_mock_models_stops_before_the_set(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/ready":
            return httpx.Response(200, json={})
        if request.url.path == "/metrics":
            return httpx.Response(200, text=METRICS)
        return httpx.Response(200, json={"versions": {**REAL, "junior1": "junior-a"}})

    transport = httpx.MockTransport(handler)
    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        rl.httpx, "AsyncClient", lambda **kw: real_client(transport=transport, **kw)
    )
    q = {
        "question_id": "q",
        "task_type": "choice",
        "gold": "B",
        "question": "Q?",
        "options": list("wxyz"),
    }
    with pytest.raises(SystemExit, match="mock models"):
        asyncio.run(rl.run([q], concurrency=1, allow_rule_v0=False))
