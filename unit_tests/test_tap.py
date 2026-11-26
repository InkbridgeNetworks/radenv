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
Tests for the TAP output of a test and of a run.
"""

import logging
import unittest

import yaml

from radenv import tap
from radenv.checks.check import Check

LOGGER = logging.getLogger("unit")


def check(name: str, events: int, count: object = None,
          conditions: dict | None = None) -> Check:
    """
    Build a check on trigger t, and feed it events.
    """
    result = Check(name, {"trigger": "t"}, conditions, count, LOGGER)
    for arrival in range(events):
        result.apply({"trigger": "t", "msg": "x"}, arrival)
    return result


class TapTest(unittest.TestCase):
    """
    Each state is a subtest, and each check is a test point.
    """

    def test_passing_state(self) -> None:
        body = tap.test_body([("send", [check("sent", 1)])], None)
        self.assertEqual(body, ["1..1", "# Subtest: send", "    1..1",
                                "    ok 1 - sent", "ok 1 - send"])

    def test_failed_check_has_diagnostics(self) -> None:
        lines = tap.check_point(2, check("sent", 0, count={"minimum": 2}), "    ")
        self.assertEqual(lines[0], "    not ok 2 - sent")
        self.assertEqual(lines[1], "      ---")
        self.assertEqual(lines[-1], "      ...")
        data = yaml.safe_load("\n".join(line[6:] for line in lines[2:-1]))
        self.assertEqual(data["message"], "expected at least 2 events, received 0")
        self.assertEqual(data["count"], {"minimum": 2, "received": 0})

    def test_condition_failure(self) -> None:
        lines = tap.check_point(1, check("sent", 1, conditions={"msg": "y"}), "")
        data = yaml.safe_load("\n".join(line[2:] for line in lines[2:-1]))
        self.assertEqual(data["failures"],
                         [{"reason": "msg: pattern y", "received": ["x"]}])

    def test_state_that_did_not_end(self) -> None:
        body = tap.test_body([("send", [check("sent", 1)]), ("wait", None)],
                             "the test timed out after 40 seconds")
        self.assertNotIn("# Subtest: wait", body)
        self.assertIn("not ok 2 - wait", body)
        self.assertIn("  message: the test timed out after 40 seconds", body)

    def test_names_are_escaped(self) -> None:
        self.assertEqual(tap.check_point(1, check("a#b\\c", 1), ""),
                         ["ok 1 - a\\#b\\\\c"])

    def test_run_document(self) -> None:
        text = tap.run_document([
            ("a", tap.test_body([("s", [check("c", 1)])], None, tap.INDENT), True),
            ("b", tap.test_body([("s", [check("c", 0)])], None, tap.INDENT), False)])
        lines = text.splitlines()
        self.assertEqual(lines[:3], ["TAP version 14", "1..2", "# Subtest: a"])
        self.assertIn("ok 1 - a", lines)
        self.assertIn("not ok 2 - b", lines)
        self.assertIn("        not ok 1 - c", lines)


if __name__ == "__main__":
    unittest.main()
