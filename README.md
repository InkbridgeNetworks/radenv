# radenv

radenv tests FreeRADIUS servers that run in Docker containers. For each test, radenv starts a group of containers from a Docker Compose file, runs the states of the test in order, and checks the triggers that FreeRADIUS fires in each state.

A test run uses three inputs:

1. An environment: a Docker Compose file in `environments/` that describes the containers.
2. A test file: a YAML file in `tests/` that lists the states. Each state lists the actions to run on the containers, and the rules that the triggers must satisfy.
3. Data: the files in `data/` that the environments mount into the containers, for example the FreeRADIUS configuration in `data/freeradius/default/`.

FreeRADIUS reports each trigger to radenv through the `linelog` module. FreeRADIUS writes one line for each trigger. The line holds the name of the trigger followed by a value, for example `request_sent sql request sent: 5`. radenv checks the value (`sql request sent: 5`) against the rules for the trigger (`request_sent`).

# Install

## From PyPI

Install the `radenv` package from https://pypi.inkbridge.io/radenv. The package installs three commands:

- `radenv` runs tests.
- `radenv-config` renders a Jinja2 template into an environment file and a test file.
- `radenv-setup` creates the `environments/`, `tests/`, and `data/` directories.

## From source

1. Clone this repository.
2. Run `make configure` to create a Python virtual environment in `.venv` and install the dependencies.
3. Run `source .venv/bin/activate` to activate the virtual environment.

## Build the FreeRADIUS image

The sample environments run FreeRADIUS from the image `freeradius4-radenv/ubuntu24:latest`. To build the image:

1. Change to a clone of the FreeRADIUS server repository.
2. Run `make docker.radenv.ubuntu24`.

To run the environments against another image, set `FREERADIUS_IMAGE` to the image name before running radenv.

# Run tests

Run `radenv` with a test file and an environment file:

```
radenv -v --compose environments/mysql-environment.yml -t tests/pass-builtin-rules.yml
```

From a source checkout, run `make test-framework -- <ARGS>` instead of `radenv`:

```
make test-framework -- -v -t tests/pass-builtin-rules.yml
```

`--compose` and `-t` each accept a file or a directory. radenv runs every test file against every environment file, and runs all of the pairs at the same time. Each pair runs in a separate Docker Compose project, named `<test>-<environment>`. For example, `tests/pass-code-rule.yml` and `environments/use-files.yml` run in the project `pass-code-rule-use-files`.

## Exit codes

When several tests run, radenv exits with the highest code of all the tests.

| Code | Meaning |
|------|---------|
| 0 | Every rule passed. |
| 1 | A rule failed, a container or background command failed, or the data directory does not exist. |
| 2 | A test ran longer than `timeout`, or the setup of a test ran longer than `environment_timeout` or `--setup-timeout`. |
| 3 | radenv failed for another reason, for example an invalid test file. |

## Command arguments

| Argument | Description |
|----------|-------------|
| `-h`, `--help` | Show the help text. |
| `--compose` | The environment file, or a directory of environment files. Defaults to `environments/`. |
| `-t`, `--test` | The test file, or a directory of test files. Defaults to `tests/`. |
| `-c`, `--config` | A YAML or Jinja2 file that holds test configuration, environment configuration, or both. |
| `-d`, `--data` | The data directory. Defaults to `$DATA_PATH`, or to `data/` when `DATA_PATH` is not set. |
| `--listener-dir` | The directory for the listener sockets or files. Defaults to `multi-test` in the system temporary directory, for example `/tmp/multi-test`. |
| `--use-files` | Read triggers from a file instead of a unix socket. See [Listeners](#listeners). |
| `--log-dir` | The directory for the container logs. Defaults to `logs/`. |
| `--enable-container-logs`, `--no-enable-container-logs` | Write the output of each container to `<log-dir>/<container>.log`. Defaults to on. A failed `docker compose up` always writes the container logs. |
| `--setup-timeout` | The longest time, in seconds, that the setup of a test may take, not counting image builds. Defaults to 300. `environment_timeout` in a test file overrides the flag for the test. |
| `--project-name` | The Docker Compose project name. Defaults to `<test>-<environment>`. |
| `--force-build` | Build the images of the environment even when the images exist. |
| `--filter` | Show only the log lines of the named tests. Takes a comma-separated list of test names. |
| `-o`, `--output` | The file for the test summaries. Defaults to `multi_server_test.log`. |
| `-s`, `--seed` | The seed for shuffling the states of a test. |
| `-v`, `--verbose` | Log more detail. Repeat the flag for more detail. |
| `-x`, `--debug` | Log debug output. |

# Write an environment

An environment is a Docker Compose file. The Compose file can use the variables below:

| Variable | Value |
|----------|-------|
| `DATA_PATH` | The data directory. |
| `LISTENER_DIR` | The listener directory. |
| `TEST_LOGGER_CONFIG` | The file name of the `linelog` configuration for the listener, in `data/freeradius/utils/`. |
| `COMPOSE_PROJECT_NAME` | The project name of the test, for example `pass-code-rule-use-files`. |
| `FREERADIUS_IMAGE` | The FreeRADIUS image, when you set the variable. |

The files in `environments/` are working examples.

## Listeners

radenv reads the triggers from a listener in `LISTENER_DIR`. Each test has one listener, named after the project of the test:

- By default, the listener is a unix socket, `<project>.sock`.
- With `--use-files`, the listener is a file, `<project>.txt`. Use `--use-files` when the containers cannot reach a unix socket on the host, for example with Docker Desktop on macOS.

Each FreeRADIUS container needs three things to write to the listener:

1. The listener directory, mounted at `/var/run/multi-server/`.
2. The `linelog_test_framework` module, from `data/freeradius/utils/${TEST_LOGGER_CONFIG}`, mounted and enabled.
3. The environment variable `TEST_PROJECT_NAME`, set to the project name. The `linelog` configuration names the listener after `TEST_PROJECT_NAME`.

For example:

```
volumes:
- ${DATA_PATH}/freeradius/utils/${TEST_LOGGER_CONFIG}:/etc/raddb/mods-available/linelog_test_framework
- ${LISTENER_DIR}/:/var/run/multi-server/
entrypoint:
- bash
- -c
- |
  export TEST_PROJECT_NAME=${COMPOSE_PROJECT_NAME} && \
  ln -sf /etc/raddb/mods-available/linelog_test_framework /etc/raddb/mods-enabled/linelog_test_framework && \
  exec /docker-entrypoint.sh "$@"
```

In a trigger, call `%linelog_test_framework()` to write a line to the listener:

```
request_sent = %linelog_test_framework("request_sent ${....:name} request sent")
```

## The test subnet

Because Docker Compose picks a random subnet for each project, `clients.conf` cannot name the subnet of the clients in advance. The script `data/freeradius/env-setup.sh` finds the subnet of the container and exports the subnet as `TEST_SUBNET`. FreeRADIUS can then read the subnet with `ipaddr = $ENV{TEST_SUBNET}`. The script also installs `iproute2`, which the `packet_loss` action needs. Mount the script and source the script in the entrypoint:

```
volumes:
- ${DATA_PATH}/freeradius/env-setup.sh:/tmp/env-setup.sh
entrypoint:
- bash
- -c
- |
  apt-get update && \
  source /tmp/env-setup.sh && \
  exec /docker-entrypoint.sh "$@"
```

## Healthchecks

radenv waits until each container with a healthcheck reports healthy, then runs the first state. The wait counts towards `--setup-timeout`. Without a healthcheck, the first state can start before FreeRADIUS is ready, and FreeRADIUS does not receive the first request.

In the sample environments, the healthcheck checks that FreeRADIUS has bound UDP port 1812 (`0714` in hex). Do not use a request to FreeRADIUS, such as Status-Server, as a healthcheck. A request fires the triggers that the tests count.

```
healthcheck:
  test: ["CMD-SHELL", "grep -qs ':0714 ' /proc/net/udp /proc/net/udp6"]
  interval: 2s
  timeout: 5s
  retries: 10
  start_period: 30s
```

## Crashes

radenv stops a test as soon as one of the conditions below happens:

1. A container exits with a code other than 0.
2. A container starts a second time. Because a restart policy hides the exit of the container, radenv treats the restart as a failure.
3. A background command exits with a code other than 0. See the `detach` parameter of the `command` action.

radenv reports the failure and exits with code 1. A container that exits with code 0 is not a failure, because FreeRADIUS exits with code 0 when a load generator (`proto_load`) finishes.

# Write a test

A test is a YAML file. The example below sends one Access-Request. The test passes when FreeRADIUS reports that the `sql` module sent a request, and the number in the report is between 4 and 10:

```
timeout: 40
state_order: sequence
states:
  state_1:
    description: Basic access-request test
    host:
      radius-client:
        actions:
        - access_request:
            target: freeradius
            secret: testing123
            username: testuser
            password: testpass
    verify:
      timeout: 15
      timeout_mode: bound
      triggers:
      - request_sent:
          all:
            pattern:
              reg_pattern: (\w+) request sent
            range:
              minimum: 4
              maximum: 10
```

| Key | Description |
|-----|-------------|
| `timeout` | The longest time, in seconds, that the states of the test may run. |
| `environment_timeout` | The longest time, in seconds, that the setup of the test may take, not counting image builds. Overrides `--setup-timeout` for the test. |
| `state_order` | `sequence` runs the states in the order of the file. `random`, `unordered`, and `shuffle` run the states in a random order. `--seed` sets the seed of the order. Defaults to `sequence`. |
| `states` | The states of the test, by name. |
| `description` | A description of the state, for the logs. |
| `host` | The actions to run, under the service name of the container that runs the actions. |
| `verify.timeout` | The longest time, in seconds, that the state may run. Defaults to 15. |
| `verify.timeout_mode` | See [Timeout modes](#timeout-modes). Defaults to `bound`. |
| `verify.trigger_mode` | See [Trigger modes](#trigger-modes). Defaults to `unordered`. |
| `verify.triggers` | A list of triggers, each with the rules that the values of the trigger must satisfy. |

radenv checks every test file when radenv loads the file, before radenv starts any container. An unknown key, an unknown action, an unknown rule, or a parameter that an action or a rule does not accept stops radenv with exit code 3. The error names the state, the trigger, and the parameter.

The files in `tests/` are working examples. A test named `pass-*` passes on every sample environment, and a test named `fail-*` fails on every sample environment.

## Actions

radenv runs the actions of a state in the order of the file, on the container that `host` names. When an action fails, radenv stops the test with exit code 3. The other tests of the run carry on.

| Action | Parameters | What the action does |
|--------|------------|-------------|
| `access_request`, `radius_request` | `target`, `secret`, `username`, `password` | Runs `radtest` to send an Access-Request to the service that `target` names. See [The reply to an Access-Request](#the-reply-to-an-access-request). |
| `command`, `run_command`, `execute_command` | `command`, `detach` | Runs `command` with bash. In the command, `${service}` becomes the container name of the service. With `detach: true`, the command runs in the background, and radenv stops the test if the command exits with a code other than 0. |
| `code` | `block` | Runs a block of Python on the machine that runs radenv. The block can use `logger` and `source` (the name of the container). An exception from the block fails the action. |
| `packet_loss` | `interface`, `loss` | Drops `loss` percent of the packets that the container sends on `interface`. radenv stops the test with exit code 3 when `tc` cannot apply the packet loss. |
| `disconnect`, `network_disconnect` | `network` | Disconnects the container from a network of the environment, for example `default`. |
| `reconnect`, `network_reconnect` | `network` | Reconnects the container to the network, with the aliases and the address that the container had before `disconnect`. |

Send a request to a container before a `packet_loss` action on the container. In the sample environments, a client that had not reached the container before the packet loss started never reached the container.

## The reply to an Access-Request

`radtest` runs in the background, so the state carries on while `radtest` waits for the reply. When `radtest` finishes, radenv adds the trigger `access_request_reply` to the state, with the type of the reply, for example `Access-Accept`. The value is `none` when no reply arrived before `radtest` gave up. Check the reply with the rules of any other trigger:

```
triggers:
- access_request_reply:
    pattern:
      reg_pattern: Access-Accept$
```

A state that has no rule for `access_request_reply` ignores the trigger.

## Rules

| Rule | Parameters | Passes when |
|------|------------|-------------|
| `pattern`, `regex` | `reg_pattern` | The value matches the regular expression, from the start of the value. |
| `range`, `within_range` | `minimum`, `maximum` | The number in the value is between `minimum` and `maximum`, inclusive. In a value with a colon, the number is the text after the colon. |
| `json` | one set of rules per field | The value is a JSON object, and each named field satisfies the rules for the field. |
| `code` | `block` | A block of Python returns true. The block can use `logger` and `string` (the value). |
| `pass`, `fire` | `msg` | The trigger fires. radenv shows `msg` in the results. |
| `fail`, `never_fire` | `msg` | The trigger does not fire. radenv shows `msg` in the results. |
| `all`, `all_pass` | rules | The value satisfies every rule in the list. |
| `any`, `any_pass` | rules | The value satisfies at least one rule in the list. |

## How rules combine

A trigger can have several rules, and a trigger can fire several times in a state. radenv checks every value of a trigger against every rule of the trigger:

1. A rule passes when a value satisfies the rule.
2. A rule fails when a value does not satisfy the rule. A failed rule stays failed for the rest of the state, even when later values satisfy the rule.
3. A rule fails when the state ends before the trigger fires, unless the rule is `fail` or `never_fire`.
4. A `fail` or `never_fire` rule passes until the trigger fires.

A state passes when every rule of the state passes.

## Timeout modes

`verify.timeout_mode` decides when a state ends:

- `bound` ends the state as soon as every rule has passed or failed, or when `verify.timeout` runs out.
- `window` runs the state for the whole of `verify.timeout`.

A `fail` or `never_fire` rule needs `window`, because the rule must watch the trigger for the whole state. radenv rejects a `bound` state that has a `fail` or `never_fire` rule. radenv also rejects a `bound` state that has no rule other than `fail` or `never_fire`.

On macOS, radenv receives the triggers from a `--use-files` listener only when each state ends. Because of that delay, a `bound` state on macOS runs for the whole of `verify.timeout`. The results of the rules do not change.

## Trigger modes

`verify.trigger_mode` decides whether the order of the triggers matters:

- `unordered` accepts the triggers in any order.
- `ordered` requires the first firing of each trigger to come after the first firing of every trigger that the test lists before the trigger. For example, the triggers `a`, `b`, and `c` must first fire as `a`, then `b`, then `c`. Later firings of a trigger do not affect the order.

In an `ordered` state, radenv checks the order with one extra rule on each trigger after the first, for example `order: after a, b` on `c`. A trigger whose only rules are `fail` or `never_fire` is not part of the order. An `ordered` state lists each trigger once.

radenv sees the triggers in the order that the triggers reach the listener. When several FreeRADIUS containers write to one listener, the order between triggers from different containers depends on timing.

# Development

## Add a rule

Add a function to `radenv/rules/rules.py`, then add the function to `RULES_MAP` under one or more names. The function takes the parameters of the rule as keyword arguments, plus `logger` and `string` (the value of the trigger). The function returns true when the value satisfies the rule:

```
def equals(value: str, logger: logging.Logger, string: str) -> bool:
    return string == value

RULES_MAP.update({"equals": equals})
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
| `logger` | The logger of the test. |

```
def echo(text: str, source: ValidContainer, logger: logging.Logger) -> None:
    docker.execute(source, ["bash", "-c", f"echo {text}"])

EVENTS_MAP.update({"echo": echo})
```

## Unit tests

Run `python -m unittest discover -s unit_tests -t .` from the repository root. The unit tests do not need Docker.
