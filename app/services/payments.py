from typing import Protocol

from fastapi import HTTPException


class PaymentGateway(Protocol):
    """Provider boundary for a future approved payment integration."""

    def initialize_payment(
        self,
        *,
        reference: str,
        amount_kobo: int,
        email: str,
    ) -> dict:
        ...

    def verify_payment(self, *, reference: str) -> dict:
        ...

    def verify_webhook(
        self,
        *,
        payload: bytes,
        signature: str | None,
    ) -> bool:
        ...


class UnconfiguredPaymentGateway:
    """Fail closed until a gateway and payment lifecycle are explicitly approved."""

    def initialize_payment(
        self,
        *,
        reference: str,
        amount_kobo: int,
        email: str,
    ) -> dict:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "PAYMENT_PROVIDER_UNCONFIGURED",
                "message": (
                    "Payments are not available yet. "
                    "No transaction was created."
                ),
            },
        )

    def verify_payment(self, *, reference: str) -> dict:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "PAYMENT_PROVIDER_UNCONFIGURED",
                "message": (
                    "Payment verification is unavailable until "
                    "a provider is configured."
                ),
            },
        )

    def verify_webhook(
        self,
        *,
        payload: bytes,
        signature: str | None,
    ) -> bool:
        return False
