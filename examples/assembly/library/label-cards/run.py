import html
import json
import sys
from pathlib import Path

doc = json.load(sys.stdin)
page = Path(doc["product"]["workdir"]) / "index.html"
label = html.escape(doc["plugin"]["settings"]["label"])
source = page.read_text()
patched = source.replace('<img src="card-icons.png">', f'<img src="card-icons.png" alt="{label}">')
if patched == source:
    print(json.dumps({"status": "blocked", "summary": "Expected unlabelled image missing."}))
else:
    page.write_text(patched)
    print(json.dumps({"status": "done", "summary": "Labelled the accepted cards."}))
