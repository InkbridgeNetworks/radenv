# How radenv tests a server

This page explains the ideas behind a radenv test: events, states, checks, counts, the end of a state, the order of events, and event streams. For the exact keys of a test file, see [the test file reference](reference/test-file.md).

## The parts of a run

A radenv run combines three inputs:

1. An environment: a Docker Compose file that describes the containers, for example `environments/use-files.yml`.
2. A test file: a YAML file that lists the states of the test, for example `tests/pass-builtin-rules.yml`.
3. Data: the files that the environment mounts into the containers, for example the FreeRADIUS configuration in `data/freeradius/default/`.

radenv runs every test file against every environment file. Each pair of a test file and an environment file is one test, named `<test>-<environment>` after the stems of the two file names. Each test runs in a separate Docker Compose project, with the name of the test as the project name. For example, `tests/pass-code-rule.yml` and `environments/use-files.yml` run in the project `pass-code-rule-use-files`. radenv runs all of the tests at the same time.

## Events

An event is one JSON object that reports something that happened, for example that the `sql` module sent a query. FreeRADIUS writes each event as one line, through the `linelog` module, to a listener that radenv opens. The field `trigger` names the event. radenv does not restrict the other fields:

```
{"trigger": "request_sent", "msg": {"module": "sql", "count": 5}}
```

radenv also accepts lines in the radenv 1 format, `<trigger> <value>`. Actions can report events too. The `access_request` action reports the reply that the client received as the event `access_request_reply`. [The events reference](reference/events.md) describes both formats and the fields that radenv adds.

## States

A test is a list of states. Each state does two things:

1. The state runs actions on the containers, for example sending an Access-Request, or dropping packets on an interface.
2. The state checks the events that arrive while the state runs.

radenv runs the states one after the other. By default, radenv runs the states in the order of the test file. With `state_order: random`, radenv shuffles the states, and logs the seed so that you can repeat the order with `--seed`.

### Which state an event belongs to

An event belongs to the state that is running when radenv receives the event. The consequences are below:

1. An event that a state causes, but that arrives after the state ends, counts towards the next state.
2. An event that arrives during the setup of the test, before the first state starts, counts towards the first state. For that reason, a healthcheck must not send a request to FreeRADIUS. See [Healthchecks](howto/write-an-environment.md#healthchecks).
3. An event that arrives after the last state ends does not count towards any state.

## Checks

A check is one thing that a state verifies about the events of the state. A check has three parts:

1. Qualifiers select the events that belong to the check, for example every event with `trigger: request_sent`.
2. Conditions test each selected event, for example that `msg` holds a number between 4 and 10.
3. A count sets how many events the check must select during the state.

Each key under `qualifiers` and `conditions` is a path into the event, and each path carries one or more rules. [The rules reference](reference/rules.md) lists the rules.

### How radenv applies an event to a check

radenv offers every event to every check of the state, in the order that radenv receives the events. For each check, radenv takes three steps:

1. radenv resolves each qualifier path. When a path selects no value, or a value fails the rules of the path, the event does not belong to the check, and radenv takes no further step for the check.
2. radenv adds one to the count of the check.
3. radenv resolves each condition path. When a path selects no value, or a value fails the rules of the path, the check fails. The results show the path, the rules, and the received value.

A check that fails a condition stays failed, even when later events satisfy the conditions. One event can belong to several checks.

### Count

`count` sets how many events the check must select during the state:

| `count` | Meaning |
|---------|---------|
| omitted | At least one event. |
| `3` | Exactly three events. |
| `0` | No event. A selected event fails the check. |
| `{minimum: 2}` | At least two events. |
| `{maximum: 5}` | At most five events, and possibly none. |
| `{minimum: 2, maximum: 5}` | Between two and five events, inclusive. |

When the state ends, a check passes in exactly one case: the check has not failed, and the count is at least the minimum. A check fails as soon as the count exceeds the maximum. Because the default `count` requires one event, a check on a trigger that never fires fails.

## When a state ends

A state ends in one of two ways, which `verify.timeout_mode` selects:

1. `bound` (the default) ends the state as soon as every check of the state is settled. When the checks do not all settle, the state ends when `verify.timeout` runs out.
2. `window` runs the state for the whole of `verify.timeout`, whatever the checks report.

A check is settled when no later event can change the result of the check. A check is settled in either of two cases:

1. The check has failed.
2. The count of the check has reached the minimum, and the check has no maximum.

### What `window` means, and when to use `window`

`window` makes the state an observation window of a fixed length. radenv keeps the state open for all of `verify.timeout`, and every event that arrives in that time belongs to the state.

Use `window` when an early end of the state would move events into the wrong state. A `bound` state ends as soon as the checks settle. Any event that the actions of the state cause after that moment counts towards the next state instead. Examples of such events are a reply that arrives late, or a second query after a retry. `window` keeps those events in the state that caused the events. The longer run also gives an action such as `packet_loss` a known time to take effect before the next state starts.

`bound` is the better choice when the checks only need the first events. The state then ends as soon as the expected events arrive, and the test runs faster.

A check with a maximum, for example `count: 0` or `count: 3`, settles only by failing, because a later event can still exceed the maximum. Because of that, a `bound` state that holds such a check also runs until `verify.timeout` runs out, unless the check fails earlier. A state without checks never settles, and also runs for the whole of `verify.timeout`. The sample tests still set `timeout_mode: window` on states with `count: 0`. The setting makes the intent visible to the reader of the test.

### `verify.timeout` and the timeout of the test

`verify.timeout` starts when the state starts, before the first action runs. The time that the actions take counts towards `verify.timeout`.

The top-level `timeout` of the test limits the time that all of the states take together. Setup, such as starting the containers, does not count towards `timeout`. A test that runs longer than `timeout` stops with exit code 2. Set `timeout` above the sum of the `verify.timeout` values, plus the time that the actions take.

### macOS and `--use-files`

With Docker Desktop on macOS, the host does not receive a file system event when a container writes to a file that the container keeps open, until the container closes the file. The FreeRADIUS `linelog` module writes in this way. Because of that, radenv on macOS checks each `--use-files` listener file for new lines every 100 milliseconds. A `bound` state on macOS ends when every check of the state settles, and does not wait for `verify.timeout`. On Linux, radenv waits for a file system event instead.

## Order

`verify.check_order` decides whether the order of the events matters:

1. `unordered` (the default) accepts the events in any order.
2. `ordered` requires the first event of each check to arrive after the first event of every earlier check in the list.

For example, with the checks `a`, `b`, and `c`, the first event of `a` must arrive first, then the first event of `b`, then the first event of `c`. Later events do not affect the order. When the first event of a check arrives too early, the check fails, and the results name the earlier checks that had not seen an event.

A check whose minimum is 0, for example `count: 0` or `count: {maximum: 5}`, does not take part in the order, because the check can pass without an event.

radenv sees the events in the order that radenv reads the events from the listeners. Because events from different services reach radenv through different listeners, the order between events of different services does not show the order in which the events happened. Use `ordered` for events that one service writes.

## Event streams

Each service that mounts the listener directory at `/var/run/multi-server/` gets a separate listener. radenv tags each event from the listener with the service and the container that wrote the event, in the field `event_source`:

```
{"trigger": "request_sent", "msg": "sql request sent: 5", "event_source": {"service": "freeradius", "container": "pass-event-source-use-files-freeradius-1"}}
```

A check can then select the events of one service with a qualifier. The check below, from `tests/pass-event-source.yml`, selects the reply events that radenv reports for the `radius-client` service:

```
    - name: reply_from_client
      qualifiers:
        trigger: access_request_reply
        event_source.service: radius-client
      conditions:
        event_source.action: access_request
```

[Write an environment](howto/write-an-environment.md#listeners) explains how a service writes to the listener of the service.
