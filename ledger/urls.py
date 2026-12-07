from django.urls import path

from . import views

app_name = "ledger"

urlpatterns = [
    path("wallet/", views.wallet_dashboard_view, name="wallet"),
    path("wallet/topup/", views.wallet_topup_view, name="topup"),
    path("audit/", views.integrity_audit_view, name="integrity_audit"),
]
