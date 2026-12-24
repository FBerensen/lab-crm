from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connections
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone as django_timezone

from .models import Instrument, InstrumentBooking


START = datetime(2030, 5, 6, 20, 30, tzinfo=timezone.utc)
END = START + timedelta(hours=1)


class BookingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user("operator", is_staff=True)
        cls.instrument = Instrument.objects.create(name="Прибор", code="BK-1")

    def booking(self, **kwargs):
        fields = dict(instrument=self.instrument, user=self.user, start_time=START,
                      end_time=END, purpose="Проверка")
        return InstrumentBooking(**{**fields, **kwargs})

    def test_missing_instrument_raises_validation_error(self):
        for instrument_id in (None, -1):
            with self.subTest(instrument_id=instrument_id):
                booking = self.booking()
                booking.instrument_id = instrument_id
                for validate in (booking.full_clean, booking.save):
                    with self.assertRaises(ValidationError) as error:
                        validate()
                    self.assertIn("instrument", error.exception.message_dict)

    def test_status_is_rechecked_when_saving_cached_instrument(self):
        booking = self.booking()
        for status in (Instrument.Status.MAINTENANCE, Instrument.Status.BROKEN):
            Instrument.objects.filter(pk=self.instrument.pk).update(status=status)
            with self.assertRaisesMessage(ValidationError, "недоступен"):
                booking.save()
        self.assertFalse(InstrumentBooking.objects.exists())

    def test_adjacent_bookings_and_editing_own_interval(self):
        first = self.booking()
        first.save()
        self.booking(start_time=END, end_time=END + timedelta(minutes=10)).save()
        first.purpose = "Обновление"
        first.save()
        first.end_time = END + timedelta(minutes=1)
        with self.assertRaisesMessage(ValidationError, "пересекается"):
            first.save()
        first.refresh_from_db()
        self.assertEqual(first.end_time, END)

    def test_end_must_be_after_start(self):
        for end_time in (START, START - timedelta(minutes=1)):
            with self.assertRaisesMessage(ValidationError, "позже времени начала"):
                self.booking(end_time=end_time).save()

    def test_same_interval_is_available_on_another_instrument(self):
        self.booking().save()
        other = Instrument.objects.create(name="Второй прибор", code="BK-4")
        self.booking(instrument=other).save()
        self.assertEqual(InstrumentBooking.objects.count(), 2)

    @django_timezone.override("Europe/Moscow")
    def test_conflict_and_label_show_local_time_across_midnight(self):
        first = self.booking()
        first.save()
        first.refresh_from_db()
        local_interval = "06.05 23:30–07.05 00:30"
        self.assertIn(local_interval, str(first))
        with self.assertRaisesMessage(ValidationError, local_interval):
            self.booking().save()


class BookingAdminTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user("staff", is_staff=True)
        self.other = get_user_model().objects.create_user("other", is_staff=True)
        instrument = Instrument.objects.create(name="Прибор", code="BK-2")
        self.payload = {
            "instrument": instrument.pk,
            "user": self.other.pk,
            "start_time_0": "2030-05-06", "start_time_1": "12:00",
            "end_time_0": "2030-05-06", "end_time_1": "13:00",
            "purpose": "Бронь",
        }
        self.add = reverse("admin:lab_instrumentbooking_add")

    def test_staff_cannot_assign_booking_to_another_user(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.post(self.add, self.payload).status_code, 302)
        booking = InstrumentBooking.objects.get()
        self.assertEqual(booking.user, self.staff)
        change = reverse("admin:lab_instrumentbooking_change", args=[booking.pk])
        self.payload["purpose"] = "Изменение"
        self.assertEqual(self.client.post(change, self.payload).status_code, 302)
        booking.refresh_from_db()
        self.assertEqual(booking.user, self.staff)
        self.assertEqual(booking.purpose, "Изменение")

    def test_admin_can_assign_but_other_staff_cannot_edit(self):
        admin = get_user_model().objects.create_superuser("admin")
        self.client.force_login(admin)
        self.assertEqual(self.client.post(self.add, self.payload).status_code, 302)
        booking = InstrumentBooking.objects.get()
        self.assertEqual(booking.user, self.other)
        self.client.force_login(self.staff)
        change = reverse("admin:lab_instrumentbooking_change", args=[booking.pk])
        self.assertEqual(self.client.post(change, self.payload).status_code, 403)


@skipUnlessDBFeature("has_select_for_update")
class ConcurrentBookingTests(TransactionTestCase):
    def test_only_one_writer_can_book_an_empty_interval(self):
        user = get_user_model().objects.create_user("operator", is_staff=True)
        instrument = Instrument.objects.create(name="Прибор", code="BK-3")
        ready = Barrier(2, timeout=10)

        def reserve():
            try:
                ready.wait()
                InstrumentBooking.objects.create(
                    user_id=user.pk, instrument_id=instrument.pk,
                    start_time=START, end_time=END, purpose="Бронь",
                )
                return "saved"
            except ValidationError as error:
                self.assertIn("пересекается", str(error))
                return "conflict"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [pool.submit(reserve) for _ in range(2)]
            self.assertCountEqual([future.result() for future in results], ["saved", "conflict"])
        self.assertEqual(InstrumentBooking.objects.count(), 1)
