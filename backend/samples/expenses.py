"""Расходы в паспорте. План относится к задаче, списание — к записи журнала."""
import json
from collections import defaultdict

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.core.signing import Signer
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Prefetch, Q
from django.http import JsonResponse
from django.urls import path
from django.utils import timezone
from django.utils.crypto import constant_time_compare

from api.access import staff_api
from lab.lab6b2_services import lock_journal
from lab.models import Sample, Task, TaskMaterialPlan, WorkExpenseLine, WorkLog
from lab.sample_projects8a import graph_lock
from lab.worklog6 import post_expense
from lab.worklog6_permissions import can_post
from worklog.consumables import with_expenses


def _page(queryset, number, serialize):
    page = Paginator(queryset, 8).get_page(number)
    return {
        "page": page.number, "pages": page.paginator.num_pages, "total": page.paginator.count,
        "rows": serialize(list(page)),
    }


def _plans(sample_id, user, approver, number):
    # Старые задачи могут содержать одну пробу и в sample, и в samples.
    tasks = Task.samples.through.objects.filter(sample_id=sample_id).values("task_id")
    plans = TaskMaterialPlan.objects.filter(
        Q(task__sample_id=sample_id) | Q(task_id__in=tasks), active=True,
    )
    if not approver:
        plans = plans.filter(task__owner=user)
    plans = plans.annotate(
        size=Count("task__samples"),
        includes_original=Count("task__samples", filter=Q(task__samples=F("task__sample_id"))),
    ).select_related("task__owner", "lot").order_by("-task_id", "pk")

    def serialize(rows):
        return [{
            "id": plan.pk, "task": plan.task.title, "task_id": plan.task_id,
            "samples": plan.size + int(bool(plan.task.sample_id and not plan.includes_original)),
            "owner": plan.task.owner.username, "lot": plan.lot.name, "code": plan.lot.code,
            "quantity": plan.planned_qty, "unit": plan.unit_snapshot,
            "distribution": plan.get_distribution_display(),
        } for plan in rows]

    return _page(plans, number, serialize)


def _journals(sample_id):
    # Связи с задачей недостаточно. Расход должен относиться к работе с этой пробой.
    lines = WorkExpenseLine.objects.select_related("lot", "stock_movement").order_by("pk")
    return (
        with_expenses(WorkLog.objects.filter(samples__pk=sample_id))
        .select_related("actor", "task", "expense_request__posted_by")
        .prefetch_related(Prefetch("expense_lines", queryset=lines, to_attr="lines"))
        .order_by("-actual_day", "-pk")
    )


def _line(line):
    movement = getattr(line, "stock_movement", None)
    return {
        "id": line.pk, "lot": line.lot.name, "code": line.lot.code, "unit": line.lot.unit,
        "source": line.get_mode_display(), "requested": line.qty,
        "posted": movement.qty if movement else None, "movement_id": movement.pk if movement else None,
    }


def _entries(rows, sample_id, user, approver):
    # Идентификаторы всех проб нужны для проверки состава перед проведением.
    members = defaultdict(list)
    links = WorkLog.samples.through.objects.filter(worklog_id__in=[w.pk for w in rows])
    for work_id, pk in links.order_by("sample_id").values_list("worklog_id", "sample_id"):
        members[work_id].append(pk)

    result = []
    for work in rows:
        posting = getattr(work, "expense_request", None)
        if sample_id not in members[work.pk]:
            continue
        estimate = posting.estimate if posting else None
        status = posting.status if posting and work.lines else ("empty" if estimate else "draft")
        row = {
            "id": work.pk, "day": work.actual_day, "operation": work.operation, "actor": work.actor.username,
            "task_id": work.task_id, "task": work.task.title if work.task_id else "",
            "samples": len(members[work.pk]), "correction_of": work.correction_of_id,
            "status": status, "estimated": bool(estimate),
            "posted_by": posting.posted_by.username if posting and posting.posted_by_id else "",
            "posted_at": timezone.localtime(posting.posted_at) if posting and posting.posted_at else None,
            "lines": [_line(line) for line in work.lines],
        }
        if approver and status == "pending":
            payload = [user.pk, sample_id, posting.pk, members[work.pk], row, estimate]
            row["revision"] = Signer(salt="passport.expenses").signature(json.dumps(payload, default=str))
        result.append(row)
    return result


@transaction.atomic
def _approve(sample_id, user, body):
    pk = body.get("worklog")
    revision = body.get("revision")
    if (set(body) != {"worklog", "revision"} or type(pk) is not int or not 0 < pk < 2**63
            or not isinstance(revision, str) or not revision):
        raise ValidationError("Выберите сохранённую заявку и проверьте её состав.")
    # Тот же порядок блокировок, что при изменении состава проб и строк журнала.
    graph_lock()
    if not WorkLog.samples.through.objects.filter(worklog_id=pk, sample_id=sample_id).exists():
        return JsonResponse({"error": "Заявка не найдена в этом паспорте."}, status=404)
    lock_journal(pk, for_expense=False)
    entries = _entries(list(_journals(sample_id).filter(pk=pk)), sample_id, user, True)
    if not entries:
        return JsonResponse({"error": "Заявка больше не содержит строк. Обновите список."}, status=409)
    row = entries[0]
    if row["status"] == "posted":
        return JsonResponse({"created": False})
    if not constant_time_compare(row.get("revision", ""), revision):
        return JsonResponse({"error": "Состав заявки изменился. Обновите список и проверьте расход."}, status=409)
    return JsonResponse({"created": post_expense(pk, user)})


@staff_api("GET", "POST")
def expenses(request, body=None, *, sample_id):
    if not 0 < sample_id < 2**63 or not Sample.objects.filter(pk=sample_id).exists():
        return JsonResponse({"error": "Образец не найден."}, status=404)
    approver = can_post(request.user)
    if request.method == "POST":
        if not approver:
            return JsonResponse({"error": "Нет права проводить расход."}, status=403)
        try:
            return _approve(sample_id, request.user, body)
        except PermissionDenied:
            return JsonResponse({"error": "Нет права проводить расход."}, status=403)
        except (IntegrityError, WorkLog.DoesNotExist):
            return JsonResponse({"error": "Заявка изменилась. Обновите список."}, status=409)

    journals = _journals(sample_id)
    if not approver:
        journals = journals.filter(actor=request.user)
    return JsonResponse({
        "approver": approver,
        "plans": _plans(sample_id, request.user, approver, request.GET.get("plans")),
        "entries": _page(
            journals, request.GET.get("page"),
            lambda rows: _entries(rows, sample_id, request.user, approver),
        ),
    })


urlpatterns = [path("", expenses, name="passport_expenses")]
