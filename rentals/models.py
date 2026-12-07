from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class RentalBooking(models.Model):
    """
    Represents a date-locked campus gear rental backed by escrow deposit hold.
    """

    class Status(models.TextChoices):
        HELD = "HELD", "Deposit Held (Awaiting Pickup)"
        ACTIVE = "ACTIVE", "Picked Up (In Use)"
        RETURNED = "RETURNED", "Returned & Settled"
        CANCELLED = "CANCELLED", "Cancelled & Refunded"
        DISPUTED = "DISPUTED", "Disputed (Escrow Frozen)"
        RESOLVED = "RESOLVED", "Dispute Resolved"

    ACTIVE_HOLD_STATUSES = (Status.HELD, Status.ACTIVE, Status.DISPUTED)

    item = models.ForeignKey(
        "catalog.Item",
        on_delete=models.PROTECT,
        related_name="bookings",
    )
    renter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="bookings",
    )
    start_date = models.DateField()
    end_date = models.DateField()
    daily_rate_snapshot = models.DecimalField(max_digits=10, decimal_places=2)
    rental_amount = models.DecimalField(max_digits=12, decimal_places=2)
    deposit_amount = models.DecimalField(max_digits=12, decimal_places=2)
    platform_fee = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    late_fee = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    damage_deduction = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.HELD,
    )
    handover_otp = models.CharField(max_length=6)
    return_otp = models.CharField(max_length=6)
    picked_up_at = models.DateTimeField(null=True, blank=True)
    returned_at = models.DateTimeField(null=True, blank=True)
    dispute_reason = models.TextField(blank=True)
    resolution_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["item", "status", "start_date", "end_date"],
                name="idx_booking_item_dates",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__gte=F("start_date")),
                name="booking_valid_date_range",
            ),
        ]

    def __str__(self) -> str:
        return f"Booking #{self.pk}: {self.item.title} ({self.start_date} to {self.end_date})"

    @property
    def rental_days(self) -> int:
        return (self.end_date - self.start_date).days + 1

    @property
    def total_paid(self) -> Decimal:
        return self.rental_amount + self.deposit_amount

    @property
    def escrow_held_amount(self) -> Decimal:
        if self.status in self.ACTIVE_HOLD_STATUSES:
            return self.rental_amount + self.deposit_amount
        return Decimal("0.00")

    @property
    def refunded_deposit_amount(self) -> Decimal:
        refund = self.deposit_amount - self.late_fee - self.damage_deduction
        return max(Decimal("0.00"), refund)


class ConditionLog(models.Model):
    """Audit trail of item condition notes captured at pickup, return, or dispute."""

    class Stage(models.TextChoices):
        PICKUP = "PICKUP", "Pickup Handover"
        RETURN = "RETURN", "Return Inspection"
        DISPUTE = "DISPUTE", "Dispute Evidence"

    booking = models.ForeignKey(
        RentalBooking,
        on_delete=models.CASCADE,
        related_name="condition_logs",
    )
    logged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
    )
    stage = models.CharField(max_length=16, choices=Stage.choices)
    notes = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return f"{self.stage} log for Booking #{self.booking_id}"
