from  django import forms
from django.contrib.auth.models import User

class SignUpForm(forms.Form):
    firstname = forms.CharField(max_length=100)
    lastname = forms.CharField(max_length=100)
    username = forms.CharField(max_length=15)
    email = forms.EmailField()
    password = forms.CharField(max_length=32, widget = forms.PasswordInput)
    password_confirm = forms.CharField(max_length=32, widget = forms.PasswordInput, label="Confirm Password")


    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('password')
        password_confirm = cleaned_data.get('password_confirm')

        #check if the passwords match
        if password and password_confirm and password != password_confirm:
            raise forms.ValidationError("Passwords do not match")
        return cleaned_data

    def send_email(self):
        print(f"sending email from {self.cleaned_data} ['email']")