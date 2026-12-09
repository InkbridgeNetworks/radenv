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
Tests for how Test.run() reports a listener that fails to start, and an
error during cleanup.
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


class SetupFailureTest(unittest.IsolatedAsyncioTestCase):
    """
    Test.run() raises the error that stopped the test, and does not wait
    for a listener that failed to start.
    """

    async def asyncSetUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)

        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)

        self.test = Test(
            name="unit",
            states=[],
            compose_file=Path(tmp.name, "compose.yml"),
            timeout=5,
            listener_dest=Path(tmp.name, "unit.sock"),
            log_dir=Path(tmp.name),
            detail_level=0,
            loop=asyncio.get_running_loop(),
            monitor=FakeMonitor(asyncio.get_running_loop()),
        )

        # Replace Docker with a client whose cleanup fails, as cleanup
        # does when setup failed for a reason that also affects cleanup.
        self.test.client = mock.Mock()
        self.test.client.compose.down.side_effect = RuntimeError("cleanup")
        self.test.client.compose.ps.return_value = []

    async def run_test(self) -> None:
        """
        Run the test, failing if the run does not finish within a second.
        """
        await asyncio.wait_for(self.test.run(log_containers=False), 1)

    async def test_listener_stops_without_ready(self) -> None:
        async def start() -> None:
            return

        self.test.listener.start = start
        with self.assertRaisesRegex(RuntimeError, "stopped before it was ready"):
            await self.run_test()

    async def test_error_is_written_to_the_tap_file(self) -> None:
        async def start() -> None:
            return

        self.test.listener.start = start
        with self.assertRaises(RuntimeError):
            await self.run_test()
        self.assertTrue(Path(self.test.log_dir, "unit.tap").exists())
        self.assertIn("the test stopped: Listener on", self.test.stop_reason)
        self.assertEqual(self.test.exit_code, ExitCodes.GENERAL_EXCEPTION)

    async def test_listener_raises(self) -> None:
        error = OSError("bind failed")

        async def start() -> None:
            raise error

        self.test.listener.start = start
        with self.assertRaises(RuntimeError) as caught:
            await self.run_test()
        self.assertIs(caught.exception.__cause__, error)

    async def test_listener_stores_error(self) -> None:
        listener = self.test.listener

        async def start() -> None:
            listener.ready_future.set_exception(PermissionError("denied"))

        listener.start = start
        with self.assertRaisesRegex(PermissionError, "denied"):
            await self.run_test()

    async def test_cleanup_error_on_success_is_raised(self) -> None:
        async def start() -> None:
            self.test.listener.ready_future.set_result(True)
            await asyncio.Event().wait()

        self.test.listener.start = start
        self.test.client.compose.config.return_value.services = {}
        # Run "true up --detach" in place of "docker compose up --detach".
        self.test.client.client_config.docker_compose_cmd = ["true"]
        with self.assertRaisesRegex(RuntimeError, "cleanup"):
            await self.run_test()


if __name__ == "__main__":
    unittest.main()
