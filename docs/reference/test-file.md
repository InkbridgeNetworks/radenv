# Test file reference

A test file is a YAML file that lists the states of one test. This page lists every key of a test file, the default of each key, and the checks that radenv makes when radenv loads the file. [How radenv tests a server](../concepts.md) explains what the keys do together.

## Example

The test below sends one Access-Request. The test passes when FreeRADIUS reports a `request_sent` event whose `msg` holds a number between 4 and 10, then reports that the request completed, and never reports a backlog:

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

The files in `tests/` are working examples. A test named `pass-*` passes on every sample environment, and a test named `fail-*` fails on every sample environment.

## Top-level keys

| Key | Default | Description |
|-----|---------|-------------|
| `timeout` | `40` | The longest time, in seconds, that the states of the test may run together. Setup does not count. A test that runs longer stops with exit code 2. |
| `environment_timeout` | `--setup-timeout`, which defaults to `300` | The longest time, in seconds, that the setup of the test may take, not counting image builds. A setup that takes longer stops the test with exit code 2. |
| `state_order` | `sequence` | `sequence` runs the states in the order of the file. `random`, `unordered`, or `shuffle` runs the states in a random order, which `--seed` sets. |
| `states` | none | The states of the test, as a list. |

radenv rejects any other value of `state_order` when radenv loads the file.

The name of a test comes from the stems of the test file name and the environment file name, not from a key. See [Command-line reference](cli.md#radenv).

## State keys

Each entry of `states` is a map with the keys below:

| Key | Default | Description |
|-----|---------|-------------|
| `name` | none, required | The name of the state. Unique within the test. |
| `description` | empty | A description of the state, for the logs. |
| `host` | no actions | The actions of the state, under the service name of the container that runs the actions. |
| `verify` | no checks | The checks of the state, and when the state ends. |

### `host`

Each key of `host` is the name of a service in the environment file. Under each service, `actions` lists the actions that the container of the service runs:

```
  host:
    freeradius:
      actions:
      - packet_loss:
          interface: eth0
          loss: 100
    radius-client:
      actions:
      - access_request:
          target: freeradius
          secret: testing123
          username: testuser
          password: testpass
```

Each entry of `actions` is a map with one key: the name of the action, with the parameters of the action as the value. radenv runs the actions of the first service in the order of the file, then the actions of the next service. [The actions reference](actions.md) lists the actions.

### `verify`

| Key | Default | Description |
|-----|---------|-------------|
| `verify.timeout` | `15` | The longest time, in seconds, that the state may run. The time starts before the first action. |
| `verify.timeout_mode` | `bound` | `bound` ends the state as soon as every check is settled. `window` runs the state for the whole of `verify.timeout`. See [When a state ends](../concepts.md#when-a-state-ends). |
| `verify.check_order` | `unordered` | `unordered` accepts the events in any order. `ordered` requires the checks to see first events in the order of the list. See [Order](../concepts.md#order). |
| `verify.checks` | no checks | The checks of the state, as a list. |

A state without checks runs for the whole of `verify.timeout`, in either mode, and passes.

## Check keys

Each entry of `verify.checks` is a map with the keys below:

| Key | Default | Description |
|-----|---------|-------------|
| `name` | none, required | The name of the check. Unique within the state. |
| `qualifiers` | none, required | A map from paths to rules. The paths select the events of the check. The map must hold at least one path. |
| `conditions` | none | A map from paths to rules. Every selected event must satisfy every path. |
| `count` | at least one event | How many events the check must select. A whole number, or a map with `minimum`, `maximum`, or both. See [Count](../concepts.md#count). |

Each path is a JSONPath into the event, without the leading `$.`. The value of each path is a regular expression, or a map of rules. [The rules reference](rules.md) describes paths and rules.

In a `count` map, an omitted `minimum` is 0, and an omitted `maximum` has no limit. `minimum` must not exceed `maximum`. Both values are whole numbers of 0 or more.

## Checks when radenv loads a test file

radenv checks every test file when radenv loads the file, before radenv starts any container. Because of that, a mistake in a test file stops the test at once, instead of after the containers start. Each of the problems below stops radenv with exit code 3:

1. A key that radenv does not know, at any level: the test, a state, `verify`, a service under `host`, or a check. A misspelt key would otherwise run with the default value.
2. `states` that is not a list. A test file in the radenv 1 format, where `states` is a map, fails here. See [Migrate from radenv 1](../howto/migrate-from-radenv-1.md).
3. A state without a name, or two states with the same name.
4. A value of `timeout_mode` other than `bound` or `window`, or a value of `check_order` other than `unordered` or `ordered`.
5. A check without a name, two checks with the same name in one state, a missing or empty `qualifiers` map, or a `conditions` value that is not a map.
6. A path that is not a valid JSONPath.
7. An unknown rule, a parameter that a rule does not accept, a missing parameter, a regular expression that does not compile, or a `code` block that does not compile.
8. A malformed `count`.
9. An unknown action, a parameter that an action does not accept, or a missing parameter.

The error names the state, the check, and the problem. For example, the error message for a misspelt `verify.timeout` contains the text below:

```
state 'a': verify: unknown key 'timout', expected one of: check_order, checks, timeout, timeout_mode
```

When `-t` names a directory, one invalid test file stops the whole run with exit code 3, before any container starts.

radenv does not check the names of the services under `host` when radenv loads the file. An action on a service that the environment does not define fails when the action runs, and stops the test with exit code 3.
