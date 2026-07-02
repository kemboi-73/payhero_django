import json
import logging

from django.http import JsonResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .forms import PaymentForm
from .models import PayHeroCredential, Transaction
from .services import PayHeroClient, PayHeroError

logger = logging.getLogger(__name__)


def pay_view(request):
    """Customer-facing page: enter name, phone, amount -> trigger STK push."""
    credential = PayHeroCredential.get_active()

    if request.method == "POST":
        form = PaymentForm(request.POST)
        if not credential:
            form.add_error(
                None,
                "Payments are not configured yet. Please contact the site administrator.",
            )
        elif form.is_valid():
            transaction = Transaction.objects.create(
                credential=credential,
                customer_name=form.cleaned_data["customer_name"],
                phone_number=form.cleaned_data["phone_number"],
                amount=form.cleaned_data["amount"],
                provider=credential.provider,
            )
            client = PayHeroClient(credential)
            try:
                data = client.initiate_stk_push(
                    amount=transaction.amount,
                    phone_number=transaction.phone_number,
                    external_reference=transaction.reference,
                    customer_name=transaction.customer_name,
                )
                transaction.checkout_request_id = data.get("CheckoutRequestID", "")
                transaction.raw_init_response = data
                transaction.save(update_fields=["checkout_request_id", "raw_init_response", "updated_at"])
                return redirect(reverse("payments:status", args=[transaction.reference]))
            except PayHeroError as exc:
                transaction.status = Transaction.Status.ERROR
                transaction.result_description = str(exc)
                transaction.save(update_fields=["status", "result_description", "updated_at"])
                form.add_error(None, f"Payment could not be started: {exc}")
    else:
        form = PaymentForm()

    return render(
        request,
        "payments/pay.html",
        {"form": form, "credential_configured": credential is not None},
    )


def status_view(request, reference):
    """Page shown right after initiating payment; polls for the result."""
    transaction = get_object_or_404(Transaction, reference=reference)
    return render(request, "payments/status.html", {"transaction": transaction})


@require_GET
def transaction_status_api(request, reference):
    """JSON endpoint the status page polls to refresh its state."""
    transaction = get_object_or_404(Transaction, reference=reference)

    # If PayHero hasn't called our webhook back yet (e.g. local dev without a
    # public callback URL), actively ask PayHero for the latest status too.
    if transaction.status == Transaction.Status.PENDING and transaction.credential:
        try:
            client = PayHeroClient(transaction.credential)
            data = client.get_transaction_status(transaction.reference)
            _apply_status_update(transaction, data)
        except PayHeroError as exc:
            logger.warning("Status poll to PayHero failed for %s: %s", reference, exc)

    return JsonResponse(
        {
            "reference": transaction.reference,
            "status": transaction.status,
            "result_description": transaction.result_description,
            "mpesa_receipt_number": transaction.mpesa_receipt_number,
            "amount": str(transaction.amount),
        }
    )


@csrf_exempt
@require_POST
def payhero_callback(request):
    """
    Webhook PayHero calls when a payment's status changes.
    Must be reachable from the public internet at:
        <callback_base_url>/payments/callback/
    See PayHeroCredential.callback_base_url in /admin.
    """
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        logger.warning("PayHero callback received invalid JSON body")
        return HttpResponseBadRequest("invalid json")

    logger.info("PayHero callback received: %s", payload)

    # PayHero nests the actual result under "response" in some setups and
    # sends it flat in others — handle both defensively.
    data = payload.get("response", payload)
    reference = data.get("ExternalReference") or data.get("external_reference")

    if not reference:
        logger.warning("PayHero callback missing ExternalReference: %s", payload)
        return JsonResponse({"received": True})

    try:
        transaction = Transaction.objects.get(reference=reference)
    except Transaction.DoesNotExist:
        logger.warning("PayHero callback for unknown reference: %s", reference)
        return JsonResponse({"received": True})

    transaction.raw_callback_response = payload
    _apply_status_update(transaction, data)

    return JsonResponse({"received": True})


def _apply_status_update(transaction: Transaction, data: dict) -> None:
    """Map a PayHero response payload onto a Transaction and save it."""
    status = (data.get("status") or data.get("Status") or "").upper()
    checkout_request_id = data.get("CheckoutRequestID") or data.get("checkout_request_id")

    mapping = {
        "SUCCESS": Transaction.Status.SUCCESS,
        "COMPLETED": Transaction.Status.SUCCESS,
        "FAILED": Transaction.Status.FAILED,
        "CANCELLED": Transaction.Status.CANCELLED,
        "QUEUED": Transaction.Status.PENDING,
        "PENDING": Transaction.Status.PENDING,
    }
    new_status = mapping.get(status)

    fields_to_update = ["updated_at"]
    if new_status:
        transaction.status = new_status
        fields_to_update.append("status")
    if checkout_request_id and not transaction.checkout_request_id:
        transaction.checkout_request_id = checkout_request_id
        fields_to_update.append("checkout_request_id")

    description = data.get("ResultDesc") or data.get("result_description")
    if description:
        transaction.result_description = description
        fields_to_update.append("result_description")

    receipt = data.get("MpesaReceiptNumber") or data.get("mpesa_receipt_number")
    if receipt:
        transaction.mpesa_receipt_number = receipt
        fields_to_update.append("mpesa_receipt_number")

    if transaction.raw_callback_response:
        fields_to_update.append("raw_callback_response")

    transaction.save(update_fields=list(set(fields_to_update)))
