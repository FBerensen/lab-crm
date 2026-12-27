"""Общее расписание сотрудников и выбор суток по местному времени."""
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Instrument, InstrumentBooking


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
        self.assertEqual([s["name"] for s in data["sections"]], ["ПЦР", "Форезы", "Выделение", "Остальные"])
        self.assertEqual([b["instrument_id"] for b in data["bookings"]], [device.pk])
        self.assertFalse(self.rows(section="extraction", day="2030-05-06"))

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
