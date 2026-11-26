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
Tests for how radenv-config turns fixtures into a Compose file.
"""

import unittest

from radenv.config_builder import _parse_config


class ParseConfigTest(unittest.TestCase):
    """
    The hosts of the fixtures become the services, and the other keys of
    the fixtures stay top-level Compose keys.
    """

    def test_networks_are_kept(self) -> None:
        for order in (["networks", "hosts"], ["hosts", "networks"]):
            with self.subTest(order=order):
                parts = {"networks": {"default": {"name": "n"}},
                         "hosts": {"a": {"image": "busybox"}}}
                compose, tests = _parse_config(
                    {"fixtures": {key: parts[key] for key in order},
                     "timeout": 5})
                self.assertEqual(compose["networks"], {"default": {"name": "n"}})
                self.assertEqual(set(compose["services"]), {"a"})
                self.assertEqual(tests, {"timeout": 5})


if __name__ == "__main__":
    unittest.main()
