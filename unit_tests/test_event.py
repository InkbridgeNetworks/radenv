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
Tests for parsing listener lines into events.
"""

import unittest

from radenv.event import parse_line, text


class ParseLineTest(unittest.TestCase):
    """
    parse_line() accepts JSON events and radenv 1 lines, and rejects the rest.
    """

    def test_json_event(self) -> None:
        self.assertEqual(
            parse_line('{"trigger": "request_sent", "msg": {"count": 5}}\n'),
            {"trigger": "request_sent", "msg": {"count": 5}})

    def test_json_without_trigger(self) -> None:
        self.assertIsNone(parse_line('{"msg": "x"}'))

    def test_invalid_json(self) -> None:
        self.assertIsNone(parse_line('{"trigger": '))

    def test_radenv_1_text(self) -> None:
        self.assertEqual(parse_line(b"request_sent sql request sent: 5\n"),
                         {"trigger": "request_sent",
                          "msg": "sql request sent: 5"})

    def test_radenv_1_json_value(self) -> None:
        self.assertEqual(
            parse_line('status {"Status-Server-Result": "PASS", "Count": 3}'),
            {"trigger": "status",
             "msg": {"Status-Server-Result": "PASS", "Count": 3}})

    def test_radenv_1_value_that_looks_like_json(self) -> None:
        self.assertEqual(parse_line("t {not json"),
                         {"trigger": "t", "msg": "{not json"})

    def test_trigger_without_value(self) -> None:
        self.assertIsNone(parse_line("request_sent"))


class TextTest(unittest.TestCase):
    """
    text() keeps text, and writes other values as compact JSON.
    """

    def test_text(self) -> None:
        self.assertEqual(text("a b"), "a b")

    def test_number(self) -> None:
        self.assertEqual(text(5), "5")

    def test_object(self) -> None:
        self.assertEqual(text({"a": [1, True, None]}), '{"a":[1,true,null]}')


if __name__ == "__main__":
    unittest.main()
