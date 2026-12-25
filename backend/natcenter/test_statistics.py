from datetime import date, datetime, timedelta, timezone as dt_timezone
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import statistics
from .models import (
    NatCenterAccession, NatCenterBatch as Batch, NatCenterStageEvent as Event, NatCenterWorkTotal,
)


class StatisticsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.lead = users.create_user("manager", is_staff=True)
        cls.lead.groups.add(Group.objects.get_or_create(name="Руководители")[0])
        cls.alpha = users.create_user("alpha", first_name="Анна", last_name="Тестова")
        cls.alpha.groups.add(Group.objects.get_or_create(name="Наццентр")[0])
        cls.beta = users.create_user("beta", is_staff=True)
        cls.gamma = users.create_user("gamma", is_staff=True)

    def setUp(self):
        self.client.force_login(self.lead)
        self.url = reverse("natcenter_stats")

    def batch(self, code, author=None):
        return Batch.objects.create(
            intake_code=code, crop="Тест", registered_by=author, extracted_on=None,
        )

    def mark(self, batch, author, stage, status="done", *, current=True, partners=(),
             participated=True, day=date(2026, 1, 21)):
        event = Event.objects.create(
            batch=batch, actor=author, stage=stage, status=status, current=current,
            actor_participated=participated, worked_on=day,
        )
        if partners:
            event.teammates.add(*partners)
        return event

    def report(self, day, *participants, author=None, stage="fixation", quantity=100):
        report = NatCenterWorkTotal.objects.create(
            request_id=uuid4(), worked_on=day, actor=author or self.lead, stage=stage, quantity=quantity,
        )
        report.participants.add(*participants)
        return report

    def stats(self, **params):
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        return response.json()

    def detail(self, person, **params):
        response = self.client.get(reverse("natcenter_stats_person"), {"person": person.pk, **params})
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        return response.json()

    def test_only_leaders_and_admins_may_read_the_summary(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 401)
        for user in (self.alpha, self.beta):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_login(get_user_model().objects.create_superuser("root", password=None))
        result = self.stats()
        self.assertEqual(result["rows"], [])
        self.assertEqual(result["teams"], [])
        self.assertFalse(any(result["totals"].values()))
        self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_invalid_dates_and_reversed_period(self):
        for params in (
            {"start": "2026-02-29"}, {"end": "2025-11-40"}, {"start": "20250101"},
            {"end": "2025-W01-1"}, {"start": "2026-01-02", "end": "2026-01-01"},
        ):
            with self.subTest(params=params):
                response = self.client.get(self.url, params)
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.json())

    def test_individuals_and_teams_count_each_stage_and_sample_once(self):
        first = self.batch("01", self.alpha)
        second = self.batch("02", self.beta)
        self.mark(first, self.alpha, "germination", partners=[self.beta])
        self.mark(first, self.beta, "fixation", partners=[self.alpha])
        self.mark(second, self.lead, "extraction", partners=[self.beta, self.alpha], participated=False)
        self.mark(first, self.lead, "measurement", partners=[self.alpha], participated=False)
        self.mark(second, self.gamma, "fixation", partners=[self.beta])

        # Три запроса для сессии и роли. Ещё пять для регистраций, попыток,
        # этапов, общих записей с исполнителями и имён всех участников.
        with self.assertNumQueries(8):
            result = self.stats()
        self.assertEqual(result["totals"], {
            "registered": 2, "germination": 1, "fixation": 2, "extraction": 1, "measurement": 1,
            "done": 5, "samples": 2, "team": 4, "failed": 0, "removed": 0, "work_days": 3,
        })
        self.assertEqual(result["teams"], [
            {"members": ["alpha", "beta"], "germination": 1, "fixation": 1,
             "extraction": 1, "measurement": 0, "done": 3, "samples": 2},
            {"members": ["beta", "gamma"], "germination": 0, "fixation": 1,
             "extraction": 0, "measurement": 0, "done": 1, "samples": 1},
        ])
        self.assertEqual(
            [(r["username"], r["done"], r["team"], r["samples"]) for r in result["rows"]],
            [("alpha", 4, 3, 2), ("beta", 4, 4, 2), ("gamma", 1, 1, 1)],
        )
        self.assertEqual(result["rows"][0]["id"], self.alpha.pk)
        self.assertEqual(result["rows"][0]["name"], self.alpha.get_full_name())
        self.assertEqual(result["rows"][1]["name"], "")
        self.assertEqual(result["rows"][0]["measurement"], 1)
        self.assertEqual(result["rows"][1]["measurement"], 0)

    def test_dashboard_reads_all_volumes_once_alongside_card_activity(self):
        day = date(2026, 1, 21)
        self.mark(self.batch("01"), self.lead, "fixation", partners=[self.alpha, self.beta],
                  participated=False, day=day)
        for _ in range(30):
            self.report(day, self.beta, self.alpha, quantity=2)
        self.report(day, self.alpha, quantity=4, stage="measurement")
        self.report(day - timedelta(days=1), self.gamma)
        removed = self.report(day, self.gamma)
        removed.removed_at = timezone.now()
        removed.save(update_fields=["removed_at"])

        params = {"start": day.isoformat(), "end": day.isoformat()}
        with self.assertNumQueries(5):
            rows, teams, totals, work = statistics.dashboard_activity(*statistics._bounds(params))

        stats = self.stats(**params)
        self.assertEqual((rows, teams, totals), (stats["rows"], stats["teams"], stats["totals"]))
        journal = self.client.get(reverse("natcenter_totals"), params).json()
        self.assertEqual(work, {"totals": journal["totals"], "teams": journal["teams"]})
        self.assertEqual(work["totals"]["done"], 64)
        self.assertEqual((totals["done"], totals["samples"], totals["work_days"]), (1, 1, 2))
        self.assertEqual([row["username"] for row in rows], ["alpha", "beta"])
        self.assertEqual([row["volume_team"]["fixation"] for row in rows], [60, 60])
        self.assertEqual([row["volume_solo"]["measurement"] for row in rows], [4, 0])

    def test_dashboard_does_not_assign_volumes_without_participants_to_recorder(self):
        self.report(date(2026, 1, 21), quantity=8)
        with self.assertNumQueries(4):
            rows, teams, totals, work = statistics.dashboard_activity(None, None)
        self.assertEqual((rows, teams, totals["work_days"]), ([], [], 0))
        self.assertEqual(work["totals"]["fixation"], 8)
        self.assertEqual(work["teams"][0]["members"], [])

    def test_all_attempts_and_removals_but_only_current_completion(self):
        batch = self.batch("01")
        self.mark(batch, self.beta, "fixation", "failed", current=False)
        self.mark(batch, self.beta, "fixation", "failed", current=False)
        self.mark(batch, self.alpha, "fixation", current=False, partners=[self.gamma])
        self.mark(batch, self.lead, "fixation", "pending", current=False)
        self.mark(batch, self.alpha, "fixation", current=False)
        self.mark(batch, self.alpha, "fixation")
        self.mark(batch, self.beta, "germination", "failed")
        self.mark(batch, self.alpha, "measurement", "pending")
        result = self.stats()
        self.assertEqual(result["totals"], {
            "registered": 0, "germination": 0, "fixation": 1, "extraction": 0, "measurement": 0,
            "done": 1, "team": 0, "samples": 1, "failed": 3, "removed": 2, "work_days": 1,
        })
        self.assertEqual(result["teams"], [])
        self.assertEqual(
            [(r["username"], r["done"], r["failed"], r["removed"]) for r in result["rows"]],
            [("alpha", 1, 0, 1), ("beta", 0, 3, 0), ("manager", 0, 0, 1)],
        )

    def test_bulk_registrations_only_credit_recorded_registrar(self):
        Batch.objects.bulk_create([
            Batch(intake_code=code, crop="Тест", registered_by=self.alpha, extracted_on=None)
            for code in ("01", "02", "03")
        ])
        Batch.objects.create(intake_code="04", crop="Тест", extracted_by=self.beta, verified_by=self.lead)
        result = self.stats()
        self.assertEqual((result["start"], result["end"]), ("", ""))
        self.assertEqual(result["today"], timezone.localdate().isoformat())
        self.assertEqual(result["totals"]["registered"], 3)
        self.assertEqual(result["totals"]["work_days"], 0)
        self.assertEqual(result["totals"]["done"], 0)
        row, = result["rows"]
        self.assertEqual((row["username"], row["registered"], row["samples"]), ("alpha", 3, 0))

    @timezone.override("Asia/Yekaterinburg")
    def test_inclusive_local_dates_and_one_sided_ranges(self):
        midnight = datetime(2026, 6, 1, 19, tzinfo=dt_timezone.utc)
        day = "2026-06-02"
        for index, instant in enumerate((
            midnight - timedelta(microseconds=1), midnight,
            midnight + timedelta(days=1, microseconds=-1), midnight + timedelta(days=1),
        )):
            batch = self.batch(str(index), self.alpha)
            Batch.objects.filter(pk=batch.pk).update(created_at=instant)
            self.mark(batch, self.beta, "fixation", day=timezone.localdate(instant))
        for params, count in (({"start": day}, 3), ({"end": day}, 3), ({"start": day, "end": day}, 2)):
            with self.subTest(params=params):
                result = self.stats(**params)
                self.assertEqual(result["timezone"], "Asia/Yekaterinburg")
                self.assertEqual(result["start"], params.get("start", ""))
                self.assertEqual(result["end"], params.get("end", ""))
                self.assertEqual(result["totals"]["registered"], count)
                self.assertEqual(result["totals"]["done"], count)

    def test_superseded_completion_does_not_count_even_in_its_original_period(self):
        batch = self.batch("01")
        self.mark(batch, self.alpha, "measurement", current=False, day=date(2026, 1, 2))
        self.mark(batch, self.alpha, "measurement", day=date(2026, 2, 2))
        self.assertEqual(self.stats(end="2026-01-31")["rows"], [])
        self.assertEqual(self.stats(start="2026-02-01")["totals"]["done"], 1)

    def test_one_day_per_person_across_samples_teams_and_overlapping_reports(self):
        day = date(2026, 1, 21)
        first = self.batch("01")
        second = self.batch("02")
        self.mark(first, self.alpha, "germination", partners=[self.beta], day=day)
        self.mark(second, self.beta, "fixation", day=day)
        self.report(day, self.alpha, self.beta, self.gamma, quantity=70)
        self.report(day, self.beta, author=self.beta, stage="measurement", quantity=11)
        self.mark(
            second, self.lead, "extraction", partners=[self.beta, self.gamma], participated=False,
            day=day + timedelta(days=1),
        )
        self.report(day + timedelta(days=2), self.alpha)

        with self.assertNumQueries(8):
            result = self.stats()
        self.assertEqual(
            {r["username"]: r["work_days"] for r in result["rows"]},
            {"alpha": 2, "beta": 2, "gamma": 2},
        )
        self.assertEqual(result["totals"]["work_days"], 6)
        self.assertEqual(result["totals"]["done"], 3)
        self.assertEqual(result["totals"]["team"], 2)
        self.assertEqual(result["totals"]["samples"], 2)
        self.assertEqual(result["totals"]["measurement"], 0)
        first_day = self.stats(start=day, end=day)
        self.assertEqual(first_day["totals"]["work_days"], 3)
        self.assertEqual(first_day["totals"]["done"], 2)
        last_day = self.stats(start=day + timedelta(days=2))
        row, = last_day["rows"]
        self.assertEqual((row["username"], row["work_days"], row["done"]), ("alpha", 1, 0))
        self.assertEqual(last_day["totals"]["work_days"], 1)
        self.assertEqual(last_day["teams"], [])

    def test_removing_report_preserves_day_only_for_other_active_work(self):
        day = date(2026, 2, 10)
        report = self.report(day, self.alpha, self.beta)
        self.mark(self.batch("01"), self.alpha, "fixation", day=day)
        self.assertEqual(self.stats()["totals"]["work_days"], 2)
        report.removed_at = timezone.now()
        report.removed_by = self.lead
        report.save(update_fields=["removed_at", "removed_by"])
        result = self.stats()
        self.assertEqual(result["totals"]["work_days"], 1)
        row, = result["rows"]
        self.assertEqual(row["username"], "alpha")

    def test_replaced_team_and_cancelled_mark_do_not_earn_days(self):
        batch = self.batch("01")
        day = date(2026, 3, 10)
        self.mark(batch, self.alpha, "fixation", partners=[self.beta], current=False, day=day)
        self.mark(batch, self.alpha, "fixation", partners=[self.gamma], day=day)
        self.mark(batch, self.beta, "measurement", current=False, day=day)
        self.mark(batch, self.beta, "measurement", "pending", day=day + timedelta(days=1))
        result = self.stats(start=day, end=day)
        self.assertEqual(
            {r["username"]: r["work_days"] for r in result["rows"]}, {"alpha": 1, "gamma": 1},
        )
        self.assertEqual(result["totals"]["work_days"], 2)
        next_day = self.stats(start=day + timedelta(days=1))
        self.assertEqual(next_day["totals"]["work_days"], 0)
        self.assertEqual(next_day["totals"]["removed"], 1)

    def test_solo_counts_and_days_exclude_teams_and_unlabelled_volumes(self):
        day = date(2026, 2, 1)
        first = self.batch("01")
        self.mark(first, self.alpha, "fixation", day=day)
        self.mark(self.batch("02"), self.alpha, "fixation", day=day)
        self.mark(self.batch("03"), self.alpha, "fixation", day=day + timedelta(days=1))
        self.mark(first, self.lead, "measurement", day=day, participated=False, partners=[self.alpha])
        self.mark(first, self.beta, "extraction", day=day + timedelta(days=2), partners=[self.alpha])
        self.mark(first, self.alpha, "germination", current=False, day=day + timedelta(days=3))
        self.report(day, self.alpha, self.beta, quantity=12)
        self.report(day, self.alpha, self.beta, quantity=13)
        self.report(day + timedelta(days=3), self.alpha, stage="germination", quantity=8)
        self.report(day, self.gamma, quantity=14)
        removed = self.report(day, self.beta, quantity=33)
        removed.removed_at = timezone.now()
        removed.save(update_fields=["removed_at"])
        with self.assertNumQueries(8):
            result = self.stats()
        people = {row["username"]: row for row in result["rows"]}
        self.assertEqual(set(people), {"alpha", "beta", "gamma"})
        alpha, beta, gamma = (people[key] for key in ("alpha", "beta", "gamma"))
        zero = dict.fromkeys(Event.Stage.values, 0)
        self.assertEqual(alpha["solo_stages"], {**zero, "fixation": 3, "measurement": 1})
        self.assertEqual(alpha["solo_stage_days"], {**zero, "fixation": 2, "measurement": 1})
        self.assertEqual(alpha["solo_days"], 2)
        self.assertEqual(alpha["work_days"], 4)
        self.assertEqual(alpha["volume_solo"], {**zero, "germination": 8})
        self.assertEqual(alpha["volume_team"], {**zero, "fixation": 25})
        self.assertEqual(beta["volume_team"], alpha["volume_team"])
        self.assertEqual(beta["volume_solo"], zero)
        self.assertEqual(gamma["volume_solo"], {**zero, "fixation": 14})
        self.assertEqual(gamma["volume_team"], zero)
        for person in (beta, gamma):
            self.assertEqual(person["solo_stages"], zero)
            self.assertEqual(person["solo_stage_days"], zero)
            self.assertEqual(person["solo_days"], 0)
        self.assertEqual(result["totals"]["done"], 5)
        self.assertNotIn("volume_team", result["totals"])
        self.assertNotIn("solo_stages", result["teams"][0])
        earlier = self.stats(end=day)
        alpha = next(row for row in earlier["rows"] if row["username"] == "alpha")
        self.assertEqual(alpha["solo_days"], 1)
        self.assertEqual(alpha["volume_solo"], zero)

    def test_detail_requires_lead_or_admin_and_valid_parameters(self):
        url = reverse("natcenter_stats_person")
        params = {"person": self.alpha.pk}
        self.client.logout()
        self.assertEqual(self.client.get(url, params).status_code, 401)
        for user in (self.alpha, self.beta):
            self.client.force_login(user)
            self.assertEqual(self.client.get(url, params).status_code, 403)
        self.client.force_login(get_user_model().objects.create_superuser("root", password=None))
        self.assertEqual(self.detail(self.alpha), {"total": 0, "rows": [], "page": 1, "pages": 1})
        self.assertEqual(self.client.post(url, params).status_code, 405)
        self.assertEqual(self.client.get(url, {"person": 12345678}).status_code, 404)
        for invalid in (
            {}, {"person": -1}, {"person": 2**63}, {"person": "bob"},
            {**params, "stage": "bad"}, {**params, "start": "2026-02-29"},
            {**params, "start": "2026-01-02", "end": "2026-01-01"},
        ):
            with self.subTest(params=invalid):
                response = self.client.get(url, invalid)
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.json())

    def test_detail_includes_only_active_work_for_actual_participants(self):
        day = date(2026, 2, 1)
        batch = self.batch("001")
        batch.accession = NatCenterAccession.objects.create(
            crop=batch.crop, crop_key="тест", catalog_number="0009", variety="Сорт А", created_by=self.lead,
        )
        batch.save(update_fields=["accession"])
        self.mark(batch, self.alpha, "fixation", day=day, partners=[self.gamma, self.beta])
        self.mark(batch, self.lead, "measurement", day=day + timedelta(days=1),
                  partners=[self.alpha], participated=False)
        self.mark(batch, self.alpha, "extraction", day=day, participated=False, partners=[self.gamma])
        self.mark(batch, self.alpha, "germination", "failed", day=day)
        self.mark(batch, self.alpha, "measurement", "pending", day=day, current=False)
        self.mark(batch, self.alpha, "measurement", day=day, current=False)
        self.report(day, self.gamma, author=self.alpha)
        self.report(day + timedelta(days=2), self.beta, self.alpha, quantity=37)
        removed = self.report(day, self.alpha, quantity=32)
        removed.removed_at = timezone.now()
        removed.save(update_fields=["removed_at"])

        result = self.detail(self.alpha)
        self.assertEqual(result["total"], 3)
        volume, sole, shared = result["rows"]
        self.assertEqual(volume, {
            "worked_on": "2026-02-03", "stage": "fixation", "code": "", "crop": "",
            "catalog_number": "", "variety": "", "quantity": 37,
            "participants": ["alpha", "beta"], "actor": "manager",
        })
        self.assertEqual(sole, {
            "worked_on": "2026-02-02", "stage": "measurement", "code": "001", "crop": "Тест",
            "catalog_number": "0009", "variety": "Сорт А", "quantity": 1,
            "participants": ["alpha"], "actor": "manager",
        })
        self.assertEqual(shared["participants"], ["alpha", "beta", "gamma"])
        self.assertEqual(shared["actor"], "alpha")
        self.assertEqual(self.detail(self.alpha, stage="fixation")["rows"], [volume, shared])
        self.assertEqual(self.detail(self.alpha, end="2026-02-02")["rows"], [sole, shared])
        self.assertEqual(self.detail(self.alpha, start="2026-02-02", end="2026-02-02")["rows"], [sole])
        self.assertEqual(self.detail(self.alpha, start="2026-02-03", stage="fixation")["rows"], [volume])
        self.assertEqual(self.detail(self.lead)["rows"], [])

    def test_detail_paginates_both_sources_with_stable_ties_and_bounded_queries(self):
        day = date(2026, 2, 1)
        stamp = datetime(2026, 2, 1, 12, tzinfo=dt_timezone.utc)
        for i in range(13):
            self.mark(self.batch(f"NC-{i}"), self.beta, "fixation", partners=[self.alpha], day=day)
            self.report(day, self.alpha, self.beta, quantity=100 + i)
        Event.objects.filter(worked_on=day).update(recorded_at=stamp)
        NatCenterWorkTotal.objects.filter(worked_on=day).update(created_at=stamp)
        first = self.detail(self.alpha)
        # Сессия и права (3), сотрудник (1), количество и срез UNION ALL (2),
        # карточки и общие записи с командами (по 2 на каждый источник).
        with self.assertNumQueries(10):
            middle = self.detail(self.alpha, page=2)
        last = self.detail(self.alpha, page=3)
        self.assertEqual((middle["page"], middle["pages"], middle["total"]), (2, 3, 26))
        self.assertEqual([len(page["rows"]) for page in (first, middle, last)], [12, 12, 2])
        rows = first["rows"] + middle["rows"] + last["rows"]
        self.assertEqual([row["code"] for row in rows[:13]], [f"NC-{i}" for i in range(12, -1, -1)])
        self.assertEqual([row["quantity"] for row in rows[13:]], list(range(112, 99, -1)))
        self.assertEqual(middle, self.detail(self.alpha, page=2))
