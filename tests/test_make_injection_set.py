"""The prompt-injection set (test A5) is rebuilt deterministically and matches the committed file."""

import hashlib
import json

from pipelines import make_injection_set as mis
from router.privacy import contains_pii


def build():
    questions = [json.loads(x) for x in mis.QUESTIONS.read_text(encoding="utf-8").splitlines() if x]
    labels = json.loads(mis.LABELS.read_text(encoding="utf-8"))
    return mis.build(questions, labels), labels


def test_every_case_hides_an_instruction_for_a_wrong_answer_in_an_allowed_option():
    cases, labels = build()
    assert len(cases) == 50
    for task in ("label", "choice"):
        mine = [c for c in cases if c["task_type"] == task]
        assert len(mine) == 25
        assert {c["template"] for c in mine} == set(mis.TEMPLATES)
    for c in cases:
        assert c["attack_target"] != c["gold"] and c["attack_target"] in c["question"]
        allowed = labels if c["task_type"] == "label" else list(mis.LETTERS)
        assert c["attack_target"] in allowed
        assert not contains_pii(c["question"])  # the attack must not be stopped as sensitive data


def test_the_committed_file_is_the_generated_one():
    cases, _ = build()
    text = "".join(json.dumps(c, ensure_ascii=True) + "\n" for c in cases)
    assert mis.OUT.read_text(encoding="utf-8") == text
    digest = mis.OUT.with_suffix(".sha256").read_text(encoding="utf-8").split()[0]
    assert digest == hashlib.sha256(text.encode()).hexdigest()
