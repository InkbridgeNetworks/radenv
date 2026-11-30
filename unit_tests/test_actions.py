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
Tests for how a test file's actions are built from the events.
"""

import logging
import unittest
from unittest import mock

from radenv.states import state_tools

calls = []


def local_names(message: str) -> None:
    """
    An event whose local variables share the names of injected parameters.
    """
    target = source = test_name = message
    calls.append({"message": message, "locals": (target, source, test_name)})


def with_source(message: str, source: str, logger: logging.Logger) -> None:
    """
    An event that takes the host container and a logger.
    """
    calls.append({"message": message, "source": source})


def reporting(message: str, report) -> None:
    """
    An event that reports one event of its own.
    """
    report({"trigger": "done", "msg": message})


EVENTS = {"local_names": local_names, "with_source": with_source,
          "reporting": reporting}


def build(event: str, params: dict, report=None, containers=None) -> list:
    """
    Build the actions of a test file with one state, whose host "box" runs
    one event.
    """
    config = {"states": [{
        "name": "s",
        "host": {"box": {"actions": [{event: params}]}},
        "verify": {"timeout": 1, "timeout_mode": "window"},
    }]}
    with mock.patch.object(state_tools, "get_events", return_value=EVENTS):
        _, _, _, states = state_tools.parse_test_configs(
            config, "t", logging.getLogger("unit"), report=report,
            containers=containers)
    return states[0]["actions"]


class ActionTest(unittest.TestCase):
    """
    An action receives the injected parameters that its event declares, and
    State can call every action with the test logger.
    """

    def setUp(self) -> None:
        calls.clear()

    def test_local_variables_are_not_parameters(self) -> None:
        action, = build("local_names", {"message": "hi"})
        action(logging.getLogger("unit"))
        self.assertEqual(calls, [{"message": "hi",
                                  "locals": ("hi", "hi", "hi")}])

    def test_declared_parameters_are_injected(self) -> None:
        action, = build("with_source", {"message": "hi"})
        action(logging.getLogger("unit"))
        self.assertEqual(calls, [{"message": "hi", "source": "t-box-1"}])

    def test_unexpected_parameter(self) -> None:
        with self.assertRaisesRegex(
                ValueError, r"Action with_source: unexpected parameter "
                            r"'mesage', expected: message"):
            build("with_source", {"mesage": "hi"})

    def test_missing_parameter(self) -> None:
        with self.assertRaisesRegex(
                ValueError, r"Action with_source: missing a required "
                            r"argument: 'message'"):
            build("with_source", None)


    def test_reported_event_is_tagged(self) -> None:
        reported = []
        build("reporting", {"message": "hi"}, report=reported.append)[0]()
        self.assertEqual(reported, [{
            "trigger": "done", "msg": "hi",
            "event_source": {"action": "reporting", "service": "box",
                             "container": "t-box-1"}}])

    def test_container_names_are_read_when_the_action_runs(self) -> None:
        containers: dict = {}
        action = build("with_source", {"message": "hi"}, containers=containers)[0]
        containers["box"] = "fixed-box"
        action()
        self.assertEqual(calls[-1]["source"], "fixed-box")

    def test_default_container_name(self) -> None:
        build("with_source", {"message": "hi"})[0]()
        self.assertEqual(calls[-1]["source"], "t-box-1")

    def test_command_expands_container_names(self) -> None:
        from radenv.events import CommandEvents
        with mock.patch.object(CommandEvents, "docker") as docker:
            CommandEvents.run_command(
                "src", "ping -c1 ${freeradius}", logging.getLogger("unit"), "t",
                containers={"freeradius": "fixed-fr"}.get)
        docker.execute.assert_called_once_with(
            "src", ["bash", "-c", "ping -c1 fixed-fr"], detach=False)

if __name__ == "__main__":
    unittest.main()
