from django.conf import settings
from django.db import models

USER = settings.AUTH_USER_MODEL


CONFIRMED = models.Q(is_verified=True, verified_by__isnull=False, verified_at__isnull=False)


class KnowledgeArticleQuerySet(models.QuerySet):
    def verified(self):
        return self.filter(CONFIRMED)

    def visible_to(self, user):
        from lab.models import lead

        if not (user.is_active and user.is_staff):
            return self.none()
        if lead(user):
            return self
        return self.filter(CONFIRMED | models.Q(author=user))


class KnowledgeArticle(models.Model):
    objects = KnowledgeArticleQuerySet.as_manager()

    class Category(models.TextChoices):
        PCR = ("pcr", "ПЦР и праймеры")
        RESTRICTION = ("restriction", "Рестрикция и ферменты")
        ELECTROPHORESIS = ("electrophoresis", "Форез и детекция")
        DNA_EXTRACTION = ("dna_extraction", "Выделение и очистка ДНК")
        EQUIPMENT = ("equipment", "Работа с приборами")
        GENERAL = ("general", "Общие советы и ТБ")

    class ContextModule(models.TextChoices):
        ALL = ("all", "Показывать везде")
        ASSAYS = ("assays", "Постановки ПЦР / рестрикции")
        ELECTROPHORESIS = ("electrophoresis", "Форезы (Электрофорез)")
        DNA_EXTRACTION = ("dna_extraction", "Выделение ДНК")
        NATCENTER = ("natcenter", "Наццентр")
        SOLUTIONS = ("solutions", "Приготовление растворов")
        EQUIPMENT = ("equipment", "Приборы")

    class Kind(models.TextChoices):
        LIFEHACK = ("lifehack", "Лайфхак")
        METHOD = ("method", "Методика / Гайд")
        INFOGRAPHIC = ("infographic", "Инфографика / Памятка")

    title = models.CharField("Заголовок совета / метода", max_length=200)
    category = models.CharField("Категория", max_length=30, choices=Category.choices, default=Category.PCR)
    context_module = models.CharField("Где показывать подсказку", max_length=30, choices=ContextModule.choices, default=ContextModule.ALL)
    kind = models.CharField("Формат", max_length=20, choices=Kind.choices, default=Kind.LIFEHACK)
    summary = models.CharField("Краткая суть (1–2 предложения)", max_length=300)
    content = models.TextField("Подробное описание / шаги / почему это работает")
    infographic_url = models.CharField("Ссылка на картинку / инфографику (необязательно)", max_length=400, blank=True)
    is_verified = models.BooleanField("Проверено руководителем", default=False)
    verified_by = models.ForeignKey(
        USER, on_delete=models.SET_NULL, null=True, blank=True, editable=False,
        related_name="verified_knowledge_articles", verbose_name="Проверил",
    )
    verified_at = models.DateTimeField("Дата проверки", null=True, blank=True, editable=False)
    author = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="knowledge_articles", verbose_name="Автор")
    created_at = models.DateTimeField("Создано", auto_now_add=True)

    @property
    def is_confirmed(self):
        return self.is_verified and self.verified_by_id is not None and self.verified_at is not None

    def __str__(self):
        return f"[{self.get_kind_display()}] {self.title}"

    class Meta:
        app_label = "lab"
        verbose_name = "Заметка / Лайфхак"
        verbose_name_plural = "База знаний, методы и лайфхаки"
        ordering = ["-is_verified", "category", "title"]
