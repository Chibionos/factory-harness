"""Tiny Factory Protocol client (HTTP binding, revision 2026-12-17). Standard library only.

    from fp_client import FactoryClient
    with FactoryClient("http://127.0.0.1:8787", role="executor", name="my-executor") as fc:
        claim = fc.call("work/claim", {"stage": "execute"})
"""
from __future__ import annotations

import itertools
import json
import os
import threading
import time
import urllib.error
import urllib.request

PROTOCOL_VERSION = "2026-12-17"


class FPError(Exception):
    """A JSON-RPC error returned by the server."""

    def __init__(self, code, message, data=None):
        super().__init__(f"{code} {message}")
        self.code, self.message, self.data = code, message, data


class FactoryClient:
    def __init__(self, url="http://127.0.0.1:8787", role="finder", name=None, version="0.1.0",
                 capabilities=None, token=None, heartbeat_seconds=20):
        self.url = url.rstrip("/")
        self.role, self.name, self.version = role, name or f"{role}-stub", version
        self.capabilities = capabilities or {}
        self.token = token or os.environ.get("FP_TOKEN")
        self.heartbeat_seconds = heartbeat_seconds
        self.session_id = None
        self.component_id = None
        self.card = None
        self.init = None
        self.cursor = 0
        self._ids = itertools.count(1)
        self._stop = threading.Event()

    # -- transport -----------------------------------------------------------
    def _http(self, method, path, body=None, timeout=35):
        headers = {"Content-Type": "application/json"}
        if self.session_id:
            headers["FP-Session-Id"] = self.session_id
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                return resp.headers, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            raw = e.read()
            payload = json.loads(raw) if raw else {}
            err = payload.get("error", {})
            raise FPError(err.get("code", e.code), err.get("message", str(e))) from None

    def discover(self):
        _, self.card = self._http("GET", "/.well-known/factory-protocol")
        return self.card

    def call(self, method, params=None):
        msg = {"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params or {}}
        headers, resp = self._http("POST", self.card["endpoints"]["rpc"] if self.card else "/rpc", msg)
        if "error" in resp:
            e = resp["error"]
            raise FPError(e["code"], e["message"], e.get("data"))
        if method == "initialize":
            self.session_id = headers.get("FP-Session-Id") or resp["result"]["session_id"]
        return resp["result"]

    def notify(self, method, params=None):
        self._http("POST", "/rpc", {"jsonrpc": "2.0", "method": method, "params": params or {}})

    # -- lifecycle -----------------------------------------------------------
    def connect(self):
        """Discover, initialize, send notifications/initialized and start the heartbeat."""
        card = self.discover()
        if PROTOCOL_VERSION not in card["protocol_versions"]:
            raise FPError(-32002, f"server speaks {card['protocol_versions']}, client speaks {PROTOCOL_VERSION}")
        self.init = self.call("initialize", {
            "protocol_version": PROTOCOL_VERSION,
            "client_info": {"name": self.name, "version": self.version},
            "role": self.role,
            "capabilities": self.capabilities,
        })
        self.component_id = self.init["component_id"]
        self.notify("notifications/initialized")
        threading.Thread(target=self._heartbeat, daemon=True).start()
        return self.init

    def _heartbeat(self):
        while not self._stop.wait(self.heartbeat_seconds):
            try:
                self.call("ping")
            except Exception:
                return

    def poll_events(self, wait=25.0):
        """Long-poll /events; returns new notifications [{seq, method, params}] and advances the cursor."""
        _, out = self._http("GET", f"/events?cursor={self.cursor}&wait={wait}", timeout=wait + 10)
        self.cursor = out["cursor"]
        return out["events"]

    def close(self):
        self._stop.set()
        if self.session_id:
            try:
                self.call("session/close")
            except Exception:
                pass
            self.session_id = None

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *exc):
        self.close()

    # -- conveniences --------------------------------------------------------
    def publish(self, type, scenario_ids, body, links=None, **extra):
        record = {"type": type, "scenario_ids": scenario_ids, "links": links or [], "body": body}
        return self.call("records/publish", {"record": record, **extra})

    def get(self, record_id):
        return self.call("records/get", {"id": record_id})

    def query(self, **params):
        return self.call("records/query", params)["records"]

    def work_loop(self, stage, handle, idle_wait=2.0, stop=None, max_items=None):
        """Claim from `stage` and call handle(item, lease_id) until stopped.

        Between empty claims it long-polls /events, so a notifications/work/available
        wakes it up straight away instead of sleeping a fixed interval.
        """
        done = 0
        while not (stop and stop.is_set()) and (max_items is None or done < max_items):
            try:
                claim = self.call("work/claim", {"stage": stage})
            except FPError as e:
                if e.code == -32007:  # paused: wait and try again
                    time.sleep(idle_wait)
                    continue
                raise
            if claim["item"] is None:
                self.poll_events(wait=idle_wait)
                continue
            handle(claim["item"], claim["lease_id"])
            done += 1
        return done
