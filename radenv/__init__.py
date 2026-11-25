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

import enum
from pathlib import Path
import tempfile

# Writable without root on every platform, unlike /var/run.
DEFAULT_LISTENER_DIR = Path(tempfile.gettempdir(), "multi-test")

class ExitCodes(enum.IntEnum):
    """
        Framework exit codes.  A higher code is a worse outcome, and
        worst() relies on that order.
    """
    SUCCESS = 0
    VALIDATION_FAILURE = 1
    TIMEOUT = 2
    GENERAL_EXCEPTION = 3

    @classmethod
    def worst(cls, codes: list["ExitCodes"]) -> "ExitCodes":
        """
        Combine the exit codes of several tests or runs into one exit code.

        Args:
            codes (list[ExitCodes]): The exit code of each test or run.

        Returns:
            ExitCodes: The highest code, as an ExitCodes member, or
            SUCCESS when codes is empty.
        """
        return cls(max(codes, default=cls.SUCCESS))
