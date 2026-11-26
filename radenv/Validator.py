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
The validator applies the events of a state to the checks of the state.
"""

import asyncio
from enum import Enum
import logging

from termcolor import colored

from radenv import logging_helper
from radenv.checks.check import Check


class TimeoutMode(Enum):
    """
    Whether the timeout of a state is the longest wait for the checks of the
    state, or the whole run of the state.
    """

    #  The state completes when every check is settled.  The timeout is the
    #  longest time that the state waits for the checks to settle.
    BOUND = "bound"
    #  The state runs for the whole timeout.
    WINDOW = "window"


class CheckOrder(Enum):
    """
    Whether the checks of a state may see their first events in any order,
    or must see them in the order that the test lists the checks.
    """

    UNORDERED = "unordered"
    ORDERED = "ordered"


class Validator:
    """
    Applies each event of a state to every check of the state, and reports
    the result of each check.
    """

    def __init__(
        self,
        checks: list[Check],
        timeout_mode: TimeoutMode,
        state_completed: asyncio.Future,
        logger: logging.Logger = logging_helper.get_logger(),
        check_order: CheckOrder = CheckOrder.UNORDERED,
    ) -> None:
        self.checks = checks
        self.timeout_mode = timeout_mode
        self.check_order = check_order
        self.state_completed = state_completed
        self.logger = logger

        self.arrivals = 0
        # A check that can pass without an event takes no part in the order.
        self.ordered = [check for check in checks if check.minimum > 0]

    def validate(self, event: dict) -> None:
        """
        Apply one event to every check that the event qualifies for.
        """
        self.arrivals += 1
        for check in self.checks:
            if not check.qualifies(event):
                continue
            first = check.first_event is None
            check.apply(event, self.arrivals)
            if first and self.check_order is CheckOrder.ORDERED:
                self.check_position(check)

    def check_position(self, check: Check) -> None:
        """
        Fail a check whose first event arrived before the first event of an
        earlier check.
        """
        if check not in self.ordered:
            return
        earlier = self.ordered[:self.ordered.index(check)]
        missing = [c.name for c in earlier if c.first_event is None]
        if missing:
            check.fail(f"first event arrived before the first event of "
                       f"{', '.join(missing)}")

    @property
    def satisfied(self) -> bool:
        """
        Whether every check of the state is settled.
        """
        return bool(self.checks) and all(check.settled for check in self.checks)

    def has_failures(self) -> bool:
        """
        Whether any check fails, if the state ended now.
        """
        return not all(check.passed for check in self.checks)

    async def start_validating(self, queue: asyncio.Queue) -> None:
        """
        Apply events from the queue until the state completes.  A bound state
        completes as soon as every check is settled.
        """
        while not self.state_completed.done():
            event = await queue.get()
            self.logger.debug("Validating event: %s", event)
            self.validate(event)

            #  The timeout can fire while the validator waits on the queue,
            #  so state_completed may already hold a result.
            if (self.timeout_mode is TimeoutMode.BOUND and self.satisfied
                    and not self.state_completed.done()):
                self.logger.info("Completing the state, every check is settled")
                self.state_completed.set_result(True)

        self.logger.debug("Validator finished processing events.")

    def get_results_str(self, detailed: bool = False) -> str:
        """
        Describe the result of each check, and the totals.

        Args:
            detailed (bool): Also describe the checks that passed.
        """
        header = "Validation Results" + (" (Detailed)" if detailed else "")
        rule = "-" * len(header) + "\n"
        lines = ["\n", rule, header + "\n", rule]

        passed = 0
        for check in self.checks:
            received = f"{check.count} event{'' if check.count == 1 else 's'}"
            if check.passed:
                passed += 1
                if detailed:
                    lines.append(f"{colored(check.name, 'green')}: passed, "
                                 f"{received}\n")
                continue

            lines.append(f"{colored(check.name, 'red')}: failed\n")
            if check.count < check.minimum:
                noun = "event" if check.minimum == 1 else "events"
                lines.append(f"    expected {check.expected_count()} {noun}, "
                             f"received {check.count}\n")
            for failure in check.failures:
                lines.append(f"    {colored(failure.reason, 'red')}\n")
                for value in failure.received:
                    lines.append(f"        received: {colored(value, 'yellow')}\n")

        total = len(self.checks)
        failures = total - passed
        lines.append(rule)
        lines.append(f"Passed: {colored(passed, 'green') if passed else passed} "
                     f"/ {total} (Failures: "
                     f"{colored(failures, 'red') if failures else failures})\n")
        lines.append(rule)
        return "".join(lines)
