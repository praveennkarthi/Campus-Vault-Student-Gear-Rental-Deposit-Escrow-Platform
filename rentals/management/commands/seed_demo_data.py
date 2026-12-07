from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import StudentProfile
from catalog.models import Item, ItemReview
from ledger.services import (
    DuplicateTransactionError,
    get_or_create_student_wallet,
    topup_student_wallet,
)
from rentals.models import RentalBooking
from rentals.services import (
    complete_return,
    confirm_pickup,
    create_rental_booking,
)

User = get_user_model()


class Command(BaseCommand):
    help = "Seeds realistic college student profiles, gear items, wallets, and sample escrow rentals."

    def handle(self, *args, **options):
        students_spec = [
            {
                "username": "arjun",
                "first_name": "Arjun",
                "last_name": "Ramesh",
                "email": "arjun.23mca@campus.edu",
                "college_id": "23MCA012",
                "department": StudentProfile.Department.MCA,
                "hostel": "Block A - Room 204",
                "topup": Decimal("3500.00"),
                "is_staff": False,
            },
            {
                "username": "priya",
                "first_name": "Priya",
                "last_name": "Natarajan",
                "email": "priya.22cse@campus.edu",
                "college_id": "22CSE045",
                "department": StudentProfile.Department.CSE,
                "hostel": "Girls Hostel - Wing C",
                "topup": Decimal("3000.00"),
                "is_staff": False,
            },
            {
                "username": "karthik",
                "first_name": "Karthik",
                "last_name": "Subramanian",
                "email": "karthik.23ece@campus.edu",
                "college_id": "23ECE088",
                "department": StudentProfile.Department.ECE,
                "hostel": "Block B - Room 112",
                "topup": Decimal("4000.00"),
                "is_staff": False,
            },
            {
                "username": "arbitrator",
                "first_name": "Campus",
                "last_name": "Arbitrator",
                "email": "arbitrator@campus.edu",
                "college_id": "STAFF001",
                "department": StudentProfile.Department.OTHER,
                "hostel": "Student Affairs Office",
                "topup": Decimal("500.00"),
                "is_staff": True,
            },
        ]

        users = {}
        for spec in students_spec:
            user, created = User.objects.get_or_create(
                username=spec["username"],
                defaults={
                    "first_name": spec["first_name"],
                    "last_name": spec["last_name"],
                    "email": spec["email"],
                    "is_staff": spec["is_staff"],
                },
            )
            if created:
                user.set_password("Demo@1234")
                user.save()

            StudentProfile.objects.get_or_create(
                user=user,
                defaults={
                    "college_id": spec["college_id"],
                    "department": spec["department"],
                    "hostel_or_block": spec["hostel"],
                    "is_verified": True,
                },
            )
            get_or_create_student_wallet(user)
            try:
                topup_student_wallet(
                    user=user,
                    amount=spec["topup"],
                    idempotency_key=f"seed-topup-{spec['username']}",
                    note="Initial Semester Wallet Top-up",
                )
            except DuplicateTransactionError:
                pass
            users[spec["username"]] = user

        items_spec = [
            {
                "owner": users["arjun"],
                "title": "Casio fx-991EX ClassWiz Scientific Calculator",
                "category": Item.Category.CALCULATOR,
                "department": Item.Department.ALL,
                "condition_grade": Item.ConditionGrade.LIKE_NEW,
                "daily_rate": Decimal("35.00"),
                "security_deposit": Decimal("400.00"),
                "pickup_location": "Main Library Reading Hall",
                "description": "Approved for university semester exams. Solar + battery tested, includes hard slide cover.",
            },
            {
                "owner": users["karthik"],
                "title": "Omega Mini Drafter & Engineering Drawing Board",
                "category": Item.Category.LAB_GEAR,
                "department": Item.Department.MECH,
                "condition_grade": Item.ConditionGrade.GOOD,
                "daily_rate": Decimal("45.00"),
                "security_deposit": Decimal("350.00"),
                "pickup_location": "Block B Hostel Lobby",
                "description": "Complete EG lab kit with T-scale lock, clamp, and carrying pouch.",
            },
            {
                "owner": users["priya"],
                "title": "Canon EOS 200D II DSLR + 18-55mm Kit Lens",
                "category": Item.Category.CAMERA,
                "department": Item.Department.ALL,
                "condition_grade": Item.ConditionGrade.LIKE_NEW,
                "daily_rate": Decimal("320.00"),
                "security_deposit": Decimal("1500.00"),
                "pickup_location": "Student Activity Center",
                "description": "Ideal for college cultural fests, hackathon coverage, and club events. Includes 64GB SD card & charger.",
            },
            {
                "owner": users["arjun"],
                "title": "CLRS Introduction to Algorithms (4th Edition)",
                "category": Item.Category.TEXTBOOK,
                "department": Item.Department.CSE,
                "condition_grade": Item.ConditionGrade.GOOD,
                "daily_rate": Decimal("25.00"),
                "security_deposit": Decimal("300.00"),
                "pickup_location": "CS Department Corridor",
                "description": "Clean copy with zero torn pages. Great for placement prep & DSA internals.",
            },
            {
                "owner": users["karthik"],
                "title": "White Cotton Chemistry Lab Coat (Size L) + Goggles",
                "category": Item.Category.LAB_GEAR,
                "department": Item.Department.ECE,
                "condition_grade": Item.ConditionGrade.LIKE_NEW,
                "daily_rate": Decimal("20.00"),
                "security_deposit": Decimal("150.00"),
                "pickup_location": "Main Canteen Gate",
                "description": "Freshly laundered 100% cotton lab apron with anti-fog safety goggles.",
            },
            {
                "owner": users["priya"],
                "title": "Firefox Bad Attitude 7-Speed Campus Cycle",
                "category": Item.Category.CYCLE,
                "department": Item.Department.ALL,
                "condition_grade": Item.ConditionGrade.GOOD,
                "daily_rate": Decimal("80.00"),
                "security_deposit": Decimal("500.00"),
                "pickup_location": "Girls Hostel Cycle Stand",
                "description": "Smooth gear shifting, front/rear disc brakes, includes combination lock.",
            },
        ]

        items = {}
        for spec in items_spec:
            item, _ = Item.objects.get_or_create(
                owner=spec["owner"],
                title=spec["title"],
                defaults=spec,
            )
            items[spec["title"]] = item

        today = timezone.localdate()

        if not RentalBooking.objects.exists():
            calc = items["Casio fx-991EX ClassWiz Scientific Calculator"]
            b1 = create_rental_booking(
                item_id=calc.pk,
                renter=users["priya"],
                start_date=today - timedelta(days=6),
                end_date=today - timedelta(days=4),
                idempotency_key="seed-booking-1-hold",
            )
            confirm_pickup(
                booking_id=b1.pk,
                owner=users["arjun"],
                handover_otp=b1.handover_otp,
                condition_notes="Calculator display and cover checked.",
            )
            complete_return(
                booking_id=b1.pk,
                owner=users["arjun"],
                return_otp=b1.return_otp,
                idempotency_key="seed-booking-1-return",
                damage_deduction=Decimal("0.00"),
                notes="Returned on time in spotless condition.",
                return_date=today - timedelta(days=4),
            )
            ItemReview.objects.create(
                booking=b1,
                item=calc,
                reviewer=users["priya"],
                rating=5,
                comment="Saved me right before my maths internal! Super smooth OTP handover.",
            )

            dslr = items["Canon EOS 200D II DSLR + 18-55mm Kit Lens"]
            b2 = create_rental_booking(
                item_id=dslr.pk,
                renter=users["karthik"],
                start_date=today,
                end_date=today + timedelta(days=2),
                idempotency_key="seed-booking-2-hold",
            )
            confirm_pickup(
                booking_id=b2.pk,
                owner=users["priya"],
                handover_otp=b2.handover_otp,
                condition_notes="Lens cap, strap, battery, and 64GB card verified.",
            )

            book = items["CLRS Introduction to Algorithms (4th Edition)"]
            create_rental_booking(
                item_id=book.pk,
                renter=users["karthik"],
                start_date=today + timedelta(days=1),
                end_date=today + timedelta(days=5),
                idempotency_key="seed-booking-3-hold",
            )

        self.stdout.write(
            self.style.SUCCESS(
                "CampusVault demo data seeded! Login with arjun / priya / karthik / arbitrator (password: Demo@1234)."
            )
        )
