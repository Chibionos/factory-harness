import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "assembly"


def main():
    spec = json.loads((EXAMPLE / "spec.json").read_text(encoding="utf-8"))
    scenario = spec["scenarios"][0]
    print(f"Checkout · {scenario['title']}", flush=True)
    print(f"Expected   {scenario['expected'][0]['statement']}", flush=True)

    result = subprocess.run(
        [sys.executable, "-m", "reference.assembly", "demo", str(EXAMPLE / "factory.json")],
        cwd=ROOT, capture_output=True, text=True,
    )
    if result.returncode:
        print(result.stderr, file=sys.stderr)
        return result.returncode

    run = json.loads(result.stdout)
    for record in run["records"]:
        body = record["body"]
        if record["type"] == "finding":
            print(f"Found      {body['title']}")
        elif record["type"] == "result":
            print(f"Fix        {body['summary']}")
        elif record["type"] == "validation":
            print(f"Check      {body['verdict'].upper()} · {body['notes']}")

    print(f"Outcome    {run['outcome']}. No files in your project were changed.")
    return 0 if run["outcome"] == "simulated release" else 1
