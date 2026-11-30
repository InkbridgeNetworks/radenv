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
Tools to generate states for testing.
"""

import asyncio
from collections.abc import Callable
import inspect
import logging
import random
from pathlib import Path

import yaml
from radenv.events.event_tools import get_events
from radenv import logging_helper
from radenv.crash_monitor import CrashMonitor
from radenv.states.state import State
from radenv.checks.check import Check
from radenv.Validator import CheckOrder, TimeoutMode


def generate_states(
    loop: asyncio.AbstractEventLoop,
    config: Path | dict,
    test_name: str,
    test_logger: logging.Logger,
    seed: int | None = None,
    monitor: CrashMonitor | None = None,
    report: Callable[[dict], None] | None = None,
    containers: dict[str, str] | None = None,
) -> tuple[float, list[State]]:
    """
    Generate a list of states for testing.

    Args:
        loop (asyncio.AbstractEventLoop): The event loop to use.
        config (Path | dict): Path to the configuration file or a dictionary
          containing the config.
        test_name (str): Name of the test.
        test_logger (logging.Logger): Logger for the test.
        seed (int | None): Seed for randomizing test states.
        monitor (CrashMonitor | None): Passed to actions that take a monitor.
        report (Callable | None): Passed to actions that take report.
            Adds an event to the events of the test.
        containers (dict | None): The container name of each service, which
            the test fills in when it reads the Compose file.

    Returns:
        timeout (float): Timeout for the test.
        environment_timeout (float | None): Setup timeout of the test, or
            None when the test file does not set one.
        states (list[State]): List of State objects created from the configuration.

    Raises:
        ValueError: If the configuration file is invalid.
    """
    try:
        timeout, environment_timeout, state_order, state_configs = parse_test_configs(
            config, test_name, logger=test_logger,
            monitor=monitor, report=report, containers=containers,
        )
    except ValueError as e:
        # TODO: Log the error to the correct logger
        raise ValueError(f"Invalid configuration file: {e}") from e

    states = []
    for state_config in state_configs:
        try:
            state = State(
                name=state_config.get("name", "Unnamed State"),
                timeout_mode=state_config["timeout_mode"],
                check_order=state_config["check_order"],
                description=state_config.get("description", ""),
                actions=state_config.get("actions", []),
                checks=state_config.get("checks", []),
                timeout=state_config.get("timeout", 15),
                loop=loop,
                logger=test_logger,
            )
        except ValueError as e:
            raise ValueError(f"Invalid state '{state_config['name']}': {e}") from e
        states.append(state)

    if state_order in ["random", "unordered", "shuffle"]:
        # Shuffle the states randomly
        if seed is None:
            seed = random.randint(0, 2**32 - 1)

        test_logger.info("Shuffling states with seed: %d", seed)

        # Log to the file logger as well
        file_logger = logging_helper.get_file_logger()
        file_logger.info(
            "Shuffling test %s states with seed: %d", test_name, seed
        )

        random.seed(seed)
        random.shuffle(states)

    return timeout, environment_timeout, states


def check_action(name: str, func: callable, params: dict) -> None:
    """
    Check that an event accepts the parameters of its action.

    Raises:
        ValueError: If a parameter is unexpected or missing.
    """
    signature = inspect.signature(func)
    injected = ("source", "test_name", "monitor", "report", "containers", "logger")
    unexpected = [p for p in params if p not in signature.parameters]
    if unexpected:
        expected = [p for p in signature.parameters if p not in injected]
        raise ValueError(
            f"Action {name}: unexpected parameter "
            f"{', '.join(repr(p) for p in unexpected)}, expected: "
            f"{', '.join(expected)}"
        )

    logger = {"logger": None} if "logger" in signature.parameters else {}
    try:
        signature.bind(**params, **logger)
    except TypeError as e:
        raise ValueError(f"Action {name}: {e}") from e


TEST_KEYS = {"timeout", "environment_timeout", "state_order", "states"}
STATE_KEYS = {"name", "description", "host", "verify"}
VERIFY_KEYS = {"timeout", "timeout_mode", "check_order", "checks"}
CHECK_KEYS = {"name", "qualifiers", "conditions", "count"}
HOST_KEYS = {"actions"}


def check_keys(where: str, config: dict, known: set[str]) -> None:
    """
    Check that a section of a test file holds only keys that radenv reads.
    radenv would otherwise ignore a misspelt key, and run with the default.

    Raises:
        ValueError: If the section holds an unknown key.
    """
    unknown = sorted(set(config) - known)
    if unknown:
        raise ValueError(
            f"{where}: unknown key {', '.join(repr(k) for k in unknown)}, "
            f"expected one of: {', '.join(sorted(known))}"
        )


def parse_checks(where: str, checks: object,
                 logger: logging.Logger) -> list[Check]:
    """
    Compile the checks of a state.

    Raises:
        ValueError: If a check is malformed, naming the state and the check.
    """
    if not isinstance(checks, list):
        raise ValueError(f"{where}: verify: checks must be a list")
    compiled: list[Check] = []
    for check in checks:
        if not isinstance(check, dict) or not isinstance(check.get("name"), str):
            raise ValueError(f"{where}: each check must be a map with a name")
        name = check["name"]
        here = f"{where}: check '{name}'"
        if any(c.name == name for c in compiled):
            raise ValueError(f"{where}: two checks are named '{name}'")
        check_keys(here, check, CHECK_KEYS)
        try:
            compiled.append(Check(name, check.get("qualifiers"),
                                  check.get("conditions"), check.get("count"),
                                  logger))
        except ValueError as e:
            raise ValueError(f"{here}: {e}") from e
    return compiled


def parse_test_configs(
    config: Path | dict, test_name: str, logger: logging.Logger,
    monitor: CrashMonitor | None = None,
    report: Callable[[dict], None] | None = None,
    containers: dict[str, str] | None = None,
) -> tuple[float, str, list[dict]]:
    """
    Parse the test configuration file.

    Args:
        config (Path | dict): Path to the configuration file or a dictionary containing the config.
        test_name (str): Name of the test.
        monitor (CrashMonitor | None): Passed to actions that take a monitor.
        report (Callable | None): Passed to actions that take report.
            Adds an event to the events of the test.
        containers (dict | None): The container name of each service, which
            the test fills in when it reads the Compose file.

    Returns:
        float: Timeout for the test.
        float | None: Setup timeout of the test, or None when the test file
            does not set one.
        str: State order for the test.
        list[dict]: List of state configurations. Each state configuration is a dictionary
            with keys:
            - name (str): Name of the state.
            - description (str): Description of the state.
            - timeout (int): Timeout for the state.
            - timeout_mode (TimeoutMode): Whether the timeout is the longest wait
              for the rules of the state (bound) or the whole run of the state
              (window).
            - actions (list[callable]): List of actions to perform in the state.
            - checks (list[Check]): The checks of the state.

    Raises:
        ValueError: If the configuration file is invalid.
    """

    logger.info("Parsing test configuration file: %s", config)

    # Verify the file exists
    if isinstance(config, Path) and not config.exists():
        logger.error("Configuration file does not exist: %s", config)
        return []

    known_actions = get_events()

    raw_configs = {}

    if isinstance(config, Path):
        with open(config, "r", encoding="utf-8") as f:
            raw_configs = yaml.safe_load(f)
    else:
        raw_configs = config

    check_keys("test", raw_configs, TEST_KEYS)
    timeout: float = raw_configs.get("timeout", 40.0)
    environment_timeout: float | None = raw_configs.get("environment_timeout")
    state_order: str = raw_configs.get("state_order", "sequence")
    if state_order not in ("sequence", "random", "unordered", "shuffle"):
        raise ValueError(f"test: unknown state_order '{state_order}', expected "
                         "one of: random, sequence, shuffle, unordered")
    def container(service: str) -> str:
        """
        Return the container name of a service, from the names that the test
        reads from the Compose file, or the Compose default.
        """
        return (containers or {}).get(service) or f"{test_name}-{service}-1"

    configs = []
    states = raw_configs.get("states", [])
    if not isinstance(states, list):
        raise ValueError("test: states must be a list of states, each with a "
                         "name.  radenv-migrate converts a radenv 1 test")
    seen_states: set[str] = set()
    for state in states:
        if not isinstance(state, dict) or not isinstance(state.get("name"), str):
            raise ValueError("test: each state must be a map with a name")
        state_name = state["name"]
        if state_name in seen_states:
            raise ValueError(f"test: two states are named '{state_name}'")
        seen_states.add(state_name)
        check_keys(f"state '{state_name}'", state, STATE_KEYS)
        check_keys(f"state '{state_name}': verify", state.get("verify", {}),
                   VERIFY_KEYS)
        for host, host_config in state.get("host", {}).items():
            check_keys(f"state '{state_name}': host '{host}'", host_config,
                       HOST_KEYS)
        state_config = {}

        state_config["name"] = state_name
        state_config["description"] = state.get("description", "")
        state_config["timeout"] = state.get("verify", {}).get("timeout", 15)
        state_config["timeout_mode"] = TimeoutMode(
            state.get("verify", {}).get("timeout_mode", TimeoutMode.BOUND.value)
        )
        state_config["check_order"] = CheckOrder(
            state.get("verify", {}).get("check_order",
                                        CheckOrder.UNORDERED.value)
        )
        state_config["checks"] = parse_checks(
            f"state '{state_name}'", state.get("verify", {}).get("checks", []),
            logger)

        # Parse the actions
        actions = []
        for host, host_config in state.get("host", {}).items():
            for action in host_config.get("actions", []):
                action_name = list(action.keys())[0]
                if action_name not in known_actions:
                    raise ValueError(
                        f"state '{state_name}': host '{host}': unknown action "
                        f"'{action_name}', expected one of: "
                        f"{', '.join(sorted(known_actions))}")

                action_func = known_actions[action_name]

                # Build the action with its parameters
                def build_action(func, params, host):
                    accepted = inspect.signature(func).parameters

                    # The container names are known only once the test
                    # reads the Compose file, so the action looks the names
                    # up when the action runs.  These placeholders let
                    # check_action() check the parameters now.
                    if "source" in accepted:
                        params["source"] = container(host)

                    target_service = None
                    if "target" in accepted:
                        if "target" not in params:
                            raise ValueError(
                                f"Action {action_name} requires a target parameter."
                            )
                        target_service = params["target"]
                        params["target"] = container(target_service)

                    # if the function takes the container names, add them
                    if "containers" in accepted:
                        params["containers"] = container

                    # if the function takes a test_name parameter, add it
                    if "test_name" in accepted:
                        params["test_name"] = test_name

                    # if the function takes a monitor parameter, add it
                    if "monitor" in accepted:
                        params["monitor"] = monitor

                    # if the function reports events of its own, add report,
                    # which tags each event with the action and the host
                    if "report" in accepted and report is not None:
                        def tagged(event, host=host):
                            source = {"action": action_name, "service": host,
                                      "container": container(host)}
                            report({**event, "event_source": {
                                **source, **event.get("event_source", {})}})
                        params["report"] = tagged

                    check_action(action_name, func, params)

                    def run(logger=None):
                        current = dict(params)
                        if "source" in accepted:
                            current["source"] = container(host)
                        if target_service is not None:
                            current["target"] = container(target_service)
                        if "logger" in accepted:
                            current["logger"] = logger or logging_helper.get_logger()
                        return func(**current)
                    return run

                action_params = action.get(action_name) or {}
                actions.append(build_action(action_func, action_params, host))

        state_config["actions"] = actions

        configs.append(state_config)
    return timeout, environment_timeout, state_order, configs
