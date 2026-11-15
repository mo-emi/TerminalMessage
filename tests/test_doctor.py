"""Check that diagnostics explain the local connection state clearly."""

import io
import json
import subprocess
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from channel_lab import run_doctor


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


if __name__ == "__main__":
    unittest.main()
