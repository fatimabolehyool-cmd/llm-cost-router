# FR-17: how policy v2 treats the always-escalate categories

Test split, agreed Banking77 answers, champion policy v2 (threshold from the saved probabilities). Inputs are committed files; no model or API call. Run from the repository root:

```python
import json
import sys

sys.path.insert(0, ".")
from common.splits import split_of

rows = [json.loads(x) for x in open("data/replay/pool_v1.jsonl")]
probs, thr = {}, None
for x in open("results/eval_policy_probs_20261119-2159.jsonl"):
    d = json.loads(x)
    probs[d["question_id"]], thr = d["p_correct"], d["threshold"]
flagged = {  # results/category_report_2026-11-14.md, chosen on the release split
    "transfer_not_received_by_recipient", "exchange_rate", "transfer_timing",
    "verify_my_identity", "transfer_fee_charged",
}
agreed = [r for r in rows if split_of(r["group"]) == "test" and r["task_type"] == "label" and r["agreed"]]
for name, group in (("flagged", [r for r in agreed if r["j1_answer"] in flagged]),
                    ("other", [r for r in agreed if r["j1_answer"] not in flagged])):
    esc = [r for r in group if probs[r["question_id"]] < thr]
    wrong = [r for r in group if not r["junior_correct"]]
    caught = [r for r in esc if not r["junior_correct"]]
    print(f"{name}: agreed {len(group)}, wrong {len(wrong)}, escalated by policy v2 {len(esc)} "
          f"({len(esc)/len(group):.1%}), wrong answers caught {len(caught)} of {len(wrong)}")
```

Output (6 Dec 2026, Linux, Python 3.12):

```
flagged: agreed 38, wrong 16, escalated by policy v2 17 (44.7%), wrong answers caught 6 of 16
other: agreed 199, wrong 26, escalated by policy v2 9 (4.5%), wrong answers caught 4 of 26
```

Reading: the always-escalate list (FR-17) would escalate every agreed answer in the five flagged categories. Policy v2, which replaced the list (ADR-28), escalates about ten times more often in those categories than elsewhere, but still accepts 10 of their 16 wrong answers.
