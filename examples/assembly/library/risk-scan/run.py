import json
import sys

doc = json.load(sys.stdin)
settings = doc["plugin"]["settings"]
triggers = [{"component": settings["target"], "scenario_ids": [s["id"]], "guidance": f"Check {s['id']}."}
            for s in doc["spec"]["scenarios"]
            if s["status"] == "active" and settings["tag"] in s.get("risk_tags", [])]
print(json.dumps({"triggers": triggers}))
