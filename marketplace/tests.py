import shutil
import tempfile
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from connections.models import ConnectionRequest
from notifications.models import Notification
from profiles.models import Profile

from .forms import ListingForm
from .models import Listing

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 32


def make_user(username):
    user = User.objects.create_user(username=username, email=f"{username}@bc.edu", password="pw")
    Profile.objects.create(user=user, class_year=2027, major="Economics")
    return user


def listing_data(**overrides):
    data = {
        "title": "Desk lamp",
        "category": Listing.FURNITURE,
        "condition": Listing.GOOD,
        "price": "15",
        "description": "Works great.",
    }
    data.update(overrides)
    return data


def photo_file():
    return {"photo": SimpleUploadedFile("lamp.png", PNG_BYTES, content_type="image/png")}


def make_listing(seller, **overrides):
    fields = {"title": "Desk lamp", "description": "d", "price": Decimal("15.00")}
    fields.update(overrides)
    return Listing.objects.create(seller=seller, **fields)


class ListingFormTests(TestCase):

    def test_price_accepts_dollar_signs_and_commas(self):
        form = ListingForm(data=listing_data(price="$1,200.50"), files=photo_file())
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["price"], Decimal("1200.50"))

    def test_zero_is_free(self):
        form = ListingForm(data=listing_data(price="0"), files=photo_file())
        self.assertTrue(form.is_valid(), form.errors)

    def test_bad_prices_rejected(self):
        for price in ["", "-5", "abc", "12.345", "100000", "nan"]:
            self.assertFalse(ListingForm(data=listing_data(price=price)).is_valid(), price)

    def test_blank_title_rejected(self):
        self.assertFalse(ListingForm(data=listing_data(title="   ")).is_valid())

    def test_photo_required(self):
        form = ListingForm(data=listing_data())
        self.assertFalse(form.is_valid())
        self.assertIn("photo", form.errors)

    def test_existing_photo_counts_when_editing(self):
        listing = Listing(title="Lamp", description="d", price=Decimal("5"), photo="listing_photos/lamp.png")
        self.assertTrue(ListingForm(data=listing_data(), instance=listing).is_valid())

    def test_fake_image_rejected(self):
        fake = SimpleUploadedFile("lamp.png", b"not an image")
        form = ListingForm(data=listing_data(), files={"photo": fake})
        self.assertFalse(form.is_valid())
        self.assertIn("photo", form.errors)


class MarketplacePageTests(TestCase):

    def setUp(self):
        self.seller = make_user("seller")
        self.buyer = make_user("buyer")
        self.client.force_login(self.buyer)

    def test_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("marketplace"))
        self.assertEqual(response.status_code, 302)

    def test_lists_available_and_pending_but_not_sold(self):
        make_listing(self.seller, title="Lamp")
        make_listing(self.seller, title="Chair", status=Listing.RESERVED, buyer=self.buyer)
        make_listing(self.seller, title="Bike", status=Listing.SOLD, buyer=self.buyer)
        response = self.client.get(reverse("marketplace"))
        self.assertContains(response, "Lamp")
        self.assertContains(response, "Chair")
        self.assertNotContains(response, "Bike")

    def test_category_and_search_filters(self):
        make_listing(self.seller, title="Econ textbook", category=Listing.TEXTBOOKS)
        make_listing(self.seller, title="Mini fridge", category=Listing.ELECTRONICS)
        response = self.client.get(reverse("marketplace"), {"category": "textbooks"})
        self.assertContains(response, "Econ textbook")
        self.assertNotContains(response, "Mini fridge")
        response = self.client.get(reverse("marketplace"), {"q": "fridge"})
        self.assertContains(response, "Mini fridge")
        self.assertNotContains(response, "Econ textbook")

    def test_navbar_has_marketplace_link(self):
        response = self.client.get(reverse("events"))
        self.assertContains(response, reverse("marketplace"))


class SellingTests(TestCase):

    def setUp(self):
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media)
        override = override_settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)
        self.seller = make_user("seller")
        self.other = make_user("other")
        self.client.force_login(self.seller)

    def test_create_listing(self):
        response = self.client.post(reverse("create_listing"), {**listing_data(price="$20"), **photo_file()})
        listing = Listing.objects.get()
        self.assertRedirects(response, reverse("listing_detail", args=[listing.id]))
        self.assertEqual(listing.seller, self.seller)
        self.assertEqual(listing.price, Decimal("20.00"))
        self.assertEqual(listing.status, Listing.AVAILABLE)

    def test_create_listing_without_photo_is_rejected(self):
        response = self.client.post(reverse("create_listing"), listing_data())
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Listing.objects.exists())

    def test_edit_own_listing(self):
        listing = make_listing(self.seller, photo="listing_photos/lamp.png")
        self.client.post(reverse("edit_listing", args=[listing.id]), listing_data(title="Better lamp"))
        listing.refresh_from_db()
        self.assertEqual(listing.title, "Better lamp")

    def test_cannot_edit_someone_elses_listing(self):
        listing = make_listing(self.other)
        response = self.client.post(reverse("edit_listing", args=[listing.id]), listing_data(title="Mine now"))
        self.assertEqual(response.status_code, 404)

    def test_cannot_edit_once_someone_buys(self):
        listing = make_listing(self.seller, status=Listing.RESERVED, buyer=self.other)
        response = self.client.get(reverse("edit_listing", args=[listing.id]))
        self.assertEqual(response.status_code, 404)

    def test_delete_own_listing(self):
        listing = make_listing(self.seller)
        response = self.client.post(reverse("listing_delete", args=[listing.id]))
        self.assertRedirects(response, reverse("profile"))
        self.assertFalse(Listing.objects.exists())

    def test_cannot_delete_someone_elses_listing(self):
        listing = make_listing(self.other)
        self.client.post(reverse("listing_delete", args=[listing.id]))
        self.assertTrue(Listing.objects.filter(id=listing.id).exists())

    def test_profile_shows_my_listings(self):
        make_listing(self.seller, title="My lamp")
        make_listing(self.other, title="Their couch")
        response = self.client.get(reverse("profile"))
        self.assertContains(response, "My listings")
        self.assertContains(response, "My lamp")
        self.assertNotContains(response, "Their couch")


class BuyingTests(TestCase):

    def setUp(self):
        self.seller = make_user("seller")
        self.buyer = make_user("buyer")
        self.third = make_user("third")
        self.listing = make_listing(self.seller)

    def buy(self, user):
        self.client.force_login(user)
        self.client.post(reverse("listing_buy", args=[self.listing.id]))
        self.listing.refresh_from_db()

    def test_buy_reserves_the_item(self):
        self.buy(self.buyer)
        self.assertEqual(self.listing.status, Listing.RESERVED)
        self.assertEqual(self.listing.buyer, self.buyer)

    def test_cannot_buy_your_own_item(self):
        self.buy(self.seller)
        self.assertEqual(self.listing.status, Listing.AVAILABLE)
        self.assertIsNone(self.listing.buyer)

    def test_second_buyer_cannot_take_it(self):
        self.buy(self.buyer)
        self.buy(self.third)
        self.assertEqual(self.listing.buyer, self.buyer)

    def test_buyer_can_cancel(self):
        self.buy(self.buyer)
        self.client.post(reverse("listing_cancel", args=[self.listing.id]))
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.AVAILABLE)
        self.assertIsNone(self.listing.buyer)

    def test_seller_marks_sold(self):
        self.buy(self.buyer)
        self.client.force_login(self.seller)
        self.client.post(reverse("listing_manage", args=[self.listing.id]), {"action": "sold"})
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.SOLD)
        self.assertIsNotNone(self.listing.sold_at)

    def test_seller_releases_buyer(self):
        self.buy(self.buyer)
        self.client.force_login(self.seller)
        self.client.post(reverse("listing_manage", args=[self.listing.id]), {"action": "release"})
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.AVAILABLE)
        self.assertIsNone(self.listing.buyer)

    def test_only_seller_can_mark_sold(self):
        self.buy(self.buyer)
        response = self.client.post(reverse("listing_manage", args=[self.listing.id]), {"action": "sold"})
        self.assertEqual(response.status_code, 404)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status, Listing.RESERVED)

    def test_sold_item_hidden_from_others(self):
        self.listing.status = Listing.SOLD
        self.listing.buyer = self.buyer
        self.listing.save()
        self.client.force_login(self.third)
        self.assertEqual(self.client.get(reverse("listing_detail", args=[self.listing.id])).status_code, 404)
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(reverse("listing_detail", args=[self.listing.id])).status_code, 200)

    def test_connected_buyer_sees_message_link(self):
        ConnectionRequest.objects.create(
            from_user=self.buyer, to_user=self.seller, status=ConnectionRequest.Status.ACCEPTED
        )
        self.buy(self.buyer)
        response = self.client.get(reverse("listing_detail", args=[self.listing.id]))
        self.assertContains(response, reverse("thread", args=[self.seller.id]))

    def test_unconnected_buyer_can_connect(self):
        self.buy(self.buyer)
        response = self.client.get(reverse("listing_detail", args=[self.listing.id]))
        self.assertContains(response, reverse("connection_send", args=[self.seller.id]))


class ListingPhotoTests(TestCase):

    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media)
        self.seller = make_user("seller")

    def test_photo_uploads_and_is_served_to_signed_in_students(self):
        with override_settings(MEDIA_ROOT=self.media):
            self.client.force_login(self.seller)
            self.client.post(
                reverse("create_listing"),
                {**listing_data(), "photo": SimpleUploadedFile("lamp.png", PNG_BYTES)},
            )
            listing = Listing.objects.get()
            self.assertTrue(listing.photo)

            response = self.client.get(reverse("listing_photo", args=[listing.id]))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "image/png")

            self.client.logout()
            response = self.client.get(reverse("listing_photo", args=[listing.id]))
            self.assertEqual(response.status_code, 302)


class ListingNotificationTests(TestCase):
    """Buying, confirming, cancelling and releasing each tell the other person."""

    def setUp(self):
        self.seller = make_user("seller")
        self.buyer = make_user("buyer")
        self.listing = make_listing(self.seller, title="Desk lamp")

    def alerts(self, user):
        return list(Notification.objects.filter(recipient=user).values_list("kind", flat=True))

    def buy(self):
        self.client.force_login(self.buyer)
        self.client.post(reverse("listing_buy", args=[self.listing.id]))

    def test_seller_told_when_someone_buys(self):
        self.buy()
        self.assertEqual(self.alerts(self.seller), [Notification.Kind.LISTING_CLAIMED])
        self.assertEqual(self.alerts(self.buyer), [])

    def test_buyer_told_when_sale_confirmed(self):
        self.buy()
        self.client.force_login(self.seller)
        self.client.post(reverse("listing_manage", args=[self.listing.id]), {"action": "sold"})
        self.assertEqual(self.alerts(self.buyer), [Notification.Kind.LISTING_SOLD])

    def test_seller_told_when_buyer_cancels(self):
        self.buy()
        self.client.post(reverse("listing_cancel", args=[self.listing.id]))
        self.assertIn(Notification.Kind.LISTING_RELEASED, self.alerts(self.seller))
        self.assertEqual(self.alerts(self.buyer), [])

    def test_buyer_told_when_seller_releases(self):
        self.buy()
        self.client.force_login(self.seller)
        self.client.post(reverse("listing_manage", args=[self.listing.id]), {"action": "release"})
        self.assertEqual(self.alerts(self.buyer), [Notification.Kind.LISTING_RELEASED])

    def test_alerts_removed_when_listing_deleted(self):
        self.buy()
        self.client.force_login(self.seller)
        self.client.post(reverse("listing_manage", args=[self.listing.id]), {"action": "release"})
        self.client.post(reverse("listing_delete", args=[self.listing.id]))
        self.assertFalse(Notification.objects.exists())


class ListingPaymentTests(TestCase):
    """The buyer of a pending item gets Venmo and Cash App buttons for the seller."""

    def setUp(self):
        self.seller = make_user("seller")
        self.buyer = make_user("buyer")
        self.third = make_user("third")
        Profile.objects.filter(user=self.seller).update(venmo_username="seller-v", cashapp_tag="sellercash")
        self.listing = make_listing(self.seller, price=Decimal("40.00"))

    def page(self, user):
        self.client.force_login(user)
        return self.client.get(reverse("listing_detail", args=[self.listing.id]))

    def test_buyer_sees_pay_buttons(self):
        self.client.force_login(self.buyer)
        self.client.post(reverse("listing_buy", args=[self.listing.id]))
        response = self.page(self.buyer)
        self.assertContains(response, "https://venmo.com/seller-v?txn=pay&amp;amount=40.00")
        self.assertContains(response, "https://cash.app/$sellercash/40.00")

    def test_others_never_see_seller_handles(self):
        self.assertNotContains(self.page(self.third), "seller-v")
        self.client.force_login(self.buyer)
        self.client.post(reverse("listing_buy", args=[self.listing.id]))
        self.assertNotContains(self.page(self.third), "seller-v")

    def test_no_pay_buttons_for_free_items(self):
        self.listing.price = Decimal("0")
        self.listing.save()
        self.client.force_login(self.buyer)
        self.client.post(reverse("listing_buy", args=[self.listing.id]))
        self.assertNotContains(self.page(self.buyer), "venmo.com")