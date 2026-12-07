import uuid
from decimal import Decimal

from django import forms


def _new_key() -> str:
    return uuid.uuid4().hex


class WalletTopupForm(forms.Form):
    amount = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("50.00"),
        max_value=Decimal("25000.00"),
        initial=Decimal("500.00"),
        widget=forms.NumberInput(
            attrs={"class": "form-control", "step": "50.00", "min": "50", "max": "25000"}
        ),
    )
    note = forms.CharField(
        max_length=120,
        required=False,
        initial="Campus UPI Top-up",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    idempotency_key = forms.CharField(
        max_length=80,
        initial=_new_key,
        widget=forms.HiddenInput(),
    )
