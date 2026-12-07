import secrets
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from catalog.models import Item
from ledger.models import LedgerEntry, LedgerTransaction, Wallet
from ledger.services import (
    get_or_create_student_wallet,
    get_or_create_system_wallet,
    post_double_entry,
    quantize_amount,
)

from .models import ConditionLog, RentalBooking


class BookingError(Exception):
    """Base domain error for rental lifecycle operations."""


class BookingConflictError(BookingError):
    """Raised when requested dates overlap with an existing active or held booking."""


class InvalidTransitionError(BookingError):
    """Raised when an operation is invalid for the booking's current status."""


class PermissionDeniedError(BookingError):
    """Raised when a user attempts an action outside their role on the booking."""


def _generate_otp() -> str:
    return f"{secrets.randbelow(900000) + 100000}"


def create_rental_booking(
    *,
    item_id: int,
    renter,
    start_date: date,
    end_date: date,
    idempotency_key: str,
) -> RentalBooking:
    """
    Creates a date-locked RentalBooking and atomically moves (rental + deposit)
    from the renter's wallet into the CampusVault Escrow Pool.
    """
    if end_date < start_date:
        raise BookingError("Return date cannot be earlier than pickup date.")

    days = (end_date - start_date).days + 1
    if days > 60:
        raise BookingError("Maximum campus rental duration is 60 days per booking.")

    with transaction.atomic():
        item = Item.objects.select_for_update().get(pk=item_id)
        if not item.is_active:
            raise BookingError("This item is currently unlisted by the owner.")
        if item.owner_id == renter.id:
            raise BookingError("You cannot rent your own listed item.")

        has_overlap = (
            RentalBooking.objects.select_for_update()
            .filter(
                item=item,
                status__in=RentalBooking.ACTIVE_HOLD_STATUSES,
                start_date__lte=end_date,
                end_date__gte=start_date,
            )
            .exists()
        )
        if has_overlap:
            raise BookingConflictError(
                "Selected dates overlap with an existing booking for this item."
            )

        rental_amount = quantize_amount(item.daily_rate * days)
        deposit_amount = quantize_amount(item.security_deposit)
        fee_rate = Decimal(str(getattr(settings, "PLATFORM_FEE_RATE", "0.05")))
        platform_fee = quantize_amount(rental_amount * fee_rate)
        total_hold = rental_amount + deposit_amount

        booking = RentalBooking.objects.create(
            item=item,
            renter=renter,
            start_date=start_date,
            end_date=end_date,
            daily_rate_snapshot=item.daily_rate,
            rental_amount=rental_amount,
            deposit_amount=deposit_amount,
            platform_fee=platform_fee,
            status=RentalBooking.Status.HELD,
            handover_otp=_generate_otp(),
            return_otp=_generate_otp(),
        )

        renter_wallet = get_or_create_student_wallet(renter)
        escrow_wallet = get_or_create_system_wallet(Wallet.WalletType.ESCROW_POOL)

        post_double_entry(
            tx_type=LedgerTransaction.TxType.BOOKING_HOLD,
            entries=[
                (renter_wallet, LedgerEntry.EntryType.DEBIT, total_hold),
                (escrow_wallet, LedgerEntry.EntryType.CREDIT, total_hold),
            ],
            idempotency_key=idempotency_key,
            description=f"Escrow hold for {item.title} ({days}d rent + deposit)",
            booking=booking,
        )

        return booking


def confirm_pickup(
    *,
    booking_id: int,
    owner,
    handover_otp: str,
    condition_notes: str = "",
) -> RentalBooking:
    """Owner verifies the renter's handover OTP to transition booking HELD -> ACTIVE."""
    with transaction.atomic():
        booking = RentalBooking.objects.select_for_update().select_related("item").get(
            pk=booking_id
        )
        if booking.item.owner_id != owner.id:
            raise PermissionDeniedError("Only the item owner can confirm handover.")
        if booking.status != RentalBooking.Status.HELD:
            raise InvalidTransitionError("Booking must be in HELD state for pickup handover.")
        if booking.handover_otp != handover_otp.strip():
            raise BookingError("Invalid handover OTP. Ask the renter for their 6-digit code.")

        booking.status = RentalBooking.Status.ACTIVE
        booking.picked_up_at = timezone.now()
        booking.save(update_fields=["status", "picked_up_at"])

        ConditionLog.objects.create(
            booking=booking,
            logged_by=owner,
            stage=ConditionLog.Stage.PICKUP,
            notes=condition_notes.strip() or "Handed over in listed condition.",
        )
        return booking


def complete_return(
    *,
    booking_id: int,
    owner,
    return_otp: str,
    idempotency_key: str,
    damage_deduction: Decimal | str = Decimal("0.00"),
    notes: str = "",
    return_date: date | None = None,
) -> RentalBooking:
    """
    Owner verifies return OTP, calculates any overdue late fee (1.5x daily rate/day)
    and optional damage deduction (capped at deposit), and settles escrow atomically.
    """
    parsed_damage = quantize_amount(damage_deduction)
    if parsed_damage < Decimal("0.00"):
        raise BookingError("Damage deduction cannot be negative.")

    with transaction.atomic():
        booking = (
            RentalBooking.objects.select_for_update()
            .select_related("item", "item__owner", "renter")
            .get(pk=booking_id)
        )
        if booking.item.owner_id != owner.id:
            raise PermissionDeniedError("Only the item owner can confirm item return.")
        if booking.status != RentalBooking.Status.ACTIVE:
            raise InvalidTransitionError("Only ACTIVE bookings can be marked as returned.")
        if booking.return_otp != return_otp.strip():
            raise BookingError("Invalid return OTP. Ask the renter for their 6-digit return code.")

        actual_date = return_date or timezone.localdate()
        overdue_days = max(0, (actual_date - booking.end_date).days)
        raw_late_fee = quantize_amount(
            Decimal(overdue_days) * booking.daily_rate_snapshot * Decimal("1.50")
        )

        applied_late_fee = min(booking.deposit_amount, raw_late_fee)
        remaining_deposit = booking.deposit_amount - applied_late_fee
        applied_damage = min(remaining_deposit, parsed_damage)
        renter_refund = booking.deposit_amount - applied_late_fee - applied_damage

        owner_payout = (
            (booking.rental_amount - booking.platform_fee)
            + applied_late_fee
            + applied_damage
        )
        fee_payout = booking.platform_fee
        total_release = booking.rental_amount + booking.deposit_amount

        escrow_wallet = get_or_create_system_wallet(Wallet.WalletType.ESCROW_POOL)
        owner_wallet = get_or_create_student_wallet(booking.item.owner)
        renter_wallet = get_or_create_student_wallet(booking.renter)
        fee_wallet = get_or_create_system_wallet(Wallet.WalletType.PLATFORM_FEE)

        entries: list[tuple[Wallet, str, Decimal]] = [
            (escrow_wallet, LedgerEntry.EntryType.DEBIT, total_release),
        ]
        if owner_payout > Decimal("0.00"):
            entries.append((owner_wallet, LedgerEntry.EntryType.CREDIT, owner_payout))
        if fee_payout > Decimal("0.00"):
            entries.append((fee_wallet, LedgerEntry.EntryType.CREDIT, fee_payout))
        if renter_refund > Decimal("0.00"):
            entries.append((renter_wallet, LedgerEntry.EntryType.CREDIT, renter_refund))

        post_double_entry(
            tx_type=LedgerTransaction.TxType.RENTAL_RELEASE,
            entries=entries,
            idempotency_key=idempotency_key,
            description=(
                f"Return settlement for Booking #{booking.pk} "
                f"(late=₹{applied_late_fee}, damage=₹{applied_damage})"
            ),
            booking=booking,
        )

        booking.late_fee = applied_late_fee
        booking.damage_deduction = applied_damage
        booking.status = RentalBooking.Status.RETURNED
        booking.returned_at = timezone.now()
        booking.save(
            update_fields=["late_fee", "damage_deduction", "status", "returned_at"]
        )

        ConditionLog.objects.create(
            booking=booking,
            logged_by=owner,
            stage=ConditionLog.Stage.RETURN,
            notes=notes.strip()
            or f"Returned on {actual_date}. Overdue days: {overdue_days}.",
        )
        return booking


def cancel_booking(*, booking_id: int, actor, idempotency_key: str) -> RentalBooking:
    """Cancels a HELD booking prior to pickup and refunds 100% of escrow to the renter."""
    with transaction.atomic():
        booking = (
            RentalBooking.objects.select_for_update()
            .select_related("item", "renter")
            .get(pk=booking_id)
        )
        if actor.id not in {booking.renter_id, booking.item.owner_id}:
            raise PermissionDeniedError("You are not a participant in this booking.")
        if booking.status != RentalBooking.Status.HELD:
            raise InvalidTransitionError("Only bookings awaiting pickup (HELD) can be cancelled.")

        total_refund = booking.rental_amount + booking.deposit_amount
        escrow_wallet = get_or_create_system_wallet(Wallet.WalletType.ESCROW_POOL)
        renter_wallet = get_or_create_student_wallet(booking.renter)

        post_double_entry(
            tx_type=LedgerTransaction.TxType.CANCELLATION_REFUND,
            entries=[
                (escrow_wallet, LedgerEntry.EntryType.DEBIT, total_refund),
                (renter_wallet, LedgerEntry.EntryType.CREDIT, total_refund),
            ],
            idempotency_key=idempotency_key,
            description=f"Full cancellation refund for Booking #{booking.pk}",
            booking=booking,
        )

        booking.status = RentalBooking.Status.CANCELLED
        booking.save(update_fields=["status"])
        return booking


def raise_dispute(*, booking_id: int, actor, reason: str) -> RentalBooking:
    """Freezes HELD or ACTIVE escrow funds for arbitrator review."""
    cleaned_reason = reason.strip()
    if not cleaned_reason:
        raise BookingError("Please provide a clear reason to raise a dispute.")

    with transaction.atomic():
        booking = (
            RentalBooking.objects.select_for_update()
            .select_related("item")
            .get(pk=booking_id)
        )
        if actor.id not in {booking.renter_id, booking.item.owner_id}:
            raise PermissionDeniedError("Only the renter or owner can raise a dispute.")
        if booking.status not in {
            RentalBooking.Status.HELD,
            RentalBooking.Status.ACTIVE,
        }:
            raise InvalidTransitionError("Disputes can only be raised on HELD or ACTIVE rentals.")

        booking.status = RentalBooking.Status.DISPUTED
        booking.dispute_reason = cleaned_reason
        booking.save(update_fields=["status", "dispute_reason"])

        ConditionLog.objects.create(
            booking=booking,
            logged_by=actor,
            stage=ConditionLog.Stage.DISPUTE,
            notes=cleaned_reason,
        )
        return booking


def resolve_dispute(
    *,
    booking_id: int,
    arbitrator,
    renter_refund_percent: int,
    resolution_notes: str,
    idempotency_key: str,
) -> RentalBooking:
    """Arbitrator splits frozen escrow funds between renter and owner."""
    if not arbitrator.is_staff:
        raise PermissionDeniedError("Only campus staff/arbitrators can resolve disputes.")
    if not (0 <= renter_refund_percent <= 100):
        raise BookingError("Refund percentage must be between 0 and 100.")

    with transaction.atomic():
        booking = (
            RentalBooking.objects.select_for_update()
            .select_related("item", "item__owner", "renter")
            .get(pk=booking_id)
        )
        if booking.status != RentalBooking.Status.DISPUTED:
            raise InvalidTransitionError("Only DISPUTED bookings can be resolved.")

        total_held = booking.rental_amount + booking.deposit_amount
        renter_share = quantize_amount(
            total_held * Decimal(renter_refund_percent) / Decimal("100")
        )
        owner_share = total_held - renter_share

        escrow_wallet = get_or_create_system_wallet(Wallet.WalletType.ESCROW_POOL)
        renter_wallet = get_or_create_student_wallet(booking.renter)
        owner_wallet = get_or_create_student_wallet(booking.item.owner)

        entries: list[tuple[Wallet, str, Decimal]] = [
            (escrow_wallet, LedgerEntry.EntryType.DEBIT, total_held),
        ]
        if renter_share > Decimal("0.00"):
            entries.append((renter_wallet, LedgerEntry.EntryType.CREDIT, renter_share))
        if owner_share > Decimal("0.00"):
            entries.append((owner_wallet, LedgerEntry.EntryType.CREDIT, owner_share))

        post_double_entry(
            tx_type=LedgerTransaction.TxType.DISPUTE_SETTLEMENT,
            entries=entries,
            idempotency_key=idempotency_key,
            description=(
                f"Dispute settlement for Booking #{booking.pk} "
                f"(renter={renter_refund_percent}%, owner={100 - renter_refund_percent}%)"
            ),
            booking=booking,
        )

        booking.status = RentalBooking.Status.RESOLVED
        booking.resolution_notes = (
            resolution_notes.strip()
            or f"Settled by {arbitrator.username}: {renter_refund_percent}% refunded to renter."
        )
        booking.save(update_fields=["status", "resolution_notes"])
        return booking
