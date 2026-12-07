"""Availability probe (smoke/availability.py): how a window of probes is scored."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smoke"))
from availability import render, summarize  # noqa: E402


def probes(pattern: str, start: float = 1_000_000.0) -> list[dict]:
    """One probe per minute: '1' ok, '0' failed, '.' no probe that minute."""
    return [{"t": start + 60 * i, "ok": c == "1"} for i, c in enumerate(pattern) if c != "."]


def test_every_probe_ok_is_full_availability():
    s = summarize(probes("1" * 100))
    assert s["availability"] == 1.0 and s["expected"] == 100 and s["longest_outage_min"] == 0
    assert s["hours"] == pytest.approx(99 / 60)


def test_failures_and_missing_minutes_both_count_as_unavailable():
    s = summarize(probes("1111" + "0" * 2 + "..." + "1" * 91))  # 100 minutes, 5 not available
    assert s["expected"] == 100 and s["ok"] == 95
    assert s["availability"] == pytest.approx(0.95)
    assert s["longest_outage_min"] == 5  # 2 failed probes + 3 minutes without a probe


def test_the_verdict_uses_the_99_percent_target():
    assert "**PASS**" in render(summarize(probes("1" * 99 + "0")), "x.jsonl")
    assert "**FAIL**" in render(summarize(probes("1" * 97 + "000")), "x.jsonl")
    assert summarize([])["availability"] == 0.0
