"""missing-alt-text: a finder plugin (contract factory-plugin/1, see plugins/README.md).

Try it:  python run.py < examples/input.json
"""
import json
import re
import sys
from pathlib import Path

IMG = re.compile(r"<img\b[^>]*>", re.I)


def main():
    doc = json.load(sys.stdin)
    settings, guidance = doc["plugin"]["settings"], doc.get("guidance", "")
    repo = Path(doc["product"]["repo"])
    ids = [s["id"] for s in doc["spec"]["scenarios"]]
    # Guidance may name scenario IDs; report against those, else against every scenario that mentions a page.
    named = [i for i in ids if i in guidance]
    pages = [s["id"] for s in doc["spec"]["scenarios"] if "page" in json.dumps(s).lower()]
    scenario_ids = named or pages or ids[:1]
    problems = []
    for f in sorted(repo.glob(settings["glob"])):
        for n, line in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            for tag in IMG.findall(line):
                if not re.search(r"\balt\s*=", tag, re.I):
                    rel = f.relative_to(repo).as_posix()
                    problems.append({
                        "title": f"Image without alt text at {rel}:{n}", "severity": settings["severity"],
                        "scenario_ids": scenario_ids, "signature": f"missing-alt {rel} {tag}",
                        "evidence_level": "code_only",
                        "evidence": [{"kind": "static_analysis", "summary": f"{rel}:{n}: {tag}"}]})
    print(f"missing-alt-text: {len(problems)} problem(s)", file=sys.stderr)
    print(json.dumps({"problems": problems, "notes": f"checked {settings['glob']}"}))


if __name__ == "__main__":
    main()
