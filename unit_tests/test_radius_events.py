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
Tests for the access_request event.
"""

import logging
import unittest
from types import SimpleNamespace
from unittest import mock

from python_on_whales.exceptions import DockerException

from radenv.events import RADIUSEvents


def networks(**addresses: str) -> SimpleNamespace:
    """
    Build the docker inspect result of a container on the given networks.
    """
    return SimpleNamespace(network_settings=SimpleNamespace(networks={
        name: SimpleNamespace(ip_address=ip) for name, ip in addresses.items()
    }))


class AccessRequestTest(unittest.TestCase):
    """
    access_request sends to the address of the target, so that a long
    container name does not have to resolve.
    """

    def setUp(self) -> None:
        patcher = mock.patch.object(RADIUSEvents, "docker")
        self.docker = patcher.start()
        self.addCleanup(patcher.stop)

    def command(self, source: SimpleNamespace, target: SimpleNamespace) -> str:
        """
        Run access_request, and return the command it ran in the source.
        """
        self.docker.container.inspect.side_effect = [source, target]
        RADIUSEvents.access_request("t-client-1", "t-freeradius-1",
                                    "testing123", "user", "pass",
                                    logging.getLogger("unit"))
        return self.docker.execute.call_args.args[1][2]

    def test_shared_network(self) -> None:
        command = self.command(networks(t_default="172.20.0.2"),
                               networks(t_other="10.0.0.5",
                                        t_default="172.20.0.4"))
        self.assertIn("radtest user pass 172.20.0.4 0 testing123", command)

    def test_no_shared_network(self) -> None:
        command = self.command(networks(t_default="172.20.0.2"),
                               networks(t_other="10.0.0.5"))
        self.assertIn("radtest user pass t-freeradius-1 0 testing123", command)


class ReportReplyTest(unittest.TestCase):
    """
    report_reply reports the type of the radtest reply, or "none".
    """

    def setUp(self) -> None:
        patcher = mock.patch.object(RADIUSEvents, "docker")
        self.docker = patcher.start()
        self.addCleanup(patcher.stop)
        self.reports: list[tuple[str, str]] = []

    def reply(self, output: str) -> list[tuple[str, str]]:
        """
        Run report_reply on radtest output, and return what it reported.
        """
        self.docker.execute.return_value = output
        RADIUSEvents.report_reply("t-client-1", "radtest", lambda t, v:
                                  self.reports.append((t, v)),
                                  logging.getLogger("unit"))
        return self.reports

    def test_accept(self) -> None:
        output = ("Sent Access-Request Id 87 from 0.0.0.0:52912 to "
                  "172.20.0.4:1812 length 77\n\tUser-Name = \"u\"\n"
                  "Received Access-Accept Id 87 from 172.20.0.4:1812 to "
                  "172.20.0.2:52912 length 20\n")
        self.assertEqual(self.reply(output),
                         [("access_request_reply", "Access-Accept")])

    def test_no_reply(self) -> None:
        output = ("Sent Access-Request Id 87 from 0.0.0.0:52912 to "
                  "172.20.0.4:1812 length 77\n"
                  "(0) No reply from server for ID 87 socket 3\n")
        self.assertEqual(self.reply(output), [("access_request_reply", "none")])

    def test_container_stopped(self) -> None:
        self.docker.execute.side_effect = DockerException(["docker"], 1)
        RADIUSEvents.report_reply("t-client-1", "radtest",
                                  lambda t, v: self.reports.append((t, v)),
                                  logging.getLogger("unit"))
        self.assertEqual(self.reports, [])
