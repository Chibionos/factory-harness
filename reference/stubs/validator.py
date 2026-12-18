#!/usr/bin/env python3
"""Validator stub: judges every acceptance criterion on its own and records whether the gap closed.

It never copies the executor's claims into a verdict. A real validator runs each
criterion's how_to_observe check against the result's build and replays the
finding's reproduction before and after.
"""
import argparse
import os
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fp_client import FactoryClient  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default=os.environ.get("FP_URL", "http://127.0.0.1:8787"),
                    help="server URL (env FP_URL); the bearer token comes from env FP_TOKEN")
    ap.add_argument("--fail-first", action="store_true", help="fail attempt 1 to show changes_requested")
    a = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    with FactoryClient(a.url, role="validator", name="demo-validator") as fc:

        def handle(item, lease_id):
            task, result = item["record"], item["context"]["result"]
            build = (result["body"].get("artifacts") or [{}])[0].get("label", "the result")
            criteria = []
            for cid in task["body"]["criterion_ids"]:
                scn_id, ac = cid.split("#")
                expected = next(e for e in fc.call("spec/scenario", {"id": scn_id})["scenario"]["expected"]
                                if e["id"] == ac)
                passed = not (a.fail_first and item["attempt"] == 1)
                criteria.append({"criterion_id": cid, "status": "pass" if passed else "fail", "evidence": [{
                    "kind": "test_output", "untrusted": False,
                    "summary": f"{'Observed' if passed else 'Did not observe'} on {build}: {expected['statement']}",
                    "steps": [expected.get("how_to_observe", "Walk the scenario steps by hand.")],
                }]})
            verdict = "pass" if all(c["status"] == "pass" for c in criteria) else "fail"
            finding = item["context"]["source_findings"][0]
            out = fc.publish("validation", task["scenario_ids"], {
                "task_id": task["id"],
                "result_id": result["id"],
                "verdict": verdict,
                "criteria": criteria,
                "gap_closed": {
                    "status": "confirmed" if verdict == "pass" else "not_confirmed",
                    "before": finding["body"]["evidence"][:1],
                    "after": [{"kind": "reproduction", "untrusted": False,
                               "summary": f"Replayed the finding's reproduction on {build}: "
                                          + ("no longer happens." if verdict == "pass" else "still happens.")}],
                },
                "checks": [{"name": "unit-tests", "status": "pass"},
                           {"name": "regression-test-present", "status": "pass"}],
            }, [{"rel": "validates", "id": result["id"]}])
            print(f"[validator] {verdict} {out['id']} for {task['id']} "
                  f"({', '.join(c['criterion_id'].split('#')[1] + '=' + c['status'] for c in criteria)})", flush=True)

        fc.work_loop("validate", handle)


if __name__ == "__main__":
    main()
