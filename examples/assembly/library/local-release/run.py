import json
import sys

doc = json.load(sys.stdin)
hold = doc["plugin"]["settings"]["hold"] or not doc["context"]["validation_ids"]
print(json.dumps({"decision": "hold" if hold else "release",
                  "reason": "Release held." if hold else "Validated for the local simulation."}))
