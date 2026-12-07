# Classifier baseline for the label task (2026-12-06T10:21:37+00:00)

Test split: **343 Banking77 questions** (the label half of the 689-question test split). TF-IDF (word 1-2 grams) + logistic regression, C chosen on the 526 validation-split label questions. scikit-learn 1.9.1, Linux x86_64, Python 3.12.3. Measured; no API call.

| Approach | Training data | Accuracy (95% CI) | Paid cost / 1,000 | Inference |
|---|---|---|---|---|
| Classifier, C = 30 | this project's training split (2068 messages) | 81.6% (77.2%–85.4%) | $0.00 | 0.02 ms per question, CPU |
| Classifier, C = 30 | public Banking77 training set (8900 messages, overlaps removed) | 90.7% (87.1%–93.3%) | $0.00 | 0.02 ms per question, CPU |
| Router, policy v2 | (as evaluated) | 84.3% (80.0%–87.7%) | see eval summary | |
| Router, rule-v0 | (as evaluated) | 84.0% (79.7%–87.5%) | see eval summary | |
| Opus 5.5 alone | (as evaluated) | 88.9% (85.2%–91.8%) | see eval summary | |
| Haiku 5.5 alone | (as evaluated) | 78.4% (73.8%–82.5%) | see eval summary | |
| Junior 1 alone (gemma3:12b) | (as evaluated) | 70.6% (65.5%–75.1%) | see eval summary | |

**Paired on the same questions** (exact sign test on the questions only one side gets right):

| Comparison | Classifier right only | Other right only | p |
|---|---|---|---|
| Classifier (own) vs Router, policy v2 | 36 | 45 | 0.374 |
| Classifier (own) vs Opus 5.5 alone | 22 | 47 | 0.00354 |
| Classifier (public) vs Router, policy v2 | 41 | 19 | 0.00622 |
| Classifier (public) vs Opus 5.5 alone | 28 | 22 | 0.48 |

Public training rows: 10003 in the file; 1103 removed because they match a validation, release or test question (group key); 8900 used. Source: PolyAI Banking77 (CC BY 4.0), https://raw.githubusercontent.com/PolyAI-LDN/task-specific-datasets/master/banking_data/train.csv, SHA-256 b06e26ac67551395…

Validation accuracy by C: own: 0.3 → 48.9%, 1 → 70.5%, 3 → 77.9%, 10 → 79.1%, 30 → 79.3%; public: 0.3 → 77.9%, 1 → 84.8%, 3 → 87.3%, 10 → 87.8%, 30 → 88.2%

Scope: the classifier covers only the label task (bank intents); the MMLU half of the test split has no classifier equivalent. A bank would train on its own tickets, which are noisier than Banking77.
