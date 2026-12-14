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

        self.challenge = "a" * 64  # deliberately wrong until we have a ledger decision
        self.revision = "b" * 40

    def advance(self, stage):
        decision = gate.advance(self.trust, self.bundle, self.policy["capability"], self.attempt, stage)
        self.challenge = decision["next_challenge"]
        self.now += 10
        self.clock.return_value = self.now
        return decision

    def record(self, stage, signer=None, raw=None, original=None, detail=None, **changes):
        source, result = gate.PROOFS[stage]
        source = source or self.requirements["observation"]
        checks = {} if stage in ("implemented", "deployed") else {"once": "pass", "total": "pass"}
        observed = {
            "attempt": self.attempt, "stage": stage, "artifact_sha256": sha(self.artifact),
            "target": self.requirements["target"], "user_role": "clerk",
            "source": source, "result": result, "checks": checks,
            "observed_at": self.now, "reference": "collector/42/" + stage,
        }
        revision = self.revision
        values = {
            "build": {"revision": revision},
            "test_run": {"revision": revision, "passed": 2, "failed": 0, "exit_code": 0},
            "production_deployment": {"deployment_id": "deploy-42", "state": "active",
                                      "active_revision": revision},
            "production_completed_run": {"active_revision": revision, "run_id": "run-42",
                                         "started_at": self.now - 3, "finished_at": self.now - 1,
                                         "outcome": "success", "result_sha256": sha(b"two invoices")},
            "production_provider_receipt": {"active_revision": revision, "receipt_id": "receipt-42",
                                            "provider_target": observed["target"], "status": "confirmed",
                                            "mode": "live"},
            "production_installation": {"active_revision": revision, "installation_id": "install-42",
                                        "exit_code": 0, "installed_sha256": sha(self.artifact)},
            "production_user_session": {"active_revision": revision, "session_id": "session-42",
                                        "observed_role": "clerk", "status": "completed"},
            "owner_review": {"verified_sha256": self.previous, "decision": "approved"},
        }[source]
        if self.policy["capability"] == "live_page" and stage == "independently_verified":
            values = {"session_id": "session-42", "active_revision": revision,
                      "final_url": observed["target"], "status_code": 200, "assets": json.loads(self.artifact),
                      "desktop": "pass", "mobile": "pass", "reload": "pass", "isolation": "pass"}
        values.update(detail or {})
        environment = {"implemented": "build", "tested": "test"}.get(stage, "production")
        collector = dict(observed, environment=environment, challenge=self.challenge, details=values)
        collector.update(original or {})
        if raw is None:
            raw = encode(collector)
        (self.bundle / (stage + ".source")).write_bytes(raw)
        observed["source_sha256"] = sha(raw)
        observed.update(changes)
        data = encode(observed)
        (self.bundle / (stage + ".evidence")).write_bytes(data)
        return self.sign(stage, signer or stage, {
            "identity": stage + "_actor", "stage": stage, "policy_sha256": self.plan_hash,
            "previous_sha256": self.previous, "artifact_sha256": sha(self.artifact),
            "evidence_sha256": sha(data), "challenge": self.challenge,
        })

    def select(self, observation, name="importer"):
        self.requirements["observation"] = observation
        self.policy["capability"] = name
        self.register.write_bytes(encode({name: self.requirements}))
        self.previous = self.plan_hash = self.sign("policy", "root", self.policy)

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
        with self.assertRaisesRegex(ValueError, "challenge"):
            self.advance("implemented")
        self.record("implemented")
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

    def test_signatures_cannot_overrule_collector(self):
        self.through("deployed")
        stage = "independently_verified"
        for raw in (b"pending", b"{}", b"null", b'{"result":"failed"}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.record(stage, raw=raw)
                self.advance(stage)
        for change in (
            {"source": "mock"}, {"source": "unknown"}, {"result": "scheduled"},
            {"environment": "preview"}, {"target": "https://preview.example.org"},
            {"checks": {"once": "pass", "total": "fail"}}, {"user_role": "admin"},
            {"artifact_sha256": "c" * 64}, {"challenge": "d" * 64}, {"reference": "pending"},
            {"observed_at": 0}, {"observed_at": self.now - 1}, {"extra": True},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.record(stage, original=change)
                self.advance(stage)

    def assert_details(self, bad):
        stage = "independently_verified"
        for change in bad:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.record(stage, detail=change)
                self.advance(stage)
        self.record(stage)
        self.assertEqual(self.advance(stage)["stage"], stage)

    def test_run_must_finish_after_deployment(self):
        self.through("tested")
        for change in ({"state": "pending"}, {"deployment_id": ""}, {"active_revision": "c" * 40}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.record("deployed", detail=change)
                self.advance("deployed")
        self.previous = self.record("deployed")
        self.advance("deployed")
        self.assert_details([{"run_id": None}, {"run_id": "0"}, {"run_id": "scheduled"}, {"outcome": "failed"},
                             {"started_at": 0}, {"finished_at": None}, {"started_at": self.now},
                             {"finished_at": self.now+1}, {"result_sha256": "pending"}])

    def test_page_needs_literal_url_and_matching_served_assets(self):
        self.requirements["target"] = "https://public.example.org/guide"
        self.artifact = encode({k: sha(k.encode()) for k in ("view.js", "view.css", "source.js", "events.json")})
        (self.bundle / "artifact").write_bytes(self.artifact)
        self.requirements["revision_sha256"] = sha(self.revision.encode("ascii"))
        self.requirements["artifact_sha256"] = sha(self.artifact)
        self.select("production_user_session", "live_page")
        self.through("deployed")
        self.assert_details([{"final_url": "https://preview.example.org/guide"}, {"status_code": 404},
                             {"assets": {}}, {"assets": dict(json.loads(self.artifact), **{"events.json": "c"*64})},
                             {"mobile": "fail"}, {"reload": "fail"}, {"isolation": "fail"}])

    def test_known_release_needs_pinned_artifact(self):
        self.select("production_installation", "historical")
        with self.assertRaisesRegex(ValueError, "missing field"):
            self.advance("planned")
        self.requirements["revision_sha256"] = sha(self.revision.encode("ascii"))
        self.requirements["artifact_sha256"] = sha(b"approved release bytes")
        self.select("production_installation", "historical")
        self.advance("planned")
        self.record("implemented")
        with self.assertRaisesRegex(ValueError, "unapproved artifact"):
            self.advance("implemented")

    def test_approved_bytes_do_not_authorize_an_invented_revision(self):
        self.requirements.update(artifact_sha256=sha(self.artifact),
                                 revision_sha256=sha(self.revision.encode("ascii")))
        self.select("production_installation", "historical")
        self.advance("planned")
        self.revision = "f" * 40
        self.record("implemented")
        with self.assertRaisesRegex(ValueError, "unapproved revision"):
            self.advance("implemented")

    def test_live_provider_receipt(self):
        self.select("production_provider_receipt")
        self.through("deployed")
        self.assert_details([{"mode": "mock"}, {"receipt_id": "pending"}, {"status": "failed"},
                             {"provider_target": "other.example.org"}, {"active_revision": "c" * 40}])

    def test_installation_bytes_and_exit_code(self):
        self.select("production_installation")
        self.through("deployed")
        self.assert_details([{"installed_sha256": "c" * 64}, {"exit_code": 1}, {"exit_code": False}])

    def test_observed_role(self):
        self.select("production_user_session")
        self.through("deployed")
        self.assert_details([{"observed_role": "admin"}, {"status": "draft"}])

    def test_challenge_and_timestamp_required_at_each_step(self):
        self.advance("planned")
        old = self.challenge
        self.record("implemented", observed_at=self.now-10)
        with self.assertRaisesRegex(ValueError, "stale"):
            self.advance("implemented")
        self.previous = self.record("implemented")
        self.advance("implemented")
        self.assertNotEqual(self.challenge, old)
        valid = self.challenge
        self.challenge = old
        self.record("tested")
        with self.assertRaisesRegex(ValueError, "challenge"):
            self.advance("tested")
        self.challenge = valid
        for bad in ({"passed": 0}, {"failed": 1}, {"exit_code": 1}, {"revision": "c" * 40}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.record("tested", detail=bad)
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
