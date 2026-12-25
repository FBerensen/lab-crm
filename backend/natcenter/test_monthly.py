from datetime import date, datetime, timedelta, timezone as dt_timezone
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from . import monthly
from .models import (
    NatCenterAnnualGoal, NatCenterBatch, NatCenterCropGoal, NatCenterStageEvent, NatCenterWorkTotal,
)


class MonthlySummaryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.author = users.create_user("private_actor", first_name="private_name", is_staff=True)
        cls.colleague = users.create_user("private_colleague", is_staff=True)

    def batch(self, number, crop="Тест"):
        return NatCenterBatch.objects.create(
            intake_code=f"private_code_{number}", registered_by=self.author, crop=crop,
            extracted_on=None, notes="private_note",
        )

    def mark(self, batch, stage, day, status="done", current=True):
        return NatCenterStageEvent.objects.create(
            batch=batch, actor=self.author, worked_on=day, stage=stage, status=status,
            current=current, comment="private_comment",
        )

    def test_empty_month_shows_period_and_no_plan(self):
        text = monthly.build(date(2024, 2, 1))
        self.assertIn("01.02.2024–29.02.2024", text)
        self.assertIn("Новых образцов — 0", text)
        self.assertIn("Сумма по этапам — 0", text)
        self.assertIn("План не задан. Учтено образцов — 0.", text)
        self.assertIn(f"Состояние журнала на {timezone.localdate():%d.%m.%Y}", text)

    @timezone.override("Asia/Yekaterinburg")
    def test_month_uses_local_dates_and_keeps_snapshot_and_uncoded_volumes_separate(self):
        first, last = date(2024, 2, 1), date(2024, 2, 29)
        start = datetime(2024, 1, 31, 19, tzinfo=dt_timezone.utc)
        end = datetime(2024, 2, 29, 19, tzinfo=dt_timezone.utc)
        before = timedelta(microseconds=1)
        complete, failed, started, untouched = cards = [self.batch(i) for i in range(4)]
        for batch, instant in zip(cards, [start, end - before, start - before, end]):
            NatCenterBatch.objects.filter(pk=batch.pk).update(created_at=instant)
        self.mark(complete, "germination", first - timedelta(days=1))
        self.mark(complete, "fixation", first).teammates.add(self.colleague)
        self.mark(complete, "extraction", last)
        self.mark(complete, "measurement", last)
        self.mark(failed, "fixation", first, "failed")
        self.mark(started, "measurement", last + timedelta(days=1))
        self.mark(untouched, "measurement", first, current=False)
        self.mark(untouched, "measurement", last, "pending")
        for day, quantity, removed in ((first, 7, False), (last, 8, False), (last, 90, True),
                                       (last + timedelta(days=1), 100, False)):
            report = NatCenterWorkTotal.objects.create(
                request_id=uuid4(), actor=self.author, stage="extraction", quantity=quantity,
                worked_on=day, comment="private_total", removed_at=timezone.now() if removed else None,
            )
            report.participants.add(self.author, self.colleague)

        with self.assertNumQueries(6):
            text = monthly.build(first)
        self.assertNotIn("private_", text)
        cards, rest = text.split("Общие объёмы без кодов за месяц")
        volume, snapshot = rest.split("Состояние журнала")
        self.assertIn("Новых образцов — 2", cards)
        self.assertIn("Образцов с выполненной работой — 1", cards)
        self.assertIn("Полностью завершено за месяц — 1", cards)
        self.assertIn("Выполнено этапов — 3", cards)
        self.assertIn("Проращивание — 0", cards)
        self.assertIn("Фиксация — 1", cards)
        self.assertIn("Выделение ДНК — 1", cards)
        self.assertIn("Концентрация — 1", cards)
        self.assertIn("Сумма по этапам — 15", volume)
        self.assertIn("Выделение ДНК — 15", volume)
        self.assertIn("Всего образцов — 4", snapshot)
        for label in ("Завершено", "В процессе", "Не начато", "С неудачными отметками"):
            self.assertIn(f"{label} — 1", snapshot)
        self.assertIn("Фиксация — выполнено 1, без отметки 2, не удалось 1.", snapshot)

    def test_monthly_totals_match_dashboard_for_work_recorded_on_behalf_of_others(self):
        day = date(2024, 2, 2)
        missing, credited = self.batch(1), self.batch(2)
        for batch in (missing, credited):
            event = self.mark(batch, "fixation", day)
            event.actor_participated = False
            event.save(update_fields=["actor_participated"])
            if batch == credited:
                event.teammates.add(self.colleague)
        self.mark(credited, "measurement", day).teammates.add(self.colleague)

        start, end = monthly.statistics._bounds({"start": day.isoformat(), "end": day.isoformat()})
        with self.assertNumQueries(3):
            totals, volume = monthly._monthly_counts(day, day, start, end)
        _, _, dashboard, work = monthly.statistics.dashboard_activity(start, end)
        self.assertEqual(totals, {key: dashboard[key] for key in totals})
        self.assertEqual(volume, work["totals"])
        self.assertEqual((totals["done"], totals["samples"], totals["fixation"]), (2, 1, 1))

    def test_annual_goal_uses_report_year_and_does_not_show_negative_remainder(self):
        goal = NatCenterAnnualGoal.objects.create(year=2023, target=4, revision=1, updated_by=self.author)
        NatCenterCropGoal.objects.create(plan=goal, crop="Тест", crop_key="тест", target=1)
        NatCenterAnnualGoal.objects.create(year=2024, target=999, revision=1, updated_by=self.author)
        for index, day in enumerate((date(2023, 1, 1), date(2023, 12, 31), date(2024, 1, 1))):
            self.mark(self.batch(index), "extraction", day)
        text = monthly.build(date(2023, 12, 1))
        self.assertIn("01.12.2023–31.12.2023", text)
        self.assertIn("Годовой план по выделению ДНК на 2023 год", text)
        self.assertIn("Выполнено 2 из 4, осталось 2.", text)
        self.assertIn("Тест — 2 из 1, осталось 0.", text)
        self.assertNotIn("999", text)
        self.assertNotIn("private_", text)
