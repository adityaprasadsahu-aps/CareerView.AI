from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from fastapi import HTTPException

from app.core.config import settings
from app.services.billing_service import (
    has_google_login,
    is_admin_user_id,
    refund_usage,
    reserve_usage,
    serialize_usage,
)


class BillingAdminTests(TestCase):
    def test_only_configured_user_bypasses_usage_reservation(self):
        db = Mock()

        with patch.object(settings, "ADMIN_USER_ID", 17):
            self.assertTrue(is_admin_user_id(17))
            self.assertFalse(is_admin_user_id(18))

            reservation = reserve_usage(
                db,
                SimpleNamespace(id=17, auth_provider="local"),
                "interview",
            )
            self.assertEqual(reservation.source, "admin")
            db.query.assert_not_called()

            refund_usage(db, 17, reservation)

        db.rollback.assert_called_once()
        db.query.assert_not_called()


class BillingFreeUseEligibilityTests(TestCase):
    def test_only_google_linked_accounts_get_the_free_use(self):
        google_user = SimpleNamespace(id=1, auth_provider="google")
        local_user = SimpleNamespace(id=2, auth_provider="local")
        linked_user = SimpleNamespace(id=3, auth_provider="both")

        self.assertTrue(has_google_login(google_user))
        self.assertTrue(has_google_login(linked_user))
        self.assertFalse(has_google_login(local_user))

    def test_usage_summary_hides_free_use_from_local_accounts(self):
        account = SimpleNamespace(
            free_uses_used=0,
            interview_credits=0,
            resume_credits=0,
        )
        common = {
            "checkout_enabled": False,
        }

        google_usage = serialize_usage(
            account,
            user=SimpleNamespace(auth_provider="google"),
            **common,
        )
        local_usage = serialize_usage(
            account,
            user=SimpleNamespace(auth_provider="local"),
            **common,
        )

        self.assertEqual(google_usage["free_uses_remaining"], 1)
        self.assertEqual(local_usage["free_uses_remaining"], 0)

    def test_local_account_cannot_reserve_free_use(self):
        db = Mock()
        account = SimpleNamespace(
            free_uses_used=0,
            interview_credits=0,
            resume_credits=0,
        )
        local_user = SimpleNamespace(id=2, auth_provider="local")

        with patch(
            "app.services.billing_service.get_or_create_billing_account",
            return_value=account,
        ):
            with self.assertRaises(HTTPException) as raised:
                reserve_usage(db, local_user, "interview")

        self.assertEqual(raised.exception.status_code, 402)
        self.assertEqual(account.free_uses_used, 0)
        db.commit.assert_not_called()

    def test_google_account_can_reserve_free_use(self):
        db = Mock()
        account = SimpleNamespace(
            free_uses_used=0,
            interview_credits=0,
            resume_credits=0,
        )
        google_user = SimpleNamespace(id=1, auth_provider="google")

        with patch(
            "app.services.billing_service.get_or_create_billing_account",
            return_value=account,
        ):
            reservation = reserve_usage(db, google_user, "resume")

        self.assertEqual(reservation.source, "free")
        self.assertEqual(account.free_uses_used, 1)
        db.commit.assert_called_once()
