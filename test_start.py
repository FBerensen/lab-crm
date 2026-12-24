"""Проверки локального запуска без серверов, браузера и миграций."""
import io
import json
import signal
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, call, patch

import start


class LauncherTestCase(TestCase):
    def mocked(self, patcher):
        mock = patcher.start()
        self.addCleanup(patcher.stop)
        return mock


class FrontendSetupTests(LauncherTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.modules = self.root / "node_modules"
        deps = {"devDependencies": {"vite": "^8.0.0"}}
        lock = {"packages": {"": deps, "node_modules/vite": {"version": "8.0.0"}}}
        (self.root / "package.json").write_text(json.dumps(deps))
        (self.root / "package-lock.json").write_text(json.dumps(lock))
        self.mocked(patch.object(start, "FRONTEND", self.root))
        self.mocked(patch("start.shutil.which", side_effect=lambda command: command))
        self.mocked(patch("start.subprocess.check_output", return_value="24.18.0"))
        self.install = self.mocked(patch("start.subprocess.run"))

    def write_vite(self, root, version):
        vite = Path(root) / "node_modules" / "vite"
        (vite / "bin").mkdir(parents=True)
        (vite / "bin/vite.js").touch()
        (vite / "package.json").write_text(json.dumps({"version": version}))

    def test_existing_dependencies_are_reused(self):
        self.write_vite(self.root, "8.0.0")
        self.assertEqual(start.setup_frontend(), "node")
        self.install.assert_not_called()

    def test_upgrade_preserves_previous_directory(self):
        self.write_vite(self.root, "5.4.21")
        (self.modules / "local-file").touch()

        def install(command, *, cwd, **kwargs):
            self.assertEqual(command[1], "ci")
            self.assertNotEqual(cwd, self.root)
            self.write_vite(cwd, "8.0.0")

        self.install.side_effect = install
        start.setup_frontend()
        self.assertTrue(start.frontend_is_current(self.modules))
        self.assertEqual(len(list(self.root.glob(".npm-cache/previous-*/node_modules/local-file"))), 1)

    def test_failed_install_keeps_old_modules_in_place(self):
        self.write_vite(self.root, "5.4.21")
        self.install.side_effect = subprocess.CalledProcessError(1, ["npm", "ci"])
        with self.assertRaises(subprocess.CalledProcessError):
            start.setup_frontend()
        self.assertIn("5.4.21", (self.modules / "vite/package.json").read_text())


class LaunchTests(LauncherTestCase):
    def setUp(self):
        self.mocked(patch("start.check_port"))
        self.mocked(patch("start.setup_backend", return_value="python"))
        self.mocked(patch("start.setup_frontend", return_value="node"))
        self.browser = self.mocked(patch("start.webbrowser.open"))
        self.connection = self.mocked(patch("start.HTTPConnection"))
        self.backend = Mock(pid=321, args=["python"])
        self.frontend = Mock(pid=654, args=["node"])
        self.backend.poll.return_value = self.frontend.poll.return_value = None
        self.scheduler = Mock(pid=987, args=["python"])
        self.scheduler.poll.return_value = None
        self.spawn = self.mocked(patch("start.subprocess.Popen", side_effect=[self.backend, self.frontend, self.scheduler]))
        self.mocked(patch("start.IS_WIN", False))
        self.stop = self.mocked(patch("start.os.killpg", create=True))

    def test_opens_only_after_healthcheck_and_stops_servers_and_monthly_scheduler(self):
        response = io.BytesIO(b'{"status":"ok"}')
        response.status = 200
        self.connection.return_value.getresponse.return_value = response
        self.browser.side_effect = KeyboardInterrupt
        self.assertEqual(start.main(), 0)
        self.connection.assert_called_once_with("127.0.0.1", 5173, timeout=1)
        self.assertEqual(self.spawn.call_args.args[0][1:], ["manage.py", "scheduler", "--natcenter-only"])
        self.connection.return_value.request.assert_called_once_with("GET", "/healthz/")
        self.browser.assert_called_once_with("http://127.0.0.1:5173/")
        self.assertEqual(self.stop.call_args_list, [
            call(987, signal.SIGTERM), call(654, signal.SIGTERM), call(321, signal.SIGTERM)
        ])

    def test_timeout_does_not_open_browser(self):
        self.connection.return_value.getresponse.side_effect = ConnectionRefusedError
        with patch("start.time.monotonic", side_effect=[0, 1, 31]), patch("start.time.sleep"):
            self.assertEqual(start.main(), 1)
        self.browser.assert_not_called()
        self.assertEqual(self.stop.call_count, 2)

    def test_does_not_open_browser_when_vite_dies(self):
        self.frontend.poll.return_value = self.frontend.returncode = 1
        self.assertEqual(start.main(), 1)
        self.browser.assert_not_called()
        self.stop.assert_called_once_with(321, signal.SIGTERM)
