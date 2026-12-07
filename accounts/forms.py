from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction

from ledger.services import get_or_create_student_wallet

from .models import StudentProfile

User = get_user_model()


class StudentRegistrationForm(UserCreationForm):
    first_name = forms.CharField(max_length=60, required=True)
    last_name = forms.CharField(max_length=60, required=True)
    email = forms.EmailField(required=True)
    college_id = forms.CharField(
        max_length=32,
        required=True,
        help_text="Your university roll number / student ID (e.g., 23MCA041).",
    )
    department = forms.ChoiceField(choices=StudentProfile.Department.choices)
    graduation_year = forms.IntegerField(min_value=2024, max_value=2032, initial=2026)
    phone = forms.CharField(max_length=20, required=False)
    hostel_or_block = forms.CharField(
        max_length=80,
        required=False,
        help_text="Optional pickup landmark (e.g., Hostel Block B / Day Scholar).",
    )

    class Meta:
        model = User
        fields = (
            "username",
            "first_name",
            "last_name",
            "email",
            "college_id",
            "department",
            "graduation_year",
            "phone",
            "hostel_or_block",
            "password1",
            "password2",
        )

    def clean_college_id(self) -> str:
        college_id = self.cleaned_data["college_id"].strip().upper()
        if StudentProfile.objects.filter(college_id=college_id).exists():
            raise forms.ValidationError("This College ID is already registered.")
        return college_id

    def clean_email(self) -> str:
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    @transaction.atomic
    def save(self, commit: bool = True):
        user = super().save(commit=False)
        user.first_name = self.cleaned_data["first_name"].strip()
        user.last_name = self.cleaned_data["last_name"].strip()
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
            StudentProfile.objects.create(
                user=user,
                college_id=self.cleaned_data["college_id"],
                department=self.cleaned_data["department"],
                graduation_year=self.cleaned_data["graduation_year"],
                phone=self.cleaned_data.get("phone", "").strip(),
                hostel_or_block=self.cleaned_data.get("hostel_or_block", "").strip(),
                is_verified=True,
            )
            get_or_create_student_wallet(user)
        return user


class ProfileUpdateForm(forms.ModelForm):
    class Meta:
        model = StudentProfile
        fields = ("department", "graduation_year", "phone", "hostel_or_block")
