import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.auditor import audit_call, audit_file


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


if __name__ == "__main__":
    unittest.main()
