from django.conf import settings
from django.db import models


class StudentProfile(models.Model):
    """Extended profile for verified college students on CampusVault."""

    class Department(models.TextChoices):
        CSE = "CSE", "Computer Science (CSE)"
        IT = "IT", "Information Technology (IT)"
        ECE = "ECE", "Electronics & Comm. (ECE)"
        EEE = "EEE", "Electrical (EEE)"
        MECH = "MECH", "Mechanical (MECH)"
        CIVIL = "CIVIL", "Civil Engineering"
        MCA = "MCA", "MCA / Postgraduate"
        OTHER = "OTHER", "Other Department"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="student_profile",
    )
    college_id = models.CharField(max_length=32, unique=True)
    department = models.CharField(
        max_length=20,
        choices=Department.choices,
        default=Department.CSE,
    )
    graduation_year = models.PositiveIntegerField(default=2026)
    phone = models.CharField(max_length=20, blank=True)
    hostel_or_block = models.CharField(max_length=80, blank=True)
    is_verified = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["user__username"]

    def __str__(self) -> str:
        return f"{self.user.username} ({self.college_id})"
