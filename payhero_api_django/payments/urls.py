from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path("", views.pay_view, name="pay"),
    path("status/<str:reference>/", views.status_view, name="status"),
    path("api/status/<str:reference>/", views.transaction_status_api, name="status_api"),
    path("callback/", views.payhero_callback, name="callback"),
]
