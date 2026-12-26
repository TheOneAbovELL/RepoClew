"""Talks to the payment provider."""

import os

import stripe

stripe.api_key = os.environ.get("STRIPE_API_KEY", "")


class PaymentFailed(Exception):
    """The card was declined."""


def charge_card(card_token: str, amount_cents: int) -> str:
    """Charge a card and return the payment reference."""
    try:
        charge = stripe.Charge.create(amount=amount_cents, currency="eur", source=card_token)
    except stripe.error.CardError as error:
        raise PaymentFailed(str(error))
    return charge.id
