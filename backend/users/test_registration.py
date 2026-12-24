from datetime import timedelta
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from natcenter.models import NatCenterAccession, NatCenterBatch, NatCenterStageEvent, NatCenterWorkTotal
from .models import Laboratory, LaboratoryMembership

User = get_user_model()


class LaboratoryRegistrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.lab = Laboratory.objects.create(name="Первая лаборатория")
        cls.closed = Laboratory.objects.create(name="Закрытая лаборатория", registration_open=False)
        cls.root = User.objects.create_user(username="admin_demo", is_active=True, is_staff=True, is_superuser=True)
        cls.group = Group.objects.get_or_create(name="Наццентр")[0]
        cls.path = reverse("lab_register")
        cls.password = "Good-test-pw-543212!"
        cls.data = {
            "first_name": "Ирина", "last_name": "Тестова", "username": "irina",
            "laboratory": cls.lab.pk, "password1": cls.password, "password2": cls.password,
        }

    def test_registration_requires_csrf_ignores_privileges_and_keeps_account_inactive(self):
        client = Client(enforce_csrf_checks=True)
        form = client.get(self.path)
        self.assertContains(form, "Выберите лабораторию")
        self.assertContains(form, self.lab.name)
        self.assertNotContains(form, self.closed.name)
        self.assertNotContains(form, self.root.username)
        self.assertEqual(client.post(self.path, self.data).status_code, 403)
        forged = dict(self.data, is_staff=True, is_superuser=True, is_active=True, groups=[self.group.pk])
        response = client.post(self.path, forged, HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value, follow=True)
        self.assertContains(response, "Заявка отправлена")
        user = User.objects.get(username="irina")
        self.assertTrue(user.check_password(self.password))
        self.assertFalse(user.is_active or user.is_staff or user.is_superuser or user.groups.exists())
        self.assertEqual(user.get_full_name(), "Ирина Тестова")
        self.assertTrue(user.lab_membership.pending)
        self.assertEqual(user.lab_membership.laboratory, self.lab)
        self.assertFalse(client.get(reverse("api_session")).json()["authenticated"])
        self.assertFalse(self.client.login(username=user.username, password=self.password,
                                          request=form.wsgi_request))

    def test_unknown_closed_or_missing_lab_and_weak_password_are_rejected(self):
        for fields in ({"laboratory": ""}, {"laboratory": "no"}, {"laboratory": self.closed.pk},
                       {"laboratory": 100000}, {"password1": "123", "password2": "123"}):
            with self.subTest(fields=fields):
                response = self.client.post(self.path, {**self.data, **fields})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors)
        self.assertFalse(User.objects.filter(username="irina").exists())
        self.assertFalse(LaboratoryMembership.objects.exists())

    def test_duplicate_login_does_not_change_membership_or_password(self):
        self.client.post(self.path, self.data)
        other = Laboratory.objects.create(name="Другая лаборатория")
        before = User.objects.get(username="irina")
        response = self.client.post(self.path, {**self.data, "laboratory": other.pk})
        self.assertIn("username", response.context["form"].errors)
        after = User.objects.get(username="irina")
        self.assertEqual(after.password, before.password)
        self.assertEqual(after.lab_membership.laboratory, self.lab)

    def test_admin_can_create_and_close_a_lab_and_register_users(self):
        self.client.force_login(self.root)
        url = reverse("admin:lab_laboratory_add")
        response = self.client.post(url, {"name": "Новая лаборатория", "registration_open": "on"})
        self.assertEqual(response.status_code, 302)
        lab = Laboratory.objects.get(name="Новая лаборатория")
        self.assertContains(Client().get(self.path), lab.name)
        add = reverse("admin:auth_user_add")
        self.assertContains(self.client.get(add), 'name="laboratory"')
        fields = {"username": "extra", "usable_password": "true", "password1": self.password, "password2": self.password}
        response = self.client.post(add, fields)
        self.assertContains(response, "Выберите лабораторию.")
        self.assertFalse(User.objects.filter(username="extra").exists())
        self.assertEqual(self.client.post(add, dict(fields, laboratory=lab.pk)).status_code, 302)
        user = User.objects.get(username="extra")
        self.assertEqual(user.lab_membership.laboratory, lab)
        lab.registration_open = False
        lab.save()
        self.assertNotContains(Client().get(self.path), lab.name)
        self.assertEqual(user.lab_membership.laboratory_id, lab.pk)

    def test_admin_review_links_approval_transfer_and_login(self):
        self.client.post(self.path, self.data)
        user = User.objects.get(username="irina")
        self.client.force_login(self.root)
        labs = self.client.get(reverse("admin:lab_laboratory_changelist"))
        self.assertContains(labs, "Активные сотрудники")
        list_url = reverse("admin:auth_user_changelist")
        response = self.client.get(list_url, {"lab_membership__laboratory__id__exact": self.lab.pk,
                                              "lab_membership__pending__exact": 1})
        self.assertContains(response, "irina")
        self.assertContains(response, "Заявка")
        edit = reverse("admin:auth_user_change", args=[user.pk])
        page = self.client.get(edit)
        self.assertContains(page, self.lab.name)
        data = {
            "username": user.username, "first_name": user.first_name, "last_name": user.last_name,
            "laboratory": self.lab.pk, "is_active": "on",
            "date_joined_0": timezone.localdate().isoformat(), "date_joined_1": "13:45:00",
        }
        self.assertContains(self.client.post(edit, data), "добавьте пользователя в группу")
        data["groups"] = [self.group.pk]
        self.assertEqual(self.client.post(edit, data).status_code, 302)
        user.refresh_from_db()
        self.assertFalse(user.lab_membership.pending)
        guest = Client()
        response = guest.post(reverse("lab_login"), {"username": "irina", "password": self.password})
        self.assertEqual(response.status_code, 302)
        session = guest.get(reverse("api_session")).json()
        self.assertTrue(session["natcenter_only"])
        self.assertEqual(session["laboratory"], self.lab.name)
        self.assertNotIn("laboratories_url", session)
        self.assertEqual(self.client.post(edit, dict(data, laboratory=self.closed.pk)).status_code, 302)
        self.assertEqual(guest.get(reverse("api_session")).json()["laboratory"], self.closed.name)

    def test_staff_without_permissions_cannot_create_laboratories(self):
        staff = User.objects.create_user(username="plain", is_staff=True)
        self.client.force_login(staff)
        session = self.client.get(reverse("api_session")).json()
        self.assertNotIn("laboratories_url", session)
        self.assertIsNone(session["laboratory"])
        self.assertEqual(self.client.post(reverse("admin:lab_laboratory_add"), {"name": "Х"}).status_code, 403)
        self.assertEqual(self.client.post(self.path, self.data).status_code, 302)
        self.assertFalse(User.objects.filter(username="irina").exists())


class LabTeamTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.lab = Laboratory.objects.create(name="Одна лаборатория")
        cls.second = Laboratory.objects.create(name="Другая лаборатория")
        cls.user = User.objects.create_user("member")
        cls.user.groups.add(Group.objects.get_or_create(name="Наццентр")[0])
        cls.partner = User.objects.create_user("partner", is_staff=True)
        cls.other = User.objects.create_user("outsider", is_staff=True)
        cls.no_lab = User.objects.create_user("unassigned", is_staff=True)
        for user, lab in [(cls.user, cls.lab), (cls.partner, cls.lab), (cls.other, cls.second)]:
            LaboratoryMembership.objects.create(user=user, laboratory=lab)
        cls.entry = NatCenterAccession.objects.create(
            crop="Тест", crop_key="тест", catalog_number="005", variety="Сорт", created_by=cls.partner,
        )
        cls.batch = NatCenterBatch.objects.create(
            intake_code="01", crop=cls.entry.crop, accession=cls.entry, extracted_on=None,
        )

    def setUp(self):
        self.client.force_login(self.user)

    def stage(self, **fields):
        data = {"id": self.batch.pk, "catalog_number": "005", "stage": "fixation", "status": "done",
                "revision": 0, "team_ids": [self.partner.pk], **fields}
        return self.client.post(reverse("natcenter_stage"), data, content_type="application/json")

    def total(self, **fields):
        data = {"stage": "fixation", "quantity": 8, "request_id": str(uuid4()),
                "worked_on": timezone.localdate().isoformat(), "team_ids": [self.partner.pk], **fields}
        return self.client.post(reverse("natcenter_totals"), data, content_type="application/json")

    def test_lab_filter_enforced_on_both_writes_and_after_transfer(self):
        result = self.client.get(reverse("natcenter_team")).json()
        self.assertEqual(result["laboratory"], self.lab.name)
        self.assertEqual([u["id"] for u in result["users"]], [self.partner.pk])
        LaboratoryMembership.objects.filter(user=self.partner).update(laboratory=self.second)
        for person in (self.other, self.no_lab, self.partner):
            self.assertEqual(self.stage(team_ids=[person.pk]).status_code, 400)
            self.assertEqual(self.total(team_ids=[person.pk]).status_code, 400)
        self.batch.refresh_from_db()
        self.assertEqual(self.batch.revision, 0)
        self.assertFalse(NatCenterWorkTotal.objects.exists())
        self.assertFalse(NatCenterStageEvent.objects.exists())

    def test_unassigned_user_can_work_alone_but_cannot_select_another_user(self):
        self.client.force_login(self.no_lab)
        self.assertEqual(self.client.get(reverse("natcenter_team")).json()["users"], [])
        self.assertEqual(self.total().status_code, 400)
        self.assertEqual(self.total(team_ids=[]).status_code, 201)

    def test_personal_status_includes_a_day_entered_by_a_colleague(self):
        self.assertEqual(self.total(actor_participated=False).status_code, 201)
        url = reverse("natcenter_personal")
        self.assertFalse(self.client.get(url).json()["credited"])
        self.assertEqual(self.client.get(url).json()["volumes"], [])
        self.client.force_login(self.partner)
        result = self.client.get(url).json()
        self.assertTrue(result["credited"])
        self.assertEqual(result["volumes"][0]["actor"], self.user.username)
        self.assertEqual(result["volumes"][0]["quantity"], 8)
        self.assertEqual(self.total(team_ids=[]).status_code, 409)
        self.assertEqual(NatCenterWorkTotal.objects.count(), 1)
        NatCenterWorkTotal.objects.update(removed_at=timezone.now(), removed_by=self.user)
        self.assertFalse(self.client.get(url).json()["credited"])

    def test_previous_work_keeps_its_date_after_author_correction(self):
        self.assertEqual(self.stage().status_code, 200)
        yesterday = timezone.localdate() - timedelta(days=1)
        NatCenterStageEvent.objects.update(worked_on=yesterday)
        self.assertEqual(self.stage(revision=1, comment="Уточнение").status_code, 200)
        self.assertEqual(NatCenterStageEvent.objects.get(current=True).worked_on, yesterday)
        LaboratoryMembership.objects.filter(user=self.partner).update(laboratory=self.second)
        events = self.client.get(reverse("natcenter_history"), {"id": self.batch.pk}).json()["events"]
        self.assertEqual(events[0]["teammates"], [self.partner.username])
        self.assertEqual(events[0]["worked_on"], yesterday.isoformat())
