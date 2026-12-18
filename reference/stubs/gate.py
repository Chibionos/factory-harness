#!/usr/bin/env python3
"""Gate stub: a review client. Shows each pending gate request and records the decision.

Human gates: a person answers y/n on stdin, and the decision is published as that
person (--principal, who must be on the gate's reviewer list).
--auto-approve is for the demo only: it approves everything as a clearly labelled
demo principal, which the server accepts only when started with --demo-reviewer.
"""
import argparse
import os
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fp_client import FactoryClient  # noqa: E402

DEMO_PRINCIPAL = "demo-reviewer@example.invalid"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default=os.environ.get("FP_URL", "http://127.0.0.1:8787"),
                    help="server URL (env FP_URL); the bearer token comes from env FP_TOKEN")
    ap.add_argument("--principal", help="the human reviewer answering on stdin, e.g. release-manager@example.com")
    ap.add_argument("--auto-approve", action="store_true", help=f"DEMO ONLY: approve as {DEMO_PRINCIPAL}")
    a = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    principal = DEMO_PRINCIPAL if a.auto_approve else a.principal
    if not principal:
        ap.error("give --principal (a listed reviewer) or --auto-approve for the demo")

    with FactoryClient(a.url, role="gate", name="demo-gate") as fc:

        def handle(item, lease_id):
            req, rec = item["request"], item["record"]
            title = rec["body"].get("title") or rec["body"].get("reason") or rec["type"]
            print(f"[gate] {req['kind']} gate {req['gate_id']} at {req['handoff']}: {rec['id']}", flush=True)
            print(f"[gate]   {title}", flush=True)
            print(f"[gate]   scenarios {', '.join(req['scenario_ids'])}; next state {req['intended_state']}", flush=True)
            extra = {}
            if req["kind"] == "automated":
                decision, reason = "approve", "Automated check passed."
            elif a.auto_approve:
                decision, reason = "approve", "DEMO auto-approval by a non-human demo principal."
                extra["as_principal"] = principal
            else:
                try:
                    answer = input(f"[gate] approve as {principal}? [y/n] ").strip().lower()
                except EOFError:
                    fc.call("work/release", {"lease_id": lease_id, "reason": "no reviewer on stdin"})
                    raise SystemExit(0)
                decision = "approve" if answer.startswith("y") else "reject"
                reason = input("[gate] reason: ").strip() or f"{decision} by {principal}"
                extra["as_principal"] = principal
            fc.publish("gate_decision", req["scenario_ids"], {
                "gate_id": req["gate_id"], "handoff": req["handoff"], "subject_id": req["subject_id"],
                "decision": decision, "reason": reason,
            }, [{"rel": "gates", "id": req["subject_id"]}], **extra)
            print(f"[gate] {decision} by {extra.get('as_principal', fc.component_id)}", flush=True)

        fc.work_loop("review", handle)


if __name__ == "__main__":
    main()
