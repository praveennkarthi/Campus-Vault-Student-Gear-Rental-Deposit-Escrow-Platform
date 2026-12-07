from decimal import Decimal

from django import forms

from .models import Item, ItemReview


class ItemForm(forms.ModelForm):
    class Meta:
        model = Item
        fields = (
            "title",
            "category",
            "department",
            "condition_grade",
            "daily_rate",
            "security_deposit",
            "pickup_location",
            "description",
            "is_active",
        )
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def clean_daily_rate(self) -> Decimal:
        rate = self.cleaned_data["daily_rate"]
        if rate <= Decimal("0.00"):
            raise forms.ValidationError("Daily rate must be greater than ₹0.")
        return rate

    def clean_security_deposit(self) -> Decimal:
        deposit = self.cleaned_data["security_deposit"]
        if deposit < Decimal("0.00"):
            raise forms.ValidationError("Security deposit cannot be negative.")
        return deposit


class ItemReviewForm(forms.ModelForm):
    class Meta:
        model = ItemReview
        fields = ("rating", "comment")
        widgets = {
            "rating": forms.Select(
                choices=[(i, f"{i} ★") for i in range(5, 0, -1)]
            ),
            "comment": forms.Textarea(
                attrs={"rows": 2, "placeholder": "Share how the gear worked for you..."}
            ),
        }
