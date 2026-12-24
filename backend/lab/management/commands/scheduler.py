import time
from datetime import date, timedelta

from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone

from lab.reports import build_report, send_approved_reports
from natcenter import notifications


class Command(BaseCommand):
    help = "Ежемесячные отчёты Наццентра, квартальные черновики и отправка утверждённых отчётов."

    def add_arguments(self, parser):
        parser.add_argument("--natcenter-only", action="store_true", help="Только отчёты Наццентра")
        parser.add_argument("--once", action="store_true", help="Выполнить один цикл и выйти")

    def handle(self, *args, **options):
        while True:
            try:
                close_old_connections()
                notifications.dispatch()
            except Exception as exc:
                if options["once"]:
                    raise
                self.stderr.write(f"Ошибка отчёта Наццентра: {exc}")

            if not options["natcenter_only"]:
                try:
                    self.quarterly()
                except Exception as exc:
                    if options["once"]:
                        raise
                    self.stderr.write(f"Ошибка квартального отчёта: {exc}")

            close_old_connections()
            if options["once"]:
                return
            time.sleep(3600)

    def quarterly(self):
        today = timezone.localdate()
        current_q = (today.month - 1) // 3 + 1
        quarter_start = date(today.year, (current_q - 1) * 3 + 1, 1)
        # После простоя сформировать последний положенный черновик.
        if today >= quarter_start + timedelta(days=4):
            year, q = (today.year - 1, 4) if current_q == 1 else (today.year, current_q - 1)
            build_report(year, q)
        send_approved_reports()
