from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from lab.models import Lot, Movement
from .models import PlantBatch, PlantCard, PlantCost, PlantEvent
from .mutations import create_card

BASE = "/api/microplants/"


class RegistryTests(TestCase):
    def setUp(self):
        new = get_user_model().objects.create_user
        self.author = new("operator", is_staff=True)
        self.owner = new("responsible", is_staff=True)
        self.other = new("other", is_staff=True)
        self.guest = new("guest")
        self.former = new("former", is_active=False, is_staff=True)
        self.client.force_login(self.author)
        self.today = timezone.localdate()
        self.day = self.today.isoformat()
        self.card_data = dict(code="МК-007", crop="Яблоня", variety="Демо", catalogue="00127",
                              quantity=3, owner=self.owner.pk, date=self.day, location="Архив А")
        self.batch_data = dict(code="С-01", title="Учебная партия", prepared_by=self.other.pk, date=self.day)
        self.cost_data = dict(kind="labor", title="Проверка этикеток", quantity="1,05",
                              unit="ч", price="3.30", date=self.day)

    def send(self, path, values, expected=201):
        response = self.client.post(BASE + path, {"uid": str(uuid4()), **values}, content_type="application/json")
        self.assertEqual(response.status_code, expected, response.content[:500])
        return response.json()

    def test_staff_authentication_and_options(self):
        people = self.client.get(BASE + "options/").json()
        self.assertEqual({p["id"] for p in people["users"]}, {self.author.pk, self.other.pk, self.owner.pk})
        self.assertEqual(people["user"], self.author.pk)
        self.assertEqual(people["today"], self.day)
        self.assertIn("no-store", self.client.get(BASE)["Cache-Control"])
        self.client.force_login(self.guest)
        for endpoint in ("", "batches/", "movements/", "options/", f"{uuid4()}/"):
            self.assertEqual(self.client.get(BASE + endpoint).status_code, 403)
        self.send("", self.card_data, 403)
        self.client.logout()
        self.assertEqual(self.client.get(BASE).status_code, 401)

    def test_parent_batch_authorship_and_search(self):
        batch = self.send("batches/", self.batch_data)
        self.assertEqual(batch["created_by"]["id"], self.author.pk)
        self.assertEqual(batch["prepared_by"]["id"], self.other.pk)
        card = self.send("", dict(self.card_data, batch=batch["id"]))
        self.assertEqual(card["batch"]["code"], "С-01")
        child = self.send("", dict(self.card_data, code="МК-008", parent=card["token"]))
        self.assertEqual(child["parent"]["token"], card["token"])
        original = self.client.get(f'{BASE}{card["token"]}/').json()
        self.assertEqual(original["children"], [{"token": child["token"], "code": child["code"]}])
        self.assertEqual(original["events"][0]["actor"]["id"], self.author.pk)
        self.assertEqual(original["catalogue"], "00127")
        for q, expected in (("мк-007", 2), ("ЯБЛОНЯ", 2), ("00127", 2), ("с-01", 1), (card["token"], 1)):
            self.assertEqual(self.client.get(BASE, {"q": q}).json()["total"], expected)
        self.assertEqual(self.client.get(BASE, {"batch": batch["id"]}).json()["total"], 1)
        self.assertEqual(self.client.get(BASE + "batches/", {"q": "учебная"}).json()["rows"][0]["card_count"], 1)
        self.assertEqual(self.client.get(BASE + "batches/999999999999999999999/").status_code, 404)
        self.assertEqual(self.client.get(f"{BASE}{uuid4()}/").status_code, 404)

    def test_ownership_revision_history_and_stable_token(self):
        card = self.send("", self.card_data)
        path = card["token"] + "/"
        body = dict(revision=1, quantity=0, status="archived", comment="Сверка", uid=str(uuid4()))
        self.client.force_login(self.other)
        self.assertFalse(self.client.get(BASE + path).json()["can_edit"])
        self.send(path, body, 403)
        self.client.force_login(self.owner)
        after = self.send(path, body, 200)
        self.assertEqual(after["token"], card["token"])
        self.assertEqual(after["revision"], 2)
        self.assertEqual(after["quantity"], 0)
        self.assertEqual(len(after["events"]), 2)
        event = after["events"][0]
        self.assertEqual(event["actor"]["id"], self.owner.pk)
        self.assertEqual(event["comment"], "Сверка")
        self.assertIn({"name": "Количество", "before": "3", "after": "0"}, event["changes"])
        self.send(path, body, 200)
        self.assertEqual(PlantEvent.objects.count(), 2)
        self.send(path, dict(revision=1, quantity=6), 409)
        self.send(path, dict(revision=2, parent=card["token"]), 400)
        self.other.groups.add(Group.objects.get_or_create(name="Руководители")[0])
        self.client.force_login(self.other)
        self.send(path, dict(revision=2, owner=self.author.pk, comment="Передача"), 200)
        self.assertEqual(PlantCard.objects.get().owner, self.author)

    def test_duplicate_code_and_request_are_distinct(self):
        payload = dict(self.card_data, uid=str(uuid4()))
        first = self.send("", payload)
        replay = self.send("", payload, 200)
        self.assertEqual(first["token"], replay["token"])
        self.send("", dict(payload, code="Другое"), 409)
        self.send("", dict(self.card_data, code="  мк-007 "), 409)
        self.assertEqual(PlantCard.objects.count(), 1)
        self.assertEqual(PlantEvent.objects.count(), 1)
        self.send("batches/", self.batch_data)
        self.send("batches/", dict(self.batch_data, code="с-01"), 409)
        self.assertEqual(PlantBatch.objects.count(), 1)

    def test_reject_bad_dates_people_amounts_and_forged_ids(self):
        yesterday = (self.today - timedelta(days=1)).isoformat()
        tomorrow = (self.today + timedelta(days=1)).isoformat()
        for bad in (dict(owner=self.former.pk), dict(owner=self.guest.pk), dict(quantity=0), dict(quantity=True),
                    dict(owner=2**64), dict(uid="bad"), dict(date=tomorrow), dict(batch=999),
                    dict(status="unknown"), dict(parent=str(uuid4())), dict(created_by=self.other.pk)):
            self.send("", dict(self.card_data, **bad), 400)
        self.assertFalse(PlantCard.objects.exists())
        self.send("batches/", dict(self.batch_data, prepared_by=self.guest.pk), 400)
        batch = self.send("batches/", self.batch_data)
        self.send("", dict(self.card_data, batch=batch["id"], date=yesterday), 400)
        original = self.send("", self.card_data)
        self.send("", dict(self.card_data, code="Child", parent=original["token"], date=yesterday), 400)

    def test_shared_cost_not_multiplied_and_precise_rounding(self):
        batch = self.send("batches/", self.batch_data)
        one = self.send("", dict(self.card_data, batch=batch["id"]))
        two = self.send("", dict(self.card_data, batch=batch["id"], code="МК-008"))
        entry = dict(self.cost_data, batch=batch["id"], uid=str(uuid4()))
        common = self.send("costs/", entry)
        self.assertEqual(common["total"], "3.47")
        self.assertEqual(self.send("costs/", entry, 200)["id"], common["id"])
        self.client.force_login(self.other)
        self.send("costs/", dict(self.cost_data, card=one["token"], quantity="1", price="10"))
        self.assertEqual(PlantCost.objects.count(), 2)
        first = self.client.get(f'{BASE}{one["token"]}/').json()
        self.assertEqual(first["costs"][0]["actor"]["id"], self.other.pk)
        self.assertEqual(first["cost_total"], "10.00")
        self.assertEqual(first["batch_cost_total"], "3.47")
        second = self.client.get(f'{BASE}{two["token"]}/').json()
        self.assertEqual(second["cost_total"], "0.00")
        self.assertEqual(second["batch_cost_total"], "3.47")
        detail = self.client.get(f'{BASE}batches/{batch["id"]}/').json()
        self.assertEqual(detail["card_count"], 2)
        self.assertEqual(detail["cost_total"], "3.47")
        self.assertEqual(self.client.get(BASE).json()["summary"],
                         {"cards": 2, "batches": 1, "quantity": 6, "cost": "13.47"})
        self.assertEqual(self.client.get(BASE + "batches/").json()["rows"][0]["cost_total"], "3.47")

    def test_invalid_costs_are_atomic(self):
        card = self.send("", self.card_data)
        batch = self.send("batches/", self.batch_data)
        values = dict(self.cost_data, card=card["token"])
        for bad in (dict(batch=batch["id"]), dict(card=None), dict(price="-1"), dict(price="0.001"),
                    dict(quantity="0"), dict(quantity="0.00001"), dict(quantity="NaN"), dict(total="30"),
                    dict(date=(self.today - timedelta(days=1)).isoformat()), dict(kind="other1")):
            self.send("costs/", dict(values, **bad), 400)
        self.assertFalse(PlantCost.objects.exists())
        self.assertEqual(PlantEvent.objects.count(), 2)

    def test_link_movement_once_and_do_not_spend_twice(self):
        card = self.send("", self.card_data)
        lot = Lot.objects.create(name="Наклейки", unit="шт", quantity=Decimal("70"))
        record = Movement.objects.create(actor=self.author, lot=lot, kind="use_free", qty=Decimal("4"), note="Учёт")
        choices = self.client.get(BASE + "movements/").json()
        self.assertEqual([r["id"] for r in choices["rows"]], [record.pk])
        entry = dict(card=card["token"], kind="material", movement=record.pk, price="3.20")
        cost = self.send("costs/", dict(entry, quantity="20", title="Недостоверно"))
        self.assertEqual(cost["title"], "Наклейки")
        self.assertEqual(cost["total"], "12.80")
        self.send("costs/", entry, 409)
        self.assertEqual(self.client.get(BASE + "movements/").json()["rows"], [])
        lot.refresh_from_db()
        self.assertEqual(lot.quantity, Decimal("66"))
        self.assertEqual(Movement.objects.count(), 1)

    def test_movements_only_since_registration_and_case_insensitive(self):
        lot = Lot.objects.create(name="Наклейки (А)", unit="шт", quantity=Decimal("70"))
        changes = dict(actor=self.author, lot=lot, kind="use_free", qty=Decimal("4"), note="Учёт")
        previous = Movement.objects.create(**changes, actual_day=self.today - timedelta(days=1))
        current = Movement.objects.create(**changes, actual_day=self.today)
        path = BASE + "movements/"
        choices = self.client.get(path, {"q": "наклейки (а)", "since": self.day}).json()
        self.assertEqual([r["id"] for r in choices["rows"]], [current.pk])
        self.assertEqual(self.client.get(path, {"since": "0000-00-00"}).status_code, 400)
        card = self.send("", self.card_data)
        self.send("costs/", dict(card=card["token"], kind="material", movement=previous.pk, price="0"), 400)
        self.assertFalse(PlantCost.objects.exists())

    def test_registry_pagination_and_fixed_query_count(self):
        batch = self.send("batches/", self.batch_data)
        self.send("", dict(self.card_data, batch=batch["id"]))
        with CaptureQueriesContext(connection) as initial:
            self.client.get(BASE)
        for i in range(25):
            create_card(self.author, dict(self.card_data, code=f"К-{i}", batch=batch["id"]))
        with CaptureQueriesContext(connection) as larger:
            result = self.client.get(BASE).json()
        self.assertEqual(len(initial), len(larger))
        self.assertEqual(result["pages"], 2)
        self.assertEqual(len(self.client.get(BASE, {"page": 2}).json()["rows"]), 2)

    def test_lookup_has_bounded_results_and_skips_global_statistics(self):
        for i in range(14):
            create_card(self.author, dict(self.card_data, code=f"К-{i}", note="Подробное примечание"))
        with CaptureQueriesContext(connection) as sql:
            data = self.client.get(BASE, {"lookup": "1", "q": "ябл"}).json()
        self.assertLessEqual(len(sql), 4)
        self.assertTrue(data["more"])
        self.assertNotIn("summary", data)
        self.assertEqual(len(data["rows"]), 12)
        self.assertEqual(set(data["rows"][0]), {"token", "code", "crop", "variety"})
        self.send("batches/", self.batch_data)
        self.assertFalse(self.client.get(BASE + "batches/", {"lookup": "1"}).json()["more"])

    def test_detail_cursor_respects_target_and_full_cost(self):
        batch = self.send("batches/", self.batch_data)
        first = create_card(self.author, self.card_data)
        for i in range(24):
            create_card(self.author, dict(self.card_data, code=f"Д-{i}", batch=batch["id"], parent=str(first.token)))
            self.send("costs/", dict(self.cost_data, card=str(first.token), date=self.day))
        paths = (f"{BASE}{first.token}/", f'{BASE}batches/{batch["id"]}/')
        for path, field in zip(paths, ("children", "cards")):
            with CaptureQueriesContext(connection) as queries:
                data = self.client.get(path).json()
            self.assertLessEqual(len(queries), 11)
            self.assertEqual(data["card_count"], 24)
            self.assertEqual(len(data[field]), 20)
            rest = self.client.get(path, {"section": "related", "before": data["next"]["related"]}).json()
            self.assertIsNone(rest["next"])
            self.assertEqual(len({r["token"] for r in data[field] + rest["rows"]}), 24)
        card = self.client.get(paths[0]).json()
        self.assertEqual(card["cost_total"], "83.28")
        self.send("costs/", dict(self.cost_data, card=str(first.token)))
        for section, total in (("costs", 24), ("events", 25)):
            params = {"section": section, "before": card["next"][section]}
            more = self.client.get(paths[0], params).json()
            self.assertIsNone(more["next"])
            self.assertEqual(len({r["id"] for r in card[section] + more["rows"]}), total)
        self.assertEqual(self.client.get(paths[1], {"section": "costs", "before": card["next"]["costs"]}).status_code, 400)
        self.assertEqual(self.client.get(paths[0], {"section": "events", "before": -1}).status_code, 400)
