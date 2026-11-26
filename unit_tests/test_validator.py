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
Tests for how the Validator applies events to the checks of a state.
"""

import asyncio
import logging
import re
import unittest

from radenv.checks.check import Check
from radenv.states.state_tools import parse_test_configs
from radenv.Validator import CheckOrder, TimeoutMode, Validator

LOGGER = logging.getLogger("unit")


def check(name: str, trigger: str | None = None, count: object = None,
          conditions: dict | None = None) -> Check:
    """
    Build a check that selects the events of one trigger.
    """
    return Check(name, {"trigger": trigger or name}, conditions, count, LOGGER)


def plain(results: str) -> str:
    """
    Remove the colours from a results string.
    """
    return re.sub(r"\x1b\[[0-9;]*m", "", results)


class ValidatorTest(unittest.TestCase):
    """
    The validator offers each event to every check, and reports each check.
    """

    def setUp(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.addCleanup(self.loop.close)

    def validator(self, *checks: Check, mode: TimeoutMode = TimeoutMode.WINDOW,
                  order: CheckOrder = CheckOrder.UNORDERED) -> Validator:
        return Validator(list(checks), mode, self.loop.create_future(), LOGGER,
                         order)

    def feed(self, validator: Validator, *triggers: str) -> None:
        for trigger in triggers:
            validator.validate({"trigger": trigger, "msg": "x"})

    def test_passing_checks(self) -> None:
        validator = self.validator(check("a"), check("b"))
        self.feed(validator, "a", "b", "c")
        self.assertFalse(validator.has_failures())
        self.assertIn("t, state s: 2 of 2 checks passed",
                      plain(validator.get_results_str("t, state s")))

    def test_missing_event(self) -> None:
        validator = self.validator(check("a"), check("b", count={"minimum": 2}))
        self.feed(validator, "a", "b")
        self.assertTrue(validator.has_failures())
        results = plain(validator.get_results_str("t, state s"))
        self.assertIn("b: failed", results)
        self.assertIn("expected at least 2 events, received 1", results)

    def test_condition_failure_shows_received_value(self) -> None:
        validator = self.validator(check("a", conditions={"msg": "y"}))
        self.feed(validator, "a")
        results = plain(validator.get_results_str("t, state s"))
        self.assertIn("msg: pattern y", results)
        self.assertIn("received: x", results)

    def test_count_zero(self) -> None:
        validator = self.validator(check("a", count=0))
        self.assertFalse(validator.has_failures())
        self.feed(validator, "a")
        self.assertIn("expected at most 0 events",
                      plain(validator.get_results_str("t, state s")))

    def test_levels(self) -> None:
        validator = self.validator(check("a"))
        self.feed(validator, "a", "z")
        quiet = plain(validator.get_results_str("t"))
        self.assertIn("a: passed, 1 event", quiet)
        self.assertNotIn("event: ", quiet)
        events = plain(validator.get_results_str("t", 1))
        self.assertIn('event: {"trigger": "a", "msg": "x"}', events)
        self.assertNotIn("every event of the state", events)
        every = plain(validator.get_results_str("t", 2))
        self.assertIn("every event of the state (2):", every)
        self.assertIn('{"trigger": "z", "msg": "x"}', every)

    def test_bound_settles(self) -> None:
        validator = self.validator(check("a"), check("b", count=0),
                                   mode=TimeoutMode.BOUND)
        self.feed(validator, "a")
        self.assertFalse(validator.satisfied)
        self.feed(validator, "b")
        self.assertTrue(validator.satisfied)

    def test_no_checks_never_settles(self) -> None:
        self.assertFalse(self.validator(mode=TimeoutMode.BOUND).satisfied)

    def test_ordered(self) -> None:
        validator = self.validator(check("a"), check("b"), check("c"),
                                   order=CheckOrder.ORDERED)
        self.feed(validator, "a", "b", "c", "a")
        self.assertFalse(validator.has_failures())

    def test_out_of_order(self) -> None:
        validator = self.validator(check("a"), check("b"), check("c"),
                                   order=CheckOrder.ORDERED)
        self.feed(validator, "a", "c", "b")
        self.assertIn("first event arrived before the first event of b",
                      plain(validator.get_results_str("t, state s")))

    def test_check_that_may_see_no_event_is_outside_the_order(self) -> None:
        validator = self.validator(check("a"), check("n", count={"maximum": 5}),
                                   check("b"), order=CheckOrder.ORDERED)
        self.feed(validator, "a", "b")
        self.assertFalse(validator.has_failures())

    def test_one_event_for_two_checks(self) -> None:
        validator = self.validator(check("a", "t"), check("b", "t"),
                                   order=CheckOrder.ORDERED)
        self.feed(validator, "t")
        self.assertFalse(validator.has_failures())


class BoundCompletionTest(unittest.IsolatedAsyncioTestCase):
    """
    A bound state completes as soon as every check is settled.
    """

    async def test_completes_early(self) -> None:
        completed = asyncio.get_running_loop().create_future()
        validator = Validator([check("a")], TimeoutMode.BOUND, completed, LOGGER)
        queue: asyncio.Queue = asyncio.Queue()
        task = asyncio.create_task(validator.start_validating(queue))
        queue.put_nowait({"trigger": "a"})
        await asyncio.wait_for(completed, 1)
        await asyncio.wait_for(task, 1)


class CheckOrderConfigTest(unittest.TestCase):
    """
    The test file sets check_order, and radenv rejects an unknown value.
    """

    def test_unknown_order(self) -> None:
        config = {"states": [{"name": "s", "verify": {
            "check_order": "sorted",
            "checks": [{"name": "c", "qualifiers": {"trigger": "t"}}]}}]}
        with self.assertRaises(ValueError):
            parse_test_configs(config, "t", LOGGER)


if __name__ == "__main__":
    unittest.main()
