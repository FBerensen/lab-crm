"""Общее расписание сотрудников и выбор суток по местному времени."""
from datetime import datetime, timedelta, timezone
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.timezone import localdate

from .models import Instrument, InstrumentBooking, InstrumentService
from .schedule import service_due_count


@override_settings(TIME_ZONE="Europe/Moscow")
class ScheduleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        create = get_user_model().objects.create_user
        cls.employee = create("operator", is_staff=True)
        cls.colleague = create("peer", first_name="Алина", last_name="Тестова", is_staff=True)
        cls.device = Instrument.objects.create(name="Прибор А", code="QA-1")
        cls.gel = Instrument.objects.create(name="Прибор Б", code="QA-2", kind=Instrument.Kind.ELECTROPHORESIS)
        cls.start = datetime(2030, 5, 6, 20, 30, tzinfo=timezone.utc)  # 23:30 МСК
        cls.url = reverse("api_equipment")

    def setUp(self):
        self.client.force_login(self.employee)

    def book(self, device=None, offset=0, minutes=60, user=None):
        start = self.start + timedelta(minutes=offset)
        return InstrumentBooking.objects.create(
            user=user or self.colleague, instrument=device or self.device, purpose="Общая бронь",
            start_time=start, end_time=start + timedelta(minutes=minutes),
        )

    def rows(self, **filters):
        response = self.client.get(self.url, filters)
        self.assertEqual(response.status_code, 200)
        return response.json()["bookings"]

    def test_staff_see_names_and_time_for_their_section(self):
        self.book()
        self.book(self.gel, user=self.employee)
        row, = self.rows(section="pcr", day="2030-05-06")
        self.assertEqual(row["name"], "Алина Тестова")
        self.assertFalse(row["mine"])
        self.assertEqual(row["start_time"], "2030-05-06T23:30:00+03:00")
        self.assertEqual(row["end_time"], "2030-05-07T00:30:00+03:00")
        row, = self.rows(section="gels", day="2030-05-06")
        self.assertEqual(row["name"], "operator")
        self.assertTrue(row["mine"])
        self.assertNotIn("email", row)

    def test_calendar_includes_overlap_without_midnight_duplicates(self):
        past = self.book(offset=-60, minutes=60)
        overnight = self.book()
        self.book(self.gel, minutes=30)
        with patch("equipment.schedule.current_time", return_value=self.start):
            self.assertEqual([b["id"] for b in self.rows(day="tomorrow")], [overnight.pk])
            self.assertEqual([b["id"] for b in self.rows(day="today", instrument=self.device.pk)],
                             [past.pk, overnight.pk])
            self.assertEqual([b["id"] for b in self.rows(instrument=self.device.pk)], [overnight.pk])
            self.assertFalse(self.rows(day="2030-05-08"))

    def test_section_order_automatic_mapping_and_override(self):
        device = Instrument.objects.create(name="Общий", code="QA-3", kind="centrifuge")
        self.assertEqual(device.section, "extraction")
        self.assertEqual(Instrument(kind="nanodrop").section, "extraction")
        self.assertEqual(Instrument(kind="sequencer").section, "other")
        device.booking_section = "other"
        device.save()
        self.book(device)
        data = self.client.get(self.url, {"day": "2030-05-06", "section": "other"}).json()
        self.assertEqual([s["name"] for s in data["sections"]],
                         ["ПЦР", "Гель-электрофорез", "Выделение ДНК", "Генетические анализаторы"])
        self.assertEqual([b["instrument_id"] for b in data["bookings"]], [device.pk])
        self.assertFalse(self.rows(section="extraction", day="2030-05-06"))

    def test_week_returns_every_intersecting_booking_once(self):
        self.book(minutes=30)  # До полуночи накануне.
        first = self.book(offset=360, minutes=1800)
        last = self.book(offset=7 * 1440)
        self.book(offset=7 * 1440 + 60)
        self.book(device=self.gel, offset=120)
        with self.assertNumQueries(5):
            result = self.client.get(self.url, {"day": "2030-05-07", "days": 7, "section": "pcr"}).json()
        self.assertEqual((result["day"], result["days"]), ("2030-05-07", 7))
        self.assertEqual([b["id"] for b in result["bookings"]], [first.pk, last.pk])
        self.assertEqual([b["id"] for b in self.rows(day="2030-05-08", days=2)], [first.pk])
        for args in [{"days": "7"}, {"days": "8", "day": "today"}, {"days": "0", "day": "today"},
                     {"days": "1.5", "day": "tomorrow"}, {"days": "7", "day": "9998-12-29"}]:
            with self.subTest(args=args):
                self.assertEqual(self.client.get(self.url, args).status_code, 400)

    def test_four_gel_chambers_have_independent_calendars(self):
        response = self.client.get(self.url, {"section": "gels", "day": "2030-05-06"})
        gels = [i for i in response.json()["instruments"] if i["section"] == "gels" and i["id"] != self.gel.pk]
        self.assertEqual([i["name"] for i in gels], [
            "Bio-Rad №1", "Bio-Rad №2", "Thermo Fisher №1", "Thermo Fisher №2",
        ])
        for item in gels:
            data = dict(instrument_id=item["id"], start_time="2030-05-06T09:17",
                        end_time="2030-05-06T10:43", purpose="Проверка расписания")
            self.assertEqual(self.client.post(self.url, data, content_type="application/json").status_code, 201)
        self.assertEqual(self.client.post(self.url, data, content_type="application/json").status_code, 400)
        rows = self.rows(section="gels", day="2030-05-06")
        self.assertEqual(len(rows), 4)
        self.assertTrue(all(b["start_time"][11:16] == "09:17" and b["end_time"][11:16] == "10:43" for b in rows))

    def test_gel_upgrade_preserves_bookings_and_custom_devices(self):
        upgrade = import_module("lab.migrations.0048_gel_chambers").add_chambers
        old = Instrument.objects.get(code="GEL-1")
        booking = self.book(old)
        Instrument.objects.filter(pk=old.pk).update(
            name="Камера горизонтального фореза №1", status="maintenance", room="К-61",
        )
        Instrument.objects.filter(code="GEL-2").update(name="Своя камера")
        for _ in range(2):
            upgrade(apps, SimpleNamespace(connection=connection))
        booking.refresh_from_db()
        self.assertEqual(booking.instrument_id, old.pk)
        self.assertEqual(booking.instrument.name, "Bio-Rad №1")
        self.assertEqual(booking.instrument.room, "К-61")
        self.assertEqual(booking.instrument.status, "maintenance")
        self.assertEqual(Instrument.objects.get(code="GEL-2").name, "Своя камера")
        self.assertEqual(Instrument.objects.filter(name="Bio-Rad №2").count(), 1)

    def test_filter_before_pagination_and_bounded_queries(self):
        # 101 более ранняя запись на другом приборе.
        InstrumentBooking.objects.bulk_create([
            InstrumentBooking(instrument=self.device, user=self.employee, purpose="Резерв",
                              start_time=self.start + timedelta(minutes=i),
                              end_time=self.start + timedelta(minutes=i+1)) for i in range(101)
        ])
        chosen = self.book(self.gel, offset=130)
        with patch("equipment.schedule.current_time", return_value=self.start):
            self.assertEqual([b["id"] for b in self.rows(instrument=self.gel.pk)], [chosen.pk])
            with self.assertNumQueries(5):  # Сессия, сотрудник, приборы, количество записей и страница.
                first = self.rows(section="pcr")
            self.assertEqual(len(first), 20)
            last = self.rows(section="pcr", page=6)
            self.assertEqual(len(last), 1)
            self.assertLess(first[-1]["start_time"], last[0]["start_time"])

    def test_invalid_queries_and_permissions(self):
        for filters in [{"day": "2030-02-30"}, {"day": "9999-12-31"}, {"section": "unknown"},
                        {"section": "gels", "instrument": self.device.pk}, {"instrument": "-1"}, {"page": "0"}]:
            with self.subTest(filters=filters):
                self.assertEqual(self.client.get(self.url, filters).status_code, 400)
        self.client.logout()
        self.assertEqual(self.client.get(self.url, {"section": "pcr"}).status_code, 401)
        self.client.force_login(get_user_model().objects.create_user("visitor"))
        self.assertEqual(self.client.get(self.url, {"day": "today"}).status_code, 403)

    def test_activity_calendar_includes_legacy_bookings_and_parallel_staff(self):
        legacy = Instrument.objects.create(name="Прежний прибор", code="OLD", kind="centrifuge")
        self.book(legacy)
        params = dict(activity="rna", start_time=self.start.isoformat(),
                      end_time=(self.start + timedelta(hours=1)).isoformat())

        def post(**extra):
            return self.client.post(self.url, {**params, **extra}, content_type="application/json")

        for invalid in [dict(checklist=["x"]), dict(checklist=["kits"] * 2),
                        dict(instrument_id=legacy.pk), dict(activity="unknown")]:
            self.assertEqual(post(**invalid).status_code, 400)
        self.assertEqual(post(checklist=["kits"]).status_code, 201)
        self.assertEqual(post().status_code, 400)
        self.client.force_login(self.colleague)
        self.assertEqual(post().status_code, 201)
        query = {"section": "extraction", "day": "2030-05-06"}
        self.assertEqual(len(self.rows(**query)), 3)
        first, second = self.rows(activity="rna", **query)
        self.assertIsNone(first["instrument_id"])
        self.assertEqual(first["checklist"], ["kits"])
        self.assertEqual(second["checklist"], [])
        self.assertTrue(second["mine"])
        self.assertFalse(self.rows(section="pcr", day=query["day"]))
        self.assertEqual(self.client.get(self.url, dict(section="pcr", activity="rna")).status_code, 400)

    def test_service_reminder_on_day_fourteen_and_one_record_per_day(self):
        instrument = Instrument.objects.create(name="Нанофор", code="QA-5", service_required=True)
        today = localdate()

        def post(day, **extra):
            payload = dict(action="service", instrument_id=instrument.pk, performed_on=day.isoformat())
            return self.client.post(self.url, {**payload, **extra}, content_type="application/json")

        def card():
            logs = self.client.get(self.url, {"section": "other"}).json()["service"]
            return next(c for c in logs["cards"] if c["id"] == instrument.pk)

        count = service_due_count()
        self.assertTrue(card()["due"])
        self.assertEqual(post(today + timedelta(days=1)).status_code, 400)
        self.assertEqual(post(today, instrument_id=self.device.pk).status_code, 400)
        self.assertEqual(post(today, performed_by=self.colleague.pk).status_code, 400)
        self.assertEqual(post(today - timedelta(days=14)).status_code, 201)
        self.assertEqual(card()["next"], today.isoformat())
        self.assertTrue(card()["due"])
        self.assertEqual(service_due_count(), count)
        self.assertEqual(post(today).status_code, 201)
        self.client.force_login(self.colleague)
        self.assertFalse(post(today).json()["created"])
        self.assertEqual(InstrumentService.objects.get(instrument=instrument, performed_on=today).performed_by,
                         self.employee)
        self.assertEqual(card()["next"], (today + timedelta(days=14)).isoformat())
        self.assertFalse(card()["due"])
        self.assertEqual(service_due_count(), count - 1)
