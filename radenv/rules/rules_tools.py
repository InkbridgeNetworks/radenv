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
Tools to build rules from conditions and parameters.
"""

import inspect
import logging
from radenv.rules import rules

from radenv import logging_helper


def check_rule(name: str, params: dict | None) -> None:
    """
    Check that a rule exists and accepts its parameters, including the
    rules inside the fields of a json rule.

    Raises:
        ValueError: If the rule is unknown, or the parameters do not fit it.
    """
    known_rules = rules.rule_methods()
    if name not in known_rules:
        names = sorted(known_rules | rules.control_methods())
        raise ValueError(
            f"unknown rule '{name}', expected one of: {', '.join(names)}"
        )

    signature = inspect.signature(known_rules[name])
    accepted = [p for p in signature.parameters if p not in ("logger", "string")]
    takes_any = any(p.kind is p.VAR_KEYWORD
                    for p in signature.parameters.values())
    unexpected = [p for p in (params or {}) if p not in accepted]
    if unexpected and not takes_any:
        raise ValueError(
            f"rule '{name}': unexpected parameter "
            f"{', '.join(repr(p) for p in unexpected)}, expected: "
            f"{', '.join(accepted)}"
        )

    try:
        signature.bind(**(params or {}), logger=None, string="")
    except TypeError as e:
        raise ValueError(f"rule '{name}': {e}") from e

    if name == "json":
        for field, conditions in (params or {}).items():
            if not isinstance(conditions, dict):
                raise ValueError(
                    f"rule 'json': field '{field}' must map rule names to "
                    "their parameters"
                )
            for condition, condition_params in conditions.items():
                try:
                    check_rule(condition, condition_params)
                except ValueError as e:
                    raise ValueError(f"rule 'json': field '{field}': {e}") from e


def build_rule(
    condition: str, params: dict, logger: logging.Logger
) -> callable:
    """
    Build a rule function that can be used to validate events.

    Args:
        condition (str): The condition to build the rule for.
        params (dict): The parameters for the condition.
        logger (logging.Logger): Logger for debugging.

    Returns:
        callable: A function that takes a string and returns True if the rule passes, False otherwise.
    """
    known_rules = rules.rule_methods()
    controls = rules.control_methods()

    normalized_condition = condition.lower()

    logger.debug("Normalized condition: %s", normalized_condition)

    if normalized_condition not in controls:
        check_rule(normalized_condition, params)

    if normalized_condition in known_rules:
        func = known_rules[normalized_condition]
        rule_params = params

        # TODO: Should the test l
        method = lambda x: func(
            **rule_params, logger=logging_helper.get_logger(), string=x
        )
        method.rule_params = rule_params

        if normalized_condition == "code":
            method.friendly_str = f"{condition.lower()}: code block"
        else:
            method.friendly_str = f"{condition.lower()}: {', '.join(f'{k}={v}' for k, v in rule_params.items())}"

        return method

    if normalized_condition in controls:
        func = controls[normalized_condition]

        methods = []

        for sub_condition in params.keys():
            logger.debug("Sub-condition: %s", sub_condition)
            methods.append(
                build_rule(sub_condition, params[sub_condition], logger)
            )

        logger.debug("Control methods: %s", methods)

        # TODO: Should the test logger be used here?
        method = lambda x: func(
            methods=methods, logger=logging_helper.get_logger(), string=x
        )
        method.rule_params = {"methods": methods}
        method.friendly_str = f"{condition.lower()}: {', '.join(m.friendly_str for m in methods)}"

        return method


def generate_rules_map(state: dict, logger: logging.Logger) -> dict:
    """
    Generate a mapping of triggers to their corresponding validation functions.
    Returns:
        dict: A mapping of triggers to validation functions.

    Raises:
        ValueError: If a rule is unknown or has parameters that do not fit.
    """

    rules_map = {}
    for trigger in state.get("verify", {}).get("triggers", []):
        trigger_name = list(trigger.keys())[0]

        try:
            for condition in list(trigger.get(trigger_name, {})):
                logger.debug("Condition: %s", condition)
                if trigger_name not in rules_map:
                    rules_map[trigger_name] = []
                rules_map[trigger_name].append(
                    build_rule(
                        condition,
                        trigger.get(trigger_name, {}).get(condition, {}),
                        logger,
                    )
                )
                logger.debug(
                    "Added rule for trigger %s: %s", trigger_name, condition
                )
        except ValueError as e:
            raise ValueError(f"trigger '{trigger_name}': {e}") from e
    return rules_map
