import re

from django import forms


class PaymentForm(forms.Form):
    customer_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(
            attrs={"placeholder": "Full name", "class": "form-input", "autocomplete": "name"}
        ),
    )
    phone_number = forms.CharField(
        max_length=15,
        widget=forms.TextInput(
            attrs={
                "placeholder": "07XXXXXXXX",
                "class": "form-input",
                "inputmode": "tel",
                "autocomplete": "tel",
            }
        ),
    )
    amount = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=1,
        widget=forms.NumberInput(
            attrs={"placeholder": "Amount (KES)", "class": "form-input", "step": "1"}
        ),
    )

    def clean_phone_number(self):
        phone = self.cleaned_data["phone_number"].strip().replace(" ", "")
        pattern = r"^(?:\+254|254|0)(7|1)\d{8}$"
        if not re.match(pattern, phone):
            raise forms.ValidationError(
                "Enter a valid Safaricom/Kenyan phone number, e.g. 0712345678."
            )
        return phone
