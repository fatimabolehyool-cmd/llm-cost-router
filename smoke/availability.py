"""Availability probe (NFR-6): call the router's readiness endpoint once a minute and report the
share of successful probes over the window.

    caffeinate -i .venv/bin/python smoke/availability.py --hours 10      # macOS: keep the Mac awake
    .venv/bin/python smoke/availability.py --summarize results/availability_<stamp>.jsonl

`GET /ready` succeeds only when the router process is up and PostgreSQL is reachable (FR-14), so a
probe tests the request path's own dependencies. Each probe is appended to
results/availability_<stamp>.jsonl as it happens, so stopping early (Ctrl-C) keeps the data; the
summary goes to the matching .md. Minutes without a probe (the Mac slept, the probe stalled) count as
unavailable, so the figure can only understate availability. No model is called and nothing is paid.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
ROUTER = os.environ.get("ROUTER_URL", "http://localhost:8000")
INTERVAL_S = 60.0
TARGET = 0.99  # NFR-6


def summarize(probes: list[dict], interval_s: float = INTERVAL_S) -> dict:
    """Pure: availability over the window covered by the probes. `probes` are {"t": epoch seconds,
    "ok": bool}. Expected probes = one per interval from the first to the last; missing ones count
    as failures."""
    if not probes:
        return {"probes": 0, "expected": 0, "ok": 0, "availability": 0.0, "longest_outage_min": 0}
    probes = sorted(probes, key=lambda p: p["t"])
    span = probes[-1]["t"] - probes[0]["t"]
    expected = int(span // interval_s) + 1
    ok = sum(p["ok"] for p in probes)
    longest = current = 0
    prev_t = None
    for p in probes:
        if prev_t is not None:  # minutes with no probe at all count as an outage
            missing = max(0, round((p["t"] - prev_t) / interval_s) - 1)
            current += missing
            longest = max(longest, current)
        if p["ok"]:
            current = 0
        else:
            current += 1
            longest = max(longest, current)
        prev_t = p["t"]
    return {
        "probes": len(probes),
        "expected": expected,
        "ok": ok,
        "availability": min(1.0, ok / expected),
        "longest_outage_min": longest,
        "start": datetime.fromtimestamp(probes[0]["t"], UTC).isoformat(timespec="seconds"),
        "end": datetime.fromtimestamp(probes[-1]["t"], UTC).isoformat(timespec="seconds"),
        "hours": span / 3600,
    }


def render(s: dict, source: str) -> str:
    verdict = "PASS" if s["availability"] >= TARGET else "FAIL"
    return (
        f"# Availability probe ({s.get('start', '-')} to {s.get('end', '-')})\n\n"
        f"**{verdict}** against NFR-6 (≥ {TARGET:.0%}): **{s['availability']:.2%}** over "
        f"{s.get('hours', 0):.1f} hours. Measured: one `GET /ready` per minute, 5 s timeout.\n\n"
        "| Measure | Value |\n|---|---|\n"
        f"| Probes sent / expected in the window | {s['probes']} / {s['expected']} |\n"
        f"| Successful probes (HTTP 200) | {s['ok']} |\n"
        f"| Longest outage, missing minutes included | {s['longest_outage_min']} min |\n\n"
        "Limitation: no users sent requests during the window (no beta), so this is the "
        f"availability of the idle stack. Raw probes: `{source}`.\n"
    )


def probe(client: httpx.Client) -> dict:
    t = time.time()
    try:
        code = client.get(f"{ROUTER}/ready", timeout=5).status_code
    except httpx.HTTPError as e:
        return {"t": t, "ok": False, "code": None, "error": type(e).__name__}
    return {"t": t, "ok": code == 200, "code": code}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--hours", type=float, default=10.0)
    ap.add_argument("--summarize", type=Path, default=None, help="only summarize a probe file")
    a = ap.parse_args()
    if a.summarize:
        raw = a.summarize
    else:
        raw = RESULTS / f"availability_{datetime.now().strftime('%Y%m%d-%H%M')}.jsonl"
        end = time.time() + a.hours * 3600
        print(f"probing {ROUTER}/ready every {INTERVAL_S:.0f} s for {a.hours} h -> {raw.name}")
        try:
            with httpx.Client() as client, raw.open("a", encoding="utf-8") as f:
                while time.time() < end:
                    t0 = time.time()
                    f.write(json.dumps(probe(client)) + "\n")
                    f.flush()
                    time.sleep(max(0.0, INTERVAL_S - (time.time() - t0)))
        except KeyboardInterrupt:
            print("stopped early; summarizing what was collected")
    probes = [json.loads(x) for x in raw.read_text(encoding="utf-8").splitlines() if x.strip()]
    s = summarize(probes)
    text = render(s, raw.name)
    raw.with_suffix(".md").write_text(text, encoding="utf-8")
    print(text)
    return 0 if s["availability"] >= TARGET else 1


if __name__ == "__main__":
    raise SystemExit(main())
