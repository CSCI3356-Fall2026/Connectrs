import io
import os
import shutil
import tempfile
from datetime import time, timedelta
from types import SimpleNamespace

from allauth.core.exceptions import ImmediateHttpResponse
from PIL import Image
from django.contrib import admin
from django.contrib.auth.models import User
from django.contrib.messages.storage.fallback import FallbackStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from connectrs.adapters import BCOnlyAdapter
from events.forms import EventForm
from events.models import Event
from .forms import ClubRequestForm, MAX_DOCUMENT_BYTES
from .models import Club, ClubInvite, ClubMembership, ClubRequest


def pdf(name="proof.pdf", size=None):
    content = b"%PDF-1.4 test" if size is None else b"x" * size
    return SimpleUploadedFile(name, content, content_type="application/pdf")


def club_form_data(**overrides):
    data = {
        "club_name": "Boston College Computer Science Society",
        "explanation": "I'm on the eboard.",
    }
    data.update(overrides)
    return data


def event_data(**overrides):
    data = {
        "event_type": Event.SOCIAL,
        "title": "Hack night",
        "description": "d",
        "date": (timezone.localdate() + timedelta(days=7)).isoformat(),
        "time": "19:00",
        "location": "Stokes",
        "ride_setting": Event.NO_RIDES,
    }
    data.update(overrides)
    return data


class ClubTestMixin:

    def setUp(self):
        self.tmp_media = tempfile.mkdtemp()
        self.media_override = override_settings(MEDIA_ROOT=self.tmp_media)
        self.media_override.enable()
        self.addCleanup(self.media_override.disable)
        self.addCleanup(shutil.rmtree, self.tmp_media, True)

        self.student = User.objects.create_user("student", email="student@bc.edu", password="pw-123456")

    def pending_request(self, name="BC CS Society"):
        return ClubRequest.objects.create(
            requester=self.student, club_name=name, document=pdf(),
        )


class ClubRequestFormTests(ClubTestMixin, TestCase):

    def test_valid_request(self):
        form = ClubRequestForm(data=club_form_data(), files={"document": pdf()})
        self.assertTrue(form.is_valid(), form.errors)

    def test_club_email_field_is_gone(self):
        form = ClubRequestForm()
        self.assertNotIn("club_email", form.fields)

    def test_duplicate_pending_or_approved_rejected(self):
        ClubRequest.objects.create(requester=self.student, club_name="boston college computer science society")
        form = ClubRequestForm(data=club_form_data(), files={"document": pdf()})
        self.assertFalse(form.is_valid())
        self.assertIn("club_name", form.errors)

    def test_denied_request_can_be_resubmitted(self):
        ClubRequest.objects.create(
            requester=self.student, club_name="Boston College Computer Science Society",
            status=ClubRequest.DENIED,
        )
        form = ClubRequestForm(data=club_form_data(), files={"document": pdf()})
        self.assertTrue(form.is_valid(), form.errors)

    def test_existing_club_rejected(self):
        Club.objects.create(name="Boston College Computer Science Society")
        form = ClubRequestForm(data=club_form_data(), files={"document": pdf()})
        self.assertFalse(form.is_valid())
        self.assertIn("club_name", form.errors)

    def test_document_is_required(self):
        form = ClubRequestForm(data=club_form_data(), files={})
        self.assertFalse(form.is_valid())
        self.assertIn("document", form.errors)

    def test_document_type_checked(self):
        form = ClubRequestForm(data=club_form_data(), files={"document": pdf("notes.exe")})
        self.assertFalse(form.is_valid())
        self.assertIn("document", form.errors)

    def test_document_size_checked(self):
        too_big = pdf("big.pdf", size=MAX_DOCUMENT_BYTES + 1)
        form = ClubRequestForm(data=club_form_data(), files={"document": too_big})
        self.assertFalse(form.is_valid())
        self.assertIn("document", form.errors)


class ClubRequestViewTests(ClubTestMixin, TestCase):

    def test_requires_login(self):
        response = self.client.get(reverse("request_club"))
        self.assertEqual(response.status_code, 302)

    def test_non_bc_user_cannot_request(self):
        outsider = User.objects.create_user("outsider", email="someone@gmail.com")
        self.client.force_login(outsider)
        response = self.client.get(reverse("request_club"))
        self.assertEqual(response.status_code, 403)

    def test_student_sees_form(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("request_club"))
        self.assertContains(response, 'enctype="multipart/form-data"')

    def test_submit_stores_request_privately(self):
        self.client.force_login(self.student)
        response = self.client.post(reverse("request_club"), {
            **club_form_data(), "document": pdf(),
        })
        self.assertRedirects(response, reverse("club_request_sent"))
        club_request = ClubRequest.objects.get()
        self.assertEqual(club_request.requester, self.student)
        self.assertEqual(club_request.status, ClubRequest.PENDING)
        self.assertTrue(os.path.exists(os.path.join(self.tmp_media, club_request.document.name)))

    def test_document_not_served_publicly(self):
        self.client.force_login(self.student)
        self.client.post(reverse("request_club"), {**club_form_data(), "document": pdf()})
        club_request = ClubRequest.objects.get()
        response = self.client.get("/" + "private_media/" + club_request.document.name)
        self.assertEqual(response.status_code, 404)

    def test_profile_links_to_request_form(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("profile"))
        self.assertContains(response, reverse("request_club"))


class ClubDocumentAccessTests(ClubTestMixin, TestCase):

    def setUp(self):
        super().setUp()
        self.club_request = self.pending_request()
        self.url = reverse("club_document", args=[self.club_request.id])

    def test_students_cannot_download(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_staff_can_download(self):
        staff = User.objects.create_user("staff", email="staff@bc.edu", is_staff=True)
        self.client.force_login(staff)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])


class ClubAdminDecisionTests(ClubTestMixin, TestCase):

    def setUp(self):
        super().setUp()
        self.admin_user = User.objects.create_superuser("admin", "admin@bc.edu", "pw-123456")
        self.client.force_login(self.admin_user)
        self.club_request = self.pending_request(name="BCCSS")
        self.doc_path = os.path.join(self.tmp_media, self.club_request.document.name)

    def act(self, action):
        return self.client.post(
            reverse("admin:clubs_clubrequest_changelist"),
            {"action": action, "_selected_action": [self.club_request.pk]},
            follow=True,
        )

    def test_approve_creates_club_with_requester_as_manager(self):
        self.act("approve_requests")
        club = Club.objects.get(name="BCCSS")
        self.assertIn(self.student, club.managers.all())
        self.club_request.refresh_from_db()
        self.assertEqual(self.club_request.status, ClubRequest.APPROVED)
        self.assertEqual(self.club_request.decided_by, self.admin_user)
        self.assertIsNotNone(self.club_request.decided_at)

    def test_approve_deletes_document(self):
        self.assertTrue(os.path.exists(self.doc_path))
        self.act("approve_requests")
        self.club_request.refresh_from_db()
        self.assertFalse(self.club_request.document)
        self.assertFalse(os.path.exists(self.doc_path))

    def test_approve_adds_requester_to_existing_club(self):
        other = User.objects.create_user("other", email="other@bc.edu")
        club = Club.objects.create(name="bccss")
        club.managers.add(other)
        self.act("approve_requests")
        club.refresh_from_db()
        self.assertEqual(Club.objects.count(), 1)
        self.assertEqual(set(club.managers.all()), {other, self.student})

    def test_deny_creates_no_club(self):
        self.act("deny_requests")
        self.club_request.refresh_from_db()
        self.assertEqual(self.club_request.status, ClubRequest.DENIED)
        self.assertFalse(Club.objects.exists())
        self.assertFalse(os.path.exists(self.doc_path))

    def test_decided_request_cannot_be_decided_again(self):
        self.act("approve_requests")
        self.act("deny_requests")
        self.club_request.refresh_from_db()
        self.assertEqual(self.club_request.status, ClubRequest.APPROVED)

    def test_admin_cannot_edit_requests_directly(self):
        model_admin = admin.site._registry[ClubRequest]
        self.assertFalse(model_admin.has_change_permission(None))
        self.assertFalse(model_admin.has_add_permission(None))

    def test_admin_can_manage_club_managers(self):
        club = Club.objects.create(name="Some Club")
        self.assertIn(Club, admin.site._registry)
        self.client.post(reverse("admin:clubs_club_change", args=[club.pk]), {
            "name": "Some Club", "status": Club.ACTIVE, "join_policy": Club.OPEN,
            "managers": [self.student.pk],
        })
        self.assertEqual(list(club.managers.all()), [self.student])


class SignInTests(ClubTestMixin, TestCase):

    def setUp(self):
        super().setUp()
        self.adapter = BCOnlyAdapter(None)

    def login(self, extra):
        request = RequestFactory().get("/")
        request.session = {}
        request._messages = FallbackStorage(request)
        sociallogin = SimpleNamespace(
            account=SimpleNamespace(extra_data=extra),
            is_existing=False,
            user=None,
        )
        self.adapter.pre_social_login(request, sociallogin)

    def test_bc_student_allowed(self):
        self.login({"email": "student@bc.edu", "hd": "bc.edu", "email_verified": True})

    def test_bc_email_is_case_insensitive(self):
        self.login({"email": "Student@BC.edu", "hd": "bc.edu", "email_verified": True})

    def test_personal_gmail_rejected(self):
        with self.assertRaises(ImmediateHttpResponse):
            self.login({"email": "someone@gmail.com", "email_verified": True})

    def test_club_gmail_rejected_even_with_approved_club(self):
        Club.objects.create(name="BCCSS")
        with self.assertRaises(ImmediateHttpResponse):
            self.login({"email": "bccss@gmail.com", "email_verified": True})

    def test_unverified_email_rejected(self):
        with self.assertRaises(ImmediateHttpResponse):
            self.login({"email": "student@bc.edu", "hd": "bc.edu", "email_verified": False})

    def test_missing_hosted_domain_rejected(self):
        with self.assertRaises(ImmediateHttpResponse):
            self.login({"email": "student@bc.edu", "email_verified": True})


class ClubPostingTests(ClubTestMixin, TestCase):

    def setUp(self):
        super().setUp()
        self.club = Club.objects.create(name="BC CS Society")
        self.club.managers.add(self.student)
        self.outsider = User.objects.create_user("other", email="other@bc.edu")

    def test_manager_sees_their_clubs_in_form(self):
        form = EventForm(user=self.student)
        self.assertIn("club", form.fields)
        self.assertEqual(list(form.fields["club"].queryset), [self.club])

    def test_user_without_clubs_has_no_club_field(self):
        form = EventForm(user=self.outsider)
        self.assertNotIn("club", form.fields)

    def test_no_user_has_no_club_field(self):
        form = EventForm(data=event_data())
        self.assertNotIn("club", form.fields)

    def test_manager_can_post_as_club(self):
        self.client.force_login(self.student)
        self.client.post(reverse("create_event"), event_data(club=self.club.pk))
        event = Event.objects.get(title="Hack night")
        self.assertEqual(event.creator, self.student)
        self.assertEqual(event.club, self.club)

    def test_cannot_post_as_club_you_do_not_manage(self):
        other_club = Club.objects.create(name="Other Club")
        self.client.force_login(self.student)
        response = self.client.post(reverse("create_event"), event_data(club=other_club.pk))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Event.objects.exists())

    def test_posting_as_yourself_leaves_club_empty(self):
        self.client.force_login(self.student)
        self.client.post(reverse("create_event"), event_data())
        self.assertIsNone(Event.objects.get(title="Hack night").club)

    def test_feed_and_detail_show_club_name(self):
        event = Event.objects.create(
            title="Club meeting", description="d", event_type=Event.SOCIAL,
            date=timezone.localdate() + timedelta(days=5), time=time(18, 0),
            location="Stokes", creator=self.student, club=self.club,
        )
        self.assertContains(self.client.get(reverse("events")), "Posted by BC CS Society")
        self.assertContains(self.client.get(reverse("event_detail", args=[event.id])), "BC CS Society")

    def test_manager_can_rsvp_personally(self):
        event = Event.objects.create(
            title="Club meeting", description="d", event_type=Event.SOCIAL,
            date=timezone.localdate() + timedelta(days=5), time=time(18, 0),
            location="Stokes", creator=self.outsider, club=self.club,
        )
        self.client.force_login(self.student)
        self.client.post(reverse("event_rsvp", args=[event.id]), {"action": "join"})
        self.assertTrue(event.rsvps.filter(user=self.student).exists())

    def test_student_without_profile_still_sent_to_setup(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("home"))
        self.assertRedirects(response, reverse("profile"))


class ClubCreationTests(ClubTestMixin, TestCase):

    def test_request_creates_pending_club_with_requester_as_ambassador(self):
        self.client.force_login(self.student)
        self.client.post(reverse("request_club"), {
            "club_name": "Ski Club", "document": pdf(),
        })
        club = Club.objects.get(name="Ski Club")
        self.assertEqual(club.status, Club.PENDING)
        self.assertEqual(list(club.managers.all()), [self.student])
        self.assertEqual(ClubRequest.objects.get().club, club)

    def test_pending_club_is_not_listed(self):
        Club.objects.create(name="Hidden", status=Club.PENDING)
        self.client.force_login(self.student)
        self.assertNotContains(self.client.get(reverse("club_list")), "Hidden")

    def test_denying_removes_pending_club_and_frees_name(self):
        self.client.force_login(self.student)
        self.client.post(reverse("request_club"), {"club_name": "Ski Club", "document": pdf()})
        admin_user = User.objects.create_superuser("admin", "admin@bc.edu", "pw-123456")
        self.client.force_login(admin_user)
        request_obj = ClubRequest.objects.get()
        self.client.post(reverse("admin:clubs_clubrequest_changelist"), {
            "action": "deny_requests", "_selected_action": [request_obj.pk],
        })
        self.assertFalse(Club.objects.filter(name="Ski Club").exists())

    def test_approving_activates_club(self):
        self.client.force_login(self.student)
        self.client.post(reverse("request_club"), {"club_name": "Ski Club", "document": pdf()})
        admin_user = User.objects.create_superuser("admin", "admin@bc.edu", "pw-123456")
        self.client.force_login(admin_user)
        request_obj = ClubRequest.objects.get()
        self.client.post(reverse("admin:clubs_clubrequest_changelist"), {
            "action": "approve_requests", "_selected_action": [request_obj.pk],
        })
        self.assertEqual(Club.objects.get(name="Ski Club").status, Club.ACTIVE)


class ClubMembershipTests(ClubTestMixin, TestCase):

    def setUp(self):
        super().setUp()
        self.ambassador = User.objects.create_user("amb", email="amb@bc.edu")
        self.club = Club.objects.create(name="Chess Club", join_policy=Club.REQUEST)
        self.club.managers.add(self.ambassador)
        self.joiner = User.objects.create_user("joiner", email="joiner@bc.edu")

    def test_request_policy_creates_pending_join_request(self):
        self.client.force_login(self.joiner)
        self.client.post(reverse("club_join", args=[self.club.id]))
        membership = ClubMembership.objects.get(club=self.club, user=self.joiner)
        self.assertEqual(membership.status, ClubMembership.REQUESTED)

    def test_open_policy_joins_immediately(self):
        self.club.join_policy = Club.OPEN
        self.club.save()
        self.client.force_login(self.joiner)
        self.client.post(reverse("club_join", args=[self.club.id]))
        self.assertEqual(
            ClubMembership.objects.get(club=self.club, user=self.joiner).status,
            ClubMembership.MEMBER,
        )

    def test_joining_twice_creates_one_membership(self):
        self.client.force_login(self.joiner)
        self.client.post(reverse("club_join", args=[self.club.id]))
        self.client.post(reverse("club_join", args=[self.club.id]))
        self.assertEqual(ClubMembership.objects.filter(club=self.club, user=self.joiner).count(), 1)

    def test_cannot_join_pending_club(self):
        pending = Club.objects.create(name="Pending", status=Club.PENDING)
        self.client.force_login(self.joiner)
        response = self.client.post(reverse("club_join", args=[pending.id]))
        self.assertEqual(response.status_code, 404)

    def test_ambassador_accepts_and_declines(self):
        accept = ClubMembership.objects.create(club=self.club, user=self.joiner, status=ClubMembership.REQUESTED)
        other = User.objects.create_user("other", email="other@bc.edu")
        decline = ClubMembership.objects.create(club=self.club, user=other, status=ClubMembership.REQUESTED)
        self.client.force_login(self.ambassador)
        self.client.post(reverse("club_manage", args=[self.club.id]), {"action": "accept", "membership_id": accept.id})
        self.client.post(reverse("club_manage", args=[self.club.id]), {"action": "decline", "membership_id": decline.id})
        accept.refresh_from_db()
        self.assertEqual(accept.status, ClubMembership.MEMBER)
        self.assertFalse(ClubMembership.objects.filter(pk=decline.pk).exists())

    def test_ambassador_removes_member(self):
        membership = ClubMembership.objects.create(club=self.club, user=self.joiner, status=ClubMembership.MEMBER)
        self.client.force_login(self.ambassador)
        self.client.post(reverse("club_manage", args=[self.club.id]), {"action": "remove", "membership_id": membership.id})
        self.assertFalse(ClubMembership.objects.filter(pk=membership.pk).exists())

    def test_member_cannot_manage(self):
        membership = ClubMembership.objects.create(club=self.club, user=self.joiner, status=ClubMembership.MEMBER)
        self.client.force_login(self.joiner)
        response = self.client.post(reverse("club_manage", args=[self.club.id]), {"action": "remove", "membership_id": membership.id})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(ClubMembership.objects.filter(pk=membership.pk).exists())

    def test_ambassador_changes_join_policy(self):
        self.client.force_login(self.ambassador)
        self.client.post(reverse("club_manage", args=[self.club.id]), {"action": "policy", "join_policy": Club.OPEN})
        self.club.refresh_from_db()
        self.assertEqual(self.club.join_policy, Club.OPEN)

    def test_leave_removes_membership(self):
        ClubMembership.objects.create(club=self.club, user=self.joiner, status=ClubMembership.MEMBER)
        self.client.force_login(self.joiner)
        self.client.post(reverse("club_leave", args=[self.club.id]))
        self.assertFalse(ClubMembership.objects.filter(club=self.club, user=self.joiner).exists())

    def test_detail_shows_manager_tools_only_to_ambassadors(self):
        url = reverse("club_detail", args=[self.club.id])
        self.client.force_login(self.joiner)
        self.assertNotContains(self.client.get(url), "Ambassador tools")
        self.client.force_login(self.ambassador)
        self.assertContains(self.client.get(url), "Ambassador tools")


class ClubWithdrawTests(ClubTestMixin, TestCase):

    def submit_request(self, name="Boston College Computer Science Society"):
        self.client.force_login(self.student)
        self.client.post(reverse("request_club"), {
            **club_form_data(club_name=name), "document": pdf(),
        })
        return ClubRequest.objects.get(club_name=name)

    def test_requester_can_withdraw_pending_club(self):
        club_request = self.submit_request()
        club_id = club_request.club_id
        document_path = os.path.join(self.tmp_media, club_request.document.name)
        self.assertTrue(os.path.exists(document_path))

        response = self.client.post(reverse("club_withdraw", args=[club_id]))

        self.assertRedirects(response, reverse("club_list"))
        self.assertFalse(Club.objects.filter(id=club_id).exists())
        self.assertFalse(ClubRequest.objects.exists())
        self.assertFalse(os.path.exists(document_path))

    def test_withdraw_frees_the_name(self):
        club_request = self.submit_request()
        self.client.post(reverse("club_withdraw", args=[club_request.club_id]))

        response = self.client.post(reverse("request_club"), {
            **club_form_data(), "document": pdf(),
        })
        self.assertRedirects(response, reverse("club_request_sent"))

    def test_other_user_cannot_withdraw(self):
        club_request = self.submit_request()
        other = User.objects.create_user("other", email="other@bc.edu", password="pw-123456")
        self.client.force_login(other)

        response = self.client.post(reverse("club_withdraw", args=[club_request.club_id]))

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Club.objects.filter(id=club_request.club_id).exists())
        self.assertTrue(ClubRequest.objects.filter(pk=club_request.pk).exists())

    def test_active_club_cannot_be_withdrawn(self):
        club_request = self.submit_request()
        Club.objects.filter(id=club_request.club_id).update(status=Club.ACTIVE)
        self.client.force_login(self.student)

        response = self.client.post(reverse("club_withdraw", args=[club_request.club_id]))

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Club.objects.filter(id=club_request.club_id).exists())

    def test_withdraw_requires_post(self):
        club_request = self.submit_request()
        self.client.force_login(self.student)

        response = self.client.get(reverse("club_withdraw", args=[club_request.club_id]))

        self.assertEqual(response.status_code, 405)
        self.assertTrue(Club.objects.filter(id=club_request.club_id).exists())

    def test_withdraw_button_shown_to_requester(self):
        club_request = self.submit_request()
        url = reverse("club_detail", args=[club_request.club_id])
        self.client.force_login(self.student)
        self.assertContains(self.client.get(url), "Withdraw request")

        # Pending clubs are hidden from everyone who isn't a manager
        other = User.objects.create_user("other", email="other@bc.edu", password="pw-123456")
        self.client.force_login(other)
        self.assertEqual(self.client.get(url).status_code, 404)


class ProfileClubCardTests(ClubTestMixin, TestCase):

    def test_ambassador_sees_club_with_manage_button(self):
        club = Club.objects.create(name="Hiking Club", status=Club.ACTIVE)
        club.managers.add(self.student)
        self.client.force_login(self.student)

        response = self.client.get(reverse("profile"))

        self.assertContains(response, "Hiking Club")
        self.assertContains(response, reverse("club_detail", args=[club.id]))
        self.assertContains(response, "Manage")

    def test_pending_club_shows_status(self):
        self.submit_for_profile()
        self.client.force_login(self.student)

        response = self.client.get(reverse("profile"))

        self.assertContains(response, "Boston College Computer Science Society")
        self.assertContains(response, "Pending")

    def test_non_ambassador_sees_empty_state_and_request_button(self):
        self.client.force_login(self.student)

        response = self.client.get(reverse("profile"))

        self.assertContains(response, "You don't run a club yet.")
        self.assertContains(response, reverse("request_club"))

    def submit_for_profile(self):
        self.client.force_login(self.student)
        self.client.post(reverse("request_club"), {
            **club_form_data(), "document": pdf(),
        })

    def test_member_club_listed_under_member_of(self):
        club = Club.objects.create(name="Chess Club", status=Club.ACTIVE)
        ClubMembership.objects.create(club=club, user=self.student, status=ClubMembership.MEMBER)
        self.client.force_login(self.student)

        response = self.client.get(reverse("profile"))

        self.assertContains(response, "Member of")
        self.assertContains(response, "Chess Club")
        self.assertContains(response, reverse("club_detail", args=[club.id]))

    def test_run_club_not_repeated_under_member_of(self):
        club = Club.objects.create(name="Hiking Club", status=Club.ACTIVE)
        club.managers.add(self.student)
        ClubMembership.objects.create(club=club, user=self.student, status=ClubMembership.MEMBER)
        self.client.force_login(self.student)

        response = self.client.get(reverse("profile"))

        self.assertNotContains(response, "Member of")
        self.assertEqual(response.content.decode().count("Hiking Club"), 1)


class ClubInviteTests(ClubTestMixin, TestCase):

    def setUp(self):
        super().setUp()
        self.club = Club.objects.create(name="Chess Club", status=Club.ACTIVE)
        self.club.managers.add(self.student)
        self.friend = User.objects.create_user("friend", email="friend@bc.edu", password="pw-123456")
        self.client.force_login(self.student)

    def invite(self, email):
        return self.client.post(reverse("club_invite", args=[self.club.id]), {"email": email})

    def test_manager_invites_bc_email(self):
        self.invite("Friend@bc.edu")
        self.assertTrue(ClubInvite.objects.filter(club=self.club, invited_user=self.friend).exists())

    def test_rejects_non_bc_email(self):
        self.invite("friend@gmail.com")
        self.assertFalse(ClubInvite.objects.exists())

    def test_unknown_bc_email_rejected(self):
        self.invite("nobody@bc.edu")
        self.assertFalse(ClubInvite.objects.exists())

    def test_existing_ambassador_rejected(self):
        self.club.managers.add(self.friend)
        self.invite("friend@bc.edu")
        self.assertEqual(ClubInvite.objects.count(), 0)

    def test_duplicate_invite_not_created_twice(self):
        self.invite("friend@bc.edu")
        self.invite("friend@bc.edu")
        self.assertEqual(ClubInvite.objects.count(), 1)

    def test_non_ambassador_cannot_invite(self):
        self.client.force_login(self.friend)
        response = self.client.post(reverse("club_invite", args=[self.club.id]), {"email": "student@bc.edu"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(ClubInvite.objects.exists())

    def test_cannot_invite_to_pending_club(self):
        Club.objects.filter(pk=self.club.pk).update(status=Club.PENDING)
        self.invite("friend@bc.edu")
        self.assertFalse(ClubInvite.objects.exists())

    def test_accept_makes_ambassador(self):
        invite = ClubInvite.objects.create(club=self.club, invited_user=self.friend, invited_by=self.student)
        self.client.force_login(self.friend)
        response = self.client.post(reverse("club_invite_respond", args=[invite.id]), {"action": "accept"})
        self.assertRedirects(response, reverse("profile"))
        self.assertTrue(self.club.managers.filter(pk=self.friend.pk).exists())
        self.assertFalse(ClubInvite.objects.exists())

    def test_decline_does_not_make_ambassador(self):
        invite = ClubInvite.objects.create(club=self.club, invited_user=self.friend, invited_by=self.student)
        self.client.force_login(self.friend)
        self.client.post(reverse("club_invite_respond", args=[invite.id]), {"action": "decline"})
        self.assertFalse(self.club.managers.filter(pk=self.friend.pk).exists())
        self.assertFalse(ClubInvite.objects.exists())

    def test_only_invitee_can_respond(self):
        invite = ClubInvite.objects.create(club=self.club, invited_user=self.friend, invited_by=self.student)
        response = self.client.post(reverse("club_invite_respond", args=[invite.id]), {"action": "accept"})
        self.assertEqual(response.status_code, 404)
        self.assertTrue(ClubInvite.objects.filter(pk=invite.pk).exists())

    def test_profile_shows_invitation(self):
        ClubInvite.objects.create(club=self.club, invited_user=self.friend, invited_by=self.student)
        self.client.force_login(self.friend)
        response = self.client.get(reverse("profile"))
        self.assertContains(response, "Club invitations")
        self.assertContains(response, "Chess Club")

    def test_last_ambassador_cannot_step_down(self):
        response = self.client.post(reverse("club_step_down", args=[self.club.id]))
        self.assertRedirects(response, reverse("club_detail", args=[self.club.id]))
        self.assertTrue(self.club.managers.filter(pk=self.student.pk).exists())

    def test_ambassador_can_step_down_when_another_exists(self):
        self.club.managers.add(self.friend)
        self.client.post(reverse("club_step_down", args=[self.club.id]))
        self.assertFalse(self.club.managers.filter(pk=self.student.pk).exists())
        self.assertTrue(self.club.managers.filter(pk=self.friend.pk).exists())


class ClubListSearchTests(ClubTestMixin, TestCase):

    def setUp(self):
        super().setUp()
        Club.objects.create(name="Chess Club", status=Club.ACTIVE)
        Club.objects.create(name="Film Society", status=Club.ACTIVE)
        self.client.force_login(self.student)

    def test_search_filters_by_name(self):
        response = self.client.get(reverse("club_list"), {"q": "chess"})
        self.assertContains(response, "Chess Club")
        self.assertNotContains(response, "Film Society")

    def test_no_match_message(self):
        response = self.client.get(reverse("club_list"), {"q": "zzz"})
        self.assertContains(response, "No clubs match")

    def test_request_club_button_on_list(self):
        response = self.client.get(reverse("club_list"))
        self.assertContains(response, reverse("request_club"))
        self.assertContains(response, 'name="q"')


def png(name="club.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (10, 10), "white").save(buffer, "PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class ClubDetailsTests(ClubTestMixin, TestCase):

    def setUp(self):
        super().setUp()
        self.club = Club.objects.create(name="Chess Club", status=Club.ACTIVE)
        self.club.managers.add(self.student)
        self.member = User.objects.create_user("member", email="member@bc.edu", password="pw-123456")
        ClubMembership.objects.create(club=self.club, user=self.member, status=ClubMembership.MEMBER)

    def test_manager_saves_bio_and_photo(self):
        self.client.force_login(self.student)
        self.client.post(reverse("club_edit", args=[self.club.id]), {
            "bio": "We play every Thursday.", "photo": png(),
        })
        self.club.refresh_from_db()
        self.assertEqual(self.club.bio, "We play every Thursday.")
        self.assertTrue(self.club.photo)

    def test_non_manager_cannot_edit(self):
        self.client.force_login(self.member)
        response = self.client.post(reverse("club_edit", args=[self.club.id]), {"bio": "Hacked"})
        self.assertEqual(response.status_code, 403)
        self.club.refresh_from_db()
        self.assertEqual(self.club.bio, "")

    def test_bio_over_500_characters_rejected(self):
        self.client.force_login(self.student)
        self.client.post(reverse("club_edit", args=[self.club.id]), {"bio": "x" * 501})
        self.club.refresh_from_db()
        self.assertEqual(self.club.bio, "")

    def test_photo_requires_login(self):
        self.club.photo = png().name
        self.club.save()
        response = self.client.get(reverse("club_photo", args=[self.club.id]))
        self.assertEqual(response.status_code, 302)

    def test_photo_404_when_none(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse("club_photo", args=[self.club.id]))
        self.assertEqual(response.status_code, 404)

    def test_detail_shows_bio_and_names_link_to_profiles(self):
        Club.objects.filter(pk=self.club.pk).update(bio="Weekly games")
        self.client.force_login(self.member)
        response = self.client.get(reverse("club_detail", args=[self.club.id]))
        self.assertContains(response, "Weekly games")
        self.assertContains(response, reverse("student_profile", args=[self.student.id]))
        self.assertContains(response, reverse("student_profile", args=[self.member.id]))

    def test_list_names_link_to_profiles(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse("club_list"))
        self.assertContains(response, reverse("student_profile", args=[self.student.id]))
