#!/usr/bin/env python3
"""Triage stub: dedupe by fingerprint, map to scenarios, rank, then publish a task + triage_decision.

Ranking is the default policy fp/default-impact-v1:
    score = sev_w x reach_w x criticality x confidence x (1 + log2(occurrences))
"""
import argparse
import os
import math
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fp_client import FactoryClient  # noqa: E402

SEV_W = {"critical": 8, "major": 4, "minor": 2, "trivial": 1}
REACH_W = {"all": 4, "most": 3, "some": 2, "few": 1}


def rank(finding, scenarios):
    b = finding["body"]
    reach = max((s["user_impact"]["reach"] for s in scenarios), key=REACH_W.get)
    crit = max(s["user_impact"]["criticality"] for s in scenarios)
    occ = b.get("occurrences", 1)
    score = SEV_W[b["severity"]] * REACH_W[reach] * crit * b["confidence"] * (1 + math.log2(occ))
    return {"score": round(score, 2), "policy": "fp/default-impact-v1",
            "inputs": {"severity": b["severity"], "reach": reach, "criticality": crit,
                       "confidence": b["confidence"], "occurrences": occ}}


def find_same(fc, finding):
    """Return ('duplicate', finding_id) or ('attached', task_id) for an open problem with the same fingerprint."""
    for other in fc.query(type="finding", limit=1000):
        if other["id"] == finding["id"] or other["body"]["fingerprint"] != finding["body"]["fingerprint"]:
            continue
        st = fc.get(other["id"])["state"]
        if st["state"] in ("new", "awaiting_gate"):
            return "duplicate", other["id"]
        if st.get("outcome") in ("accepted", "attached") and st.get("task_id"):
            if fc.get(st["task_id"])["state"]["state"] not in ("closed", "cancelled", "failed", "regressed"):
                return "attached", st["task_id"]
    return None, None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default=os.environ.get("FP_URL", "http://127.0.0.1:8787"),
                    help="server URL (env FP_URL); the bearer token comes from env FP_TOKEN")
    a = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    with FactoryClient(a.url, role="triage", name="demo-triage") as fc:
        max_attempts = fc.init["server_capabilities"]["policies"]["max_attempts"]

        def handle(item, lease_id):
            f = item["record"]
            fid, scn_ids = f["id"], f["scenario_ids"]
            derived = [{"rel": "derived_from", "id": fid}]
            match, other = find_same(fc, f)
            if match == "duplicate":
                fc.publish("triage_decision", scn_ids, {"finding_ids": [fid], "outcome": "duplicate",
                           "duplicate_of": other, "rationale": "Same fingerprint as an untriaged finding."},
                           derived + [{"rel": "duplicate_of", "id": other}])
                print(f"[triage] {fid} duplicate of {other}", flush=True)
                return
            if match == "attached":
                fc.publish("triage_decision", scn_ids, {"finding_ids": [fid], "outcome": "attached",
                           "task_id": other, "rationale": "Same fingerprint as an open task."}, derived)
                print(f"[triage] {fid} attached to {other}", flush=True)
                return
            if not scn_ids:  # a spec gap: route to the architect
                fc.publish("triage_decision", [], {"finding_ids": [fid], "outcome": "unmapped",
                           "rationale": "No scenario covers this; routed to the architect as a spec gap."}, derived)
                print(f"[triage] {fid} unmapped (spec gap)", flush=True)
                return
            scenarios = [fc.call("spec/scenario", {"id": s})["scenario"] for s in scn_ids]
            criteria = f["body"].get("criterion_ids") or [f"{s['id']}#{e['id']}" for s in scenarios for e in s["expected"]]
            statements = {f"{s['id']}#{e['id']}": e["statement"] for s in scenarios for e in s["expected"]}
            priority = rank(f, scenarios)
            # A regression's fix is a new task linked to the task it fixes forward (no rollback).
            regression_of = [lk for lk in f["links"] if lk["rel"] == "regression_of"]
            task = fc.publish("task", scn_ids, {
                "title": f"Fix{' regression' if regression_of else ''}: {f['body']['title']}",
                "kind": "fix",
                "goal": " ".join(statements[c] for c in criteria),
                "criterion_ids": criteria,
                "definition_of_done": ["A regression test reproduces the finding and passes after the change."],
                "source_finding_ids": [fid],
                "priority": priority,
                "risk_tags": sorted({t for s in scenarios for t in s.get("risk_tags", [])}),
                "constraints": ["Change only the code that serves the listed scenarios."],
                "max_attempts": max_attempts,
            }, derived + regression_of + [{"rel": "addresses", "id": c} for c in criteria])
            fc.publish("triage_decision", scn_ids, {
                "finding_ids": [fid], "outcome": "accepted", "task_id": task["id"], "priority": priority,
                "rationale": f"Maps to {', '.join(scn_ids)}; score {priority['score']} under fp/default-impact-v1.",
            }, derived)
            print(f"[triage] {fid} accepted as {task['id']} (score {priority['score']})", flush=True)

        fc.work_loop("triage", handle)


if __name__ == "__main__":
    main()
