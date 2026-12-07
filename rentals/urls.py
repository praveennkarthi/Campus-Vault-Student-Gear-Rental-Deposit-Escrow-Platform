from django.urls import path

from . import views

app_name = "rentals"

urlpatterns = [
    path("", views.my_rentals_view, name="my_rentals"),
    path("book/<int:item_id>/", views.create_booking_view, name="create_booking"),
    path("<int:pk>/", views.booking_detail_view, name="booking_detail"),
    path("<int:pk>/pickup/", views.confirm_pickup_view, name="confirm_pickup"),
    path("<int:pk>/return/", views.complete_return_view, name="complete_return"),
    path("<int:pk>/cancel/", views.cancel_booking_view, name="cancel_booking"),
    path("<int:pk>/dispute/", views.raise_dispute_view, name="raise_dispute"),
    path("<int:pk>/review/", views.submit_review_view, name="submit_review"),
    path("<int:pk>/receipt/", views.booking_receipt_view, name="booking_receipt"),
    path("disputes/", views.dispute_console_view, name="dispute_console"),
    path("disputes/<int:pk>/resolve/", views.resolve_dispute_view, name="resolve_dispute"),
    path(
        "api/item/<int:item_id>/availability/",
        views.check_availability_api,
        name="check_availability_api",
    ),
]
