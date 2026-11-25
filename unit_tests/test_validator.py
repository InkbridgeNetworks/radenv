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
Tests for how the Validator applies the rules of a trigger to its values.
"""

import asyncio
import logging
import re
import unittest

from radenv.rules.rules_tools import generate_rules_map
from radenv.states.state_tools import parse_test_configs
from radenv.Validator import TimeoutMode, TriggerMode, Validator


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


class ValidatorTest(unittest.TestCase):
    """
    Every value of a trigger is checked against every rule of the trigger,
    and a value that fails a rule fails the rule for the rest of the state.
    """

    def setUp(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.addCleanup(self.loop.close)

    def validator(self, *rules: dict,
                  mode: TimeoutMode = TimeoutMode.WINDOW) -> Validator:
        """
        Build a Validator for one trigger, "t", with the given rules.
        """
        triggers = [{"t": rule} for rule in rules]
        rules_map = generate_rules_map({"verify": {"triggers": triggers}},
                                       logging.getLogger("unit"))
        return Validator(rules_map, mode, self.loop.create_future(),
                         logging.getLogger("unit"))

    @staticmethod
    def matched(validator: Validator) -> tuple[int, int]:
        """
        Return the matched and total rule counts from the results.
        """
        text = re.sub(r"\x1b\[[0-9;]*m", "", validator.get_results_str())
        found = re.search(r"Matched: (\d+) / (\d+)", text)
        return int(found.group(1)), int(found.group(2))

    def test_every_rule_sees_the_value(self) -> None:
        validator = self.validator({"pattern": {"reg_pattern": "a"}},
                                   {"pattern": {"reg_pattern": ".*b"}})
        self.assertTrue(validator.validate("t", "ab"))
        self.assertEqual(self.matched(validator), (2, 2))
        self.assertFalse(validator.has_failures())

    def test_failure_is_kept(self) -> None:
        for values in (["PASS", "FAIL"], ["FAIL", "PASS"]):
            with self.subTest(values=values):
                validator = self.validator(
                    {"pattern": {"reg_pattern": "^PASS$"}})
                for value in values:
                    validator.validate("t", value)
                self.assertTrue(validator.has_failures())
                self.assertEqual(self.matched(validator), (0, 1))

    def test_one_rule_failing_does_not_fail_the_other(self) -> None:
        validator = self.validator({"pattern": {"reg_pattern": "a"}},
                                   {"pattern": {"reg_pattern": "b"}})
        self.assertFalse(validator.validate("t", "a"))
        self.assertEqual(self.matched(validator), (1, 2))

    def test_rule_without_values_fails(self) -> None:
        validator = self.validator({"pass": {"msg": "fired"}})
        self.assertTrue(validator.has_failures())

    def test_never_fire(self) -> None:
        validator = self.validator({"never_fire": {"msg": "must not fire"}})
        self.assertFalse(validator.has_failures())
        validator.validate("t", "anything")
        self.assertTrue(validator.has_failures())

    def test_all_reports_the_rule(self) -> None:
        validator = self.validator(
            {"all": {"pattern": {"reg_pattern": "a"},
                     "regex": {"reg_pattern": "b"}}})
        self.assertFalse(validator.validate("t", "a"))
        self.assertIn("all: pattern: reg_pattern=a, regex: reg_pattern=b",
                      re.sub(r"\x1b\[[0-9;]*m", "",
                             validator.get_results_str(detailed=True)))

    def test_bound_state_is_satisfied_once_each_rule_is_decided(self) -> None:
        validator = self.validator({"pattern": {"reg_pattern": "a"}},
                                   {"pattern": {"reg_pattern": "b"}},
                                   mode=TimeoutMode.BOUND)
        validator.validate("t", "a")
        self.assertTrue(validator.satisfied)


class OrderedTest(unittest.TestCase):
    """
    With trigger_mode: ordered, the first firing of each trigger must come
    after the first firing of every trigger listed before it.
    """

    def setUp(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.addCleanup(self.loop.close)

    def validator(self, *triggers: dict) -> Validator:
        """
        Build an ordered Validator for the given triggers, in order.
        """
        rules_map = generate_rules_map({"verify": {"triggers": list(triggers)}},
                                       logging.getLogger("unit"))
        return Validator(rules_map, TimeoutMode.WINDOW,
                         self.loop.create_future(), logging.getLogger("unit"),
                         TriggerMode.ORDERED)

    @staticmethod
    def fired(name: str) -> dict:
        return {name: {"pass": {"msg": "fires"}}}

    def test_in_order(self) -> None:
        validator = self.validator(self.fired("a"), self.fired("b"),
                                   self.fired("c"))
        for trigger in ("a", "b", "c"):
            self.assertTrue(validator.validate(trigger, "x"))
        self.assertFalse(validator.has_failures())

    def test_out_of_order(self) -> None:
        validator = self.validator(self.fired("a"), self.fired("b"),
                                   self.fired("c"))
        validator.validate("a", "x")
        self.assertFalse(validator.validate("c", "x"))
        validator.validate("b", "x")
        self.assertTrue(validator.has_failures())
        self.assertIn("order: after a, b",
                      re.sub(r"\x1b\[[0-9;]*m", "",
                             validator.get_results_str(detailed=True)))

    def test_repeat_firings_do_not_count(self) -> None:
        validator = self.validator(self.fired("a"), self.fired("b"))
        for trigger in ("a", "b", "a", "b"):
            validator.validate(trigger, "x")
        self.assertFalse(validator.has_failures())

    def test_never_fire_is_outside_the_order(self) -> None:
        validator = self.validator(self.fired("a"),
                                   {"n": {"fail": {"msg": "must not fire"}}},
                                   self.fired("b"))
        validator.validate("a", "x")
        validator.validate("b", "x")
        self.assertFalse(validator.has_failures())


class TriggerModeConfigTest(unittest.TestCase):
    """
    The test file sets trigger_mode, and radenv rejects a value it does not
    know and a trigger that an ordered state lists twice.
    """

    @staticmethod
    def parse(mode: str, *names: str) -> None:
        config = {"states": {"s": {"verify": {
            "timeout_mode": "window", "trigger_mode": mode,
            "triggers": [{name: {"pass": {"msg": "fires"}}} for name in names],
        }}}}
        parse_test_configs(config, "t", logging.getLogger("unit"))

    def test_unknown_mode(self) -> None:
        with self.assertRaises(ValueError):
            self.parse("sorted", "a")

    def test_repeated_trigger(self) -> None:
        with self.assertRaisesRegex(ValueError, "a appears more than once"):
            self.parse("ordered", "a", "b", "a")

    def test_repeated_trigger_unordered(self) -> None:
        self.parse("unordered", "a", "b", "a")


if __name__ == "__main__":
    unittest.main()
