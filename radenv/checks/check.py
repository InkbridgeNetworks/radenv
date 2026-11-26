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
A check selects the events of a state with qualifiers, tests each selected
event with conditions, and counts the selected events.
"""

from dataclasses import dataclass, field
import logging

from jsonpath_ng.ext import parse as parse_jsonpath

from radenv.checks.rules import Rule, compile_rules
from radenv.event import text


class Path:
    """
    A JSONPath into an event, with the rules that each selected value must
    satisfy.
    """

    def __init__(self, path: str, spec: object, logger: logging.Logger) -> None:
        self.path = path
        try:
            self.expression = parse_jsonpath(path)
        except Exception as e:
            raise ValueError(f"invalid path {path!r}: {e}") from e
        try:
            self.rules: list[Rule] = compile_rules(spec, logger)
        except ValueError as e:
            raise ValueError(f"path {path!r}: {e}") from e

    def select(self, event: dict) -> list:
        """
        Return the values that the path selects in the event.
        """
        return [match.value for match in self.expression.find(event)]

    def satisfied(self, values: list) -> bool:
        """
        Return whether the path selected a value, and every value satisfies
        every rule.
        """
        return bool(values) and all(rule(value) for value in values
                                    for rule in self.rules)

    def __str__(self) -> str:
        return f"{self.path}: {', '.join(map(str, self.rules))}"


def parse_count(count: object) -> tuple[int, int | None]:
    """
    Return the minimum and maximum of a count.  No count means at least one
    event, a number n means exactly n, and a map holds minimum, maximum, or
    both.  A missing minimum is 0, and a missing maximum has no limit.

    Raises:
        ValueError: If the count is malformed.
    """
    def whole(value: object) -> bool:
        return isinstance(value, int) and not isinstance(value, bool) and value >= 0

    if count is None:
        return 1, None
    if whole(count):
        return count, count
    if isinstance(count, dict) and count and set(count) <= {"minimum", "maximum"}:
        minimum, maximum = count.get("minimum", 0), count.get("maximum")
        if whole(minimum) and (maximum is None or whole(maximum)):
            if maximum is None or minimum <= maximum:
                return minimum, maximum
    raise ValueError("count must be a whole number, or a map with minimum, "
                     "maximum, or both, with minimum no more than maximum")


@dataclass
class Failure:
    """
    Why a check failed: a condition that an event failed, or a problem with
    the count or the order.
    """

    reason: str
    received: list[str] = field(default_factory=list)


class Check:
    """
    One thing that a state verifies about the events of the state.
    """

    def __init__(self, name: str, qualifiers: dict, conditions: dict | None,
                 count: object, logger: logging.Logger) -> None:
        if not isinstance(qualifiers, dict) or not qualifiers:
            raise ValueError("qualifiers must be a map with at least one path")
        if conditions is not None and not isinstance(conditions, dict):
            raise ValueError("conditions must be a map of paths")
        self.name = name
        self.qualifiers = [Path(p, spec, logger) for p, spec in qualifiers.items()]
        self.conditions = [Path(p, spec, logger)
                           for p, spec in (conditions or {}).items()]
        self.minimum, self.maximum = parse_count(count)

        self.count = 0
        self.events: list[dict] = []
        self.failures: list[Failure] = []
        # The arrival number of the first selected event, for check_order.
        self.first_event: int | None = None

    def qualifies(self, event: dict) -> bool:
        """
        Return whether the event belongs to the check.
        """
        return all(path.satisfied(path.select(event)) for path in self.qualifiers)

    def apply(self, event: dict, arrival: int) -> None:
        """
        Count a selected event, and record each condition that it fails.
        """
        self.count += 1
        self.events.append(event)
        if self.first_event is None:
            self.first_event = arrival
        for path in self.conditions:
            values = path.select(event)
            if not path.satisfied(values):
                self.failures.append(Failure(
                    f"{path}", [text(v) for v in values] or ["<no value>"]))
        if self.maximum is not None and self.count == self.maximum + 1:
            noun = "event" if self.maximum == 1 else "events"
            self.failures.append(Failure(
                f"expected at most {self.maximum} {noun}"))

    def fail(self, reason: str) -> None:
        """
        Fail the check for a reason outside the conditions, such as order.
        """
        self.failures.append(Failure(reason))

    @property
    def settled(self) -> bool:
        """
        Whether no later event can change the result of the check.
        """
        return bool(self.failures) or (self.maximum is None
                                       and self.count >= self.minimum)

    @property
    def passed(self) -> bool:
        """
        Whether the check passes, if the state ended now.
        """
        return not self.failures and self.count >= self.minimum

    def expected_count(self) -> str:
        """
        Describe the count that the check expects.
        """
        if self.maximum is None:
            return f"at least {self.minimum}"
        if self.minimum == self.maximum:
            return f"exactly {self.minimum}"
        return f"{self.minimum} to {self.maximum}"
