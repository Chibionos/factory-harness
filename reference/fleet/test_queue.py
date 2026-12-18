import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from reference.assembly.catalog import ROLES
from reference.fleet.queue import Fleet, PROFILE, LEASE, digest


def validate(job, result):
    if result != {"checked": job["scope"]}:
        raise ValueError("invalid answer")


class QueueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now = 1234
        self.q = Fleet(Path(tmp.name) / "db", validate, lambda: self.now)
        for name in ("a", "b"):
            self.q.grant(digest(name), name, name, ROLES, ["store"], ["check"])
        self.task = dict(profile=PROFILE, role="validator", scope="store",
                         operation="check", version="1", input={})

    def claim(self, name):
        return self.q.exchange(name, "claim", {})

    def test_all_roles_and_idempotent_result(self):
        for role in ROLES:
            key = self.q.submit(dict(self.task, role=role), role)
            claim = self.claim("a")
            self.assertEqual(claim["job"], key)
            self.q.exchange("a", "renew", claim)
            with self.assertRaises(ValueError):
                self.q.exchange("a", "finish", dict(claim, answer={}))
            for _ in range(2):
                self.q.exchange("a", "finish", dict(claim, answer={"checked": "store"}))
            self.assertEqual(self.q.read(key), ("completed", {"checked": "store"}))
            with self.assertRaises(ValueError):
                self.q.exchange("a", "fail", claim)

    def test_cross_worker_and_retry_bound(self):
        key = self.q.submit(self.task, "test")
        first = self.claim("a")
        with self.assertRaises(ValueError):
            self.q.exchange("b", "fail", first)
        self.now += LEASE
        self.assertEqual(self.claim("b")["job"], key)
        with self.assertRaises(ValueError):
            self.q.exchange("a", "renew", first)
        self.now += LEASE
        self.assertEqual(self.claim("a")["job"], key)
        self.now += LEASE
        self.assertEqual(self.q.read(key)[0], "expired")

    def test_grants_and_cancellation(self):
        self.q.submit(dict(self.task, scope="other"), "private")
        self.q.submit(dict(self.task, operation="other"), "unknown")
        key = self.q.submit(self.task, "review", exclude_owner="A")
        self.assertIsNone(self.claim("a"))
        lease = self.claim("b")
        self.assertEqual(lease["job"], key)
        self.q.cancel(key)
        with self.assertRaises(ValueError):
            self.q.exchange("b", "renew", lease)
        self.assertIsNone(self.claim("b"))

    def test_atomic_claim_and_revocation(self):
        key = self.q.submit(self.task, "race")
        with ThreadPoolExecutor(2) as pool:
            a, b = pool.map(self.claim, ("a", "b"))
        self.assertEqual(sum(bool(v) for v in (a, b)), 1)
        winner, other = ("a","b") if a else ("b","a")
        self.q.revoke(digest(winner))
        with self.assertRaises(PermissionError):
            self.claim(winner)
        self.assertEqual(self.claim(other)["job"], key)

    def test_capacity_and_deadline(self):
        self.assertIsNone(self.q.submit(self.task, "offline", available=True))
        self.q.exchange("a", "heartbeat", {})
        key = self.q.submit(self.task, "short", ttl=5, available=True)
        self.q.submit(self.task, "next")
        first = self.claim("a")
        self.assertIsNone(self.claim("a"))
        self.assertEqual(self.q.exchange("a", "renew", first)["expires"], self.now + 5)
        self.now += 5
        self.assertEqual(self.q.read(key)[0], "expired")
