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
        "description": "d",
        "host": {"client": {"actions": []}},
        "verify": {"timeout": 1, "timeout_mode": "window",
                   "trigger_mode": "unordered",
                   "triggers": [{"t": {"pass": {"msg": "fires"}}}]},
    }
    test = {"timeout": 5, "state_order": "sequence", "states": {"s": state}}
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
                                    "state 's': verify: unknown key 'trigger'"):
            self.parse(config(verify="trigger"))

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
