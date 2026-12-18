#!/usr/bin/env python3
"""Validate the Factory Protocol examples against the JSON Schemas.

    python3 tools/validate.py                     # examples/minimal
    python3 tools/validate.py --records ledger.jsonl   # also check a ledger written by the server

Dependencies: unlike the stdlib-only reference code, this tool needs the
third-party packages `jsonschema` (with `referencing`) and `PyYAML`. They are
used only here. Schemas are resolved locally from schema/<revision>/ through a
referencing Registry; nothing is fetched from the network.

Checks
  1. every examples/minimal/records/*.json against its record schema, and the
     decision-model examples in examples/minimal/decisions/*.json
     (docs/rfc-decision-models.md), whose links may point at the main records;
  2. spec.yaml and spec.json against spec-document.schema.json;
  3. yaml/json pairs hold the same content (factory.* may differ only in the
     extension of its `spec` path);
  4. the factory config: gates name known handoffs (flag_flip included), gate
     reviewers are listed, and the release_train, flags.auto_disable and
     break_rate_alert policies are well formed;
  5. every link and body reference in the sample records resolves to another
     sample record, or to a scenario or criterion in the spec;
  6. protocol rules the schemas cannot express: scenario_ids is non-empty except
     on unmapped findings, their triage decisions and factory-scope server events;
     only the server signs as role "server"; release flags are bound to the
     release's scenarios; trains only move forward; who may flip a flag with
     which trigger; flag_flipped events replay to a consistent flag state;
  7. negative checks: mutated samples that break a rule (a wrong id prefix, a
     release without train or flags, a rollback, a flag change without its
     threshold, ...) must be rejected by the schemas;
  8. plugins (plugins/README.md): every examples/plugins/*/ (or each --plugin DIR)
     has a valid plugin.json, its examples/input.json is valid plugin input, and
     running the plugin on that input prints an answer valid for its kind;
  9. bench cases: every examples/bench/BENCH-*.yaml or *.json is valid against
     bench-case.schema.json and its scenario and criterion ids are in the spec;
     every examples/bench/*-result.json holds finder_bench entries valid against
     scorecard.schema.json that cover their fixed case set (one entry per case,
     tainted ones counted), with negative checks for each rule.
Exit status is 1 when any check fails.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    import yaml
    from reference.contracts import REVISION, SCHEMA_DIR, load_schemas, output_validator
    from reference.provenance import self_consistency_problem
    from reference.validation import validation_problem
except ImportError as e:  # pragma: no cover
    sys.exit(f"tools/validate.py needs jsonschema and PyYAML: {e}")

EXAMPLE = ROOT / "examples" / "minimal"
SCHEMA_FOR = {
    "finding": "finding", "triage_decision": "triage-decision", "task": "task", "result": "result",
    "validation": "validation", "gate_decision": "gate-decision", "release": "release",
    "flag_change": "flag-change", "feedback": "feedback", "spec_change": "spec-change", "event": "event",
}
PREFIX = {"finding": "fnd", "triage_decision": "tri", "task": "tsk", "result": "res", "validation": "val",
          "gate_decision": "gat", "release": "rel", "flag_change": "flg", "feedback": "fbk", "spec_change": "spc",
          "event": "evt"}
HANDOFFS = ("intake", "dispatch", "submission", "verdict", "release", "publish", "flag_flip", "spec_change")
FACTORY_EVENT_KINDS = ("component_joined", "component_left", "control_changed", "component_triggered")
# (trigger) -> (producer role, allowed actions); "human" means an authenticated person (HumanRef).
FLAG_TRIGGER_RULES = {"release": ("finisher", {"create"}), "fix_released": ("finisher", {"enable"}),
                      "auto_threshold": ("architect", {"disable"}),
                      "human": ("human", {"create", "enable", "disable", "set_rollout"})}
AUTO_DISABLE_METRICS = ("regressions", "break_rate")
BODY_REFS = ("task_id", "result_id", "subject_id", "release_id", "finding_id", "duplicate_of", "flag_change_id")
BODY_REF_LISTS = ("finding_ids", "source_finding_ids", "task_ids", "validation_ids")
# Event subjects may be non-record ids such as "stage:execute" for control events.
ID_LIKE = re.compile(r"^([a-z]{3}_[0-9A-Z]{26}|SCN-[A-Z0-9-]+(#AC[0-9]+)?)$")

failures: list[str] = []


def check(ok: bool, what: str):
    print(f"  {'ok  ' if ok else 'FAIL'}  {what}")
    if not ok:
        failures.append(what)


def schema_errors(v, doc):
    return [f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}" for e in v.iter_errors(doc)]


def load(path: Path):
    text = path.read_text(encoding="utf-8")
    return yaml.safe_load(text) if path.suffix in (".yaml", ".yml") else json.loads(text)


def spec_index(spec, records=()):
    """Scenario ids and criterion ids known to the spec, plus any proposed by spec_change records."""
    scenarios = list(spec["scenarios"]) + [r["body"]["scenario"] for r in records if r["type"] == "spec_change"]
    scn = {s["id"] for s in scenarios}
    crit = {f"{s['id']}#{e['id']}" for s in scenarios for e in s["expected"]}
    return scn, crit


def check_records(records, label, validator, spec, context=()):
    """Check records; context records count for link resolution but are not checked again."""
    by_id = {r.get("id"): r for r in list(context) + list(records)}
    scn_ids, crit_ids = spec_index(spec, records)
    print(f"\n{label}: {len(records)} records against their schemas")
    for r in records:
        rtype = r.get("type")
        if rtype not in SCHEMA_FOR:
            check(False, f"{r.get('id')}: unknown type {rtype!r}")
            continue
        errs = schema_errors(validator(SCHEMA_FOR[rtype]), r)
        check(not errs, f"{r['id']} ({rtype}) valid" + ("" if not errs else ": " + "; ".join(errs[:3])))

    print(f"\n{label}: protocol rules and link resolution")
    unmapped_findings = {r["id"] for r in records if r["type"] == "finding" and not r["scenario_ids"]}
    for r in records:
        rid, b = r["id"], r["body"]
        check(rid.startswith(PREFIX[r["type"]] + "_"), f"{rid}: id prefix matches type {r['type']}")
        exempt = (r["type"] == "finding" or (r["type"] == "triage_decision" and b.get("outcome") == "unmapped")
                  or (r["type"] == "event" and (b.get("subject_id") in unmapped_findings
                                                or b.get("kind") in FACTORY_EVENT_KINDS)))
        check(bool(r["scenario_ids"]) or exempt, f"{rid}: scenario_ids non-empty")
        by_server = r["producer"].get("role") == "server"
        check(by_server == (r["type"] == "event") and (not by_server or r["producer"]["component_id"] == "server"),
              f"{rid}: signed by the server if and only if it is an event")
        refs = [l["id"] for l in r["links"]]
        refs += [b[k] for k in BODY_REFS if isinstance(b.get(k), str)
                 and not (r["type"] == "event" and k == "subject_id" and not ID_LIKE.match(b[k]))]
        refs += [x for k in BODY_REF_LISTS for x in b.get(k, [])]
        refs += list(b.get("criterion_ids", []))
        refs += r["scenario_ids"]
        unresolved = [x for x in refs if x not in by_id and x not in scn_ids and x not in crit_ids]
        check(not unresolved, f"{rid}: {len(refs)} references resolve" + (f"; unresolved {unresolved}" if unresolved else ""))
        rule = RULES.get(r["type"])
        if rule and not schema_errors(validator(SCHEMA_FOR[r["type"]]), r):
            for problem in rule(r, by_id):
                check(False, f"{rid}: {problem}")
    check_trains_and_flags(records, label)


def rule_release(r, by_id):
    b = r["body"]
    for f in b.get("flags", []):
        if f["scenario_id"] not in r["scenario_ids"]:
            yield f"flag {f['flag_key']} is bound to {f['scenario_id']}, not one of the release's scenarios"
    keys = [f["flag_key"] for f in b.get("flags", [])]
    if len(keys) != len(set(keys)):
        yield "a flag is listed twice"


def rule_flag_change(r, by_id):
    b, p = r["body"], r["producer"]
    role, actions = FLAG_TRIGGER_RULES[b["trigger"]]
    who = "human" if "principal" in p else p.get("role")
    if who != role:
        yield f"trigger {b['trigger']} must come from {role}, not {who}"
    if b["action"] not in actions:
        yield f"trigger {b['trigger']} allows actions {sorted(actions)}, not {b['action']}"
    rel = by_id.get(b.get("release_id"))
    if rel and b["trigger"] in ("release", "fix_released"):
        listed = [f for f in rel["body"].get("flags", []) if f["flag_key"] == b["flag_key"]]
        if not listed or listed[0]["scenario_id"] != r["scenario_ids"][0]:
            yield f"release {rel['id']} does not list flag {b['flag_key']} on {r['scenario_ids'][0]}"
    th = b.get("threshold")
    if th and th["observed"] < th["limit"]:
        yield f"threshold not crossed: {th['metric']} {th['observed']} < {th['limit']}"


def rule_feedback(r, by_id):
    b = r["body"]
    for imp in b.get("impact", []):
        if imp["scenario_id"] not in r["scenario_ids"]:
            yield f"impact on {imp['scenario_id']}, which is not in scenario_ids"
    for key, rtype in (("release_id", "release"), ("finding_id", "finding"), ("flag_change_id", "flag_change")):
        target = by_id.get(b.get(key))
        if target and target["type"] != rtype:
            yield f"body.{key} points at a {target['type']}, not a {rtype}"


def rule_validation(r, by_id):
    body = r["body"]
    task = by_id.get(body["task_id"])
    result = by_id.get(body["result_id"])
    if task and task["type"] == "task":
        problem = validation_problem(body, task["body"])
        if problem:
            yield problem
    if result and result["producer"].get("component_id") == r["producer"].get("component_id"):
        yield "the executor cannot validate its own result"


def rule_finding(r, by_id):
    ib = r["body"].get("introduced_by")
    problem = ib and self_consistency_problem(ib)
    if problem:
        yield f"introduced_by: {problem}"


RULES = {"validation": rule_validation, "release": rule_release, "flag_change": rule_flag_change, "feedback": rule_feedback,
         "finding": rule_finding}


def check_trains_and_flags(records, label):
    """Trains move forward in ledger order; flag_flipped events replay to a consistent state."""
    releases = [r for r in records if r["type"] == "release"]
    seqs, seen = [], {}
    for r in releases:
        t = r["body"]["train"]
        if seen.setdefault(t["id"], t["sequence"]) != t["sequence"]:
            check(False, f"{r['id']}: train {t['id']} changed its sequence")
        seqs.append(t["sequence"])
    if releases:
        check(seqs == sorted(seqs), f"{label}: release trains only move forward ({seqs})")
    flips = [r for r in records if r["type"] == "event" and r["body"]["kind"] == "flag_flipped"]
    state: dict[str, str] = {}
    ok = True
    for e in flips:
        b = e["body"]
        key = b["data"]["flag_key"]
        if state.get(key) != b.get("from") or b["to"] not in ("on", "off", "partial") \
                or e["scenario_ids"] != [b["data"]["scenario_id"]]:
            ok = False
            check(False, f"{e['id']}: flag {key} flipped from {b.get('from')} but was {state.get(key)}")
        state[key] = b["to"]
    if flips:
        check(ok, f"{label}: {len(flips)} flag_flipped events replay cleanly; final {state}")


def check_config(fj):
    gates = fj.get("gates", [])
    check(all(g.get("handoff") in HANDOFFS for g in gates), "factory gates name known handoffs")
    reviewers = {r["principal"] for r in fj.get("reviewers", [])}
    check(all(set(g.get("reviewers", [])) <= reviewers for g in gates), "every gate reviewer is in the reviewers list")
    pol = fj.get("policies", {})
    cadence = pol.get("release_train", {}).get("cadence_hours", 8)
    check(isinstance(cadence, (int, float)) and cadence > 0, f"policies.release_train.cadence_hours > 0 ({cadence})")
    rules = pol.get("flags", {}).get("auto_disable", [])
    check(all(r.get("metric") in AUTO_DISABLE_METRICS and isinstance(r.get("limit"), (int, float)) for r in rules),
          f"policies.flags.auto_disable rules use metrics {list(AUTO_DISABLE_METRICS)} with a numeric limit")
    alert = pol.get("break_rate_alert", {})
    check(0 <= alert.get("limit", 0.25) <= 1 and int(alert.get("window_releases", 8)) >= 1,
          "policies.break_rate_alert has limit within 0..1 and window_releases >= 1")
    fresh = pol.get("spec_freshness", {}).get("max_unverified_trains", 3)
    check(isinstance(fresh, int) and fresh >= 1, f"policies.spec_freshness.max_unverified_trains >= 1 ({fresh})")
    check(any(g.get("handoff") == "flag_flip" for g in gates), "a gate sits at the flag_flip handoff")


def _set(path, value):
    def mutate(doc):
        *parents, last = path
        for k in parents:
            doc = doc[k]
        if value is _DELETE:
            doc.pop(last, None)
        else:
            doc[last] = value
    return mutate


_DELETE = object()
NEGATIVE = [  # (what must be rejected, sample type, mutation)
    ("id prefix that does not match the type", "release", _set(["id"], "tsk_01M9X066B6FRAY7Y9MTHF4ZAMK")),
    ("release without train", "release", _set(["body", "train"], _DELETE)),
    ("release without flags", "release", _set(["body", "flags"], _DELETE)),
    ("release with an empty flags list", "release", _set(["body", "flags"], [])),
    ("release status rolled_back", "release", _set(["body", "status"], "rolled_back")),
    ("train sequence 0", "release", _set(["body", "train", "sequence"], 0)),
    ("producer role hub", "event", _set(["producer", "role"], "hub")),
    ("flag change on two scenarios", "flag_change",
     _set(["scenario_ids"], ["SCN-CHECKOUT-PAY-CARD", "SCN-SEARCH-FIND-PRODUCT"])),
    ("flag change with trigger release but no release_id", "flag_change", _set(["body", "release_id"], _DELETE)),
    ("auto_threshold flag change without threshold", "flag_change", _set(["body", "trigger"], "auto_threshold")),
    ("set_rollout without rollout_percent", "flag_change",
     lambda d: (d["body"].update(action="set_rollout", trigger="human"), d["body"].pop("rollout_percent"))),
    ("bad flag key", "flag_change", _set(["body", "flag_key"], "Checkout Pay")),
    ("flag_flipped feedback without flag_change_id", "feedback", _set(["body", "kind"], "flag_flipped")),
    ("regression feedback without finding_id and severity", "feedback", _set(["body", "kind"], "regression")),
    ("impact break_rate above 1", "feedback", _set(["body", "impact", 0, "break_rate"], 1.5)),
    ("accepted triage decision without task_id", "triage_decision", _set(["body", "task_id"], _DELETE)),
    ("needs_input result without a question", "result", _set(["body", "outcome"], "needs_input")),
    ("event id with a rel_ prefix", "event", _set(["id"], "rel_01MA4QH6W4QA6VEN3PAGY7DNQ0")),
    ("introduced_by pointing at a dashboard", "finding", _set(["body", "introduced_by", "refs", 0, "kind"], "dashboard")),
    ("introduced_by without a method", "finding", _set(["body", "introduced_by", "method"], _DELETE)),
    ("introduced_by with a short commit ID", "finding", _set(["body", "introduced_by", "commit"], "9c4e1d7")),
    ("introduced_by with a commit but no repository", "finding",
     _set(["body", "introduced_by", "repository"], _DELETE)),
]
POSITIVE = [  # (what must be accepted, sample type, mutation)
    ("factory-scope event with empty scenario_ids", "event",
     lambda d: (d.update(scenario_ids=[], links=[]),
                d["body"].update(kind="component_joined", subject_id="executor-1a2b3c4d", reason="initialize"),
                d["body"].pop("from"), d["body"].pop("to"))),
]


def check_negative(records, validator):
    print("\nNegative checks: the schemas reject what the protocol forbids")
    sample = {r["type"]: r for r in records}
    for what, rtype, mutate in NEGATIVE:
        doc = copy.deepcopy(sample[rtype])
        mutate(doc)
        check(bool(schema_errors(validator(SCHEMA_FOR[rtype]), doc)), f"rejected: {what}")
    for what, rtype, mutate in POSITIVE:
        doc = copy.deepcopy(sample[rtype])
        mutate(doc)
        errs = schema_errors(validator(SCHEMA_FOR[rtype]), doc)
        check(not errs, f"accepted: {what}" + ("" if not errs else ": " + "; ".join(errs[:3])))


DECISION_NEGATIVE = [
    ("a person's gate decision signed by a component", "gat_01M9WVC2T8N5Q1G7S3M0K6Y4W2",
     _set(["producer"], {"component_id": "gate-auto-4c2e9a10", "role": "gate"})),
    ("a model's gate decision signed by a person", "gat_01M9WVA0R3K6T2E8Q5N1H7C4D9",
     _set(["producer"], {"principal": "release-manager@example.com"})),
    ("a decided attempt without its answer", "gat_01M9WVA0R3K6T2E8Q5N1H7C4D9",
     _set(["body", "decision_trace", "attempts", 0, "answer"], _DELETE)),
    ("an unsure attempt without a reason", "gat_01M9WVB7S1M4P8F2R6K3J9X5V0",
     _set(["body", "decision_trace", "attempts", 0, "reason"], _DELETE)),
    ("a choice question with no options", "gat_01M9WVA0R3K6T2E8Q5N1H7C4D9",
     _set(["body", "decision_trace", "question", "criteria"], {})),
    ("a decision trace without state_digest", "tri_01M9WVD5V2P7R3H9T1N8M4Z6X0",
     _set(["body", "decision_traces", 0, "state_digest"], _DELETE)),
]


def check_decision_negative(records, validator):
    print("\nNegative checks: decision traces")
    by_id = {r["id"]: r for r in records}
    for what, rid, mutate in DECISION_NEGATIVE:
        doc = copy.deepcopy(by_id[rid])
        mutate(doc)
        check(bool(schema_errors(validator(SCHEMA_FOR[doc["type"]]), doc)), f"rejected: {what}")


def check_plugin(folder: Path, validator):
    """Manifest, sample input, and one real run whose answer must match the plugin's kind."""
    label = folder.name
    mf = folder / "plugin.json"
    if not mf.exists():
        check(False, f"{label}: plugin.json exists")
        return
    manifest = json.loads(mf.read_text(encoding="utf-8"))
    errs = schema_errors(validator("plugin-manifest"), manifest)
    check(not errs, f"{label}: plugin.json valid" + ("" if not errs else ": " + "; ".join(errs[:3])))
    if errs:
        return
    sample = folder / "examples" / "input.json"
    if not sample.exists():
        check(False, f"{label}: examples/input.json exists (a sample input to try the plugin with)")
        return
    doc = json.loads(sample.read_text(encoding="utf-8"))
    errs = schema_errors(validator("plugin-input"), doc)
    check(not errs, f"{label}: examples/input.json valid plugin input" + ("" if not errs else ": " + "; ".join(errs[:3])))
    check(doc.get("kind") == manifest["kind"], f"{label}: sample input kind matches the manifest")
    if errs or doc.get("kind") != manifest["kind"]:
        return
    cmd = list(manifest["command"])
    if cmd[0] in ("python", "python3"):
        cmd[0] = sys.executable
    try:
        r = subprocess.run(cmd, cwd=folder, env={"PATH": os.defpath}, input=json.dumps(doc), capture_output=True, text=True,
                           encoding="utf-8", timeout=min(int(manifest.get("timeout_s", 120)), 300))
    except (OSError, subprocess.TimeoutExpired) as e:
        check(False, f"{label}: runs on its sample input ({e})")
        return
    check(r.returncode == 0, f"{label}: exits 0 on its sample input" + ("" if r.returncode == 0 else f": {r.stderr[-300:]}"))
    answer = None
    for line in reversed((r.stdout or "").strip().splitlines()):
        try:
            v = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(v, dict):
            answer = v
            break
    check(answer is not None, f"{label}: prints a JSON answer on stdout")
    if answer is None:
        return
    v = output_validator(validator, manifest["kind"], task=doc.get("item") is not None)
    errs = schema_errors(v, answer)
    check(not errs, f"{label}: answer valid for kind {manifest['kind']}" + ("" if not errs else ": " + "; ".join(errs[:3])))


def finder_bench_problems(entry):
    """Rules the schema can't express: the cases cover the fixed set, and the rates come from it."""
    cases, n = entry["cases"], entry["case_set"]["case_count"]
    ids = [c["case_id"] for c in cases]
    if len(ids) != len(set(ids)) or len(ids) != n:
        yield f"{len(ids)} distinct cases scored for a case set of {n}: every case is scored once, none dropped"
    tainted = sum(c["score"] == "tainted" for c in cases)
    if entry["tainted"] != tainted:
        yield f"tainted is {entry['tainted']} but {tainted} cases are tainted"
    caught = sum(c["score"] == "caught" for c in cases)
    if abs(entry["catch_rate"] - caught / n) > 0.005:
        yield f"catch_rate {entry['catch_rate']} is not caught over the case set ({caught}/{n})"


FINDER_BENCH_NEGATIVE = [  # (what must be rejected, mutation of one finder_bench entry)
    ("a catch rate without noise", _set(["noise"], _DELETE)),
    ("a catch rate without cost", _set(["cost_per_case_usd"], _DELETE)),
    ("results without a fixed case set", _set(["case_set"], _DELETE)),
    ("a tainted case without a reason", _set(["cases", 3, "taint"], _DELETE)),
    ("a cited-after-merge taint without the leaks", _set(["cases", 3, "leaks"], _DELETE)),
    ("a taint reason on a case scored caught", _set(["cases", 0, "taint"], ["isolation_breach"])),
]
FINDER_BENCH_RULE_NEGATIVE = [  # rejected by finder_bench_problems
    ("a tainted case dropped from the results", lambda e: (e["cases"].pop(3), e.update(tainted=0))),
    ("a catch rate over untainted cases only", _set(["catch_rate"], 1 / 3)),
]
BENCH_NEGATIVE = [  # (what must be rejected, mutation of a bench case)
    ("detection without a frozen snapshot", _set(["detection", "at_merge"], _DELETE)),
    ("a snapshot without a digest", _set(["detection", "at_merge", "digest"], _DELETE)),
    ("an introducing change with a short commit", _set(["detection", "introduced_by", "commit"], "9b41e07")),
]


def check_bench(validator, spec):
    scn_ids, crit_ids = spec_index(spec)
    bench = ROOT / "examples" / "bench"
    entry_v = validator("scorecard").evolve(schema={"$ref": validator("scorecard").schema["$id"]
                                                   + "#/properties/finder_bench/items"})
    for path in sorted(bench.glob("*-result.json")):
        for entry in load(path)["finder_bench"]:
            errs = schema_errors(entry_v, entry)
            check(not errs, f"{path.name}: {entry['finder']} valid finder_bench entry" + ("" if not errs else ": " + "; ".join(errs[:3])))
            problems = list(finder_bench_problems(entry)) if not errs else []
            check(not problems, f"{path.name}: {entry['finder']} covers its fixed case set" + ("" if not problems else ": " + "; ".join(problems)))
            for what, mutate in FINDER_BENCH_NEGATIVE:
                doc = copy.deepcopy(entry)
                mutate(doc)
                check(bool(schema_errors(entry_v, doc)), f"rejected: {what}")
            for what, mutate in FINDER_BENCH_RULE_NEGATIVE:
                doc = copy.deepcopy(entry)
                mutate(doc)
                check(bool(list(finder_bench_problems(doc))), f"rejected: {what}")
    for path in sorted(bench.glob("BENCH-*.[jy]*")):
        case = load(path)
        errs = schema_errors(validator("bench-case"), case)
        check(not errs, f"{path.name} valid against bench-case.schema.json" + ("" if not errs else ": " + "; ".join(errs[:3])))
        refs = list(case.get("scenario_ids", [])) + list(case.get("detection", {}).get("expected_catch", {}).get("criterion_ids", []))
        unresolved = [x for x in refs if x not in scn_ids and x not in crit_ids]
        check(not unresolved, f"{path.name}: scenario and criterion ids are in the spec" + (f"; unresolved {unresolved}" if unresolved else ""))
        if "detection" in case:
            for what, mutate in BENCH_NEGATIVE:
                doc = copy.deepcopy(case)
                mutate(doc)
                check(bool(schema_errors(validator("bench-case"), doc)), f"rejected: {what}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--example", default=str(EXAMPLE), help="example directory (default examples/minimal)")
    ap.add_argument("--records", action="append", default=[], help="also check a JSONL ledger file")
    ap.add_argument("--plugin", action="append", default=[], help="check only this plugin folder (repeatable)")
    a = ap.parse_args(argv)
    example = Path(a.example)
    validator = load_schemas()
    if a.plugin:
        print("Plugins")
        for d in a.plugin:
            check_plugin(Path(d).resolve(), validator)
        print(f"\n{'FAILED: ' + str(len(failures)) + ' check(s)' if failures else 'All checks passed.'}")
        return 1 if failures else 0

    print(f"Schemas: {SCHEMA_DIR.relative_to(ROOT)}")
    print("\nSpec documents")
    spec = None
    for name in ("spec.yaml", "spec.json"):
        doc = load(example / name)
        errs = schema_errors(validator("spec-document"), doc)
        check(not errs, f"{name} valid against spec-document.schema.json" + ("" if not errs else ": " + "; ".join(errs[:3])))
        spec = spec or doc

    print("\nYAML/JSON pairs")
    check(load(example / "spec.yaml") == load(example / "spec.json"), "spec.yaml == spec.json")
    fy, fj = load(example / "factory.yaml"), load(example / "factory.json")
    for d in (fy, fj):
        d["spec"] = str(Path(d.get("spec", "")).with_suffix(""))
    check(fy == fj, "factory.yaml == factory.json (ignoring the spec path's extension)")
    print("\nFactory config")
    check_config(fj)

    records = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((example / "records").glob("*.json"))]
    types = {r["type"] for r in records}
    print("\nSample records")
    check(set(SCHEMA_FOR) <= types, "one sample of every record type" +
          ("" if set(SCHEMA_FOR) <= types else f"; missing {sorted(set(SCHEMA_FOR) - types)}"))
    check_records(records, "examples/minimal/records", validator, spec)
    check_negative(records, validator)

    decisions = example / "decisions"
    if decisions.is_dir():
        extra = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(decisions.glob("*.json"))]
        check_records(extra, "examples/minimal/decisions", validator, spec, context=records)
        check_decision_negative(extra, validator)

    print("\nBench cases")
    check_bench(validator, spec)

    print("\nPlugins")
    for d in sorted((ROOT / "examples" / "plugins").glob("*/")):
        check_plugin(d, validator)

    for ledger in a.records:
        lines = [json.loads(line) for line in Path(ledger).read_text(encoding="utf-8").splitlines() if line.strip()]
        check_records(lines, ledger, validator, spec)

    print(f"\n{'FAILED: ' + str(len(failures)) + ' check(s)' if failures else 'All checks passed.'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
