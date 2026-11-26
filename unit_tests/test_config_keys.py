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
Tests for the keys that a test file may hold.
"""

import logging
import unittest

from radenv.states.state_tools import parse_test_configs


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


def config(**extra) -> dict:
    """
    Build a valid test file with one state, then apply extra keys.
    """
    state = {
        "name": "s",
        "description": "d",
        "host": {"client": {"actions": []}},
        "verify": {"timeout": 1, "timeout_mode": "window",
                   "check_order": "unordered",
                   "checks": [{"name": "c", "qualifiers": {"trigger": "t"}}]},
    }
    test = {"timeout": 5, "state_order": "sequence", "states": [state]}
    for where, key in extra.items():
        target = {"test": test, "state": state, "verify": state["verify"],
                  "host": state["host"]["client"]}[where]
        target[key] = 1
    return test


class ConfigKeysTest(unittest.TestCase):
    """
    radenv rejects a key that it does not read, at every level of the file.
    """

    def parse(self, test: dict) -> tuple:
        return parse_test_configs(test, "t", logging.getLogger("unit"))

    def test_valid(self) -> None:
        self.parse(config())

    def test_unknown_test_key(self) -> None:
        with self.assertRaisesRegex(ValueError, "test: unknown key 'timout'"):
            self.parse(config(test="timout"))

    def test_unknown_state_key(self) -> None:
        with self.assertRaisesRegex(ValueError, "state 's': unknown key 'hosts'"):
            self.parse(config(state="hosts"))

    def test_unknown_verify_key(self) -> None:
        with self.assertRaisesRegex(ValueError,
                                    "state 's': verify: unknown key 'check'"):
            self.parse(config(verify="check"))

    def test_unknown_check_key(self) -> None:
        test = config()
        test["states"][0]["verify"]["checks"][0]["conditon"] = {}
        with self.assertRaisesRegex(
                ValueError, "state 's': check 'c': unknown key 'conditon'"):
            self.parse(test)

    def test_check_error_names_the_check(self) -> None:
        test = config()
        test["states"][0]["verify"]["checks"][0]["count"] = -1
        with self.assertRaisesRegex(ValueError, "state 's': check 'c': count"):
            self.parse(test)

    def test_duplicate_names(self) -> None:
        test = config()
        test["states"].append(dict(test["states"][0]))
        with self.assertRaisesRegex(ValueError, "two states are named 's'"):
            self.parse(test)
        test = config()
        checks = test["states"][0]["verify"]["checks"]
        checks.append(dict(checks[0]))
        with self.assertRaisesRegex(ValueError, "two checks are named 'c'"):
            self.parse(test)

    def test_states_must_be_a_list(self) -> None:
        test = config()
        test["states"] = {"s": test["states"][0]}
        with self.assertRaisesRegex(ValueError, "radenv-migrate"):
            self.parse(test)

    def test_unknown_action(self) -> None:
        test = config()
        test["states"][0]["host"]["client"]["actions"] = [{"acess_request": {}}]
        with self.assertRaisesRegex(
                ValueError, "host 'client': unknown action 'acess_request'"):
            self.parse(test)

    def test_unknown_state_order(self) -> None:
        test = config()
        test["state_order"] = "sequental"
        with self.assertRaisesRegex(ValueError, "unknown state_order 'sequental'"):
            self.parse(test)

    def test_unknown_host_key(self) -> None:
        with self.assertRaisesRegex(
                ValueError, "state 's': host 'client': unknown key 'action'"):
            self.parse(config(host="action"))

    def test_environment_timeout(self) -> None:
        test = config()
        test["environment_timeout"] = 120
        self.assertEqual(self.parse(test)[1], 120)

    def test_no_environment_timeout(self) -> None:
        self.assertIsNone(self.parse(config())[1])


if __name__ == "__main__":
    unittest.main()
