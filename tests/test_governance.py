"""Offline GitHub response fixtures. Never contact GitHub from untrusted CI."""
import copy
import itertools
import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.check_governance import audit, get


def policy(name):
    path = Path(__file__).resolve().parents[1] / "governance" / name
    return json.loads(path.read_text())


class GovernanceTests(unittest.TestCase):
    def setUp(self):
        self.repo = "sample/project"
        self.root = f"repos/{self.repo}"
        ruleset = policy("default-ruleset.json")
        self.data = {
            "": dict(id=5, full_name=self.repo, private=False, visibility="public", default_branch="main",
                     owner={"type": "User"}),
            "/branches/main": dict(name="main", protected=True),
            "/rules/branches/main?per_page=100": [
                dict(copy.deepcopy(rule), ruleset_id=7) for rule in ruleset["rules"]
            ],
            "/rulesets/7": dict(ruleset, id=7),
            "/collaborators/reader/permission": dict(
                permission="read", role_name="read",
                user=dict(login="Reader", permissions=dict(pull=True, admin=False, maintain=False,
                                                          push=False, triage=False))),
        }

    def read(self, path):
        self.assertTrue(path.startswith(self.root))
        return self.data.get(path[len(self.root):])

    def run_check(self):
        return audit(self.repo, 5, "reader", self.read)

    def test_verified_ruleset_and_read(self):
        report = self.run_check()
        self.assertTrue(report["passed"])
        self.assertEqual(report["main"], "ruleset")
        self.assertEqual(report["permission"], "read")

    def test_current_default_and_main_are_distinct(self):
        self.data[""]["default_branch"] = "bootstrap/initialize"
        self.data["/branches/bootstrap%2Finitialize"] = dict(name="bootstrap/initialize", protected=False)
        result = self.run_check()
        self.assertFalse(result["passed"])
        self.assertFalse(result["default_is_main"])
        self.assertEqual(result["default"], "unprotected")
        self.assertEqual(result["main"], "ruleset")

    def test_unprotected_or_missing_branch(self):
        self.data["/branches/main"]["protected"] = False
        self.assertEqual(self.run_check()["main"], "unprotected")
        del self.data["/branches/main"]
        self.assertEqual(self.run_check()["main"], "unknown")

    def test_identity_and_visibility(self):
        for key, value in (("id", 6), ("full_name", "sample/moved"), ("private", True)):
            with self.subTest(key=key), patch.dict(self.data[""], {key: value}):
                self.assertFalse(self.run_check()["passed"])
        self.data[""] = None
        self.assertFalse(self.run_check()["passed"])

    def test_partial_or_bypassable_protection(self):
        detail = self.data["/rulesets/7"]
        for key, value in (("id", 8), ("target", "tag"), ("enforcement", "evaluate"),
                           ("bypass_actors", [{"actor_type": "Team"}])):
            with self.subTest(key=key), patch.dict(detail, {key: value}):
                self.assertFalse(self.run_check()["passed"])
        del detail["bypass_actors"]
        self.assertFalse(self.run_check()["passed"])
        del self.data["/rulesets/7"]
        self.assertFalse(self.run_check()["passed"])

    def test_effective_rules_required(self):
        rules = self.data["/rules/branches/main?per_page=100"]
        for i in range(len(rules)):
            with self.subTest(i=i), patch.dict(self.data, {"/rules/branches/main?per_page=100": rules[:i]+rules[i+1:]}):
                self.assertFalse(self.run_check()["passed"])
        for rule in rules:
            for key in rule.get("parameters", {}):
                if key == "require_code_owner_review":
                    continue
                with self.subTest(key=key), patch.dict(rule["parameters"], {key: False}):
                    self.assertFalse(self.run_check()["passed"])
        rules[-1]["parameters"]["required_status_checks"][0]["integration_id"] = -1
        self.assertFalse(self.run_check()["passed"])

    def test_role_does_not_imply_invitation_or_appropriate_access(self):
        key = "/collaborators/reader/permission"
        for response in (None, {}, {"permission": "read", "user": {"login": "someone-else"}}):
            self.data[key] = response
            self.assertEqual(self.run_check()["permission"], "unknown")
            self.assertFalse(self.run_check()["passed"])
        self.data[key] = {"permission": "write", "user": {"login": "reader"}}
        self.assertEqual(self.run_check()["permission"], "write")
        self.assertFalse(self.run_check()["passed"])

    def test_contradictory_evidence(self):
        detail = self.data["/rulesets/7"]
        for key, value in (("rules", []), ("conditions", {"ref_name": {"exclude": ["refs/heads/main"]}})):
            with patch.dict(detail, {key: value}):
                self.assertFalse(self.run_check()["passed"])
        with patch.dict(self.data[""], visibility="internal"):
            self.assertFalse(self.run_check()["passed"])
        with patch.dict(self.data["/collaborators/reader/permission"], role_name="triage"):
            self.assertFalse(self.run_check()["passed"])
        detail["rules"][-1]["parameters"]["required_status_checks"][0]["integration_id"] = -1
        self.assertFalse(self.run_check()["passed"])

    def test_enforced_subset_is_visible_without_granting_full_pass(self):
        rules = self.data["/rulesets/7"]["rules"]
        effective = self.data["/rules/branches/main?per_page=100"]
        self.data["/rulesets/7"]["conditions"]["ref_name"]["include"] = ["~DEFAULT_BRANCH"]
        for group in (rules, effective):
            review = next(rule["parameters"] for rule in group if rule["type"] == "pull_request")
            review.update(require_last_push_approval=False, required_review_thread_resolution=False)
        report = self.run_check()
        self.assertTrue(report["main_protected"])
        self.assertFalse(report["passed"])
        self.assertEqual(report["main"], "unverified")
        self.assertEqual(report["main_rulesets"], [{
            "id": 7, "blocks_deletion": True, "blocks_force_push": True,
            "approvals": 1, "dismiss_stale": True, "last_push_approval": False,
            "resolve_threads": False, "verify_from_actions": True, "strict": True
        }])

    def test_do_not_report_unproven_details(self):
        ruleset = self.data["/rulesets/7"]
        ruleset["rules"][-1]["parameters"]["required_status_checks"][0]["integration_id"] = -1
        report = self.run_check()
        self.assertIsNone(report["main_rulesets"][0]["verify_from_actions"])
        self.assertFalse(report["passed"])
        del ruleset["bypass_actors"]
        self.assertEqual(self.run_check()["main_rulesets"], [])
        self.assertTrue(self.run_check()["main_protected"])
        del self.data["/branches/main"]
        self.assertIsNone(self.run_check()["main_protected"])

    def test_incomplete_paging_does_not_emit_partial_evidence(self):
        rules = self.data["/rules/branches/main?per_page=100"]
        rules.extend([{}] * (100 - len(rules)))
        report = self.run_check()
        self.assertFalse(report["passed"])
        self.assertEqual(report["main_rulesets"], [])

    def test_independent_policy_matrix(self):
        # Reuse the external audit's 4,608-case truth table as a regression check.
        decisions = 0
        cases = itertools.product(*([[False, True]] * 9), [0, 1, 2], ["read", "write", "unknown"])
        for values in cases:
            (deletion, force, stale, last, threads, strict, app, bypass,
             protected, approval, permission) = values
            rules = []
            if deletion:
                rules.append({"type": "deletion"})
            if force:
                rules.append({"type": "non_fast_forward"})
            rules.extend([
                {"type": "pull_request", "parameters": {
                    "required_approving_review_count": approval,
                    "dismiss_stale_reviews_on_push": stale,
                    "require_last_push_approval": last,
                    "required_review_thread_resolution": threads}},
                {"type": "required_status_checks", "parameters": {
                    "strict_required_status_checks_policy": strict,
                    "required_status_checks": [{"context": "verify", "integration_id": 15368 if app else 1}]}}
            ])
            self.data["/branches/main"]["protected"] = protected
            self.data["/rulesets/7"].update(bypass_actors=[{}] if bypass else [], rules=rules)
            self.data["/rules/branches/main?per_page=100"] = [dict(r, ruleset_id=7) for r in rules]
            access = self.data["/collaborators/reader/permission"]
            access.update(permission=permission, role_name=permission)
            access["user"]["permissions"].update(push=permission == "write", triage=permission == "write")
            expected = all([deletion, force, stale, last, threads, strict, app, not bypass,
                            protected, approval > 0, permission == "read"])
            actual = self.run_check()["passed"]
            self.assertEqual(actual, expected, values)
            decisions += actual
        self.assertEqual(decisions, 2)

    def test_classic_policy(self):
        self.data["/rules/branches/main?per_page=100"] = []
        classic = policy("main-protection.json")
        for key, value in list(classic.items()):
            if type(value) is bool:
                classic[key] = {"enabled": value}
        self.data["/branches/main/protection"] = classic
        self.assertEqual(self.run_check()["main"], "classic")
        for key, value in list(classic.items()):
            with self.subTest(key=key), patch.dict(classic, {key: None}):
                if key != "restrictions":
                    self.assertFalse(self.run_check()["passed"])
        review = classic["required_pull_request_reviews"]
        review["bypass_pull_request_allowances"] = {"users": [{}], "teams": [], "apps": []}
        self.assertFalse(self.run_check()["passed"])

    @patch("tools.check_governance.subprocess.run")
    def test_transport_is_read_only_and_failure_is_redacted(self, run):
        run.return_value = subprocess.CompletedProcess([], 403, b"confidential", b"confidential")
        self.assertIsNone(get(self.root))
        self.assertEqual(run.call_args.args[0][:6], ["gh", "api", "--hostname", "github.com", "--method", "GET"])
        run.side_effect = subprocess.TimeoutExpired("gh", 1)
        self.assertIsNone(get(self.root))
