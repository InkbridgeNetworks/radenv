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
Tests for CrashMonitor, and for how Test.run() reports a failure that the
monitor records.
"""

import asyncio
import json
import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from radenv import ExitCodes
from radenv.crash_monitor import CrashMonitor, describe_exit
from radenv.custom_test import Test
from unit_tests.fakes import FakeMonitor

REAL_EXEC = asyncio.create_subprocess_exec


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


async def exec_locally(*args, **kwargs) -> asyncio.subprocess.Process:
    """
    Run "docker exec <container> <command...>" as "<command...>" on this
    host, so that a test gets a real exit code without Docker.
    """
    if args[:2] == ("docker", "exec"):
        args = args[3:]
    return await REAL_EXEC(*args, **kwargs)


def event(action: str, name: str, exit_code: int | None = None) -> bytes:
    """
    Build one line of "docker events --format '{{json .}}'" output.
    """
    attributes = {"name": name}
    if exit_code is not None:
        attributes["exitCode"] = str(exit_code)
    return (json.dumps(
        {"Action": action, "Actor": {"Attributes": attributes}}
    ) + "\n").encode()


class DescribeExitTest(unittest.TestCase):
    """
    describe_exit() names the signal behind an exit code above 128.
    """

    def test_signal(self) -> None:
        self.assertEqual(describe_exit(139), "code 139 (SIGSEGV)")

    def test_killed_process(self) -> None:
        self.assertEqual(describe_exit(-11), "signal SIGSEGV")

    def test_plain_code(self) -> None:
        self.assertEqual(describe_exit(3), "code 3")


class MonitorTest(unittest.IsolatedAsyncioTestCase):
    """
    CrashMonitor records the first failure of a container or background
    command, and ignores exits with code 0 and exits after stop().
    """

    async def asyncSetUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log_dir = Path(tmp.name)

        self.monitor = CrashMonitor("unit", asyncio.get_running_loop(),
                                    logging.getLogger("unit"), self.log_dir)

    async def read_events(self, *lines: bytes, watching: bool = True) -> None:
        """
        Feed docker events lines to the monitor, and wait until the monitor
        has read every line.
        """
        stream = asyncio.StreamReader()
        for line in lines:
            stream.feed_data(line)
        stream.feed_eof()

        self.monitor.watching = watching
        self.monitor.events_process = mock.Mock(stdout=stream)
        await self.monitor._CrashMonitor__read_events()

    async def test_clean_exit_is_not_failure(self) -> None:
        await self.read_events(event("start", "unit-consumer-1"),
                               event("die", "unit-consumer-1", 0))
        self.assertFalse(self.monitor.failed.done())

    async def test_container_exit_code(self) -> None:
        await self.read_events(event("start", "unit-freeradius-1"),
                               event("die", "unit-freeradius-1", 139))
        self.assertEqual(
            self.monitor.failed.result(),
            "Container unit-freeradius-1 exited with code 139 (SIGSEGV)")

    async def test_restart_after_clean_exit(self) -> None:
        await self.read_events(event("start", "unit-proxy-1"),
                               event("die", "unit-proxy-1", 0),
                               event("start", "unit-proxy-1"))
        self.assertEqual(self.monitor.failed.result(),
                         "Container unit-proxy-1 restarted")

    async def test_first_failure_is_kept(self) -> None:
        await self.read_events(event("start", "unit-proxy-1"),
                               event("die", "unit-proxy-1", 3),
                               event("start", "unit-proxy-1"))
        self.assertEqual(self.monitor.failed.result(),
                         "Container unit-proxy-1 exited with code 3")

    async def test_exit_after_stop_is_not_failure(self) -> None:
        # Cleanup stops a container with SIGKILL after stop() returns.
        await self.read_events(event("start", "unit-freeradius-1"),
                               event("die", "unit-freeradius-1", 137),
                               watching=False)
        self.assertFalse(self.monitor.failed.done())

    async def test_wait_healthy(self) -> None:
        wait = asyncio.create_task(self.monitor.wait_healthy(
            {"unit-homeserver-1", "unit-proxy-1"}))
        await self.read_events(event("health_status: healthy", "unit-homeserver-1"))
        self.assertFalse(wait.done())
        await self.read_events(event("health_status: healthy", "unit-proxy-1"))
        await asyncio.wait_for(wait, 1)

    async def test_wait_healthy_exited(self) -> None:
        await self.read_events(event("start", "unit-loadgen-1"),
                               event("die", "unit-loadgen-1", 0))
        await asyncio.wait_for(
            self.monitor.wait_healthy({"unit-loadgen-1"}), 1)

    async def test_wait_healthy_failure(self) -> None:
        wait = asyncio.create_task(
            self.monitor.wait_healthy({"unit-freeradius-1"}))
        await self.read_events(event("start", "unit-freeradius-1"),
                               event("die", "unit-mariadb-1", 1))
        await asyncio.wait_for(wait, 1)
        self.assertNotIn("unit-freeradius-1", self.monitor.healthy)

    async def run_command(self, command: str) -> None:
        """
        Run a background command from an executor thread, as an action
        does, and wait for the command to exit.
        """
        self.monitor.watching = True
        with mock.patch("asyncio.create_subprocess_exec", exec_locally):
            await asyncio.get_running_loop().run_in_executor(
                None, self.monitor.run_detached, "unit-freeradius-1", command)
        await asyncio.gather(*self.monitor.command_tasks)

    async def test_command_exit_zero(self) -> None:
        await self.run_command("echo started; exit 0")
        self.assertFalse(self.monitor.failed.done())
        log = Path(self.log_dir, "unit-freeradius-1.commands.log")
        self.assertEqual(log.read_text(), "started\n")

    async def test_command_crash(self) -> None:
        await self.run_command("# start the server\nkill -SEGV $$")
        self.assertEqual(
            self.monitor.failed.result(),
            "Background command in unit-freeradius-1 exited with "
            "signal SIGSEGV: kill -SEGV $$")

    async def test_stop_ends_running_command(self) -> None:
        self.monitor.watching = True
        with mock.patch("asyncio.create_subprocess_exec", exec_locally):
            await asyncio.get_running_loop().run_in_executor(
                None, self.monitor.run_detached, "unit-freeradius-1",
                "exec tail -f /dev/null")
        await self.monitor.stop()
        self.assertFalse(self.monitor.failed.done())


async def forever(self) -> int:
    """
    A stand-in for Test.__run() whose states never finish.
    """
    await asyncio.Event().wait()


class RunOutcomeTest(unittest.IsolatedAsyncioTestCase):
    """
    Test.run() stops the states when the monitor records a failure.
    """

    async def asyncSetUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)

        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)

        loop = asyncio.get_running_loop()
        self.monitor = FakeMonitor(loop)
        self.test = Test(
            name="unit",
            states=[],
            compose_file=Path(tmp.name, "compose.yml"),
            timeout=0.2,
            listener_dest=Path(tmp.name, "unit.sock"),
            detail_level=0,
            loop=loop,
            monitor=self.monitor,
        )
        self.test.client = mock.Mock()
        self.test.client.compose.ps.return_value = []
        self.test.client.compose.config.return_value.services = {}
        # Run "true up --detach" in place of "docker compose up --detach".
        self.test.client.client_config.docker_compose_cmd = ["true"]

        async def start() -> None:
            self.test.listener.ready_future.set_result(True)
            await asyncio.Event().wait()

        self.test.listener.start = start

        states = mock.patch.object(Test, "_Test__run", forever)
        states.start()
        self.addCleanup(states.stop)

    async def run_test(self) -> ExitCodes:
        """
        Run the test, failing if the run does not finish within a second.
        """
        return await asyncio.wait_for(self.test.run(log_containers=False), 1)

    async def test_failure_stops_states(self) -> None:
        self.test.timeout = 30
        self.monitor.failed.set_result("Container unit-freeradius-1 restarted")
        self.assertEqual(await self.run_test(), ExitCodes.VALIDATION_FAILURE)

    async def test_failed_action_stops_only_this_test(self) -> None:
        async def failing_action(_test: Test) -> int:
            raise ValueError("Could not apply 100% packet loss")

        self.test.timeout = 30
        with mock.patch.object(Test, "_Test__run", failing_action):
            self.assertEqual(await self.run_test(),
                             ExitCodes.GENERAL_EXCEPTION)


if __name__ == "__main__":
    unittest.main()
