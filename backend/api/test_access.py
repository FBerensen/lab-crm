from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse


class LabAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("bootstrap", stdout=StringIO())
        cls.group = Group.objects.get(name="Наццентр")
        users = get_user_model().objects
        cls.password = "Test-login-only!"
        cls.member = users.create_user("test_member", password=cls.password)
        cls.staff = users.create_user("test_staff", password=cls.password, is_staff=True)
        cls.group.user_set.add(cls.member, cls.staff)

    def test_member_login_requires_csrf_and_session_is_restricted(self):
        client = Client(enforce_csrf_checks=True)
        login_url = client.get(reverse("api_session")).json()["login_url"]
        form = client.get(login_url, {"next": "/documents"})
        self.assertContains(form, 'id="id_username"')
        self.assertContains(form, 'id="id_password"')
        data = {"username": self.member.username, "password": self.password, "next": "/documents"}
        self.assertEqual(client.post(login_url, data).status_code, 403)
        data["csrfmiddlewaretoken"] = str(form.context["csrf_token"])
        self.assertRedirects(client.post(login_url, data), "/natcenter", fetch_redirect_response=False)
        session = client.get(reverse("api_session")).json()
        self.assertTrue(session["authenticated"])
        self.assertTrue(session["natcenter_only"])
        self.assertNotIn("admin_url", session)
        self.assertEqual(session["logout_url"], reverse("lab_logout"))
        self.assertEqual(client.get(session["logout_url"]).status_code, 405)
        self.assertEqual(client.post(session["logout_url"]).status_code, 403)
        logout = client.post(session["logout_url"], {"csrfmiddlewaretoken": session["csrf_token"]})
        self.assertRedirects(logout, "/", fetch_redirect_response=False)
        self.assertFalse(client.get(reverse("api_session")).json()["authenticated"])

    def test_staff_return_to_requested_page_and_retain_admin_access(self):
        next_url = "/equipment?view=recent"
        for login_url in (reverse("lab_login"), reverse("admin:login")):
            with self.subTest(login=login_url):
                client = Client()
                login = client.post(login_url, {
                    "username": self.staff.username, "password": self.password, "next": next_url,
                })
                self.assertRedirects(login, next_url, fetch_redirect_response=False)
                session = client.get(reverse("api_session")).json()
                self.assertTrue(session["authenticated"])
                self.assertFalse(session["natcenter_only"])
                self.assertEqual(session["admin_url"], reverse("admin:index"))
                self.assertEqual(session["logout_url"], reverse("admin:logout"))

    def test_external_redirect_not_permitted(self):
        response = self.client.post(reverse("lab_login"), {
            "username": self.staff.username, "password": self.password, "next": "https://example.org",
        })
        self.assertRedirects(response, "/", fetch_redirect_response=False)

    def test_inactive_member_and_unassigned_account_cannot_log_in(self):
        self.member.is_active = False
        self.member.save(update_fields=["is_active"])
        unassigned = get_user_model().objects.create_user("test_no_role", password=self.password)
        for user in (self.member, unassigned):
            with self.subTest(user=user):
                response = self.client.post(reverse("lab_login"), {
                    "username": user.username, "password": self.password,
                })
                self.assertContains(response, 'role="alert"')
                self.assertFalse(self.client.get(reverse("api_session")).json()["authenticated"])

    def test_member_cannot_open_admin(self):
        self.client.force_login(self.member)
        admin_url = reverse("admin:index")
        response = self.client.get(admin_url)
        self.assertRedirects(
            response, reverse("admin:login") + "?next=" + admin_url, fetch_redirect_response=False,
        )

    def test_role_revocation_takes_effect_without_new_login(self):
        self.client.force_login(self.member)
        self.assertTrue(self.client.get(reverse("api_session")).json()["natcenter_only"])
        self.member.groups.remove(self.group)
        session = self.client.get(reverse("api_session")).json()
        self.assertFalse(session["authenticated"])
        self.assertFalse(session["natcenter_only"])
        self.assertNotIn("csrf_token", session)
        self.assertEqual(self.client.get(reverse("natcenter_samples")).status_code, 403)

    def test_journal_only_access_uses_session_csrf_for_every_write(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.member)
        headers = {"HTTP_X_CSRFTOKEN": client.get(reverse("api_session")).json()["csrf_token"]}
        self.assertEqual(client.get(reverse("natcenter_samples")).status_code, 200)
        self.assertEqual(client.get(reverse("natcenter_template")).status_code, 200)
        self.assertEqual(client.get(reverse("natcenter_history")).status_code, 400)  # Нет id.
        for endpoint in ("natcenter_samples", "natcenter_stage", "natcenter_import", "natcenter_lookup"):
            with self.subTest(endpoint=endpoint):
                url = reverse(endpoint)
                kwargs = {} if endpoint == "natcenter_import" else {"content_type": "application/json"}
                denied = client.post(url, {}, **kwargs)
                self.assertEqual(denied.status_code, 403)
                self.assertEqual(denied.json()["code"], "csrf")
                # С токеном пустая форма доходит до валидации, данные не создаются.
                self.assertEqual(client.post(url, {}, **headers, **kwargs).status_code, 400)
