from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import ConnectionRequest, Message

User = get_user_model()


class ConnectionFlowTests(TestCase):
    def setUp(self):
        self.me = User.objects.create_user("me", first_name="Test", last_name="User")
        self.casey = User.objects.create_user("casey", first_name="Casey", last_name="Nguyen")
        self.stranger = User.objects.create_user("stranger", first_name="Sam", last_name="Lee")
        self.client.force_login(self.me)

    def test_pages_load(self):
        self.assertEqual(self.client.get(reverse("connections")).status_code, 200)
        self.assertEqual(self.client.get(reverse("inbox")).status_code, 200)

    def test_send_then_accept(self):
        self.client.post(reverse("connection_send", args=[self.casey.id]))
        req = ConnectionRequest.objects.get(from_user=self.me, to_user=self.casey)
        self.assertEqual(req.status, "pending")

        self.client.force_login(self.casey)
        self.client.post(reverse("connection_respond", args=[req.id, "accept"]))
        self.assertTrue(ConnectionRequest.are_connected(self.me, self.casey))

    def test_cannot_accept_a_request_sent_to_someone_else(self):
        req = ConnectionRequest.objects.create(from_user=self.casey, to_user=self.stranger)
        response = self.client.post(reverse("connection_respond", args=[req.id, "accept"]))
        self.assertEqual(response.status_code, 404)
        req.refresh_from_db()
        self.assertEqual(req.status, "pending")

    def test_cancel_sent_request(self):
        req = ConnectionRequest.objects.create(from_user=self.me, to_user=self.casey)
        self.client.post(reverse("connection_respond", args=[req.id, "cancel"]))
        self.assertFalse(ConnectionRequest.objects.filter(id=req.id).exists())

    def test_can_only_message_connections(self):
        response = self.client.post(reverse("thread", args=[self.stranger.id]), {"body": "hi"})
        self.assertEqual(response.status_code, 404)
        self.assertFalse(Message.objects.exists())

    def test_send_message_and_mark_read(self):
        ConnectionRequest.objects.create(from_user=self.casey, to_user=self.me, status="accepted")
        Message.objects.create(sender=self.casey, recipient=self.me, body="Logan on Friday?")

        self.client.post(reverse("thread", args=[self.casey.id]), {"body": "Yes!"}, follow=True)
        self.assertTrue(Message.objects.filter(sender=self.me, body="Yes!").exists())
        self.assertFalse(Message.objects.filter(recipient=self.me, read_at__isnull=True).exists())

    def test_search_by_class_year(self):
        from profiles.models import Profile
        Profile.objects.create(user=self.casey, class_year=2027, major="Economics")
        ConnectionRequest.objects.create(from_user=self.casey, to_user=self.me)
        response = self.client.get(reverse("connections"), {"q": "27"})
        self.assertContains(response, "Casey Nguyen")
