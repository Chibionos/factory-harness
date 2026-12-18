def has_evidence(items):
    return isinstance(items, list) and bool(items) and all(
        isinstance(item, dict) and all(isinstance(item.get(k), str) and item[k].strip()
                                      for k in ("kind", "summary"))
        for item in items
    )


def validation_problem(body, task):
    criteria = body["criteria"]
    if not isinstance(criteria, list) or not all(isinstance(c, dict) and isinstance(c.get("criterion_id"), str)
                                                for c in criteria):
        return "criteria must list criterion IDs"
    ids = [c["criterion_id"] for c in criteria]
    if len(set(ids)) != len(ids) or not set(task["criterion_ids"]) <= set(ids):
        return "each task criterion must be judged once"
    if body["verdict"] != "pass":
        return
    if any(c.get("status") != "pass" or not has_evidence(c.get("evidence")) for c in criteria):
        return "pass requires a passing observation for every criterion"
    checks = body.get("checks", [])
    if not isinstance(checks, list) or any(not isinstance(c, dict) or c.get("status") not in ("pass", "skipped")
                                           for c in checks):
        return "pass cannot include failed checks"
    gap = body["gap_closed"]
    if not isinstance(gap, dict):
        return "gap_closed must be an object"
    if gap.get("status") == "not_applicable":
        if task["source_finding_ids"] or not isinstance(body.get("notes"), str) or not body["notes"].strip():
            return "not_applicable requires a task without source findings and an explanation in notes"
    elif gap.get("status") != "confirmed" or not all(has_evidence(gap.get(key)) for key in ("before", "after")):
        return "pass requires a confirmed gap with before and after evidence"
