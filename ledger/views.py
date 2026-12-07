from collections import defaultdict
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from rentals.models import RentalBooking

from .forms import WalletTopupForm
from .models import LedgerEntry, LedgerTransaction
from .services import (
    DuplicateTransactionError,
    get_or_create_student_wallet,
    topup_student_wallet,
    verify_ledger_integrity,
)


@login_required
def wallet_dashboard_view(request):
    wallet = get_or_create_student_wallet(request.user)
    entries = (
        LedgerEntry.objects.filter(wallet=wallet)
        .select_related("transaction", "transaction__booking", "transaction__booking__item")
        .order_by("-created_at", "-id")[:50]
    )

    active_locked = RentalBooking.objects.filter(
        renter=request.user,
        status__in=RentalBooking.ACTIVE_HOLD_STATUSES,
    ).aggregate(total=Sum("deposit_amount"))["total"] or Decimal("0.00")

    monthly_buckets: dict[str, dict[str, float]] = defaultdict(
        lambda: {"CREDIT": 0.0, "DEBIT": 0.0}
    )
    for entry in entries:
        month_label = entry.created_at.strftime("%b %Y")
        monthly_buckets[month_label][entry.entry_type] += float(entry.amount)

    ordered_months = list(reversed(list(monthly_buckets.keys())))[-6:]
    chart_payload = {
        "labels": ordered_months,
        "credits": [monthly_buckets[m]["CREDIT"] for m in ordered_months],
        "debits": [monthly_buckets[m]["DEBIT"] for m in ordered_months],
    }

    return render(
        request,
        "ledger/wallet.html",
        {
            "wallet": wallet,
            "entries": entries,
            "active_locked": active_locked,
            "topup_form": WalletTopupForm(),
            "chart_payload": chart_payload,
        },
    )


@login_required
@require_POST
def wallet_topup_view(request):
    form = WalletTopupForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Top-up amount must be between ₹50 and ₹25,000.")
        return redirect("ledger:wallet")

    try:
        topup_student_wallet(
            user=request.user,
            amount=form.cleaned_data["amount"],
            idempotency_key=form.cleaned_data["idempotency_key"],
            note=form.cleaned_data.get("note") or "Campus UPI Top-up",
        )
        messages.success(
            request,
            f"₹{form.cleaned_data['amount']} added to your student wallet!",
        )
    except DuplicateTransactionError as exc:
        messages.warning(request, str(exc))
    return redirect("ledger:wallet")


def integrity_audit_view(request):
    report = verify_ledger_integrity()
    recent_transactions = (
        LedgerTransaction.objects.prefetch_related("entries__wallet")
        .order_by("-id")[:20]
    )
    return render(
        request,
        "ledger/integrity_audit.html",
        {
            "report": report,
            "recent_transactions": recent_transactions,
        },
    )
