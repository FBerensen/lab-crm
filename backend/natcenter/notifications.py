"""Архив за завершённые месяцы и доставка уведомлений руководителям."""
import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Prefetch, Q
from django.http import JsonResponse
from django.utils import timezone

from api.access import staff_api
from lab.models import lead

from .report_models import NatCenterMonthlyReport as Report, NatCenterReportDelivery as Delivery


logger = logging.getLogger(__name__)
LEAD_GROUP = "Руководители"


def _subscribers():
    return get_user_model().objects.filter(is_active=True, is_staff=True, groups__name=LEAD_GROUP)


def _address(user):
    address = user.email.strip()
    try:
        validate_email(address)
    except ValidationError:
        return ""
    return address


def _notify(report):
    missing = _subscribers().exclude(natcenter_inbox__report=report)
    Delivery.objects.bulk_create(
        [Delivery(report=report, recipient_id=pk) for pk in missing.values_list("pk", flat=True)],
        ignore_conflicts=True,
    )


def _publish(month):
    from .monthly import build

    body = build(month)
    with transaction.atomic():
        report, _ = Report.objects.get_or_create(month=month, defaults={"body": body})
        _notify(report)


def _send_pending():
    if not settings.EMAIL_HOST.strip():
        return
    pending = Delivery.objects.filter(sent_at__isnull=True, recipient__in=_subscribers().exclude(email=""))
    # Резервируем письмо до обращения к почтовому серверу. После остановки
    # процесса другой запуск сможет забрать зависшую отправку.
    available = pending.filter(
        Q(claimed_at__isnull=True) | Q(claimed_at__lt=timezone.now() - timedelta(minutes=30))
    )
    for pk in available.order_by("report__month", "pk").values_list("pk", flat=True):
        started = timezone.now()
        if not available.filter(pk=pk).update(claimed_at=started):
            continue
        claim = Delivery.objects.filter(pk=pk, claimed_at=started)
        # Роль и адрес могли измениться с момента формирования отчёта.
        delivery = pending.select_related("recipient", "report").filter(pk=pk, claimed_at=started).first()
        address = _address(delivery.recipient) if delivery else ""
        if not address:
            claim.update(claimed_at=None)
            continue
        try:
            sent = send_mail(
                f"Наццентр · отчёт за {delivery.report.month:%m.%Y}",
                delivery.report.body, settings.DEFAULT_FROM_EMAIL, [address],
            )
        except Exception:
            # Не выводим в журнал адреса и возможные фрагменты письма из ответа SMTP.
            logger.warning("Ошибка отправки уведомления Наццентра №%s", pk)
            sent = 0
        if sent:
            claim.update(claimed_at=None, sent_at=timezone.now(), failed_at=None)
        else:
            claim.update(claimed_at=None, failed_at=timezone.now())


def dispatch():
    """Опубликовать пропущенные месяцы и повторить неотправленные письма."""
    due = (timezone.localdate().replace(day=1) - timedelta(days=1)).replace(day=1)
    latest = Report.objects.only("month").order_by("-month").first()
    if latest and latest.month == due:
        # В группу могли добавить руководителя после публикации текущего отчёта.
        _notify(latest)
    else:
        month = (latest.month + timedelta(days=32)).replace(day=1) if latest else due
        while month <= due:
            _publish(month)
            month = (month + timedelta(days=32)).replace(day=1)
    _send_pending()


def _row(report):
    personal = report.personal[0] if report.personal else None
    return {
        "id": report.pk, "month": report.month, "body": report.body,
        "created_at": timezone.localtime(report.created_at).isoformat(),
        "personal": bool(personal), "read": not personal or personal.read_at is not None,
        "sent": bool(personal and personal.sent_at),
        "failed": bool(personal and personal.failed_at),
    }


@staff_api("GET", "POST")
def inbox(request, body=None):
    if not lead(request.user):
        return JsonResponse({"error": "Отчёты доступны только руководителям."}, status=403)
    subscribed = request.user.groups.filter(name=LEAD_GROUP).exists()
    mine = request.user.natcenter_inbox.all() if subscribed else Delivery.objects.none()
    unread = mine.filter(read_at__isnull=True)
    if request.method == "POST":
        pk = body.get("read")
        if set(body) != {"read"} or type(pk) is not int or not 0 < pk < 2**63:
            return JsonResponse({"error": "Выберите уведомление."}, status=400)
        if not mine.filter(report_id=pk).exists():
            return JsonResponse({"error": "Личное уведомление не найдено."}, status=404)
        unread.filter(report_id=pk).update(read_at=timezone.now())
        return JsonResponse({"unread": unread.count()})
    if request.GET.get("count") == "1":
        return JsonResponse({"unread": unread.count()})

    reports = Report.objects.prefetch_related(Prefetch("deliveries", queryset=mine, to_attr="personal"))
    page = Paginator(reports, 6).get_page(request.GET.get("page"))
    return JsonResponse({
        "unread": unread.count(), "email_configured": bool(settings.EMAIL_HOST.strip()),
        "has_address": bool(_address(request.user)), "subscribed": subscribed,
        "rows": [_row(report) for report in page],
        "total": page.paginator.count, "page": page.number, "pages": page.paginator.num_pages,
    })
