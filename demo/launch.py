"""Автономная проверка LabCRM. Интерфейс сотрудника всегда остаётся на самом ПК."""
import argparse
import ipaddress
import json
import mimetypes
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import webbrowser
from contextlib import contextmanager, nullcontext
from datetime import datetime, time, timedelta
from http.cookiejar import CookieJar
from pathlib import Path
from socketserver import ThreadingMixIn
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler, Request
from uuid import uuid4
from wsgiref.simple_server import make_server, WSGIRequestHandler, WSGIServer

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "frontend/dist"
HOST = "127.0.0.1"
LAN = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def prepare(folder):
    # Никогда не загружаем настройки, базу, сессии или почту рабочей установки.
    if "django" in sys.modules:
        raise RuntimeError("Откройте демоверсию отдельным процессом.")
    os.environ.update(
        DJANGO_SETTINGS_MODULE="backend.settings", DJANGO_DEBUG="0", DJANGO_ADMIN_URL="admin/",
        DJANGO_SECRET_KEY=secrets.token_urlsafe(64), ALLOWED_HOSTS=HOST,
        COOKIE_SECURE="0", SECURE_SSL_REDIRECT="0", TRUST_PROXY="0", CSRF_TRUSTED_ORIGINS="",
        USE_POSTGRES="0", USE_SQLITE="1", EMAIL_HOST="", EMAIL_PORT="587", REPORT_RECIPIENTS="",
        TIME_ZONE="Europe/Moscow", CRM_PUBLIC_URL="",
    )
    sys.path.insert(0, str(ROOT / "backend"))
    import django
    from django.conf import settings

    settings.LAB_DEMO = True
    settings.LAB_DEMO_WIFI = False
    settings.DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": folder / "demo.sqlite3"}}
    settings.MEDIA_ROOT = folder / "media"
    settings.STATIC_ROOT = folder / "static"
    settings.STORAGES["staticfiles"]["BACKEND"] = "django.contrib.staticfiles.storage.StaticFilesStorage"
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.SESSION_COOKIE_NAME = "labdemo_" + secrets.token_hex(8)
    settings.CSRF_COOKIE_NAME = "csrf_" + settings.SESSION_COOKIE_NAME
    settings.SESSION_EXPIRE_AT_BROWSER_CLOSE = True
    django.setup()
    from django.core.management import call_command

    call_command("migrate", interactive=False, verbosity=0)
    call_command("bootstrap")
    call_command("collectstatic", interactive=False, verbosity=0)
    user = populate()
    call_command("scheduler", natcenter_only=True, once=True)
    return user


def populate():
    from django.contrib.auth.models import Group, User
    from django.db import transaction
    from django.utils import timezone
    from natcenter.models import NatCenterAccession, NatCenterBatch, NatCenterStageEvent, NatCenterWorkTotal
    from users.models import Laboratory, LaboratoryMembership

    today = timezone.localdate()
    with transaction.atomic():
        lab = Laboratory.objects.get()
        manager = User.objects.create_user("demo-lead", is_staff=True, first_name="Демо", last_name="Руководитель")
        manager.groups.add(Group.objects.get(name="Руководители"))
        team = [User.objects.create_user(name, first_name=first, last_name=last) for name, first, last in (
            ("demo-anna", "Анна", "Тестова"), ("demo-ivan", "Иван", "Примеров"),
            ("demo-olga", "Ольга", "Образцова"),
        )]
        Group.objects.get(name="Наццентр").user_set.add(*team)
        for user in [manager, *team]:
            LaboratoryMembership.objects.create(user=user, laboratory=lab)

        references = [NatCenterAccession.objects.create(
            crop=crop, crop_key=crop.casefold(), catalog_number=f"DEMO-00{i}",
            variety=f"Учебный сорт {i}", created_by=manager,
        ) for i, crop in enumerate(("Пшеница", "Ячмень", "Овёс"), 1)]
        for i in range(120):
            day = today - timedelta(days=(i * 13) % 120)
            ref = references[i % 3]
            code = f"DEMO-{i+1:03}"
            batch = NatCenterBatch.objects.create(
                intake_code=code, intake_key=code.casefold(), crop=ref.crop, registered_by=team[i % 3],
                accession=ref, extracted_on=None,
            )
            stamp = timezone.make_aware(datetime.combine(day, time(10)))
            NatCenterBatch.objects.filter(pk=batch.pk).update(created_at=stamp)
            count = 4 if i < 53 else 3 if i < 78 else 2 if i < 94 else 1 if i < 111 else 0
            for index, stage in enumerate(NatCenterStageEvent.Stage.values):
                failed = index == 2 and 78 <= i < 85
                if index >= count and not failed:
                    continue
                actor = (index if i % 4 else i) % 3
                event = NatCenterStageEvent.objects.create(
                    batch=batch, stage=stage, actor=team[actor], status="failed" if failed else "done",
                    worked_on=day,
                )
                NatCenterStageEvent.objects.filter(pk=event.pk).update(recorded_at=stamp)
                if i % 5 == 0 and not failed:
                    event.teammates.add(team[(actor + 1) % 3])
        volume = NatCenterWorkTotal.objects.create(
            request_id=uuid4(), worked_on=today.replace(day=1) - timedelta(days=1), stage="fixation",
            quantity=32, actor=manager, comment="Учебная запись",
        )
        volume.participants.add(*team[:2])
        demo_documents(manager)
        demo_passports(manager, today)
        demo_microplants(manager, today)
        demo_bookings(manager)
    return manager


def demo_documents(manager):
    from io import BytesIO
    from django.core.files.base import ContentFile
    from django.utils import timezone
    from openpyxl import Workbook
    from registry.models import MarkerDocument

    for kind, crop, marker in [
        ("pcr", "Горох", "ДЕМО-01"), ("pcr", "Горох", "ДЕМО-02"),
        ("pcr", "Пшеница", "ДЕМО-01"), ("restriction", "Горох", "ДЕМО-01"),
    ]:
        book = Workbook()
        book.active.append(["Учебная карточка. Только для проверки справочника."])
        book.active.append([crop, marker, MarkerDocument.Kind(kind).label])
        content = BytesIO()
        book.save(content)
        filename = f"{crop}_{marker}_{kind}.xlsx"
        MarkerDocument.objects.create(
            crop=crop, marker=marker, kind=kind, version="1", title="Учебная карточка",
            file=ContentFile(content.getvalue(), name=filename), original_name=filename,
            author=manager, state="current", reviewed_at=timezone.now(), reviewer=manager,
        )


def demo_bookings(manager):
    """Примеры в отдельной временной базе, в том числе одна текущая запись."""
    from django.contrib.auth.models import User
    from django.utils import timezone
    from equipment.models import Instrument, InstrumentBooking, InstrumentService

    maria = User.objects.create_user("demo-tech", first_name="Мария", last_name="Тестова", is_staff=True)
    alexey = User.objects.create_user("demo-lab", first_name="Алексей", last_name="Примеров", is_staff=True)
    for code, name, kind in [
        ("CF-1", "Центрифуга №1", Instrument.Kind.CENTRIFUGE),
        ("ND-1", "Спектрофотометр №1", Instrument.Kind.NANODROP),
    ]:
        Instrument.objects.create(code=code, name=name, room="Комната выделения", kind=kind)
    devices = {item.code: item for item in Instrument.objects.all()}
    now = timezone.localtime()
    base = now.replace(minute=now.minute // 30 * 30, second=0, microsecond=0)
    tomorrow = (base + timedelta(days=1)).replace(hour=10, minute=0)
    for code, user, start, minutes, purpose in [
        ("C1000-1", maria, base, 60, "Учебная группа"),
        ("EPP-1", alexey, base + timedelta(minutes=60), 90, "Проект «Коллекция»"),
        ("C1000-2", manager, base + timedelta(minutes=120), 60, "Занятие для стажёров"),
        ("C1000-1", alexey, tomorrow, 60, "Проект «Архив»"),
        ("GEL-1", alexey, base + timedelta(minutes=30), 60, "Учебная группа"),
        ("GEL-1", maria, tomorrow, 90, "Занятие для стажёров"),
        ("NANOFOR-05", alexey, tomorrow + timedelta(hours=2), 90, "Учебная группа"),
    ]:
        InstrumentBooking.objects.create(
            instrument=devices[code], user=user, start_time=start,
            end_time=start + timedelta(minutes=minutes), purpose=purpose,
        )
    InstrumentBooking.objects.create(
        activity='dna', user=maria, start_time=base + timedelta(minutes=90),
        end_time=base + timedelta(minutes=150), purpose='Проект «Коллекция»', checklist=['nitrogen'],
    )
    InstrumentBooking.objects.create(
        activity='fixation', user=manager, start_time=tomorrow,
        end_time=tomorrow + timedelta(minutes=30), purpose='Проект «Архив»',
    )
    InstrumentService.objects.create(
        instrument=devices['NANOFOR-05'], performed_by=manager, performed_on=now.date() - timedelta(days=14),
    )


def demo_microplants(manager, today):
    from django.contrib.auth.models import User
    from microplants.mutations import create_batch, create_card, create_cost

    assistant = User.objects.create_user("demo-gardener", is_staff=True, first_name="Вера", last_name="Тестова")
    batches = [create_batch(manager, {
        "code": f"С-0{i}", "title": f"Учебная партия {i}", "date": (today - timedelta(days=14)).isoformat(),
        "prepared_by": person.pk,
    }) for i, person in enumerate((assistant, manager), 1)]
    create_cost(manager, {
        "batch": batches[0].pk, "date": batches[0].date.isoformat(), "title": "Учёт рабочего времени",
        "kind": "labor", "quantity": "1.5", "unit": "ч", "price": "300",
    })
    cards = []
    for i, (name, variety, state) in enumerate((
        ("Земляника", "Линия А", "active"), ("Земляника", "Линия А", "review"),
        ("Яблоня", "Линия Б", "transferred"), ("Малина", "Линия В", "active"),
        ("Картофель", "Линия Г", "registered"), ("Земляника", "Линия А", "active"),
    ), 1):
        card = create_card(manager, {
            "code": f"МКР-{i:03}", "crop": name, "variety": variety, "catalogue": f"ДЕМО-{variety[-1]}",
            "origin": "Учебная коллекция", "parent": str(cards[0].token) if i in (2, 6) else None,
            "date": (today - timedelta(days=7 - i)).isoformat(), "batch": batches[1 if i % 3 == 0 else 0].pk,
            "location": f"Зал 1 · Стеллаж {i}", "owner": manager.pk, "status": state, "quantity": 3 + i,
        })
        cards.append(card)
        create_cost(manager, {
            "card": str(card.token), "date": today.isoformat(), "kind": "material", "title": "Этикетки",
            "quantity": str(card.quantity), "unit": "шт", "price": "2.50",
        })


def demo_passports(manager, today):
    from decimal import Decimal
    from django.utils import timezone
    from lab.models import (
        Lot, MaterialPassport, Movement, NatCenterBatch, Project, Sample, SampleCustody, SampleRecord, StoragePlace,
        Task, TaskMaterialPlan, WorkLog, ElectrophoresisGel, ElectrophoresisLane, SourceBlock, SourceBlockWell,
    )

    project = Project.objects.create(title="Коллекция Наццентра", kind="Госзадание", manager=manager)
    other = Project.objects.create(title="Паспортизация коллекции", kind="Проект", manager=manager)
    rack = StoragePlace.objects.create(name="Архив · Шкаф 1")
    box = StoragePlace.objects.create(name="Коробка А", parent=rack)
    StoragePlace.objects.create(name="Коробка Б", parent=rack)
    samples = []
    for i, batch in enumerate(NatCenterBatch.objects.select_related("accession").order_by("pk")[:8], 1):
        passport = MaterialPassport.objects.create(
            vir_catalogue_number=batch.accession.catalog_number, species=batch.crop, origin="Учебная коллекция",
        )
        sample = Sample.objects.create(
            project=project, material_passport=passport, series="НЦ", number=str(i),
            kind="Коллекционный образец", received_in_lab_date=timezone.localdate(batch.created_at),
            storage_place=box, sampling_location="Учебный участок",
        )
        batch.sample = sample
        batch.save(update_fields=["sample"])
        SampleCustody.objects.create(sample=sample, revision=1, action="move", source_name="Приёмная",
                                     target_name=box.name, actor=manager, comment="Регистрация коллекции")
        samples.append(sample)
    first = samples[0]
    first.projects.add(other)
    Sample.objects.create(series="ПР", number="1", kind="Другое", parent=first,
                          material_passport=first.material_passport, project=project)
    SampleRecord.objects.create(sample=first, text="Паспорт сверен с реестром коллекции.",
                                author=manager, state="current", reviewer=manager, reviewed_at=timezone.now())
    SampleRecord.objects.create(sample=first, text="Уточнено происхождение образца.", author=manager)
    task = Task.objects.create(project=project, title="Проверка маркировки", owner=manager, reviewer=manager, due=today)
    task.samples.add(*samples[:5])
    gel = ElectrophoresisGel.objects.create(task=task, actor=manager, status="completed")
    ElectrophoresisLane.objects.create(gel=gel, lane_number=1, sample=first)
    block = SourceBlock.objects.create(name="Учебный блок", created_by=manager, updated_by=manager,
                                       default_dna_ul=0, default_water_ul=0)
    SourceBlockWell.objects.create(block=block, row="A", column=1, sample=first, dna_ul=0, water_ul=0,
                                   created_by=manager, updated_by=manager)
    work = WorkLog.objects.create(task=task, actor=manager, operation="Маркировка коробок", detail="Учебная запись")
    work.samples.add(*samples[:2])
    lot = Lot.objects.create(code="DEMO-LABEL", name="Этикетки", unit="шт", quantity=Decimal("60"))
    TaskMaterialPlan.objects.create(task=task, lot=lot, planned_qty=Decimal("10"), created_by=manager, updated_by=manager)
    box_lot = Lot.objects.create(code="DEMO-BOX", name="Архивная коробка", unit="шт", quantity=Decimal("8"))
    TaskMaterialPlan.objects.create(task=task, lot=box_lot, planned_qty=Decimal("1"), distribution="once",
                                    created_by=manager, updated_by=manager)
    printing = Task.objects.create(project=project, title="Печать маркировки", owner=manager, reviewer=manager, due=today)
    printing.samples.add(*samples[2:7])
    log = WorkLog.objects.create(task=printing, actor=manager, operation="Печать этикеток", detail="Учебный расход")
    log.samples.add(*samples[2:4])
    Lot.objects.create(code="DEMO-LEDGER", name="Учебная позиция склада", unit="мкл", quantity=Decimal("100000"))
    for code, name, unit, stock, plan in (
        ("DEMO-INK", "Чернила для маркировки", "мл", "20", "3.125"),
        ("DEMO-STAMP", "Краска для штампа", "мкл", "800", "311.25"),
        ("DEMO-TONER", "Тонер", "г", "50", "8.125"),
    ):
        lot = Lot.objects.create(code=code, name=name, unit=unit, quantity=Decimal(stock))
        TaskMaterialPlan.objects.create(task=printing, lot=lot, planned_qty=Decimal(plan),
                                        created_by=manager, updated_by=manager)
        if code == "DEMO-TONER":
            Movement.objects.create(task=printing, lot=lot, actor=manager, kind="reserve",
                                    qty=Decimal("1.2"), note="Резерв на печать этикеток")


def application(user, entry):
    from django.conf import settings
    from django.contrib.auth import login
    from django.core.wsgi import get_wsgi_application
    from django.http import HttpResponse
    from django.shortcuts import redirect
    from django.urls import path, re_path
    from django.views.decorators.cache import never_cache
    from django.views.static import serve
    from backend.urls import urlpatterns

    # Маршрут входа существует только в этом локальном демонстрационном процессе.
    @never_cache
    def enter(request):
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        if request.GET.get("view") == "equipment":
            return redirect("/equipment")
        return redirect("/microplants" if settings.LAB_DEMO_WIFI else "/natcenter?tab=stats")

    page = (DIST / "index.html").read_text(encoding="utf-8").replace('<div id="app">', (
        '<div class="demo-notice" style="background:#fff0c7;color:#583509;text-align:center;padding:9px;font-size:14px">'
        '<b>Демоверсия</b> · Данные вымышлены. При закрытии программы изменения сбросятся.</div>'
        '<div id="app">'
    ))
    mimetypes.add_type("text/javascript", ".js")
    mimetypes.add_type("text/css", ".css")
    urlpatterns.insert(0, path(entry, enter))
    urlpatterns.insert(1, path("assets/<path:path>", serve, {"document_root": DIST / "assets"}))
    urlpatterns.insert(2, path("", lambda request: HttpResponse(page)))
    urlpatterns.append(path("microplants/<uuid:token>", lambda request, token: HttpResponse(page)))
    urlpatterns.append(path("labels/<uuid:token>", lambda request, token: HttpResponse(page)))
    urlpatterns.append(re_path(r"^[\w-]+/?$", lambda request: HttpResponse(page)))
    return get_wsgi_application()


class LocalServer(ThreadingMixIn, WSGIServer):
    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            from django.db import connections
            connections.close_all()


class LocalHandler(WSGIRequestHandler):
    def log_message(self, fmt, *args):
        # Не записываем локальный адрес входа в журналы.
        pass


def windows_interfaces():
    """Адреса активных физических адаптеров Windows. Подключение к интернету не требуется."""
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    script = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$choices = @()
try {
    $adapters = Get-NetAdapter -Physical | Where-Object { $_.Status -eq 'Up' }
    $addresses = Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred
    $choices = @($addresses | Where-Object { $adapters.InterfaceIndex -contains $_.InterfaceIndex } |
        Select-Object InterfaceAlias,IPAddress,PrefixLength)
} catch { $choices = @() }
if (-not $choices.Count) {
    # Built-in .NET fallback when the NetAdapter module is unavailable.
    $choices = @(foreach ($nic in [Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()) {
        if ($nic.OperationalStatus -ne 'Up' -or $nic.NetworkInterfaceType -notin 'Ethernet','Wireless80211') { continue }
        foreach ($ip in $nic.GetIPProperties().UnicastAddresses) {
            if ($ip.Address.AddressFamily -eq 'InterNetwork' -and $ip.IPv4Mask) {
                [PSCustomObject]@{InterfaceAlias=$nic.Name; IPAddress=$ip.Address.ToString(); PrefixLength=$ip.IPv4Mask.ToString()}
            }
        }
    })
}
ConvertTo-Json -Compress -InputObject $choices
"""
    try:
        result = subprocess.run(
            [str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=16, check=True,
        )
        choices = json.loads(result.stdout)
        if not isinstance(choices, list):
            raise ValueError
        return choices
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise SystemExit("Не удалось получить сетевые адреса Windows. Проверьте подключение и доступность "
                         "PowerShell. Для работы только на ПК запустите Demo.bat.") from exc


def lan_options(adapters):
    choices = {}
    for row in adapters:
        try:
            interface = ipaddress.IPv4Interface((row["IPAddress"], row["PrefixLength"]))
        except (KeyError, ValueError, TypeError):
            continue
        if interface.network.prefixlen > 30 or not any(interface.network.subnet_of(net) for net in LAN):
            continue
        if interface.ip in (interface.network.network_address, interface.network.broadcast_address):
            continue
        name = "".join(c for c in str(row.get("InterfaceAlias", "")) if c.isprintable())
        choices[interface] = name
    return list(choices.items())


def choose_lan():
    choices = lan_options(windows_interfaces())
    if not choices:
        raise SystemExit("Не найден частный IPv4-адрес. Подключите ПК к домашней или лабораторной сети "
                         "и снова запустите Demo-WiFi.bat.")
    if len(choices) > 1:
        print("Выберите сеть, к которой подключён телефон.")
        for index, (address, name) in enumerate(choices, start=1):
            print(f"  {index}. {name}  ·  {address.ip}")
        while True:
            try:
                number = int(input("Введите номер сети и нажмите Enter → "))
            except ValueError:
                continue
            except EOFError:
                raise SystemExit("Необходимо выбрать сеть для телефона.") from None
            if 1 <= number <= len(choices):
                return choices[number - 1][0]
    return choices[0][0]


class PhoneServer(LocalServer):
    allow_reuse_address = False

    def verify_request(self, request, client_address):
        request.settimeout(8)
        return ipaddress.IPv4Address(client_address[0]) in self.subnet


@contextmanager
def serving(server):
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield
    finally:
        server.shutdown()
        thread.join()


@contextmanager
def share_demo(interface):
    from django.conf import settings
    from microplants import phone

    # Не передаём запросы с телефона основному приложению даже при несуществующем адресе.
    def read_only(environ, start_response):
        if environ.get("HTTP_HOST") != authority or environ["REQUEST_METHOD"] != "GET":
            start_response("403 Forbidden", [("Content-Length", "0")])
            return [b""]
        return phone.application(environ, start_response)

    address = str(interface.ip)
    try:
        server = make_server(address, 0, read_only, server_class=PhoneServer, handler_class=LocalHandler)
    except OSError as exc:
        raise SystemExit("Не удалось открыть адрес для телефона. Проверьте подключение к сети "
                         "и перезапустите Demo-WiFi.bat.") from exc
    with server:
        server.subnet = interface.network
        authority = f"{address}:{server.server_port}"
        if address not in settings.ALLOWED_HOSTS:
            settings.ALLOWED_HOSTS.append(address)
        settings.CRM_PUBLIC_URL = "http://" + authority
        settings.LAB_DEMO_WIFI = True
        with serving(server):
            yield settings.CRM_PUBLIC_URL


def check_phone(origin, entry, card, labels):
    # Отдельный клиент без cookies и прав сотрудника.
    client = build_opener(ProxyHandler({}))
    link = origin + "/microplants/" + card["token"]
    with client.open(link, timeout=10) as response:
        assert card["code"] in response.read().decode()
        assert not response.headers.get("Set-Cookie")
    for label in labels:
        with client.open(origin + "/labels/" + label["token"], timeout=10) as response:
            html = response.read().decode()
            assert card["code"] in html and label["serial"] in html
            assert not response.headers.get("Set-Cookie")
    for request in (
        Request(origin + "/"), Request(origin + "/" + entry), Request(origin + "/api/session/"),
        Request(origin + "/admin/"), Request(origin + "/api/microplants/"),
        Request(origin + "/microplants/" + str(uuid4())), Request(link, headers={"Host": "invalid.local"}),
        Request(link, headers={"Host": HOST}), Request(link, method="POST"),
    ):
        try:
            with client.open(request, timeout=10):
                raise AssertionError("Unexpected access to desktop CRM via phone listener")
        except HTTPError as exc:
            with exc:
                assert exc.code in (403, 404, 405), exc.code
    print("OK: read-only phone card, separate ports, restricted host and desktop access.")


def check(base, entry, phone_origin=""):
    client = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))

    def get(url):
        with client.open(base + url, timeout=15) as result:
            return result.read()

    assert not json.loads(get("api/session/"))["authenticated"]
    assert "Демоверсия" in get(entry).decode()
    session = json.loads(get("api/session/"))
    assert session["natcenter_supervisor"] and session["reports_unread"] == 1
    dashboard = json.loads(get("api/natcenter/dashboard/"))
    assert dashboard["plan"]["target"] == 1000
    assert dashboard["progress"]["counts"]["complete"] == 53
    assert len(dashboard["stats"]["rows"]) == 3
    assert json.loads(get("api/natcenter/notifications/"))["unread"] == 1
    schedule = json.loads(get("api/equipment/?section=pcr"))
    assert schedule["total"] == 4 and schedule["bookings"][0]["name"] == "Мария Тестова"
    assert json.loads(get("api/equipment/?section=gels&day=tomorrow"))["total"] >= 1
    assert json.loads(get("api/equipment/?section=extraction"))["total"] == 2
    assert json.loads(get("api/equipment/?section=other"))["total"] == 1
    assert session["service_due"] == 1
    assert json.loads(get("api/documents/?catalogue=1&kind=pcr"))["crops"] == ["Горох", "Пшеница"]
    assert json.loads(get("api/electrophoresis/"))["gels"][0]["can_upload"]
    plants = json.loads(get("api/microplants/"))
    assert plants["total"] == 6
    token = plants["rows"][0]["token"]
    card = json.loads(get(f"api/microplants/{token}/"))
    assert card["batch"]["prepared_by"]["name"]
    assert b"<svg" in get(f"api/microplants/{token}/qr/")
    assert "Демоверсия" in get(f"microplants/{token}").decode()
    assert "Демоверсия" in get(f"labels/{token}").decode()
    assert session["demo"] and session["demo_wifi"] == bool(phone_origin)
    assert session["microplants_origin"] == phone_origin
    if phone_origin:
        assert base.rstrip("/") != phone_origin
        second = plants["rows"][1]
        items = [{"token": row["token"], "count": n, "revision": row["revision"]}
                 for row, n in [(card, 2), (second, 1)]]
        issue = Request(
            base + "api/microplants/labels/",
            data=json.dumps({"uid": str(uuid4()), "items": items}).encode(),
            headers={"X-CSRFToken": session["csrf_token"], "Content-Type": "application/json"},
        )
        with client.open(issue, timeout=10) as result:
            labels = json.loads(result.read())["labels"]
        assert [row["card"] for row in labels] == [token, token, second["token"]]
        assert all(len({str(row[field]) for row in labels}) == 3 for field in ("token", "serial", "modules"))
        check_phone(phone_origin, entry, card, labels[:2])
        check_phone(phone_origin, entry, second, labels[2:])
    sample_id = json.loads(get("api/passports/?scope=confirmed"))["rows"][0]["id"]
    sample = f"api/passports/sample/{sample_id}/"
    assert json.loads(get(sample))["batches"][0]["code"] == "DEMO-001"
    assert json.loads(get(sample + "history/"))["total"] >= 5
    work = json.loads(get(sample + "expenses/"))["entries"]["rows"][0]
    assert work["samples"] == 2 and work["status"] == "draft"
    sheet = json.loads(get(f"api/worklog/{work['id']}/consumables/"))
    assert [row["suggested"] for row in sheet["rows"]] == ["4", "1"]
    logs = json.loads(get("api/worklog/"))["worklogs"]
    job = next(item for item in logs if item["operation"] == "Печать этикеток")
    measured = json.loads(get(f"api/worklog/{job['id']}/consumables/"))
    assert {row["unit"]: row["suggested"] for row in measured["rows"]} == {
        "мл": "1.2500", "мкл": "124.5000", "г": "3.2500",
    }
    assert get("static/admin/css/base.css")
    assert get("assets/" + next((DIST / "assets").glob("index-*.js")).name)
    print("OK: demo login, static files, 120 samples, 53 completed, plan, report and sample passport.")


def main():
    parser = argparse.ArgumentParser(description="Демоверсия LabCRM для Windows")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true")
    modes.add_argument("--wifi", action="store_true")
    modes.add_argument("--check-wifi", action="store_true")
    modes.add_argument("--wifi-loopback", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not (DIST / "index.html").is_file():
        raise SystemExit("Не найден интерфейс. Извлеките весь архив и запустите Demo.bat.")
    interface = None
    if args.wifi:
        print("Используйте доверенную сеть и вымышленные данные. При запросе Windows разрешите доступ "
              "только для частных сетей. Не отключайте брандмауэр.", flush=True)
        interface = choose_lan()
    elif args.check_wifi or args.wifi_loopback:
        if args.check_wifi and os.name == "nt":
            # Проверяем PowerShell на Windows без вывода адресов и сетевого доступа.
            lan_options(windows_interfaces())
        # Автопроверки не открывают порт в локальной сети.
        interface = ipaddress.IPv4Interface(HOST + "/32")
    print("LabCRM · Готовим учебную базу. Подождите несколько секунд…", flush=True)
    with tempfile.TemporaryDirectory(prefix="labcrm-demo-") as folder:
        try:
            user = prepare(Path(folder))
            entry = "preview/" + secrets.token_urlsafe(32) + "/"
            phone = share_demo(interface) if interface else nullcontext("")
            with phone as phone_origin:
                app = application(user, entry)
                with make_server(HOST, 0, app, server_class=LocalServer, handler_class=LocalHandler) as server:
                    base = f"http://{HOST}:{server.server_port}/"
                    if args.check or args.check_wifi:
                        with serving(server):
                            check(base, entry, phone_origin)
                        return
                    if phone_origin:
                        print(f"Адрес QR для телефона  ·  {phone_origin}")
                        print("1. Подключите телефон к той же сети, что и ПК.")
                        print("2. На ПК откройте МКР-001 и наведите камеру телефона на QR-код.")
                        print("3. Телефон покажет карточку для чтения. После закрытия окна ссылки перестанут работать.")
                    print("Оставьте это окно открытым. Для остановки нажмите Ctrl+C.")
                    print("Если браузер не открылся на ПК, скопируйте в него этот адрес.\n" + base + entry, flush=True)
                    webbrowser.open(base + entry)
                    server.serve_forever()
        except KeyboardInterrupt:
            print("Демоверсия остановлена.")
        finally:
            if "django.db" in sys.modules:
                from django.db import connections
                connections.close_all()


if __name__ == "__main__":
    main()
