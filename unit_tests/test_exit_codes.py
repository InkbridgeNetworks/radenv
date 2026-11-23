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
Tests for how the framework combines the exit codes of tests and runs.
"""

import asyncio
import logging
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src import ExitCodes
from src import multi_server_test


def setUpModule() -> None:
    """
    Silence the framework logger, which writes to stdout and stderr.
    """
    logging.getLogger("radenv").disabled = True


def tearDownModule() -> None:
    """
    Re-enable the framework logger.
    """
    logging.getLogger("radenv").disabled = False


class FakeTest:
    """
    A stand-in for Test.  run() returns the exit code or raises the
    exception that the constructor received.
    """

    def __init__(self, outcome: ExitCodes | Exception) -> None:
        self.outcome = outcome

    async def run(self, log_containers: bool = True) -> ExitCodes:
        """
        Return or raise the outcome given to the constructor.
        """
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class WorstTest(unittest.TestCase):
    """
    ExitCodes.worst() returns the highest code.
    """

    def test_empty_is_success(self) -> None:
        self.assertIs(ExitCodes.worst([]), ExitCodes.SUCCESS)

    def test_order(self) -> None:
        cases = [
            ([ExitCodes.SUCCESS], ExitCodes.SUCCESS),
            ([ExitCodes.SUCCESS, ExitCodes.VALIDATION_FAILURE],
             ExitCodes.VALIDATION_FAILURE),
            ([ExitCodes.VALIDATION_FAILURE, ExitCodes.TIMEOUT],
             ExitCodes.TIMEOUT),
            ([ExitCodes.TIMEOUT, ExitCodes.GENERAL_EXCEPTION,
              ExitCodes.SUCCESS], ExitCodes.GENERAL_EXCEPTION),
        ]
        for codes, expected in cases:
            with self.subTest(codes=codes):
                self.assertIs(ExitCodes.worst(codes), expected)

    def test_plain_int_becomes_exit_code(self) -> None:
        self.assertIs(ExitCodes.worst([0, 2]), ExitCodes.TIMEOUT)


@mock.patch.object(multi_server_test, "enable_container_logs", True,
                   create=True)
class RunTestsTest(unittest.IsolatedAsyncioTestCase):
    """
    run_tests() returns the highest exit code among its tests.
    """

    async def outcome(self, *outcomes: ExitCodes | Exception) -> ExitCodes:
        """
        Run one FakeTest per outcome and return the exit code from
        run_tests().
        """
        return await multi_server_test.run_tests(
            [FakeTest(o) for o in outcomes])

    async def test_all_pass(self) -> None:
        self.assertEqual(
            await self.outcome(ExitCodes.SUCCESS, ExitCodes.SUCCESS),
            ExitCodes.SUCCESS)

    async def test_timeout_is_not_success(self) -> None:
        self.assertEqual(
            await self.outcome(ExitCodes.SUCCESS, ExitCodes.TIMEOUT),
            ExitCodes.TIMEOUT)

    async def test_timeout_beats_validation_failure(self) -> None:
        self.assertEqual(
            await self.outcome(ExitCodes.VALIDATION_FAILURE,
                               ExitCodes.TIMEOUT),
            ExitCodes.TIMEOUT)

    async def test_exception_beats_everything(self) -> None:
        self.assertEqual(
            await self.outcome(ExitCodes.TIMEOUT, RuntimeError("boom")),
            ExitCodes.GENERAL_EXCEPTION)


@mock.patch.object(multi_server_test, "enable_container_logs", True,
                   create=True)
class MainTest(unittest.TestCase):
    """
    main() returns the highest exit code of all runs, even when an
    earlier run succeeded.
    """

    def setUp(self) -> None:
        multi_server_test.codes.clear()
        asyncio.set_event_loop(asyncio.new_event_loop())

        compose = tempfile.NamedTemporaryFile(suffix=".yml")
        self.addCleanup(compose.close)
        self.compose_file = Path(compose.name)

    def tearDown(self) -> None:
        asyncio.set_event_loop(None)
        multi_server_test.codes.clear()

    def outcome(self, *outcomes: ExitCodes | Exception) -> ExitCodes:
        """
        Run main() with one FakeTest per outcome and return the exit code
        from main().
        """
        tests = [FakeTest(o) for o in outcomes]
        with mock.patch.object(multi_server_test, "build_tests",
                               return_value=tests):
            return multi_server_test.main(self.compose_file, {})

    def test_success(self) -> None:
        self.assertEqual(self.outcome(ExitCodes.SUCCESS), ExitCodes.SUCCESS)

    def test_timeout(self) -> None:
        self.assertEqual(self.outcome(ExitCodes.SUCCESS, ExitCodes.TIMEOUT),
                         ExitCodes.TIMEOUT)

    def test_validation_failure(self) -> None:
        self.assertEqual(self.outcome(ExitCodes.VALIDATION_FAILURE),
                         ExitCodes.VALIDATION_FAILURE)

    def test_exception(self) -> None:
        self.assertEqual(self.outcome(RuntimeError("boom")),
                         ExitCodes.GENERAL_EXCEPTION)


if __name__ == "__main__":
    unittest.main()
