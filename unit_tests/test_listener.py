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

from radenv.custom_test import container_name, rename_override
from radenv.listener import SocketListener, queue_event, watch_target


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



class QueueEventTest(unittest.TestCase):
    """
    queue_event() tags events with the source of the listener, without
    replacing a key that the writer set.
    """

    def queued(self, line: str, source: dict | None) -> dict:
        queue: asyncio.Queue = asyncio.Queue()
        queue_event(line, queue, logging.getLogger("unit"), source)
        return queue.get_nowait()

    def test_without_source(self) -> None:
        self.assertNotIn("event_source", self.queued("t x", None))

    def test_source_is_added(self) -> None:
        self.assertEqual(self.queued("t x", {"service": "homeserver1"})["event_source"],
                         {"service": "homeserver1"})

    def test_writer_keys_are_kept(self) -> None:
        event = self.queued('{"trigger": "t", "event_source": {"service": "own", "zone": 2}}',
                            {"service": "homeserver1", "container": "c-1"})
        self.assertEqual(event["event_source"],
                         {"service": "own", "container": "c-1", "zone": 2})


class ContainerNameTest(unittest.TestCase):
    """
    container_name() finds the container of a service, or None when the
    service runs several containers.
    """

    def test_default_name(self) -> None:
        self.assertEqual(container_name("p", "freeradius", {}), "p-freeradius-1")

    def test_container_name_gets_the_project(self) -> None:
        self.assertEqual(container_name("p", "b", {"container_name": "fixed-b"}),
                         "p-fixed-b")

    def test_replicas(self) -> None:
        self.assertIsNone(container_name("p", "a", {"scale": 2}))
        self.assertIsNone(container_name("p", "c", {"deploy": {"replicas": 3}}))
        self.assertEqual(container_name("p", "c", {"deploy": {"replicas": 1}}),
                         "p-c-1")


class RenameOverrideTest(unittest.TestCase):
    """
    rename_override() gives a container_name the project as a prefix, and
    keeps the container_name as an alias on each network of the service.
    """

    def test_no_container_name(self) -> None:
        self.assertEqual(rename_override("p", {"networks": {"default": None}}),
                         {})

    def test_alias_on_each_network(self) -> None:
        config = {"container_name": "fr",
                  "networks": {"front": None, "back": {"aliases": ["x"]}}}
        self.assertEqual(rename_override("p", config), {
            "container_name": "p-fr",
            "networks": {"front": {"aliases": ["fr"]},
                         "back": {"aliases": ["fr"]}},
        })

    def test_default_network(self) -> None:
        self.assertEqual(rename_override("p", {"container_name": "fr"}), {
            "container_name": "p-fr",
            "networks": {"default": {"aliases": ["fr"]}},
        })

    def test_network_mode_has_no_alias(self) -> None:
        self.assertEqual(
            rename_override("p", {"container_name": "fr",
                                  "network_mode": "host"}),
            {"container_name": "p-fr"})


class WatchTargetTest(unittest.TestCase):
    """
    watch_target() polls the listener file on macOS, and watches the
    directory of the file with native events elsewhere.
    """

    def test_macos_polls_the_file(self) -> None:
        dest = Path("/tmp/multi-test/t-freeradius.txt")
        target, options = watch_target(dest, platform="darwin")
        self.assertEqual(target, dest)
        self.assertTrue(options["force_polling"])

    def test_linux_watches_the_directory(self) -> None:
        dest = Path("/tmp/multi-test/t-freeradius.txt")
        self.assertEqual(watch_target(dest, platform="linux"),
                         (dest.parent, {}))


if __name__ == "__main__":
    unittest.main()
