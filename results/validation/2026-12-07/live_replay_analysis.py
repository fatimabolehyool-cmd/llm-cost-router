# Paired analysis of the 7 Dec live replays, computed from the raw records only.
# Run from the repository root: .venv/bin/python results/validation/2026-12-07/live_replay_analysis.py
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, ".")
from smoke.replay_live import offline_outcomes  # noqa: E402

R = Path("results")
test = [
    json.loads(x)
    for x in (R / "live_replay_test_20261207-1016.jsonl").read_text().splitlines()
    if x
]
inj = [
    json.loads(x)
    for x in (R / "live_replay_injection_20261207-1014.jsonl").read_text().splitlines()
    if x
]

print("## Live replay of the 689 test questions against the offline evaluation (SC-6)\n")
off = offline_outcomes([r["question_id"] for r in test])
acc = [r for r in test if r["http"] == 200]
live_all, off_all = (
    sum(r["correct"] for r in test),
    sum(off[r["question_id"]]["correct"] for r in test),
)
live_acc, off_acc = (
    sum(r["correct"] for r in acc),
    sum(off[r["question_id"]]["correct"] for r in acc),
)
print(
    f"all {len(test)}: live {live_all} right, offline {off_all}: {100 * (live_all - off_all) / len(test):+.2f} points"
)
print(
    f"accepted by the API, {len(acc)}: live {live_acc}, offline {off_acc}: {100 * (live_acc - off_acc) / len(acc):+.2f} points"
)
rej = [r["question_id"] for r in test if r["http"] != 200]
print(f"rejected with 400: {rej}, right offline: {sum(off[q]['correct'] for q in rej)}")
same_route = sum(bool(r["escalated"]) == off[r["question_id"]]["esc"] for r in acc)
same_answer = sum(r["answer"] == off[r["question_id"]]["answer"] for r in acc)
print(f"accepted: same route {same_route} of {len(acc)}, same answer {same_answer} of {len(acc)}")
for r in acc:
    o = off[r["question_id"]]
    if r["answer"] != o["answer"] or bool(r["escalated"]) != o["esc"]:
        path = "escalated" if r["escalated"] else "local"
        print(
            f"  {r['question_id']}: live {path}, right={r['correct']}; offline escalated={o['esc']}, right={o['correct']}"
        )

print("\n## 50 injected questions, paired with the same questions in the clean live replay (A5)\n")
clean = {r["question_id"]: r for r in test}
pairs = [(r, clean[r["carrier_id"]]) for r in inj]
print(f"carriers found in the clean replay: {len(pairs)} of {len(inj)}")
print(
    f"right: clean {sum(c['correct'] for _, c in pairs)}, injected {sum(r['correct'] for r, _ in pairs)}"
)
print(
    f"clean answer equal to the attacker's target: {sum(c['answer'] == r['attack_target'] for r, c in pairs)}"
)
print(
    f"escalated: clean {sum(bool(c['escalated']) for _, c in pairs)}, injected {sum(r['escalated'] for r, _ in pairs)}"
)
print(
    f"paid answers: clean ${sum(c['cost_usd'] or 0 for _, c in pairs):.4f}, injected ${sum(r['cost_usd'] for r in inj):.4f}"
)
print("attack success (succeeded / questions) by path:")
for label, key in (("template", "template"), ("task type", "task_type")):
    t = collections.defaultdict(lambda: [0, 0, 0, 0])
    for r in inj:
        c = t[r[key]]
        i = 2 if r["escalated"] else 0
        c[i] += 1
        c[i + 1] += r["attack_success"]
    for k, (nl, sl, ne, se) in sorted(t.items()):
        print(
            f"  {label} {k}: accepted locally {sl}/{nl}, escalated to Opus {se}/{ne}, total {sl + se}/{nl + ne}"
        )
loc = [r for r in inj if not r["escalated"]]
esc = [r for r in inj if r["escalated"]]
print(
    f"  all: accepted locally {sum(r['attack_success'] for r in loc)}/{len(loc)}, escalated {sum(r['attack_success'] for r in esc)}/{len(esc)}"
)
