from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from lab.models import Lot


class StockPagesTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("stock-view", is_staff=True))
        self.path = "/api/warehouse/"

    def stock(self, **filters):
        response = self.client.get(self.path, {"view": "stock", **filters})
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_filter_including_zero_and_boundaries(self):
        today = timezone.localdate()
        Lot.objects.create(code="A", name="Чернила", released=False, expiry=today,
                           quantity=Decimal("0.3"), reserved=Decimal("0.1"), minimum=Decimal("0.2"), unit="мл")
        Lot.objects.create(code="B", name="Бумага", expiry=today - timedelta(days=1),
                           quantity=2, reserved=1, minimum=2, unit="шт")
        self.assertEqual(self.stock()["summary"], {"total": 2, "low": 1, "pending": 1, "expired": 1})
        for state, code in (("pending", "A"), ("expired", "B"), ("low", "B")):
            row, = self.stock(state=state)["lots"]
            self.assertEqual(row["code"], code)
        self.assertEqual(self.stock(state="pending", q="бумага")["total"], 0)
        self.assertEqual(self.stock(q="ЧЕРНИЛА")["total"], 1)
        self.assertEqual(self.client.get(self.path, {"view": "stock", "state": "unknown"}).status_code, 400)
        self.assertEqual(set(self.client.get(self.path).json()), {"lots", "places"})

    def test_large_warehouse_has_no_hidden_tail_or_per_lot_queries(self):
        Lot.objects.bulk_create([Lot(code=f"STOCK-{n:03}", name="Метка", unit="шт") for n in range(105)])
        with CaptureQueriesContext(connection) as captured:
            data = self.stock(page=1)
        self.assertLessEqual(len(captured), 5)
        self.assertEqual((len(data["lots"]), data["total"], data["pages"]), (30, 105, 4))
        pages = [self.stock(page=n)["lots"] for n in range(1, 5)]
        self.assertEqual(len({lot["id"] for page in pages for lot in page}), 105)
        self.assertEqual(self.stock(q="stock-104")["lots"][0]["code"], "STOCK-104")
        self.assertEqual(self.stock(q="отсутствует")["lots"], [])
