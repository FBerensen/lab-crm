"""Этикетка содержит только адрес кабинета, доступ по обычной сессии CRM."""
import qrcode
from django.conf import settings
from django.http import HttpResponse, JsonResponse
from qrcode.image.svg import SvgPathFillImage

from api.access import staff_api
from .models import PlantCard


@staff_api("GET")
def qr_label(request, *, token):
    if not PlantCard.objects.filter(token=token).exists():
        return JsonResponse({"error": "Паспорт не найден."}, status=404)
    path = f"/microplants/{token}"
    target = settings.CRM_PUBLIC_URL + path if settings.CRM_PUBLIC_URL else request.build_absolute_uri(path)
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4)
    qr.add_data(target)
    svg = qr.make_image(image_factory=SvgPathFillImage)
    return HttpResponse(svg.to_string(), content_type="image/svg+xml")
