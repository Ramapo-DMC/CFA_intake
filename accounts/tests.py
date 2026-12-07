import re
from datetime import date
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from donations.models import Donation, Site

from .roles import ADMIN_GROUP

User = get_user_model()
PASSWORD = "Correct-horse-42"


def make_user(username, email="", admin=False, superuser=False, password=PASSWORD, **extra):
    if superuser:
        return User.objects.create_superuser(username, email, password, **extra)
    user = User.objects.create_user(username, email, password, **extra)
    if admin:
        user.groups.add(Group.objects.get(name=ADMIN_GROUP))
    return user


class FakeMail:
    """Captures send_email calls so tests can follow the links."""

    def __init__(self):
        self.sent = []

    def __call__(self, **kwargs):
        self.sent.append(kwargs)
        return object()

    def last_link(self):
        return re.search(r'href="(http[^"]+)"', self.sent[-1]["html_content"]).group(1)


class MailTestCase(TestCase):
    def setUp(self):
        self.mail = FakeMail()
        patcher = mock.patch("accounts.emails.send_email", self.mail)
        patcher.start()
        self.addCleanup(patcher.stop)


class LoginTests(TestCase):
    def setUp(self):
        make_user("jdoe", "Jane@Example.org")

    def login(self, identifier, password=PASSWORD):
        return self.client.post(reverse("login"), {"username": identifier, "password": password})

    def test_username(self):
        self.assertRedirects(self.login("jdoe"), reverse("donation-create"), fetch_redirect_response=False)

    def test_email_any_case(self):
        self.assertRedirects(self.login("jane@EXAMPLE.org"), reverse("donation-create"), fetch_redirect_response=False)

    def test_wrong_password(self):
        self.assertContains(self.login("jdoe", "nope"), "don't match an account")


class AccessTests(TestCase):
    def test_staff_cannot_reach_admin_pages_or_see_menu(self):
        make_user("staff1")
        self.client.login(username="staff1", password=PASSWORD)
        for name in ("staff-list", "staff-create", "site-list"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403)
        self.assertNotContains(self.client.get(reverse("site-select")), "Manage Staff")

    def test_admin_sees_menu(self):
        make_user("boss", admin=True)
        self.client.login(username="boss", password=PASSWORD)
        page = self.client.get(reverse("site-select"))
        self.assertContains(page, "Manage Sites")
        self.assertContains(page, "Manage Staff")

    def test_superusers_are_invisible_to_admins(self):
        root = make_user("root", "root@example.org", superuser=True)
        make_user("boss", admin=True)
        self.client.login(username="boss", password=PASSWORD)
        self.assertNotContains(self.client.get(reverse("staff-list")), "root@example.org")
        self.assertEqual(self.client.get(reverse("staff-edit", args=[root.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("staff-delete", args=[root.pk])).status_code, 404)
        self.assertTrue(User.objects.filter(pk=root.pk).exists())


class InviteAndActivateTests(MailTestCase):
    def setUp(self):
        super().setUp()
        self.admin = make_user("boss", "boss@example.org", admin=True, first_name="Ed")
        self.client.login(username="boss", password=PASSWORD)

    def test_invite_then_activate(self):
        resp = self.client.post(reverse("staff-create"), {
            "first_name": "Val", "last_name": "Unteer", "email": "Val@Example.org", "username": "", "role": "staff",
        })
        self.assertRedirects(resp, reverse("staff-list"))
        val = User.objects.get(email="val@example.org")
        self.assertEqual(val.username, "val@example.org")
        self.assertFalse(val.has_usable_password())
        self.assertEqual(self.mail.sent[-1]["recipient_email"], "val@example.org")
        self.assertFalse(self.mail.sent[-1]["bcc_monitors"])
        link = self.mail.last_link()
        self.assertIn("/accounts/activate/", link)

        self.client.logout()
        page = self.client.get(link)
        self.assertContains(page, "Welcome, Val")
        resp = self.client.post(link, {"password1": "Fresh-pantry-77", "password2": "Fresh-pantry-77"})
        self.assertRedirects(resp, reverse("home"), fetch_redirect_response=False)
        val.refresh_from_db()
        self.assertTrue(val.check_password("Fresh-pantry-77"))
        # The link is single-use.
        self.client.logout()
        self.assertEqual(self.client.get(link).status_code, 400)

    def test_new_admin_role(self):
        self.client.post(reverse("staff-create"), {
            "first_name": "Al", "email": "al@example.org", "role": "admin",
        })
        self.assertTrue(User.objects.get(email="al@example.org").groups.filter(name=ADMIN_GROUP).exists())

    def test_no_email_needs_password_and_sends_nothing(self):
        resp = self.client.post(reverse("staff-create"), {"first_name": "No", "username": "nomail", "role": "staff"})
        self.assertContains(resp, "set a password for them")
        resp = self.client.post(reverse("staff-create"), {
            "first_name": "No", "username": "nomail", "role": "staff",
            "password1": "Fresh-pantry-77", "password2": "Fresh-pantry-77",
        })
        self.assertRedirects(resp, reverse("staff-list"))
        self.assertTrue(User.objects.get(username="nomail").check_password("Fresh-pantry-77"))
        self.assertEqual(self.mail.sent, [])

    def test_needs_email_or_username(self):
        resp = self.client.post(reverse("staff-create"), {"first_name": "X", "role": "staff"})
        self.assertContains(resp, "Give an email address, a username, or both")

    def test_duplicate_email_rejected(self):
        make_user("other", "taken@example.org")
        resp = self.client.post(reverse("staff-create"), {"first_name": "X", "email": "TAKEN@example.org", "role": "staff"})
        self.assertContains(resp, "Another account already uses this email address")

    def test_email_cannot_match_someone_elses_username(self):
        make_user("old@example.org", "")
        resp = self.client.post(reverse("staff-create"), {"first_name": "X", "email": "old@example.org", "role": "staff"})
        self.assertContains(resp, "Another account already uses this email address")

    def test_email_send_failure_still_creates_user(self):
        with mock.patch("accounts.emails.send_email", side_effect=RuntimeError("no key")):
            resp = self.client.post(reverse("staff-create"), {"first_name": "Z", "email": "z@example.org", "role": "staff"}, follow=True)
        self.assertTrue(User.objects.filter(email="z@example.org").exists())
        self.assertContains(resp, "could not be sent")


class EditStaffTests(MailTestCase):
    def setUp(self):
        super().setUp()
        self.admin = make_user("boss", "boss@example.org", admin=True)
        self.client.login(username="boss", password=PASSWORD)

    def test_email_change_moves_username_and_resends_pending_invite(self):
        pending = User.objects.create_user("a@example.org", "a@example.org", None, first_name="A")
        resp = self.client.post(reverse("staff-edit", args=[pending.pk]), {
            "first_name": "A", "last_name": "B", "email": "b@example.org", "username": "a@example.org", "role": "staff",
        })
        self.assertRedirects(resp, reverse("staff-edit", args=[pending.pk]))
        pending.refresh_from_db()
        self.assertEqual((pending.email, pending.username, pending.last_name), ("b@example.org", "b@example.org", "B"))
        self.assertEqual(self.mail.sent[-1]["recipient_email"], "b@example.org")

    def test_cannot_change_own_role(self):
        self.client.post(reverse("staff-edit", args=[self.admin.pk]), {
            "first_name": "Boss", "email": "boss@example.org", "username": "boss", "role": "staff",
        })
        self.assertTrue(self.admin.groups.filter(name=ADMIN_GROUP).exists())

    def test_promote_and_demote(self):
        staff = make_user("s", "s@example.org")
        data = {"first_name": "S", "email": "s@example.org", "username": "s", "role": "admin"}
        self.client.post(reverse("staff-edit", args=[staff.pk]), data)
        self.assertTrue(staff.groups.filter(name=ADMIN_GROUP).exists())
        self.client.post(reverse("staff-edit", args=[staff.pk]), {**data, "role": "staff"})
        self.assertFalse(staff.groups.filter(name=ADMIN_GROUP).exists())

    def test_delete_other_admin_but_not_self(self):
        other = make_user("other", admin=True)
        self.assertRedirects(self.client.post(reverse("staff-delete", args=[other.pk])), reverse("staff-list"))
        self.assertFalse(User.objects.filter(pk=other.pk).exists())
        self.client.post(reverse("staff-delete", args=[self.admin.pk]))
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())

    def test_admin_sets_password(self):
        staff = make_user("s")
        self.client.post(reverse("staff-set-password", args=[staff.pk]),
                         {"password1": "Fresh-pantry-77", "password2": "Fresh-pantry-77"})
        staff.refresh_from_db()
        self.assertTrue(staff.check_password("Fresh-pantry-77"))

    def test_admin_emails_reset_link(self):
        staff = make_user("s", "s@example.org")
        self.client.post(reverse("staff-send-email", args=[staff.pk]))
        self.assertIn("/accounts/reset/", self.mail.last_link())


class ForgotPasswordTests(MailTestCase):
    def test_known_email_gets_link_unknown_gets_same_page(self):
        user = make_user("s", "s@example.org")
        resp = self.client.post(reverse("forgot-password"), {"email": "S@example.org"})
        self.assertContains(resp, "Check your email")
        link = self.mail.last_link()
        self.client.post(link, {"password1": "Fresh-pantry-77", "password2": "Fresh-pantry-77"})
        user.refresh_from_db()
        self.assertTrue(user.check_password("Fresh-pantry-77"))

        sent = len(self.mail.sent)
        resp = self.client.post(reverse("forgot-password"), {"email": "nobody@example.org"})
        self.assertContains(resp, "Check your email")
        self.assertEqual(len(self.mail.sent), sent)

    def test_bad_link(self):
        self.assertEqual(self.client.get(reverse("password-reset-confirm", args=["MQ", "bad-token"])).status_code, 400)


class UniqueEmailIndexTests(TestCase):
    def test_database_rejects_duplicate_email_any_case(self):
        make_user("a", "same@example.org")
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_user("b", "SAME@example.org")
        make_user("c", "")
        make_user("d", "")  # blank emails don't collide


class ManageSitesTests(TestCase):
    def setUp(self):
        make_user("boss", admin=True)
        self.client.login(username="boss", password=PASSWORD)

    def test_create_and_rename(self):
        self.client.post(reverse("site-list"), {"name": "  Mahwah  "})
        site = Site.objects.get(name="Mahwah")
        self.assertContains(self.client.post(reverse("site-list"), {"name": "mahwah"}), "already a site")
        self.client.post(reverse("site-edit", args=[site.pk]), {"name": "Mahwah Pantry"})
        site.refresh_from_db()
        self.assertEqual(site.name, "Mahwah Pantry")

    def test_delete_only_without_donations(self):
        used = Site.objects.create(name="Used")
        Donation.objects.create(site=used, donation_date=date.today())
        unused = Site.objects.create(name="Unused")
        self.client.post(reverse("site-delete", args=[used.pk]))
        self.assertTrue(Site.objects.filter(pk=used.pk).exists())
        self.client.post(reverse("site-delete", args=[unused.pk]))
        self.assertFalse(Site.objects.filter(pk=unused.pk).exists())

    def test_inactive_site_sends_user_back_to_picker(self):
        site = Site.objects.create(name="Closing")
        session = self.client.session
        session["site_id"] = site.pk
        session.save()
        self.client.post(reverse("site-toggle-active", args=[site.pk]))
        self.assertRedirects(self.client.get(reverse("donation-create")), reverse("site-select"))
