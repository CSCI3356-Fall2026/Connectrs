from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models


class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    class_year = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1900), MaxValueValidator(2100)]
    )
    major = models.CharField(max_length=100)
    second_major = models.CharField(max_length=100, blank=True)
    bio = models.TextField(max_length=500, blank=True)
    photo = models.ImageField(upload_to="profile_photos/", blank=True)
