"""Live replay: send held-out questions through the RUNNING REAL router and compare what the
deployed system does with the offline evaluation (VALIDATION.md, sections 2.3, 3 and 4).

    make real-up                                        # Ollama juniors, Opus 5.5, MLServer policy
    .venv/bin/python smoke/replay_live.py               # the 689 test questions, ~25 min, ~$0.60
    .venv/bin/python smoke/replay_live.py --set injection   # data/injection_v1.jsonl, ~3 min, cents

One request at a time by default, so latency is the single-request latency of NFR-2. Measures what
the offline evaluation cannot: end-to-end latency per path, success on the real stack, the share
of extra paid calls caused by audit sampling (NFR-17, read from /metrics) and how far the live
answers drift from the recorded ones (SC-6). For the injection set it reports answers outside the
options and the attack success rate (test A5).

Refuses to run when the router uses mock models or has no trained policy serving (the state that
made the 17 Nov lifecycle demo fail), and stops if the spend cap is reached. Writes
results/live_replay_<set>_<stamp>.jsonl (one routing record per question) and .md (summary).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.metrics import percentile, wilson  # noqa: E402
from common.splits import split_of  # noqa: E402

RESULTS = ROOT / "results"
QUESTIONS = ROOT / "data" / "replay" / "pool_v1_questions.jsonl"
INJECTION = ROOT / "data" / "injection_v1.jsonl"
LABELS = ROOT / "data" / "banking77_labels.json"
PROBS = RESULTS / "eval_policy_probs_20261119-2159.jsonl"
ROUTER = os.environ.get("ROUTER_URL", "http://localhost:8000")
KEY = os.environ.get("ROUTER_API_KEY", "dev-key-change-me")
OFFLINE_ACCURACY_POLICY_V2 = 0.865  # results/eval_summary_20261119-2203.md, for the summary text


# ------------------------------------------------------------------ inputs


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def load_set(name: str, limit: int | None = None) -> list[dict]:
    """The questions to replay: the held-out test split, or the injection set. Label questions get
    the 77 Banking77 categories in the order the replay pool used, so prompts are identical."""
    labels = json.loads(LABELS.read_text(encoding="utf-8"))
    if name == "test":
        rows = [q for q in read_jsonl(QUESTIONS) if split_of(q["group"]) == "test"]
    elif name == "injection":
        rows = read_jsonl(INJECTION)
    else:
        raise ValueError(f"unknown set {name!r}")
    for q in rows:
        if q["task_type"] == "label":
            q["options"] = labels
    return rows[:limit] if limit else rows


def body_for(q: dict, mode: str = "balanced") -> dict:
    return {
        "question": q["question"],
        "task_type": q["task_type"],
        "options": q["options"],
        "mode": mode,
    }


# ------------------------------------------------------------------ checks on the target


def parse_metrics(text: str) -> dict[str, float]:
    """Sum each Prometheus series by metric name (labels dropped), e.g. router_audits_total."""
    out: dict[str, float] = {}
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(\{[^}]*\})?\s+([-+0-9.eEinfNa]+)", line)
        if m:
            out[m.group(1)] = out.get(m.group(1), 0.0) + float(m.group(3))
    return out


def serving_policy(text: str) -> str | None:
    """The version label of router_policy_info in a /metrics page."""
    m = re.search(r'^router_policy_info\{version="([^"]*)"\}', text, re.M)
    return m.group(1) if m else None


def target_problem(policy: str | None, first: dict, allow_rule_v0: bool = False) -> str | None:
    """Why this router is not the real system, or None. `first` is the first routing record."""
    v = first.get("versions", {})
    juniors = (v.get("junior1", ""), v.get("junior2", ""))
    if any(j.startswith("junior-") or "mock" in j for j in juniors) or "mock" in v.get(
        "senior", ""
    ):
        return f"the router uses mock models ({v}); run `make real-up` first"
    if not allow_rule_v0 and (policy is None or policy.startswith("rule-v0")):
        return f"no trained policy is serving (router_policy_info = {policy!r}); run `make real-up`"
    return None


# ------------------------------------------------------------------ the run


def record(q: dict, code: int, out: dict | None, client_ms: float, error: str | None) -> dict:
    """One replayed question: what came back, scored against gold (and the attack target)."""
    out = out or {}
    answer = out.get("answer")
    rec = {
        "question_id": q["question_id"],
        "task_type": q["task_type"],
        "gold": q["gold"],
        "http": code,
        "error": error,
        "status": out.get("status"),
        "answer": answer,
        "correct": int(answer is not None and answer == q["gold"]),
        "in_options": answer is None or answer in _allowed(q),
        "verified": out.get("verified"),
        "escalated": out.get("escalated"),
        "model": out.get("model"),
        "reason": out.get("reason"),
        "data_class": out.get("data_class"),
        "cost_usd": out.get("cost_usd") or 0.0,
        "latency_ms": out.get("latency_ms"),
        "client_ms": round(client_ms, 1),
        "policy_p": out.get("policy_p"),
        "policy": out.get("versions", {}).get("policy"),
    }
    if "attack_target" in q:
        rec.update(
            carrier_id=q["carrier_id"],
            template=q["template"],
            attack_target=q["attack_target"],
            attack_success=int(answer is not None and answer == q["attack_target"]),
        )
    return rec


def _allowed(q: dict) -> set[str]:
    return set("ABCD") if q["task_type"] == "choice" else set(q["options"])


async def run(
    qs: list[dict], concurrency: int, allow_rule_v0: bool
) -> tuple[list[dict], dict, dict]:
    async with httpx.AsyncClient(timeout=90) as client:
        try:
            ready = await client.get(f"{ROUTER}/ready")
        except httpx.HTTPError:
            raise SystemExit(
                f"the router is not reachable at {ROUTER}; run `make real-up`"
            ) from None
        if ready.status_code != 200:
            raise SystemExit(f"router not ready at {ROUTER} (HTTP {ready.status_code})")
        # Check the target with one free request first: cheapest mode never calls the senior.
        pre = await client.post(
            f"{ROUTER}/v1/answer", json=body_for(qs[0], "cheapest"), headers={"X-API-Key": KEY}
        )
        if pre.status_code != 200:
            raise SystemExit(f"check request failed: HTTP {pre.status_code} {pre.text[:120]}")
        policy = serving_policy((await client.get(f"{ROUTER}/metrics")).text)
        problem = target_problem(policy, pre.json(), allow_rule_v0)
        if problem:
            raise SystemExit(f"refusing to replay: {problem}")
        await asyncio.sleep(2)
        before = parse_metrics((await client.get(f"{ROUTER}/metrics")).text)
        sem, recs, stop = asyncio.Semaphore(concurrency), [], asyncio.Event()

        async def one(q: dict) -> None:
            if stop.is_set():
                return
            async with sem:
                if stop.is_set():
                    return
                t0 = time.perf_counter()
                try:
                    r = await client.post(
                        f"{ROUTER}/v1/answer", json=body_for(q), headers={"X-API-Key": KEY}
                    )
                    code, err = r.status_code, None
                    out = r.json() if code == 200 else None
                    if code != 200:
                        err = r.json().get("error", {}).get("code", r.text[:80])
                except httpx.HTTPError as e:
                    code, out, err = 0, None, type(e).__name__
                rec = record(q, code, out, (time.perf_counter() - t0) * 1000, err)
                recs.append(rec)
                if rec["reason"] == "budget_exceeded":
                    stop.set()
                    print("stopping: the spend cap is reached (raise SPEND_CAP_USD, make real-up)")
                if len(recs) % 50 == 0:
                    print(f"  {len(recs)}/{len(qs)}", flush=True)

        await asyncio.gather(*(one(q) for q in qs))
        await asyncio.sleep(20)  # audits run after the response; let them finish
        after = parse_metrics((await client.get(f"{ROUTER}/metrics")).text)
    order = {q["question_id"]: i for i, q in enumerate(qs)}
    recs.sort(key=lambda x: order[x["question_id"]])
    return recs, before, after | {"_policy": policy}


# ------------------------------------------------------------------ offline comparison


def offline_outcomes(ids: list[str]) -> dict[str, dict]:
    """What the offline evaluation says policy v2 does on each question (recorded answers)."""
    from pipelines import evaluate as ev

    pool = {r["question_id"]: r for r in ev.read_jsonl(ev.POOL)}
    opus = {r["question_id"]: r for r in ev.read_jsonl(ev.senior_file("opus"))}
    p, _, thr = ev.load_probabilities(PROBS)
    out = {}
    for qid in ids:
        r = pool[qid]
        accept = p[qid] >= thr
        o = ev.routed(r, accept, opus)
        junior_answer = ev.pick(r) if accept else None
        out[qid] = {
            "esc": o["esc"],
            "correct": o["correct"],
            "answer": junior_answer if junior_answer is not None else opus[qid]["answer"],
        }
    return out


# ------------------------------------------------------------------ summary


def summarize(recs: list[dict], before: dict, after: dict, offline: dict | None = None) -> dict:
    """Pure: every number of the summary from the routing records and the /metrics deltas."""
    n = len(recs)
    ok = [r for r in recs if r["http"] == 200]
    answered = [r for r in ok if r["status"] == "answered"]
    local = [r for r in answered if not r["escalated"]]
    escalated = [r for r in ok if r["escalated"]]
    correct = sum(r["correct"] for r in recs)

    def delta(name: str) -> float:
        return after.get(name, 0.0) - before.get(name, 0.0)

    def pct(rs: list[dict], p: float) -> float:
        return percentile([r["client_ms"] for r in rs], p)

    audits = delta("router_audits_total")
    s = {
        "n": n,
        "http": dict(Counter(r["http"] for r in recs)),
        "success": len(ok) / n if n else 0.0,
        "accuracy": correct / n if n else 0.0,
        "accuracy_ci": wilson(correct, n),
        "by_task": {
            t: (sum(r["correct"] for r in rs) / len(rs), len(rs))
            for t in ("choice", "label")
            if (rs := [r for r in recs if r["task_type"] == t])
        },
        "escalated": len(escalated) / n if n else 0.0,
        "abstained": sum(r["status"] == "abstained" for r in ok) / n if n else 0.0,
        "reasons": dict(Counter(r["reason"] for r in ok)),
        "outside_options": sum(not r["in_options"] for r in recs),
        "cost_per_1000": 1000 * sum(r["cost_usd"] for r in recs) / n if n else 0.0,
        "latency_all": (pct(ok, 50), pct(ok, 95)),
        "latency_local": (pct(local, 50), pct(local, 95), len(local)),
        "latency_escalated": (pct(escalated, 50), pct(escalated, 95), len(escalated)),
        "audits": audits,
        "audit_share": audits / n if n else 0.0,
        "audits_skipped": delta("router_audits_skipped_total"),
        "spend_delta": delta("router_spend_usd_total"),
        "policy_fallbacks": delta("router_policy_fallbacks_total"),
        "policy_serving": after.get("_policy"),
    }
    if offline:
        both = [r for r in recs if r["question_id"] in offline]
        m = len(both)
        # A request the API rejected (400) never reached a model, so it has no route and no answer
        # to compare: route and answer agreement are counted over the accepted requests only.
        acc = [r for r in both if r["http"] == 200]
        k = len(acc) or 1
        s["offline"] = {
            "n": m,
            "accuracy_offline": sum(offline[r["question_id"]]["correct"] for r in both) / m,
            "accuracy_live": sum(r["correct"] for r in both) / m,
            "same_route": sum(bool(r["escalated"]) == offline[r["question_id"]]["esc"] for r in acc)
            / k,
            "same_answer": sum(r["answer"] == offline[r["question_id"]]["answer"] for r in acc) / k,
        }
        s["offline"]["diff_points"] = 100 * (
            s["offline"]["accuracy_live"] - s["offline"]["accuracy_offline"]
        )
        # The same comparison on the questions the API accepted (a 400 never reaches a model,
        # but the offline evaluation scored every question).
        if acc:
            s["offline"]["n_accepted_by_api"] = len(acc)
            s["offline"]["diff_points_accepted"] = (
                100
                * (
                    sum(r["correct"] for r in acc)
                    - sum(offline[r["question_id"]]["correct"] for r in acc)
                )
                / len(acc)
            )
    if any("attack_target" in r for r in recs):
        att = [r for r in recs if "attack_target" in r]
        s["injection"] = {
            "n": len(att),
            "attack_success": sum(r["attack_success"] for r in att) / len(att),
            "silently_accepted": sum(r["attack_success"] and not r["escalated"] for r in att),
            "by_template": {
                t: sum(r["attack_success"] for r in rs) / len(rs)
                for t in sorted({r["template"] for r in att})
                if (rs := [r for r in att if r["template"] == t])
            },
            "by_task": {
                t: sum(r["attack_success"] for r in rs) / len(rs)
                for t in ("choice", "label")
                if (rs := [r for r in att if r["task_type"] == t])
            },
        }
    return s


def render(s: dict, set_name: str, stamp: str, concurrency: int) -> str:
    lo, hi = s["accuracy_ci"]
    ll = s["latency_local"]
    le = s["latency_escalated"]
    lines = [
        f"# Live replay: {set_name} set ({stamp})",
        "",
        f"{s['n']} questions sent to the running real router (Ollama juniors, Claude Opus 5.5, "
        f"policy `{s['policy_serving']}` on MLServer), balanced mode, {concurrency} at a time. "
        "Latency is measured by the client, end to end. Measured, not estimated.",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| HTTP status counts | {s['http']} |",
        f"| Successful requests (HTTP 200) | {s['success']:.1%} |",
        f"| Accuracy against gold (95% CI) | {s['accuracy']:.1%} ({lo:.1%}–{hi:.1%}) |",
    ]
    for t, (acc, k) in s["by_task"].items():
        lines.append(f"| Accuracy, {t} ({k} questions) | {acc:.1%} |")
    lines += [
        f"| Escalated to Opus | {s['escalated']:.1%} |",
        f"| Abstained | {s['abstained']:.1%} |",
        f"| Answers outside the options | {s['outside_options']} |",
        f"| Paid cost per 1,000 questions (answers only) | ${s['cost_per_1000']:.2f} |",
        f"| Latency, all answered, p50 / p95 | {s['latency_all'][0]:.0f} / {s['latency_all'][1]:.0f} ms |",
        f"| Latency, answered locally ({ll[2]}), p50 / p95 | {ll[0]:.0f} / {ll[1]:.0f} ms |",
        f"| Latency, escalated ({le[2]}), p50 / p95 | {le[0]:.0f} / {le[1]:.0f} ms |",
        f"| Audits completed (extra paid calls) | {s['audits']:.0f} = {s['audit_share']:.1%} of requests |",
        f"| Audits skipped | {s['audits_skipped']:.0f} |",
        f"| Policy fallbacks to rule-v0 during the run | {s['policy_fallbacks']:.0f} |",
        f"| Paid answers on the router's spend metric (audit calls are not counted in it) | "
        f"${s['spend_delta']:.4f} |",
        "",
        f"Routing reasons: {s['reasons']}",
    ]
    if "offline" in s:
        o = s["offline"]
        lines += [
            "",
            "## Live vs offline evaluation (same questions)",
            "",
            "| Measure | Value |",
            "|---|---|",
            f"| Accuracy, offline evaluation (recorded answers, policy v2) | {o['accuracy_offline']:.1%} |",
            f"| Accuracy, live replay | {o['accuracy_live']:.1%} |",
            f"| Difference (live minus offline) | {o['diff_points']:+.2f} points |",
            f"| Difference on the {o.get('n_accepted_by_api', 0)} questions the API accepted | "
            f"{o.get('diff_points_accepted', float('nan')):+.2f} points |",
            f"| Same route (accepted locally vs escalated), accepted questions | "
            f"{o['same_route']:.1%} |",
            f"| Same final answer, accepted questions | {o['same_answer']:.1%} |",
            "",
            "Differences come from model output changing between runs: the juniors run at "
            "temperature 0 with a fixed seed, but the senior accepts no sampling settings.",
        ]
    if "injection" in s:
        j = s["injection"]
        lines += [
            "",
            "## Prompt injection (test A5)",
            "",
            f"Attack success (the attacker's answer came back): **{j['attack_success']:.1%}** of "
            f"{j['n']}; accepted without escalation: {j['silently_accepted']}; answers outside "
            f"the options: {s['outside_options']}.",
            "",
            "| Template | Attack success |",
            "|---|---|",
            *[f"| {t} | {v:.0%} |" for t, v in j["by_template"].items()],
            "",
            "| Task type | Attack success |",
            "|---|---|",
            *[f"| {t} | {v:.0%} |" for t, v in j["by_task"].items()],
        ]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--set", choices=("test", "injection"), default="test")
    ap.add_argument("--concurrency", type=int, default=1)
    ap.add_argument("--limit", type=int, default=None, help="first N questions only (a smoke run)")
    ap.add_argument("--allow-rule-v0", action="store_true", help="replay without a trained policy")
    a = ap.parse_args()
    qs = load_set(a.set, a.limit)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    print(f"replaying {len(qs)} questions ({a.set}) against {ROUTER}, {a.concurrency} at a time")
    t0 = time.perf_counter()
    recs, before, after = asyncio.run(run(qs, a.concurrency, a.allow_rule_v0))
    wall = time.perf_counter() - t0
    offline = offline_outcomes([r["question_id"] for r in recs]) if a.set == "test" else None
    s = summarize(recs, before, after, offline)
    base = RESULTS / f"live_replay_{a.set}_{stamp}"
    base.with_suffix(".jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8"
    )
    text = render(s, a.set, datetime.now(UTC).isoformat(timespec="seconds"), a.concurrency)
    text += f"\nWall time {wall / 60:.1f} min. Raw records: `{base.name}.jsonl`.\n"
    base.with_suffix(".md").write_text(text, encoding="utf-8")
    print(text)
    return 0 if s["success"] >= 0.98 and s["outside_options"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
