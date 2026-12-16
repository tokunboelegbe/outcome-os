"""Offline, one-step lifecycle verifier. Run from a protected installation."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time


# Every step has its own key. The authority signs the plan before any work.
PROOFS = {
    "implemented": ("build", "built"),
    "tested": ("test_run", "passed"),
    "deployed": ("production_deployment", "deployed"),
    "independently_verified": (None, "completed"),
    "accepted": ("owner_review", "accepted"),
}
STAGES = ("planned", *PROOFS)
OBSERVATIONS = (
    "production_user_session", "production_provider_receipt",
    "production_completed_run", "production_installation",
)
NAMESPACE = "outcome-os.lifecycle.v1"


def require(valid, reason):
    if not valid:
        raise ValueError(reason)


def read(path, limit=262144):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "unsafe evidence file")
        data = stream.read(limit + 1)
    require(0 < len(data) <= limit, "empty or oversized file")
    return data


def digest(data):
    return hashlib.sha256(data).hexdigest()


def decode(data):
    def unique(pairs):
        obj = dict(pairs)
        require(len(pairs) == len(obj), "duplicate key")
        return obj
    def invalid(_):
        raise ValueError("expected an integer")
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique,
                      parse_float=invalid, parse_constant=invalid)


def fields(obj, keys):
    require(type(obj) is dict and set(obj) == set(keys), "unexpected or missing field")


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_-]{0,127}", value),
            "invalid identifier")


def register(path):
    entries = decode(read(path))
    require(type(entries) is dict and entries, "empty register")
    for name, item in entries.items():
        identifier(name)
        required = {"target", "user_role", "observation", "criteria", "evidence"}
        if name in ("historical", "live_page") or (type(item) is dict and "artifact_sha256" in item):
            required.update({"artifact_sha256", "revision_sha256"})
        fields(item, required)
        if "artifact_sha256" in item:
            hex_string(item["artifact_sha256"], 64)
            hex_string(item["revision_sha256"], 64)
        require(item["observation"] in OBSERVATIONS, "invalid observation class")
        fields(item["evidence"], PROOFS)
        criteria = item["criteria"]
        require(type(criteria) is dict and criteria, "missing criteria")
        for criterion in criteria:
            identifier(criterion)
        for text in (item["user_role"], *criteria.values(), *item["evidence"].values()):
            require(isinstance(text, str) and text.strip() and text.isprintable(), "missing requirement")
        target = item["target"]
        require(isinstance(target, str) and re.fullmatch(
            r"(?:https://[a-zA-Z][a-zA-Z0-9.-]*\.[a-zA-Z]{2,}|[a-zA-Z][a-zA-Z0-9_.-]*(?::[a-zA-Z0-9_.-]+)*)(?:/[\w./-]*)?",
            target, re.ASCII), "invalid target")
        forbidden = r"localhost|local|mock|preview|sandbox|staging|scheduled|simulation|test|dev"
        require(not re.search(rf"(^|[^a-z0-9])({forbidden})([^a-z0-9]|$)", target, re.I),
                "non-production target")
    return entries


def key(value):
    require(isinstance(value, str) and re.fullmatch("ssh-ed25519 [A-Za-z0-9+/]{68}", value),
            "expected a single Ed25519 public key without comment")
    raw = base64.b64decode(value.split()[1], validate=True)
    require(raw.startswith(b"\0\0\0\x0bssh-ed25519\0\0\0\x20"), "invalid Ed25519 key")
    return value


def signed(path, public):
    data = read(path)
    signature = read(path.with_suffix(".json.sig"), 4096)
    # Give ssh-keygen only validated signer syntax and a snapshot of the signature.
    with tempfile.TemporaryDirectory() as temp:
        allowed = Path(temp) / "allowed"
        allowed.write_text("authorized " + public + "\n", encoding="ascii")
        sig = Path(temp) / "signature"
        sig.write_bytes(signature)
        check = subprocess.run(
            ["/usr/bin/ssh-keygen", "-Y", "verify", "-f", allowed, "-I", "authorized",
             "-n", NAMESPACE, "-s", sig],
            input=data, capture_output=True, timeout=5, env={"LC_ALL": "C"},
        )
    require(check.returncode == 0, "invalid signature")
    return decode(data), digest(data)


def plan(trust, bundle, capability, attempt, now):
    root = key(read(trust / "root.pub").decode("ascii").rstrip("\n"))
    policy, fingerprint = signed(bundle / "policy.json", root)
    fields(policy, ("version", "capability", "requirements", "attempt", "issued_at",
                    "expires_at", "signers"))
    require(type(policy["version"]) is int and policy["version"] == 1, "unsupported policy")
    require(re.fullmatch("[a-f0-9]{32}", attempt) and policy["attempt"] == attempt
            and policy["capability"] == capability, "wrong attempt or capability")
    approved = register(trust / "register.json")
    require(capability in approved and policy["requirements"] == approved[capability],
            "unapproved requirements")
    start, end = policy["issued_at"], policy["expires_at"]
    require(type(start) is int and type(end) is int and 0 < start <= now < end <= start + 7 * 86400,
            "expired, future or overlong policy")
    fields(policy["signers"], PROOFS)
    keys, people = {root}, set()
    for actor in policy["signers"].values():
        fields(actor, ("identity", "key"))
        identifier(actor["identity"])
        public = key(actor["key"])
        require(public not in keys and actor["identity"] not in people, "roles must be separate")
        keys.add(public)
        people.add(actor["identity"])
    return policy, fingerprint


def reference(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9:._/-]{0,255}", value),
            "missing evidence reference")
    reserved = {"unknown", "none", "pending", "draft", "mock", "sandbox", "scheduled",
                "preview", "local", "localhost", "simulation", "synthetic", "failed"}
    require(value.strip("0") and reserved.isdisjoint(re.split("[^a-z0-9]+", value.lower())),
            "unresolved reference")


def hex_string(value, length):
    require(isinstance(value, str) and re.fullmatch("[a-f0-9]{%d}" % length, value)
            and value != "0" * length, "invalid digest or revision")


def details(source, values, observed, revision, previous, admitted, assets):
    """Compare collector readbacks with the same build, target and active release."""
    require(isinstance(values, dict), "missing collector record")
    data = values.copy()
    if source == "build":
        revision = data.pop("revision", None)
        hex_string(revision, 40)
        expected = {}
    elif source == "test_run":
        passed = data.pop("passed", None)
        require(type(passed) is int and passed > 0, "no passing tests")
        require(type(data.get("exit_code")) is int and type(data.get("failed")) is int,
                "missing test counts")
        expected = {"revision": revision, "exit_code": 0, "failed": 0}
    elif source == "owner_review":
        expected = {"verified_sha256": previous, "decision": "approved"}
    else:
        expected = {"active_revision": revision}
        if source == "production_deployment":
            reference(data.pop("deployment_id", None))
            expected.update(state="active")
        elif source == "production_completed_run":
            reference(data.pop("run_id", None))
            start, finish = data.pop("started_at", None), data.pop("finished_at", None)
            require(type(start) is int and type(finish) is int
                    and admitted <= start < finish <= observed["observed_at"], "invalid run window")
            hex_string(data.pop("result_sha256", None), 64)
            expected.update(outcome="success")
        elif source == "production_installation":
            reference(data.pop("installation_id", None))
            require(type(data.get("exit_code")) is int, "missing installation exit code")
            expected.update(exit_code=0, installed_sha256=observed["artifact_sha256"])
        elif source == "production_provider_receipt":
            reference(data.pop("receipt_id", None))
            expected.update(provider_target=observed["target"], status="confirmed", mode="live")
        elif source == "production_user_session":
            reference(data.pop("session_id", None))
            if assets is None:
                expected.update(observed_role=observed["user_role"], status="completed")
            else:
                expected.update(final_url=observed["target"], status_code=200, desktop="pass",
                                mobile="pass", reload="pass", isolation="pass", assets=assets)
        else:
            raise ValueError("unknown observation type")
    require(data == expected, "collector evidence does not match the required outcome")
    return revision


def proof(bundle, stage, policy, plan_hash, prior, artifact, revision, now, assets):
    _, previous, admitted, challenge = prior
    hex_string(challenge, 64)
    actor = policy["signers"][stage]
    receipt, fingerprint = signed(bundle / (stage + ".json"), actor["key"])
    data = read(bundle / (stage + ".evidence"))
    expected = {
        "stage": stage, "identity": actor["identity"], "policy_sha256": plan_hash,
        "previous_sha256": previous, "artifact_sha256": artifact, "evidence_sha256": digest(data),
        "challenge": challenge,
    }
    require(receipt == expected, "receipt does not match challenge, signer, policy, predecessor or bytes")
    req = policy["requirements"]
    source, result = PROOFS[stage]
    source = source or req["observation"]
    checks = {}
    if stage in ("tested", "independently_verified", "accepted"):
        checks = dict.fromkeys(req["criteria"], "pass")
    observed = decode(data)
    source_bytes = read(bundle / (stage + ".source"))
    expected = {
        "attempt": policy["attempt"], "stage": stage, "artifact_sha256": artifact,
        "target": req["target"], "user_role": req["user_role"], "source": source,
        "result": result, "checks": checks,
    }
    fields(observed, (*expected, "source_sha256", "observed_at", "reference"))
    timestamp = observed["observed_at"]
    require(type(timestamp) is int and 0 < admitted < timestamp <= now, "out-of-order, stale or future proof")
    reference(observed["reference"])
    expected.update(observed_at=timestamp, reference=observed["reference"])
    require(observed == dict(expected, source_sha256=digest(source_bytes)), "wrong observation or unmet criterion")
    original = decode(source_bytes)
    env = {"implemented": "build", "tested": "test"}.get(stage, "production")
    expected.update(challenge=challenge, environment=env)
    fields(original, (*expected, "details"))
    values = original.pop("details")
    require(original == expected, "original contradicts signed evidence")
    return fingerprint, details(source, values, observed, revision, previous, admitted, assets)


def ledger(trust):
    info = trust.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and not info.st_mode & 0o077,
            "use a private runner-owned trust directory")
    return trust / "history.sqlite3"


def initialize(trust):
    path = ledger(trust)
    os.close(os.open(path, os.O_EXCL | os.O_CREAT | os.O_WRONLY, 0o600))
    db = sqlite3.connect(path)
    try:
        db.execute("CREATE TABLE history (attempt TEXT, step INTEGER, "
                   "digest TEXT, recorded INTEGER, challenge TEXT NOT NULL UNIQUE, "
                   "PRIMARY KEY(attempt, step))")
    finally:
        db.close()


def advance(trust, bundle, capability, attempt, to):
    """Recheck all bytes and commit exactly one transition, atomically."""
    path = ledger(trust)
    require(not trust.resolve().is_relative_to(bundle.resolve())
            and not bundle.resolve().is_relative_to(trust.resolve()), "separate trust and evidence")
    now = int(time.time())
    policy, pinned = plan(trust, bundle, capability, attempt, now)
    index = STAGES.index(to)
    query = "SELECT step, digest, recorded, challenge FROM history WHERE attempt=? ORDER BY step"
    db = sqlite3.connect(path.absolute().as_uri() + "?mode=rw", uri=True)
    try:
        prior = db.execute(query, (attempt,)).fetchall()
        message = "replay, gap or changed history"
        require(len(prior) == index and (not prior or prior[0][1] == pinned), message)
        fingerprint = pinned
        artifact = revision = assets = None
        if index:
            content = read(bundle / "artifact", 64 * 1024 * 1024)
            artifact = digest(content)
            required_hash = policy["requirements"].get("artifact_sha256")
            require(required_hash is None or required_hash == artifact, "unapproved artifact")
            if capability == "live_page":
                require(policy["requirements"]["observation"] == "production_user_session",
                        "live page needs an observed session")
                require(len(content) <= 262144, "oversized manifest")
                assets = decode(content)
                fields(assets, ("view.js", "view.css", "source.js", "events.json"))
                for value in assets.values():
                    hex_string(value, 64)
            for step, row in enumerate(prior):
                require(row[:2] == (step, fingerprint), message)
                fingerprint, revision = proof(bundle, STAGES[step + 1], policy, pinned, row,
                                              artifact, revision, now, assets)
            if required_hash is not None:
                require(digest(revision.encode("ascii")) == policy["requirements"]["revision_sha256"],
                        "unapproved revision")
        with db:
            db.execute("BEGIN IMMEDIATE")
            require(db.execute(query, (attempt,)).fetchall() == prior, message)
            recorded = int(time.time())
            require(now <= recorded < policy["expires_at"], "clock changed or policy expired")
            challenge = secrets.token_hex(32)
            db.execute("INSERT INTO history VALUES(?,?,?,?,?)",
                       (attempt, index, fingerprint, recorded, challenge))
    finally:
        db.close()
    return {"capability": capability, "attempt": attempt, "stage": to, "sha256": fingerprint,
            "policy_sha256": pinned, "artifact_sha256": artifact, "next_challenge": challenge}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check-register").add_argument("path", type=Path)
    sub.add_parser("init-history").add_argument("--trust", type=Path, required=True)
    step = sub.add_parser("advance")
    step.add_argument("--trust", type=Path, required=True)
    step.add_argument("--bundle", type=Path, required=True)
    step.add_argument("--capability", required=True)
    step.add_argument("--attempt", required=True)
    step.add_argument("--to", choices=STAGES, required=True)
    args = parser.parse_args()
    try:
        if args.command == "init-history":
            initialize(args.trust)
        elif args.command == "check-register":
            print(json.dumps({"registered": sorted(register(args.path))}))
        else:
            print(json.dumps(advance(args.trust, args.bundle, args.capability, args.attempt, args.to)))
    except (OSError, ValueError, RecursionError, sqlite3.Error, subprocess.SubprocessError) as exc:
        reason = str(exc) if type(exc) is ValueError else type(exc).__name__
        sys.exit("Blocked: " + reason)


if __name__ == "__main__":
    main()
