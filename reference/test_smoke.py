"""Smoke tests for the reference implementation. Standard library only.

    python3 -m unittest reference/test_smoke.py      # from the repo root
"""
import importlib.util
import json
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CONFIG = ROOT / "examples" / "minimal" / "factory.json"
sys.path.insert(0, str(HERE))
from fp_client import FactoryClient, FPError  # noqa: E402

DEMO_REVIEWER = "demo-reviewer@example.invalid"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def read_ledger(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


class DemoFlowTest(unittest.TestCase):
    """Runs reference/run_demo.py and inspects the ledger it leaves behind."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.ledger = Path(cls.tmp.name) / "ledger.jsonl"
        cls.proc = subprocess.run(
            [sys.executable, str(HERE / "run_demo.py"), "--port", str(free_port()), "--ledger", str(cls.ledger)],
            capture_output=True, text=True, timeout=90, cwd=ROOT)
        cls.records = read_ledger(cls.ledger) if cls.ledger.exists() else []

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_demo_exits_zero(self):
        self.assertEqual(self.proc.returncode, 0, self.proc.stdout + self.proc.stderr)

    def of(self, rtype, **body):
        return [r for r in self.records if r["type"] == rtype and all(r["body"].get(k) == v for k, v in body.items())]

    def states(self, subject_id):
        return [r["body"]["to"] for r in self.of("event", kind="state_changed", subject_id=subject_id)]

    def test_first_task_closes_then_regresses_and_the_fix_closes(self):
        tasks = [r["id"] for r in self.of("task")]
        self.assertEqual(len(tasks), 2)
        first = self.states(tasks[0])
        for expected in ("ready", "executing", "submitted", "validating", "validated",
                         "awaiting_gate", "releasable", "releasing", "released", "closed"):
            self.assertIn(expected, first)
        self.assertEqual(first[-1], "regressed")  # forward-only: terminal, never back to ready
        self.assertEqual(self.states(tasks[1])[-1], "closed")
        fix = self.records[[r["id"] for r in self.records].index(tasks[1])]
        self.assertIn({"rel": "regression_of", "id": tasks[0]}, fix["links"])

    def test_human_gate_decisions_at_release_and_flag_flip(self):
        decisions = self.of("gate_decision")
        self.assertEqual([d["body"]["handoff"] for d in decisions], ["release", "release", "flag_flip"])
        self.assertTrue(all(d["producer"].get("principal") == DEMO_REVIEWER for d in decisions))
        self.assertTrue(decisions[2]["body"]["subject_id"].startswith("flg_"))

    def test_every_type_in_the_flow_is_present(self):
        types = {r["type"] for r in self.records}
        for t in ("finding", "triage_decision", "task", "result", "validation", "gate_decision",
                  "release", "flag_change", "feedback", "event"):
            self.assertIn(t, types)

    def test_releases_ride_trains_behind_flags(self):
        releases = self.of("release")
        self.assertEqual([r["body"]["status"] for r in releases], ["released", "released"])
        self.assertEqual([r["body"]["train"]["sequence"] for r in releases], [1, 2])
        self.assertTrue(all(r["body"]["train"]["cadence_hours"] == 8 for r in releases))
        for r in releases:
            self.assertTrue(r["body"]["flags"])
            self.assertTrue(all(f["scenario_id"] in r["scenario_ids"] for f in r["body"]["flags"]))
        self.assertEqual([r["body"]["flags"][0]["state"] for r in releases], ["on", "off"])

    def test_regression_auto_disable_then_fix_released_enable(self):
        rel1, rel2 = (r["id"] for r in self.of("release"))
        changes = self.of("flag_change")
        self.assertEqual([(c["body"]["action"], c["body"]["trigger"], c["body"].get("release_id"))
                          for c in changes],
                         [("create", "release", rel1), ("disable", "auto_threshold", rel1),
                          ("enable", "fix_released", rel2)])
        self.assertEqual([c["producer"]["role"] for c in changes], ["finisher", "architect", "finisher"])
        th = changes[1]["body"]["threshold"]
        self.assertGreaterEqual(th["observed"], th["limit"])
        flips = self.of("event", kind="flag_flipped")
        self.assertEqual([(f.get("body").get("from"), f["body"]["to"]) for f in flips],
                         [(None, "on"), ("on", "off"), ("off", "on")])
        self.assertIn("awaiting_gate", self.states(changes[2]["id"]))  # payments: a person approves turning it on
        self.assertEqual(len(self.of("feedback", kind="regression")), 1)
        flipped = self.of("feedback", kind="flag_flipped")
        self.assertEqual([f["body"]["flag_change_id"] for f in flipped], [changes[1]["id"], changes[2]["id"]])
        last = self.of("feedback")[-1]["body"]["impact"][0]
        self.assertEqual((last["break_rate"], last["window_releases"]), (0.5, 2))

    def test_server_signs_as_server(self):
        for r in self.of("event"):
            self.assertEqual((r["producer"]["component_id"], r["producer"]["role"]), ("server", "server"))
        self.assertFalse([r["id"] for r in self.records if r["producer"].get("role") == "hub"])

    def test_scenario_ids_non_empty_except_unmapped_and_factory_scope(self):
        unmapped = {r["id"] for r in self.records if r["type"] == "finding" and not r["scenario_ids"]}
        for r in self.records:
            about_unmapped = r["id"] in unmapped or r["body"].get("subject_id") in unmapped or \
                set(r["body"].get("finding_ids", [])) & unmapped
            factory_scope = r["type"] == "event" and r["body"]["kind"] in (
                "component_joined", "component_left", "control_changed")
            if not about_unmapped and not factory_scope:
                self.assertTrue(r["scenario_ids"], f"{r['id']} ({r['type']}) has no scenario_ids")

    @unittest.skipUnless(importlib.util.find_spec("jsonschema") and importlib.util.find_spec("yaml"),
                         "tools/validate.py needs jsonschema and PyYAML")
    def test_ledger_matches_schemas(self):
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "validate.py"), "--records", str(self.ledger)],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stdout[-3000:])


class ProtocolEdgesTest(unittest.TestCase):
    """Error codes, a spec change through a human gate, pause/resume and lease expiry."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.url = f"http://127.0.0.1:{free_port()}"
        cls.server = subprocess.Popen(
            [sys.executable, str(HERE / "factory_server.py"), "--config", str(CONFIG), "--port", cls.url.rsplit(":", 1)[1],
             "--ledger", str(Path(cls.tmp.name) / "ledger.jsonl"), "--demo-reviewer", DEMO_REVIEWER],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 10
        while True:
            try:
                FactoryClient(cls.url).discover()
                break
            except Exception:
                if time.time() > deadline:
                    raise
                time.sleep(0.1)
        cls.clients = {role: FactoryClient(cls.url, role=role, name=f"test-{role}")
                       for role in ("architect", "finder", "triage", "executor", "validator", "gate", "finisher")}
        for c in cls.clients.values():
            c.connect()

    @classmethod
    def tearDownClass(cls):
        for c in cls.clients.values():
            c.close()
        cls.server.terminate()
        cls.server.wait(timeout=5)
        cls.tmp.cleanup()

    def assertCode(self, code, fn, *args, **kw):
        with self.assertRaises(FPError) as ctx:
            fn(*args, **kw)
        self.assertEqual(ctx.exception.code, code, ctx.exception)

    def test_session_errors(self):
        raw = FactoryClient(self.url, role="finder", name="raw")
        raw.discover()
        self.assertCode(-32001, raw.call, "spec/get")
        self.assertCode(-32002, raw.call, "initialize", {"protocol_version": "2020-01-01", "role": "finder",
                                                         "client_info": {"name": "raw"}})
        self.assertIn("server_info", self.clients["finder"].init)
        self.assertIn("evidence_level_below", self.clients["finder"].init["server_capabilities"]["gate_when_rules"])
        self.assertEqual(self.clients["finder"].init["grants"]["publish"], ["finding", "feedback"])

    def test_grants_and_validation(self):
        finder = self.clients["finder"]
        self.assertCode(-32003, finder.publish, "task", ["SCN-SEARCH-FIND-PRODUCT"], {})
        self.assertCode(-32003, finder.publish, "event", ["SCN-SEARCH-FIND-PRODUCT"], {})
        self.assertCode(-32003, finder.call, "control/status")
        self.assertCode(-32004, finder.publish, "finding", ["SCN-SEARCH-FIND-PRODUCT"], {"kind": "code"})
        self.assertCode(-32004, finder.publish, "finding", ["SCN-NOPE"], {})
        body = {"kind": "code", "title": "t", "summary": "s", "severity": "minor", "confidence": 0.5,
                "fingerprint": "level-test-0001", "observed_at": "2026-12-17T10:00:00Z",
                "evidence": [{"kind": "static_analysis", "summary": "s"}], "evidence_level": "hunch"}
        self.assertCode(-32004, finder.publish, "finding", ["SCN-SEARCH-FIND-PRODUCT"], body)  # unknown level
        trace = [{"kind": "trace", "uri": "https://traces.example.com/t/1"}]
        body = {**body, "fingerprint": "level-test-0002", "evidence_level": "reproduced",
                "evidence": [{"kind": "reproduction", "summary": "trigger"}]}
        self.assertCode(-32004, finder.publish, "finding", ["SCN-SEARCH-FIND-PRODUCT"], body)  # no control
        body["evidence"] = [{"kind": "reproduction", "summary": "trigger"}, {"kind": "control", "summary": "c"}]
        self.assertCode(-32004, finder.publish, "finding", ["SCN-SEARCH-FIND-PRODUCT"], body)  # no refs to the runs
        body["evidence"] = [{"kind": "reproduction", "summary": "trigger", "refs": trace},
                            {"kind": "control", "summary": "c", "refs": trace}]
        finder.publish("finding", ["SCN-SEARCH-FIND-PRODUCT"], body)
        self.assertCode(-32006, self.clients["executor"].call, "work/renew", {"lease_id": "lse_nope"})

    def test_architect_triggers_a_finder(self):
        arch, finder = self.clients["architect"], self.clients["finder"]
        self.assertCode(-32003, finder.call, "components/trigger", {"component": "test-finder", "guidance": "x"})
        self.assertCode(-32602, arch.call, "components/trigger", {"component": "test-executor", "guidance": "x"})
        out = arch.call("components/trigger", {"component": "test-finder", "guidance": "focus on search",
                                               "scenario_ids": ["SCN-SEARCH-FIND-PRODUCT"]})
        ev = arch.get(out["event_id"])["record"]
        self.assertEqual((ev["body"]["kind"], ev["body"]["subject_id"]), ("component_triggered", "test-finder"))
        self.assertEqual(ev["body"]["data"]["guidance"], "focus on search")
        seen = []
        for _ in range(3):
            seen += [e for e in finder.poll_events(wait=1.0) if e.get("method") == "notifications/component/triggered"]
            if seen:
                break
        self.assertEqual(seen[0]["params"]["event_id"], out["event_id"])

    def test_spec_change_through_human_gate(self):
        arch, gate = self.clients["architect"], self.clients["gate"]
        spec = arch.call("spec/get")
        scn = json.loads(json.dumps(spec["scenarios"][2]))
        scn["expected"].append({"id": "AC4", "statement": "Search keeps the visitor's filters when they refine the words."})
        out = arch.publish("spec_change", [scn["id"]], {"action": "modify", "scenario": scn,
                           "base_revision": spec["revision"], "reason": "Filters reset on every new search."},
                           [{"rel": "proposes_change_to", "id": scn["id"]}])
        self.assertEqual(arch.get(out["id"])["state"]["state"], "awaiting_gate")
        self.assertCode(-32008, arch.publish, "spec_change", [scn["id"]], {"action": "modify", "scenario": scn,
                        "base_revision": spec["revision"] - 1, "reason": "stale"})
        claim = gate.call("work/claim", {"stage": "review"})
        req = claim["item"]["request"]
        self.assertEqual((req["gate_id"], req["subject_id"]), ("human-spec-change", out["id"]))
        decision = {"gate_id": req["gate_id"], "handoff": "spec_change", "subject_id": out["id"],
                    "decision": "approve", "reason": "Matches the support tickets."}
        links = [{"rel": "gates", "id": out["id"]}]
        self.assertCode(-32003, gate.publish, "gate_decision", req["scenario_ids"], decision, links)  # no human
        self.assertCode(-32003, gate.publish, "gate_decision", req["scenario_ids"], decision, links,
                        as_principal="someone@example.com")
        gate.publish("gate_decision", req["scenario_ids"], decision, links, as_principal=DEMO_REVIEWER)
        self.assertEqual(arch.get(out["id"])["state"]["state"], "applied")
        after = arch.call("spec/scenario", {"id": scn["id"]})["scenario"]
        self.assertEqual(after["version"], 2)
        self.assertEqual(arch.call("spec/get")["revision"], spec["revision"] + 1)

    def test_spec_drift_rules(self):
        c, scn = self.clients, "SCN-SEARCH-FIND-PRODUCT"
        fnd = c["finder"].publish("finding", [scn], {
            "kind": "drift", "title": "Live search no longer matches AC1", "summary": "Seen by the drift finder.",
            "severity": "minor", "confidence": 0.8, "fingerprint": "drift-test-0001",
            "observed_at": "2026-12-17T10:00:00Z", "criterion_ids": [f"{scn}#AC1"],
            "evidence": [{"kind": "note", "summary": "Unit test."}]})
        task = c["triage"].publish("task", [scn], {
            "title": "Drift test task", "kind": "fix", "goal": "Search results appear.",
            "criterion_ids": [f"{scn}#AC1"], "source_finding_ids": [fnd["id"]],
            "priority": {"score": 0.1, "inputs": {"severity": "minor"}}, "max_attempts": 1})
        silent = {"task_id": task["id"], "attempt": 1, "lease_id": "lse_none", "outcome": "submitted",
                  "summary": "Changed what search shows.", "behavior_change": True}
        self.assertCode(-32004, c["executor"].publish, "result", [scn], silent)
        self.assertCode(-32004, c["executor"].publish, "result", [scn], {**silent, "spec_change_ids": [fnd["id"]]})
        health = c["architect"].call("architect/rollup", {"scenario_id": scn})["scenarios"][0]
        self.assertIn("last_verified", health)
        self.assertFalse(health["stale"])

    def _releasing_task(self, scn, n):
        """Drive one task to `releasing` under a finisher lease, by hand. Returns (task_id, validation_id)."""
        c = self.clients
        fnd = c["finder"].publish("finding", [scn], {
            "kind": "code", "title": f"Flag test finding {n}", "summary": "Seen in a unit test.", "severity": "minor",
            "confidence": 0.9, "fingerprint": f"flag-test-{n:04d}", "observed_at": "2026-12-17T10:00:00Z",
            "criterion_ids": [f"{scn}#AC1"], "evidence": [{"kind": "note", "summary": "Unit test."}]})
        task = c["triage"].publish("task", [scn], {
            "title": f"Flag test task {n}", "kind": "fix", "goal": "Search results appear.",
            "criterion_ids": [f"{scn}#AC1"], "source_finding_ids": [fnd["id"]],
            "priority": {"score": 999.0, "inputs": {"severity": "minor"}}, "max_attempts": 1})
        lease = c["executor"].call("work/claim", {"stage": "execute"})
        self.assertEqual(lease["item"]["subject_id"], task["id"])
        res = c["executor"].publish("result", [scn], {"task_id": task["id"], "attempt": 1,
                                    "lease_id": lease["lease_id"], "outcome": "submitted", "summary": "done"})
        self.assertEqual(c["validator"].call("work/claim", {"stage": "validate"})["item"]["subject_id"], task["id"])
        before = [{"kind": "test_output", "summary": "No matching search result."}]
        after = [{"kind": "test_output", "summary": "Exact match ranked first."}]
        body = {"task_id": task["id"], "result_id": res["id"], "verdict": "pass",
                "criteria": [{"criterion_id": f"{scn}#AC1", "status": "pass", "evidence": after}],
                "gap_closed": {"status": "confirmed", "before": before, "after": after}}
        for gap in ({"status": "not_applicable"}, {"status": "not_confirmed"},
                    {"status": "confirmed", "after": after}):
            self.assertCode(-32004, c["validator"].publish, "validation", [scn], {**body, "gap_closed": gap})
        val = c["validator"].publish("validation", [scn], body)
        self.assertEqual(c["finisher"].call("work/claim", {"stage": "release"})["item"]["subject_id"], task["id"])
        return task["id"], val["id"]

    def test_flags_and_release_train(self):
        c, scn = self.clients, "SCN-SEARCH-FIND-PRODUCT"
        fin, arch, gate = c["finisher"], c["architect"], c["gate"]
        key = "search-find-product"

        def release(tid, vid, seq, flags):
            return {"task_ids": [tid], "validation_ids": [vid], "kind": "merge", "status": "released",
                    "notes": [{"scenario_id": scn, "note": "Search results appear."}],
                    "train": {"id": f"train-test-{seq}", "sequence": seq, "cadence_hours": 8}, "flags": flags}

        def flag(action, trigger, **extra):
            return {"flag_key": key, "action": action, "trigger": trigger, "reason": "test", **extra}

        t1, v1 = self._releasing_task(scn, 1)
        on = [{"flag_key": key, "scenario_id": scn, "state": "on"}]
        self.assertCode(-32004, fin.publish, "release", [scn], {**release(t1, v1, 2, on), "flags": []})
        self.assertCode(-32004, fin.publish, "release", [scn], {k: v for k, v in release(t1, v1, 2, on).items()
                                                                if k != "train"})
        self.assertCode(-32004, fin.publish, "release", [scn],
                        release(t1, v1, 2, [{**on[0], "scenario_id": "SCN-CHECKOUT-PAY-CARD"}]))
        self.assertCode(-32004, fin.publish, "release", [scn], {**release(t1, v1, 2, on), "status": "rolled_back"})
        rel1 = fin.publish("release", [scn], release(t1, v1, 2, on))["id"]

        # Who may flip what.
        self.assertCode(-32003, c["finder"].publish, "flag_change", [scn], flag("create", "release", release_id=rel1))
        self.assertCode(-32003, arch.publish, "flag_change", [scn], flag("create", "release", release_id=rel1))
        self.assertCode(-32003, fin.publish, "flag_change", [scn], flag("disable", "release", release_id=rel1))
        self.assertCode(-32004, fin.publish, "flag_change", [scn, "SCN-CHECKOUT-PAY-CARD"],
                        flag("create", "release", release_id=rel1))
        fin.publish("flag_change", [scn], flag("create", "release", release_id=rel1))
        self.assertEqual(fin.call("flags/list", {"scenario_id": scn})["flags"][0]["state"], "on")
        self.assertCode(-32010, fin.publish, "flag_change", [scn], flag("create", "release", release_id=rel1))
        self.assertCode(-32004, arch.publish, "flag_change", [scn], flag("disable", "auto_threshold"))
        self.assertCode(-32003, arch.publish, "flag_change", [scn], flag(  # not crossed
            "disable", "auto_threshold", threshold={"metric": "regressions", "observed": 0, "limit": 1}))
        self.assertCode(-32003, gate.publish, "flag_change", [scn], flag("disable", "human"))  # no person
        self.assertCode(-32003, gate.publish, "flag_change", [scn], flag("disable", "human"),
                        as_principal="someone@example.com")
        off = gate.publish("flag_change", [scn], flag("disable", "human"), as_principal=DEMO_REVIEWER)
        self.assertEqual(arch.get(off["id"])["state"]["state"], "applied")
        self.assertEqual(fin.call("flags/list", {"scenario_id": scn})["flags"][0]["state"], "off")
        self.assertCode(-32005, arch.publish, "flag_change", [scn], flag(
            "disable", "auto_threshold", threshold={"metric": "regressions", "observed": 2, "limit": 1}))
        self.assertCode(-32004, fin.publish, "flag_change", [scn],  # rel1 shipped before the flag went off
                        flag("enable", "fix_released", release_id=rel1))

        # The next train: trains move forward, and the release states the flag as it is (off).
        t2, v2 = self._releasing_task(scn, 2)
        off_now = [{**on[0], "state": "off"}]
        with self.assertRaises(FPError) as ctx:  # train 1 departed before train 2: no going back
            fin.publish("release", [scn], release(t2, v2, 1, off_now))
        self.assertEqual(ctx.exception.code, -32010)
        self.assertIn("forward", ctx.exception.message)
        self.assertCode(-32010, fin.publish, "release", [scn], release(t2, v2, 3, on))  # flag is off, not on
        rel2 = fin.publish("release", [scn], release(t2, v2, 3, off_now))["id"]
        fin.publish("flag_change", [scn], flag("enable", "fix_released", release_id=rel2))
        flags = fin.call("flags/list", {"scenario_id": scn})["flags"]
        self.assertEqual((flags[0]["state"], flags[0]["rollout_percent"]), ("on", 100))
        health = arch.call("architect/rollup", {"scenario_id": scn})
        h = health["scenarios"][0]
        self.assertEqual((h["break_rate"], h["window_releases"], h["flags_off"]), (0.5, 2, []))
        self.assertTrue(h["break_rate_alert"])  # 0.5 > 0.25
        self.assertEqual(health["train"]["sequence"], 3)

    def test_pause_resume_and_lease_expiry(self):
        arch, triage, ex = self.clients["architect"], self.clients["triage"], self.clients["executor"]
        arch.call("control/pause", {"scope": "stage", "target": "execute", "reason": "test", "drain": True})
        self.assertCode(-32007, ex.call, "work/claim", {"stage": "execute"})
        arch.call("control/resume", {"scope": "stage", "target": "execute"})
        self.assertTrue("paused" in arch.call("control/status"))

        fnd = self.clients["finder"].publish("finding", ["SCN-SEARCH-FIND-PRODUCT"], {
            "kind": "exploratory", "title": "Search for 'kettle' shows an empty page", "summary": "No suggestions.",
            "severity": "minor", "confidence": 0.8, "fingerprint": "kettle-empty-0001",
            "observed_at": "2026-12-17T10:00:00Z", "criterion_ids": ["SCN-SEARCH-FIND-PRODUCT#AC3"],
            "evidence": [{"kind": "note", "summary": "Tried in staging."}]})
        task = triage.publish("task", ["SCN-SEARCH-FIND-PRODUCT"], {
            "title": "Show suggestions when search finds nothing", "kind": "fix",
            "goal": "Visitors see suggestions instead of an empty page.",
            "criterion_ids": ["SCN-SEARCH-FIND-PRODUCT#AC3"], "source_finding_ids": [fnd["id"]],
            "priority": {"score": 12.0, "inputs": {"severity": "minor"}}, "max_attempts": 2},
            [{"rel": "derived_from", "id": fnd["id"]}])
        arch.call("control/policy", {"set": {"lease_ttl_seconds": 1}})
        try:
            claim = ex.call("work/claim", {"stage": "execute"})
            self.assertEqual(claim["item"]["subject_id"], task["id"])
            time.sleep(2.2)  # TTL passes; the server's reaper returns the task to ready
            self.assertEqual(ex.get(task["id"])["state"]["state"], "ready")
            self.assertCode(-32006, ex.publish, "result", ["SCN-SEARCH-FIND-PRODUCT"], {
                "task_id": task["id"], "attempt": 1, "lease_id": claim["lease_id"], "outcome": "submitted",
                "summary": "too late"})
        finally:
            arch.call("control/policy", {"set": {"lease_ttl_seconds": 300}})
        health = arch.call("architect/rollup", {"scenario_id": "SCN-SEARCH-FIND-PRODUCT"})["scenarios"][0]
        self.assertEqual(health["status"], "amber")  # open minor work


class GateRuleCompatibilityTest(unittest.TestCase):
    """Configs and servers of different ages: a gate rule is enforced or refused, never silently ignored."""

    def setUp(self):
        spec = importlib.util.spec_from_file_location("factory_server", HERE / "factory_server.py")
        self.fs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.fs)
        self.cfg = json.loads(CONFIG.read_text())
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def factory(self, gates):
        return self.fs.Factory({**self.cfg, "gates": gates}, CONFIG.parent, Path(self.tmp.name) / "ledger.jsonl")

    def test_a_config_using_a_rule_the_server_lacks_is_refused(self):
        # A config written for a newer server, loaded by this one: refused at startup, not ignored.
        gate = {"id": "newer", "handoff": "intake", "kind": "human", "reviewers": [],
                "when": {"severity_at_least": "major", "confidence_below": 0.5}}
        with self.assertRaisesRegex(ValueError, "confidence_below"):
            self.factory([gate])

    def test_an_old_config_matches_as_before(self):
        # A config written before evidence levels: the level never changes what its gates match.
        gate = {"id": "major", "handoff": "intake", "kind": "human", "reviewers": [],
                "when": {"severity_at_least": "major"}}
        f = self.factory([gate])
        for n, level in enumerate([None, "code_only", "reproduced"]):
            for sev, held in (("major", True), ("minor", False)):
                sid = f"fnd_{n}_{sev}"
                body = {"kind": "code", "severity": sev, **({"evidence_level": level} if level else {})}
                f.records[sid] = {"type": "finding", "scenario_ids": ["SCN-CHECKOUT-PAY-CARD"], "body": body}
                self.assertEqual(f._gate_matches(f.gates[0], sid), held, (sev, level))

    def test_the_server_lists_every_rule_it_enforces(self):
        self.assertIn("evidence_level_below", self.fs.GATE_WHEN_RULES)
        import ast
        import re
        validate = (ROOT / "tools" / "validate.py").read_text()
        listed = re.search(r"^GATE_WHEN_RULES = (\(.*\))$", validate, re.M).group(1)
        self.assertEqual(ast.literal_eval(listed), self.fs.GATE_WHEN_RULES)  # the validator checks the same rules


class ExposureTest(unittest.TestCase):
    """The server refuses to listen beyond localhost without a token per component."""

    def test_evidence_level_gate_match(self):
        spec = importlib.util.spec_from_file_location("factory_server", HERE / "factory_server.py")
        fs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fs)
        cfg = json.loads(CONFIG.read_text())
        gate = {"id": "reproduce-major", "handoff": "intake", "kind": "human", "reviewers": [],
                "when": {"severity_at_least": "major", "evidence_level_below": "reproduced"}}
        with tempfile.TemporaryDirectory() as tmp:
            f = fs.Factory({**cfg, "gates": [gate]}, CONFIG.parent, Path(tmp) / "ledger.jsonl")
            cases = [("major", "code_only", True), ("major", None, True), ("major", "reproduced", False),
                     ("minor", "code_only", False)]
            for n, (sev, level, held) in enumerate(cases):
                body = {"kind": "code", "severity": sev, **({"evidence_level": level} if level else {})}
                f.records[f"fnd_{n}"] = {"type": "finding", "scenario_ids": ["SCN-CHECKOUT-PAY-CARD"], "body": body}
                self.assertEqual(f._gate_matches(f.gates[0], f"fnd_{n}"), held, (sev, level))
            bad = {**gate, "when": {"evidence_level_below": "hunch"}}
            with self.assertRaises(ValueError):
                fs.Factory({**cfg, "gates": [bad]}, CONFIG.parent, Path(tmp) / "ledger2.jsonl")

    def test_exposure_rules(self):
        spec = importlib.util.spec_from_file_location("factory_server", HERE / "factory_server.py")
        fs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fs)
        cfg = {"components": {"allow_unlisted": False, "entries": [
            {"name": "a", "role": "finder", "token_env": "FP_TEST_TOKEN_A"},
            {"name": "b", "role": "executor", "token_env": "FP_TEST_TOKEN_B"}]}}
        fs.check_exposure(cfg, "127.0.0.1")  # localhost needs nothing
        with self.assertRaises(SystemExit):
            fs.check_exposure(cfg, "0.0.0.0")  # no tokens set
        import os
        os.environ.update(FP_TEST_TOKEN_A="t1", FP_TEST_TOKEN_B="t1")
        try:
            with self.assertRaises(SystemExit):
                fs.check_exposure(cfg, "0.0.0.0")  # shared token
            os.environ["FP_TEST_TOKEN_B"] = "t2"
            fs.check_exposure(cfg, "0.0.0.0")
            with self.assertRaises(SystemExit):
                fs.check_exposure({"components": {**cfg["components"], "allow_unlisted": True}}, "0.0.0.0")
        finally:
            os.environ.pop("FP_TEST_TOKEN_A", None)
            os.environ.pop("FP_TEST_TOKEN_B", None)


if __name__ == "__main__":
    unittest.main()
