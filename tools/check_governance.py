"""Read back GitHub governance for a public project and a read-only participant."""
import argparse
import json
import re
import subprocess
from urllib.parse import quote, unquote


def get(path):
    """Never include error bodies, headers or server-supplied text in the report."""
    try:
        result = subprocess.run(
            ["gh", "api", "--hostname", "github.com", "--method", "GET", path],
            capture_output=True, timeout=15, check=False,
        )
        return json.loads(result.stdout) if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


def obj(value):
    return value if isinstance(value, dict) else {}


def requires_review(settings, stale_key):
    count = settings.get("required_approving_review_count")
    return (type(count) is int and count >= 1 and settings.get(stale_key) is True
            and settings.get("require_last_push_approval") is True)


def requires_verify(checks, app_key):
    return isinstance(checks, list) and any(
        obj(c).get("context") == "verify" and type(c.get(app_key)) is int and c[app_key] == 15368 for c in checks
    )


def classic_ok(policy, personal):
    for field, expected in (("enforce_admins", True), ("required_conversation_resolution", True),
                            ("allow_force_pushes", False), ("allow_deletions", False)):
        if obj(policy.get(field)).get("enabled") is not expected:
            return False
    review = obj(policy.get("required_pull_request_reviews"))
    checks = obj(policy.get("required_status_checks"))
    # GitHub only allows actor bypass lists on organization repositories.
    bypass = review.get("bypass_pull_request_allowances")
    if bypass is not None or not personal:
        if any(obj(bypass).get(key) != [] for key in ("apps", "teams", "users")):
            return False
    return (requires_review(review, "dismiss_stale_reviews") and checks.get("strict") is True
            and requires_verify(checks.get("checks"), "app_id"))


def detail_rules(data, ident, branch, default):
    ref = "refs/heads/" + unquote(branch)
    conditions = obj(obj(data.get("conditions")).get("ref_name"))
    include = conditions.get("include")
    rules = data.get("rules")
    if (type(data.get("id")) is not int or data["id"] != ident
            or data.get("target") != "branch" or data.get("enforcement") != "active"
            or data.get("bypass_actors") != [] or conditions.get("exclude") != []
            or not isinstance(include, list) or not isinstance(rules, list)
            or not (ref in include or "~ALL" in include or (default and "~DEFAULT_BRANCH" in include))):
        return []
    return rules


def observed_controls(ident, matches):
    """Report corroborated fields only. A missing observation stays unknown."""
    review = obj(matches.get("pull_request"))
    checks = obj(matches.get("required_status_checks"))
    count = review.get("required_approving_review_count")
    values = checks.get("required_status_checks")

    def flag(value):
        return value if type(value) is bool else None

    return {
        "id": ident,
        "blocks_deletion": True if "deletion" in matches else None,
        "blocks_force_push": True if "non_fast_forward" in matches else None,
        "approvals": count if type(count) is int and count >= 0 else None,
        "dismiss_stale": flag(review.get("dismiss_stale_reviews_on_push")),
        "last_push_approval": flag(review.get("require_last_push_approval")),
        "resolve_threads": flag(review.get("required_review_thread_resolution")),
        "verify_from_actions": requires_verify(values, "integration_id") if isinstance(values, list) else None,
        "strict": flag(checks.get("strict_required_status_checks_policy")),
    }


def ruleset_ok(read, branch, default, report):
    """Only count active, applicable rules with positively verified no-bypass settings."""
    accepted = set()
    trusted = {}
    observed = {}
    for page in range(1, 11):
        suffix = "" if page == 1 else f"&page={page}"
        rules = read(f"/rules/branches/{branch}?per_page=100{suffix}")
        if not isinstance(rules, list):
            return False
        for rule in rules:
            ident = obj(rule).get("ruleset_id")
            if type(ident) is not int or ident < 1:
                continue
            if ident not in trusted:
                detail = obj(read(f"/rulesets/{ident}"))
                trusted[ident] = detail_rules(detail, ident, branch, default)
            # Effective rules and the same active ruleset must agree.
            if not any(obj(item).get("type") == rule.get("type")
                       and json.dumps(obj(item).get("parameters"), sort_keys=True)
                       == json.dumps(rule.get("parameters"), sort_keys=True)
                       for item in trusted[ident]):
                continue
            kind = rule.get("type")
            params = obj(rule.get("parameters"))
            if kind in ("pull_request", "required_status_checks", "non_fast_forward", "deletion"):
                observed.setdefault(ident, {})[kind] = params
            if kind in ("non_fast_forward", "deletion"):
                accepted.add(kind)
            elif kind == "pull_request" and requires_review(params, "dismiss_stale_reviews_on_push"):
                if params.get("required_review_thread_resolution") is True:
                    accepted.add(kind)
            elif kind == "required_status_checks" and params.get("strict_required_status_checks_policy") is True:
                if requires_verify(params.get("required_status_checks"), "integration_id"):
                    accepted.add(kind)
        if len(rules) < 100:
            if report is not None:
                report["main_rulesets"] = [
                    observed_controls(key, observed[key]) for key in sorted(observed)
                ]
            return len(accepted) == 4
    return False


def protection(read, name, personal, default=True, report=None):
    branch = quote(name, safe="")
    info = obj(read(f"/branches/{branch}"))
    if info.get("name") != name or type(info.get("protected")) is not bool:
        return "unknown"
    if report is not None:
        report["main_protected"] = info["protected"]
    if not info["protected"]:
        return "unprotected"
    if ruleset_ok(read, branch, default, report):
        return "ruleset"
    if classic_ok(obj(read(f"/branches/{branch}/protection")), personal):
        return "classic"
    return "unverified"


def audit(repo, expected_id, participant, fetch=get):
    def read(suffix):
        return fetch(f"repos/{repo}{suffix}")

    result = dict(passed=False, repository_verified=False, default_is_main=None,
                  main="unknown", default="unknown", permission="unknown",
                  main_protected=None, main_rulesets=[])
    metadata = obj(read(""))
    name = metadata.get("default_branch")
    if (type(metadata.get("id")) is not int or metadata["id"] != expected_id
            or metadata.get("visibility") != "public" or metadata.get("private") is not False
            or str(metadata.get("full_name")).lower() != repo.lower()
            or not isinstance(name, str) or not name or name in (".", "..")):
        return result
    result.update(repository_verified=True, default_is_main=name == "main")
    personal = obj(metadata.get("owner")).get("type") == "User"
    result["main"] = protection(read, "main", personal, name == "main", report=result)
    result["default"] = result["main"] if name == "main" else protection(read, name, personal)
    access = obj(read(f"/collaborators/{participant}/permission"))
    permission = access.get("permission")
    user = obj(access.get("user"))
    # The legacy permission field can map triage to read.
    if (isinstance(user.get("login"), str) and user["login"].lower() == participant.lower()
            and permission in ("none", "read", "triage", "write", "maintain", "admin")):
        result["permission"] = permission
    if result["permission"] == "read":
        flags = obj(user.get("permissions"))
        if (access.get("role_name") != "read" or flags.get("pull") is not True
                or any(flags.get(key) is not False for key in ("admin", "push", "maintain", "triage"))):
            result["permission"] = "unknown"
    result["passed"] = (name == "main" and result["main"] in ("ruleset", "classic")
                        and result["permission"] == "read")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", help="OWNER/REPO on github.com")
    parser.add_argument("repository_id", type=int, help="Known public GitHub repository ID")
    parser.add_argument("participant", help="Public contributor login, expected access is read")
    args = parser.parse_args()
    if (not re.fullmatch(r"[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+", args.repository)
            or args.repository.split("/")[1] in (".", "..") or args.repository_id <= 0
            or not re.fullmatch(r"[a-zA-Z0-9-]+", args.participant)):
        parser.error("Invalid public repository, ID or participant")
    report = audit(args.repository, args.repository_id, args.participant)
    print(json.dumps(report, sort_keys=True))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
