from datetime import date, datetime, timedelta, timezone as dt_timezone
from unittest.mock import call, patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import notifications
from .monthly import build as monthly_body
from .report_models import NatCenterMonthlyReport as Report, NatCenterReportDelivery as Delivery


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_HOST="mail.invalid", DEFAULT_FROM_EMAIL="lab@example.org",
)
class NotificationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.group = Group.objects.get_or_create(name="Руководители")[0]
        cls.lead = users.create_user("manager", email="manager@example.org", is_staff=True)
        cls.other = users.create_user("other", email="other@example.org", is_staff=True)
        cls.inactive = users.create_user("former", is_active=False, is_staff=True, email="former@example.org")
        cls.member = users.create_user("worker", email="worker@example.org")
        cls.group.user_set.add(cls.lead, cls.other, cls.inactive, cls.member)
        cls.staff = users.create_user("staff", is_staff=True, email="staff@example.org")
        cls.admin = users.create_superuser("root", email="root@example.org", password=None)

    def setUp(self):
        self.url = reverse("natcenter_notifications")
        self.client.force_login(self.lead)
        builder = patch("natcenter.monthly.build", side_effect=lambda month: f"Сводка · {month:%Y-%m}")
        self.build = builder.start()
        self.addCleanup(builder.stop)

    def run_on(self, day=date(2026, 1, 1)):
        with patch("natcenter.notifications.timezone.localdate", return_value=day):
            notifications.dispatch()

    def inbox(self, **params):
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        return response.json()

    def read(self, pk):
        return self.client.post(self.url, {"read": pk}, content_type="application/json")

    def test_real_builder_archived_and_sent_without_rebuilding(self):
        self.build.side_effect = monthly_body
        self.run_on(date(2024, 3, 1))
        self.run_on(date(2024, 3, 2))
        self.build.assert_called_once_with(date(2024, 2, 1))
        row, = self.inbox()["rows"]
        self.assertIn("01.02.2024–29.02.2024", row["body"])
        self.assertEqual([msg.body for msg in mail.outbox], [row["body"], row["body"]])

    def test_new_member_receives_the_latest_report_once_and_sees_older_archive(self):
        self.run_on(date(2026, 1, 1))
        self.run_on(date(2026, 2, 1))
        self.group.user_set.add(self.staff)
        self.run_on(date(2026, 2, 3))
        self.run_on(date(2026, 2, 4))
        self.client.force_login(self.staff)
        state = self.inbox()
        self.assertEqual(state["unread"], 1)
        self.assertEqual([row["personal"] for row in state["rows"]], [True, False])
        self.assertEqual([msg.body for msg in mail.outbox if msg.to == [self.staff.email]], ["Сводка · 2026-01"])

    def test_outage_and_year_change_publish_each_completed_month_once(self):
        self.run_on(date(2025, 12, 21))
        self.run_on(date(2026, 3, 1))
        self.run_on(date(2026, 3, 31))
        months = [date(2025, 11, 1), date(2025, 12, 1), date(2026, 1, 1), date(2026, 2, 1)]
        self.assertEqual(self.build.call_args_list, [call(month) for month in months])
        self.assertEqual(list(Report.objects.order_by("month").values_list("month", flat=True)), months)
        self.assertEqual(Delivery.objects.count(), 8)
        self.assertEqual(len(mail.outbox), 8)
        self.assertEqual({tuple(m.to) for m in mail.outbox}, {(self.lead.email,), (self.other.email,)})
        self.assertTrue(all(not m.cc and not m.bcc for m in mail.outbox))
        self.assertEqual([m.body for m in mail.outbox[::2]], [f"Сводка · {m:%Y-%m}" for m in months])
        state = self.inbox()
        self.assertTrue(state["subscribed"] and state["email_configured"] and state["has_address"])
        self.assertEqual(state["unread"], 4)
        self.assertTrue(all(r["personal"] and r["sent"] and not r["failed"] for r in state["rows"]))
        self.assertEqual(state["rows"][0]["month"], "2026-02-01")

    @timezone.override("Asia/Yekaterinburg")
    def test_dispatch_uses_local_month_boundary(self):
        with patch("django.utils.timezone.now", return_value=datetime(2026, 1, 31, 19, tzinfo=dt_timezone.utc)):
            notifications.dispatch()
        self.assertEqual(Report.objects.get().month, date(2026, 1, 1))

    def test_missing_host_or_address_keeps_inbox_and_retries_after_configuration(self):
        self.lead.email = ""
        self.lead.save(update_fields=["email"])
        with self.settings(EMAIL_HOST=""):
            self.run_on()
            state = self.inbox()
            self.assertFalse(state["email_configured"])
            self.assertFalse(state["has_address"])
            self.assertEqual(state["unread"], 1)
            self.assertEqual(state["rows"][0]["body"], "Сводка · 2025-12")
            self.assertFalse(state["rows"][0]["failed"] or state["rows"][0]["sent"])
            self.assertEqual(mail.outbox, [])
        self.run_on()
        self.assertEqual([m.to for m in mail.outbox], [[self.other.email]])
        self.lead.email = "updated@example.org"
        self.lead.save(update_fields=["email"])
        self.run_on()
        self.run_on()
        self.assertEqual([m.to for m in mail.outbox], [[self.other.email], [self.lead.email]])
        self.assertTrue(self.inbox()["rows"][0]["sent"])

    def test_failure_is_isolated_and_retry_uses_the_archived_body_and_current_address(self):
        def send(subject, body, sender, to):
            if to == [self.lead.email]:
                raise OSError("SMTP unavailable")
            return mail.send_mail(subject, body, sender, to)

        with patch("natcenter.notifications.send_mail", side_effect=send), self.assertLogs(
            "natcenter.notifications", level="WARNING",
        ):
            self.run_on()
        self.assertEqual([m.to for m in mail.outbox], [[self.other.email]])
        report = self.inbox()["rows"][0]
        self.assertTrue(report["failed"])
        self.assertFalse(report["sent"])
        self.assertEqual(self.read(report["id"]).status_code, 200)
        self.lead.email = "fixed@example.org"
        self.lead.save(update_fields=["email"])
        with patch("natcenter.notifications.send_mail", return_value=0):
            self.run_on()
        self.assertTrue(self.inbox()["rows"][0]["failed"])
        self.run_on()
        self.run_on()
        self.assertEqual([m.to for m in mail.outbox], [[self.other.email], [self.lead.email]])
        self.assertEqual(mail.outbox[-1].body, report["body"])
        retried = self.inbox()["rows"][0]
        self.assertTrue(retried["sent"] and retried["read"])
        self.assertFalse(retried["failed"])
        self.build.assert_called_once()

    def test_fresh_claim_excludes_concurrent_send_and_stale_claim_recovers(self):
        with self.settings(EMAIL_HOST=""):
            self.run_on()
        Delivery.objects.filter(recipient=self.lead).update(claimed_at=timezone.now())
        self.run_on()
        self.assertEqual([m.to for m in mail.outbox], [[self.other.email]])
        Delivery.objects.filter(recipient=self.lead).update(claimed_at=timezone.now() - timedelta(hours=1))
        self.run_on()
        self.assertEqual([m.to for m in mail.outbox], [[self.other.email], [self.lead.email]])
        self.assertFalse(Delivery.objects.filter(claimed_at__isnull=False).exists())

    def test_reads_are_personal_paginated_and_use_the_report_id(self):
        self.run_on()
        self.run_on(date(2026, 7, 1))
        self.assertEqual(self.inbox(count=1), {"unread": 7})
        first = self.inbox()
        self.assertEqual((first["total"], first["page"], first["pages"], len(first["rows"])), (7, 1, 2, 6))
        row, = self.inbox(page=2)["rows"]
        self.assertEqual(row["month"], "2025-12-01")
        self.assertFalse(row["read"])
        self.assertEqual(self.read(row["id"]).json(), {"unread": 6})
        self.assertEqual(self.read(row["id"]).json(), {"unread": 6})
        self.assertTrue(self.inbox(page=2)["rows"][0]["read"])
        self.client.force_login(self.other)
        self.assertFalse(self.inbox(page=2)["rows"][0]["read"])
        self.assertEqual(self.inbox(count=1), {"unread": 7})

    def test_unsubscribed_admin_can_read_archive_without_delivery_or_email(self):
        self.run_on()
        self.client.force_login(self.admin)
        state = self.inbox()
        self.assertFalse(state["subscribed"])
        self.assertEqual(state["unread"], 0)
        row, = state["rows"]
        self.assertTrue(row["read"])
        self.assertFalse(row["personal"] or row["sent"] or row["failed"])
        self.assertEqual(self.read(row["id"]).status_code, 404)
        self.assertFalse(Delivery.objects.filter(recipient=self.admin).exists())

    def test_permissions_are_rechecked_before_retry_and_before_fetch(self):
        with self.settings(EMAIL_HOST=""):
            self.run_on()
        pk = Report.objects.get().pk
        self.group.user_set.remove(self.lead)
        self.other.is_staff = False
        self.other.save(update_fields=["is_staff"])
        self.run_on()
        self.assertEqual(mail.outbox, [])
        for user in (self.lead, self.other, self.staff, self.member):
            with self.subTest(user=user):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.url).status_code, 403)
                self.assertEqual(self.client.get(self.url, {"count": 1}).status_code, 403)
                self.assertEqual(self.read(pk).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.assertEqual(self.read(pk).status_code, 401)

    def test_read_requires_a_valid_id_and_csrf(self):
        self.run_on()
        pk = Report.objects.get().pk
        for data in ({}, {"read": True}, {"read": -1}, {"read": "1"}, {"read": pk, "user": self.other.pk}):
            self.assertEqual(self.client.post(self.url, data, content_type="application/json").status_code, 400)
        self.assertEqual(self.read(pk + 1).status_code, 404)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.lead)
        self.assertEqual(client.post(self.url, {"read": pk}, content_type="application/json").status_code, 403)
        self.assertEqual(self.inbox(count=1), {"unread": 1})

    def test_archive_and_recipient_uniqueness(self):
        self.run_on()
        report = Report.objects.get()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Report.objects.create(month=report.month, body="Дубль")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Report.objects.create(month=date(2026, 1, 2), body="День внутри месяца")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Delivery.objects.create(report=report, recipient=self.lead)
