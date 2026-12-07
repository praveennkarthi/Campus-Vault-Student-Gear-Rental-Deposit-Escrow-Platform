from django.contrib import admin

from .models import ConditionLog, RentalBooking


class ConditionLogInline(admin.TabularInline):
    model = ConditionLog
    extra = 0
    readonly_fields = ("logged_by", "stage", "notes", "created_at")


@admin.register(RentalBooking)
class RentalBookingAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "item",
        "renter",
        "start_date",
        "end_date",
        "rental_amount",
        "deposit_amount",
        "status",
    )
    list_filter = ("status", "start_date", "end_date")
    search_fields = ("item__title", "renter__username", "item__owner__username")
    readonly_fields = (
        "handover_otp",
        "return_otp",
        "picked_up_at",
        "returned_at",
        "created_at",
    )
    inlines = [ConditionLogInline]
