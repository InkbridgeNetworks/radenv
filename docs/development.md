# Development

This page is for developers who change radenv. `docs/design/v2.md` records the design of radenv 2 and the reasons for the design.

## Add a rule

Add a function to `radenv/checks/rules.py`, then add the function to `RULES` under one or more names. The function takes the parameters of the rule as keyword arguments, plus `logger`, and returns a `Rule`: a description for the results, and a test that returns true when a value satisfies the rule. radenv calls the function when radenv loads the test file, so raise `ValueError` for a parameter that the rule cannot use:

```
def equals(expected: str, logger: logging.Logger) -> Rule:
    return Rule(f"equals {expected}", lambda value: text(value) == expected)

RULES.update({"equals": equals})
```

radenv reads the signature of the function to check the parameters of the rule in each test file.

## Add an action

Add a function to a module in `radenv/events/`. Then add the function to `EVENTS_MAP` of the module under one or more names. Create a module when no module fits the action. radenv passes the parameters from the test file as keyword arguments, and adds the arguments below when the function accepts them:

| Argument | Value |
|----------|-------|
| `source` | The name of the container that the state lists the action under. |
| `target` | The `target` parameter, changed from a service name to the name of the container. |
| `test_name` | The project name of the test. |
| `monitor` | The crash monitor, which runs background commands. |
| `report` | A function that adds an event to the events of the test. radenv adds `event_source` to the event, with the action, the service, and the container. |
| `logger` | The logger of the test. |

```
def echo(text: str, source: ValidContainer, logger: logging.Logger) -> None:
    docker.execute(source, ["bash", "-c", f"echo {text}"])

EVENTS_MAP.update({"echo": echo})
```

## Unit tests

Run `python -m unittest discover -s unit_tests -t .` from the repository root. The unit tests do not need Docker.
