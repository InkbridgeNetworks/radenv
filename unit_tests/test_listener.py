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
Tests for how the socket listener reports a socket that it cannot open.
"""

import asyncio
import logging
import tempfile
import unittest
from pathlib import Path

from radenv.listener import SocketListener


class SocketListenerTest(unittest.IsolatedAsyncioTestCase):
    """
    The socket listener reports the path, its length, and --listener-dir
    when the operating system refuses to open the socket.
    """

    async def test_path_too_long(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # Longer than the socket path limit of every platform.
        path = Path(tmp.name, "x" * 200 + ".sock")

        ready = asyncio.get_running_loop().create_future()
        listener = SocketListener(path, asyncio.Queue(), ready,
                                  logging.getLogger("unit"))
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        await asyncio.wait_for(listener.start(), 1)

        with self.assertRaisesRegex(OSError, r"bytes\): .*--listener-dir"):
            ready.result()


if __name__ == "__main__":
    unittest.main()
