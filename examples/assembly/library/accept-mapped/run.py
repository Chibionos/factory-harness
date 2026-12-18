import json
import sys

finding = json.load(sys.stdin)["item"]
if finding["scenario_ids"]:
    print(json.dumps({"decision": "accept", "reason": "The finding names a checkout scenario."}))
else:
    print(json.dumps({"decision": "reject", "reason": "This example needs a mapped finding."}))
