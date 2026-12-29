from dataclasses import dataclass
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.billing import BillingAccount
from app.models.user import User

FREE_USES = 1
INTERVIEW_CREDITS_PER_PURCHASE = 3
RESUME_CREDITS_PER_PURCHASE = 2
PRICE_INR = 40
PRICE_PAISE = PRICE_INR * 100

Feature = Literal["interview", "resume"]


@dataclass(frozen=True)
class UsageReservation:
    feature: Feature
    source: Literal["free", "paid", "admin"]


def is_admin_user_id(user_id: int) -> bool:
    return settings.ADMIN_USER_ID > 0 and user_id == settings.ADMIN_USER_ID


def has_google_login(user: User) -> bool:
    return user.auth_provider in {"google", "both"}


def get_or_create_billing_account(db: Session, user_id: int) -> BillingAccount:
    db.query(User).filter(User.id == user_id).with_for_update().one()
    account = (
        db.query(BillingAccount)
        .filter(BillingAccount.user_id == user_id)
        .with_for_update()
        .first()
    )
    if account is None:
        account = BillingAccount(user_id=user_id)
        db.add(account)
        db.flush()
    return account


def serialize_usage(
    account: BillingAccount,
    checkout_enabled: bool,
    user: User,
    is_admin: bool = False,
) -> dict:
    return {
        "free_uses_remaining": (
            max(0, FREE_USES - account.free_uses_used)
            if has_google_login(user)
            else 0
        ),
        "interview_credits": account.interview_credits,
        "resume_credits": account.resume_credits,
        "checkout_enabled": checkout_enabled,
        "is_admin": is_admin,
        "price_inr": PRICE_INR,
        "bundle": {
            "interviews": INTERVIEW_CREDITS_PER_PURCHASE,
            "resume_analyses": RESUME_CREDITS_PER_PURCHASE,
        },
    }


def reserve_usage(db: Session, user: User, feature: Feature) -> UsageReservation:
    if is_admin_user_id(user.id):
        return UsageReservation(feature=feature, source="admin")

    account = get_or_create_billing_account(db, user.id)
    if has_google_login(user) and account.free_uses_used < FREE_USES:
        account.free_uses_used += 1
        reservation = UsageReservation(feature=feature, source="free")
    elif feature == "interview" and account.interview_credits > 0:
        account.interview_credits -= 1
        reservation = UsageReservation(feature=feature, source="paid")
    elif feature == "resume" and account.resume_credits > 0:
        account.resume_credits -= 1
        reservation = UsageReservation(feature=feature, source="paid")
    else:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                "No free use is available. Purchase the ₹40 package "
                "for 3 interviews and 2 resume analyses to continue."
            ),
        )
    db.commit()
    return reservation


def refund_usage(db: Session, user_id: int, reservation: UsageReservation) -> None:
    db.rollback()
    if reservation.source == "admin":
        return

    account = get_or_create_billing_account(db, user_id)
    if reservation.source == "free":
        account.free_uses_used = max(0, account.free_uses_used - 1)
    elif reservation.feature == "interview":
        account.interview_credits += 1
    else:
        account.resume_credits += 1
    db.commit()
