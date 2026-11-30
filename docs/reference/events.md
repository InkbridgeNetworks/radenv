# Events reference

An event is one JSON object that reports something that happened in the environment. This page describes the formats of an event line, the field `event_source`, and the event `access_request_reply`. [How radenv tests a server](../concepts.md#events) explains how the checks of a state use the events.

## The event format

FreeRADIUS writes each event to a listener as one line that holds one JSON object. The field `trigger` is required, holds text, and names the event. radenv does not restrict the other fields:

```
{"trigger": "request_sent", "msg": {"module": "sql", "count": 5}}
```

In a FreeRADIUS trigger, call `%linelog_test_framework()` to write an event to the listener:

```
request_sent = %linelog_test_framework("{\"trigger\": \"request_sent\", \"msg\": {\"module\": \"${....:name}\"}}")
```

[Connect a FreeRADIUS container to the listener](../howto/write-an-environment.md#connect-a-freeradius-container-to-the-listener) explains how to give a FreeRADIUS container the `linelog_test_framework` module.

## The radenv 1 line format

radenv also accepts the radenv 1 line format, `<trigger> <value>`. radenv converts a radenv 1 line in two steps:

1. The first word becomes `trigger`.
2. The rest of the line becomes `msg`. When the rest of the line is a JSON object or array, `msg` holds the parsed value. Otherwise `msg` holds the text.

For example, radenv converts the line `request_sent sql request sent: 5` into the event below:

```
{"trigger": "request_sent", "msg": "sql request sent: 5"}
```

The sample FreeRADIUS configurations in `data/freeradius/` write lines in the radenv 1 format.

## Lines that are not events

radenv logs a warning and drops each line of the kinds below:

1. A line that starts with `{` but is not a JSON object.
2. A JSON object without a `trigger`, or with a `trigger` that is not text.
3. A radenv 1 line with a trigger and no value, for example `request_sent`.

## `event_source`

radenv adds the field `event_source` to each event that arrives on the listener of a service, and to each event that an action reports. `event_source` names where the event came from:

| Key | Set for | Value |
|-----|---------|-------|
| `service` | Every event that carries `event_source`. | The service that wrote the event, or the service that ran the action. |
| `container` | An event from a service that runs one container, and an event that an action reports. | The container name. The name is `<project>-<container_name>` when the environment sets `container_name` on the service, and `<project>-<service>-1` otherwise, for example `pass-event-source-use-files-freeradius-1`. A service that runs several containers, with `scale` or `deploy.replicas`, does not have `container`, because the containers share one listener. |
| `action` | Events that an action reports. | The name of the action as the test file writes the name, for example `access_request`. |

When the line already holds `event_source` as a map, radenv keeps every key that the line sets, and adds only the missing keys.

An event on the shared listener of the test does not carry `event_source`. See [Listeners](../howto/write-an-environment.md#listeners).

## `access_request_reply`

The `access_request` action reports the reply to each request as the event below, when `radtest` finishes:

```
{"trigger": "access_request_reply", "msg": "Access-Accept", "event_source": {"action": "access_request", "service": "radius-client", "container": "<project>-radius-client-1"}}
```

`msg` holds the type of the reply that `radtest` received, for example `Access-Accept`. `msg` is `none` when no reply arrived before `radtest` gave up.

The event belongs to the state that is running when `radtest` finishes. A state that checks for `none` must run until `radtest` gives up. In `tests/pass-access-request-reply.yml`, the state that drops every packet sets `verify.timeout: 20`, longer than the 15 seconds of the first state:

```
  verify:
    timeout: 20
    checks:
    - name: access_request_reply
      qualifiers:
        trigger: access_request_reply
      conditions:
        msg: none$
```
