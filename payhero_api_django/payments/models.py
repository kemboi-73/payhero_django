import uuid

from django.core.exceptions import ValidationError
from django.db import models

import uuid

from django.core.exceptions import ValidationError
from django.db import models


def generate_reference():
    """Returns a plain string reference (not a UUID object) so it's always
    directly JSON-serializable when sent to PayHero."""
    return uuid.uuid4().hex

class PayHeroCredential(models.Model):
    """
    Stores the PayHero API credentials used to authenticate STK Push
    requests. Configured by an admin via /admin — never hard-code these
    in settings.py or source control.

    Only ONE credential record should be marked `is_active` at a time;
    that is the record the payment page will use. Saving a record with
    is_active=True automatically deactivates every other record.
    """

    label = models.CharField(
        max_length=100,
        help_text="A friendly name, e.g. 'Production Till' or 'Sandbox'.",
    )
    api_username = models.CharField(
        max_length=255,
        help_text="API Username from your PayHero account (Custom Integrations > Credentials).",
    )
    api_password = models.CharField(
        max_length=255,
        help_text="API Password/Secret from your PayHero account. Stored as-is in the DB; "
        "restrict DB and admin access accordingly.",
    )
    channel_id = models.PositiveIntegerField(
        help_text="Your PayHero Payment Channel ID (Payment Channels > My Payment Channels).",
    )
    provider = models.CharField(
        max_length=20,
        default="m-pesa",
        choices=[("m-pesa", "M-Pesa"), ("sasapay", "SasaPay")],
    )
    credential_id = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        help_text="Optional. Only needed for branded STK push using your own Daraja credentials "
        "registered with PayHero.",
    )
    callback_base_url = models.URLField(
        help_text="Publicly reachable base URL of THIS site, e.g. https://yourdomain.com "
        "(no trailing slash). Used to build the PayHero callback URL "
        "<base>/payments/callback/. Must be reachable from the internet "
        "(use ngrok or similar in local development).",
    )
    is_active = models.BooleanField(
        default=False,
        help_text="Only one credential can be active. Activating this one deactivates the others.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "PayHero Credential"
        verbose_name_plural = "PayHero Credentials"
        ordering = ["-is_active", "-updated_at"]

    def __str__(self):
        flag = " (active)" if self.is_active else ""
        return f"{self.label}{flag}"

    def clean(self):
        if self.callback_base_url and self.callback_base_url.endswith("/"):
            raise ValidationError(
                {"callback_base_url": "Do not include a trailing slash."}
            )

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_active:
            PayHeroCredential.objects.exclude(pk=self.pk).update(is_active=False)

    @property
    def callback_url(self):
        return f"{self.callback_base_url}/payments/callback/"

    @classmethod
    def get_active(cls):
        return cls.objects.filter(is_active=True).first()


class Transaction(models.Model):
    """A single payment attempt initiated through the payment page."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        SUCCESS = "SUCCESS", "Success"
        FAILED = "FAILED", "Failed"
        CANCELLED = "CANCELLED", "Cancelled"
        ERROR = "ERROR", "Error"

    reference = models.CharField(
        max_length=50,
        unique=True,
        default=generate_reference,
        editable=False,
        help_text="Our own external_reference sent to PayHero.",
    )
    checkout_request_id = models.CharField(max_length=100, blank=True, null=True)
    credential = models.ForeignKey(
        PayHeroCredential, on_delete=models.SET_NULL, null=True, blank=True
    )
    customer_name = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=15)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    provider = models.CharField(max_length=20, default="m-pesa")
    status = models.CharField(
        max_length=15, choices=Status.choices, default=Status.PENDING
    )
    result_description = models.CharField(max_length=255, blank=True, null=True)
    mpesa_receipt_number = models.CharField(max_length=50, blank=True, null=True)
    raw_init_response = models.JSONField(blank=True, null=True)
    raw_callback_response = models.JSONField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.reference} - {self.phone_number} - {self.amount} - {self.status}"
