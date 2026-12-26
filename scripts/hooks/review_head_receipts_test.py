from __future__ import annotations

import hashlib
import unittest

from review_head_fallback import latest_final_receipt
from review_head_receipts import latest_summary, review_receipt_state
from review_head_types import ReviewAdmissionError, TRUSTED_BOT, TRUSTED_BOT_ID, TRUSTED_BOT_NODE_ID

HEAD = "a" * 40
BOT = {"login": TRUSTED_BOT, "type": "Bot", "id": TRUSTED_BOT_ID, "node_id": TRUSTED_BOT_NODE_ID}
AUTHOR = {"login": "owner", "type": "User", "id": 123}
PULL: dict[str, object] = {"user": AUTHOR, "body": "body"}
MARKER = (f'<!-- krr-review phase=final head={HEAD} '
          f'body-sha256={hashlib.sha256(b"body").hexdigest()} -->')


def summary(status: str = "completed", head: str = HEAD, unresolved: str = "false") -> str:
    return ('<!-- codex-review-state:v1 {"code_review":{"commit_sha":"' + head
            + '","has_unresolved_findings":' + unresolved + ',"status":"' + status + '"}} -->')


def comment(body: str, *, identity: dict[str, object] = BOT, identifier: int = 1,
            when: str = "2026-01-01T00:01:00Z") -> dict[str, object]:
    return {"user": identity, "body": body, "id": identifier, "created_at": when, "updated_at": when}


class ReviewReceiptTest(unittest.TestCase):
    def test_current_summary_and_bot_identity(self) -> None:
        accepted = latest_summary([comment(summary())], HEAD)
        self.assertIsNotNone(accepted)
        self.assertTrue(accepted and accepted[0])
        self.assertIsNone(latest_summary([comment(summary(head="b" * 40))], HEAD))
        self.assertIsNone(latest_summary([comment(summary(), identity={**BOT, "id": 1})], HEAD))
        self.assertIsNone(latest_summary([comment(summary(), identity={**BOT, "id": float(TRUSTED_BOT_ID)})], HEAD))
        unresolved = latest_summary([comment(summary(unresolved="true"))], HEAD)
        self.assertIsNotNone(unresolved)
        self.assertFalse(unresolved and unresolved[0])

    def test_latest_summary_replaces_prior_result(self) -> None:
        earlier = comment(summary(), identifier=1, when="2026-01-01T00:01:00Z")
        later = comment(summary(status="running"), identifier=2, when="2026-01-01T00:02:00Z")
        state = latest_summary([later, earlier], HEAD)
        self.assertIsNotNone(state)
        self.assertFalse(state and state[0])

    def test_rejects_duplicate_or_invalid_summary(self) -> None:
        with self.assertRaises(ReviewAdmissionError):
            review_receipt_state(summary() + summary())
        with self.assertRaises(ReviewAdmissionError):
            review_receipt_state(summary().replace('"status":"completed"', '"status":"completed","status":"failed"'))
        with self.assertRaises(ReviewAdmissionError):
            review_receipt_state(summary().replace('"status":"completed"', '"status":NaN'))
        with self.assertRaises(ReviewAdmissionError):
            latest_summary([comment(summary(), when="invalid")], HEAD)

    def test_final_receipts_require_owner_marker_and_exact_head(self) -> None:
        marker = comment(MARKER, identity=AUTHOR, identifier=3, when="2026-01-01T00:00:00Z")
        receipt = ('<!-- codex-review-receipt:v1 -->\n\nCodex Review: Didn\'t find any major issues.\n\n'
                   f'**Reviewed commit:** `{HEAD[:10]}`')
        bot = comment(receipt, identifier=4)
        self.assertIsNotNone(latest_final_receipt([marker, bot], [], PULL, HEAD))
        edited = {**marker, "updated_at": "2026-01-01T00:03:00Z"}
        self.assertIsNone(latest_final_receipt([edited, bot], [], PULL, HEAD))
        self.assertIsNone(latest_final_receipt([marker, {**bot, "user": {**BOT, "id": 1}}], [], PULL, HEAD))
        self.assertIsNone(latest_final_receipt([marker, {**bot, "body": receipt.replace(HEAD[:10], "b" * 10)}],
                                               [], PULL, HEAD))
        formal = {"user": BOT, "commit_id": HEAD, "state": "COMMENTED", "body": receipt,
                  "submitted_at": "2026-01-01T00:02:00Z"}
        self.assertIsNotNone(latest_final_receipt([marker], [formal], PULL, HEAD))
        finding = ('<!-- codex-review-receipt:v1 -->\n\n### Findings\n\n'
                   f'**Reviewed commit:** `{HEAD[:10]}`')
        self.assertIsNone(latest_final_receipt([marker], [{**formal, "body": finding}], PULL, HEAD))
        self.assertIsNone(latest_final_receipt([marker], [{**formal, "commit_id": "b" * 40}], PULL, HEAD))
        self.assertIsNone(latest_final_receipt([marker, bot], [], {**PULL, "body": "changed"}, HEAD))


if __name__ == "__main__":
    unittest.main()
