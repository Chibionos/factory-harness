# Observer role: the factory measures itself

An eighth role that reads the ledger, publishes a scorecard, and files its own slowdowns as findings so the factory fixes itself.

## Metrics

- North star: time to verified fix (finding raised to fix released and confirmed by the validator after release).
- Guardrails: reopen rate (released fixes that fail again within 7 days) and gate pings (human gate answers per released task).
- Stage times for each hop, split into queue wait and work time.
- Throughput per 8-hour train and per day; tokens and wall time per released task by role and model.

## How it works

1. Joins with read-only ledger access; never claims work.
2. Each release train, folds new ledger events into a metrics store.
3. Writes a scorecard: north star, guardrails, slowest stage, 7-day trend.
4. When a number passes its threshold, files a finding in lane factory-health, which flows through the factory like any bug.
5. The architect owns thresholds in the spec.

## Protocol changes

- Role observer: read ledger.read, write only findings.create in factory-health.
- Artifact type scorecard (JSON plus HTML) per train.
- Spec section health: thresholds, reopen window, schedule.

## Showing it

- Live board: roles as stations, tasks as moving dots; waiting at a gate pulses, released turns green, click for ledger history.
- Weekly shareable scorecard page.

## Open questions

- Reopen window: 7 days or next train?
- Do observer findings skip the queue?
- Scorecard to Slack, repo, or both?
