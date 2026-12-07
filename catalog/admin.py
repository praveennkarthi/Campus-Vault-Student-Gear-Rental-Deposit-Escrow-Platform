from django.contrib import admin

from .models import Item, ItemReview


@admin.register(Item)
class ItemAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "owner",
        "category",
        "department",
        "daily_rate",
        "security_deposit",
        "is_active",
    )
    list_filter = ("category", "department", "condition_grade", "is_active")
    search_fields = ("title", "description", "owner__username", "pickup_location")


@admin.register(ItemReview)
class ItemReviewAdmin(admin.ModelAdmin):
    list_display = ("item", "reviewer", "rating", "created_at")
    list_filter = ("rating",)
    search_fields = ("item__title", "reviewer__username", "comment")
