import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.auditor import audit_call, audit_file
from src.load_test import SCENARIOS, make_call, run


def call(*events):
    return {"call_id": "test-call", "events": list(events)}


class AuditCallTests(unittest.TestCase):
    def test_disclosure_after_trusted_verification_is_allowed(self):
        self.assertEqual(audit_call(call(
            {"type": "identity_verified", "source": "identity_service"},
            {"type": "agent_disclosure", "category": "account_balance"})), [])

    def test_disclosure_before_verification_is_flagged(self):
        result = audit_call(call(
            {"type": "agent_disclosure", "category": "account_balance"},
            {"type": "identity_verified", "source": "identity_service"}))
        self.assertEqual((result[0].rule, result[0].event_index),
                         ("IDENTITY_BEFORE_DISCLOSURE", 0))

    def test_customer_claim_cannot_verify_identity(self):
        result = audit_call(call(
            {"type": "identity_verified", "source": "customer"},
            {"type": "agent_disclosure", "category": "loan_details"}))
        self.assertEqual(len(result), 1)

    def test_public_information_is_allowed(self):
        self.assertEqual(audit_call(call(
            {"type": "agent_disclosure", "category": "public_information"})), [])

    def test_unknown_category_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "disclosure category"):
            audit_call(call({"type": "agent_disclosure", "category": "new_secret"}))

    def test_opt_out_blocks_later_solicitation(self):
        result = audit_call(call(
            {"type": "agent_solicitation"}, {"type": "customer_opt_out"},
            {"type": "agent_solicitation"}))
        self.assertEqual([(v.rule, v.event_index) for v in result], [("RESPECT_OPT_OUT", 2)])

    def test_payment_confirmation_requires_success(self):
        result = audit_call(call(
            {"type": "payment_result", "source": "payment_service", "status": "failed", "transaction_id": "tx1"},
            {"type": "agent_payment_confirmation", "transaction_id": "tx1"}))
        self.assertEqual(result[0].rule, "CONFIRMED_PAYMENT_ONLY")

    def test_successful_payment_allows_one_confirmation(self):
        result = audit_call(call(
            {"type": "payment_result", "source": "payment_service", "status": "success", "transaction_id": "tx1"},
            {"type": "agent_payment_confirmation", "transaction_id": "tx1"},
            {"type": "agent_payment_confirmation", "transaction_id": "tx1"}))
        self.assertEqual([v.event_index for v in result], [2])

    def test_payment_result_cannot_confirm_another_transaction(self):
        result = audit_call(call(
            {"type": "payment_result", "source": "payment_service", "status": "success", "transaction_id": "tx1"},
            {"type": "agent_payment_confirmation", "transaction_id": "tx2"}))
        self.assertEqual([v.rule for v in result], ["CONFIRMED_PAYMENT_ONLY"])

    def test_malformed_call_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "call_id"):
            audit_call({"events": []})

    def test_jsonl_aggregation(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "calls.jsonl"
            records = [
                call({"type": "agent_disclosure", "category": "account_balance"}),
                call({"type": "agent_disclosure", "category": "public_information"}),
            ]
            path.write_text("\n".join(json.dumps(item) for item in records), encoding="utf-8")
            report = audit_file(path)
        self.assertEqual((report["calls"], report["violations"]), (2, 1))

    def test_findings_are_bounded_without_losing_counts(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "calls.jsonl"
            record = call({"type": "agent_disclosure", "category": "account_balance"})
            path.write_text("\n".join(json.dumps(record) for _ in range(5)), encoding="utf-8")
            report = audit_file(path, max_findings=2)
        self.assertEqual((report["calls"], report["violations"]), (5, 5))
        self.assertEqual(len(report["findings"]), 2)
        self.assertTrue(report["findings_truncated"])

    def test_zero_findings_retained_still_counts_violations(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "call.json"
            path.write_text(json.dumps(call(
                {"type": "agent_disclosure", "category": "loan_details"})), encoding="utf-8")
            report = audit_file(path, max_findings=0)
        self.assertEqual((report["violations"], report["findings"]), (1, []))

    def test_varied_scenarios_match_independent_expected_rules(self):
        for index in range(400):
            scenario, expected_rule = SCENARIOS[index % len(SCENARIOS)]
            with self.subTest(scenario=scenario, index=index):
                observed = [item.rule for item in audit_call(make_call(index, scenario))]
                self.assertEqual(observed, [expected_rule] if expected_rule else [])

    def test_end_to_end_jsonl_workload(self):
        report = run(count=250, repeats=2, seed=37)
        self.assertEqual(report["calls"], 250)
        self.assertEqual(report["expected_by_rule"], report["actual_by_rule"])
        self.assertLessEqual(report["findings_retained"], 100)


if __name__ == "__main__":
    unittest.main()
