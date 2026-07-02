from django.contrib import admin, messages

from .models import PayHeroCredential, Transaction


@admin.register(PayHeroCredential)
class PayHeroCredentialAdmin(admin.ModelAdmin):
    list_display = ("label", "provider", "channel_id", "is_active", "updated_at")
    list_filter = ("provider", "is_active")
    search_fields = ("label", "api_username", "channel_id")
    fieldsets = (
        (None, {"fields": ("label", "is_active")}),
        (
            "PayHero API credentials",
            {
                "fields": ("api_username", "api_password", "channel_id", "provider", "credential_id"),
                "description": "Get these from your PayHero dashboard at app.payhero.co.ke "
                "under Payment Channels / Custom Integrations > Credentials.",
            },
        ),
        (
            "Callback",
            {
                "fields": ("callback_base_url",),
                "description": "Public base URL of this Django site so PayHero can send "
                "payment status updates back to /payments/callback/.",
            },
        ),
    )

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if obj.is_active:
            self.message_user(
                request,
                f"'{obj.label}' is now the active PayHero credential used for new payments.",
                level=messages.SUCCESS,
            )


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = (
        "reference",
        "customer_name",
        "phone_number",
        "amount",
        "status",
        "provider",
        "created_at",
    )
    list_filter = ("status", "provider", "created_at")
    search_fields = ("reference", "checkout_request_id", "phone_number", "customer_name", "mpesa_receipt_number")
    readonly_fields = (
        "reference",
        "checkout_request_id",
        "credential",
        "customer_name",
        "phone_number",
        "amount",
        "provider",
        "status",
        "result_description",
        "mpesa_receipt_number",
        "raw_init_response",
        "raw_callback_response",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        # Transactions are only ever created through the payment flow.
        return False
