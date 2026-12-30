"""Единая область видимости паспорта и всех его вложенных ресурсов."""
from functools import wraps

from django.db.models import CharField, Q
from django.db.models.functions import Cast
from django.http import JsonResponse

from api.access import staff_api
from lab.models import Audit, NatCenterBatch, Sample, SourceBlock, SourceBlockWell, Task

LIMITED = "Каталог — только свои пробы"


def restricted(user, groups=None):
    if user.is_superuser:
        return False
    if groups is None:
        groups = set(user.groups.values_list("name", flat=True))
    return LIMITED in groups and "Руководители" not in groups and not user.has_perm("lab.view_all_passports")


def own_batches(user):
    return NatCenterBatch.objects.filter(
        Q(registered_by=user) | Q(extracted_by=user)
        | (Q(events__current=True) & (Q(events__actor=user) | Q(events__teammates=user)))
    ).distinct()


def visible_samples(user, *, mine=None):
    if mine is None:
        mine = restricted(user)
    if not mine:
        return Sample.objects.all()
    # Отдельные подзапросы не перемножают проекты и задачи. У старых
    # регистраций автор хранится в журнале аудита, идентификатор там строковый.
    owned_tasks = Task.objects.filter(Q(owner=user) | Q(reviewer=user))
    registered = Audit.objects.filter(
        Q(detail__startswith='{"действие": "Регистрация паспорта"')
        | Q(detail__startswith="Создание в составе партии:"),
        entity=Sample._meta.label, actor=user,
    ).order_by()
    return Sample.objects.alias(audit_key=Cast("pk", CharField())).filter(
        Q(audit_key__in=registered.values("object_id"))
        | Q(pk__in=owned_tasks.values("sample_id"))
        | Q(pk__in=owned_tasks.values("samples"))
        | Q(pk__in=Sample.objects.filter(projects__manager=user))
        | Q(pk__in=own_batches(user).order_by().values("sample_id"))
    )


def visible_blocks(user, *, mine=None):
    if mine is None:
        mine = restricted(user)
    if not mine:
        return SourceBlock.objects.all()
    wells = SourceBlockWell.objects.filter(sample__in=visible_samples(user, mine=True))
    return SourceBlock.objects.filter(
        Q(pk__in=wells.values("block_id")) | Q(created_by=user) | Q(updated_by=user)
    )


def sample_api(*methods, **options):
    """Защищает и прямые ссылки, в том числе скачивание вложений."""
    def decorate(view):
        @staff_api(*methods, **options)
        @wraps(view)
        def wrapper(request, *args, sample_id, **kwargs):
            if not 0 < sample_id < 2**63 or (
                restricted(request.user)
                and not visible_samples(request.user, mine=True).filter(pk=sample_id).exists()
            ):
                return JsonResponse({"error": "Паспорт не найден."}, status=404)
            return view(request, *args, sample_id=sample_id, **kwargs)
        return wrapper
    return decorate
