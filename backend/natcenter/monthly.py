"""Текст ежемесячной сводки Наццентра для руководителей."""
from calendar import monthrange
from datetime import date

from django.db.models import Count, Exists, OuterRef, Q, Sum
from django.utils import timezone

from . import goals, progress, statistics
from .models import NatCenterBatch, NatCenterStageEvent, NatCenterWorkTotal


def _by_stage(values):
    for key, label in NatCenterStageEvent.Stage.choices:
        yield f"• {label} — {values[key]}"


def _plan_lines(year):
    plan = goals.plan_for_year(year, include_choices=False)
    yield f"Годовой план по выделению ДНК на {year} год"
    if not plan["target"]:
        yield f"План не задан. Учтено образцов — {plan['done']}."
        return
    done, target = plan["done"], plan["target"]
    yield f"Выполнено {done} из {target}, осталось {max(target - done, 0)}."
    for row in plan["crops"]:
        crop = " ".join(row["crop"].split())
        yield f"• {crop} — {row['done']} из {row['target']}, осталось {max(row['target'] - row['done'], 0)}."


def _monthly_counts(first, last, start, end):
    # Для письма нужны только итоги. EXISTS проверяет участие, не умножая
    # результат этапа на число коллег в команде.
    colleagues = NatCenterStageEvent.teammates.through.objects.filter(natcenterstageevent_id=OuterRef("pk"))
    completed = NatCenterStageEvent.objects.filter(
        Q(actor_participated=True) | Exists(colleagues),
        worked_on__range=(first, last), status=NatCenterStageEvent.Status.DONE, current=True,
    )
    stages = NatCenterStageEvent.Stage.values
    totals = completed.aggregate(
        samples=Count("batch_id", distinct=True), done=Count("pk"),
        **{stage: Count("pk", filter=Q(stage=stage)) for stage in stages},
    )
    totals["registered"] = NatCenterBatch.objects.filter(
        registered_by__isnull=False, created_at__range=(start, end),
    ).count()
    volume = NatCenterWorkTotal.objects.filter(
        worked_on__range=(first, last), removed_at__isnull=True,
    ).aggregate(**{stage: Sum("quantity", filter=Q(stage=stage), default=0) for stage in stages})
    volume["done"] = sum(volume.values())
    return totals, volume


def build(first_day: date) -> str:
    """Сводка за календарный месяц и состояние журнала на дату составления."""
    first = first_day.replace(day=1)
    last = first.replace(day=monthrange(first.year, first.month)[1])
    start, end = statistics._bounds({"start": first.isoformat(), "end": last.isoformat()})
    totals, volume = _monthly_counts(first, last, start, end)
    snapshot = progress.snapshot(start, end)
    counts = snapshot["counts"]

    lines = [
        "Наццентр · Сводка за месяц",
        f"{first:%d.%m.%Y}–{last:%d.%m.%Y}",
        "",
        "Работа по карточкам за месяц",
        f"Новых образцов — {totals['registered']}",
        f"Образцов с выполненной работой — {totals['samples']}",
        f"Полностью завершено за месяц — {counts['finished']}",
        f"Выполнено этапов — {totals['done']}",
        *_by_stage(totals),
        "",
        "Общие объёмы без кодов за месяц",
        f"Сумма по этапам — {volume['done']}",
        *_by_stage(volume),
        "",
        f"Состояние журнала на {timezone.localdate():%d.%m.%Y}",
        f"Всего образцов — {counts['all']}",
        f"Завершено — {counts['complete']}",
        f"В процессе — {counts['started']}",
        f"Не начато — {counts['untouched']}",
        f"С неудачными отметками — {counts['failed']}",
    ]
    for key, label in NatCenterStageEvent.Stage.choices:
        stage = snapshot["stages"][key]
        lines.append(
            f"• {label} — выполнено {stage['done']}, без отметки {stage['pending']}, не удалось {stage['failed']}."
        )
    lines.append("")
    lines.extend(_plan_lines(first.year))
    return "\n".join(lines)
