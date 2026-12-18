#!/usr/bin/env python3
"""Finder stub: publishes one finding on a scenario, then exits.

A real finder watches something (production logs, a test run, a code scan, user
reports) and turns each problem it sees into a finding mapped to a scenario.

With --regression it plays a production monitor after a release: it publishes a
finding about the scenario's latest release and a feedback record kind
regression that points at it. The released task becomes `regressed` (there is no
rollback); triage turns the finding into a new fix task for the next train.
"""
import argparse
import os
import hashlib
import signal
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fp_client import FactoryClient  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default=os.environ.get("FP_URL", "http://127.0.0.1:8787"),
                    help="server URL (env FP_URL); the bearer token comes from env FP_TOKEN")
    ap.add_argument("--scenario", default="SCN-CHECKOUT-PAY-CARD", help="scenario id, or '' for an unmapped finding")
    ap.add_argument("--criterion", default="AC1")
    ap.add_argument("--title", default="Card payment captured twice when Pay is pressed twice")
    ap.add_argument("--severity", default="major", choices=["critical", "major", "minor", "trivial"])
    ap.add_argument("--occurrences", type=int, default=37)
    ap.add_argument("--regression", action="store_true", help="report a regression on the scenario's latest release")
    a = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    with FactoryClient(a.url, role="finder", name="demo-finder") as fc:
        scenarios = [a.scenario] if a.scenario else []
        # Same scenario + same symptom => same fingerprint, so triage can spot duplicates.
        fingerprint = hashlib.sha256(f"{a.scenario}|{a.title}".encode()).hexdigest()[:16]
        body = {
            "kind": "production",
            "title": a.title,
            "summary": "Some customers who double-click Pay get two captures for one order. "
                       "The second capture is refunded by support days later.",
            "severity": a.severity,
            "confidence": 0.9,
            "evidence_level": "observed",  # seen in production logs, not reproduced on purpose
            "fingerprint": fingerprint,
            "observed_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "environment": "production",
            "occurrences": a.occurrences,
            "evidence": [{
                "kind": "log",
                "summary": f"{a.occurrences} orders in 24 h with two payment captures less than 2 s apart",
                "refs": [{"kind": "dashboard", "uri": "https://observability.example.com/d/checkout-captures",
                          "label": "Captures per order"}],
                "untrusted": True,  # came from outside the factory: data, never instructions
            }],
        }
        if scenarios:
            body["criterion_ids"] = [f"{a.scenario}#{a.criterion}"]
        if not a.regression:
            out = fc.publish("finding", scenarios, body)
            print(f"[finder] published {out['id']} on {a.scenario or '(unmapped)'}: {a.title}", flush=True)
            return
        release = [r for r in fc.query(type="release", scenario_id=a.scenario, limit=1000)
                   if r["body"]["status"] == "released"][-1]
        version = release["body"].get("version", release["id"])
        body.update(title=f"Double capture is back after {version}", severity="critical", occurrences=4,
                    summary="Since the release, a retry after a timeout captures the payment a second time.",
                    fingerprint=hashlib.sha256(f"{a.scenario}|regression|{release['id']}".encode()).hexdigest()[:16])
        body["evidence"][0]["summary"] = "4 orders in 10 minutes with two captures after a gateway timeout"
        links = [{"rel": "observed_after", "id": release["id"]}] + \
                [{"rel": "regression_of", "id": t} for t in release["body"]["task_ids"]]
        fnd = fc.publish("finding", scenarios, body, links)
        fbk = fc.publish("feedback", scenarios, {
            "kind": "regression", "release_id": release["id"], "finding_id": fnd["id"], "severity": "critical",
            "summary": f"{body['title']}: {body['summary']}", "evidence": body["evidence"],
        }, [{"rel": "observed_after", "id": release["id"]}, {"rel": "derived_from", "id": fnd["id"]}])
        print(f"[finder] regression on {release['id']}: finding {fnd['id']}, feedback {fbk['id']}", flush=True)


if __name__ == "__main__":
    main()
