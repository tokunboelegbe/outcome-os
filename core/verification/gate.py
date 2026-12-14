"""Offline, one-step lifecycle verifier. Run from a protected installation."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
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
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique)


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
        fields(item, ("target", "user_role", "observation", "criteria", "evidence"))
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
    require(type(start) is int and type(end) is int and start <= now < end <= start + 7 * 86400,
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


def proof(bundle, stage, policy, plan_hash, previous, artifact, earliest, now):
    actor = policy["signers"][stage]
    receipt, fingerprint = signed(bundle / (stage + ".json"), actor["key"])
    data = read(bundle / (stage + ".evidence"))
    expected = {
        "stage": stage, "identity": actor["identity"], "policy_sha256": plan_hash,
        "previous_sha256": previous, "artifact_sha256": artifact, "evidence_sha256": digest(data),
    }
    require(receipt == expected, "receipt does not match signer, policy, predecessor, artifact or evidence")
    req = policy["requirements"]
    source, result = PROOFS[stage]
    checks = {}
    if stage in ("tested", "independently_verified", "accepted"):
        checks = dict.fromkeys(req["criteria"], "pass")
    observed = decode(data)
    source_bytes = read(bundle / (stage + ".source"), 16 * 1024 * 1024)
    require(source_bytes.strip(), "empty original evidence")
    expected = {
        "source_sha256": digest(source_bytes),
        "attempt": policy["attempt"], "stage": stage, "artifact_sha256": artifact,
        "target": req["target"], "user_role": req["user_role"], "source": source or req["observation"],
        "result": result, "checks": checks,
    }
    fields(observed, (*expected, "observed_at", "reference"))
    timestamp = observed.pop("observed_at")
    ref = observed.pop("reference")
    require(type(timestamp) is int and earliest <= timestamp <= now, "out-of-order, stale or future proof")
    require(isinstance(ref, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9:._/-]{0,255}", ref),
            "missing evidence reference")
    require(observed == expected, "wrong observation or unmet criterion")
    return fingerprint, timestamp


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
                   "digest TEXT, recorded INTEGER, PRIMARY KEY(attempt, step))")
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
    chain = [pinned]
    earliest = policy["issued_at"]
    artifact = None
    if index:
        artifact = digest(read(bundle / "artifact", 64 * 1024 * 1024))
        for stage in STAGES[1:index + 1]:
            fingerprint, earliest = proof(bundle, stage, policy, pinned, chain[-1], artifact, earliest, now)
            chain.append(fingerprint)
    db = sqlite3.connect(path.absolute().as_uri() + "?mode=rw", uri=True)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT step, digest, recorded FROM history WHERE attempt=? ORDER BY step",
                               (attempt,)).fetchall()
            require([row[:2] for row in prior] == list(enumerate(chain[:-1])),
                    "replay, gap or changed history")
            require(not prior or earliest >= prior[-1][2], "proof predates admission of predecessor")
            recorded = int(time.time())
            require(now <= recorded < policy["expires_at"], "clock changed or policy expired")
            db.execute("INSERT INTO history VALUES(?,?,?,?)", (attempt, index, chain[-1], recorded))
    finally:
        db.close()
    return {"capability": capability, "attempt": attempt, "stage": to, "sha256": chain[-1],
            "policy_sha256": pinned, "artifact_sha256": artifact}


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
