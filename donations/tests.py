from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.http import QueryDict
from django.test import TestCase
from django.urls import reverse

from .forms import MISSING_WEIGHT_MESSAGE, DonationForm
from .models import Donation, Site


def form_for(**fields):
    # A QueryDict, as a real POST would be: the form reads line items with getlist.
    data = QueryDict(mutable=True)
    data.update({"donation_date": "2026-12-22", **fields})
    return DonationForm(data=data)


class WeightRequiredWithBagsOrBoxesTests(TestCase):
    """Bags and boxes have no value without a weight, so they need one."""

    def assertMissingWeight(self, form):
        self.assertFalse(form.is_valid())
        self.assertIn(MISSING_WEIGHT_MESSAGE, form.non_field_errors())

    def test_bags_without_weight_is_rejected(self):
        self.assertMissingWeight(form_for(num_bags="3"))

    def test_boxes_without_weight_is_rejected(self):
        self.assertMissingWeight(form_for(num_boxes="2"))

    def test_zero_weight_does_not_count(self):
        self.assertMissingWeight(form_for(num_bags="3", total_weight="0"))

    def test_bags_with_weight_is_accepted(self):
        self.assertTrue(form_for(num_bags="3", total_weight="12.5").is_valid())

    def test_zero_bags_needs_no_weight(self):
        self.assertTrue(form_for(num_bags="0", cash_check="20").is_valid())

    def test_weight_alone_is_accepted(self):
        self.assertTrue(form_for(total_weight="8").is_valid())

    def test_donations_without_bags_or_boxes_need_no_weight(self):
        for fields in (
            {"cash_check": "50"},
            {"gift_cards": "25"},
            {"other_donation": "Winter coats"},
        ):
            with self.subTest(fields=fields):
                self.assertTrue(form_for(**fields).is_valid())


class EditOldDonationTests(TestCase):
    """A donation saved before the rule must gain a weight when edited."""

    def setUp(self):
        user = get_user_model().objects.create_user("staff", password="pw-for-tests-1")
        self.client.force_login(user)
        site = Site.objects.create(name="Test Site")
        self.donation = Donation.objects.create(
            site=site, donation_date=date(2026, 11, 1), num_bags=4
        )
        self.url = reverse("donation-edit", args=[self.donation.pk])

    def test_edit_without_weight_is_refused(self):
        response = self.client.post(
            self.url, {"donation_date": "2026-11-01", "num_bags": "4", "email": "a@b.org"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn(MISSING_WEIGHT_MESSAGE, response.json()["errors"]["__all__"])
        self.donation.refresh_from_db()
        self.assertEqual(self.donation.email, "")

    def test_edit_with_weight_saves(self):
        response = self.client.post(
            self.url, {"donation_date": "2026-11-01", "num_bags": "4", "total_weight": "20"}
        )
        self.assertEqual(response.status_code, 200)
        self.donation.refresh_from_db()
        self.assertEqual(self.donation.total_weight, Decimal("20"))


class MissingWeightFilterTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user("staff", password="pw-for-tests-1")
        self.client.force_login(user)
        site = Site.objects.create(name="Test Site")

        def make(name, **fields):
            return Donation.objects.create(
                site=site, donation_date=date(2026, 12, 1), donor_name=name, **fields
            )

        make("Bags no weight", num_bags=3)
        make("Boxes zero weight", num_boxes=1, total_weight=Decimal("0"))
        make("Bags weighed", num_bags=3, total_weight=Decimal("15"))
        make("Cash only", cash_check=Decimal("40"))
        make("Zero bags", num_bags=0)

    def names(self, response):
        return {d.donor_name for d in response.context["donations"]}

    def test_log_filters_to_bags_or_boxes_missing_weight(self):
        response = self.client.get(reverse("donation-log"), {"weight": "missing"})
        self.assertEqual(self.names(response), {"Bags no weight", "Boxes zero weight"})

    def test_log_shows_everything_by_default(self):
        response = self.client.get(reverse("donation-log"))
        self.assertEqual(len(self.names(response)), 5)

    def test_csv_export_honours_the_filter(self):
        response = self.client.get(reverse("donation-export-csv"), {"weight": "missing"})
        body = response.content.decode()
        self.assertIn("Bags no weight", body)
        self.assertNotIn("Bags weighed", body)
        self.assertNotIn("Cash only", body)

    def test_export_links_carry_the_filter(self):
        response = self.client.get(reverse("donation-log"), {"weight": "missing", "q": "a b"})
        self.assertContains(response, "weight=missing")
        self.assertContains(response, "q=a+b")
