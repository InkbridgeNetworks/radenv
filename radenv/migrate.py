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
radenv-migrate: rewrite a test file in the radenv 1 format as a radenv 2
test file.  docs/design/v2.md lists the conversion of each part.

To migrate a file: radenv-migrate tests/old.yml -o tests-v2/
"""

import argparse
from pathlib import Path
import re
import sys

import yaml

from radenv import ExitCodes

# The radenv 1 schema, kept here so that the tool works after radenv 2
# drops the radenv 1 parser.
TEST_KEYS = {"timeout", "environment_timeout", "state_order", "states"}
STATE_KEYS = {"description", "host", "verify"}
VERIFY_KEYS = {"timeout", "timeout_mode", "trigger_mode", "triggers"}
PATTERN, RANGE = {"pattern", "regex"}, {"range", "within_range"}
ALL, ANY = {"all", "all_pass"}, {"any", "any_pass"}
NEVER, FIRE = {"fail", "never_fire"}, {"pass", "fire"}
RULES = PATTERN | RANGE | ALL | ANY | NEVER | FIRE | {"code", "json"}


def check_keys(where: str, section: object, known: set[str]) -> dict:
    """
    Check that a radenv 1 section is a map with only known keys.

    Raises:
        ValueError: If the section is not a map, or holds an unknown key.
    """
    if section is None:
        return {}
    if not isinstance(section, dict):
        raise ValueError(f"{where}: expected a map")
    unknown = sorted(set(section) - known)
    if unknown:
        raise ValueError(f"{where}: unknown key {', '.join(map(repr, unknown))}")
    return section


def whole_match(reg_pattern: str) -> str:
    """
    Turn a radenv 1 pattern, which matches from the start of the value,
    into a radenv 2 pattern, which matches the whole value.
    """
    return reg_pattern if reg_pattern.endswith("$") else reg_pattern + ".*"


def literal(name: str) -> str:
    """
    Return a pattern that matches exactly name.
    """
    return name if re.fullmatch(r"[\w-]+", name) else re.escape(name)


def field_path(path: str, field: str) -> str:
    """
    Return the JSONPath of a field below path, quoting a name with a dot.
    """
    return f"{path}.'{field}'" if "." in field else f"{path}.{field}"


def convert_rules(where: str, rules: dict, path: str,
                  conditions: dict) -> str | None:
    """
    Convert the radenv 1 rules of one value into radenv 2 conditions on
    path, and add the conditions to the conditions map.

    Returns:
        str | None: "never" for a fail rule, "fire" for a pass rule, else None.

    Raises:
        ValueError: If a rule is unknown, or two rules collide on one path.
    """
    effect = None
    for name, params in (rules or {}).items():
        name_lower = str(name).lower()
        if name_lower not in RULES:
            raise ValueError(f"{where}: unknown rule {name!r}")
        if name_lower in NEVER:
            effect = "never"
        elif name_lower in FIRE:
            effect = effect or "fire"
        elif name_lower == "json":
            for field, field_rules in (params or {}).items():
                convert_rules(f"{where}: json field {field!r}", field_rules,
                              field_path(path, field), conditions)
        else:
            add_condition(where, conditions, path, name_lower,
                          convert_params(where, name_lower, params))
    return effect


def convert_params(where: str, name: str, params: object) -> object:
    """
    Convert the parameters of one radenv 1 rule.
    """
    if name in PATTERN:
        return whole_match(str((params or {}).get("reg_pattern", "")))
    if name == "code" and isinstance(params, dict) and set(params) == {"block"}:
        return params["block"]
    if name in ALL | ANY:
        inner: dict = {}
        for inner_name, inner_params in (params or {}).items():
            inner_lower = str(inner_name).lower()
            if inner_lower not in RULES - NEVER - FIRE - {"json"}:
                raise ValueError(f"{where}: rule {inner_name!r} inside "
                                 f"{name!r} has no radenv 2 form")
            inner[inner_lower] = convert_params(where, inner_lower, inner_params)
        return inner
    return params


def add_condition(where: str, conditions: dict, path: str, name: str,
                  params: object) -> None:
    """
    Add one rule to the rules of a path.

    Raises:
        ValueError: If the path already has a rule of the same name.
    """
    rules = conditions.setdefault(path, {})
    if name in rules:
        raise ValueError(f"{where}: two {name!r} rules on {path}, "
                         "migrate this trigger by hand")
    rules[name] = params


def shorthand(rules: dict) -> object:
    """
    Write a lone pattern rule as the regular expression on its own.
    """
    if len(rules) == 1 and set(rules) <= PATTERN:
        return next(iter(rules.values()))
    return rules


def convert_triggers(where: str, triggers: object) -> list[dict]:
    """
    Convert the radenv 1 triggers of a state into radenv 2 checks.
    """
    if not isinstance(triggers, list):
        raise ValueError(f"{where}: triggers must be a list")
    checks, names = [], {}
    for entry in triggers:
        if not isinstance(entry, dict) or len(entry) != 1:
            raise ValueError(f"{where}: each trigger must be a single-key map")
        trigger, rules = next(iter(entry.items()))
        names[trigger] = names.get(trigger, 0) + 1
        name = trigger if names[trigger] == 1 else f"{trigger}_{names[trigger]}"

        conditions: dict = {}
        effect = convert_rules(f"{where}: trigger {trigger!r}", rules, "msg",
                               conditions)
        check: dict = {"name": name, "qualifiers": {"trigger": literal(trigger)}}
        if effect == "never":
            check["count"] = 0
        elif conditions:
            check["conditions"] = {path: shorthand(rules)
                                   for path, rules in conditions.items()}
        checks.append(check)
    return checks


def migrate(test: object) -> dict:
    """
    Convert a radenv 1 test into a radenv 2 test.

    Raises:
        ValueError: If the radenv 1 test is malformed.
    """
    test = check_keys("test", test, TEST_KEYS)
    migrated = {key: value for key, value in test.items() if key != "states"}
    states = check_keys("test: states", test.get("states"),
                        set(test.get("states") or {}))

    migrated["states"] = []
    for state_name, state in states.items():
        where = f"state {state_name!r}"
        state = check_keys(where, state, STATE_KEYS)
        verify = check_keys(f"{where}: verify", state.get("verify"), VERIFY_KEYS)

        new_verify = {}
        for key, value in verify.items():
            if key == "trigger_mode":
                new_verify["check_order"] = value
            elif key == "triggers":
                new_verify["checks"] = convert_triggers(where, value)
            else:
                new_verify[key] = value

        new_state = {"name": state_name}
        new_state.update({k: v for k, v in state.items() if k != "verify"})
        if verify:
            new_state["verify"] = new_verify
        migrated["states"].append(new_state)
    return migrated


class Dumper(yaml.SafeDumper):
    """
    Write multi-line text, such as code blocks, as YAML literal blocks.
    """


def represent_text(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


Dumper.add_representer(str, represent_text)


def dump(test: dict) -> str:
    """
    Write a test as YAML, keeping the order of the keys.
    """
    return yaml.dump(test, Dumper=Dumper, sort_keys=False,
                     default_flow_style=False, allow_unicode=True)


def interface() -> None:
    """
    Parse the arguments and migrate each file.
    """
    parser = argparse.ArgumentParser(
        prog="radenv-migrate",
        description="Rewrite radenv 1 test files as radenv 2 test files. "
                    "YAML comments are not kept.")
    parser.add_argument("files", nargs="+", type=Path, help="radenv 1 test files")
    where = parser.add_mutually_exclusive_group()
    where.add_argument("-o", "--output-dir", type=Path,
                       help="Write each migrated file into this directory")
    where.add_argument("--in-place", action="store_true",
                       help="Replace each file with the migrated file")
    args = parser.parse_args()

    code = ExitCodes.SUCCESS
    for source in args.files:
        try:
            text = source.read_text(encoding="utf-8")
            result = dump(migrate(yaml.safe_load(text)))
        except (OSError, yaml.YAMLError, ValueError) as e:
            print(f"radenv-migrate: {source}: {e}", file=sys.stderr)
            code = ExitCodes.GENERAL_EXCEPTION
            continue

        if re.search(r"^\s*#", text, re.MULTILINE):
            print(f"radenv-migrate: {source}: the comments of the file are "
                  "not kept, copy any comments by hand", file=sys.stderr)

        if args.in_place:
            source.write_text(result, encoding="utf-8")
        elif args.output_dir:
            args.output_dir.mkdir(parents=True, exist_ok=True)
            (args.output_dir / source.name).write_text(result, encoding="utf-8")
        else:
            sys.stdout.write(result)
    sys.exit(code)


if __name__ == "__main__":
    interface()
