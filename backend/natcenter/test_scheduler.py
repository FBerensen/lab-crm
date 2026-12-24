from datetime import datetime, timezone as dt_timezone
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.core.management import call_command
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from .models import NatCenterBatch, NatCenterStageEvent
from .report_models import NatCenterMonthlyReport


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", EMAIL_HOST="mail.invalid")
# Команда закрывает старые соединения между циклами. Проверяем её без
# внешней транзакции TestCase, как при запуске отдельного процесса.
class MonthlyJobTests(TransactionTestCase):
    @timezone.override("Europe/Moscow")
    @patch("lab.management.commands.scheduler.Command.quarterly")
    def test_both_channels_share_one_snapshot_even_if_rerun(self, quarterly):
        boss = get_user_model().objects.create_user("boss", is_staff=True, email="boss@example.org")
        boss.groups.add(Group.objects.get_or_create(name="Руководители")[0])
        batch = NatCenterBatch.objects.create(intake_code="Т-1", crop="Тест", extracted_on=None)
        with patch("django.utils.timezone.now", return_value=datetime(2026, 9, 30, 20, 58, tzinfo=dt_timezone.utc)):
            NatCenterStageEvent.objects.create(batch=batch, actor=boss, stage="extraction", status="done")
        with patch("django.utils.timezone.now", return_value=datetime(2026, 9, 30, 21, 1, tzinfo=dt_timezone.utc)):
            call_command("scheduler", once=True, natcenter_only=True)
            quarterly.assert_not_called()
            call_command("scheduler", once=True)
            quarterly.assert_called_once()
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [boss.email])
        self.assertIn("01.09.2026", mail.outbox[0].body)
        self.assertIn("Выделение ДНК — 1", mail.outbox[0].body)
        self.assertEqual(NatCenterMonthlyReport.objects.get().body, mail.outbox[0].body)
        self.client.force_login(boss)
        self.assertTrue(self.client.get("/api/session/").json()["natcenter_supervisor"])
        inbox = self.client.get("/api/natcenter/notifications/").json()
        self.assertEqual(inbox["unread"], 1)
        self.assertEqual(inbox["rows"][0]["body"], mail.outbox[0].body)
        self.assertTrue(inbox["rows"][0]["sent"])
