import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

REVISION = "2026-12-17"
SCHEMA_DIR = Path(__file__).resolve().parents[1] / "schema" / REVISION


def load_schemas():
    docs = {path.name.removesuffix(".schema.json"): json.loads(path.read_text(encoding="utf-8"))
            for path in SCHEMA_DIR.glob("*.schema.json")}
    registry = Registry().with_resources((doc["$id"], Resource.from_contents(doc)) for doc in docs.values())

    def validator(name):
        return Draft202012Validator(docs[name], registry=registry, format_checker=FormatChecker())

    return validator


def output_validator(schema, kind, task=False):
    if kind == "validator" and task:
        return schema("assembly-validator")
    outputs = schema("plugin-output")
    return outputs.evolve(schema={"$ref": outputs.schema["$id"] + "#/$defs/" + kind})
