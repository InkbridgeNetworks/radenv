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
Tests for the code action.
"""

import logging
import unittest

from radenv.events import CodeEvents


class CodeActionTest(unittest.TestCase):
    """
    The code action runs the block with source and logger, and raises when
    the block raises, so that the test stops.
    """

    def setUp(self) -> None:
        self.logger = logging.getLogger("unit")

    def test_block_sees_source(self) -> None:
        with self.assertLogs(self.logger, logging.INFO) as logs:
            CodeEvents.code('logger.info("on %s", source)', "t-client-1",
                            self.logger)
        self.assertEqual(logs.output, ["INFO:unit:on t-client-1"])

    def test_block_raises(self) -> None:
        with self.assertRaisesRegex(RuntimeError,
                                    "code action raised ZeroDivisionError"):
            CodeEvents.code("1 / 0", "t-client-1", self.logger)

    def test_syntax_error(self) -> None:
        with self.assertRaisesRegex(RuntimeError,
                                    "code action raised SyntaxError"):
            CodeEvents.code("if", "t-client-1", self.logger)


if __name__ == "__main__":
    unittest.main()
