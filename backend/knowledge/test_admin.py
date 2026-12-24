from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser, Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import KnowledgeArticle


class KnowledgeAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.author = User.objects.create_user(username="writer", is_staff=True)
        cls.reviewer = User.objects.create_user(username="reviewer", is_staff=True)
        cls.reviewer.groups.add(Group.objects.get_or_create(name="Руководители")[0])
        cls.reader = User.objects.create_user(username="reader", is_staff=True)
        cls.fields = {
            "title": "Справочник кабинетов",
            "category": "general",
            "context_module": "all",
            "kind": "infographic",
            "summary": "Расположение кабинетов",
            "content": "Список кабинетов по этажам",
            "infographic_url": "https://example.org/rooms",
        }

    def setUp(self):
        self.client.force_login(self.author)

    def test_staff_cannot_choose_author_or_verify(self):
        response = self.client.post(reverse("admin:lab_knowledgearticle_add"), {
            **self.fields, "author": self.reviewer.pk, "is_verified": "on",
        })
        self.assertEqual(response.status_code, 302)
        article = KnowledgeArticle.objects.get(title=self.fields["title"])
        self.assertEqual(article.author, self.author)
        self.assertFalse(article.is_verified)

    def test_lead_can_verify_and_author_edit_requires_new_review(self):
        article = KnowledgeArticle.objects.create(author=self.author, **self.fields)
        url = reverse("admin:lab_knowledgearticle_change", args=[article.pk])
        self.client.force_login(self.reviewer)
        response = self.client.post(url, {
            **self.fields, "author": self.author.pk, "is_verified": "on",
        })
        self.assertEqual(response.status_code, 302)
        article.refresh_from_db()
        self.assertTrue(article.is_confirmed)
        self.assertEqual(article.verified_by, self.reviewer)
        self.assertIsNotNone(article.verified_at)
        self.client.force_login(self.author)
        response = self.client.post(url, {
            **self.fields, "title": "Кабинеты", "is_verified": "on", "author": self.reviewer.pk,
        })
        self.assertEqual(response.status_code, 302)
        article.refresh_from_db()
        self.assertEqual(article.title, "Кабинеты")
        self.assertEqual(article.author, self.author)
        self.assertFalse(article.is_verified)
        self.assertIsNone(article.verified_by)
        self.assertIsNone(article.verified_at)

    def test_seed_flag_alone_is_not_a_review(self):
        article = KnowledgeArticle.objects.create(author=self.author, is_verified=True, **self.fields)
        self.assertFalse(article.is_confirmed)
        self.assertFalse(KnowledgeArticle.objects.verified().filter(pk=article.pk).exists())
        self.assertFalse(KnowledgeArticle.objects.visible_to(self.reader).filter(pk=article.pk).exists())
        self.client.force_login(self.reviewer)
        url = reverse("admin:lab_knowledgearticle_change", args=[article.pk])
        response = self.client.get(url)
        self.assertFalse(response.context["adminform"].form["is_verified"].value())
        response = self.client.post(url, {**self.fields, "author": self.author.pk})
        self.assertEqual(response.status_code, 302)
        article.refresh_from_db()
        self.assertFalse(article.is_verified)
        self.assertIsNone(article.verified_by)
        self.assertIsNone(article.verified_at)

    def test_lead_can_revoke_review(self):
        article = KnowledgeArticle.objects.create(
            author=self.author, is_verified=True, verified_by=self.reviewer,
            verified_at=timezone.now(), **self.fields,
        )
        self.assertTrue(KnowledgeArticle.objects.verified().filter(pk=article.pk).exists())
        self.client.force_login(self.reviewer)
        url = reverse("admin:lab_knowledgearticle_change", args=[article.pk])
        response = self.client.post(url, {**self.fields, "author": self.author.pk})
        self.assertEqual(response.status_code, 302)
        article.refresh_from_db()
        self.assertFalse(article.is_verified)
        self.assertIsNone(article.verified_by)
        self.assertIsNone(article.verified_at)

    def test_staff_cannot_see_other_drafts_or_edit_published_articles(self):
        article = KnowledgeArticle.objects.create(author=self.author, **self.fields)
        url = reverse("admin:lab_knowledgearticle_change", args=[article.pk])
        self.client.force_login(self.reader)
        self.assertNotContains(
            self.client.get(reverse("admin:lab_knowledgearticle_changelist")), article.title
        )
        self.assertEqual(self.client.get(url).status_code, 302)
        for user in (self.author, self.reviewer):
            self.assertTrue(KnowledgeArticle.objects.visible_to(user).filter(pk=article.pk).exists())
        self.assertFalse(KnowledgeArticle.objects.visible_to(AnonymousUser()).exists())
        article.is_verified = True
        article.verified_by = self.reviewer
        article.verified_at = timezone.now()
        article.save()
        self.assertContains(self.client.get(url), article.title)
        self.assertEqual(self.client.post(url, self.fields).status_code, 403)

    def test_infographic_links_require_https_without_credentials(self):
        for url in ("javascript:void(0)", "https://name:secret@example.org/", "//example.org"):
            with self.subTest(url=url):
                response = self.client.post(reverse("admin:lab_knowledgearticle_add"), {
                    **self.fields, "infographic_url": url,
                })
                self.assertEqual(response.status_code, 200)
                self.assertIn("infographic_url", response.context["adminform"].form.errors)
        self.assertFalse(KnowledgeArticle.objects.filter(title=self.fields["title"]).exists())

    def test_api_hides_unreviewed_articles_from_other_staff_and_all_module_tips(self):
        article = KnowledgeArticle.objects.create(author=self.author, is_verified=True, **self.fields)
        url = reverse("api_knowledge")

        def records(params=None):
            response = self.client.get(url, params)
            self.assertEqual(response.status_code, 200)
            return {item["id"]: item for item in response.json()["articles"]}

        for user in (self.author, self.reviewer):
            self.client.force_login(user)
            draft = records()[article.pk]
            self.assertFalse(draft["is_verified"])
            self.assertIsNone(draft["verified_by"])
            self.assertIsNone(draft["verified_at"])
            self.assertNotIn(article.pk, records({"module": "equipment"}))

        self.client.force_login(self.reader)
        self.assertNotIn(article.pk, records())
        article.verified_at = timezone.now()
        article.verified_by = self.reviewer
        article.save()
        confirmed = records({"module": "equipment"})[article.pk]
        self.assertTrue(confirmed["is_verified"])
        self.assertEqual(confirmed["verified_by"], self.reviewer.username)
        self.assertEqual(confirmed["verified_at"], article.verified_at.isoformat())
        article.context_module = "equipment"
        article.save()
        self.assertNotIn(article.pk, records({"module": "solutions"}))
