import uuid
from decimal import Decimal

from django import forms


def _new_key() -> str:
    return uuid.uuid4().hex


class BookingCreateForm(forms.Form):
    start_date = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"})
    )
    end_date = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"})
    )
    idempotency_key = forms.CharField(
        max_length=80,
        initial=_new_key,
        widget=forms.HiddenInput(),
    )

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_date")
        end = cleaned.get("end_date")
        if start and end and end < start:
            raise forms.ValidationError("Return date cannot be earlier than pickup date.")
        return cleaned


class PickupConfirmForm(forms.Form):
    handover_otp = forms.CharField(
        max_length=6,
        min_length=6,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "6-digit Handover OTP",
                "maxlength": "6",
            }
        ),
    )
    condition_notes = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 2,
                "placeholder": "Optional condition note at pickup (e.g., cover + battery included)",
            }
        ),
    )


class ReturnConfirmForm(forms.Form):
    return_otp = forms.CharField(
        max_length=6,
        min_length=6,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "6-digit Return OTP",
                "maxlength": "6",
            }
        ),
    )
    damage_deduction = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.00"),
        initial=Decimal("0.00"),
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 2,
                "placeholder": "Optional return inspection notes",
            }
        ),
    )
    idempotency_key = forms.CharField(
        max_length=80,
        initial=_new_key,
        widget=forms.HiddenInput(),
    )


class DisputeRaiseForm(forms.Form):
    reason = forms.CharField(
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 3,
                "placeholder": "Describe the issue (e.g., item missing accessory, unreturned overdue)...",
            }
        )
    )


class DisputeResolveForm(forms.Form):
    renter_refund_percent = forms.IntegerField(
        min_value=0,
        max_value=100,
        initial=50,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": 0, "max": 100}),
    )
    resolution_notes = forms.CharField(
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 2,
                "placeholder": "Arbitrator ruling notes...",
            }
        )
    )
    idempotency_key = forms.CharField(
        max_length=80,
        initial=_new_key,
        widget=forms.HiddenInput(),
    )
