from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import StudentProfile
from catalog.models import Item
from ledger.models import LedgerTransaction
from ledger.services import (
    DuplicateTransactionError,
    InsufficientBalanceError,
    get_or_create_student_wallet,
    get_or_create_system_wallet,
    topup_student_wallet,
    verify_ledger_integrity,
)
from rentals.models import RentalBooking
from rentals.services import (
    BookingConflictError,
    cancel_booking,
    complete_return,
    confirm_pickup,
    create_rental_booking,
    raise_dispute,
    resolve_dispute,
)

User = get_user_model()


class CampusVaultEscrowTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="owner_stu", password="Password@123", email="owner@campus.edu"
        )
        self.renter = User.objects.create_user(
            username="renter_stu", password="Password@123", email="renter@campus.edu"
        )
        self.other = User.objects.create_user(
            username="other_stu", password="Password@123", email="other@campus.edu"
        )
        self.arbitrator = User.objects.create_user(
            username="staff_arb",
            password="Password@123",
            email="arb@campus.edu",
            is_staff=True,
        )

        for idx, u in enumerate([self.owner, self.renter, self.other, self.arbitrator], start=1):
            StudentProfile.objects.create(user=u, college_id=f"24MCA00{idx}")
            get_or_create_student_wallet(u)

        topup_student_wallet(
            user=self.renter,
            amount=Decimal("2000.00"),
            idempotency_key="test-topup-renter",
        )
        topup_student_wallet(
            user=self.other,
            amount=Decimal("2000.00"),
            idempotency_key="test-topup-other",
        )

        self.item = Item.objects.create(
            owner=self.owner,
            title="Casio fx-991EX Scientific Calculator",
            category=Item.Category.CALCULATOR,
            department=Item.Department.ALL,
            description="Exam-approved scientific calculator.",
            daily_rate=Decimal("100.00"),
            security_deposit=Decimal("500.00"),
            pickup_location="Main Library",
        )

    def test_idempotency_blocks_duplicate_topup(self):
        with self.assertRaises(DuplicateTransactionError):
            topup_student_wallet(
                user=self.renter,
                amount=Decimal("2000.00"),
                idempotency_key="test-topup-renter",
            )
        wallet = get_or_create_student_wallet(self.renter)
        self.assertEqual(wallet.balance, Decimal("2000.00"))
        self.assertTrue(verify_ledger_integrity()["all_passed"])

    def test_insufficient_balance_rolls_back_booking_atomically(self):
        poor_user = User.objects.create_user(username="poor_stu", password="Password@123")
        get_or_create_student_wallet(poor_user)
        today = timezone.localdate()

        with self.assertRaises(InsufficientBalanceError):
            create_rental_booking(
                item_id=self.item.pk,
                renter=poor_user,
                start_date=today,
                end_date=today + timedelta(days=1),
                idempotency_key="poor-booking-attempt",
            )

        self.assertEqual(RentalBooking.objects.count(), 0)
        self.assertTrue(verify_ledger_integrity()["all_passed"])

    def test_date_overlap_prevents_double_booking(self):
        today = timezone.localdate()
        create_rental_booking(
            item_id=self.item.pk,
            renter=self.renter,
            start_date=today + timedelta(days=2),
            end_date=today + timedelta(days=5),
            idempotency_key="booking-overlap-1",
        )

        with self.assertRaises(BookingConflictError):
            create_rental_booking(
                item_id=self.item.pk,
                renter=self.other,
                start_date=today + timedelta(days=4),
                end_date=today + timedelta(days=7),
                idempotency_key="booking-overlap-2",
            )

        # Non-overlapping dates should succeed
        b2 = create_rental_booking(
            item_id=self.item.pk,
            renter=self.other,
            start_date=today + timedelta(days=6),
            end_date=today + timedelta(days=7),
            idempotency_key="booking-non-overlap",
        )
        self.assertEqual(b2.status, RentalBooking.Status.HELD)
        self.assertTrue(verify_ledger_integrity()["all_passed"])

    def test_full_otp_rental_lifecycle_and_fee_settlement(self):
        today = timezone.localdate()
        # 3 days * 100 = 300 rent, 500 deposit = 800 total hold; 5% fee = 15.00
        booking = create_rental_booking(
            item_id=self.item.pk,
            renter=self.renter,
            start_date=today,
            end_date=today + timedelta(days=2),
            idempotency_key="full-flow-hold",
        )
        self.assertEqual(booking.rental_amount, Decimal("300.00"))
        self.assertEqual(booking.platform_fee, Decimal("15.00"))
        self.assertEqual(get_or_create_student_wallet(self.renter).balance, Decimal("1200.00"))

        confirm_pickup(
            booking_id=booking.pk,
            owner=self.owner,
            handover_otp=booking.handover_otp,
            condition_notes="Perfect condition",
        )
        complete_return(
            booking_id=booking.pk,
            owner=self.owner,
            return_otp=booking.return_otp,
            idempotency_key="full-flow-return",
            damage_deduction=Decimal("0.00"),
            return_date=today + timedelta(days=2),
        )

        booking.refresh_from_db()
        self.assertEqual(booking.status, RentalBooking.Status.RETURNED)
        self.assertEqual(get_or_create_student_wallet(self.renter).balance, Decimal("1700.00"))
        self.assertEqual(get_or_create_student_wallet(self.owner).balance, Decimal("285.00"))
        self.assertEqual(get_or_create_system_wallet("PLATFORM_FEE").balance, Decimal("15.00"))
        self.assertEqual(get_or_create_system_wallet("ESCROW_POOL").balance, Decimal("0.00"))
        self.assertTrue(verify_ledger_integrity()["all_passed"])

    def test_overdue_late_fee_and_damage_deduction_capped_at_deposit(self):
        start = date(2026, 12, 1)
        end = date(2026, 12, 2)  # 2 days => 200 rent, 500 deposit, 10 fee
        booking = create_rental_booking(
            item_id=self.item.pk,
            renter=self.renter,
            start_date=start,
            end_date=end,
            idempotency_key="overdue-hold",
        )
        confirm_pickup(
            booking_id=booking.pk,
            owner=self.owner,
            handover_otp=booking.handover_otp,
        )
        # Returned 2 days late: 2 * 100 * 1.5 = 300 late fee + 100 damage = 400 deducted, 100 refunded
        complete_return(
            booking_id=booking.pk,
            owner=self.owner,
            return_otp=booking.return_otp,
            idempotency_key="overdue-return",
            damage_deduction=Decimal("100.00"),
            return_date=date(2026, 12, 4),
        )

        booking.refresh_from_db()
        self.assertEqual(booking.late_fee, Decimal("300.00"))
        self.assertEqual(booking.damage_deduction, Decimal("100.00"))
        self.assertEqual(booking.refunded_deposit_amount, Decimal("100.00"))
        self.assertEqual(get_or_create_student_wallet(self.owner).balance, Decimal("590.00"))
        self.assertTrue(verify_ledger_integrity()["all_passed"])

    def test_cancellation_and_dispute_split_resolution(self):
        today = timezone.localdate()
        b_cancel = create_rental_booking(
            item_id=self.item.pk,
            renter=self.renter,
            start_date=today,
            end_date=today,
            idempotency_key="cancel-hold",
        )
        cancel_booking(
            booking_id=b_cancel.pk,
            actor=self.renter,
            idempotency_key="cancel-refund",
        )
        self.assertEqual(get_or_create_student_wallet(self.renter).balance, Decimal("2000.00"))

        b_disp = create_rental_booking(
            item_id=self.item.pk,
            renter=self.renter,
            start_date=today + timedelta(days=1),
            end_date=today + timedelta(days=1),
            idempotency_key="disp-hold",
        )
        raise_dispute(booking_id=b_disp.pk, actor=self.renter, reason="Charger missing")
        resolve_dispute(
            booking_id=b_disp.pk,
            arbitrator=self.arbitrator,
            renter_refund_percent=50,
            resolution_notes="50-50 fair split",
            idempotency_key="disp-resolve",
        )
        b_disp.refresh_from_db()
        self.assertEqual(b_disp.status, RentalBooking.Status.RESOLVED)
        self.assertTrue(verify_ledger_integrity()["all_passed"])

    def test_hash_chain_detects_tampering(self):
        last_tx = LedgerTransaction.objects.order_by("-id").first()
        LedgerTransaction.objects.filter(pk=last_tx.pk).update(description="TAMPERED AMOUNT")
        report = verify_ledger_integrity()
        self.assertFalse(report["hash_chain_valid"])
        self.assertIn(last_tx.pk, report["broken_tx_ids"])

    def test_views_and_availability_api(self):
        client = Client()
        resp = client.get(reverse("catalog:catalog_list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, self.item.title)

        today = timezone.localdate()
        api_url = reverse("rentals:check_availability_api", args=[self.item.pk])
        api_resp = client.get(
            api_url,
            {"start": today.isoformat(), "end": (today + timedelta(days=1)).isoformat()},
        )
        self.assertEqual(api_resp.status_code, 200)
        data = api_resp.json()
        self.assertTrue(data["available"])
        self.assertEqual(data["total_hold"], "700.00")

        audit_resp = client.get(reverse("ledger:integrity_audit"))
        self.assertEqual(audit_resp.status_code, 200)
        self.assertContains(audit_resp, "ALL INVARIANTS VERIFIED")
