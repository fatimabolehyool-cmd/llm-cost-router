"""Classifier baseline for the label task (VALIDATION.md, section 3.4).

TF-IDF features and logistic regression over the 77 Banking77 intents: the cheapest model a bank
could run locally, with no LLM. Two training sets:

  own     this project's training split (the label questions of data/replay/pool_v1.jsonl)
  public  the public Banking77 training set, after removing every message whose normalized text
          (the split group key) matches a validation, release or test question

The regularization strength is chosen on the validation split; the test split (343 label
questions) is scored once and compared, question by question, with the router and the single
models on the same questions (exact sign test on the discordant questions). No API call.

    .venv/bin/pip install scikit-learn==1.9.1 scipy==1.18.1 numpy==2.5.4   # the pipelines' versions
    .venv/bin/python -m pipelines.classifier_baseline      # downloads the public CSV once (checksummed)

Writes results/classifier_baseline_<date>.md and .json.
"""

from __future__ import annotations

import csv
import hashlib
import json
import platform
import sys
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.metrics import wilson  # noqa: E402
from common.release_gate import sign_test  # noqa: E402
from common.splits import split_of  # noqa: E402
from pipelines.build_replay import group_key  # noqa: E402

PUBLIC_URL = (
    "https://raw.githubusercontent.com/PolyAI-LDN/task-specific-datasets/master/"
    "banking_data/train.csv"
)
PUBLIC_SHA256 = "b06e26ac675513959a63135f11b94ea7786ed02da65db93a5650d8838cbc664b"
PUBLIC_CACHE = ROOT / "data" / "raw" / "banking77_train.csv"  # git-ignored
QUESTIONS = ROOT / "data" / "replay" / "pool_v1_questions.jsonl"
RESULTS = ROOT / "results"
C_GRID = (0.3, 1.0, 3.0, 10.0, 30.0)
HELD_OUT = ("validation", "release_eval", "test")


# ---------------------------------------------------------------- pure helpers (unit-tested)


def label_questions(questions: list[dict]) -> dict[str, list[dict]]:
    """The Banking77 questions of the replay pool, by split."""
    out: dict[str, list[dict]] = {}
    for q in questions:
        if q["task_type"] == "label":
            out.setdefault(split_of(q["group"]), []).append(q)
    return out


def remove_overlap(rows: list[tuple[str, str]], held_out_groups: set[str]) -> list[tuple[str, str]]:
    """Public (text, label) rows whose group key matches no held-out question."""
    return [(t, y) for t, y in rows if group_key("label", t) not in held_out_groups]


def paired(a: dict[str, int], b: dict[str, int]) -> dict:
    """Discordant counts and the exact sign test of a against b on the same questions."""
    ids = sorted(set(a) & set(b))
    a_only = sum(a[i] and not b[i] for i in ids)
    b_only = sum(b[i] and not a[i] for i in ids)
    return {"n": len(ids), "a_only": a_only, "b_only": b_only, "p": sign_test(a_only, b_only)}


def verify(data: bytes, expected: str) -> None:
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected:
        raise SystemExit(f"checksum mismatch for the public Banking77 file: {digest}")


# ---------------------------------------------------------------- data and model


def public_rows() -> list[tuple[str, str]]:
    """The public Banking77 training set, downloaded once and verified by SHA-256."""
    if not PUBLIC_CACHE.exists():
        PUBLIC_CACHE.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(PUBLIC_URL, timeout=60) as r:  # noqa: S310 (fixed https URL)
            data = r.read()
        verify(data, PUBLIC_SHA256)
        PUBLIC_CACHE.write_bytes(data)
    data = PUBLIC_CACHE.read_bytes()
    verify(data, PUBLIC_SHA256)
    reader = csv.DictReader(data.decode("utf-8").splitlines())
    return [(r["text"], r["category"]) for r in reader]


def fit_predict(train: list[tuple[str, str]], texts: list[str], c: float):
    """TF-IDF (word 1-2 grams, sublinear tf) + logistic regression; returns (predictions, model)."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline

    model = make_pipeline(
        TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True),
        LogisticRegression(C=c, max_iter=3000),
    )
    model.fit([t for t, _ in train], [y for _, y in train])
    return list(model.predict(texts)), model


def choose_c(train: list[tuple[str, str]], validation: list[dict]) -> tuple[float, dict]:
    """The C with the best validation accuracy (ties: the smaller C, the simpler model)."""
    scores = {}
    for c in C_GRID:
        pred, _ = fit_predict(train, [q["question"] for q in validation], c)
        scores[c] = sum(p == q["gold"] for p, q in zip(pred, validation, strict=True)) / len(
            validation
        )
    best = max(C_GRID, key=lambda c: (scores[c], -c))
    return best, scores


def system_outcomes(test_ids: list[str]) -> dict[str, dict[str, int]]:
    """Correct (0/1) per test question for the router and the single models (recorded answers)."""
    from pipelines import evaluate as ev

    pool = {r["question_id"]: r for r in ev.read_jsonl(ev.POOL)}
    opus = {r["question_id"]: r for r in ev.read_jsonl(ev.senior_file("opus"))}
    haiku = {r["question_id"]: r for r in ev.read_jsonl(ev.senior_file("haiku"))}
    p, _, thr = ev.load_probabilities(ev.RESULTS / "eval_policy_probs_20261119-2159.jsonl")
    rows = [pool[i] for i in test_ids]
    return {
        "Router, policy v2": {
            r["question_id"]: ev.routed(r, p[r["question_id"]] >= thr, opus)["correct"]
            for r in rows
        },
        "Router, rule-v0": {
            r["question_id"]: ev.routed(r, r["agreed"], opus)["correct"] for r in rows
        },
        "Opus 5.5 alone": {
            r["question_id"]: ev.single(r, opus[r["question_id"]])["correct"] for r in rows
        },
        "Haiku 5.5 alone": {
            r["question_id"]: ev.single(r, haiku[r["question_id"]])["correct"] for r in rows
        },
        "Junior 1 alone (gemma3:12b)": {
            r["question_id"]: ev.junior(r, "j1")["correct"] for r in rows
        },
    }


# ---------------------------------------------------------------- report


def render(res: dict) -> str:
    lines = [
        f"# Classifier baseline for the label task ({res['generated']})",
        "",
        f"Test split: **{res['n_test']} Banking77 questions** (the label half of the 689-question test "
        "split). TF-IDF (word 1-2 grams) + logistic regression, C chosen on the "
        f"{res['n_validation']} validation-split label questions. scikit-learn {res['sklearn']}, "
        f"{res['machine']}. Measured; no API call.",
        "",
        "| Approach | Training data | Accuracy (95% CI) | Paid cost / 1,000 | Inference |",
        "|---|---|---|---|---|",
    ]
    for c in res["classifiers"]:
        lo, hi = c["ci"]
        lines.append(
            f"| Classifier, C = {c['c']:g} | {c['train_desc']} | {c['accuracy']:.1%} ({lo:.1%}–{hi:.1%}) "
            f"| $0.00 | {c['ms_per_question']:.2f} ms per question, CPU |"
        )
    for name, s in res["systems"].items():
        lo, hi = s["ci"]
        lines.append(
            f"| {name} | (as evaluated) | {s['accuracy']:.1%} ({lo:.1%}–{hi:.1%}) | see eval summary | |"
        )
    lines += [
        "",
        "**Paired on the same questions** (exact sign test on the questions only one side gets right):",
        "",
    ]
    lines += ["| Comparison | Classifier right only | Other right only | p |", "|---|---|---|---|"]
    for row in res["paired"]:
        lines.append(f"| {row['name']} | {row['a_only']} | {row['b_only']} | {row['p']:.3g} |")
    lines += [
        "",
        f"Public training rows: {res['public_rows']} in the file; {res['public_removed']} removed because "
        "they match a validation, release or test question (group key); "
        f"{res['public_kept']} used. Source: PolyAI Banking77 (CC BY 4.0), {PUBLIC_URL}, "
        f"SHA-256 {PUBLIC_SHA256[:16]}…",
        "",
        "Validation accuracy by C: "
        + "; ".join(
            f"{c['train']}: " + ", ".join(f"{k:g} → {v:.1%}" for k, v in c["val_scores"].items())
            for c in res["classifiers"]
        ),
        "",
        "Scope: the classifier covers only the label task (bank intents); the MMLU half of the test "
        "split has no classifier equivalent. A bank would train on its own tickets, which are "
        "noisier than Banking77.",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    import sklearn

    questions = [json.loads(x) for x in QUESTIONS.read_text(encoding="utf-8").splitlines() if x]
    by_split = label_questions(questions)
    test, validation = by_split["test"], by_split["validation"]
    own = [(q["question"], q["gold"]) for q in by_split["train"]]
    held_out = {q["group"] for s in HELD_OUT for q in by_split.get(s, [])}
    public_all = public_rows()
    public = remove_overlap(public_all, held_out)
    test_ids = [q["question_id"] for q in test]
    systems = system_outcomes(test_ids)
    res = {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "sklearn": sklearn.__version__,
        "machine": f"{platform.system()} {platform.machine()}, Python {platform.python_version()}",
        "n_test": len(test),
        "n_validation": len(validation),
        "public_rows": len(public_all),
        "public_removed": len(public_all) - len(public),
        "public_kept": len(public),
        "classifiers": [],
        "systems": {},
        "paired": [],
    }
    for name, train, desc in (
        ("own", own, f"this project's training split ({len(own)} messages)"),
        (
            "public",
            public,
            f"public Banking77 training set ({len(public)} messages, overlaps removed)",
        ),
    ):
        c, val_scores = choose_c(train, validation)
        t0 = time.perf_counter()
        pred, _ = fit_predict(train, [q["question"] for q in test], c)
        elapsed = time.perf_counter() - t0
        _, model = fit_predict(train, ["warm up"], c)
        t1 = time.perf_counter()
        model.predict([q["question"] for q in test])
        infer_ms = 1000 * (time.perf_counter() - t1) / len(test)
        correct = {q["question_id"]: int(p == q["gold"]) for p, q in zip(pred, test, strict=True)}
        k = sum(correct.values())
        res["classifiers"].append(
            {
                "train": name,
                "train_desc": desc,
                "c": c,
                "val_scores": val_scores,
                "accuracy": k / len(test),
                "ci": wilson(k, len(test)),
                "fit_and_predict_s": round(elapsed, 2),
                "ms_per_question": infer_ms,
            }
        )
        for other, outcome in systems.items():
            if other in ("Router, policy v2", "Opus 5.5 alone"):
                res["paired"].append(
                    {"name": f"Classifier ({name}) vs {other}", **paired(correct, outcome)}
                )
    for name, outcome in systems.items():
        k = sum(outcome.values())
        res["systems"][name] = {"accuracy": k / len(test), "ci": wilson(k, len(test))}
    stamp = datetime.now().strftime("%Y-%m-%d")
    (RESULTS / f"classifier_baseline_{stamp}.json").write_text(
        json.dumps(res, indent=1), encoding="utf-8"
    )
    text = render(res)
    (RESULTS / f"classifier_baseline_{stamp}.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
