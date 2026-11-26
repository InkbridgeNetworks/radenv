"""Copyright (C) 2026 Network RADIUS SAS (legal@networkradius.com)

This software may not be redistributed in any form without the prior
written consent of Network RADIUS.

THIS SOFTWARE IS PROVIDED BY THE AUTHOR AND CONTRIBUTORS ``AS IS'' AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
ARE DISCLAIMED.  IN NO EVENT SHALL THE AUTHOR OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS
OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION)
HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY
OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF
SUCH DAMAGE."""

"""
Tests for the disconnect and reconnect network events.
"""

import logging
import unittest
from types import SimpleNamespace
from unittest import mock

from python_on_whales.exceptions import DockerException

from radenv.events import NetworkEvents
from radenv.states.state_tools import parse_test_configs


def endpoint(aliases: list[str], address: str | None = None) -> SimpleNamespace:
    """
    Build the network settings that docker inspect reports for a container.
    """
    ipam = SimpleNamespace(ipv4_address=address) if address else None
    return SimpleNamespace(aliases=aliases, ipam_config=ipam)


class NetworkEventsTest(unittest.TestCase):
    """
    disconnect and reconnect act on the host container, and reconnect
    restores the aliases and fixed address of the container.
    """

    def setUp(self) -> None:
        patcher = mock.patch.object(NetworkEvents, "docker")
        self.docker = patcher.start()
        self.addCleanup(patcher.stop)
        self.docker.network.exists.return_value = True
        self.docker.client_config.docker_cmd = ["docker"]

        patcher = mock.patch.object(NetworkEvents, "run")
        self.run = patcher.start()
        self.addCleanup(patcher.stop)

        NetworkEvents._endpoints.clear()
        self.logger = logging.getLogger("unit")

    def connected(self, settings: SimpleNamespace) -> None:
        """
        Report the container as connected to t_default with settings.
        """
        self.docker.container.inspect.return_value.network_settings.networks = {
            "t_default": settings}

    def action(self, event: str):
        """
        Build the action for an event on host "box", as a test file would.
        """
        config = {"states": [{
            "name": "s",
            "host": {"box": {"actions": [{event: {"network": "default"}}]}},
            "verify": {"timeout": 1, "timeout_mode": "window"},
        }]}
        _, _, _, states = parse_test_configs(config, "t", self.logger)
        return states[0]["actions"][0]

    def test_actions_run_on_the_host_container(self) -> None:
        self.connected(endpoint(["t-box-1", "box"]))
        self.action("disconnect")(self.logger)
        self.docker.network.disconnect.assert_called_once_with(
            "t_default", "t-box-1")

    def test_reconnect_restores_aliases_and_address(self) -> None:
        self.connected(endpoint(["t-box-1", "box", "radius"], "10.0.0.5"))
        self.action("disconnect")(self.logger)
        self.action("reconnect")(self.logger)
        self.run.assert_called_once_with(
            ["docker", "network", "connect", "--alias", "box",
             "--alias", "radius", "--ip", "10.0.0.5", "t_default", "t-box-1"])

    def test_network_outside_the_project(self) -> None:
        self.docker.network.exists.return_value = False
        self.assertEqual(NetworkEvents.project_network("shared", "t"),
                         "shared")

    def test_disconnect_from_unconnected_network(self) -> None:
        self.docker.container.inspect.return_value.network_settings.networks = {}
        with self.assertRaisesRegex(ValueError, "not connected to network"):
            self.action("disconnect")(self.logger)


    def test_packet_loss(self) -> None:
        NetworkEvents.packet_loss("t-box-1", "eth0", 100, self.logger)
        self.docker.execute.assert_called_once_with(
            "t-box-1", ["tc", "qdisc", "replace", "dev", "eth0", "root",
                        "netem", "loss", "100%"])

    def test_packet_loss_failure(self) -> None:
        self.docker.execute.side_effect = DockerException(
            ["docker", "exec"], 1, b"", b'Cannot find device "eth9"\n')
        with self.assertRaisesRegex(
                ValueError, 'packet loss on t-box-1 \\(eth9\\): Cannot find device "eth9"'):
            NetworkEvents.packet_loss("t-box-1", "eth9", 100, self.logger)


if __name__ == "__main__":
    unittest.main()
