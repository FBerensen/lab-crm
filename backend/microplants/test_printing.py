"""Учёт уникальных этикеток и проверка режима просмотра демопаспорта."""
from concurrent.futures import ThreadPoolExecutor
from unittest import skipUnless
from uuid import UUID, uuid4

import qrcode
from django.contrib.auth import get_user_model
from django.db import connection, connections
from django.test import Client, RequestFactory, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from .models import PlantBatch, PlantCard, PlantLabel, PlantLabelRun

BASE = "/api/microplants/"


class PrintFixture:
    def setUp(self):
        super().setUp()
        create = get_user_model().objects.create_user
        self.staff = create("operator", is_staff=True)
        self.other = create("other", is_staff=True, first_name="Вера", last_name="Тестова")
        today = timezone.localdate()
        batch = PlantBatch.objects.create(
            code="С-01", code_key="с-01", title="Учебная партия", date=today,
            created_by=self.staff, prepared_by=self.other,
        )
        self.card, self.second = [
            PlantCard.objects.create(
                code=code, code_key=code.casefold(), crop="Яблоня", quantity=4, location="Зал 2",
                date=today, owner=self.staff, created_by=self.staff, batch=batch,
            ) for code in ("МКР-001", "МКР-002")
        ]
        self.url = f"{BASE}{self.card.token}/labels/"
        self.second_url = f"{BASE}{self.second.token}/labels/"
        self.client.force_login(self.staff)

    def body(self, count=1):
        return {"uid": str(uuid4()), "count": count, "revision": self.card.revision}

    def issue(self, data, status=201, url=None):
        response = self.client.post(url or self.url, data, content_type="application/json")
        self.assertEqual(response.status_code, status, response.content[:200])
        if status in (200, 201):
            return response.json()["labels"]


class PrintTests(PrintFixture, TestCase):
    def test_staff_access_and_unknown_tokens(self):
        label, = self.issue(self.body())
        lookup = f'{BASE}labels/{label["token"]}/'
        self.assertEqual(self.client.get(f"{BASE}labels/{uuid4()}/").status_code, 404)
        self.assertEqual(self.client.get(f"{BASE}{uuid4()}/labels/").status_code, 404)
        self.client.logout()
        for status in (401, 403):
            if status == 403:
                self.client.force_login(get_user_model().objects.create_user("visitor"))
            self.issue(self.body(), status)
            self.issue({"uid": str(uuid4()), "items": []}, status, BASE + "labels/")
            for url in (lookup, self.url):
                self.assertEqual(self.client.get(url).status_code, status)
        self.assertEqual(PlantLabel.objects.count(), 1)

    def test_bad_request_or_stale_card_never_allocates_numbers(self):
        for count in (0, -1, 51, True, 1.5, "2", None):
            with self.subTest(count=count):
                self.issue(self.body(count), 400)
        for body in ({}, dict(self.body(), uid="x"), dict(self.body(), actor=self.other.pk)):
            self.issue(body, 400)
        stale = self.body()
        PlantCard.objects.filter(pk=self.card.pk).update(revision=2)
        self.issue(stale, 409)
        self.assertFalse(PlantLabelRun.objects.exists())
        self.assertFalse(PlantLabel.objects.exists())

    def test_repeat_returns_same_labels_uid_bound_to_author_card_and_count(self):
        data = self.body(3)
        first = self.issue(data)
        self.assertEqual(self.issue(data, 200), first)
        self.issue(dict(data, count=2), 409)
        self.issue(data, 409, self.second_url)
        self.client.force_login(self.other)
        self.issue(data, 409)
        self.assertEqual(PlantLabelRun.objects.get().actor_id, self.staff.pk)
        self.assertEqual(PlantLabel.objects.count(), 3)

    def batch(self):
        return {"uid": str(uuid4()), "items": [
            {"token": str(card.token), "count": n, "revision": card.revision}
            for card, n in [(self.second, 2), (self.card, 1)]
        ]}

    def test_batch_print_preserves_order_history_and_retry(self):
        data = self.batch()
        url = BASE + "labels/"
        labels = self.issue(data, url=url)
        self.assertEqual(self.issue(data, 200, url), labels)
        self.assertEqual(len({label["serial"] for label in labels}), 3)
        self.assertEqual(len({label["token"] for label in labels}), 3)
        for label, card in zip(labels, (self.second, self.second, self.card), strict=True):
            self.assertEqual(label["card"], str(card.token))
            self.assertEqual(self.client.get(f'{url}{label["token"]}/').json()["card"], str(card.token))
        for history, expected in [(self.url, labels[2:]), (self.second_url, labels[:2])]:
            self.assertEqual({row["serial"] for row in self.client.get(history).json()["rows"]},
                             {label["serial"] for label in expected})
        self.issue(dict(data, items=data["items"][::-1]), 409, url)
        self.issue(dict(data, items=data["items"][:1]), 409, url)
        self.assertEqual(PlantLabel.objects.count(), 3)

    def test_batch_validates_entire_selection_before_issuing(self):
        data = self.batch()
        url = BASE + "labels/"
        first, second = data["items"]
        for items in (None, [], [None], [first, first], [first, dict(second, count=49)],
                      [first, dict(second, count=True)], [first, dict(second, token="x")],
                      [first, dict(second, revision=0)], [first, dict(second, actor=1)]):
            with self.subTest(items=items):
                self.issue(dict(data, items=items), 400, url)
        self.issue(dict(data, items=[first, dict(second, token=str(uuid4()))]), 404, url)
        PlantCard.objects.filter(pk=self.card.pk).update(revision=2)
        self.issue(data, 409, url)
        self.assertFalse(PlantLabelRun.objects.exists())
        self.assertFalse(PlantLabel.objects.exists())

    def assert_qr(self, rows, url):
        expected = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4)
        expected.add_data(url)
        self.assertEqual([[int(bit) for bit in row] for row in rows], expected.get_matrix())
        self.assertEqual(rows[:4] + rows[-4:], ["0" * len(rows)] * 8)
        self.assertTrue(all(row[:4] == row[-4:] == "0000" for row in rows))

    @override_settings(CRM_PUBLIC_URL="")
    def test_preview_uses_card_link_and_does_not_issue_numbers(self):
        data = self.client.get(self.url, {"preview": 1}).json()
        self.assert_qr(data["preview"], f"http://testserver/microplants/{self.card.token}")
        self.assertEqual(data["rows"], [])
        self.assertFalse(PlantLabelRun.objects.exists())
        self.assertFalse(PlantLabel.objects.exists())

    @override_settings(CRM_PUBLIC_URL="https://crm.example.org")
    def test_distinct_printed_codes_point_to_same_live_card(self):
        labels = self.issue(self.body(3)) + self.issue(self.body())
        self.assertEqual(len(labels), 4)
        self.assertEqual(len({label["serial"] for label in labels}), 4)
        self.assertEqual(len({UUID(label["token"]) for label in labels}), 4)
        self.assertEqual(len({tuple(label["modules"]) for label in labels}), 4)
        for label in labels:
            token = label["token"]
            self.assert_qr(label["modules"], f"https://crm.example.org/labels/{token}")
            resolved = self.client.get(f"{BASE}labels/{token}/").json()
            self.assertEqual(resolved["card"], str(self.card.token))
            self.assertEqual(resolved["serial"], label["serial"])
        found = self.client.get(BASE, {"q": labels[0]["serial"].lower()}).json()
        self.assertEqual([row["token"] for row in found["rows"]], [str(self.card.token)])
        self.assertEqual(self.client.get(BASE, {"q": "L999999-FFFFFF"}).json()["total"], 0)
        self.card.refresh_from_db()
        self.assertEqual(self.card.quantity, 4)

    def test_history_is_scoped_and_cursor_survives_another_run(self):
        issued = self.issue(self.body(21))
        self.issue(self.body(), url=self.second_url)
        first = self.client.get(self.url).json()
        self.assertEqual(len(first["rows"]), 20)
        self.issue(self.body())
        last = self.client.get(self.url, {"before": first["next"]}).json()
        self.assertEqual(len(last["rows"]), 1)
        self.assertIsNone(last["next"])
        rows = first["rows"] + last["rows"]
        self.assertEqual({r["serial"] for r in rows}, {r["serial"] for r in issued})
        self.assertEqual({r["token"] for r in rows}, {r["token"] for r in issued})
        self.assertTrue(all(r["actor"] and r["created_at"] for r in rows))
        for invalid in ("x", 0, -1, 2**64):
            self.assertEqual(self.client.get(self.url, {"before": invalid}).status_code, 400)


@override_settings(LAB_DEMO=True, LAB_DEMO_WIFI=True, CRM_PUBLIC_URL="http://192.168.1.24:5500",
                   ALLOWED_HOSTS=["192.168.1.24", "testserver"])
class PhonePrintTests(PrintFixture, TestCase):
    def scan(self, path, method="GET", expected=200):
        from . import phone

        environ = RequestFactory().generic(
            method, path, HTTP_HOST="192.168.1.24:5500", REMOTE_ADDR="192.168.1.25",
        ).environ
        response = {}

        def start_response(status, headers, exc_info=None):
            response.update(status=int(status.split()[0]), headers=dict(headers))

        result = phone.application(environ, start_response)
        try:
            html = b"".join(result).decode()
        finally:
            if hasattr(result, "close"):
                result.close()
        self.assertEqual(response["status"], expected)
        self.assertNotIn("Set-Cookie", response["headers"])
        self.assertIn("no-store", response["headers"]["Cache-Control"])
        self.assertEqual(response["headers"]["Referrer-Policy"], "no-referrer")
        return html

    def test_both_links_open_current_sample_and_label_has_serial(self):
        label, = self.issue(self.body())
        PlantCard.objects.filter(pk=self.card.pk).update(location="Стеллаж 9", note="Группа <А> & Б")
        direct = self.scan(f"/microplants/{self.card.token}")
        printed = self.scan(f'/labels/{label["token"]}')
        self.assertIn(label["serial"], printed)
        self.assertNotIn(label["serial"], direct)
        for html in (direct, printed):
            for text in (self.card.code, "Стеллаж 9", "С-01", "Вера Тестова", self.card.get_status_display()):
                self.assertIn(text, html)
            self.assertNotIn(self.second.code, html)
            self.assertNotIn("/admin/", html)
            self.assertIn("Группа &lt;А&gt; &amp; Б", html)

    def test_read_only_and_only_in_wifi_demo(self):
        path = f"/microplants/{self.card.token}"
        for other in ("/", "/admin/", "/api/session/", self.url, f"/labels/{uuid4()}", f"/microplants/{uuid4()}"):
            self.scan(other, expected=404)
        self.scan(path, "POST", 405)
        with self.settings(LAB_DEMO_WIFI=False):
            self.scan(path, expected=404)
        with self.settings(LAB_DEMO=False):
            self.scan(path, expected=404)


@skipUnless(connection.vendor == "postgresql", "Параллельная выдача с блокировкой строк PostgreSQL")
class ConcurrentPrintTests(PrintFixture, TransactionTestCase):
    def test_two_clients_same_request_allocate_one_run(self):
        clients = [Client(), Client()]
        for client in clients:
            client.force_login(self.staff)
        data = self.body(2)

        def send(client):
            try:
                return client.post(self.url, data, content_type="application/json").status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(send, clients)), [200, 201])
        self.assertEqual(PlantLabelRun.objects.count(), 1)
        self.assertEqual(PlantLabel.objects.count(), 2)
