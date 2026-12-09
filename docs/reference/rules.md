# Rules reference

A rule tests one value of an event. Each path under `qualifiers` and `conditions` in a check carries one or more rules. This page describes paths, the forms of a rule, and every rule.

## Paths

Each key under `qualifiers` and `conditions` is a JSONPath into the event, without the leading `$.`:

| Path | Selects |
|------|---------|
| `trigger` | The field `trigger`. |
| `msg.count` | The field `count` of the field `msg`. |
| `msg.Status-Server-Result` | A field with dashes in the name. |
| `msg.'a.b'` | A field with a dot in the name. Quote the field name. |
| `msg.servers[*].state` | The field `state` of every entry of the list `msg.servers`. |
| `event_source.service` | The service that wrote the event. See [the events reference](events.md#event_source). |

A path can select several values. Every value that the path selects must satisfy every rule of the path. A path that selects no value fails.

`tests/pass-structured-event.yml` is a worked example. The check in the file selects an event with the qualifiers `trigger` and `msg.user`, then tests `msg.user` with `pattern` and `msg.nas_port` with `range`.

## The forms of a rule

The value of a path is either a regular expression, or a map from rule names to the parameters of each rule:

```
conditions:
  msg.module: sql
  msg.count:
    range:
      minimum: 4
      maximum: 10
```

Because a regular expression is the `pattern` rule with that expression as `reg_pattern`, `msg.module: sql` is the same as either map below:

```
  msg.module:
    pattern:
      reg_pattern: sql
```

```
  msg.module:
    pattern: sql
```

A rule with one parameter accepts the value of that parameter in place of a map, as in `pattern: sql` above. This short form works for `pattern`, `regex`, and `code`, including inside `all` and `any`. A rule with more than one parameter, such as `range`, takes a map of the parameters.

A map that names several rules requires the value to satisfy every rule, the same as `all`.

YAML reads an unquoted number or boolean as a number or a boolean, not as text. radenv stops with exit code 3 in two cases:

1. A path has a number or a boolean as the value, for example `msg: 5`.
2. A `pattern` rule has a number or a boolean as the expression, for example `pattern: 5`.

Quote the regular expression instead, for example `msg: "5"`.

## Rules

Rule names that share a row are aliases.

| Rule | Parameters | Passes when |
|------|------------|-------------|
| `pattern`, `regex` | `reg_pattern` | The regular expression matches the whole value. |
| `range`, `within_range` | `minimum`, `maximum` | The value holds a number between `minimum` and `maximum`, inclusive. |
| `code` | `block` | A block of Python returns true. |
| `all`, `all_pass` | a map of rules | The value satisfies every rule in the map. |
| `any`, `any_pass` | a map of rules | The value satisfies at least one rule in the map. |

Every parameter is required. radenv compiles each rule when radenv loads the test file. An unknown rule, a missing or unexpected parameter, a regular expression that does not compile, or a `code` block that does not compile stops radenv with exit code 3.

### `pattern`

`pattern` matches the whole value, not the start of the value. Because of that, `request_sent` does not match `request_sent_failed`. Add `.*` to the end of the expression to match the start of a value only.

`pattern` receives the value as text:

1. Text stays as the text.
2. A number, boolean, or null becomes JSON text, for example `5` or `true`.
3. An object or array becomes compact JSON text, for example `{"a":1}`.

radenv uses the regular expressions of Python.

### `range`

`range` passes when the value holds a number between `minimum` and `maximum`, inclusive. `range` finds the number in the value in the order below:

1. A JSON number is the number. A boolean is never a number.
2. Text that holds only a number, for example `"5"`, is the number.
3. For text in the radenv 1 format, the text after the first colon is the number. For example, `range` reads `5` in `sql request sent: 5`. When the text holds a second colon, `range` reads only the text between the first colon and the second colon.

A value that holds no number fails `range`.

### `code`

`code` runs a block of Python as the body of a function, and passes when the function returns a true value. The block can use the names below:

| Name | Value |
|------|-------|
| `value` | The parsed value, for example a number, text, or a map. |
| `string` | The text of the value, the same text that `pattern` receives. |
| `logger` | The logger of the test. |

The example below, from `tests/pass-code-rule.yml`, passes when `msg` starts with a word, then `request sent`:

```
      conditions:
        msg:
          code:
            block: |
              import re

              pattern = re.compile(r'(\w+) request sent')
              match = pattern.match(string)
              if match:
                  logger.debug("Matched request_sent pattern: %s", pattern.pattern)
                  return True
              logger.debug("Did not match request_sent pattern: %s", pattern.pattern)
              return False
```

When the block raises an exception, radenv logs the exception, and the rule fails for that value. The test carries on. The block runs on the machine that runs radenv, not in a container.

### `all` and `any`

`all` and `any` take a map of rules, in the same form as the map under a path. The rules inside can be any rule, including `all` and `any`. The example below, from `tests/pass-builtin-rules.yml`, requires the text of `msg` to match the expression, and to hold a number between 4 and 10:

```
      conditions:
        msg:
          all:
            pattern:
              reg_pattern: (\w+) request sent.*
            range:
              minimum: 4
              maximum: 10
```
