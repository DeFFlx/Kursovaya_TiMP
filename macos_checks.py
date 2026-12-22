"""Launcher regression checks, separate from the 30 application tests."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch, call

import macos as mac


class LauncherChecks(unittest.TestCase):
    def test_https_probe(self):
        from app import create_app
        from werkzeug.serving import make_server
        # A real login form, ephemeral loopback port and certificate. No sign-in.
        with make_server("127.0.0.1", 0, create_app(), ssl_context="adhoc") as server:
            server.timeout = 4
            thread = threading.Thread(target=server.handle_request)
            thread.start()
            try:
                self.assertTrue(mac.ready(server.server_port))
            finally:
                thread.join()

    def test_offline_start(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(mac, "STOP", Path(tmp) / "stop"), \
                patch.object(mac, "run", return_value="127.0.0.1:55432") as run, \
                patch.object(mac, "config"), patch.object(mac, "docker"), \
                patch.object(mac, "active", return_value=True), \
                patch.object(mac, "launch") as launch, patch.object(mac, "ready", return_value=True):
            mac.dispatch(mac.options(["start"]))
        self.assertEqual(launch.call_args_list, [call("worker"), call("web")])
        self.assertEqual(run.call_args_list, [
            call(*mac.COMPOSE, "up", "-d", "--pull", "never", "--wait", "--wait-timeout", "120", "db"),
            call(*mac.COMPOSE, "port", "db", "5432", output=True),
            call("docker", "image", "inspect", "--format", "{{.Id}}", mac.JUDGE),
            call(sys.executable, "-m", "flask", "--app", "app", "db", "current")])

    def test_setup_sequence(self):
        with patch.object(mac, "active", return_value=False), patch.object(mac, "prepare") as prep, \
                patch.object(mac, "run") as run:
            mac.dispatch(mac.options(["setup", "--demo", "--extras"]))
        prep.assert_called_once_with(True)
        self.assertEqual(run.call_args_list, [
            call("docker", "build", "-t", mac.JUDGE, "."),
            *[call(sys.executable, "-m", "flask", "--app", "app", *args)
              for args in [("db", "upgrade"), ("init-db",), ("db", "check"),
                           ("seed-demo",), ("populate",)]]])

    def test_assets_reject_changes_offline(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(mac, "ROOT", Path(tmp)), \
                patch.object(mac, "run") as run:
            vendor = Path(tmp) / "app/static/vendor"
            vendor.mkdir(parents=True)
            (vendor / "chart.umd.js").write_bytes(b"corrupt")
            with self.assertRaises(RuntimeError):
                mac.assets()
            run.assert_not_called()

    def test_binding_guard(self):
        with patch.object(mac, "run", return_value="0.0.0.0:55432"):
            self.assertRaises(RuntimeError, mac.database)

    def test_missing_env_with_volume(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(mac, "ROOT", Path(tmp)), \
                patch.object(mac, "docker"), patch.object(mac, "run", return_value=mac.VOLUME) as run:
            self.assertRaises(RuntimeError, mac.prepare, False)
            self.assertEqual(run.call_count, 1)

    def test_reset_refused(self):
        with patch.object(sys.stdin, "isatty", return_value=True), patch.object(mac, "run") as run, \
                patch.object(mac, "docker") as docker, patch.object(mac, "stop") as stop:
            with patch("builtins.input", return_value="no"):
                mac.reset()
                docker.assert_not_called()
            with patch("builtins.input", return_value="RESET LAB52"):
                run.return_value = json.dumps({"com.docker.compose.project": "other"})
                self.assertRaises(RuntimeError, mac.reset)
                self.assertEqual(run.call_count, 1)
            stop.assert_not_called()

    def test_stop_timeout_preserves_db(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(mac, "STOP", Path(tmp) / "stop"), \
                patch.object(mac, "active", return_value=True), \
                patch.object(mac.time, "monotonic", side_effect=[0, 151]), \
                patch.object(mac, "docker") as docker:
            self.assertRaises(RuntimeError, mac.stop)
            self.assertTrue(mac.STOP.exists())
            docker.assert_not_called()

    def test_offline_newman_can_load_without_reports(self):
        # If optional tools are absent, other tests and basic start still work.
        if not (mac.RUN / "newman/node_modules/newman/package.json").is_file():
            self.skipTest("Optional Newman not installed")
        report = mac.LOGS / "postman.json"
        old = report.read_bytes() if report.is_file() else None
        subprocess.run([sys.executable, "postman_check.py", "--prepare-only", "--offline"], check=True)
        self.assertEqual(old, report.read_bytes() if report.is_file() else None)

    @unittest.skipUnless(os.name == "posix", "requires POSIX descriptor passing")
    def test_child_lock(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(mac, "RUN", Path(tmp)):
            with (mac.RUN / "probe.lock").open("a") as handle:
                self.assertTrue(mac.lock(handle))
                proc = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE,
                                        pass_fds=(handle.fileno(),), start_new_session=True)
            try:
                self.assertTrue(mac.active("probe"))
            finally:
                proc.communicate(b"\n", timeout=10)
            self.assertFalse(mac.active("probe"))

    @unittest.skipUnless(os.name == "posix", "requires /bin/sh")
    def test_shell_syntax(self):
        for file in mac.ROOT.glob("*.sh"):
            subprocess.run(["/bin/sh", "-n", str(file)], check=True)


if __name__ == "__main__":
    unittest.main(verbosity=2, buffer=True)
