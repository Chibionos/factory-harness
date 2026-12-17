#!/usr/bin/env python3
"""One-command demo of the Factory Protocol reference implementation.

    python3 reference/run_demo.py [--port 8787]

Starts the reference server and one stub per role (the gate stub with
--auto-approve as a demo principal) and prints the timeline as the ledger grows.

Act 1, the happy path, on the payments scenario:
    finding -> triage -> task -> execute -> validate -> human gate at release
    -> release on train 1 with its flag on -> healthy feedback (impact) -> closed

Act 2, forward-only recovery (there is no rollback):
    a production finder reports a regression on that release -> the task is
    regressed -> the architect turns the scenario's flag off (auto_threshold)
    while the train keeps going -> a new fix task flows to train 2 -> the
    finisher turns the flag back on (fix_released), held at the human
    flag_flip gate -> flag on -> the fix task closes

Then it prints the flags and the architect rollup (with break_rate) and exits 0.
Exits 1 if either act does not finish within --timeout seconds.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "stubs"))
from fp_client import FactoryClient  # noqa: E402
from architect import format_rollup  # noqa: E402

DEMO_PRINCIPAL = "demo-reviewer@example.invalid"


def summarize(rec):
    b, t = rec["body"], rec["type"]
    if t == "finding":
        return f"{b['title']} [{b['severity']}]"
    if t == "triage_decision":
        return f"{b['outcome']} -> {b.get('task_id', b.get('duplicate_of', ''))}"
    if t == "task":
        return f"{b['title']} (priority {b['priority']['score']})"
    if t == "result":
        refs = ", ".join(a["uri"] for a in b.get("artifacts", []))
        return f"{b['outcome']} attempt {b['attempt']}: {refs}"
    if t == "validation":
        per = ", ".join(f"{c['criterion_id'].split('#')[1]}={c['status']}" for c in b["criteria"])
        return f"{b['verdict']} ({per}); gap {b['gap_closed']['status']}"
    if t == "gate_decision":
        who = rec["producer"].get("principal") or rec["producer"].get("component_id")
        return f"{b['decision']} at {b['gate_id']} by {who}"
    if t == "release":
        flags = ", ".join(f"{f['flag_key']}={f['state']}" for f in b["flags"])
        return f"{b['status']} {b.get('version', '')} on {b['train']['id']}, flags {flags}"
    if t == "flag_change":
        th = b.get("threshold")
        why = f", {th['metric']} {th['observed']} >= {th['limit']}" if th else ""
        return f"{b['action']} {b['flag_key']} (trigger {b['trigger']}{why})"
    if t == "feedback":
        rates = ", ".join(f"break_rate {i['break_rate']:.2f}" for i in b.get("impact", []) if "break_rate" in i)
        return f"{b['kind']}: {b['summary']}" + (f" [{rates}]" if rates else "")
    if t == "spec_change":
        return f"{b['action']} {b['scenario']['id']}"
    return ""


def timeline_line(t0, rec):
    """One printable line per ledger record, or None for records the timeline skips."""
    ts = f"+{time.time() - t0:5.2f}s"
    if rec["type"] != "event":
        who = rec["producer"].get("principal") or rec["producer"].get("role")
        return f"{ts}  {rec['type']:<15} {rec['id']}  {summarize(rec)}  [{who}]"
    b = rec["body"]
    if b["kind"] == "state_changed":
        if b["subject_id"].startswith("flg_") and b["to"] == "applied":
            return None  # the flag_flipped line says it
        frm = b.get("from") or "(created)"
        return f"{ts}    state  {b['subject_id']}  {frm} -> {b['to']}  ({b.get('reason', '')})"
    if b["kind"] in ("gate_requested", "gate_resolved"):
        d = b.get("data", {})
        what = "held at" if b["kind"] == "gate_requested" else f"{d.get('resolution')} at"
        return f"{ts}    gate   {b['subject_id']}  {what} {d.get('gate_id')} ({d.get('handoff')})"
    if b["kind"] == "flag_flipped":
        d = b["data"]
        return f"{ts}    flag   {d['flag_key']}  {b.get('from') or '(new)'} -> {b['to']}  ({d['action']}, {d['trigger']})"
    return None  # lease events and the like stay in the ledger only


def wait_for_server(url, seconds=10):
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            FactoryClient(url).discover()
            return True
        except Exception:
            time.sleep(0.1)
    return False


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--config", default=str(ROOT / "examples" / "minimal" / "factory.json"))
    ap.add_argument("--ledger", help="where to write the ledger (default: a temporary directory)")
    ap.add_argument("--timeout", type=float, default=30, help="seconds allowed per act")
    ap.add_argument("--keep-logs", action="store_true", help="keep the temp directory with stub logs")
    a = ap.parse_args(argv)

    work = Path(tempfile.mkdtemp(prefix="fp-demo-"))
    ledger = Path(a.ledger) if a.ledger else work / "ledger.jsonl"
    url = f"http://127.0.0.1:{a.port}"
    py = sys.executable
    procs, logs = [], {}

    def start(name, args):
        logs[name] = open(work / f"{name}.log", "w")
        procs.append(subprocess.Popen([py, *args], stdout=logs[name], stderr=subprocess.STDOUT, cwd=ROOT))

    ok = False
    try:
        start("server", [str(HERE / "factory_server.py"), "--config", a.config, "--port", str(a.port),
                         "--ledger", str(ledger), "--demo-reviewer", DEMO_PRINCIPAL])
        if not wait_for_server(url):
            print(f"server did not start; see {work / 'server.log'}")
            print((work / "server.log").read_text())
            return 1
        observer = FactoryClient(url, role="architect", name="demo-observer")
        observer.connect()
        observer.call("subscriptions/set", {"topics": [{"type": "*"}]})
        stubs = HERE / "stubs"
        start("architect", [str(stubs / "architect.py"), "--url", url, "--feedback-delay", "0.3"])
        start("triage", [str(stubs / "triage.py"), "--url", url])
        start("executor", [str(stubs / "executor.py"), "--url", url])
        start("validator", [str(stubs / "validator.py"), "--url", url])
        start("gate", [str(stubs / "gate.py"), "--url", url, "--auto-approve"])
        start("finisher", [str(stubs / "finisher.py"), "--url", url, "--window-hours", "0.0005"])
        deadline = time.time() + 15  # let all six stubs connect before the finding arrives
        while len(observer.call("control/status")["sessions"]) < 7 and time.time() < deadline:
            time.sleep(0.1)

        print(f"Factory Protocol demo: server {url}, ledger {ledger}")
        t0 = time.time()
        tasks, flag_states = [], []

        def run_act(title, finder_args, done):
            """Start a finder, print the timeline until done() holds or the act times out."""
            print(f"\n{title}")
            start(f"finder{len(tasks)}", [str(stubs / "finder.py"), "--url", url,
                                          "--scenario", "SCN-CHECKOUT-PAY-CARD", *finder_args])
            act_start = time.time()
            while time.time() - act_start < a.timeout:
                for ev in observer.poll_events(wait=1):
                    if ev["method"] != "notifications/record":
                        continue
                    rec = ev["params"]["record"]
                    line = timeline_line(t0, rec)
                    if line:
                        print(line, flush=True)
                    if rec["type"] == "task":
                        tasks.append(rec["id"])
                    if rec["type"] == "event" and rec["body"]["kind"] == "flag_flipped":
                        flag_states.append(rec["body"]["to"])
                    if done(rec):
                        return True
            return False

        def closed(rec, index):
            b = rec["body"]
            return rec["type"] == "event" and b["kind"] == "state_changed" and len(tasks) > index \
                and b["subject_id"] == tasks[index] and b["to"] == "closed"

        ok = run_act("Act 1: a finding becomes a released, flagged, healthy fix", [], lambda rec: closed(rec, 0))
        if ok:
            fix_closed = []

            def act2_done(rec):
                if closed(rec, 1):
                    fix_closed.append(rec["id"])
                return bool(fix_closed) and flag_states[-1:] == ["on"] and "off" in flag_states
            ok = run_act("Act 2: a regression after release; the flag goes off, the fix rides the next train",
                         ["--regression"], act2_done)
        if not ok:
            print(f"\nFAILED: the demo did not finish within {a.timeout:.0f}s per act; logs in {work}")
            a.keep_logs = True
            return 1

        print("\nWhat the gate client, the finisher and the architect printed:")
        for name in ("gate", "finisher", "architect"):
            logs[name].flush()
            for line in (work / f"{name}.log").read_text().splitlines():
                if line.startswith("["):
                    print(f"  {line}")
        print("\nFlags:")
        for f in observer.call("flags/list")["flags"]:
            print(f"  {f['flag_key']:<20} {f['scenario_id']:<26} {f['state']:<8} last change {f['last_change_id']}")
        print("\nArchitect rollup:")
        print(format_rollup(observer.call("architect/rollup")))
        observer.close()
        print(f"\nDone in {time.time() - t0:.1f}s; {sum(1 for _ in open(ledger))} records in the ledger.")
        return 0
    finally:
        for p in reversed(procs):  # stubs first, server last
            p.terminate()
        for p in procs:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
        for f in logs.values():
            f.close()
        if a.keep_logs:
            print(f"logs kept in {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
