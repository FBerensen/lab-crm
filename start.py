#!/usr/bin/env python3
"""Локальный запуск Django, Vue и отчётов Наццентра. Остановка по Ctrl+C."""
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import webbrowser
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
VENV = BACKEND / ".venv"
IS_WIN = os.name == "nt"
HOST = "127.0.0.1"
DJANGO_PORT = 8000
VITE_PORT = 5173


def setup_backend():
    py = VENV / ("Scripts/python.exe" if IS_WIN else "bin/python")
    if not py.is_file():
        if VENV.exists():
            raise RuntimeError("В backend/.venv не найден Python. Проверьте окружение.")
        if sys.version_info < (3, 10):
            raise RuntimeError("Для создания окружения нужен Python 3.10 или новее. Используйте Python 3.12.")
        subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)

    def run(*args):
        subprocess.run([str(py), *args], cwd=BACKEND, check=True)

    run("-c", "import sys; sys.version_info >= (3, 10) or sys.exit('В backend/.venv нужен Python 3.10 или новее.')")
    check_django = subprocess.run(
        [str(py), "-c", "import django; from PIL import Image"], capture_output=True
    )
    if check_django.returncode:
        run("-m", "pip", "install", "-r", "requirements.txt")

    first_db = not (BACKEND / "db.sqlite3").exists()
    run("manage.py", "migrate", "--noinput")
    run("manage.py", "bootstrap")
    if first_db and (BACKEND / "db.sqlite3").exists():
        print(f'Для первого входа создайте администратора в другом терминале:\n'
              f'cd "{BACKEND}" && "{py}" manage.py createsuperuser')
    return py


def frontend_is_current(modules):
    if not (modules / "vite/bin/vite.js").is_file():
        return False
    manifest = json.loads((FRONTEND / "package.json").read_text(encoding="utf-8"))
    locked = json.loads((FRONTEND / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    for group in ("dependencies", "devDependencies"):
        if manifest.get(group) != locked[""].get(group):
            return False
        for name in manifest.get(group, {}):
            try:
                package = json.loads((modules / name / "package.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return False
            if package.get("version") != locked[f"node_modules/{name}"]["version"]:
                return False
    return True


def setup_frontend():
    node = shutil.which("node")
    if not node or not (FRONTEND / "package.json").is_file():
        print("Vue недоступен. Запускаем только Django.")
        return None
    version = subprocess.check_output([node, "-p", "process.versions.node"], text=True)
    major, minor = map(int, version.split(".")[:2])
    if not (major == 20 and minor >= 19 or (major, minor) >= (22, 12)):
        raise RuntimeError(f"Node.js {version.strip()} несовместим с Vite 8. Установите Node.js 24.")

    modules = FRONTEND / "node_modules"
    if frontend_is_current(modules):
        return node
    npm = shutil.which("npm.cmd" if IS_WIN else "npm")
    if not npm or modules.is_symlink() or (modules.exists() and not modules.is_dir()):
        raise RuntimeError("Проверьте установку npm и каталог frontend/node_modules.")

    # npm ci очищает node_modules. Устанавливаем отдельно, чтобы сбой не затронул рабочую копию.
    cache = FRONTEND / ".npm-cache"
    cache.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=cache) as tmp:
        for name in ("package.json", "package-lock.json"):
            shutil.copyfile(FRONTEND / name, Path(tmp) / name)
        subprocess.run([npm, "ci", "--include=dev", "--no-audit", "--no-fund"],
                       cwd=tmp, env={**os.environ, "NPM_CONFIG_CACHE": str(cache)}, check=True)
        staged = Path(tmp) / "node_modules"
        if not frontend_is_current(staged):
            raise RuntimeError("Установка зависимостей Vue не завершена.")
        backup = None
        if modules.exists():
            backup = Path(mkdtemp(prefix="previous-", dir=cache)) / "node_modules"
            modules.rename(backup)
            print(f"Предыдущие зависимости сохранены в {backup}")
        try:
            staged.rename(modules)
        except OSError:
            if backup:
                backup.rename(modules)
            raise
    return node


def check_port(port):
    with socket.socket() as sock:
        if not IS_WIN:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, port))
        except OSError as exc:
            raise RuntimeError(f"Не удалось занять {HOST}:{port}. Проверьте, не запущена ли уже LabCRM.") from exc


def check_running(processes):
    for proc in processes:
        if proc.poll() is not None:
            raise RuntimeError(f"Сервер {Path(proc.args[0]).name} завершился с кодом {proc.returncode}.")


def wait_until_ready(processes, port):
    # При запуске Vue проверяется и прокси Vite, и доступность БД через Django.
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        check_running(processes)
        connection = HTTPConnection(HOST, port, timeout=1)
        try:
            connection.request("GET", "/healthz/")
            response = connection.getresponse()
            data = json.load(response) if response.status == 200 else None
            if isinstance(data, dict) and data.get("status") == "ok":
                check_running(processes)
                return
        except (OSError, HTTPException, ValueError):
            pass
        finally:
            connection.close()
        time.sleep(0.25)
    raise RuntimeError(f"LabCRM не ответила на {HOST}:{port}/healthz/ за 30 секунд.")


def stop_server(proc):
    if proc.poll() is not None:
        return
    try:
        if IS_WIN:
            proc.terminate()
        else:
            os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=5)
    except ProcessLookupError:
        proc.wait()
    except subprocess.TimeoutExpired:
        try:
            if IS_WIN:
                proc.kill()
            else:
                os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()


def main():
    processes = []
    try:
        check_port(DJANGO_PORT)
        node = setup_frontend()
        if node:
            check_port(VITE_PORT)
        py = setup_backend()
        target_port = VITE_PORT if node else DJANGO_PORT
        processes.append(subprocess.Popen(
            [str(py), "manage.py", "runserver", f"{HOST}:{DJANGO_PORT}", "--noreload"],
            cwd=BACKEND, start_new_session=not IS_WIN,
        ))
        if node:
            processes.append(subprocess.Popen(
                [node, "node_modules/vite/bin/vite.js", "--host", HOST, "--port", str(VITE_PORT), "--strictPort"],
                cwd=FRONTEND, start_new_session=not IS_WIN,
                env={**os.environ, "DJANGO_URL": f"http://{HOST}:{DJANGO_PORT}"},
            ))
        wait_until_ready(processes, target_port)
        processes.append(subprocess.Popen(
            [str(py), "manage.py", "scheduler", "--natcenter-only"],
            cwd=BACKEND, start_new_session=not IS_WIN,
        ))
        url = f"http://{HOST}:{target_port}/"
        print(f"LabCRM запущена. Откройте {url} в браузере. Для остановки нажмите Ctrl+C.")
        webbrowser.open(url)
        while True:
            time.sleep(1)
            check_running(processes)
    except KeyboardInterrupt:
        print("Останавливаем LabCRM…")
    except (OSError, RuntimeError, subprocess.CalledProcessError, ValueError) as exc:
        print(f"Не удалось запустить LabCRM. {exc}", file=sys.stderr)
        return 1
    finally:
        for proc in reversed(processes):
            stop_server(proc)
    return 0


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    if not IS_WIN:
        signal.signal(signal.SIGHUP, signal.default_int_handler)
    sys.exit(main())
