import json
from dataclasses import dataclass
from pathlib import Path

from jsonschema import Draft202012Validator

from referencing import Registry
from referencing.exceptions import Unresolvable

from reference.contracts import load_schemas

schema = load_schemas()
ROLES = ("architect", "finder", "triage", "executor", "validator", "finisher")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def output_schema(kind):
    if kind == "validator":
        return "assembly-validator.schema.json"
    return f"plugin-output.schema.json#/$defs/{kind}"


def discover(libraries):
    catalog = {}
    for root in libraries:
        paths = sorted(root.glob("*/plugin.json"))
        if not paths:
            raise ValueError(f"no plugins in {root}")
        for path in paths:
            manifest = read(path)
            schema("plugin-manifest").validate(manifest)
            name = manifest["name"]
            if name != path.parent.name or not manifest.get("version", "").strip():
                raise ValueError(f"{path}: match the folder name and supply a version")
            if name in catalog:
                raise ValueError(f"ambiguous plugin {name} in {path.parent} and {catalog[name][0]}")
            Draft202012Validator.check_schema(manifest.get("settings_schema", {}))
            catalog[name] = (path.parent, manifest)
    return catalog


def describe(catalog):
    for folder, manifest in catalog.values():
        yield {**manifest, "directory": str(folder), "input": "plugin-input.schema.json",
               "output": output_schema(manifest["kind"])}


@dataclass
class Binding:
    folder: Path
    manifest: dict
    settings: dict
    guidance: str


def bind(catalog, ref, role):
    name = ref["plugin"]
    if name not in catalog:
        raise ValueError(f"unknown plugin {name}")
    folder, manifest = catalog[name]
    if manifest["kind"] != role or manifest["version"] != ref["version"]:
        raise ValueError(f"{name}: expected {role}@{ref['version']}, got {manifest['kind']}@{manifest['version']}")
    settings = {**manifest.get("settings", {}), **ref.get("settings", {})}
    try:
        Draft202012Validator(manifest.get("settings_schema", {}), registry=Registry()).validate(settings)
    except Unresolvable as error:
        raise ValueError(f"{name}: unresolved settings schema reference {error}") from error
    return Binding(folder, manifest, settings, ref.get("guidance", ""))


class Assembly:
    def __init__(self, path):
        doc = read(path)
        schema("assembly").validate(doc)
        catalog = discover([path.parent / root for root in doc["libraries"]])
        self.components = {}
        self.roles = {}
        for ref in doc["components"]:
            name, role = ref["name"], ref["role"]
            if name in self.components:
                raise ValueError(f"duplicate component {name}")
            if role != "finder" and role in self.roles:
                raise ValueError(f"duplicate role {role}")
            self.components[name] = bind(catalog, ref, role)
            if role != "finder":
                self.roles[role] = name
        missing = set(ROLES) - {b.manifest["kind"] for b in self.components.values()}
        if missing:
            raise ValueError(f"missing roles: {sorted(missing)}")
        lead = next(r for r in doc["components"] if r["role"] == "architect")
        self.targets = lead["targets"]
        self.allow_spec_changes = lead.get("allow_spec_changes", False)
        self.advisors = [bind(catalog, ref, "architect") for ref in lead.get("advisors", [])]
        for target in self.targets:
            if target not in self.components or self.components[target].manifest["kind"] != "finder":
                raise ValueError(f"not a configured finder: {target}")
