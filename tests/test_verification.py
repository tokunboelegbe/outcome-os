"""Ephemeral identities and invented observations only. No provider access."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from core.verification import gate


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True).encode()


class Lifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.keys = Path(temp.name)
        cls.people = {}
        for actor in ("root", *gate.PROOFS):
            path = cls.keys / actor
            subprocess.run(["/usr/bin/ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", path],
                           check=True)
            cls.people[actor] = " ".join(path.with_suffix(".pub").read_text().split()[:2])

    def sign(self, name, actor, content):
        data = encode(content)
        path = self.bundle / (name + ".json")
        path.write_bytes(data)
        signature = subprocess.run(
            ["/usr/bin/ssh-keygen", "-Y", "sign", "-q", "-f", self.keys / actor,
             "-n", "outcome-os.lifecycle.v1", "-"],
            input=data, capture_output=True, check=True,
        )
        path.with_suffix(".json.sig").write_bytes(signature.stdout)
        return sha(data)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.trust = Path(temp.name) / "runner"
        self.bundle = Path(temp.name) / "evidence"
        self.trust.mkdir(mode=0o700)
        self.bundle.mkdir()
        gate.initialize(self.trust)
        (self.trust / "root.pub").write_text(self.people["root"])
        self.artifact = b"fictional invoice importer v1"
        (self.bundle / "artifact").write_bytes(self.artifact)
        self.requirements = {
            "target": "importer.example.org", "user_role": "clerk",
            "observation": "production_completed_run",
            "criteria": {"once": "Import both records exactly once", "total": "Match source totals"},
            "evidence": dict(zip(gate.PROOFS, [
                "Versioned build", "Replay tests", "Installation receipt",
                "Actual run reconciliation", "Owner review of totals",
            ], strict=True)),
        }
        self.register = self.trust / "register.json"
        self.register.write_bytes(encode({"importer": self.requirements}))
        self.now = int(time.time())
        clock = patch.object(gate.time, "time", return_value=self.now)
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        self.attempt = "e8" * 16
        self.policy = {
            "version": 1, "capability": "importer", "requirements": self.requirements,
            "attempt": self.attempt, "issued_at": self.now - 20, "expires_at": self.now + 600,
            "signers": {s: {"identity": s + "_actor", "key": self.people[s]} for s in gate.PROOFS},
        }
        self.previous = self.plan_hash = self.sign("policy", "root", self.policy)

    def advance(self, stage):
        return gate.advance(self.trust, self.bundle, "importer", self.attempt, stage)

    def record(self, stage, signer=None, **changes):
        source, result = gate.PROOFS[stage]
        checks = {} if stage in ("implemented", "deployed") else {"once": "pass", "total": "pass"}
        raw = {
            "implemented": b"build 42: packaged importer v1",
            "tested": b"replay 42: 2 invoices, no duplication, total 500 pence",
            "deployed": b"installation 42: importer.example.org ready",
            "independently_verified": b"run 42: inserted inv1=200, inv2=300, reimport inserted 0",
            "accepted": b"owner decision 42: confirmed 2 invoices, 500 pence",
        }[stage]
        (self.bundle / (stage + ".source")).write_bytes(raw)
        observed = {
            "source_sha256": sha(raw),
            "attempt": self.attempt, "stage": stage, "artifact_sha256": sha(self.artifact),
            "target": "importer.example.org", "user_role": "clerk",
            "source": source or "production_completed_run", "result": result, "checks": checks,
            "observed_at": self.now, "reference": "synthetic/42/" + stage,
        }
        observed.update(changes)
        data = encode(observed)
        (self.bundle / (stage + ".evidence")).write_bytes(data)
        return self.sign(stage, signer or stage, {
            "identity": stage + "_actor", "stage": stage, "policy_sha256": self.plan_hash,
            "previous_sha256": self.previous, "artifact_sha256": sha(self.artifact),
            "evidence_sha256": sha(data),
        })

    def through(self, end):
        self.advance("planned")
        for stage in gate.PROOFS:
            self.previous = self.record(stage)
            self.assertEqual(self.advance(stage)["sha256"], self.previous)
            if stage == end:
                return

    def test_recovery_replay_and_acceptance(self):
        self.through("deployed")
        stage = "independently_verified"
        self.previous = self.record(stage)
        sig = self.bundle / (stage + ".json.sig")
        saved = sig.read_bytes()
        sig.unlink()
        with self.assertRaises(FileNotFoundError):
            self.advance(stage)
        sig.write_bytes(saved)
        self.advance(stage)
        with self.assertRaisesRegex(ValueError, "replay"):
            self.advance(stage)
        self.record("accepted", signer="implemented")
        with self.assertRaisesRegex(ValueError, "signature"):
            self.advance("accepted")
        self.record("accepted")
        decision = self.advance("accepted")
        self.assertEqual(decision["stage"], "accepted")
        self.assertEqual(decision["artifact_sha256"], sha(self.artifact))
        with self.assertRaisesRegex(ValueError, "replay"):
            self.advance("accepted")
        with self.assertRaises(FileExistsError):
            gate.initialize(self.trust)

    def test_approved_record_requires_actual_outcome(self):
        self.through("deployed")
        stage = "independently_verified"
        cases = [
            {"target": "https://preview.example.org"}, {"target": "local"}, {"user_role": "admin"},
            {"source": "mock"}, {"source": "production_user_session"}, {"source": "scheduled"},
            {"result": "scheduled"}, {"result": "pending"}, {"result": "failed"},
            {"checks": {"once": "pass"}}, {"checks": {"once": "pass", "total": "fail"}},
            {"observed_at": self.now + 1}, {"observed_at": self.now - 1}, {"observed_at": True},
            {"attempt": "a" * 32}, {"artifact_sha256": "b" * 64}, {"reference": ""},
        ]
        for change in cases:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.record(stage, **change)
                self.advance(stage)

    def test_missing_gate_reordered_or_changed_bytes(self):
        self.record("implemented")
        with self.assertRaisesRegex(ValueError, "gap"):
            self.advance("implemented")
        self.advance("planned")
        self.previous = self.advance("implemented")["sha256"]
        self.record("tested")
        for name in ("artifact", "implemented.evidence", "implemented.source", "tested.json",
                     "tested.evidence", "tested.source"):
            path = self.bundle / name
            data = path.read_bytes()
            path.write_bytes(data + b" ")
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.advance("tested")
            path.write_bytes(data)
        self.previous = self.plan_hash
        self.record("tested")
        with self.assertRaisesRegex(ValueError, "predecessor"):
            self.advance("tested")

    def test_trust_and_freshness(self):
        self.sign("policy", "implemented", self.policy)
        with self.assertRaisesRegex(ValueError, "signature"):
            self.advance("planned")
        for field in ("identity", "key"):
            roles = self.policy["signers"]
            saved = roles["accepted"][field]
            roles["accepted"][field] = roles["implemented"][field]
            self.sign("policy", "root", self.policy)
            with self.assertRaisesRegex(ValueError, "separate"):
                self.advance("planned")
            roles["accepted"][field] = saved
        self.sign("policy", "root", self.policy)
        self.through("tested")
        self.record("deployed")
        self.clock.return_value += 600
        with self.assertRaisesRegex(ValueError, "expired"):
            self.advance("deployed")
        self.clock.return_value = self.now
        self.requirements["criteria"].pop("once")
        self.sign("policy", "root", self.policy)
        with self.assertRaisesRegex(ValueError, "unapproved"):
            self.advance("deployed")

    def test_parallel_admission_and_resigned_plan(self):
        def try_planning(_):
            try:
                return self.advance("planned")["stage"]
            except ValueError as error:
                return str(error)
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(try_planning, range(2))),
                                  ["planned", "replay, gap or changed history"])
        self.policy["expires_at"] += 1
        self.previous = self.plan_hash = self.sign("policy", "root", self.policy)
        self.record("implemented")
        with self.assertRaisesRegex(ValueError, "changed history"):
            self.advance("implemented")

    def test_invalid_target_and_untrusted_link(self):
        for target in ("http://127.0.0.1", "https://localhost", "https://preview.example.org", "mock"):
            self.requirements["target"] = target
            self.register.write_bytes(encode({"importer": self.requirements}))
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "target"):
                gate.register(self.register)
        path = self.bundle / "artifact"
        path.unlink()
        path.symlink_to(self.register)
        with self.assertRaises(OSError):
            gate.read(path)

    def test_no_silent_reset_or_ambiguous_register(self):
        gate.ledger(self.trust).unlink()
        with self.assertRaises(sqlite3.Error):
            self.advance("planned")
        self.register.write_bytes(b'{"importer":1,"importer":2}')
        with self.assertRaisesRegex(ValueError, "duplicate"):
            gate.register(self.register)
        self.requirements["evidence"].pop("deployed")
        self.register.write_bytes(encode({"importer": self.requirements}))
        with self.assertRaises(ValueError):
            gate.register(self.register)
