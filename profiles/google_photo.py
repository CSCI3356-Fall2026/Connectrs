"""Copy a student's Google profile picture into their Connectrs profile.

Google gives us the student's name, email and a picture URL when they sign in. It does not
know their class year or major, so those still come from the profile form."""
import logging
from urllib.parse import urlparse

import requests
from django.core.files.base import ContentFile

from events.forms import MAX_PHOTO_BYTES, _has_image_signature

logger = logging.getLogger(__name__)

# Only fetch from Google's own image servers
GOOGLE_PHOTO_HOSTS = ("googleusercontent.com",)
CONTENT_TYPES = {"image/jpeg": "jpeg", "image/png": "png", "image/gif": "gif", "image/webp": "webp"}


def google_picture_url(user):
    """The picture URL from the student's Google account, or "" if there isn't one."""
    from allauth.socialaccount.models import SocialAccount

    account = SocialAccount.objects.filter(user=user, provider="google").first()
    url = (account.extra_data.get("picture") if account else "") or ""
    parts = urlparse(url)
    host = parts.hostname or ""
    if parts.scheme != "https" or not any(host == h or host.endswith("." + h) for h in GOOGLE_PHOTO_HOSTS):
        return ""
    return url


def import_google_photo(profile):
    """Save the Google picture as the profile photo. Returns True if it worked.
    Any failure (no picture, network error, odd file) just leaves the default avatar."""
    url = google_picture_url(profile.user)
    if not url:
        return False
    try:
        response = requests.get(url, timeout=5, stream=True)
        response.raise_for_status()
        kind = CONTENT_TYPES.get(response.headers.get("Content-Type", "").split(";")[0].strip())
        if kind is None:
            return False
        data = response.raw.read(MAX_PHOTO_BYTES + 1, decode_content=True)
    except requests.RequestException:
        logger.warning("Couldn't download the Google photo for user %s", profile.user_id)
        return False
    if len(data) > MAX_PHOTO_BYTES or not _has_image_signature(data[:12], kind):
        return False
    profile.photo.save(f"profile.{kind}", ContentFile(data), save=True)
    return True
