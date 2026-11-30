from django.conf import settings
from django.db import models


class Listing(models.Model):
    """Something a student is selling. Payment happens in person between the two
    students. The site only tracks who claimed the item and whether it sold."""

    TEXTBOOKS = "TEXTBOOKS"
    FURNITURE = "FURNITURE"
    ELECTRONICS = "ELECTRONICS"
    CLOTHING = "CLOTHING"
    TICKETS = "TICKETS"
    OTHER = "OTHER"

    CATEGORIES = [
        (TEXTBOOKS, "Textbooks"),
        (FURNITURE, "Furniture"),
        (ELECTRONICS, "Electronics"),
        (CLOTHING, "Clothing"),
        (TICKETS, "Tickets"),
        (OTHER, "Other"),
    ]

    NEW = "NEW"
    LIKE_NEW = "LIKE_NEW"
    GOOD = "GOOD"
    FAIR = "FAIR"

    CONDITIONS = [
        (NEW, "New"),
        (LIKE_NEW, "Like new"),
        (GOOD, "Good"),
        (FAIR, "Fair"),
    ]

    # Available: anyone can buy it. Reserved: a buyer claimed it and the seller
    # hasn't confirmed yet. Sold: the seller confirmed the sale.
    AVAILABLE = "AVAILABLE"
    RESERVED = "RESERVED"
    SOLD = "SOLD"

    STATUS_CHOICES = [
        (AVAILABLE, "Available"),
        (RESERVED, "Pending sale"),
        (SOLD, "Sold"),
    ]

    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="listings",
    )

    # Set when someone buys it. Cleared if the sale falls through.
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="purchases",
    )

    title = models.CharField(max_length=100)
    description = models.TextField(max_length=2000)
    price = models.DecimalField(max_digits=6, decimal_places=2)
    category = models.CharField(max_length=20, choices=CATEGORIES, default=OTHER)
    condition = models.CharField(max_length=20, choices=CONDITIONS, default=GOOD)

    # Stored in the private media folder and only served to signed-in students
    # through marketplace/<id>/photo/.
    photo = models.FileField(upload_to="listing_photos/%Y/%m/", blank=True, null=True)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=AVAILABLE)
    created_at = models.DateTimeField(auto_now_add=True)
    reserved_at = models.DateTimeField(null=True, blank=True)
    sold_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_free(self):
        return self.price == 0

    def __str__(self):
        return self.title