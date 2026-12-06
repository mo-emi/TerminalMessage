"""The Funnel helper must fail closed and never publish an open chat."""

import io
import json
import subprocess
import unittest
from contextlib import redirect_stdout
from unittest.mock import MagicMock, patch

from channel_lab import run_funnel


class FunnelTest(unittest.TestCase):
    def setUp(self):
        self.status = subprocess.CompletedProcess(
            ["tailscale", "status", "--json"], 0,
            json.dumps({"BackendState": "Running", "Self": {
                "DNSName": "dada.example.ts.net."}}), "")
        self.connection = MagicMock()
        self.connection.__enter__.return_value = self.connection

    def test_running_private_chat_starts_tls_terminated_funnel(self):
        with (patch("channel_lab.shutil.which", side_effect=lambda name: f"/usr/bin/{name}"),
              patch("channel_lab.socket.create_connection", return_value=self.connection),
              patch("channel_lab.send_frame"),
              patch("channel_lab.recv_frame", return_value={
                  "type": "health", "service": "channel-lab", "invite_required": True}),
              patch("channel_lab.subprocess.run", side_effect=[
                  self.status, subprocess.CompletedProcess([], 0)]) as run,
              redirect_stdout(io.StringIO()) as output):
            run_funnel(9000)
        self.assertEqual(run.call_args_list[1].args[0], [
            "/usr/bin/sudo", "/usr/bin/tailscale", "funnel",
            "--tls-terminated-tcp=443", "tcp://127.0.0.1:9000"])
        self.assertIn("dada.example.ts.net --port 443 --tls --invite", output.getvalue())

    def test_windows_starts_funnel_without_sudo(self):
        tailscale = "C:/Program Files/Tailscale/tailscale.exe"
        with (patch("channel_lab.sys.platform", "win32"),
              patch("channel_lab.shutil.which", return_value=tailscale) as which,
              patch("channel_lab.socket.create_connection", return_value=self.connection),
              patch("channel_lab.send_frame"),
              patch("channel_lab.recv_frame", return_value={
                  "type": "health", "service": "channel-lab", "invite_required": True}),
              patch("channel_lab.subprocess.run", side_effect=[
                  self.status, subprocess.CompletedProcess([], 0)]) as run,
              redirect_stdout(io.StringIO())):
            run_funnel(9000)
        which.assert_called_once_with("tailscale")
        self.assertEqual(run.call_args_list[1].args[0], [
            tailscale, "funnel", "--tls-terminated-tcp=443",
            "tcp://127.0.0.1:9000"])

    def test_open_chat_is_not_published(self):
        with (patch("channel_lab.shutil.which", return_value="/usr/bin/tailscale"),
              patch("channel_lab.socket.create_connection", return_value=self.connection),
              patch("channel_lab.send_frame"),
              patch("channel_lab.recv_frame", return_value={
                  "type": "health", "service": "channel-lab", "invite_required": False}),
              patch("channel_lab.subprocess.run", return_value=self.status) as run):
            with self.assertRaisesRegex(ValueError, "код приглашения"):
                run_funnel(9000)
        self.assertEqual(run.call_count, 1)

    def test_logged_out_device_is_not_published(self):
        logged_out = subprocess.CompletedProcess(
            [], 0, json.dumps({"BackendState": "NeedsLogin"}), "")
        with (patch("channel_lab.shutil.which", return_value="/usr/bin/tailscale"),
              patch("channel_lab.socket.create_connection") as connect,
              patch("channel_lab.subprocess.run", return_value=logged_out) as run):
            with self.assertRaisesRegex(ValueError, "ещё не подключён"):
                run_funnel(9000)
        connect.assert_not_called()
        self.assertEqual(run.call_count, 1)


if __name__ == "__main__":
    unittest.main()
