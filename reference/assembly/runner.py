import json
import os
import shutil
import subprocess
import sys

from reference.contracts import output_validator
from .catalog import schema


def preflight(assembly):
    for binding in [*assembly.components.values(), *assembly.advisors]:
        m = binding.manifest
        needs = m.get("needs", {})
        if needs.get("env") or needs.get("network") or m.get("env"):
            raise ValueError(f"{m['name']}: the demo does not supply environment variables or network access")
        for tool in needs.get("tools", []):
            if not shutil.which(tool, path=os.defpath):
                raise ValueError(f"{m['name']}: missing tool {tool}")


def envelope(binding, component, spec, product, *, item=None, context=None, guidance=""):
    m = binding.manifest
    kind = m["kind"]
    doc = {"contract": m["contract"], "fp": spec["fp"], "kind": kind, "component": component,
           "plugin": {"name": m["name"], "settings": binding.settings}, "spec": spec,
           "product": product, "guidance": "\n".join(filter(None, [binding.guidance, guidance])),
           "item": item, "context": context or {}}
    schema("plugin-input").validate(doc)
    return doc


def invoke(binding, component, spec, product, **kwargs):
    return run_plugin(binding, envelope(binding, component, spec, product, **kwargs))


def run_plugin(binding, doc):
    m = binding.manifest
    kind = m["kind"]
    schema("plugin-input").validate(doc)
    if doc["kind"] != kind or doc["plugin"] != {"name": m["name"], "settings": binding.settings}:
        raise ValueError("plugin binding mismatch")
    cmd = list(m["command"])
    if cmd[0] in ("python", "python3"):
        cmd[0] = sys.executable
    process = subprocess.run(cmd, cwd=binding.folder, input=json.dumps(doc), text=True,
                             stdout=subprocess.PIPE, timeout=m.get("timeout_s", 30), check=True,
                             env={"PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1"})
    answer = json.loads(process.stdout)
    output_validator(schema, kind, task=True).validate(answer)
    return answer


def plan(assembly, spec, product, health, recent, *, call=invoke):
    name = assembly.roles["architect"]
    context = {"health": health, "recent": recent, "targets": assembly.targets}
    advice = []
    for advisor in assembly.advisors:
        answer = call(advisor, name, spec, product, context=context)
        advice.append({"plugin": advisor.manifest["name"], "version": advisor.manifest["version"], "answer": answer})
    answer = call(assembly.components[name], name, spec, product, context={**context, "advice": advice})
    if answer.get("spec_changes") and not assembly.allow_spec_changes:
        raise ValueError("spec proposals disabled for this architect")
    for change in answer.get("spec_changes", []):
        schema("scenario").validate(change["scenario"])
    active = {s["id"] for s in spec["scenarios"] if s["status"] == "active"}
    for trigger in answer.get("triggers", []):
        if trigger["component"] not in assembly.targets or not set(trigger.get("scenario_ids", [])) <= active:
            raise ValueError(f"unauthorized trigger: {trigger['component']}")
    return answer
