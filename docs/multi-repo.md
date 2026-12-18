# Build a factory for a product split across repositories

Start with one user journey that crosses two repos. I want to know which version of each repo participated, what we checked together and whether the change reached every intended target. A merged PR answers only one of those questions.

![Discover the available plugins, select exact versions and run a job.](../assets/assembly.svg)

This is an implementation guide for the [protocol](../RFC.md). The [runnable example](../examples/assembly/) covers one local product. The multi-repo conventions below are recommended host behavior. They do not add wire roles.

## Give this brief to a coding agent

> Read the product inventory and the [assembly contract](../plugins/assembly.md). Work in a private factory directory outside the protocol checkout. Pin each repo by full commit, inventory user-visible tests and product docs, and run a spec writer. Produce a draft with source links and unresolved conflicts. Assemble the components by name and exact version. Run a clean case and a deliberately broken case. Report the scenario IDs, ledger records, skipped checks and required approvals. Stop at any missing grant. Never publish an issue, change production or approve your own work from a dry run.

## Build in this order

| Step | Deliverable | Ready when |
| --- | --- | --- |
| 1. Inventory | Logical repo IDs, immutable revisions, read paths, owners, test commands, affected surfaces and deployment targets | Each revision resolves locally. A missing repo is visible. No dirty working tree is used as evidence for a commit. |
| 2. Draft | A `spec_writer` receives the inventory and a snapshot of source documents. It returns `scenarios[]`. | Each active scenario has an actor, reproducible steps, observable criteria, impact, risk and traceable sources. Unresolved candidates stay draft. |
| 3. Reconcile | Architect compares stable IDs and content with the approved spec, then proposes changes | No silent renames or deletions. A changed source produces a reviewable diff. Concurrent edits force a fresh read. |
| 4. Compose | Library paths, component bindings, settings, allowed finder targets, gate policy and a spec store | Catalog and offline checks succeed. Credentials are supplied only to the owning adapter. |
| 5. Observe | Read-only finders import evidence. Triage groups repeats and surfaces gaps. | Re-reading input creates no duplicate task. Historic reports are distinguishable from open incidents. |
| 6. Repair | One task, one coordinated change set, isolated worktrees, explicit proof plan | Every changed repo has an immutable base and candidate. Evidence references the tested builds. |
| 7. Validate | Separate reviewer identities, criterion results, before/after evidence, contract and integration checks | Removing any required report or changing any candidate invalidates the pass. |
| 8. Track | Finisher reconciles releases, flags, target versions and live observations | A partial rollout stays partial. A release closes only after its observation policy is satisfied. |
| 9. Operate | Read-only ledger projection, retry policy, restart and migration exercise | Rebuild views from the ledger. A stale worker cannot publish and a restart cannot deploy twice. |

## One identity per behavior

Use the same scenario ID across UI, API, SDK and worker code when they serve the same actor and outcome. Split scenarios when the acceptance criteria or risk differ. Use stable upstream requirement IDs when available. If a source has no stable ID, persist the first mapping in the spec store. A changed title, owner, line number or test name must not silently create a new scenario.

Keep a private sidecar keyed by scenario ID for source page IDs, revisions, repository paths, test selectors, target environments and flags. Use domain-qualified `ext` keys for portable annotations. No component may depend on extension data to judge the actual criteria. Archive raw evidence separately and expose only protected references.

A first pull can bootstrap a factory from a reviewed spec. On subsequent runs a writer can propose additions, changes or deprecations. A spec store projects the approved revision. Preserve human edits as proposals. If two sources disagree, keep both citations and hold activation. A missing or inaccessible source is a coverage gap, never an instruction to retire a scenario.

## Cross-repo handoff

1. Record a revision vector such as `{web: shaA, api: shaB, sdk: shaC}`. An unchanged dependency still belongs in the tested vector. Resolve paths on the worker. A laptop path is not a portable ID.
2. Link a result to each candidate artifact. Capture expected failures on the baseline, the same checks on the candidate and previously passing controls. Keep sensitive data out of the ledger.
3. Validate the combined vector and any mixed versions possible during rollout. If an API breaks an older client, ship a compatible provider first and remove old behavior on a later task. Rebase, dependency or flag changes invalidate affected evidence.
4. Record the required targets before shipping. For each target compare the running build with the exact change or a verified cherry-pick. Track package publication and consumer adoption separately. Flag configuration, actual exposure and observed user success are three different facts.
5. Observe the user journey. Mark unknown, blocked and partial states explicitly. Do not invent `scenario_verified` from deployment metadata, a reviewer approval or an empty alert queue.

## Failure cases to automate

| Fault | Required response |
| --- | --- |
| Unknown library, duplicate binding, invalid settings, unsupported permission | Fail preflight before any command starts. |
| Empty result vs failed collector | Report a successful empty scan separately from missing coverage. Retain the last successful cursor on failure. |
| Duplicate alert vs a new regression | Attach a repeat to open work. Link a recurrence after release to the affected release and a new task. |
| Conflicting proposals or stale base revision | Hold the edit, refresh the spec and rerun the plan. Do not silently pick the last writer. |
| Unmapped problem or retired scenario | Preserve evidence for the Architect. Block task creation against a retired ID. |
| Timeout, lost lease, pause or budget exhaustion | Stop publication, release the claim and discard unaccepted changes. Preserve the reason. |
| Two reviewers disagree, one cannot run, proof missing or stale | Fail or mark inconclusive. Never average away a required check. |
| Rollout stalls, region rolls back, package remains unadopted or flag stays off | Keep the affected target unresolved. Escalate to the owner. No automated release retry without reconciliation. |
| Change has irreversible effects | Require a prevention and compensation plan before release. A flag cannot reverse a charge or remove a leaked secret. |
| Lost reply after publishing, crash or replay | Deduplicate by intent. Follow the [recovery cases](../server/recovery.md). |

## Move the host

Keep configuration, plugin code, state and secrets separate. Replace local paths with mounts and secrets with worker-scoped references. Stop new claims, drain existing leases, snapshot the ledger and spec, then start one writer on the destination. Verify the record count, last position, outstanding gates and revision vector before enabling workers. Use authenticated TLS off-host. Until durable recovery is implemented, migrate the reference setup as a fresh read-only run and keep the old ledger for audit.

[Plugin brief](../plugins/build.md) · [Reference limits](../reference/README.md#limits) · [Deployment](../deploy/)
