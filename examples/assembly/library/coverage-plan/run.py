import json
import sys

doc = json.load(sys.stdin)
requests = [request for advisor in doc["context"]["advice"] for request in advisor["answer"].get("triggers", [])]
print(json.dumps({"triggers": requests[:doc["plugin"]["settings"]["limit"]]}))
