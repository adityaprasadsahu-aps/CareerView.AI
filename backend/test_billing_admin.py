from unittest import TestCase
from unittest.mock import Mock, patch

from app.core.config import settings
from app.services.billing_service import (
    is_admin_user_id,
    refund_usage,
    reserve_usage,
)


class BillingAdminTests(TestCase):
    def test_only_configured_user_bypasses_usage_reservation(self):
        db = Mock()

        with patch.object(settings, "ADMIN_USER_ID", 17):
            self.assertTrue(is_admin_user_id(17))
            self.assertFalse(is_admin_user_id(18))

            reservation = reserve_usage(db, 17, "interview")
            self.assertEqual(reservation.source, "admin")
            db.query.assert_not_called()

            refund_usage(db, 17, reservation)

        db.rollback.assert_called_once()
        db.query.assert_not_called()
