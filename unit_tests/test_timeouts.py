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
Tests for how Test.run() reports a setup timeout and a test timeout.
"""

import asyncio
import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from radenv import ExitCodes
from radenv.custom_test import Test
from unit_tests.fakes import FakeMonitor


def setUpModule() -> None:
    """
    Silence the framework loggers, which write to stdout and stderr.
    """
    logging.disable(logging.CRITICAL)


def tearDownModule() -> None:
    """
    Re-enable the framework loggers.
    """
    logging.disable(logging.NOTSET)


async def forever(self) -> int:
    """
    A stand-in for Test.__run() whose states never finish.
    """
    await asyncio.Event().wait()


class TimeoutTest(unittest.IsolatedAsyncioTestCase):
    """
    Test.run() reports a setup timeout and a test timeout as TIMEOUT.
    """

    async def asyncSetUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)

        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)

        loop = asyncio.get_running_loop()
        self.test = Test(
            name="unit",
            states=[],
            compose_file=Path(tmp.name, "compose.yml"),
            timeout=0.2,
            listener_dest=Path(tmp.name, "unit.sock"),
            log_dir=Path(tmp.name),
            detail_level=0,
            loop=loop,
            monitor=FakeMonitor(loop),
        )
        self.test.client = mock.Mock()
        self.test.client.compose.ps.return_value = []
        self.test.client.compose.config.return_value.services = {}
        # Run "true up --detach" in place of "docker compose up --detach".
        self.test.client.client_config.docker_compose_cmd = ["true"]

        states = mock.patch.object(Test, "_Test__run", forever)
        states.start()
        self.addCleanup(states.stop)

    async def run_test(self) -> ExitCodes:
        """
        Run the test, failing if the run does not finish within a second.
        """
        return await asyncio.wait_for(self.test.run(log_containers=False), 1)

    async def test_test_timeout(self) -> None:
        async def start() -> None:
            self.test.listener.ready_future.set_result(True)
            await asyncio.Event().wait()

        self.test.listener.start = start
        self.assertEqual(await self.run_test(), ExitCodes.TIMEOUT)

    async def test_setup_timeout(self) -> None:
        async def start() -> None:
            await asyncio.Event().wait()

        self.test.listener.start = start
        self.test.setup_timeout = 0.1
        self.assertEqual(await self.run_test(), ExitCodes.TIMEOUT)

    async def test_setup_timeout_kills_compose_up(self) -> None:
        async def start() -> None:
            self.test.listener.ready_future.set_result(True)
            await asyncio.Event().wait()

        self.test.listener.start = start
        self.test.setup_timeout = 0.2
        # A "docker compose up" that never returns.
        self.test.client.client_config.docker_compose_cmd = [
            "bash", "-c", "exec tail -f /dev/null"]
        self.assertEqual(await self.run_test(), ExitCodes.TIMEOUT)


if __name__ == "__main__":
    unittest.main()
