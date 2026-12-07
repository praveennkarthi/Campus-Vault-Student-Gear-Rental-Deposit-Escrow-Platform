from django.contrib import admin

from .models import LedgerEntry, LedgerTransaction, Wallet


class LedgerEntryInline(admin.TabularInline):
    model = LedgerEntry
    extra = 0
    can_delete = False
    readonly_fields = ("wallet", "entry_type", "amount", "balance_after", "created_at")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Wallet)
class WalletAdmin(admin.ModelAdmin):
    list_display = ("label", "wallet_type", "owner", "balance", "updated_at")
    list_filter = ("wallet_type",)
    search_fields = ("label", "owner__username", "system_key")
    readonly_fields = ("balance", "updated_at")


@admin.register(LedgerTransaction)
class LedgerTransactionAdmin(admin.ModelAdmin):
    list_display = ("id", "tx_type", "booking", "description", "created_at")
    list_filter = ("tx_type", "created_at")
    search_fields = ("idempotency_key", "description", "tx_hash")
    readonly_fields = (
        "idempotency_key",
        "tx_type",
        "booking",
        "description",
        "prev_hash",
        "tx_hash",
        "created_at",
    )
    inlines = [LedgerEntryInline]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
