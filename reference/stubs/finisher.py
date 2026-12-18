#!/usr/bin/env python3
"""Finisher stub: ships releasable tasks on the next release train, behind feature flags.

Per release it
  * puts the work on the next train (forward-only: train sequences only go up);
  * lists one flag per scenario in the release: a new flag, or the scenario's
    existing flag in its current state;
  * creates new flags (flag_change create, trigger release);
  * turns a flag back on (flag_change enable, trigger fix_released) when the
    architect had turned it off and this release ships the fix; a flag_flip
    gate may hold that, per policy;
  * checks the publish gate before telling anyone (here: printing the announcement).

In the demo a train departs as soon as something is releasable. A real finisher
waits for the next departure, every release_train.cadence_hours (8 by default).
"""
import argparse
import os
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fp_client import FactoryClient  # noqa: E402


def flag_key_for(scenario_id):
    """One flag per scenario: SCN-CHECKOUT-PAY-CARD -> checkout-pay-card."""
    return scenario_id.removeprefix("SCN-").lower()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default=os.environ.get("FP_URL", "http://127.0.0.1:8787"),
                    help="server URL (env FP_URL); the bearer token comes from env FP_TOKEN")
    ap.add_argument("--window-hours", type=float, help="observation window (server default 72)")
    a = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    with FactoryClient(a.url, role="finisher", name="demo-finisher") as fc:
        cadence = fc.init["server_capabilities"]["policies"]["release_train"]["cadence_hours"]

        def next_train():
            last = max((r["body"]["train"]["sequence"] for r in fc.query(type="release", limit=1000)), default=0)
            now = datetime.now(timezone.utc)
            return {"id": f"train-{now:%Y-%m-%d}-{last + 1}", "sequence": last + 1, "cadence_hours": cadence,
                    "departed_at": now.isoformat(timespec="seconds").replace("+00:00", "Z")}

        def handle(item, lease_id):
            task, ctx = item["record"], item["context"]
            notes, flags, existing = [], [], {}
            for scn_id in task["scenario_ids"]:
                scn = fc.call("spec/scenario", {"id": scn_id})["scenario"]
                notes.append({"scenario_id": scn_id, "note": f"{scn['title']}: {task['body']['goal']}"})
                found = fc.call("flags/list", {"scenario_id": scn_id})["flags"]
                if found:
                    existing[found[0]["flag_key"]] = found[0]
                    flags.append({"flag_key": found[0]["flag_key"], "scenario_id": scn_id, "state": found[0]["state"]})
                else:
                    flags.append({"flag_key": flag_key_for(scn_id), "scenario_id": scn_id, "state": "on"})
            train = next_train()
            body = {
                "task_ids": [task["id"]],
                "validation_ids": ctx["validation_ids"],
                "kind": "merge",
                "status": "released",
                "version": datetime.now(timezone.utc).strftime("%Y.%m.%d-%H%M%S"),
                "artifacts": ctx.get("result", {}).get("body", {}).get("artifacts", []),
                "notes": notes,
                "train": train,
                "flags": flags,
            }
            if a.window_hours is not None:
                body["observation_window_hours"] = a.window_hours
            links = [{"rel": "derived_from", "id": i} for i in [task["id"], *ctx["validation_ids"]]]
            rel = fc.publish("release", task["scenario_ids"], body, links)
            print(f"[finisher] released {rel['id']} on {train['id']} behind "
                  f"{', '.join(f['flag_key'] + '=' + f['state'] for f in flags)}", flush=True)

            for f in flags:
                link = [{"rel": "released_in", "id": rel["id"]}]
                if f["flag_key"] not in existing:
                    out = fc.publish("flag_change", [f["scenario_id"]], {
                        "flag_key": f["flag_key"], "action": "create", "trigger": "release",
                        "release_id": rel["id"], "reason": f"New flag for the change shipped on {train['id']}."}, link)
                    print(f"[finisher] created flag {f['flag_key']} ({out['id']})", flush=True)
                elif f["state"] == "off":
                    last = fc.get(existing[f["flag_key"]]["last_change_id"])["record"]["body"]
                    if last["trigger"] != "auto_threshold":
                        continue  # a person turned it off; leave it to a person
                    out = fc.publish("flag_change", [f["scenario_id"]], {
                        "flag_key": f["flag_key"], "action": "enable", "trigger": "fix_released",
                        "release_id": rel["id"], "reason": f"The fix shipped on {train['id']}."}, link)
                    state = fc.get(out["id"])["state"]["state"]
                    print(f"[finisher] asked to turn {f['flag_key']} back on ({out['id']}): {state}", flush=True)

            # The publish handoff is enforced by the component: ask before announcing.
            while True:
                check = fc.call("gates/check", {"handoff": "publish", "subject_id": rel["id"]})
                if check["status"] == "clear":
                    break
                if check.get("resolution"):
                    print(f"[finisher] announcement {check['resolution']} at the publish gate; not sent", flush=True)
                    return
                time.sleep(1)
            for n in notes:
                print(f"[finisher] ANNOUNCE to customers via changelog: {n['note']}", flush=True)

        fc.work_loop("release", handle)


if __name__ == "__main__":
    main()
