#!/usr/bin/env python3
"""Architect stub: prints the health rollup, measures the impact of every release and
keeps the safety valve.

  * After each release it "watches production" and publishes feedback with impact[]
    (findings after, incidents, flags disabled, break_rate) for each scenario.
  * On a regression it checks the factory's flags.auto_disable rules; when one is
    crossed it turns the scenario's flag off (flag_change disable, trigger
    auto_threshold). The release train keeps going; the fix comes on a later train.
  * For every flag turned on or off (the server's flag_flipped event) it publishes
    feedback kind flag_flipped, so the flip enters the loop.
"""
import argparse
import os
import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fp_client import FactoryClient  # noqa: E402

SEV_RANK = {"trivial": 1, "minor": 2, "major": 3, "critical": 4}


def format_rollup(rollup):
    train = rollup.get("train")
    lines = [f"Spec revision {rollup['spec_revision']}"
             + (f"; last train {train['id']} (every {train['cadence_hours']} h)" if train else "")]
    for h in rollup["scenarios"]:
        flags = ", ".join(f"{f['flag_key']}={f['state']}" for f in h["flags"]) or "none"
        lines.append(f"  {h['status'].upper():<5}  {h['scenario_id']:<26} open findings {len(h['open_findings'])}, "
                     f"open tasks {len(h['open_tasks'])}, debt {h['debt_score']}")
        lines.append(f"         break rate {h['break_rate']:.2f} over {h['window_releases']} release(s)"
                     f"{'  ALERT' if h['break_rate_alert'] else ''}; flags {flags}; flags off {len(h['flags_off'])}")
        lines.extend(f"           - {r}" for r in h["reasons"])
    if rollup["unmapped_findings"]:
        lines.append(f"  Spec gaps (unmapped findings): {', '.join(f['id'] for f in rollup['unmapped_findings'])}")
    return "\n".join(lines)


def impact(fc, release):
    """One impact[] entry per scenario of the release, measured from the ledger and the rollup."""
    about = fc.query(linked_to=release["id"], limit=1000)
    out = []
    for scn in release["scenario_ids"]:
        health = fc.call("architect/rollup", {"scenario_id": scn})["scenarios"][0]
        out.append({
            "scenario_id": scn,
            "findings_after": len(fc.query(type="finding", scenario_id=scn, since=release["created_at"], limit=1000)),
            "incidents": sum(1 for r in about if r["type"] == "feedback" and scn in r["scenario_ids"]
                             and r["body"]["kind"] in ("regression", "incident")),
            "flags_disabled": sum(1 for r in about if r["type"] == "flag_change" and r["scenario_ids"] == [scn]
                                  and r["body"]["action"] == "disable"),
            "break_rate": health["break_rate"],
            "window_releases": max(1, health["window_releases"]),
        })
    return out


def crossed(fc, feedback, scn, rules):
    """The first flags.auto_disable rule this regression crosses on scn, with what was observed."""
    tags = set(fc.call("spec/scenario", {"id": scn})["scenario"].get("risk_tags", []))
    for rule in rules:
        if rule.get("risk_tags_any") and not tags & set(rule["risk_tags_any"]):
            continue
        if rule["metric"] == "regressions":
            floor = SEV_RANK[rule.get("severity_at_least", "trivial")]
            observed = sum(1 for r in fc.query(type="feedback", linked_to=feedback["body"]["release_id"], limit=1000)
                           if r["body"]["kind"] in ("regression", "incident") and scn in r["scenario_ids"]
                           and SEV_RANK[r["body"]["severity"]] >= floor)
        elif rule["metric"] == "break_rate":
            observed = fc.call("architect/rollup", {"scenario_id": scn})["scenarios"][0]["break_rate"]
        else:
            continue
        if observed >= rule["limit"]:
            return {"metric": rule["metric"], "observed": observed, "limit": rule["limit"]}
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default=os.environ.get("FP_URL", "http://127.0.0.1:8787"),
                    help="server URL (env FP_URL); the bearer token comes from env FP_TOKEN")
    ap.add_argument("--feedback-delay", type=float, default=0.5, help="seconds to 'watch production' after a release")
    ap.add_argument("--once", action="store_true", help="print the rollup and exit")
    a = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    with FactoryClient(a.url, role="architect", name="demo-architect") as fc:
        print(format_rollup(fc.call("architect/rollup")), flush=True)
        if a.once:
            return
        fc.call("subscriptions/set", {"topics": [{"type": "release"},
                                                 {"type": "feedback", "kinds": ["regression", "incident"]},
                                                 {"type": "event", "kinds": ["flag_flipped"]}]})
        while True:
            for ev in fc.poll_events(wait=10):
                rec = ev["params"].get("record") if ev["method"] == "notifications/record" else None
                if not rec:
                    continue
                b = rec["body"]
                if rec["type"] == "release" and b["status"] == "released":
                    time.sleep(a.feedback_delay)  # "watch production"
                    out = fc.publish("feedback", rec["scenario_ids"], {
                        "kind": "healthy", "release_id": rec["id"], "impact": impact(fc, rec),
                        "summary": f"No repeat of the problem since {b.get('version', rec['id'])} "
                                   f"({b['train']['id']}); scenario checks pass in production.",
                        "evidence": [{"kind": "metric", "untrusted": True,
                                      "summary": "Orders with more than one capture: 0 since release."}],
                    }, [{"rel": "observed_after", "id": rec["id"]}])
                    print(f"[architect] healthy feedback {out['id']} on {rec['id']}", flush=True)

                elif rec["type"] == "feedback":  # a regression or incident: is a flag to be turned off?
                    rules = fc.call("control/policy")["policies"]["flags"].get("auto_disable", [])
                    for scn in rec["scenario_ids"]:
                        threshold = crossed(fc, rec, scn, rules)
                        flags = [f for f in fc.call("flags/list", {"scenario_id": scn})["flags"] if f["state"] != "off"]
                        for f in flags if threshold else []:
                            out = fc.publish("flag_change", [scn], {
                                "flag_key": f["flag_key"], "action": "disable", "trigger": "auto_threshold",
                                "threshold": threshold, "release_id": b["release_id"],
                                "reason": f"{threshold['metric']} {threshold['observed']} reached the limit "
                                          f"{threshold['limit']} after {b['release_id']}; feature off until a fix ships.",
                            }, [{"rel": "derived_from", "id": rec["id"]}])
                            print(f"[architect] turned {f['flag_key']} off ({out['id']}): {threshold}", flush=True)

                elif rec["type"] == "event" and b["data"]["action"] != "create":  # creates ride in the release
                    flip = fc.get(b["subject_id"])["record"]
                    rel_id = b["data"].get("release_id") or \
                        fc.call("architect/rollup", {"scenario_id": flip["scenario_ids"][0]})["scenarios"][0]["last_release_id"]
                    release = fc.get(rel_id)["record"]
                    out = fc.publish("feedback", flip["scenario_ids"], {
                        "kind": "flag_flipped", "release_id": rel_id, "flag_change_id": flip["id"],
                        "summary": f"Flag {b['data']['flag_key']} turned {b['to']} ({b['data']['trigger']}).",
                        "impact": impact(fc, release),
                    }, [{"rel": "observed_after", "id": rel_id}, {"rel": "derived_from", "id": flip["id"]}])
                    print(f"[architect] flag_flipped feedback {out['id']}: {b['data']['flag_key']} {b['to']}", flush=True)


if __name__ == "__main__":
    main()
