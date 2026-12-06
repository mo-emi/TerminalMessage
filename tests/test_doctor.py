"""Check that diagnostics explain the local connection state clearly."""

import io
import json
import subprocess
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from channel_lab import find_tailscale_executable, run_doctor


class DoctorTest(unittest.TestCase):
    def test_logged_out_tailscale_gets_actionable_guidance(self):
        output = io.StringIO()
        status = subprocess.CompletedProcess(
            args=["tailscale", "status", "--json"], returncode=0,
            stdout=json.dumps({"BackendState": "NeedsLogin"}), stderr="")
        with (patch("channel_lab.socket.create_connection",
                    side_effect=ConnectionRefusedError("refused")),
              patch("channel_lab.shutil.which", return_value="/usr/bin/tailscale"),
              patch("channel_lab.subprocess.run", return_value=status),
              redirect_stdout(output)):
            run_doctor(SimpleNamespace(host="127.0.0.1", port=9000))
        self.assertIn("Запустите сервер", output.getvalue())
        self.assertIn("NeedsLogin", output.getvalue())
        self.assertIn("sudo tailscale up", output.getvalue())
        self.assertNotIn("login.tailscale.com/a/", output.getvalue())

    def test_missing_tailscale_is_reported_without_failure(self):
        output = io.StringIO()
        with (patch("channel_lab.socket.create_connection",
                    side_effect=ConnectionRefusedError("refused")),
              patch("channel_lab.shutil.which", return_value=None),
              redirect_stdout(output)):
            run_doctor(SimpleNamespace(host="127.0.0.1", port=9000))
        self.assertIn("команда не найдена", output.getvalue())

    def test_windows_login_guidance_has_no_sudo(self):
        output = io.StringIO()
        status = subprocess.CompletedProcess(
            args=["tailscale", "status", "--json"], returncode=0,
            stdout=json.dumps({"BackendState": "NeedsLogin"}), stderr="")
        with (patch("channel_lab.sys.platform", "win32"),
              patch("channel_lab.socket.create_connection",
                    side_effect=ConnectionRefusedError("refused")),
              patch("channel_lab.shutil.which", return_value="tailscale.exe"),
              patch("channel_lab.subprocess.run", return_value=status),
              redirect_stdout(output)):
            run_doctor(SimpleNamespace(host="127.0.0.1", port=9000))
        self.assertIn("области уведомлений Windows", output.getvalue())
        self.assertNotIn("sudo", output.getvalue())

    def test_windows_finds_installed_executable_outside_path(self):
        with (patch("channel_lab.sys.platform", "win32"),
              patch("channel_lab.shutil.which", return_value=None),
              patch.dict("channel_lab.os.environ", {"ProgramFiles": "C:/Program Files"}),
              patch("channel_lab.Path.is_file", return_value=True)):
            self.assertEqual(find_tailscale_executable(),
                             "C:/Program Files/Tailscale/tailscale.exe")


if __name__ == "__main__":
    unittest.main()
