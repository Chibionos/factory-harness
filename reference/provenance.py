"""When a finding's introduced_by may drive automation, and when it stays a lead. Standard library only.

A consumer that acts on introduced_by without a person (assigns the problem to the change's owner, opens a
revert, files the bug against the change) calls attribution() first. Anything short of a verified bisect,
with an immutable commit that every ref agrees on, is a lead: triage may show it and copy its refs, but
MUST NOT attribute the problem to the change automatically. See triage/README.md.
"""
import re

FULL_COMMIT = re.compile(r"^([0-9a-f]{40}|[0-9a-f]{64})$")
AUTOMATIC_METHODS = ("bisect",)  # blame, stated and inferred stay leads


def self_consistency_problem(introduced_by):
    """A problem the record shows by itself, with no code host: a commit ref that names another commit."""
    commit = introduced_by.get("commit")
    for ref in introduced_by.get("refs", []):
        if ref.get("kind") == "commit" and commit and commit not in ref.get("uri", ""):
            return f"commit ref {ref.get('uri')} does not name commit {commit}"
    return None


def attribution(introduced_by, commits_of):
    """Return ("automatic", commit) or ("lead", reason).

    commits_of(ref) asks the code host which commits a ref stands for: for a pull request, its commits and
    its merge commit; for a commit, that commit. It returns a set of full commit IDs, or None when the host
    can't tell. The answer is never taken from the finding itself.
    """
    method = introduced_by.get("method")
    if method not in AUTOMATIC_METHODS:
        return "lead", f"method {method!r} is not a verified bisect"
    commit, repo = introduced_by.get("commit"), introduced_by.get("repository")
    if not commit or not FULL_COMMIT.match(commit) or not repo:
        return "lead", "no full commit ID with its repository"
    problem = self_consistency_problem(introduced_by)
    if problem:
        return "lead", problem
    for ref in introduced_by.get("refs", []):
        commits = commits_of(ref)
        if commits is None:
            return "lead", f"the code host can't confirm {ref.get('uri')}"
        if commit not in commits:
            return "lead", f"{ref.get('uri')} does not contain commit {commit}: the refs disagree"
    return "automatic", commit
