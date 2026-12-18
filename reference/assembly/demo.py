import hashlib
import shutil
import tempfile
import threading
from contextlib import ExitStack
from pathlib import Path

from reference.factory_server import Factory, FactoryHTTPServer, iso, make_handler
from reference.fp_client import FactoryClient
from reference.stubs.triage import rank
from reference.validation import validation_problem

from .catalog import read, schema
from .runner import invoke, plan, preflight

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
SITE = EXAMPLES / "plugins/missing-alt-text/examples/site"
FIXTURE = EXAMPLES / "assembly"


def validation_body(answer, item):
    task = item["record"]
    status = "not_tested" if answer["verdict"] == "inconclusive" else "fail"
    body = {"task_id": task["id"], "result_id": item["context"]["result"]["id"],
            "verdict": answer["verdict"], "notes": answer["reason"], "gap_closed": answer["gap_closed"],
            "checks": answer.get("checks", []),
            "criteria": [{"criterion_id": c["id"], "status": "pass" if c["met"] else status,
                          "evidence": c["evidence"]} for c in answer["criteria"]]}
    problem = validation_problem(body, task["body"])
    if problem:
        raise ValueError(problem)
    return body


class Demo:
    def __init__(self, assembly, clients, root):
        self.assembly = assembly
        self.clients = clients
        self.root = root
        self.spec = self.client("architect").call("spec/get")
        self.base = shutil.copytree(SITE, root / "original")
        self.candidate = shutil.copytree(self.base, root / "candidate")

    def client(self, role):
        return self.clients[self.assembly.roles[role]]

    def product(self, name):
        work = self.candidate if name == self.assembly.roles["executor"] else Path(tempfile.mkdtemp(dir=self.root))
        return {"name": self.spec["product"], "repo": str(self.base), "workdir": str(work)}

    def find(self):
        architect = self.client("architect")
        answer = plan(self.assembly, self.spec, self.product(architect.name),
                      architect.call("architect/rollup"), architect.query(limit=20))
        for change in answer.get("spec_changes", []):
            action = change["action"]
            architect.publish("spec_change", [change["scenario"]["id"]],
                              {**change, "action": "modify" if action == "update" else action,
                               "base_revision": self.spec["revision"]})
        for trigger in answer.get("triggers", []):
            architect.call("components/trigger", trigger)
            name = trigger["component"]
            binding = self.assembly.components[name]
            result = invoke(binding, name, self.spec, self.product(name), guidance=trigger["guidance"],
                            context={"scenario_ids": trigger.get("scenario_ids", [])})
            for problem in result["problems"]:
                sids = problem["scenario_ids"]
                if not sids or (trigger.get("scenario_ids") and not set(sids) <= set(trigger["scenario_ids"])):
                    raise ValueError("demo requires a mapped finding within the trigger scope")
                key = problem.get("signature") or problem["title"] + str(sorted(sids))
                self.clients[name].publish("finding", sids, {
                    "kind": binding.manifest.get("finder_kind", "code"), "title": problem["title"],
                    "summary": problem.get("summary", problem["title"]), "severity": problem["severity"],
                    "confidence": problem.get("confidence", 1), "observed_at": iso(),
                    "fingerprint": hashlib.sha256(key.encode()).hexdigest(),
                    "criterion_ids": problem.get("criterion_ids", []), "evidence": problem["evidence"],
                    **({"evidence_level": problem["evidence_level"]} if "evidence_level" in problem else {})})

    def claim(self, role, stage):
        client = self.client(role)
        claim = client.call("work/claim", {"stage": stage})
        item = claim["item"]
        if not item:
            raise ValueError(f"no work at {stage}, check gates and previous decisions")
        context = dict(item.get("context", {}))
        if role == "validator":
            context["candidate"] = str(self.candidate)
        answer = invoke(self.assembly.components[client.name], client.name, self.spec, self.product(client.name),
                        item=item["record"], context=context)
        return claim, answer

    def triage(self):
        claim, answer = self.claim("triage", "triage")
        finding = claim["item"]["record"]
        ids, body = finding["scenario_ids"], finding["body"]
        client = self.client("triage")
        if answer["decision"] not in ("accept", "reject"):
            raise ValueError("demo triage supports accept and reject")
        decision = {"finding_ids": [finding["id"]], "rationale": answer["reason"], "outcome": "rejected"}
        links = [{"rel": "derived_from", "id": finding["id"]}]
        if answer["decision"] == "accept":
            scenarios = [s for s in self.spec["scenarios"] if s["id"] in ids]
            criteria = body.get("criterion_ids") or [f"{s['id']}#{c['id']}" for s in scenarios for c in s["expected"]]
            priority = rank(finding, scenarios)
            task = client.publish("task", ids, {
                "title": body["title"], "kind": "fix", "goal": body["summary"], "criterion_ids": criteria,
                "source_finding_ids": [finding["id"]], "priority": priority, "max_attempts": 1
            }, links)
            decision.update(outcome="accepted", task_id=task["id"], priority=priority)
        client.publish("triage_decision", ids, decision, links)
        return decision["outcome"]

    def run(self):
        self.find()
        if not self.client("architect").query(type="finding"):
            return "no findings"
        if self.triage() == "rejected":
            return "rejected"
        claim, answer = self.claim("executor", "execute")
        item = claim["item"]
        task = item["record"]
        ids = task["scenario_ids"]
        done = answer["status"] == "done"
        self.client("executor").publish("result", ids, {
            "task_id": task["id"], "lease_id": claim["lease_id"], "attempt": item["attempt"],
            "summary": answer["summary"], "outcome": "submitted" if done else "cannot_complete",
            "behavior_change": answer.get("behavior_change", False)
        }, [{"rel": "addresses", "id": task["id"]}])
        if not done:
            return "blocked"
        claim, answer = self.claim("validator", "validate")
        validation = validation_body(answer, claim["item"])
        self.client("validator").publish("validation", ids, validation,
                                         [{"rel": "validates", "id": validation["result_id"]}])
        if answer["verdict"] != "pass":
            return answer["verdict"]
        claim, answer = self.claim("finisher", "release")
        finisher = self.client("finisher")
        if answer["decision"] == "hold":
            finisher.call("work/release", {"lease_id": claim["lease_id"], "reason": answer["reason"]})
            return "held"
        if len(ids) != 1:
            raise ValueError("demo releases one scenario")
        flag = {"flag_key": "checkout-card-label", "scenario_id": ids[0], "state": "on"}
        validation_ids = claim["item"]["context"]["validation_ids"]
        release = finisher.publish("release", ids, {
            "task_ids": [task["id"]], "validation_ids": validation_ids, "kind": "deploy", "status": "released",
            "flags": [flag], "notes": [{"scenario_id": ids[0], "note": answer["reason"]}],
            "train": {"id": "train-demo-1", "sequence": 1, "cadence_hours": 8, "departed_at": iso()}
        }, [{"rel": "derived_from", "id": rid} for rid in [task["id"], *validation_ids]])
        finisher.publish("flag_change", ids, {"flag_key": flag["flag_key"], "action": "create", "trigger": "release",
                                              "release_id": release["id"], "reason": "Local simulation only."},
                         [{"rel": "released_in", "id": release["id"]}])
        return "simulated release"


def demo(assembly):
    preflight(assembly)
    cfg = read(EXAMPLES / "minimal/factory.json")
    cfg["components"] = {"allow_unlisted": False, "entries": [
        {"name": name, "role": b.manifest["kind"]} for name, b in assembly.components.items()]}
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        root = Path(tmp)
        factory = Factory(cfg, FIXTURE, root / "ledger.jsonl")
        stack.callback(factory.stop)
        server = stack.enter_context(FactoryHTTPServer(("127.0.0.1", 0), make_handler(factory)))
        threading.Thread(target=server.serve_forever, args=(.05,), daemon=True).start()
        stack.callback(server.shutdown)
        clients = {}
        for name, binding in assembly.components.items():
            client = FactoryClient(f"http://127.0.0.1:{server.server_port}", binding.manifest["kind"], name)
            client.token = None
            clients[name] = stack.enter_context(client)
        outcome = Demo(assembly, clients, root).run()
        records = clients[assembly.roles["architect"]].query(limit=1000)
        for record in records:
            schema(record["type"].replace("_", "-")).validate(record)
        return {"outcome": outcome, "records": records}
