from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.models import StudentProfile
from ledger.services import get_or_create_student_wallet
from rentals.forms import BookingCreateForm
from rentals.models import RentalBooking

from .forms import ItemForm
from .models import Item


def catalog_list(request):
    items = (
        Item.objects.filter(is_active=True)
        .select_related("owner", "owner__student_profile")
        .annotate(avg_rating=Avg("reviews__rating"), review_count=Count("reviews"))
    )

    q = request.GET.get("q", "").strip()
    category = request.GET.get("category", "").strip()
    department = request.GET.get("department", "").strip()
    max_rate_raw = request.GET.get("max_rate", "").strip()

    if q:
        items = items.filter(
            Q(title__icontains=q)
            | Q(description__icontains=q)
            | Q(pickup_location__icontains=q)
        )
    if category:
        items = items.filter(category=category)
    if department:
        items = items.filter(department=department)
    if max_rate_raw:
        try:
            max_rate = Decimal(max_rate_raw)
            if max_rate > Decimal("0.00"):
                items = items.filter(daily_rate__lte=max_rate)
        except InvalidOperation:
            pass

    stats = {
        "active_items": Item.objects.filter(is_active=True).count(),
        "verified_students": StudentProfile.objects.filter(is_verified=True).count(),
        "completed_rentals": RentalBooking.objects.filter(
            status=RentalBooking.Status.RETURNED
        ).count(),
    }

    return render(
        request,
        "catalog/catalog_list.html",
        {
            "items": items,
            "categories": Item.Category.choices,
            "departments": Item.Department.choices,
            "filters": {
                "q": q,
                "category": category,
                "department": department,
                "max_rate": max_rate_raw,
            },
            "stats": stats,
        },
    )


def item_detail(request, pk: int):
    item = get_object_or_404(
        Item.objects.select_related("owner", "owner__student_profile"),
        pk=pk,
    )
    today = timezone.localdate()
    upcoming_bookings = item.bookings.filter(
        status__in=RentalBooking.ACTIVE_HOLD_STATUSES,
        end_date__gte=today,
    ).order_by("start_date")
    reviews = item.reviews.select_related("reviewer").all()
    booking_form = BookingCreateForm()
    wallet = (
        get_or_create_student_wallet(request.user)
        if request.user.is_authenticated
        else None
    )

    return render(
        request,
        "catalog/item_detail.html",
        {
            "item": item,
            "upcoming_bookings": upcoming_bookings,
            "reviews": reviews,
            "booking_form": booking_form,
            "wallet": wallet,
            "today_iso": today.isoformat(),
        },
    )


@login_required
def item_create(request):
    if request.method == "POST":
        form = ItemForm(request.POST)
        if form.is_valid():
            item = form.save(commit=False)
            item.owner = request.user
            item.save()
            messages.success(request, f"'{item.title}' is now listed on CampusVault!")
            return redirect("catalog:item_detail", pk=item.pk)
    else:
        form = ItemForm()

    return render(
        request,
        "catalog/item_form.html",
        {"form": form, "is_edit": False},
    )


@login_required
def item_edit(request, pk: int):
    item = get_object_or_404(Item, pk=pk, owner=request.user)
    if request.method == "POST":
        form = ItemForm(request.POST, instance=item)
        if form.is_valid():
            form.save()
            messages.success(request, f"Updated '{item.title}'.")
            return redirect("catalog:item_detail", pk=item.pk)
    else:
        form = ItemForm(instance=item)

    return render(
        request,
        "catalog/item_form.html",
        {"form": form, "is_edit": True, "item": item},
    )


@login_required
def my_listings(request):
    items = (
        Item.objects.filter(owner=request.user)
        .annotate(
            booking_count=Count("bookings"),
            avg_rating=Avg("reviews__rating"),
        )
        .order_by("-created_at")
    )
    return render(request, "catalog/my_listings.html", {"items": items})
