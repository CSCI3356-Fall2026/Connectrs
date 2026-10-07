from django.contrib import messages
from django.shortcuts import redirect
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter

ALLOWED_DOMAIN = "bc.edu"


class BCOnlyAdapter(DefaultSocialAccountAdapter):
    def pre_social_login(self, request, sociallogin):
        data = sociallogin.account.extra_data
        if data.get("hd") != ALLOWED_DOMAIN or not data.get("email_verified"):
            messages.error(request, "Please sign in with your @bc.edu account.")
            raise ImmediateHttpResponse(redirect("home"))