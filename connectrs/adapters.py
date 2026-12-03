import logging

from django.contrib import messages
from django.shortcuts import redirect
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter

ALLOWED_DOMAIN = "bc.edu"
logger = logging.getLogger("allauth.connectrs")


class BCOnlyAdapter(DefaultSocialAccountAdapter):
    """Only lets in Google accounts hosted on bc.edu."""

    def pre_social_login(self, request, sociallogin):
        data = sociallogin.account.extra_data
        email = (data.get("email") or "").lower()
        is_bc = data.get("hd") == ALLOWED_DOMAIN and email.endswith("@" + ALLOWED_DOMAIN)

        if not data.get("email_verified") or not is_bc:
            messages.error(request, "Please sign in with your @bc.edu account.")
            raise ImmediateHttpResponse(redirect("home"))

    def on_authentication_error(self, request, provider, error=None, exception=None, extra_context=None):
        # Sign-in failures end on allauth's generic error page with no details.
        # Write the real reason to the logs so it can be found in Render's Logs tab.
        logger.error(
            "Sign-in failed for provider=%s error=%s",
            getattr(provider, "id", provider),
            error,
            exc_info=exception,
        )
        return super().on_authentication_error(
            request, provider, error=error, exception=exception, extra_context=extra_context
        )
