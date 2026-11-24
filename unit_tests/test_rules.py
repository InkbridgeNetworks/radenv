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
Tests for the load-time checks on the rules of a trigger.
"""

import logging
import unittest
from unittest import mock

from radenv.rules.rules_tools import generate_rules_map


def rules_for(rule: dict) -> dict:
    """
    Build the rules map of a state with one trigger, "t", and the given rule.
    """
    return generate_rules_map({"verify": {"triggers": [{"t": rule}]}},
                              logging.getLogger("unit"))


class RuleCheckTest(unittest.TestCase):
    """
    generate_rules_map() rejects a rule that it cannot run, naming the
    trigger and the problem.
    """

    def assert_rejected(self, rule: dict, message: str) -> None:
        with self.assertRaisesRegex(ValueError, message):
            rules_for(rule)

    def test_unknown_rule(self) -> None:
        self.assert_rejected({"patern": {"reg_pattern": "x"}},
                             r"trigger 't': unknown rule 'patern'")

    def test_unexpected_parameter(self) -> None:
        self.assert_rejected({"pattern": {"reg_patern": "x"}},
                             r"unexpected parameter 'reg_patern', "
                             r"expected: reg_pattern")

    def test_missing_parameter(self) -> None:
        self.assert_rejected({"range": {"minimum": 1}},
                             r"rule 'range': missing a required argument")

    def test_unknown_rule_in_json_field(self) -> None:
        self.assert_rejected(
            {"json": {"result": {"patern": {"reg_pattern": "PASS"}}}},
            r"field 'result': unknown rule 'patern'")

    def test_json_field_without_rules(self) -> None:
        self.assert_rejected({"json": {"result": "PASS"}},
                             r"field 'result' must map rule names")

    def test_unknown_rule_in_control(self) -> None:
        self.assert_rejected(
            {"all": {"pattern": {"reg_pattern": "a"}, "rnage": {}}},
            r"unknown rule 'rnage'")

    def test_valid_rules(self) -> None:
        for rule in ({"pass": {"msg": "fired"}},
                     {"never_fire": {"msg": "must not fire"}},
                     {"json": {"result": {"pattern": {"reg_pattern": "PASS"}}}},
                     {"range": {"minimum": 1, "maximum": 2}},
                     {"any": {"pattern": {"reg_pattern": "a"},
                              "regex": {"reg_pattern": "b"}}}):
            with self.subTest(rule=rule):
                self.assertEqual(len(rules_for(rule)["t"]), 1)



class RuleLoggerTest(unittest.TestCase):
    """
    A rule logs to the logger of its test, not the framework logger.
    """

    def test_rule_uses_the_test_logger(self) -> None:
        logger = mock.Mock(spec=logging.Logger)
        rules_map = generate_rules_map(
            {"verify": {"triggers": [{"t": {"pattern": {"reg_pattern": "a"}}},
                                     {"t": {"all": {"pass": {"msg": "m"}}}}]}},
            logger)
        logger.reset_mock()
        for rule in rules_map["t"]:
            rule("a")
        self.assertTrue(logger.debug.called)

if __name__ == "__main__":
    unittest.main()
