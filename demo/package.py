"""Сборка переносимой демоверсии после npm run build. Нужен чистый каталог назначения."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
# Windows embeddable package (64-bit), https://www.python.org/downloads/release/python-31317/
URL = "https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-amd64.zip"
SHA256 = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"


def runtime(directory, archive):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise RuntimeError("Контрольная сумма Python не совпала с указанной на python.org.")
    with ZipFile(archive) as source:
        source.extractall(directory)
    (directory / "python313._pth").write_text("python313.zip\n.\npackages\n", encoding="ascii")
    with tempfile.TemporaryDirectory() as packages:
        subprocess.run([
            sys.executable, "-m", "pip", "install", "--target", packages,
            "--only-binary=:all:", "--no-compile", "--require-hashes",
            "--platform", "win_amd64", "--python-version", "3.13", "--implementation", "cp",
            "--abi", "cp313", "-r", str(ROOT / "demo/requirements.txt"),
        ], check=True)
        if not (Path(packages) / "PIL/_imaging.cp313-win_amd64.pyd").is_file():
            raise RuntimeError("В сборке отсутствует Pillow для Python 3.13 под Windows x64.")
        # Утилиты pip содержат абсолютные пути машины сборки и в демоверсии не нужны.
        shutil.copytree(packages, directory / "packages", ignore=shutil.ignore_patterns("bin", "Scripts"))


def bundle(destination, archive):
    if not (ROOT / "frontend/dist/index.html").is_file():
        raise RuntimeError("Сначала соберите интерфейс командой npm run build в frontend.")
    destination.mkdir(parents=True, exist_ok=False)
    runtime(destination / "runtime", archive)
    # Берём только код и ресурсы из индекса Git. Локальные данные остаются на месте.
    names = subprocess.check_output(["git", "ls-files", "-z", "--", "backend"], cwd=ROOT)
    for name in names.decode("utf-8").split("\0"):
        path = Path(name)
        if path.suffix not in {".py", ".html", ".css", ".js", ".jpg"}:
            continue
        if "tests" in path.parts or path.name.startswith("test_") or "media" in path.parts:
            continue
        target = destination / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, target)
    shutil.copytree(ROOT / "frontend/dist", destination / "frontend/dist")
    (destination / "demo").mkdir()
    shutil.copyfile(ROOT / "demo/launch.py", destination / "demo/launch.py")
    for filename, target in [
        ("Demo.bat", "Demo.bat"), ("Demo-WiFi.bat", "Demo-WiFi.bat"), ("demo/README.txt", "README.txt"),
    ]:
        text = (ROOT / filename).read_text(encoding="utf-8")
        (destination / target).write_bytes(text.replace("\n", "\r\n").encode("utf-8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "build/windows-demo")
    parser.add_argument("--python-zip", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        archive = args.python_zip
        if not archive:
            archive = Path(folder) / "python.zip"
            with urlopen(URL, timeout=60) as response, archive.open("wb") as file:
                shutil.copyfileobj(response, file)
        bundle(args.out, archive)
