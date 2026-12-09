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
Tests for the rules and checks of radenv 2.
"""

import logging
import unittest

from radenv.checks.check import Check, parse_count
from radenv.checks.rules import compile_rules

LOGGER = logging.getLogger("unit")


def rule(spec: object):
    """
    Compile the rules of one path, and return the only rule.
    """
    rules = compile_rules(spec, LOGGER)
    assert len(rules) == 1
    return rules[0]


class RuleTest(unittest.TestCase):
    """
    Each rule tests one value of an event.
    """

    def test_pattern_matches_whole_value(self) -> None:
        self.assertTrue(rule("request_sent")("request_sent"))
        self.assertFalse(rule("request_sent")("request_sent_failed"))

    def test_pattern_on_numbers_and_objects(self) -> None:
        self.assertTrue(rule("5")(5))
        self.assertTrue(rule('\\{"a":1\\}')({"a": 1}))

    def test_range(self) -> None:
        within = rule({"range": {"minimum": 4, "maximum": 10}})
        self.assertTrue(within(5))
        self.assertTrue(within("7.5"))
        self.assertTrue(within("sql request sent: 5"))
        self.assertFalse(within(11))
        self.assertFalse(within(True))
        self.assertFalse(within({"a": 5}))

    def test_code_sees_value_and_string(self) -> None:
        block = rule({"code": {"block": "return value == 5 and string == '5'"}})
        self.assertTrue(block(5))

    def test_code_that_raises_fails(self) -> None:
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.assertFalse(rule({"code": {"block": "return 1 / 0"}})(5))

    def test_all_and_any(self) -> None:
        both = rule({"all": {"pattern": {"reg_pattern": "\\d+"},
                             "range": {"minimum": 1, "maximum": 9}}})
        either = rule({"any": {"pattern": {"reg_pattern": "x"},
                               "range": {"minimum": 1, "maximum": 9}}})
        self.assertTrue(both(5))
        self.assertFalse(both(50))
        self.assertTrue(either(5))
        self.assertFalse(either(50))

    def test_one_parameter_rule_takes_the_value(self) -> None:
        both = rule({"all": {"pattern": "\\d+",
                             "range": {"minimum": 1, "maximum": 9}}})
        self.assertTrue(both(5))
        self.assertFalse(both("x"))
        self.assertTrue(rule({"regex": "a.c"})("abc"))
        self.assertTrue(rule({"code": "return value == 5"})(5))

    def test_errors_at_load_time(self) -> None:
        for spec, message in [
                ({"nope": {}}, "unknown rule 'nope'"),
                ({"range": {"min": 1}}, "unexpected parameter 'min'"),
                ({"range": {"minimum": 1}}, "missing parameter 'maximum'"),
                ("(", "invalid regular expression"),
                ({"code": {"block": "if"}}, "does not compile"),
                ({"all": {}}, "takes a map of rules"),
                ({"range": 5}, "takes a map of parameters: minimum, maximum"),
                ({"pattern": 5}, "must be text"),
                (5, "regular expression or a map")]:
            with self.subTest(spec=spec):
                with self.assertRaisesRegex(ValueError, message):
                    compile_rules(spec, LOGGER)


class CountTest(unittest.TestCase):
    """
    parse_count() turns each form of count into a minimum and a maximum.
    """

    def test_forms(self) -> None:
        self.assertEqual(parse_count(None), (1, None))
        self.assertEqual(parse_count(0), (0, 0))
        self.assertEqual(parse_count(3), (3, 3))
        self.assertEqual(parse_count({"minimum": 2}), (2, None))
        self.assertEqual(parse_count({"maximum": 5}), (0, 5))
        self.assertEqual(parse_count({"minimum": 2, "maximum": 5}), (2, 5))

    def test_malformed(self) -> None:
        for count in (-1, True, 1.5, {}, {"min": 1}, {"minimum": 3, "maximum": 2}):
            with self.subTest(count=count):
                with self.assertRaises(ValueError):
                    parse_count(count)


class CheckTest(unittest.TestCase):
    """
    A check selects events with qualifiers, tests them with conditions, and
    counts them.
    """

    def check(self, conditions: dict | None = None, count: object = None,
              qualifiers: dict | None = None) -> Check:
        return Check("c", qualifiers or {"trigger": "request_sent"},
                     conditions, count, LOGGER)

    def feed(self, check: Check, *events: dict) -> None:
        for arrival, event in enumerate(events):
            if check.qualifies(event):
                check.apply(event, arrival)

    def test_unqualified_event_is_ignored(self) -> None:
        check = self.check()
        self.feed(check, {"trigger": "request_complete"}, {"msg": "no trigger"})
        self.assertEqual(check.count, 0)
        self.assertFalse(check.passed)

    def test_failed_condition_stays_failed(self) -> None:
        check = self.check({"msg.count": {"range": {"minimum": 4, "maximum": 10}}},
                           count={"minimum": 1})
        self.feed(check, {"trigger": "request_sent", "msg": {"count": 2}},
                  {"trigger": "request_sent", "msg": {"count": 5}})
        self.assertFalse(check.passed)
        self.assertEqual(check.failures[0].received, ["2"])

    def test_condition_path_without_value_fails(self) -> None:
        check = self.check({"msg.count": "5"})
        self.feed(check, {"trigger": "request_sent", "msg": "text"})
        self.assertEqual(check.failures[0].received, ["<no value>"])

    def test_every_selected_value_must_pass(self) -> None:
        check = self.check({"msg.servers[*].state": "up"})
        self.feed(check, {"trigger": "request_sent",
                          "msg": {"servers": [{"state": "up"}, {"state": "down"}]}})
        self.assertFalse(check.passed)

    def test_dash_in_field_name(self) -> None:
        check = self.check({"msg.Status-Server-Result": "PASS"},
                           qualifiers={"trigger": "status"})
        self.feed(check, {"trigger": "status",
                          "msg": {"Status-Server-Result": "PASS"}})
        self.assertTrue(check.passed)

    def test_count_zero(self) -> None:
        check = self.check(count=0)
        self.assertTrue(check.passed)
        self.assertFalse(check.settled)
        self.feed(check, {"trigger": "request_sent"})
        self.assertFalse(check.passed)
        self.assertTrue(check.settled)

    def test_settled(self) -> None:
        at_least = self.check()
        exactly = self.check(count=1)
        for check in (at_least, exactly):
            self.feed(check, {"trigger": "request_sent"})
        self.assertTrue(at_least.settled)
        self.assertFalse(exactly.settled)
        self.assertTrue(exactly.passed)

    def test_first_event(self) -> None:
        check = self.check()
        self.feed(check, {"trigger": "x"}, {"trigger": "request_sent"},
                  {"trigger": "request_sent"})
        self.assertEqual(check.first_event, 1)

    def test_bad_path_at_load_time(self) -> None:
        with self.assertRaisesRegex(ValueError, "invalid path"):
            self.check({"msg[": "x"})

    def test_no_qualifiers(self) -> None:
        with self.assertRaisesRegex(ValueError, "at least one path"):
            Check("c", {}, None, None, LOGGER)


if __name__ == "__main__":
    unittest.main()
