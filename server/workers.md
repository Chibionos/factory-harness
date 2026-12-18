# Distributed workers · factory-worker/1

One server owns the queues, approvals and history. A worker can run on a laptop, a dedicated host or a cloud runner. It needs outbound access to the worker endpoint. It never needs access to the console.

```mermaid
sequenceDiagram
    participant H as Assembly host
    participant Q as Coordinator
    participant A as Worker A
    participant B as Worker B
    H->>Q: Queue a pinned invocation
    A->>Q: Claim within grants
    Q-->>A: Job, lease and expiry
    A->>Q: Renew while working
    Note over A: Connection lost
    Note over Q: Lease expires
    B->>Q: Claim the same job
    Q-->>B: New lease
    A->>Q: Submit late result
    Q-->>A: Reject stale lease
    B->>Q: Return evidence
    Q->>H: Validate result and apply gates
```

## Scope

This optional assembly transport sits below the [server session](README.md). The host remains the protocol component for each role. Only the host uses its server grants. Worker credentials MUST NOT authorize server methods, console actions, publication or changes to policy. An assembly can mix local and distributed calls.

| Role | Portable work | Decision retained centrally |
| --- | --- | --- |
| Architect | Evaluate health and propose triggers | Check targets, spec revision and approval |
| Finder | Inspect a bounded snapshot | Validate provenance and deduplicate |
| Triage | Assess one finding | Authorize dispatch |
| Executor | Prepare an isolated change or assess proof | Accept only the approved base and verified artifact |
| Validator | Review a pinned head or evaluate criteria | Require independent evidence on the current head |
| Finisher | Check release evidence | Authorize publication and verify exposure |

## Wire contract

Use JSON-RPC 2.0 POST to the configured worker endpoint with a per-device bearer credential over authenticated TLS. Use the method prefix `fleet/v1/`. The operator verifies a device out of band and binds it to a principal, allowed roles, scopes, operations and a slot limit. The worker MUST check its local permissions as well. Do not trust an owner supplied in the request. Revocation invalidates every lease on that device.

| Method suffix | Params | Result |
| --- | --- | --- |
| heartbeat | `{}` | `{roles, scopes, operations, slots}` |
| claim | `{}` | `null` or `{job, lease, expires, task}` |
| renew | `{job, lease}` | `{expires}` |
| finish | `{job, lease, answer}` | `{state:"completed"}` |
| fail | `{job, lease}` | `{state:"failed"}` |

Use Unix seconds for expiry. Reject unknown or revoked credentials with HTTP 403. Invalid calls return JSON-RPC error -32602. A worker MUST stop using a rejected lease. Heartbeat every 10 seconds or faster. The reference host marks a device offline after 30 seconds. Renew running work every 10 seconds. Each lease lasts at most 45 seconds and never outlives the job deadline.

`task` follows [worker-job.schema.json](../schema/2026-12-17/worker-job.schema.json). The `plugin` operation carries the existing plugin input. The role MUST equal the input kind. Version, component, settings and plugin name MUST match an installed binding. Other operations require a locally installed handler with its own version and schema on both ends. Never execute a command, script, path or environment supplied by the sender. Bind review jobs to an immutable revision and exclude the author. Restrict inputs to the approved scope. Keep credentials, unrelated customer data and raw terminal output off the wire.

## What happens when a machine sleeps?

The host MUST claim atomically, issue a fresh opaque lease per attempt and check the worker, job, lease and server time on every write. Reclaim expired work within its retry budget. The reference queue allows three attempts. Persist accepted results before acknowledging. Repeating the same terminal submission returns the same receipt. Reject conflicting answers. Cancellation and revocation fence late writes. Keep an audit trail across restarts. Protect local storage and limit retention.

Execution is at least once. A retry MUST be safe. Use isolated workspaces and keep irreversible effects behind centrally authorized, idempotent operations. Reconcile uncertain external results before retrying. A plugin return means the invocation finished. Its contents may still be a hold, a blocked review or a failed check. Recheck the head and policy before moving the case. Machine evidence cannot stand in for human approval.

## Implement it

1. Build the input with [envelope](../reference/assembly/runner.py) and bind the role, scope and version.
2. Grant the minimum capabilities, then queue work with [Fleet](../reference/fleet/queue.py). Supply a validator that enforces the output schema and business constraints.
3. Resolve the local plugin, call `run_plugin`, then return its typed answer. Keep the authority to accept that answer at the host.
4. Run `python -m unittest reference.fleet.test_queue`. Exercise revocation, concurrent claims, replay, loss of connectivity and deadline expiry before connecting another machine.
