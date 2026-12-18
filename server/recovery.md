# Recover a factory after a restart

**Proposed profile.** The Python reference server currently archives the previous ledger and starts empty. This page specifies the recovery behavior a durable implementation should provide before it can run unattended. It does not claim that an existing JSONL file is sufficient to resume work.

## The failure to design for

A finisher successfully deploys a train. The server dies before it records the response. If restart simply places the task back on the release queue, the next finisher can deploy it again.

![A deployment intent is durable before the external call. Recovery checks for a receipt before retrying.](../assets/restart.svg)

## Commit boundary

Use one ordered stream per factory. Persist the initial spec and policy revision before accepting work. Each successful command appends one atomic batch. The batch includes its position, stable request key, records, resulting transitions, pending external effects and the reply. Commit before acknowledging or notifying. An incomplete trailing batch has no effect. A gap or conflicting committed position stops recovery.

Give every external effect a stable key scoped to the factory, operation and subject. A retry with the same key and payload returns the saved reply. Reject a changed payload under a reused key. Record the intent before the external call and the provider receipt afterward. A provider without idempotency or a way to look up the outcome requires human reconciliation when the outcome is unknown.

## Snapshot and replay

A snapshot records the factory ID, format version, last committed position and digest of the covered prefix. Include the approved spec, policy revision, task attempts, queues, pauses, deferred moves, pending gate requests and votes, deadlines, flag states, trains, deduplication keys and unsettled effects. Store references to protected credentials separately. Never snapshot live bearer tokens.

1. Verify the snapshot against the committed prefix. Fall back to the previous verified snapshot or the original seed and complete stream. Stop if neither is available.
2. Reduce later batches in position order. Do not rerun plugins, notify subscribers, invoke sinks or evaluate historical events against today's policy.
3. Invalidate prior sessions and leases. Record expired claims before making eligible work claimable. Keep held work held. Reapply timeout policy against the original deadline. Preserve recorded votes and distinct reviewer identities.
4. Reconcile outstanding intents by their original keys. A confirmed success becomes a receipt. Retry only when the provider can deduplicate it or has proved it never happened. Hold ambiguous work for an operator.
5. Rebuild derived views and expose discovery once the state is consistent. Resume delivery from durable cursors. Consumers deduplicate by record ID.

## Acceptance cases

| Interrupt the process | What has to be true after restart |
| --- | --- |
| After commit, before the caller gets its reply | A retry returns the original IDs. |
| Midway through an execution lease | The old session cannot submit. At most one new worker claims the task. |
| After one vote at a two-person gate | One distinct vote remains. Replaying it cannot clear the gate. |
| After disabling a flag while paused | Both the pause and disabled flag survive. |
| Between deployment and receipt | No second deployment while the first outcome is unknown. |
| After a corrupt snapshot | Full replay and a known-good snapshot produce the same state and pending effects. |

Still open are the portable batch and snapshot encoding, request-key negotiation, retention and migration between server implementations.
