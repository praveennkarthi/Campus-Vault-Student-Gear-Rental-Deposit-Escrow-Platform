import uuid
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from catalog.forms import ItemReviewForm
from catalog.models import Item, ItemReview
from ledger.services import DuplicateTransactionError, InsufficientBalanceError, quantize_amount

from .forms import (
    BookingCreateForm,
    DisputeRaiseForm,
    DisputeResolveForm,
    PickupConfirmForm,
    ReturnConfirmForm,
)
from .models import RentalBooking
from .services import (
    BookingConflictError,
    BookingError,
    InvalidTransitionError,
    PermissionDeniedError,
    cancel_booking,
    complete_return,
    confirm_pickup,
    create_rental_booking,
    raise_dispute,
    resolve_dispute,
)


@login_required
@require_POST
def create_booking_view(request, item_id: int):
    form = BookingCreateForm(request.POST)
    if not form.is_valid():
        for err in form.non_field_errors():
            messages.error(request, err)
        for field, errs in form.errors.items():
            if field != "__all__":
                messages.error(request, f"{field}: {', '.join(errs)}")
        return redirect("catalog:item_detail", pk=item_id)

    try:
        booking = create_rental_booking(
            item_id=item_id,
            renter=request.user,
            start_date=form.cleaned_data["start_date"],
            end_date=form.cleaned_data["end_date"],
            idempotency_key=form.cleaned_data["idempotency_key"],
        )
        messages.success(
            request,
            f"Booking #{booking.pk} confirmed! ₹{booking.total_paid} is safely held in Escrow.",
        )
        return redirect("rentals:booking_detail", pk=booking.pk)
    except (
        BookingConflictError,
        BookingError,
        InsufficientBalanceError,
        DuplicateTransactionError,
    ) as exc:
        messages.error(request, str(exc))
        return redirect("catalog:item_detail", pk=item_id)


@login_required
def my_rentals_view(request):
    borrowed = (
        RentalBooking.objects.filter(renter=request.user)
        .select_related("item", "item__owner")
        .order_by("-created_at")
    )
    lent = (
        RentalBooking.objects.filter(item__owner=request.user)
        .select_related("item", "renter")
        .order_by("-created_at")
    )
    return render(
        request,
        "rentals/my_rentals.html",
        {"borrowed": borrowed, "lent": lent},
    )


@login_required
def booking_detail_view(request, pk: int):
    booking = get_object_or_404(
        RentalBooking.objects.select_related("item", "item__owner", "renter"),
        pk=pk,
    )
    is_renter = booking.renter_id == request.user.id
    is_owner = booking.item.owner_id == request.user.id
    if not (is_renter or is_owner or request.user.is_staff):
        messages.error(request, "You do not have permission to view this booking.")
        return redirect("rentals:my_rentals")

    today = timezone.localdate()
    overdue_days = (
        max(0, (today - booking.end_date).days)
        if booking.status == RentalBooking.Status.ACTIVE
        else 0
    )
    estimated_late_fee = quantize_amount(
        Decimal(overdue_days) * booking.daily_rate_snapshot * Decimal("1.50")
    )
    has_review = hasattr(booking, "review")

    context = {
        "booking": booking,
        "is_renter": is_renter,
        "is_owner": is_owner,
        "overdue_days": overdue_days,
        "estimated_late_fee": min(booking.deposit_amount, estimated_late_fee),
        "pickup_form": PickupConfirmForm(),
        "return_form": ReturnConfirmForm(),
        "dispute_form": DisputeRaiseForm(),
        "review_form": ItemReviewForm() if (is_renter and not has_review) else None,
        "has_review": has_review,
        "cancel_idempotency_key": uuid.uuid4().hex,
        "condition_logs": booking.condition_logs.select_related("logged_by").all(),
        "ledger_txs": booking.ledger_transactions.prefetch_related("entries__wallet").all(),
    }
    return render(request, "rentals/booking_detail.html", context)


@login_required
@require_POST
def confirm_pickup_view(request, pk: int):
    form = PickupConfirmForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please enter the valid 6-digit handover OTP.")
        return redirect("rentals:booking_detail", pk=pk)

    try:
        confirm_pickup(
            booking_id=pk,
            owner=request.user,
            handover_otp=form.cleaned_data["handover_otp"],
            condition_notes=form.cleaned_data.get("condition_notes", ""),
        )
        messages.success(request, "Handover OTP verified! Rental is now ACTIVE.")
    except (BookingError, InvalidTransitionError, PermissionDeniedError) as exc:
        messages.error(request, str(exc))
    return redirect("rentals:booking_detail", pk=pk)


@login_required
@require_POST
def complete_return_view(request, pk: int):
    form = ReturnConfirmForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please provide a valid 6-digit return OTP and damage amount.")
        return redirect("rentals:booking_detail", pk=pk)

    try:
        booking = complete_return(
            booking_id=pk,
            owner=request.user,
            return_otp=form.cleaned_data["return_otp"],
            idempotency_key=form.cleaned_data["idempotency_key"],
            damage_deduction=form.cleaned_data["damage_deduction"],
            notes=form.cleaned_data.get("notes", ""),
        )
        messages.success(
            request,
            f"Return settled! Deposit refunded: ₹{booking.refunded_deposit_amount}.",
        )
    except (
        BookingError,
        InvalidTransitionError,
        PermissionDeniedError,
        DuplicateTransactionError,
    ) as exc:
        messages.error(request, str(exc))
    return redirect("rentals:booking_detail", pk=pk)


@login_required
@require_POST
def cancel_booking_view(request, pk: int):
    key = request.POST.get("idempotency_key") or uuid.uuid4().hex
    try:
        cancel_booking(booking_id=pk, actor=request.user, idempotency_key=key)
        messages.info(request, "Booking cancelled and full escrow amount refunded.")
    except (
        InvalidTransitionError,
        PermissionDeniedError,
        DuplicateTransactionError,
    ) as exc:
        messages.error(request, str(exc))
    return redirect("rentals:booking_detail", pk=pk)


@login_required
@require_POST
def raise_dispute_view(request, pk: int):
    form = DisputeRaiseForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please describe the reason for raising a dispute.")
        return redirect("rentals:booking_detail", pk=pk)

    try:
        raise_dispute(
            booking_id=pk,
            actor=request.user,
            reason=form.cleaned_data["reason"],
        )
        messages.warning(
            request,
            "Dispute raised. Escrow funds are frozen until reviewed by a campus arbitrator.",
        )
    except (BookingError, InvalidTransitionError, PermissionDeniedError) as exc:
        messages.error(request, str(exc))
    return redirect("rentals:booking_detail", pk=pk)


@login_required
@require_POST
def submit_review_view(request, pk: int):
    booking = get_object_or_404(RentalBooking, pk=pk, renter=request.user)
    if booking.status not in {
        RentalBooking.Status.RETURNED,
        RentalBooking.Status.RESOLVED,
    }:
        messages.error(request, "You can review an item only after returning it.")
        return redirect("rentals:booking_detail", pk=pk)
    if hasattr(booking, "review"):
        messages.info(request, "You already reviewed this rental.")
        return redirect("rentals:booking_detail", pk=pk)

    form = ItemReviewForm(request.POST)
    if form.is_valid():
        ItemReview.objects.create(
            booking=booking,
            item=booking.item,
            reviewer=request.user,
            rating=form.cleaned_data["rating"],
            comment=form.cleaned_data["comment"],
        )
        messages.success(request, "Thank you for reviewing this gear!")
    else:
        messages.error(request, "Please select a rating between 1 and 5.")
    return redirect("rentals:booking_detail", pk=pk)


@login_required
def booking_receipt_view(request, pk: int):
    booking = get_object_or_404(
        RentalBooking.objects.select_related("item", "item__owner", "renter"),
        pk=pk,
    )
    if (
        request.user.id not in {booking.renter_id, booking.item.owner_id}
        and not request.user.is_staff
    ):
        messages.error(request, "Permission denied.")
        return redirect("rentals:my_rentals")

    txs = booking.ledger_transactions.prefetch_related("entries__wallet").order_by("id")
    return render(
        request,
        "rentals/booking_receipt.html",
        {"booking": booking, "transactions": txs},
    )


@staff_member_required
def dispute_console_view(request):
    disputed = (
        RentalBooking.objects.filter(status=RentalBooking.Status.DISPUTED)
        .select_related("item", "item__owner", "renter")
        .prefetch_related("condition_logs__logged_by")
        .order_by("created_at")
    )
    resolved = (
        RentalBooking.objects.filter(status=RentalBooking.Status.RESOLVED)
        .select_related("item", "item__owner", "renter")
        .order_by("-created_at")[:15]
    )
    return render(
        request,
        "rentals/dispute_console.html",
        {
            "disputed_bookings": disputed,
            "resolved_bookings": resolved,
            "resolve_form": DisputeResolveForm(),
        },
    )


@staff_member_required
@require_POST
def resolve_dispute_view(request, pk: int):
    form = DisputeResolveForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please enter a valid split percentage (0-100) and notes.")
        return redirect("rentals:dispute_console")

    try:
        resolve_dispute(
            booking_id=pk,
            arbitrator=request.user,
            renter_refund_percent=form.cleaned_data["renter_refund_percent"],
            resolution_notes=form.cleaned_data["resolution_notes"],
            idempotency_key=form.cleaned_data["idempotency_key"],
        )
        messages.success(request, f"Dispute on Booking #{pk} resolved and settled.")
    except (
        BookingError,
        InvalidTransitionError,
        PermissionDeniedError,
        DuplicateTransactionError,
    ) as exc:
        messages.error(request, str(exc))
    return redirect("rentals:dispute_console")


@require_GET
def check_availability_api(request, item_id: int):
    item = get_object_or_404(Item, pk=item_id)
    start_raw = request.GET.get("start", "")
    end_raw = request.GET.get("end", "")
    try:
        start_date = date.fromisoformat(start_raw)
        end_date = date.fromisoformat(end_raw)
    except ValueError:
        return JsonResponse({"valid": False, "error": "Invalid date format."}, status=400)

    if end_date < start_date:
        return JsonResponse(
            {"valid": False, "error": "Return date cannot precede pickup date."}
        )

    days = (end_date - start_date).days + 1
    if days > 60:
        return JsonResponse(
            {"valid": False, "error": "Maximum rental duration is 60 days."}
        )

    conflict = RentalBooking.objects.filter(
        item=item,
        status__in=RentalBooking.ACTIVE_HOLD_STATUSES,
        start_date__lte=end_date,
        end_date__gte=start_date,
    ).exists()

    rental_amount = quantize_amount(item.daily_rate * days)
    deposit_amount = quantize_amount(item.security_deposit)
    fee_rate = Decimal(str(getattr(settings, "PLATFORM_FEE_RATE", "0.05")))
    platform_fee = quantize_amount(rental_amount * fee_rate)
    total_hold = rental_amount + deposit_amount

    return JsonResponse(
        {
            "valid": True,
            "available": not conflict,
            "days": days,
            "rental_amount": f"{rental_amount:.2f}",
            "deposit_amount": f"{deposit_amount:.2f}",
            "platform_fee": f"{platform_fee:.2f}",
            "total_hold": f"{total_hold:.2f}",
        }
    )
