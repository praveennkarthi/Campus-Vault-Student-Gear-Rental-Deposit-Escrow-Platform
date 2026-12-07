from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg, Q


class Item(models.Model):
    """Student-owned academic or campus gear available for short-term rental."""

    class Category(models.TextChoices):
        CALCULATOR = "CALCULATOR", "Scientific Calculator"
        TEXTBOOK = "TEXTBOOK", "Semester Textbook"
        LAB_GEAR = "LAB_GEAR", "Lab Coat & Drafter"
        CAMERA = "CAMERA", "Camera & Audio Gear"
        SPORTS = "SPORTS", "Sports Equipment"
        CYCLE = "CYCLE", "Bicycle & Mobility"
        ELECTRONICS = "ELECTRONICS", "Electronics & Adapters"
        OTHER = "OTHER", "Other Campus Gear"

    class Department(models.TextChoices):
        ALL = "ALL", "All Departments"
        CSE = "CSE", "CSE / IT"
        ECE = "ECE", "ECE / EEE"
        MECH = "MECH", "Mechanical / Civil"
        MCA = "MCA", "MCA / Postgraduate"

    class ConditionGrade(models.TextChoices):
        LIKE_NEW = "LIKE_NEW", "Like New"
        GOOD = "GOOD", "Good"
        FAIR = "FAIR", "Fair (Used)"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="listed_items",
    )
    title = models.CharField(max_length=140)
    category = models.CharField(
        max_length=20,
        choices=Category.choices,
        default=Category.OTHER,
    )
    department = models.CharField(
        max_length=16,
        choices=Department.choices,
        default=Department.ALL,
    )
    condition_grade = models.CharField(
        max_length=16,
        choices=ConditionGrade.choices,
        default=ConditionGrade.GOOD,
    )
    description = models.TextField()
    daily_rate = models.DecimalField(max_digits=10, decimal_places=2)
    security_deposit = models.DecimalField(max_digits=10, decimal_places=2)
    pickup_location = models.CharField(max_length=120)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["category", "department", "is_active"], name="idx_item_filter"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(daily_rate__gt=Decimal("0.00")),
                name="item_positive_daily_rate",
            ),
            models.CheckConstraint(
                condition=Q(security_deposit__gte=Decimal("0.00")),
                name="item_non_negative_deposit",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.title} (₹{self.daily_rate}/day)"

    @property
    def average_rating(self) -> float | None:
        agg = self.reviews.aggregate(avg=Avg("rating"))
        return round(float(agg["avg"]), 1) if agg["avg"] is not None else None


class ItemReview(models.Model):
    """Verified post-return review left by the borrowing student."""

    booking = models.OneToOneField(
        "rentals.RentalBooking",
        on_delete=models.CASCADE,
        related_name="review",
    )
    item = models.ForeignKey(
        Item,
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reviews_written",
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.item.title} - {self.rating}/5 by {self.reviewer.username}"
