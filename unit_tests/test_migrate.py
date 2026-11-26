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
Tests for radenv-migrate, which rewrites radenv 1 test files for radenv 2.
"""

import unittest

import yaml

from radenv.migrate import dump, migrate


def state(*triggers: dict, **verify: object) -> dict:
    """
    Build a radenv 1 test with one state, named s, and the given triggers.
    """
    return {"timeout": 40, "states": {"s": {
        "description": "d",
        "verify": {"timeout": 15, **verify, "triggers": list(triggers)}}}}


def checks(test: dict) -> list[dict]:
    """
    Migrate a test, and return the checks of its only state.
    """
    return migrate(test)["states"][0]["verify"]["checks"]


class MigrateTest(unittest.TestCase):
    """
    Each part of a radenv 1 test converts as docs/design/v2.md describes.
    """

    def test_states_become_a_named_list(self) -> None:
        migrated = migrate(state())
        self.assertEqual(migrated["timeout"], 40)
        self.assertEqual(migrated["states"][0]["name"], "s")
        self.assertEqual(migrated["states"][0]["description"], "d")

    def test_trigger_mode_becomes_check_order(self) -> None:
        verify = migrate(state(trigger_mode="ordered"))["states"][0]["verify"]
        self.assertEqual(verify["check_order"], "ordered")
        self.assertNotIn("trigger_mode", verify)

    def test_pattern_matches_whole_value(self) -> None:
        self.assertEqual(
            checks(state({"t": {"pattern": {"reg_pattern": "(\\w+) sent"}}})),
            [{"name": "t", "qualifiers": {"trigger": "t"},
              "conditions": {"msg": "(\\w+) sent.*"}}])

    def test_pattern_ending_in_dollar_is_kept(self) -> None:
        self.assertEqual(
            checks(state({"t": {"regex": {"reg_pattern": "done$"}}}))[0]["conditions"],
            {"msg": "done$"})

    def test_range_and_code(self) -> None:
        conditions = checks(state({"t": {
            "range": {"minimum": 1, "maximum": 2},
            "code": {"block": "return True"}}}))[0]["conditions"]
        self.assertEqual(conditions, {"msg": {
            "range": {"minimum": 1, "maximum": 2},
            "code": {"block": "return True"}}})

    def test_fail_becomes_count_zero(self) -> None:
        self.assertEqual(checks(state({"t": {"fail": {"msg": "no"}}})),
                         [{"name": "t", "qualifiers": {"trigger": "t"},
                           "count": 0}])

    def test_pass_has_no_conditions(self) -> None:
        self.assertEqual(checks(state({"t": {"fire": {"msg": "yes"}}})),
                         [{"name": "t", "qualifiers": {"trigger": "t"}}])

    def test_json_becomes_paths(self) -> None:
        conditions = checks(state({"status": {"json": {
            "Status-Server-Result": {"pattern": {"reg_pattern": "PASS"}},
            "a.b": {"range": {"minimum": 1, "maximum": 1}}}}}))[0]["conditions"]
        self.assertEqual(conditions, {
            "msg.Status-Server-Result": "PASS.*",
            "msg.'a.b'": {"range": {"minimum": 1, "maximum": 1}}})

    def test_rules_inside_any_convert(self) -> None:
        conditions = checks(state({"t": {"any": {
            "pattern": {"reg_pattern": "x"},
            "range": {"minimum": 1, "maximum": 2}}}}))[0]["conditions"]
        self.assertEqual(conditions, {"msg": {"any": {
            "pattern": {"reg_pattern": "x.*"},
            "range": {"minimum": 1, "maximum": 2}}}})

    def test_repeated_trigger(self) -> None:
        names = [c["name"] for c in checks(state({"t": {"fire": {"msg": ""}}},
                                                 {"t": {"fire": {"msg": ""}}}))]
        self.assertEqual(names, ["t", "t_2"])

    def test_trigger_name_is_matched_literally(self) -> None:
        self.assertEqual(
            checks(state({"a.b": {"fire": {"msg": ""}}}))[0]["qualifiers"],
            {"trigger": "a\\.b"})
        self.assertEqual(
            checks(state({"load-generator-status": {"fire": {"msg": ""}}}))[0]["qualifiers"],
            {"trigger": "load-generator-status"})

    def test_errors(self) -> None:
        for test, message in [
                ({"timout": 1}, "unknown key 'timout'"),
                ({"states": {"s": {"hosts": {}}}}, "unknown key 'hosts'"),
                (state({"t": {"nope": {}}}), "unknown rule 'nope'"),
                (state({"t": {"all": {"fail": {"msg": ""}}}}), "no radenv 2 form")]:
            with self.subTest(message=message):
                with self.assertRaisesRegex(ValueError, message):
                    migrate(test)

    def test_dump_keeps_order_and_code_blocks(self) -> None:
        text = dump(migrate(state({"t": {"code": {"block": "a = 1\nreturn a"}}})))
        self.assertLess(text.index("timeout"), text.index("states"))
        self.assertIn("block: |", text)
        self.assertEqual(yaml.safe_load(text), migrate(
            state({"t": {"code": {"block": "a = 1\nreturn a"}}})))


if __name__ == "__main__":
    unittest.main()
