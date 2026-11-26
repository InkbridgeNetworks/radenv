# radenv

radenv tests FreeRADIUS servers that run in Docker containers. For each test, radenv starts a group of containers from a Docker Compose file, runs the states of the test in order, and checks the events that FreeRADIUS reports in each state.

A test run uses three inputs:

1. An environment: a Docker Compose file in `environments/` that describes the containers.
2. A test file: a YAML file in `tests/` that lists the states. Each state lists the actions to run on the containers, and the checks that the events of the state must pass.
3. Data: the files in `data/` that the environments mount into the containers, for example the FreeRADIUS configuration in `data/freeradius/default/`.

FreeRADIUS reports each event to radenv through the `linelog` module, as one line for each event. See [Events](#events).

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

## TAP output

radenv writes the results of each test to `<log-dir>/<test>.tap`, in Test Anything Protocol (TAP) version 14. Each state is a subtest, and each check is one test point in the subtest. A failed check carries a YAML block with the count and the failed conditions:

```
TAP version 14
1..1
# Subtest: send_request
    1..2
    ok 1 - query_sent
    not ok 2 - request_complete
      ---
      message: expected at least 1 event, received 0
      count:
        minimum: 1
        received: 0
      ...
not ok 1 - send_request
```

A state that did not end, because the test stopped or timed out, is `not ok`, with the reason in the YAML block. With `--tap`, radenv also writes one TAP document for the whole run to stdout, with each test as a subtest, so that a CI job can pass the results to a TAP reader.

## Command arguments

| Argument | Description |
|----------|-------------|
| `-h`, `--help` | Show the help text. |
| `--compose` | The environment file, or a directory of environment files. Defaults to `environments/`. |
| `-t`, `--test` | The test file, or a directory of test files. Defaults to `tests/`. |
| `-c`, `--config` | A YAML or Jinja2 file that holds test configuration, environment configuration, or both. |
| `-d`, `--data` | The data directory. Defaults to `$DATA_PATH`, or to `data/` when `DATA_PATH` is not set. |
| `--listener-dir` | The directory for the listener sockets or files. Defaults to `multi-test` in the system temporary directory, for example `/tmp/multi-test`. |
| `--use-files` | Read events from a file instead of a unix socket. See [Listeners](#listeners). |
| `--log-dir` | The directory for the container logs. Defaults to `logs/`. |
| `--enable-container-logs`, `--no-enable-container-logs` | Write the output of each container to `<log-dir>/<container>.log`. Defaults to on. A failed `docker compose up` always writes the container logs. |
| `--setup-timeout` | The longest time, in seconds, that the setup of a test may take, not counting image builds. Defaults to 300. `environment_timeout` in a test file overrides the flag for the test. |
| `--tap` | Write the results of the run to stdout as Test Anything Protocol (TAP) version 14, and write the other output to stderr. See [TAP output](#tap-output). |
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
| `TEST_LISTENER` | The file name of the listener of the service, set by radenv for each service that mounts the listener directory. |
| `FREERADIUS_IMAGE` | The FreeRADIUS image, when you set the variable. |

The files in `environments/` are working examples.

## Listeners

radenv reads the events from listeners in `LISTENER_DIR`. Each service that mounts the listener directory, at `/var/run/multi-server/`, gets its own listener, named after the project of the test and the service:

- By default, each listener is a unix socket, for example `<project>-homeserver1.sock`.
- With `--use-files`, each listener is a file, for example `<project>-homeserver1.txt`. Use `--use-files` when the containers cannot reach a unix socket on the host, for example with Docker Desktop on macOS.

radenv passes each service the name of its listener in the environment variable `TEST_LISTENER`, through a Compose override file that radenv writes to `<log-dir>/<test>.compose-override.yml`. radenv tags each event with the service that wrote the event, in the field `event_source`, for example `{"service": "homeserver1", "container": "<project>-homeserver1-1"}`. A check can then select the events of one service with a qualifier such as `event_source.service: homeserver1`. radenv keeps any key of `event_source` that the service wrote itself.

radenv also keeps one shared listener for the whole test, `<project>.sock` or `<project>.txt`. An event on the shared listener carries no `event_source`. The shared listener serves `linelog` configurations that name the listener after `TEST_PROJECT_NAME`.

Each FreeRADIUS container needs two things to write to its listener:

1. The listener directory, mounted at `/var/run/multi-server/`.
2. The `linelog_test_framework` module, from `data/freeradius/utils/${TEST_LOGGER_CONFIG}`, mounted and enabled. The module writes to `/var/run/multi-server/$ENV{TEST_LISTENER}`.

For example:

```
volumes:
- ${DATA_PATH}/freeradius/utils/${TEST_LOGGER_CONFIG}:/etc/raddb/mods-available/linelog_test_framework
- ${LISTENER_DIR}/:/var/run/multi-server/
entrypoint:
- bash
- -c
- |
  ln -sf /etc/raddb/mods-available/linelog_test_framework /etc/raddb/mods-enabled/linelog_test_framework && \
  exec /docker-entrypoint.sh "$@"
```

In a trigger, call `%linelog_test_framework()` to write an event to the listener:

```
request_sent = %linelog_test_framework("{\"trigger\": \"request_sent\", \"msg\": {\"module\": \"${....:name}\"}}")
```

### Events

Each event is one line that holds one JSON object. The field `trigger` is required, and names the event. The other fields are free:

```
{"trigger": "request_sent", "msg": {"module": "sql", "count": 5}}
```

radenv also accepts the radenv 1 line format, `<trigger> <value>`, for example `request_sent sql request sent: 5`. radenv turns the line into an event with the value in `msg`: `{"trigger": "request_sent", "msg": "sql request sent: 5"}`. When the value is a JSON object or array, `msg` holds the parsed value instead of the text.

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

In the sample environments, the healthcheck checks that FreeRADIUS has bound UDP port 1812 (`0714` in hex). Do not use a request to FreeRADIUS, such as Status-Server, as a healthcheck. A request fires the triggers whose events the tests count.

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

A test is a YAML file. The example below sends one Access-Request. The test passes when FreeRADIUS reports that the `sql` module sent a request between 4 and 10 times, then reports that the request completed, and never reports a backlog:

```
timeout: 40
state_order: sequence
states:
- name: send_request
  description: Send one Access-Request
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
    check_order: ordered
    checks:
    - name: query_sent
      qualifiers:
        trigger: request_sent
      conditions:
        msg:
          range:
            minimum: 4
            maximum: 10
    - name: request_complete
      qualifiers:
        trigger: request_complete
    - name: no_backlog
      qualifiers:
        trigger: request_backlog
      count: 0
```

| Key | Description |
|-----|-------------|
| `timeout` | The longest time, in seconds, that the states of the test may run. |
| `environment_timeout` | The longest time, in seconds, that the setup of the test may take, not counting image builds. Overrides `--setup-timeout` for the test. |
| `state_order` | `sequence` runs the states in the order of the file. `random`, `unordered`, or `shuffle` runs the states in a random order, which `--seed` sets. Defaults to `sequence`. |
| `states` | The states of the test, as a list. |
| `name` | The name of a state. Required, and unique within the test. |
| `description` | A description of the state, for the logs. |
| `host` | The actions to run, under the service name of the container that runs the actions. |
| `verify.timeout` | The longest time, in seconds, that the state may run. Defaults to 15. |
| `verify.timeout_mode` | See [When a state ends](#when-a-state-ends). Defaults to `bound`. |
| `verify.check_order` | See [Order](#order). Defaults to `unordered`. |
| `verify.checks` | The checks of the state, as a list. See [Checks](#checks). |

radenv validates every test file when radenv loads the file, before radenv starts any container. An unknown key, a duplicate name, an unknown action, an unknown rule, a parameter that an action or a rule does not accept, an invalid path, and a malformed `count` each stop radenv with exit code 3. The error names the state, the check, and the problem.

The files in `tests/` are working examples. A test named `pass-*` passes on every sample environment, and a test named `fail-*` fails on every sample environment. To rewrite a radenv 1 test file in this format, see [Migrate a radenv 1 test](#migrate-a-radenv-1-test).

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

`radtest` runs in the background, so the state carries on while `radtest` waits for the reply. When `radtest` finishes, radenv adds the event `{"trigger": "access_request_reply", "msg": "Access-Accept"}` to the state, with the type of the reply in `msg`. The event carries `event_source` with the action, and the service that ran the action. `msg` is `none` when no reply arrived before `radtest` gave up. Check the reply like any other event:

```
checks:
- name: accepted
  qualifiers:
    trigger: access_request_reply
  conditions:
    msg: Access-Accept
```

## Checks

A check selects events with qualifiers, tests each selected event with conditions, and counts the selected events:

| Key | Description |
|-----|-------------|
| `name` | The name of the check. Required, and unique within the state. |
| `qualifiers` | The paths that select the events of the check, each with rules. Required. |
| `conditions` | The paths that every selected event must satisfy, each with rules. |
| `count` | How many events the check must select. See [Count](#count). |

Each key under `qualifiers` and `conditions` is a JSONPath into the event, without the leading `$.`. For example, `msg.count` selects the field `count` of the field `msg`, and `msg.Status-Server-Result` selects a field with dashes in the name. Quote a field name that contains a dot, for example `msg.'a.b'`. A path can select several values, for example `msg.servers[*].state`, and every value must satisfy the rules of the path.

radenv applies each event to each check in three steps:

1. radenv resolves each qualifier path. When a path selects no value, or a value fails the rules of the path, the event does not belong to the check.
2. radenv adds one to the count of the check.
3. radenv resolves each condition path. When a path selects no value, or a value fails the rules of the path, the check fails, and the results show the received value.

A check that fails a condition stays failed, even when later events satisfy the conditions. One event can belong to several checks.

## Rules

The rules of a path are either a regular expression, or a map from rule names to the parameters of each rule. A regular expression is the same as the `pattern` rule:

```
conditions:
  msg.module: sql
  msg.count:
    range:
      minimum: 4
      maximum: 10
```

| Rule | Parameters | Passes when |
|------|------------|-------------|
| `pattern`, `regex` | `reg_pattern` | The regular expression matches the whole value. |
| `range`, `within_range` | `minimum`, `maximum` | The value holds a number between `minimum` and `maximum`, inclusive. |
| `code` | `block` | A block of Python returns true. The block can use `value` (the parsed value), `string` (the text of the value), and `logger`. |
| `all`, `all_pass` | rules | The value satisfies every rule in the map. |
| `any`, `any_pass` | rules | The value satisfies at least one rule in the map. |

`pattern` matches the whole value, so `request_sent` does not match `request_sent_failed`. Add `.*` to match the start of a value only. `pattern` receives a number, boolean, or null as JSON text, for example `5`, and an object or array as compact JSON text.

`range` accepts a JSON number, or text that holds a number. For text in the radenv 1 format, `range` also accepts the number after the first colon, for example `5` in `sql request sent: 5`.

## Count

`count` sets how many events the check must select during the state:

| `count` | Meaning |
|---------|---------|
| omitted | At least one event. |
| `3` | Exactly three events. |
| `0` | No event. A selected event fails the check. |
| `{minimum: 2}` | At least two events. |
| `{maximum: 5}` | At most five events, and possibly none. |
| `{minimum: 2, maximum: 5}` | Between two and five events, inclusive. |

A check passes when the check has not failed a condition, and the count is within the limits when the state ends. Because the default `count` requires one event, a check on a trigger that never fires fails.

## When a state ends

`verify.timeout_mode` decides when a state ends:

- `bound` ends the state as soon as every check is settled, or when `verify.timeout` runs out.
- `window` runs the state for the whole of `verify.timeout`.

A check is settled in either of two cases:

1. The check has failed.
2. The count of the check has reached the minimum, and the check has no maximum.

A check with a maximum, for example `count: 0`, settles only by failing, because a later event can still exceed the maximum. Because of that, a `bound` state that holds such a check watches the check until `verify.timeout` runs out.

On macOS, radenv receives the events from a `--use-files` listener only when each state ends. Because of that delay, a `bound` state on macOS runs for the whole of `verify.timeout`. The results of the checks do not change.

## Order

`verify.check_order` decides whether the order of the events matters:

- `unordered` accepts the events in any order.
- `ordered` requires the first event of each check to arrive after the first event of every earlier check in the list. For example, the checks `a`, `b`, and `c` must first see events as `a`, then `b`, then `c`. Later events do not affect the order.

A check whose minimum is 0, for example `count: 0`, does not take part in the order, because the check can pass without an event. When the first event of a check arrives too early, the check fails, and the results name the earlier checks that had not seen an event.

radenv sees the events in the order that the events reach the listener. When several FreeRADIUS containers write to one listener, the order between events from different containers depends on timing.

## Migrate a radenv 1 test

`radenv-migrate` rewrites a test file in the radenv 1 format, with `triggers`, in this format:

```
radenv-migrate tests/old-test.yml -o tests-v2/
radenv-migrate --in-place tests/*.yml
```

Without `-o` or `--in-place`, `radenv-migrate` prints the migrated file. `radenv-migrate` does not keep YAML comments, and prints a warning for a file that has comments. For a Jinja template, run `radenv-migrate` on a rendered copy, then make the same changes to the template by hand. `docs/design/v2.md` lists the conversion of each part of a radenv 1 test.

# Development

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
| `logger` | The logger of the test. |

```
def echo(text: str, source: ValidContainer, logger: logging.Logger) -> None:
    docker.execute(source, ["bash", "-c", f"echo {text}"])

EVENTS_MAP.update({"echo": echo})
```

## Unit tests

Run `python -m unittest discover -s unit_tests -t .` from the repository root. The unit tests do not need Docker.
