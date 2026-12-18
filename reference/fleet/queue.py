import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager

from reference.assembly.catalog import schema

PROFILE = "factory-worker/1"
LEASE = 45
PRESENCE = 30
MAX_ATTEMPTS = 3


def encode(value):
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def check_job(job):
    schema("worker-job").validate(job)
    if job["operation"] == "plugin" and job["input"]["kind"] != job["role"]:
        raise ValueError("wrong plugin role")


def eligible(node, job):
    return (node["enabled"] and node["owner"] != job["exclude_owner"]
            and job["role"] in json.loads(node["roles"])
            and job["scope"] in json.loads(node["scopes"])
            and job["operation"] in json.loads(node["operations"]))


class Fleet:
    def __init__(self, path, validate, clock=time.time):
        self.path = path
        self.validate = validate
        self.clock = clock
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS nodes(
                  id TEXT PRIMARY KEY, owner TEXT, name TEXT, roles TEXT, scopes TEXT,
                  operations TEXT, slots INTEGER, enabled INTEGER, seen INTEGER);
                CREATE TABLE IF NOT EXISTS jobs(
                  id TEXT PRIMARY KEY, role TEXT, scope TEXT, operation TEXT, label TEXT,
                  exclude_owner TEXT, body TEXT, state TEXT, created INTEGER, deadline INTEGER,
                  worker TEXT, lease TEXT, expires INTEGER, attempt INTEGER DEFAULT 0,
                  answer TEXT, updated INTEGER);
                CREATE INDEX IF NOT EXISTS pending ON jobs(state, created);
                CREATE TABLE IF NOT EXISTS history(job TEXT, at INTEGER, worker TEXT, event TEXT);
            """)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def grant(self, identity, owner, name, roles, scopes, operations, slots=1):
        if not 1 <= slots <= 8 or not all((roles, scopes, operations, owner, name)):
            raise ValueError("empty or invalid grant")
        with self.db() as db:
            db.execute("INSERT INTO nodes VALUES(?,?,?,?,?,?,?,1,NULL)",
                       (identity, owner.casefold(), name, encode(roles), encode(scopes), encode(operations), slots))

    def revoke(self, identity):
        with self.db() as db:
            if not db.execute("UPDATE nodes SET enabled=0 WHERE id=?", (identity,)).rowcount:
                raise ValueError("unknown worker")
            db.execute("UPDATE jobs SET expires=0 WHERE worker=? AND state='leased'", (identity,))
            self.sweep(db)

    def submit(self, job, label, *, ttl=180, exclude_owner="", available=False):
        check_job(job)
        raw = encode(job)
        if not 0 < ttl <= 86400 or len(raw) > 8_000_000:
            raise ValueError("job limit")
        key = secrets.token_hex(12)
        now = int(self.clock())
        excluded = exclude_owner.casefold()
        with self.db() as db:
            if available and not any(eligible(n, dict(job, exclude_owner=excluded)) for n in
                                     db.execute("SELECT * FROM nodes WHERE seen>?", (now - PRESENCE,))):
                return None
            db.execute("""INSERT INTO jobs(id,role,scope,operation,label,exclude_owner,body,state,
                       created,deadline,updated) VALUES(?,?,?,?,?,?,?,'queued',?,?,?)""",
                       (key, job["role"], job["scope"], job["operation"], label, excluded,
                        raw, now, now + ttl, now))
            self.event(db, key, None, "queued")
        return key

    def event(self, db, key, worker, event):
        db.execute("INSERT INTO history VALUES(?,?,?,?)", (key, int(self.clock()), worker, event))

    def sweep(self, db):
        now = int(self.clock())
        rows = db.execute("""SELECT * FROM jobs WHERE (state='leased' AND expires<=?)
            OR (state IN ('queued','leased') AND deadline<=?)""", (now, now)).fetchall()
        for row in rows:
            state = "expired" if row["deadline"] <= now or row["attempt"] >= MAX_ATTEMPTS else "queued"
            self.event(db, row["id"], row["worker"], "requeued" if state == "queued" else state)
            db.execute("""UPDATE jobs SET state=?,lease=NULL,expires=NULL,worker=NULL,
                          updated=? WHERE id=?""", (state, now, row["id"]))

    def cancel(self, key):
        with self.db() as db:
            if db.execute("""UPDATE jobs SET state='cancelled',updated=?,lease=NULL,expires=NULL
                              WHERE id=? AND state IN ('leased','queued')""", (int(self.clock()), key)).rowcount:
                self.event(db, key, None, "cancelled")

    def read(self, key):
        with self.db() as db:
            self.sweep(db)
            row = db.execute("SELECT state,answer FROM jobs WHERE id=?", (key,)).fetchone()
            return row["state"], json.loads(row["answer"]) if row["answer"] else None

    def exchange(self, token, method, params):
        identity = digest(token)
        now = int(self.clock())
        with self.db() as db:
            node = db.execute("SELECT * FROM nodes WHERE enabled=1 AND id=?", (identity,)).fetchone()
            if not node:
                raise PermissionError("not enrolled")
            self.sweep(db)
            db.execute("UPDATE nodes SET seen=? WHERE id=?", (now, identity))
            if method == "heartbeat":
                return {k: json.loads(node[k]) for k in ("roles", "scopes", "operations")} | {"slots": node["slots"]}
            if method == "claim":
                return self.claim(db, node, now)
            if method not in ("renew", "finish", "fail"):
                raise ValueError("unknown method")
            key = params["job"]
            row = db.execute("SELECT * FROM jobs WHERE id=? AND worker=? AND lease=?",
                             (key, identity, digest(params["lease"]))).fetchone()
            if not row:
                raise ValueError("lease lost")
            state = "completed" if method == "finish" else "failed"
            raw = encode(params["answer"]) if method == "finish" else None
            if row["state"] != "leased":
                if method != "renew" and row["state"] == state and row["answer"] == raw:
                    return {"state": state}
                raise ValueError("lease closed")
            if method == "renew":
                expires = min(now + LEASE, row["deadline"])
                db.execute("UPDATE jobs SET expires=?,updated=? WHERE id=?", (expires, now, key))
                return {"expires": expires}
            if method == "finish":
                if len(raw) > 8_000_000:
                    raise ValueError("answer limit")
                self.validate(json.loads(row["body"]), params["answer"])
            db.execute("UPDATE jobs SET state=?,answer=?,expires=NULL,updated=? WHERE id=?",
                       (state, raw, now, key))
            self.event(db, key, identity, state)
            return {"state": state}

    def claim(self, db, node, now):
        count = db.execute("SELECT count(*) FROM jobs WHERE worker=? AND state='leased'", (node["id"],)).fetchone()[0]
        if count >= node["slots"]:
            return None
        for row in db.execute("SELECT * FROM jobs WHERE state='queued' ORDER BY created,rowid"):
            if not eligible(node, row):
                continue
            lease = secrets.token_hex(32)
            expires = min(now + LEASE, row["deadline"])
            db.execute("""UPDATE jobs SET worker=?,lease=?,expires=?,attempt=attempt+1,
                          state='leased',updated=? WHERE id=?""",
                       (node["id"], digest(lease), expires, now, row["id"]))
            self.event(db, row["id"], node["id"], "claimed")
            return dict(job=row["id"], lease=lease, expires=expires, task=json.loads(row["body"]))
        return None
