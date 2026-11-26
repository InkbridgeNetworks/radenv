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
Validator object
"""

import asyncio
import copy
from enum import Enum
import logging

from termcolor import colored

from radenv.rules.rules import SingleRuleFailure
from radenv import logging_helper
from radenv.event import text


class MissingRuleError(Exception):
    """
    Exception raised when a rule is missing for a given attribute.
    """

    def __init__(self, attribute: str) -> None:
        super().__init__(f"No rules defined for attribute: {attribute}")
        self.attribute = attribute


class TimeoutMode(Enum):
    """
    Whether the timeout of a state is the longest wait for the rules of
    the state, or the whole run of the state.
    """

    #  The state completes when every rule that requires a trigger to fire
    #  has matched.  The timeout is the longest time that the state waits
    #  for the rules to match.
    BOUND = "bound"
    #  The state runs for the whole timeout, so the state checks a rule
    #  that requires a trigger never to fire over the whole timeout.
    WINDOW = "window"


class TriggerMode(Enum):
    """
    Whether the triggers of a state may first fire in any order, or must
    first fire in the order that the test lists them.
    """

    UNORDERED = "unordered"
    ORDERED = "ordered"


class Validator:
    """
    Validator class that will take care of all of the trigger validation
    """

    def __init__(
        self,
        rules_map: dict,
        timeout_mode: TimeoutMode,
        state_completed: asyncio.Future,
        logger: logging.Logger = logging_helper.get_logger(),
        trigger_mode: TriggerMode = TriggerMode.UNORDERED,
    ) -> None:
        self.__rules_map = rules_map
        if trigger_mode is TriggerMode.ORDERED:
            self.__rules_map = self.__add_order_rules(rules_map)
        self.__rules_tracking = copy.deepcopy(self.__rules_map)
        self.__passed_rules = {}
        self.__failed_rules = {}
        #
        #  Capture every value we actually validated per attribute,
        #  so when a rule fails (or never matches because the value
        #  never arrived) the result string can show what we DID see
        #  alongside what we wanted.
        #
        self.__seen_values: dict[str, list[str]] = {}
        #
        #  The rules that the state still waits on, as (trigger, rule)
        #  pairs.  The constructor adds every rule that requires a trigger
        #  to fire, and validate() removes it once a value passes or fails it.
        #
        self.__pending_rules: set[tuple[str, str]] = set()
        # Rules that a value failed, which no later value can pass.
        self.__violated_rules: set[tuple[str, str]] = set()
        absence_rules: list[str] = []

        for key in self.__rules_map.keys():
            for rule in self.__rules_map[key]:
                if rule.friendly_str.startswith(
                    "never_fire"
                ) or rule.friendly_str.startswith("fail"):
                    if key not in self.__passed_rules:
                        self.__passed_rules[key] = []
                    self.__passed_rules[key].append(rule.friendly_str)
                    absence_rules.append(f"{key}: {rule.friendly_str}")
                else:
                    if key not in self.__failed_rules:
                        self.__failed_rules[key] = []
                    self.__failed_rules[key].append(rule.friendly_str)
                    self.__pending_rules.add((key, rule.friendly_str))

        #
        #  A bound state completes when __pending_rules is empty.  The set
        #  must therefore hold at least one rule at the start.  A rule that
        #  requires a trigger never to fire would also go unchecked once the
        #  set empties, so a bound state rejects never_fire and fail rules.
        #
        if timeout_mode is TimeoutMode.BOUND:
            if not self.__pending_rules:
                raise ValueError(
                    "timeout_mode: bound waits for the rules that require a"
                    " trigger to fire, and the state does not define such a"
                    " rule. Set timeout_mode: window to run the state for the"
                    " whole timeout"
                )
            if absence_rules:
                raise ValueError(
                    "timeout_mode: bound completes the state once every rule"
                    " that requires a trigger to fire has passed or failed,"
                    " so the"
                    " state does not check a never_fire or fail rule. Set"
                    " timeout_mode: window. Affected rules:"
                    f" {', '.join(absence_rules)}"
                )

        self.__timeout_mode = timeout_mode
        self.__state_completed = state_completed
        self.__logger = logger

    def __add_order_rules(self, rules_map: dict) -> dict:
        """
        Return a copy of rules_map in which each trigger, after the first,
        has a rule that passes when every earlier trigger has fired.  The
        order is the order of the test file.  Triggers with only never_fire
        or fail rules are left out of the order, since they must not fire.

        Args:
            rules_map (dict): The rules of each trigger, in file order.

        Returns:
            dict: The rules of each trigger, with the order rules added.
        """
        ordered = [
            trigger for trigger, rules in rules_map.items()
            if not all(rule.friendly_str.startswith(("never_fire", "fail"))
                       for rule in rules)
        ]
        with_order = {trigger: list(rules)
                      for trigger, rules in rules_map.items()}
        for position, trigger in enumerate(ordered[1:], start=1):
            earlier = ordered[:position]

            def order_rule(_string: str, earlier=earlier) -> bool:
                return all(t in self.__seen_values for t in earlier)

            order_rule.friendly_str = f"order: after {', '.join(earlier)}"
            with_order[trigger].append(order_rule)
        return with_order

    @property
    def satisfied(self) -> bool:
        """
        Whether every rule that requires a trigger to fire has passed or failed.

        Returns:
            bool: True when __pending_rules is empty.
        """
        return not self.__pending_rules

    @property
    def unmatched_rules(self) -> dict:
        """
        Get the rules that have not been matched.

        Returns:
            dict: A dictionary of unmatched rules.
        """
        return self.__rules_tracking

    def get_results_str(self, detailed: bool = False) -> str:
        """
        Get a string representation of the validation results.

        Args:
            detailed (bool, optional): Whether to include matched rules in the output.
                Defaults to False.

        Returns:
            str: A string representation of the results.
        """
        header = "Validation Results"
        detailed_tag = " (Detailed)" if detailed else ""
        header += detailed_tag + "\n"
        result_str = "\n"
        result_str += "-" * (len(header) - 1) + "\n"
        result_str += header
        result_str += "-" * (len(header) - 1) + "\n"

        total = 0
        matched = 0
        for key, value in self.__passed_rules.items():
            key_color = "green"

            if key in self.__failed_rules:
                key_color = "red"

                if len(self.__failed_rules[key]) < len(self.__rules_map[key]):
                    key_color = "yellow"

            total += len(self.__rules_map[key])
            matched += len(value)

            if detailed:
                result_str += f"{colored(key, key_color)}:\n"
                for v in value:
                    result_str += f"{' ' * 4}{colored(v, 'green')}\n"
                if key in self.__failed_rules:
                    for v in self.__failed_rules[key]:
                        result_str += f"{' ' * 4}{colored(v, 'red')}\n"
            else:
                result_str += f"{colored(key, key_color)}: {colored(f'{len(value)}/{len(self.__rules_map[key])}', key_color)}\n"

        for key, values in self.__failed_rules.items():
            if key not in self.__passed_rules:
                key_color = "red"
                total += len(self.__rules_map[key])

                result_str += f"{colored(key, key_color)}:\n"
                result_str += f"{' ' * 4}expected:\n"
                for v in values:
                    result_str += f"{' ' * 8}{colored(v, 'red')}\n"
                #
                #  Surface what the validator actually observed so
                #  the operator can see a FAIL vs a never-fired line,
                #  or a field that just didn't match the pattern.
                #
                seen = self.__seen_values.get(key, [])
                if seen:
                    result_str += f"{' ' * 4}received ({len(seen)} event(s)):\n"
                    for s in seen:
                        result_str += f"{' ' * 8}{colored(s, 'yellow')}\n"
                else:
                    result_str += f"{' ' * 4}received: {colored('<no events with this trigger seen>', 'yellow')}\n"

        result_str += "-" * (len(header) - 1) + "\n"
        result_str += f"Matched: {colored(matched, 'green') if matched > 0 else matched} / {total} "
        result_str += f"(Failures: {colored(total - matched, 'red') if total - matched > 0 else total - matched})\n"
        result_str += "-" * (len(header) - 1) + "\n"

        return result_str

    def has_failures(self) -> bool:
        """
        Returns True if any validation failures have been recorded.
        """
        return bool(self.__failed_rules)

    def validate(self, attribute: str, value: str) -> bool:
        """
        Check a value of a trigger against every rule of the trigger.

        A rule passes while every value of its trigger satisfies it.  The
        first value that does not satisfy the rule fails the rule for the
        rest of the state.

        Args:
            attribute (str): The trigger.
            value (str): The value of the trigger.

        Returns:
            bool: True if the value satisfies every rule of the trigger.

        Raises:
            MissingRuleError: If there are no rules defined for the given attribute.
        """
        if attribute not in self.__rules_map:
            self.__logger.debug(
                "No validation rules for attribute: %s", attribute
            )
            raise MissingRuleError(attribute)

        self.__seen_values.setdefault(attribute, []).append(value)

        self.__logger.debug(
            "Validating attribute: %s, value: %s", attribute, value
        )
        all_passed = True
        for rule in self.__rules_map[attribute]:
            name = rule.friendly_str
            try:
                passed = rule(value)
            except SingleRuleFailure as e:
                self.__logger.debug("Rule %s failed: %s", name, e)
                passed = False

            if not passed:
                all_passed = False
                self.__violated_rules.add((attribute, name))
                self.__move(self.__passed_rules, self.__failed_rules,
                            attribute, name)
            elif (attribute, name) not in self.__violated_rules:
                self.__move(self.__failed_rules, self.__passed_rules,
                            attribute, name)
            self.__pending_rules.discard((attribute, name))

        return all_passed

    @staticmethod
    def __move(source: dict, destination: dict, attribute: str,
               name: str) -> None:
        """
        Move a rule name of a trigger from source to destination.
        """
        if name in source.get(attribute, []):
            source[attribute].remove(name)
            if not source[attribute]:
                del source[attribute]
        if name not in destination.setdefault(attribute, []):
            destination[attribute].append(name)

    async def start_validating(self, msg_queue: asyncio.Queue) -> None:
        """
        Start validating events from the msg_queue.

        Args:
            msg_queue (asyncio.Queue): The msg_queue to get messages from.
        """
        while not self.__state_completed.done():
            try:
                msg = await asyncio.wait_for(msg_queue.get(), timeout=None)
                trigger, value = msg["trigger"], text(msg.get("msg", ""))
                self.__logger.debug(
                    "Validating message with trigger: %s and value: %s",
                    trigger,
                    value,
                )
                try:
                    result = self.validate(trigger, value)

                    self.__logger.debug(
                        "Message validation result: %s",
                        colored(
                            "PASSED" if result else "FAILED",
                            "green" if result else "red",
                        ),
                    )
                except MissingRuleError as e:
                    self.__logger.debug(
                        "Message validation skipped (no rules): %s", e
                    )
                    continue

                #
                #  A bound state does not wait for anything once
                #  __pending_rules is empty, so the validator completes the
                #  state now rather than at the timeout.  The timeout can fire
                #  while the validator task waits on the queue, so
                #  __state_completed may already hold a result.
                #
                if (
                    self.__timeout_mode is TimeoutMode.BOUND
                    and self.satisfied
                    and not self.__state_completed.done()
                ):
                    self.__logger.info(
                        "Completing the state, every rule that requires a"
                        " trigger to fire has passed or failed"
                    )
                    self.__state_completed.set_result(True)
            except asyncio.TimeoutError:
                continue

        self.__logger.debug("Validator finished processing messages.")
