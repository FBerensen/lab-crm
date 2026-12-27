"""Минимальный WSGI-просмотр одного демонстрационного паспорта по UUID.

Не подключается к URLconf Django. Этот обработчик получает только отдельный
сетевой слушатель, создаваемый при явном запуске демо по Wi-Fi.
"""
import re
from uuid import UUID

from django.conf import settings
from django.template.loader import render_to_string

from .models import PlantCard, PlantLabel
from .mutations import display


PATH = re.compile(r"/(microplants|labels)/([0-9a-fA-F-]{36})")


def _respond(start_response, status, body):
    payload = body.encode("utf-8")
    headers = [
        ("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(payload))),
        ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
        ("Referrer-Policy", "no-referrer"), ("X-Frame-Options", "DENY"),
        ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; "
                                    "base-uri 'none'; form-action 'none'"),
    ]
    if status.startswith("405"):
        headers.append(("Allow", "GET"))
    start_response(status, headers)
    return [payload]


def application(environ, start_response):
    def missing():
        return _respond(start_response, "404 Not Found",
                        '<meta name="viewport" content="width=device-width, initial-scale=1">'
                        '<h2>Паспорт недоступен</h2>Откройте QR-код из текущего сеанса Demo-WiFi на компьютере.')

    if not (getattr(settings, "LAB_DEMO", False) and getattr(settings, "LAB_DEMO_WIFI", False)):
        return missing()
    if environ.get("REQUEST_METHOD") != "GET":
        return _respond(start_response, "405 Method Not Allowed", "Доступно только чтение.")
    match = PATH.fullmatch(environ.get("PATH_INFO", ""))
    if not match:
        return missing()
    try:
        token = UUID(match[2])
    except ValueError:
        return missing()
    if str(token) != match[2].lower():
        return missing()
    label = None
    if match[1] == "labels":
        label = PlantLabel.objects.select_related("run").filter(token=token).first()
        if not label:
            return missing()
        where = {"pk": label.run.card_id}
    else:
        where = {"token": token}
    card = PlantCard.objects.select_related("owner", "parent", "batch__prepared_by").filter(**where).first()
    if not card:
        return missing()
    html = render_to_string("lab/wifi_passport.html", {
        "card": card, "serial": label.serial if label else "", "owner": display(card.owner),
        "maker": display(card.batch.prepared_by) if card.batch_id else "",
    })
    return _respond(start_response, "200 OK", html)
