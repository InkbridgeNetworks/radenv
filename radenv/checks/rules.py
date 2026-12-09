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
Rules: tests on one value of an event.  A test file names rules under each
path of a check, and radenv compiles the rules when radenv loads the file.
"""

import inspect
import logging
import re
from collections.abc import Callable

from radenv.event import text


class Rule:
    """
    A compiled rule: a test on one value, and a description for results.
    """

    def __init__(self, description: str, test: Callable[[object], bool]) -> None:
        self.description = description
        self.test = test

    def __call__(self, value: object) -> bool:
        return self.test(value)

    def __str__(self) -> str:
        return self.description


def pattern(reg_pattern: str, logger: logging.Logger) -> Rule:
    """
    Pass when the regular expression matches the whole text of the value.
    """
    if not isinstance(reg_pattern, str):
        raise ValueError(f"a regular expression must be text, got "
                         f"{reg_pattern!r}.  Quote the expression")
    try:
        compiled = re.compile(reg_pattern)
    except re.error as e:
        raise ValueError(f"invalid regular expression {reg_pattern!r}: {e}") from e
    return Rule(f"pattern {reg_pattern}",
                lambda value: compiled.fullmatch(text(value)) is not None)


def number(value: object) -> float | None:
    """
    Return the number in a value: a JSON number, text that holds a number,
    or, for a value in the radenv 1 format, the number after the first
    colon.  Return None when the value holds no number.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        for candidate in (value, value.split(":")[1] if ":" in value else None):
            try:
                return float(candidate)
            except (TypeError, ValueError):
                continue
    return None


def within_range(minimum: float, maximum: float, logger: logging.Logger) -> Rule:
    """
    Pass when the value holds a number between minimum and maximum,
    inclusive.
    """
    def test(value: object) -> bool:
        found = number(value)
        return found is not None and minimum <= found <= maximum
    return Rule(f"range {minimum} to {maximum}", test)


def code(block: str, logger: logging.Logger) -> Rule:
    """
    Pass when a block of Python returns true.  The block can use value (the
    parsed value), string (the text of the value), and logger.
    """
    indented = "\n".join(f"    {line}" for line in block.splitlines())
    try:
        compiled = compile(f"def _rule(value, string, logger):\n{indented}",
                           "<code rule>", "exec")
    except SyntaxError as e:
        raise ValueError(f"code block does not compile: {e}") from e
    namespace: dict = {}
    exec(compiled, namespace)
    function = namespace["_rule"]

    def test(value: object) -> bool:
        try:
            return bool(function(value, text(value), logger))
        except Exception as e:
            logger.error("code rule raised %s: %s", type(e).__name__, e)
            return False
    return Rule("code block", test)


def all_pass(rules: dict, logger: logging.Logger) -> Rule:
    """
    Pass when the value satisfies every rule in the map.
    """
    compiled = compile_rules(rules, logger)
    return Rule(f"all of ({', '.join(map(str, compiled))})",
                lambda value: all(rule(value) for rule in compiled))


def any_pass(rules: dict, logger: logging.Logger) -> Rule:
    """
    Pass when the value satisfies at least one rule in the map.
    """
    compiled = compile_rules(rules, logger)
    return Rule(f"any of ({', '.join(map(str, compiled))})",
                lambda value: any(rule(value) for rule in compiled))


RULES: dict[str, Callable[..., Rule]] = {
    "pattern": pattern, "regex": pattern,
    "range": within_range, "within_range": within_range,
    "code": code,
    "all": all_pass, "all_pass": all_pass,
    "any": any_pass, "any_pass": any_pass,
}

# Rules whose parameters are a map of further rules, not keyword arguments.
CONTROL_RULES = {all_pass, any_pass}


def compile_rule(name: str, params: object, logger: logging.Logger) -> Rule:
    """
    Compile one rule from its name and the parameters in the test file.
    A rule with one parameter also accepts the value of that parameter in
    place of a map: `pattern: x` is the same as `pattern: {reg_pattern: x}`.

    Raises:
        ValueError: If the rule is unknown, or the parameters do not fit.
    """
    factory = RULES.get(name)
    if factory is None:
        raise ValueError(f"unknown rule {name!r}, expected one of: "
                         f"{', '.join(sorted(RULES))}")
    if factory in CONTROL_RULES:
        if not isinstance(params, dict) or not params:
            raise ValueError(f"rule {name!r} takes a map of rules")
        return factory(params, logger)
    accepted = [p for p in inspect.signature(factory).parameters if p != "logger"]
    if not isinstance(params, dict):
        if len(accepted) != 1:
            raise ValueError(f"rule {name!r} takes a map of parameters: "
                             f"{', '.join(accepted)}")
        params = {accepted[0]: params}
    unexpected = [p for p in params if p not in accepted]
    missing = [p for p in accepted if p not in params]
    if unexpected or missing:
        problem = (f"unexpected parameter {', '.join(map(repr, unexpected))}"
                   if unexpected else
                   f"missing parameter {', '.join(map(repr, missing))}")
        raise ValueError(f"rule {name!r}: {problem}, expected: "
                         f"{', '.join(accepted)}")
    return factory(**params, logger=logger)


def compile_rules(spec: object, logger: logging.Logger) -> list[Rule]:
    """
    Compile the rules of one path.  A regular expression is the pattern
    rule, and a map names one or more rules with their parameters.

    Raises:
        ValueError: If the rules are malformed.
    """
    if isinstance(spec, str):
        return [pattern(spec, logger)]
    if isinstance(spec, dict) and spec:
        return [compile_rule(name, params, logger)
                for name, params in spec.items()]
    raise ValueError("rules must be a regular expression or a map of rules")
