import json
import sys
from html.parser import HTMLParser
from pathlib import Path


class CardIcons(HTMLParser):
    def __init__(self):
        super().__init__()
        self.labels = []

    def handle_starttag(self, tag, attrs):
        image = dict(attrs)
        if tag == "img" and image.get("src") == "card-icons.png":
            self.labels.append(image.get("alt"))


def observe(folder):
    parser = CardIcons()
    parser.feed((Path(folder) / "index.html").read_text())
    return parser.labels, [{"kind": "test_output", "summary": f"Card image labels: {parser.labels}"}]


doc = json.load(sys.stdin)
old, before = observe(doc["product"]["repo"])
new, after = observe(doc["context"]["candidate"])
criterion = "SCN-CHECKOUT-CARD-LABEL#AC1"
passed = old == [None] and new == ["Visa and Mastercard"]
print(json.dumps({
    "verdict": "pass" if passed else "fail",
    "reason": "Compared the card image labels in the original and candidate HTML.",
    "criteria": [{"id": criterion, "met": passed, "evidence": after}],
    "gap_closed": {"status": "confirmed" if passed else "not_confirmed", "before": before, "after": after}
}))
