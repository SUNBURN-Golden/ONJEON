import contextlib
import errno
import io
import runpy
import socket
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch


script = Path(__file__).resolve().parents[1] / "scripts/check-storage-ports.py"
check_ports = runpy.run_path(str(script))["check_ports"]


class StoragePortEvidence(unittest.TestCase):
    own = "192.0.2.1"
    peer = "192.0.2.2"

    def probe(self, outcomes):
        with patch("socket.create_connection", side_effect=outcomes) as connect:
            with contextlib.redirect_stdout(io.StringIO()):
                check_ports("public", self.own, self.peer)
        return [call.args[0] for call in connect.call_args_list]

    def test_each_blocked_peer_requires_a_live_control_on_the_same_port(self):
        expected = [(ip, port) for port in (8333, 9333, 8080, 8888) for ip in (self.own, self.peer)]
        for error in (socket.timeout(), OSError(errno.ENETUNREACH, "network unreachable"),
                      OSError(errno.EHOSTUNREACH, "host unreachable")):
            with self.subTest(error=error):
                self.assertEqual(self.probe([MagicMock(), error] * 4), expected)

    def test_live_peer_dead_control_and_unexpected_socket_failure_fail(self):
        for outcomes, error in (([MagicMock(), MagicMock()], RuntimeError),
                                ([socket.timeout()], socket.timeout),
                                ([MagicMock(), PermissionError()], PermissionError),
                                ([MagicMock(), ConnectionRefusedError()], ConnectionRefusedError)):
            with self.subTest(error=error), self.assertRaises(error):
                self.probe(outcomes)

    def test_requires_distinct_literal_ips(self):
        for peer in ("", "opposite", self.own):
            with self.subTest(peer=peer), self.assertRaises(ValueError):
                check_ports("public", self.own, peer)
