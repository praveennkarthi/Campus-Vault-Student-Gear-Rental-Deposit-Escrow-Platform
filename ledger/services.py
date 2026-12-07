import hashlib
from decimal import Decimal, ROUND_HALF_UP
from typing import Iterable

from django.db import transaction
from django.db.models import F, Sum

from .models import LedgerEntry, LedgerTransaction, Wallet

TWO_PLACES = Decimal("0.01")


class InsufficientBalanceError(Exception):
    """Raised when a debit would cause a student/escrow wallet balance to drop below zero."""


class DuplicateTransactionError(Exception):
    """Raised when an idempotency_key has already been processed."""


class LedgerInvariantError(Exception):
    """Raised when double-entry debits and credits do not balance."""


def quantize_amount(value: Decimal | str | int | float) -> Decimal:
    return Decimal(str(value)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def get_or_create_student_wallet(user) -> Wallet:
    wallet, _ = Wallet.objects.get_or_create(
        owner=user,
        defaults={
            "wallet_type": Wallet.WalletType.STUDENT,
            "label": f"{user.username} Wallet",
            "balance": Decimal("0.00"),
        },
    )
    return wallet


def get_or_create_system_wallet(wallet_type: str) -> Wallet:
    labels = {
        Wallet.WalletType.ESCROW_POOL: "CampusVault Escrow Pool",
        Wallet.WalletType.PLATFORM_FEE: "CampusVault Platform Fee",
        Wallet.WalletType.EXTERNAL_CLEARING: "External UPI Clearing",
    }
    if wallet_type not in labels:
        raise ValueError(f"Unsupported system wallet type: {wallet_type}")

    wallet, _ = Wallet.objects.get_or_create(
        system_key=wallet_type,
        defaults={
            "owner": None,
            "wallet_type": wallet_type,
            "label": labels[wallet_type],
            "balance": Decimal("0.00"),
        },
    )
    return wallet


def compute_tx_hash(
    *,
    prev_hash: str,
    idempotency_key: str,
    tx_type: str,
    booking_id: int | None,
    description: str,
    entries_canonical: list[tuple[int, str, str]],
) -> str:
    sorted_parts = sorted(entries_canonical, key=lambda row: (row[0], row[1], row[2]))
    entries_str = ";".join(f"{w_id}:{etype}:{amt}" for w_id, etype, amt in sorted_parts)
    payload = f"{prev_hash}|{idempotency_key}|{tx_type}|{booking_id or ''}|{description}|{entries_str}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def post_double_entry(
    *,
    tx_type: str,
    entries: Iterable[tuple[Wallet, str, Decimal]],
    idempotency_key: str,
    description: str,
    booking=None,
) -> LedgerTransaction:
    """
    Atomically validates and records a balanced double-entry ledger transaction.
    Locks involved wallets in deterministic primary-key order to prevent MySQL deadlocks.
    """
    normalized: list[tuple[int, str, Decimal]] = []
    total_debit = Decimal("0.00")
    total_credit = Decimal("0.00")

    for wallet, entry_type, raw_amount in entries:
        amount = quantize_amount(raw_amount)
        if amount <= Decimal("0.00"):
            raise LedgerInvariantError("Ledger entry amount must be strictly positive.")
        if entry_type == LedgerEntry.EntryType.DEBIT:
            total_debit += amount
        elif entry_type == LedgerEntry.EntryType.CREDIT:
            total_credit += amount
        else:
            raise LedgerInvariantError(f"Invalid entry type: {entry_type}")
        normalized.append((wallet.pk, entry_type, amount))

    if not normalized:
        raise LedgerInvariantError("Transaction must contain at least two ledger entries.")
    if total_debit != total_credit:
        raise LedgerInvariantError(
            f"Unbalanced transaction: DEBIT={total_debit} != CREDIT={total_credit}"
        )

    with transaction.atomic():
        if LedgerTransaction.objects.filter(idempotency_key=idempotency_key).exists():
            raise DuplicateTransactionError(
                f"Transaction with idempotency_key '{idempotency_key}' was already processed."
            )

        wallet_ids = sorted({w_id for w_id, _, _ in normalized})
        locked_wallets = {
            w.pk: w
            for w in Wallet.objects.select_for_update().filter(pk__in=wallet_ids).order_by("pk")
        }

        last_tx = LedgerTransaction.objects.select_for_update().order_by("-id").first()
        prev_hash = last_tx.tx_hash if last_tx else "0" * 64

        running_balances = {w_id: w.balance for w_id, w in locked_wallets.items()}
        entry_rows_to_create = []

        for w_id, entry_type, amount in normalized:
            wallet = locked_wallets[w_id]
            if entry_type == LedgerEntry.EntryType.DEBIT:
                new_balance = running_balances[w_id] - amount
            else:
                new_balance = running_balances[w_id] + amount

            if (
                wallet.wallet_type != Wallet.WalletType.EXTERNAL_CLEARING
                and new_balance < Decimal("0.00")
            ):
                raise InsufficientBalanceError(
                    f"Insufficient balance in {wallet.label}: available ₹{running_balances[w_id]}, required ₹{amount}."
                )

            running_balances[w_id] = new_balance
            entry_rows_to_create.append((wallet, entry_type, amount, new_balance))

        canonical = [(w_id, etype, f"{amt:.2f}") for w_id, etype, amt in normalized]
        tx_hash = compute_tx_hash(
            prev_hash=prev_hash,
            idempotency_key=idempotency_key,
            tx_type=tx_type,
            booking_id=booking.pk if booking else None,
            description=description,
            entries_canonical=canonical,
        )

        ledger_tx = LedgerTransaction.objects.create(
            idempotency_key=idempotency_key,
            tx_type=tx_type,
            booking=booking,
            description=description,
            prev_hash=prev_hash,
            tx_hash=tx_hash,
        )

        for wallet, entry_type, amount, balance_after in entry_rows_to_create:
            LedgerEntry.objects.create(
                transaction=ledger_tx,
                wallet=wallet,
                entry_type=entry_type,
                amount=amount,
                balance_after=balance_after,
            )

        for w_id, final_balance in running_balances.items():
            wallet = locked_wallets[w_id]
            wallet.balance = final_balance
            wallet.save(update_fields=["balance", "updated_at"])

        return ledger_tx


def topup_student_wallet(
    *,
    user,
    amount: Decimal,
    idempotency_key: str,
    note: str = "Campus UPI Wallet Top-up",
) -> LedgerTransaction:
    student_wallet = get_or_create_student_wallet(user)
    clearing_wallet = get_or_create_system_wallet(Wallet.WalletType.EXTERNAL_CLEARING)
    return post_double_entry(
        tx_type=LedgerTransaction.TxType.TOPUP,
        entries=[
            (clearing_wallet, LedgerEntry.EntryType.DEBIT, amount),
            (student_wallet, LedgerEntry.EntryType.CREDIT, amount),
        ],
        idempotency_key=idempotency_key,
        description=f"{note} for {user.username}",
    )


def verify_ledger_integrity() -> dict:
    """
    Runs end-to-end financial and cryptographic integrity checks across MySQL ledger tables:
    1. Total DEBIT == Total CREDIT across all LedgerEntry rows.
    2. Sum of all wallet balances == 0.00 (closed zero-sum accounting system).
    3. Escrow Pool wallet balance == sum of (rental_amount + deposit_amount) for HELD/ACTIVE/DISPUTED bookings.
    4. Sequential SHA-256 hash chain across all LedgerTransaction rows is intact.
    """
    from rentals.models import RentalBooking

    debit_agg = LedgerEntry.objects.filter(entry_type=LedgerEntry.EntryType.DEBIT).aggregate(
        total=Sum("amount")
    )
    credit_agg = LedgerEntry.objects.filter(entry_type=LedgerEntry.EntryType.CREDIT).aggregate(
        total=Sum("amount")
    )
    total_debits = debit_agg["total"] or Decimal("0.00")
    total_credits = credit_agg["total"] or Decimal("0.00")
    balanced = total_debits == total_credits

    wallet_sum_agg = Wallet.objects.aggregate(total=Sum("balance"))
    wallet_sum = wallet_sum_agg["total"] or Decimal("0.00")
    wallet_sum_zero = wallet_sum == Decimal("0.00")

    escrow_wallet = get_or_create_system_wallet(Wallet.WalletType.ESCROW_POOL)
    hold_agg = RentalBooking.objects.filter(
        status__in=RentalBooking.ACTIVE_HOLD_STATUSES
    ).aggregate(total=Sum(F("rental_amount") + F("deposit_amount")))
    active_bookings_hold = hold_agg["total"] or Decimal("0.00")
    escrow_matches = escrow_wallet.balance == active_bookings_hold

    txs = list(
        LedgerTransaction.objects.prefetch_related("entries").order_by("id")
    )
    expected_prev = "0" * 64
    broken_tx_ids: list[int] = []
    for tx in txs:
        canonical = [
            (entry.wallet_id, entry.entry_type, f"{entry.amount:.2f}")
            for entry in tx.entries.all()
        ]
        recomputed = compute_tx_hash(
            prev_hash=expected_prev,
            idempotency_key=tx.idempotency_key,
            tx_type=tx.tx_type,
            booking_id=tx.booking_id,
            description=tx.description,
            entries_canonical=canonical,
        )
        if tx.prev_hash != expected_prev or tx.tx_hash != recomputed:
            broken_tx_ids.append(tx.pk)
        expected_prev = tx.tx_hash

    hash_chain_valid = len(broken_tx_ids) == 0
    all_passed = balanced and wallet_sum_zero and escrow_matches and hash_chain_valid

    return {
        "total_debits": total_debits,
        "total_credits": total_credits,
        "balanced": balanced,
        "wallet_sum": wallet_sum,
        "wallet_sum_zero": wallet_sum_zero,
        "escrow_pool_balance": escrow_wallet.balance,
        "active_bookings_hold": active_bookings_hold,
        "escrow_matches": escrow_matches,
        "hash_chain_valid": hash_chain_valid,
        "hash_chain_checked_count": len(txs),
        "broken_tx_ids": broken_tx_ids,
        "all_passed": all_passed,
    }
