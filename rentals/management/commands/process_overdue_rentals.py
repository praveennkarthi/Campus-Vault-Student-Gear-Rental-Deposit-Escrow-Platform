from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from ledger.services import quantize_amount
from rentals.models import RentalBooking


class Command(BaseCommand):
    help = "Audits active campus rentals past their due return date and reports accrued late fees."

    def handle(self, *args, **options):
        today = timezone.localdate()
        overdue_bookings = (
            RentalBooking.objects.filter(
                status=RentalBooking.Status.ACTIVE,
                end_date__lt=today,
            )
            .select_related("item", "renter", "item__owner")
            .order_by("end_date")
        )

        if not overdue_bookings.exists():
            self.stdout.write(self.style.SUCCESS("No overdue active rentals found."))
            return

        for booking in overdue_bookings:
            overdue_days = (today - booking.end_date).days
            accrued_fee = min(
                booking.deposit_amount,
                quantize_amount(
                    Decimal(overdue_days) * booking.daily_rate_snapshot * Decimal("1.50")
                ),
            )
            self.stdout.write(
                self.style.WARNING(
                    f"Booking #{booking.pk} | {booking.item.title} | "
                    f"Renter: {booking.renter.username} | "
                    f"Overdue: {overdue_days}d | Accrued Late Fee: ₹{accrued_fee}"
                )
            )
