import json
import tempfile
import unittest
from pathlib import Path

from jsonschema import ValidationError

from reference.validation import validation_problem
from .catalog import Assembly, bind, describe, discover, read, schema
from .demo import FIXTURE, SITE, demo
from .runner import plan


class AssemblyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "factory.json"
        self.doc = read(FIXTURE / "factory.json")
        self.doc["libraries"] = [str(FIXTURE / lib) for lib in self.doc["libraries"]]
        self.lead = self.doc["components"][0]

    def assemble(self):
        self.path.write_text(json.dumps(self.doc))
        return Assembly(self.path)

    def test_catalog_reads_manifests_without_starting_plugins(self):
        folder = self.path.parent / "test-plugin"
        folder.mkdir()
        manifest = {"name": folder.name, "kind": "architect", "contract": "factory-plugin/1",
                    "version": "1", "command": ["does-not-exist"]}
        (folder / "plugin.json").write_text(json.dumps(manifest))
        catalog = discover([folder.parent])
        self.assertEqual(next(describe(catalog))["output"], "plugin-output.schema.json#/$defs/architect")
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            discover([folder.parent, folder.parent])

    def test_external_settings_reference_cannot_fetch(self):
        manifest = {"kind": "finder", "version": "1", "settings_schema": {"$ref": "https://invalid.test/schema"}}
        with self.assertRaisesRegex(ValueError, "unresolved settings"):
            bind({"test": (self.path.parent, manifest)}, {"plugin": "test", "version": "1"}, "finder")

    def test_preflight_checks_unused_bindings(self):
        assembly = self.assemble()
        assembly.components["train"].manifest["needs"]["env"] = ["FP_TOKEN"]
        with self.assertRaisesRegex(ValueError, "local-release"):
            demo(assembly)

    def test_bad_composition(self):
        for field, value, error in [
            ("version", "2.0.0", "expected architect"),
            ("plugin", "local-release", "got finisher"),
            ("plugin", "missing", "unknown plugin"),
            ("name", "html", "duplicate component"),
            ("targets", ["patch"], "not a configured finder")
        ]:
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, error):
                self.doc["components"][0] = {**self.lead, field: value}
                self.assemble()
        self.doc["components"][0] = self.lead
        self.doc["components"][1] = self.doc["components"][-1]
        with self.assertRaisesRegex(ValueError, "duplicate component"):
            self.assemble()

    def test_invalid_settings_and_unknown_policy(self):
        self.lead["settings"]["limit"] = -1
        with self.assertRaises(ValidationError):
            self.assemble()
        self.lead["settings"]["limit"] = 1
        self.doc["components"][1]["allow_spec_changes"] = True
        with self.assertRaises(ValidationError):
            self.assemble()

    def test_advisor_and_lead_are_configurable(self):
        def triggers():
            return plan(self.assemble(), read(FIXTURE / "spec.json"), {}, {}, [])["triggers"]

        self.assertEqual(triggers()[0]["component"], "html")
        self.lead["settings"]["limit"] = 0
        self.assertEqual(triggers(), [])
        self.lead["settings"]["limit"] = 1
        self.lead["advisors"][0]["settings"]["target"] = "patch"
        with self.assertRaisesRegex(ValueError, "unauthorized trigger"):
            triggers()
        self.lead["advisors"] = []
        self.assertEqual(triggers(), [])

    def test_real_finding_and_fix(self):
        original = (SITE / "index.html").read_bytes()
        result = demo(self.assemble())
        self.assertEqual(result["outcome"], "simulated release")
        records = {r["type"]: r for r in result["records"]}
        self.assertEqual(records["release"]["body"]["validation_ids"], [records["validation"]["id"]])
        self.assertEqual(records["validation"]["body"]["gap_closed"]["status"], "confirmed")
        self.assertEqual(records["flag_change"]["body"]["action"], "create")
        self.assertEqual((SITE / "index.html").read_bytes(), original)

    def test_failed_check_or_hold_stops_release(self):
        for role, settings, outcome in [("executor", {"label": "wrong"}, "fail"),
                                        ("finisher", {"hold": True}, "held")]:
            ref = next(c for c in self.doc["components"] if c["role"] == role)
            ref["settings"] = settings
            result = demo(self.assemble())
            self.assertEqual(result["outcome"], outcome)
            self.assertFalse(any(r["type"] == "release" for r in result["records"]))
            del ref["settings"]

    def test_pass_requires_observations(self):
        proof = schema("assembly-validator")
        self.assertFalse(proof.is_valid({"verdict": "pass", "reason": "looks fine"}))
        record = read(FIXTURE.parent / "minimal/records/05-validation.json")
        body = record["body"]
        for gap in ({"status": "not_confirmed"}, {"status": "confirmed", "after": []}):
            body["gap_closed"] = gap
            self.assertFalse(schema("validation").is_valid(record))
        task = {"criterion_ids": [body["criteria"][0]["criterion_id"]], "source_finding_ids": []}
        body.update(gap_closed={"status": "not_applicable"}, notes="New scenario.")
        self.assertIsNone(validation_problem(body, task))
        task["source_finding_ids"] = ["finding"]
        self.assertIsNotNone(validation_problem(body, task))
