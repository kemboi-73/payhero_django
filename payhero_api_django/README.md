# PayHero Django Payments App

A small Django project that lets you collect M-Pesa payments through
[PayHero](https://payhero.co.ke)'s STK Push API. An admin configures the
PayHero API credentials from Django's built-in `/admin`, and customers pay
through a simple public page that triggers an M-Pesa prompt on their phone.

---

## 1. What's included

```
payhero_django/
├── manage.py
├── requirements.txt
├── .env.example
├── payhero_project/          # Django project (settings, urls)
└── payments/                 # The payments app
    ├── models.py             # PayHeroCredential, Transaction
    ├── admin.py               # /admin configuration
    ├── forms.py               # Payment form + phone validation
    ├── services.py            # PayHero API client (services.PayHeroClient)
    ├── views.py                # pay page, status page, status API, webhook
    ├── urls.py
    └── templates/payments/    # pay.html, status.html, base.html
```

### Data model

- **`PayHeroCredential`** — API username/password, channel ID, provider
  (`m-pesa`/`sasapay`), and your site's public callback base URL. Only one
  record can be `is_active` at a time; saving a record as active
  automatically deactivates the others. This is what the admin configures.
- **`Transaction`** — one row per payment attempt: reference, phone,
  amount, status (`PENDING`/`SUCCESS`/`FAILED`/`CANCELLED`/`ERROR`), the raw
  PayHero request/response payloads (for debugging), and the M-Pesa receipt
  number once paid.

### Request flow

1. Customer fills in name, phone, amount on `/payments/`.
2. The app creates a `Transaction` and calls PayHero's STK Push endpoint
   (`POST https://backend.payhero.co.ke/api/v2/payments`) using the active
   credential.
3. Customer is redirected to `/payments/status/<reference>/`, which polls
   `/payments/api/status/<reference>/` every few seconds.
4. PayHero pushes the STK prompt to the customer's phone. Once they enter
   their PIN (or cancel/it times out), PayHero calls your webhook at
   `/payments/callback/` with the result, which updates the `Transaction`.
5. If the webhook hasn't arrived yet, the status API also actively asks
   PayHero for the latest status as a fallback — handy in local development
   where PayHero can't reach `localhost`.

---

## 2. Setup

### Requirements
Python 3.10+, pip.

### Install

```bash
cd payhero_django
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then edit .env if needed
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Visit:
- `http://127.0.0.1:8000/admin/` — log in with the superuser you created.
- `http://127.0.0.1:8000/payments/` — the public payment page.

### Environment variables (`.env`)

| Variable | Purpose | Default |
|---|---|---|
| `DJANGO_SECRET_KEY` | Django secret key | insecure dev key — **set a real one in production** |
| `DJANGO_DEBUG` | Debug mode | `True` |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated allowed hosts | `localhost,127.0.0.1` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Needed if serving over HTTPS behind a proxy/tunnel | unset |
| `PAYHERO_REQUEST_TIMEOUT` | Timeout (seconds) for calls to PayHero | `30` |

**PayHero credentials are never put in `.env` or `settings.py`.** They are
entered by an admin at `/admin` (see below) and stored in the database,
exactly as you asked.

---

## 3. Configuring PayHero credentials (admin)

1. Log in to [app.payhero.co.ke](https://app.payhero.co.ke) and:
   - Create/verify your account and link a payment channel (Paybill, Till,
     or Bank) under **Payment Channels**. Note its **Channel ID**.
   - Under **Custom Integrations → Credentials**, generate an **API
     Username** and **API Password**.
2. In your Django admin (`/admin/payments/payherocredential/add/`), create a
   credential with:
   - **Label** — any name, e.g. "Production Till".
   - **API username / API password** — from step 1.
   - **Channel ID** — from step 1.
   - **Provider** — `m-pesa` (or `sasapay`).
   - **Credential ID** *(optional)* — only if you want branded STK prompts
     using your own Daraja app registered with PayHero.
   - **Callback base URL** — the public base URL of *this* Django site, no
     trailing slash, e.g. `https://pay.yourcompany.com`. The app appends
     `/payments/callback/` automatically when talking to PayHero.
   - **Is active** — check this box. Saving automatically unchecks any
     other credential, since only one is used at a time.
3. Save. The payment page will now accept payments using this credential.

### Local development and the callback URL

PayHero must be able to reach your callback URL over the public internet,
so `http://127.0.0.1:8000` will not work directly. For local testing:

- Use a tunnel such as `ngrok http 8000`, and set **Callback base URL** to
  the resulting `https://xxxx.ngrok-free.app` URL.
- Add that host to `DJANGO_ALLOWED_HOSTS` (and `DJANGO_CSRF_TRUSTED_ORIGINS`
  if serving HTTPS through the tunnel).
- Alternatively, don't worry about the webhook at all during testing — the
  status page also actively polls PayHero for the transaction status as a
  fallback, so payments still resolve even if the webhook can't reach you.

---

## 4. The payment page

`/payments/` — a form asking for name, phone number, and amount. On submit:

- The phone number is validated as a Kenyan MSISDN (`07xx…`, `01xx…`,
  `2547xx…`, `+2547xx…`) and normalized to `07xx…`/`01xx…` before being
  sent to PayHero.
- A `Transaction` row is created, PayHero's STK Push API is called, and the
  customer is redirected to a status page that polls until the payment
  succeeds, fails, or times out (~2 minutes of polling).

## 5. Viewing transactions

`/admin/payments/transaction/` lists every payment attempt with status,
amount, phone, M-Pesa receipt number, and the raw request/response payloads
for troubleshooting. Transactions are read-only in admin (created only
through the payment flow) but the record is fully visible for support and
reconciliation purposes.

---

## 6. Verifying against PayHero's live API

This app was built against PayHero's published STK Push documentation
(`POST https://backend.payhero.co.ke/api/v2/payments`, Basic Auth of
`api_username:api_password`, JSON body with `amount`, `phone_number`,
`channel_id`, `provider`, `external_reference`, `customer_name`,
`callback_url`). PayHero occasionally evolves field names or adds
parameters (e.g. `network_code` for SasaPay) — if you hit errors, check
the response body Claude/your logs capture in `Transaction.raw_init_response`
and `raw_callback_response`, and compare against the latest docs at
<https://docs.payhero.co.ke/>. All PayHero request/response handling lives
in `payments/services.py`, so updates are isolated to one file.

The `transaction-status` GET endpoint used as a fallback poll in
`services.get_transaction_status` should also be double-checked against
your PayHero dashboard/docs for your account type — if it 404s, the app
still works correctly via the `/payments/callback/` webhook alone; the
active poll is just a nice-to-have for local development.

---

## 7. Production checklist

- Set `DJANGO_DEBUG=False` and a strong `DJANGO_SECRET_KEY`.
- Set `DJANGO_ALLOWED_HOSTS` to your real domain(s).
- Serve over HTTPS (PayHero's callback should hit an HTTPS URL).
- Switch `DATABASES` in `settings.py` to Postgres/MySQL for anything beyond
  a demo (SQLite ships by default for simplicity).
- Run behind a real WSGI/ASGI server (gunicorn/uvicorn) + reverse proxy,
  not `manage.py runserver`.
- Restrict `/admin/` access (strong passwords, 2FA via a package like
  `django-otp` if handling real money, IP allowlisting if possible).
- Consider encrypting `api_password` at rest (e.g. with
  `django-cryptography` or a secrets manager) if your threat model requires
  it — it's stored as plain text in the DB by default here.

---

## 8. Quick reference: URLs

| URL | Purpose |
|---|---|
| `/` | Redirects to `/payments/` |
| `/payments/` | Public payment form |
| `/payments/status/<reference>/` | Status page after submitting payment |
| `/payments/api/status/<reference>/` | JSON status, polled by the status page |
| `/payments/callback/` | Webhook PayHero calls with payment results |
| `/admin/` | Django admin — configure credentials, view transactions |
