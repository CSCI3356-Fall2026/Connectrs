from django.contrib import messages
from django.shortcuts import redirect
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter

ALLOWED_DOMAIN = "bc.edu"


class BCOnlyAdapter(DefaultSocialAccountAdapter):
    """Only lets in Google accounts hosted on bc.edu."""

    def pre_social_login(self, request, sociallogin):
        data = sociallogin.account.extra_data
        email = (data.get("email") or "").lower()
        is_bc = data.get("hd") == ALLOWED_DOMAIN and email.endswith("@" + ALLOWED_DOMAIN)

        if not data.get("email_verified") or not is_bc:
            messages.error(request, "Please sign in with your @bc.edu account.")
            raise ImmediateHttpResponse(redirect("home"))
