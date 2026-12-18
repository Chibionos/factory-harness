# Deploy a factory

Start on one machine. Move a worker to another machine only after the server knows its identity and the connection uses TLS.

![A remote validator authenticates with its own token through a TLS proxy to the local server.](../assets/deploy.svg)

The Compose example runs the server and long-lived stubs on one host. Bring your own finder and gate client. The mounted volume preserves records. Restarting the reference server still starts a fresh queue.

[Protocol](../RFC.md) · [Detailed diagram](diagram.svg) · [Run locally first](../reference/)

## What a deployment MUST provide

1. **One-command bring-up.** A server SHOULD start with a single command from a container image or a single install, given a factory config and a spec. Nothing else (no other service, no manual setup) SHOULD be needed to get a working factory.
2. **A durable ledger.** The ledger MUST be on storage that outlives the server process: a mounted volume, a database or object storage. A restarted server MUST NOT lose records, and SHOULD rebuild its state from the ledger (the replay format is still an [open issue](../RFC.md#10-open-issues)).
3. **A token per component.** When the server is reachable from anything but its own machine, it MUST authenticate every component with a bearer token of its own, MUST refuse unlisted components, and MUST refuse to start otherwise. Tokens MUST be issued per component, so one can be revoked without touching the rest, and MUST be passed through the environment or a secret store, never written into a record or the repository.
4. **TLS beyond one machine.** Traffic that leaves a machine MUST use TLS. The server MAY terminate TLS itself or sit behind a proxy that does.
5. **Roles packaged on their own.** Each role SHOULD be packaged and run on its own, configured with nothing but the server URL (`FP_URL`) and its token (`FP_TOKEN`); everything else it learns from discovery and `initialize`. A role that does code work runs the coding agent installed on its own machine, with that machine's tools and access, so the server never needs repository or production credentials.

## Bring it up with the reference implementation

Use Docker Compose from the repo root. Fill every token entry in the local environment file with a different generated value before starting the services. Keep that file out of Git.

```sh
# 1. A token per component (one line per role in deploy/.env).
cp deploy/.env.example deploy/.env
python3 -c "import secrets; print(secrets.token_urlsafe(32))"   # run once per line

# 2. The server and the long-running roles, each in its own container.
docker compose --env-file deploy/.env -f deploy/compose.yaml up --build
```

The server listens on port 8787, published on `127.0.0.1` only. The ledger lives on the `ledger` volume, so it outlives the container. The config is [`deploy/factory.json`](factory.json): the same factory as the [minimal example](../examples/minimal/), but listening on all interfaces, listing every component and refusing unlisted ones.

Check discovery with `curl http://127.0.0.1:8787/.well-known/factory-protocol`. Expect the protocol revision and RPC endpoints.

To start just the server without containers, supply the tokens through your environment first.

```sh
export FP_TOKEN_ARCHITECT=… FP_TOKEN_FINDER=… FP_TOKEN_TRIAGE=… FP_TOKEN_EXECUTOR=… \
       FP_TOKEN_VALIDATOR=… FP_TOKEN_GATE=… FP_TOKEN_FINISHER=…
python3 reference/factory_server.py --config deploy/factory.json --ledger /var/lib/factory/ledger.jsonl
```

The reference server refuses to listen beyond localhost unless every listed component has its own token set and unlisted components are refused. `--insecure-no-auth` overrides that, for a trusted network only. The server, its config and the roles also read `FP_CONFIG`, `FP_HOST`, `FP_PORT`, `FP_LEDGER`, `FP_URL` and `FP_TOKEN` from the environment.

## Putting TLS in front

The reference server speaks plain HTTP. Put any TLS-terminating proxy in front of it on the same machine (Caddy, nginx, a cloud load balancer) and publish only the proxy. With Caddy, for example:

```
factory.example.com {
    reverse_proxy 127.0.0.1:8787
}
```

Long-polling on `/events` waits up to 25 seconds, so the proxy's read timeout MUST be longer than that.

## Plugging a role in from another machine

On any machine with Python 3, or the same image:

```sh
export FP_URL=https://factory.example.com
: "${FP_TOKEN:?Set this component's token in the environment}"
python3 reference/stubs/validator.py
```

A real role replaces the stub with your own code: a CI job that runs your coding agent for each claimed task, a validator on a separate machine with its own agent, a gate client in your team chat. It needs the [client library](../reference/fp_client.py) or any JSON-RPC client, the server URL and its token. Use a different machine, agent or account for the validator than for the executor, so validation stays independent.

The gate client is for people: run it where the reviewer is, and authenticate the reviewer through your identity provider in a real deployment.

## What the reference does not do yet

- It keeps state in memory and does not replay the ledger. On restart it moves the old ledger aside (it is kept, not deleted) and starts fresh. See the [recovery proposal](../server/recovery.md) for the crash cases to test.
- It does not terminate TLS itself, rotate tokens or read them from a secret store.
- The container setup has not been run against your environment; treat it as a starting point.
