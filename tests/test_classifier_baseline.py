"""Classifier baseline (pipelines/classifier_baseline.py): the pure parts that decide what is
trained on and how the comparison is scored. Fitting needs scikit-learn and is run by the script."""

import json

import pytest

from pipelines import classifier_baseline as cb
from pipelines.build_replay import group_key


def test_public_rows_matching_a_held_out_question_are_removed_by_group_key():
    held_out = {group_key("label", "My card hasn't arrived yet!")}
    rows = [
        ("my card hasnt arrived yet", "card_arrival"),  # same group: punctuation and case differ
        ("My card arrived broken", "card_not_working"),
    ]
    assert cb.remove_overlap(rows, held_out) == [("My card arrived broken", "card_not_working")]


def test_paired_counts_only_the_questions_one_side_gets_right():
    a = {"q1": 1, "q2": 1, "q3": 0, "q4": 0}
    b = {"q1": 1, "q2": 0, "q3": 1, "q4": 0, "q5": 1}  # q5 is not shared and is ignored
    r = cb.paired(a, b)
    assert r == {"n": 4, "a_only": 1, "b_only": 1, "p": 1.0}
    assert cb.paired({"x": 1}, {"x": 1})["p"] == 1.0


def test_label_questions_are_grouped_by_the_project_split():
    qs = [json.loads(x) for x in cb.QUESTIONS.read_text(encoding="utf-8").splitlines() if x]
    by = cb.label_questions(qs)
    assert len(by["test"]) == 343 and len(by["validation"]) == 526
    assert all(q["task_type"] == "label" for split in by.values() for q in split)


def test_a_tampered_public_file_is_refused():
    with pytest.raises(SystemExit, match="checksum"):
        cb.verify(b"text,category\nhello,card_arrival\n", cb.PUBLIC_SHA256)
