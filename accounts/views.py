from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from ledger.services import get_or_create_student_wallet

from .forms import ProfileUpdateForm, StudentRegistrationForm
from .models import StudentProfile


class CampusLoginView(LoginView):
    template_name = "accounts/login.html"
    redirect_authenticated_user = True


def register_view(request):
    if request.user.is_authenticated:
        return redirect("catalog:catalog_list")

    if request.method == "POST":
        form = StudentRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(
                request,
                f"Welcome to CampusVault, {user.first_name}! Your student wallet is active.",
            )
            return redirect("catalog:catalog_list")
    else:
        form = StudentRegistrationForm()

    return render(request, "accounts/register.html", {"form": form})


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("catalog:catalog_list")


@login_required
def profile_view(request):
    profile, _ = StudentProfile.objects.get_or_create(
        user=request.user,
        defaults={
            "college_id": f"CAMPUS-{request.user.pk:04d}",
            "department": StudentProfile.Department.CSE,
        },
    )
    wallet = get_or_create_student_wallet(request.user)

    if request.method == "POST":
        form = ProfileUpdateForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, "Student profile updated.")
            return redirect("accounts:profile")
    else:
        form = ProfileUpdateForm(instance=profile)

    return render(
        request,
        "accounts/profile.html",
        {"form": form, "profile": profile, "wallet": wallet},
    )
