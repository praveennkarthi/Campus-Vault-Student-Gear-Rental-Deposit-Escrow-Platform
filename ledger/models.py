from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q


class Wallet(models.Model):
    """
    Stores monetary balances for students and system escrow/fee accounts.
    Non-negative invariant is enforced both in services and via SQL CHECK constraint.
    """

    class WalletType(models.TextChoices):
        STUDENT = "STUDENT", "Student Wallet"
        ESCROW_POOL = "ESCROW_POOL", "Escrow Pool"
        PLATFORM_FEE = "PLATFORM_FEE", "Platform Fee"
        EXTERNAL_CLEARING = "EXTERNAL_CLEARING", "External Top-up Clearing"

    owner = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="wallet",
    )
    wallet_type = models.CharField(
        max_length=20,
        choices=WalletType.choices,
        default=WalletType.STUDENT,
    )
    # Populated only for singleton system wallets (NULL allowed multiple times in MySQL UNIQUE index)
    system_key = models.CharField(max_length=24, unique=True, null=True, blank=True)
    label = models.CharField(max_length=80)
    balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(wallet_type="EXTERNAL_CLEARING") | Q(balance__gte=Decimal("0.00")),
                name="wallet_non_negative_balance",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.label} (₹{self.balance})"


class LedgerTransaction(models.Model):
    """
    Immutable header for a balanced double-entry ledger transaction.
    Chained with SHA-256 hashes (prev_hash -> tx_hash) for tamper-evident auditing.
    """

    class TxType(models.TextChoices):
        TOPUP = "TOPUP", "Wallet Top-up"
        BOOKING_HOLD = "BOOKING_HOLD", "Escrow Booking Hold"
        RENTAL_RELEASE = "RENTAL_RELEASE", "Rental Payout & Deposit Release"
        CANCELLATION_REFUND = "CANCELLATION_REFUND", "Booking Cancellation Refund"
        DISPUTE_SETTLEMENT = "DISPUTE_SETTLEMENT", "Dispute Resolution Settlement"

    idempotency_key = models.CharField(max_length=80, unique=True)
    tx_type = models.CharField(max_length=32, choices=TxType.choices)
    booking = models.ForeignKey(
        "rentals.RentalBooking",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ledger_transactions",
    )
    description = models.CharField(max_length=255)
    prev_hash = models.CharField(max_length=64, default="0" * 64)
    tx_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["tx_type", "-created_at"], name="idx_tx_type_created"),
        ]

    def __str__(self) -> str:
        return f"TX#{self.pk} [{self.tx_type}] - {self.description}"


class LedgerEntry(models.Model):
    """Individual debit or credit leg belonging to a LedgerTransaction."""

    class EntryType(models.TextChoices):
        DEBIT = "DEBIT", "Debit"
        CREDIT = "CREDIT", "Credit"

    transaction = models.ForeignKey(
        LedgerTransaction,
        on_delete=models.PROTECT,
        related_name="entries",
    )
    wallet = models.ForeignKey(
        Wallet,
        on_delete=models.PROTECT,
        related_name="entries",
    )
    entry_type = models.CharField(max_length=10, choices=EntryType.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    balance_after = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["wallet", "-created_at"], name="idx_entry_wallet_created"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=Decimal("0.00")),
                name="ledger_entry_positive_amount",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.entry_type} ₹{self.amount} on {self.wallet.label}"
