#!/usr/bin/env python3
"""Executor stub: claims a task, "does the work", publishes a result with a PR and one claim per criterion.

A real executor would run a coding agent in a sandbox and open a real pull request.
Claims say what the executor believes it achieved; the validator decides.
"""
import argparse
import os
import random
import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fp_client import FactoryClient  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default=os.environ.get("FP_URL", "http://127.0.0.1:8787"),
                    help="server URL (env FP_URL); the bearer token comes from env FP_TOKEN")
    ap.add_argument("--work-seconds", type=float, default=0.3)
    a = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    with FactoryClient(a.url, role="executor", name="demo-executor") as fc:

        def handle(item, lease_id):
            task = item["record"]
            print(f"[executor] working on {task['id']} attempt {item['attempt']}: {task['body']['title']}", flush=True)
            time.sleep(a.work_seconds)                        # the "work"
            fc.call("work/renew", {"lease_id": lease_id})     # long jobs renew before the TTL runs out
            statements = {}
            for scn in task["scenario_ids"]:
                for e in fc.call("spec/scenario", {"id": scn})["scenario"]["expected"]:
                    statements[f"{scn}#{e['id']}"] = e["statement"]
            pr = random.randint(1000, 9999)
            out = fc.publish("result", task["scenario_ids"], {
                "task_id": task["id"],
                "attempt": item["attempt"],
                "lease_id": lease_id,
                "outcome": "submitted",
                "summary": "Disable Pay after the first press and make capture idempotent per order id; "
                           "added a regression test for a double press.",
                "artifacts": [{"kind": "pull_request", "uri": f"https://git.example.com/shop/checkout/pull/{pr}",
                               "label": f"PR #{pr}"}],
                "claims": [{"criterion_id": c, "statement": f"Covered by a test: {statements.get(c, c)}"}
                           for c in task["body"]["criterion_ids"]],
            }, [{"rel": "addresses", "id": task["id"]}])
            print(f"[executor] submitted {out['id']} with PR #{pr}", flush=True)

        fc.work_loop("execute", handle)


if __name__ == "__main__":
    main()
